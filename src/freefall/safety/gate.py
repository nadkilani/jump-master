"""Safety gate: allow / confirm / deny every command before it runs.

Order of checks:
1. Hard deny rules (dangerous shell text, typing into a terminal like `sudo`,
   a typed Freefall agent with its checks off). Typing a Freefall command
   that starts an agent asks.
2. Always-confirm rules (key combos that delete files, quit an app or close
   a window or tab, send shortcuts, typed text with a line break: it presses Return mid-text, which can send
   a message).
3. Decider `risk` score for mutating commands, with a timeout; the offline
   heuristic answers if the decider is slow or fails. The question asks only
   about irreversible, high-risk actions: sending a message or email,
   deleting, purchases and payments, entering credentials. Everything else
   (holds, drags, pastes, ordinary clicks and typing) runs
   without a prompt.
4. Floor: a target element whose own name is a risky word (button "Delete
   selected", "Send", "Submit", "Pay") asks even on a low score, since the
   decider's score for the same press varies from call to call. The brain
   passes what the action lands on (`targets`): the table element under a
   pixel click, a drop or the pointer for hold/release mouse, and the
   focused element for Space and Return. A button in a dialog whose text is
   risky asks too, unless it backs out (Cancel). Without a table only the
   score and the client-reported focus apply.
A low risk score never overrides rules 1-2 or the floor.

Fast path (`fast_path=True`, the default): a first tier that answers in
only for what cannot send, delete, pay or sign in. It applies after rules 1-2
and only to element commands on an ordinary named text field (text field or
search field) of the accessibility table:
- `press #N` on it, which only moves focus;
- `type #N "..."` of one plain line into it.
Pixel clicks and pixel typing never take it. Never with a key or mouse
button held (chords), never for text with a line break, control or format
character, never for text areas (documents, terminals, editors), combo
boxes, password fields, unnamed elements, elements in a dialog, or a name,
label, placeholder, help or id that `fast_name_ok` does not clear (a risk
word, a credential, payment, identity or recovery stem in any language of
the lists, digits, or a script it does not cover). The name floor must be
empty too. Everything else takes the normal path.

`confirmations=False` (the user turned confirmations off) turns every
`confirm` into `allow`, except quit and close shortcuts (CLOSE_COMBOS),
which still ask; deny rules still apply.

`platform` is the client's OS (session.create; None: the brain's own OS).
On Windows and Linux, Shift+Delete confirms and ctrl navigation combos skip
the risk check; the Windows shell deny rules apply to a Windows client.

In dry-run nothing is injected, so `confirm` verdicts are reported as
"would ask" and the run continues. In live mode the user is asked in the
terminal and a missing answer counts as "no".
"""

from __future__ import annotations

import asyncio
import bisect
import math
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Awaitable, Callable, Iterable, Sequence

from ..commands import (
    Command,
    command_element,
    describe_command,
    element_describe,
    element_dialog,
    element_name,
    element_role,
    element_names,
    quote,
)
from ..decide import base as q
from ..decide.base import Answer, Decider, MalformedDecision
from ..decide.local import BACKS_OUT, LocalDecider, normalize, readings, risky
from ..platforms import resolve_platform
from ..types import Frame
from .terminal import ask_line

# Running a script straight from the network, however it is spelled:
# - piped into a shell later on the same line (`curl x | sh`, `| /bin/bash`,
#   `| tee f | sh`), also behind a wrapper (`| env -i sh`, `| xargs sh`,
#   `| nohup bash`, `| (sh)`, `| $SHELL`) or through output process
#   substitution (`curl x > >(sh)`, `curl -o >(bash) x`);
# - handed to a shell, eval or source through $(...), `...`, <(...) or zsh's
#   =(...), wherever the fetch sits inside it (`sh -c "$(curl x)"`,
#   `sh -c "$(echo; curl x)"`, `bash <(exec curl x)`, `zsh =(curl x)`).
# The shell name ends at a word boundary, so checking a download
# (`curl x | shasum`) is not denied. The pipe scan stops at a line break, so
# prose or a Markdown table that mentions curl and bash on different lines is
# not denied (a trailing `\` continues the line: normalize_for_deny joins it),
# and an empty pipe segment (`| curl | 8.4 | | bash |`, a one-line table) is
# not a pipe into bash.
# Cost: the pipe scan stops at the next curl/wget (whose own match covers the
# rest), and the substitution scan stops at the next shell word and skips
# whole $(...) groups, so text is not rescanned from many starts. The
# whitespace after the pipe is possessive (`\s*+`, Python 3.11+): the target
# never starts with whitespace, so giving some back cannot help, and without
# it `curl x | ` plus 1,991 spaces tried every split between this `\s*` and
# the target's own, about 0.7 s (now under 1 ms). The slowest input found
# (`sh$(` repeated, every group left open) takes about 10-12 ms at the
# 2,000-character `type` cap (Apple M-series, Python 3.11 and 3.13).
_SHELL = r"(?:(?:ba|z|da|k|a|c|tc|mk|ya)?sh|fish)\b"
_FETCH = r"\b(?:curl|wget)\b"
# Script interpreters. After a pipe they run the fetched text when they read
# their program from stdin: no argument at all (`curl x | python3`, `|
# perl`, `| osascript`), or a stdin marker after the options (`-`,
# `/dev/stdin`, `/dev/fd/0`, also after `--`), whatever follows it: the
# installers' `curl -sSL x | python3 - --version 1.8.0`, `| perl -
# App::cpanminus`, `| pwsh -NoProfile -`. An inline program (-c, -e, -m,
# -r, -Command, -File) or a script file makes the fetched text data
# (`curl x | python3 -m json.tool`, `curl x | python3 parse.py`, `curl x |
# perl -pe 's/a/b/'`). A bare interpreter counts only at the end of the
# command (end of line, `;`, `&`, `&&`, `)`), never before `|` or `>`, so a
# Markdown table (`| curl | python |`) or prose (`curl | python3 >= 3.11`)
# is not a pipe into Python.
_INTERP = r"(?:python[0-9.]*|perl[0-9.]*|ruby|node(?:js)?|php[0-9.]*|osascript)\b"
_PS = r"(?:pwsh|powershell)(?:\.exe)?\b"
_STDIN = r"(?:-|/dev/stdin|/dev/fd/0|/proc/self/fd/0)(?=\s|$|[;&|)])"
# A redirection that makes the interpreter read the piped fetch as its
# program: `< /dev/stdin`, `0<&0`, or a process substitution that reads stdin
# (`<(cat)`, `< <(cat)`).
_STDIN_REDIR = (
    r"(?:[0-9]?<\s*(?:/dev/stdin|/dev/fd/0|/proc/self/fd/0)(?=\s|$|[;&|)])"
    r"|[0-9]?<&\s*0(?=\s|$|[;&|)])"
    r"|<\s*\(\s*cat\s*\)"
    r"|<\s*<\s*\(\s*cat\s*\))"
)
_END = r"(?=\s*+(?:[;&|)#\r\n]|[0-9]*+>(?!=)|$))"
_STDIN_INTERP = (
    rf"{_INTERP}(?:\s++(?:-(?![a-z0-9]*[cemrp])[a-z0-9]++|--(?!eval|print|command)[\w-]++))*+"
    rf"(?:(?:\s++--)?\s++(?:{_STDIN}|{_STDIN_REDIR})|{_END})"
    rf"|{_PS}(?:\s++-(?!(?:c|command|commandwithargs|cwa|e|ec|encodedcommand|f|file)\b)\w++"
    r"(?:\s++(?!-)[^\s;&|()<>]++)?)*+"
    rf"(?:\s++(?:-(?:c|command|f|file)\s++)?(?:{_STDIN}|{_STDIN_REDIR})|{_END})"
)
# Programs that run the command after them: `| env -i sh`, `| xargs -0 sh -c`,
# `| arch -arm64 sh`, `| flock /tmp/l sh`.
_WRAP = (
    r"(?:env|command|exec|nohup|xargs|busybox|nice|setsid|time|stdbuf|timeout|sudo|doas|"
    r"caffeinate|unbuffer|arch|ionice|chrt|flock)"
)
_PIPE = r"(?<!\|)(?<!\|\s)\|(?!\|)&?"
# The path before a wrapper or shell: anything up to its last /, except
# whitespace and shell operators (`~/sh`, `a@b/sh`, `$HOME/bin/bash`, a soft
# hyphen inside a directory name).
_PATH = r"[^\s|;&()<>`]*/"
# What runs the fetched text, after any number of opening brackets (`|
# ((sh))`): a shell, "$SHELL", an interpreter reading stdin, `source
# /dev/stdin`, a quoted path with spaces ("/my dir/sh"), or a substitution
# that names a shell (`` `which sh` ``, `$(command -v bash)`); and a
# command name that is a glob (`/bin/s?`, `/bin/[b]ash`), right after the
# pipe or after a wrapper and its options, numbers and paths (`| nohup
# /bin/s?`, `| flock /l /bin/s?`), not after another word (`| xargs ls
# *.txt`).
_TARGET = (
    r"(?:[({]\s*+)*+"
    rf"(?:(?:(?:{_PATH})?{_WRAP}\b[^|;&()\r\n]*?\s)?"
    rf"(?:(?:{_PATH})?{_SHELL}|[\"']?\$\{{?SHELL\b"
    r"|(?:source|\.)\s++(?:/dev/stdin|/dev/fd/0|/proc/self/fd/0|-)(?=\s|$|[;&|)])"
    rf"|\"[^\"\r\n]*/{_SHELL}\"|'[^'\r\n]*/{_SHELL}'"
    rf"|(?:`|\$\()[^`)|;&\r\n]*?\b{_SHELL})"
    rf"|(?:(?:{_PATH})?{_WRAP}\b(?:\s++(?:-[^\s]++|[0-9.]++|(?!-)[^\s/|;&()]*+/[^\s]*+))*\s++)?"
    rf"(?:{_PATH})?[\w.-]*+(?:[?*]|\[[^\]\s/]++\])[\w.?*\[\]-]*+(?=\s|$|[;&|)]))"
)
# An interpreter reading stdin after a pipe from a fetch that has an
# argument of its own (`curl x | ruby`, not the prose `curl or wget | ruby`).
_INTERP_TARGET = (
    r"(?:[({]\s*+)*+"
    rf"(?:(?:{_PATH})?{_WRAP}\b[^|;&()\r\n]*?\s)?(?:{_PATH})?(?:{_STDIN_INTERP})"
)
_OPEN = r"(?:\$\(|<\(|(?<![\w\]])=\(|`)"
_STARTER = rf"(?:\b{_SHELL}|\beval\b|\bsource\b|(?:^|(?<=[\s;&|(]))\.(?=\s))"
# An interpreter whose program is the fetch: a substitution as its first
# argument after options, or as the program of -c, -e, -r, -Command
# (`python3 <(curl x)`, `python3 -c "$(curl x)"`, `node -e "$(curl x)"`),
# also fed to stdin, the program it reads with no script argument
# (`python3 <<< "$(curl x)"`, `python3 - < <(curl x)`), as for shells.
# `python3 -m json.tool <(curl x)` and `python3 parse.py <(curl x)` read the
# fetch as data, and so does `python3 parse.py < <(curl x)`.
# Not right after "-": an option token (`-python3`) is never a start, so
# one start's options never run over the next (`python3 -` repeated grew
# with the square of the length).
_INTERP_RUNS = (
    rf"(?<!-)\b(?:{_INTERP}|{_PS})(?:\s++-[\w-]++)*+(?:\s++-(?=\s))?\s*+(?:<<<|<)?\s*+[\"']?{_OPEN}[^)`]*?{_FETCH}"
)
# Between the shell word and the substitution: no ; & | or line break outside
# a $(...) group, and no second shell word (its own match starts there).
_BETWEEN = (
    rf"(?:(?!{_OPEN}|{_STARTER})[^;&|\r\n]"
    r"|(?:\$\(|<\(|(?<![\w\]])=\()[^)]*+\)|`[^`]*+`)*?"
)
# Inside a substitution, the scan for the fetch stops where another shell
# word opens a substitution of its own with nothing in between that its
# match could not cross (`eval $(eval $(...`): that start finds the same
# fetch, so stopping only skips the rescan that made `eval $(` repeated
# take time with the square of its length. A backtick never stops it (it
# ends the scan anyway), nor a fetch word, ; & | ) or a line break between
# the shell word and its substitution (that start would not match).
_SUB_OPEN = r"(?:\$\(|<\(|(?<![\w\]])=\()"
_NEXT_START = rf"{_STARTER}(?:(?!{_OPEN}|{_STARTER}|{_FETCH})[^;&|\r\n)`])*?{_SUB_OPEN}"
_REMOTE_SCRIPT = (
    rf"{_FETCH}(?:(?!{_FETCH})[^\r\n])*?(?:{_PIPE}|>\()\s*+{_TARGET}"
    rf"|{_STARTER}{_BETWEEN}{_OPEN}(?:(?!{_NEXT_START})[^)`])*?{_FETCH}"
    rf"|{_FETCH}\s++[^|\s](?:(?!{_FETCH})[^\r\n])*?(?:{_PIPE}|>\()\s*+{_INTERP_TARGET}"
    rf"|{_INTERP_RUNS}"
)
# dd reads its operands in any order, and of= alone writes (`dd bs=1M
# if=/dev/zero of=/dev/sda`, `dd of=/dev/sda`). The scan stops at the next dd,
# which gets its own, so `dd ` repeated stays linear.
_DD = r"\bdd\b(?=(?:(?!\bdd\b)[^;&|\r\n])*?\s(?:if|of)=)"
# eval of a substitution that decodes base64: the command it runs is hidden
# (`eval "$(echo cm0gLXJm... | base64 -d)"`), the shell's -EncodedCommand.
_EVAL_DECODED = r"\beval\s+[\"']?(?:\$\s*\(|`)(?:(?!\beval\b)[^)`])*?\bbase64\b"
DENY_TEXT = re.compile(
    r"(rm\s+-[a-z]*r[a-z]*f|rm\s+-[a-z]*f[a-z]*r|\bsudo\b|\bmkfs\b|"
    rf"{_DD}|:\(\)\s*\{{|"
    rf"{_REMOTE_SCRIPT}|{_EVAL_DECODED}|\bdiskutil\s+erase|csrutil\s+disable)",
    re.I | re.M,
)
# Match command positions (including shell wrappers and pipelines) instead
# of blocking ordinary prose such as "please format the report". The path
# before the command is anything up to its last \ or /, except whitespace,
# shell operators, quotes and a colon after the drive (`%windir%\x\del`, a
# soft hyphen in a folder name; a URL such as https://e.x/del is not a path),
# and may start at a PowerShell environment variable (`$env:windir\system32\del`,
# `${env:windir}\del`).
# A shell is cmd, powershell or pwsh (also quoted or at a quoted path:
# `"C:\Windows\System32\cmd.exe" /c del`), %COMSPEC% or $env:ComSpec, with
# switches attached or apart (`cmd/c del`, `cmd /s/c del`, `cmd /v:on /c
# del`). A switch is never one of the command words, so `cmd /c /del x`
# reads /del as a path to del. The switches and the whitespace after them
# are possessive: what follows never starts with whitespace, so `cmd` plus
# 1,996 spaces, or `cmd/c` repeated, cannot try every split (they once took
# about 0.5 s).
# The Windows side of `curl ... | sh` and of turning protection off: built-in
# tools that run or install code straight from the web (mshta, regsvr32 /i:,
# msiexec /i URL, rundll32), the ones used to fetch it (certutil -urlcache,
# bitsadmin /transfer), and firewall, event log and backup commands that take
# protection or evidence away (also `wmic /node:x shadowcopy delete`). Each
# names the dangerous use, not the tool: `msiexec /i setup.msi` and
# `certutil -hashfile` pass. A scan stops at the next of its tools, which
# gets its own, so a text full of them stays linear.
# The call operator runs a command looked up or built at run time: `&
# (gcm Remove-Item) x`, `& ('Remove-'+'Item') x`.
# Invoke-Expression may take its argument in parentheses (`iex(iwr x)`,
# `IEX(New-Object Net.WebClient).DownloadString(x)`) or follow an assignment
# (`$x = iex (irm x)`), and a script block made from text runs it
# (`& ([scriptblock]::Create((irm x)))`).
_WIN_COMMANDS = (
    r"(?:del|erase|rd|rmdir|deltree|diskpart|shutdown|taskkill|bcdedit|cipher|remove-item|remove-itemproperty|rp|ri|rm|clear-disk|"
    r"initialize-disk|format-volume|remove-partition|remove-volume|stop-computer|restart-computer|stop-process|"
    r"invoke-expression|iex|format|sc|reg|vssadmin|wmic|takeown|clear-content|clear-item)(?:\.exe|\.com)?\b"
)
# PowerShell reads a switch after -, / or a dash look-alike (en dash, em
# dash, horizontal bar). Some of its switches take a value
# (`-ExecutionPolicy Bypass`, `-w hidden`, `-Verb RunAs`); only those take
# one here, so in `-File build.ps1 -e prod` the -e belongs to the script.
_PS_DASH = "[-/–—―]"
_PS_VALUED = (
    r"(?:ep|ex\w*+|w\w*+|v\w*+|o\w*+|if|inp\w*+|psc\w*+|config\w*+|custom\w*+|settings\w*+)"
    r"""\s++(?:"[^"\r\n]*+"|'[^'\r\n]*+'|[^\s;&|()<>"'/-][^\s;&|()<>"']*+)"""
)
# Between a shell and its switches may stand what Start-Process passes on:
# quotes, commas and @( (`Start-Process cmd -ArgumentList '/c del x'`,
# `saps powershell @('-c', 'Remove-Item x')`).
_ARGS_SEP = r"""[\s'",@(]"""
_WIN_SHELL = (
    r"(?:(?:\b(?:cmd|powershell|pwsh)(?:\.exe)?|%comspec%|\$env:comspec\b|\$\{env:comspec\})\"?"
    rf"(?:(?:{_ARGS_SEP}*+(?:-++{_PS_VALUED}|(?:-++|/)(?!{_WIN_COMMANDS})[\w:]++))++\s*+"
    rf"|(?:{_ARGS_SEP}*+(?:-++|/)[\w:]++)++\s++|\s++))"
)
# Start-Process (also its aliases saps and start), conhost (`conhost
# --headless x`), Windows Terminal (`wt -w 0 nt x`, `wt split-pane -H x`) and
# the Program Compatibility Assistant (`pcalua -a x`) start the program named
# after their own switches. A switch takes a value or none (`-WindowStyle
# Hidden`, `-FilePath x`, `-NoNewWindow`, `--headless`), and wt's new-tab or
# split-pane may come first.
# Stop a switch value before another launcher, which gets its own scan.
# A Terminal subcommand must have exactly one reading: if it could also
# be a switch value, each repeated switch/subcommand pair would double
# the number of paths tried when there is no match.
_LAUNCHER = r"(?:start-process|saps|start|conhost|wt|pcalua)"
_NOT_LAUNCHER = rf"""(?!\b{_LAUNCHER}(?:\.exe)?['"]?\s)"""
_WT_SUBCOMMAND = r"(?:new-tab|nt|split-pane|sp)(?=\s)"
_LAUNCH_VALUE = (
    rf"""(?!{_PS_DASH}|{_WT_SUBCOMMAND})"""
    rf"""(?:"(?:{_NOT_LAUNCHER}[^"\r\n])*+"|'(?:{_NOT_LAUNCHER}[^'\r\n])*+'|(?:{_NOT_LAUNCHER}[^\s;&|()<>"'@])++)"""
)
_LAUNCH_SWITCH = rf"[-–—―]{{1,2}}{_NOT_LAUNCHER}\w++(?:\s++{_LAUNCH_VALUE})?"
# cmd.exe's start also takes a window title in quotes and / switches before
# the program (`start "" /b format c: /q`, `start /wait del x`, `start /b ""
# x`); a / switch is never a value or a title, so each has one reading.
_START_SWITCH = (
    r"/(?:b|i|min|max|separate|shared|low|normal|high|realtime|abovenormal|belownormal|wait)\b\s++"
    r"""|/(?:d|node|affinity)\s++(?:"[^"\r\n]*+"|[^\s'"]++)\s++"""
)
_WIN_START = (
    rf"""\b{_LAUNCHER}(?:\.exe)?['"]?(?:\s++(?:{_LAUNCH_SWITCH}|{_WT_SUBCOMMAND}))*?\s++['"]?"""
    rf"""|\bstart\b\s++(?:{_START_SWITCH}|"[^"\r\n]*+"\s++|'[^'\r\n]*+'\s++)*+['"]?"""
)
# PowerShell runs the command on the right of an assignment (`$x =
# Remove-Item x` deletes x), and cmd.exe's call runs the command after it
# (`call del x`, `cmd /c call del x`): both start a command.
_PS_ASSIGN = r"\$(?:\{[^\r\n{}]+\}|[\w:]+)\s*+=\s*+"
_WIN_CALL = r"\bcall\s++"
# PowerShell with an encoded command, which nobody can read before it runs:
# -EncodedCommand in any shortened form (-e, -ec, -en ... -EncodedC), after
# other switches and what Start-Process passes on. pwsh also reads the switch
# after a run of dashes (`--enc`, `--EncodedCommand`).
_PS_ENCODED = rf"""{_PS_DASH}++e(?:c|n(?:c(?:o(?:d(?:ed?\w*+)?)?)?)?)?(?=[\s'",])"""
_PS_RUNS_ENCODED = (
    rf"""(?:powershell|pwsh)(?:\.exe)?['"]?{_ARGS_SEP}++"""
    rf"(?:(?!{_PS_ENCODED}){_PS_DASH}++(?:{_PS_VALUED}|[\w:]++){_ARGS_SEP}++)*+{_PS_ENCODED}"
)
# Turning Microsoft Defender off or excluding paths from it: Set-MpPreference
# with a -Disable... switch (or its d... alias: -drtm) or an -Exclusion...
# list, and Add-MpPreference -Exclusion....
_DEFENDER_OFF = (
    r"(?:set|add)-mppreference\b[^;&|\r\n]*?\s[-–—―]"
    r"(?:d\w*+|exclusion\w*+)"
)
WINDOWS_DENY_TEXT = re.compile(
    rf"""(?:^|[;&|({{'\r\n"]|{_WIN_SHELL}|{_WIN_START}|{_PS_ASSIGN}|{_WIN_CALL})\s*+"""
    r"""
        @?(?:(?:"[^"\r\n]*[\\/]|'[^'\r\n]*[\\/]|(?:[a-z]:|\$env:\w++|\$\{env:\w++\})?[^\s;&|(){}<>'":=]*[\\/]))?
        (?:
            (?:del|erase|rd|rmdir|deltree|diskpart|shutdown|taskkill|bcdedit|cipher\s+/w|
               remove-item|remove-itemproperty|rp|ri|rm|clear-disk|initialize-disk|format-volume|remove-partition|
               remove-volume|stop-computer|restart-computer|stop-process|spps|invoke-expression|iex|takeown|
               clear-content|clear-item)
               (?:\.exe)?(?=[\s/;"']|$)
          | kill\b(?:\.exe)?(?=\s++(?:-\w|\d|\$\w))
          | (?:invoke-expression|iex)\s*+\(
          | \[scriptblock\]::create\s*+\(
          | \[(?:system\.)?io\.(?:file|directory)\]::delete\s*+\(
          | &\s*+\(?\s*+(?:get-command|gcm)\b[^;&|)\r\n]*?\b(?:remove-item|ri|rm|del|erase|rd|rmdir|stop-process
              |stop-computer|restart-computer|clear-disk|initialize-disk|format-volume|remove-partition|remove-volume
              |invoke-expression|iex|format|shutdown|taskkill|bcdedit|diskpart|vssadmin|wmic|reg|sc)\b
          | &\s*+\([^)&;|\r\n]*?['"](?:remove|stop|clear|format|initialize|restart|invoke|set|add)-?['"]
          | format(?:\.com|\.exe)?\s+(?:[a-z]:|/)
          | sc(?:\.exe)?\s+delete\b
          | reg(?:\.exe)?\s+(?:delete|import|restore)\b
          | vssadmin(?:\.exe)?\s+delete\b
          | wmic(?:\.exe)?\s++shadowcopy\b[^;&|\r\n]*?\bdelete\b
          | mshta(?:\.exe)?(?=[\s/;"']|$)
          | (?:msiexec|regsvr32|rundll32|certutil|bitsadmin)(?:\.exe)?\s
            (?:(?!\b(?:msiexec|regsvr32|rundll32|certutil|bitsadmin)\b)[^;&|\r\n])*?(?:https?|ftp)://
          | certutil(?:\.exe)?\s(?:(?!\bcertutil\b)[^;&|\r\n])*?[-/](?:urlcache|verifyctl)\b
          | bitsadmin(?:\.exe)?\s(?:(?!\bbitsadmin\b)[^;&|\r\n])*?/(?:transfer|addfile)\b
          | netsh(?:\.exe)?\s+(?:advfirewall\s+set\s+(?:all|current|domain|private|public)profiles?\s+state\s+off
                                |firewall\s+set\s+opmode\s+(?:mode=)?disable)
          | set-netfirewallprofile\b[^;&|\r\n]*?-enabled\s*+:?\s*+\$?(?:false|0)\b
          | wevtutil(?:\.exe)?\s+(?:cl|clear-log)\b
          | clear-eventlog\b
          | wbadmin(?:\.exe)?\s+delete\b
          | wmic(?:\.exe)?(?:\s++/[^\s;&|]++)++\s++shadowcopy[ \t]++delete\b
          | icacls(?:\.exe)?\s++[^;&|\r\n]*?\s++/(?:deny|remove|reset|setowner|grant|restore|setintegritylevel|inheritance:r)\b
          | wmic(?:\.exe)?\s++[^;&|\r\n]*?\bcall\s++(?:stopservice|terminate|uninstall)\b
          | robocopy(?:\.exe)?\s++[^;&|\r\n]*?\s++/(?:mir|purge)\b
          | """
    + _PS_RUNS_ENCODED
    + r"""
          | """
    + _DEFENDER_OFF
    + r"""
        )
      | =\s*+(?:invoke-expression|iex)(?=[\s(])""",
    re.I | re.X,
)
# cmd.exe drops a ^ before a character: `cmd /c ^del`, `d^el` run del. A ^
# right after a quote or a slash is a regular expression's start anchor
# (grep "^del", findstr "^rm ", Select-String '^rd ', s/^del //), not an
# escape, and stays. After a bracket it is cmd's (`(^del x)` runs del).
_CARET = re.compile(r"(?<![\"'/])\^")
# cmd /c "^del x": cmd strips the quotes around the /c or /k command, then
# reads the ^ as an escape.
_CMD_QUOTE_CARET = re.compile(r"(/[cCkK]\s*+\")\^")


# cmd.exe variables: `set x=del` then `%x% file`, or with delayed expansion
# (`cmd /v:on`) `!x! file`, runs del on file. Simple `set` assignments in
# the same text are expanded before the deny check (twice, for a value that
# names another variable). An expansion that would grow past
# _CMD_EXPANDED_MAX characters is refused rather than built.
_CMD_SET = re.compile(r'(?i)\bset\s++(?:"([^"\r\n]++)"|([^&\r\n|<>]++))')
_CMD_VAR = re.compile(r"%([^%&\r\n|<>]++)%|!([^!&\r\n|<>]++)!")
_CMD_NAME = re.compile(r"[\w.$-]+")
_CMD_EXPANDED_MAX = 16_384


def _cmd_variable_text(text: str) -> str | None:
    """`text` with the cmd.exe variables it sets expanded where it uses
    them; None when the expansion would be too long to check."""
    if "set" not in text.lower():
        return text
    values: dict[str, str] = {}
    for m in _CMD_SET.finditer(text):
        body = m.group(1) if m.group(1) is not None else m.group(2)
        if "=" not in body:
            continue
        name, value = body.split("=", 1)
        name = name.strip()
        if name and _CMD_NAME.fullmatch(name):
            values[name.casefold()] = value.strip()
    if not values:
        return text
    out = text
    for _ in range(2):
        size = len(out)

        def repl(m: re.Match) -> str:
            nonlocal size
            value = values.get((m.group(1) or m.group(2) or "").strip().casefold())
            if value is None or size > _CMD_EXPANDED_MAX:
                return m.group(0)  # past the limit: stop growing, refused below
            size += len(value) - len(m.group(0))
            return value

        new = _CMD_VAR.sub(repl, out)
        if size > _CMD_EXPANDED_MAX:
            return None
        if new == out:
            break
        out = new
    return out


# PowerShell's call operator on a variable (`$c='Remove-'+'Item'; & $c`,
# upstream pull request 1303): the command it runs is whatever the variable
# holds, which the patterns above never see. It is allowed only when every
# assignment to that variable in the same text is the same plain literal
# (`$exe = 'C:\Tools\app.exe'; & $exe`); the text is then checked again
# with the value in its place. Any other value (built, read, a parameter,
# $env:, $_) denies, and so does a text that sets variables another way.
# Not a parser: a literal assigned anywhere in the text counts.
_PS_CALL_VAR = re.compile(r"&[ \t]*+\(?[ \t]*+\$(\{[^{}\r\n]++\}|[\w:]++)")
_PS_SET_VAR = re.compile(r"\$(\{[^{}\r\n]++\}|[\w:]++)[ \t]*+([-+*/%?]?=)")
# A quoted string with nothing to expand. A bare word after = is not a
# value: PowerShell runs it as a command (`$c = Read-Host`).
_PS_LITERAL = re.compile(r"""[ \t]*+(?:'([^'\r\n]*+)'|"([^"`$\r\n]*+)")[ \t]*+(?:[;}\r\n]|$)""")
_PS_SETS_OTHERWISE = re.compile(
    r"\b(?:set-variable|new-variable|sv|nv|set-item|si|foreach)\b|\[ref\]|\bvariable:"
    r"|[-–—―](?:outvariable|ov|errorvariable|ev|warningvariable|wv|informationvariable|iv|pipelinevariable|pv)\b",
    re.I,
)
_PS_SCOPES = ("global:", "script:", "local:", "private:")


def _ps_var_name(raw: str) -> str:
    name = raw[1:-1] if raw.startswith("{") else raw
    name = name.lower()
    for scope in _PS_SCOPES:
        if name.startswith(scope):
            return name[len(scope) :]
    return name


def _ps_called_text(text: str) -> str | None:
    """`text` with each `& $name` call replaced by `& value`, when every
    variable called this way has a known literal value; `text` unchanged
    when it calls no variable; None when one is called whose value is not
    known (the caller denies)."""
    calls = [m for m in _PS_CALL_VAR.finditer(text) if m.start() == 0 or text[m.start() - 1] != "&"]
    if not calls:
        return text
    if _PS_SETS_OTHERWISE.search(text):
        return None
    values: dict[str, str | None] = {}
    for m in _PS_SET_VAR.finditer(text):
        name = _ps_var_name(m.group(1))
        lit = _PS_LITERAL.match(text, m.end()) if m.group(2) == "=" else None
        value = None if lit is None else (lit.group(1) if lit.group(1) is not None else lit.group(2))
        # Two different values: which one a call sees depends on order.
        values[name] = value if values.get(name, value) == value else None
    out, at = [], 0
    for m in calls:
        value = values.get(_ps_var_name(m.group(1)))
        if value is None:
            return None
        out += [text[at : m.start()], "& ", value]
        at = m.end()
    out.append(text[at:])
    return "".join(out)


# PowerShell's call operator on a name joined from quoted pieces
# (`& ('Re'+'move-Item') x`, `& ("re"+"g") delete ...`, upstream pull request
# 1694): the patterns above read the first quote as the end of a command and
# never see the joined name. Each such call is replaced by `& name` and the
# whole text is checked again, so a name the patterns match only with its
# arguments (`reg delete`, `vssadmin delete shadows`) is still caught. Only
# plain pieces join: a double-quoted piece with ` or $ in it is not plain.
_PS_JOIN_PIECE = r"""(?:'[^'\r\n]*+'|"[^"`$\r\n]*+")"""
_PS_JOINED_CALL = re.compile(rf"&[ \t]*+\([ \t]*+({_PS_JOIN_PIECE}(?:[ \t]*+\+[ \t]*+{_PS_JOIN_PIECE})++)[ \t]*+\)")
_PS_PIECE = re.compile(r"""'([^'\r\n]*+)'|"([^"\r\n]*+)\"""")


def _ps_joined_text(text: str) -> str:
    """`text` with each `& ('a'+"b")` call replaced by `& ab`."""
    if "+" not in text or "&" not in text:
        return text
    return _PS_JOINED_CALL.sub(
        lambda m: "& " + "".join(p.group(1) or p.group(2) or "" for p in _PS_PIECE.finditer(m.group(1))),
        text,
    )


def windows_deny(text: str) -> bool:
    """WINDOWS_DENY_TEXT on the raw text, and again without cmd.exe's ^
    escapes, as the Unix check drops a backslash before a letter; then the
    same on the text with its cmd.exe variables expanded, and on the text
    with the PowerShell variables it calls (`& $c`) replaced by their
    values (_ps_called_text; a value that is not a known literal denies),
    and on the text with the names it calls joined from quoted pieces
    (`& ('Re'+'move-Item')`, _ps_joined_text). Each reading is also checked
    with an encoded-command switch's colon read as a space
    (_windows_variants)."""
    expanded = _cmd_variable_text(text)
    if expanded is None:
        return True  # too long to expand: fail closed
    called = _ps_called_text(text)
    if called is None:
        return True  # calls a variable whose value is not known: fail closed
    for t in _windows_variants((text, expanded, called, _ps_joined_text(called))):
        if WINDOWS_DENY_TEXT.search(t):
            return True
        if "^" in t and WINDOWS_DENY_TEXT.search(_CARET.sub("", _CMD_QUOTE_CARET.sub(r"\1", t))):
            return True
        if any(ch in t for ch in "^`'\"") and WINDOWS_DENY_TEXT.search(_windows_unescaped(t)):
            return True
    return False


# Invisible marks (the original project's 0.3.0 release): the format
# characters decide/local.py drops (soft hyphen, zero-width characters,
# direction marks, variation selectors) and combining marks. One before a
# command ("\u200bdel C:\x") hides it from the patterns. windows_asks reads
# text without them; windows_deny does not yet, because the Rust gate's
# parity fixture (clients/brain/gate) pins the deny verdicts of such texts.
_INVISIBLE_MARKS = (
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f"
)
_MARKS = re.compile(f"[{_INVISIBLE_MARKS}]")
# PowerShell takes a switch's value after a colon: -enc:X, -EncodedCommand:X,
# -e:X and the quoted -"enc":X run an encoded command like -enc X.
_PS_ENCODED_COLON = re.compile(
    r"""([-/–—―]++['"]?e(?:c|n(?:c(?:o(?:d(?:ed?\w*+)?)?)?)?)?['"]?):""",
    re.I,
)


def _windows_variants(texts, marks: bool = False) -> list[str]:
    """Each text, then (with `marks`) the same without invisible marks, and
    with an encoded command's colon read as a space, when that changes it.
    More readings only add matches."""
    out: dict[str, None] = {}
    for t in texts:
        out[t] = None
        if marks and _MARKS.search(t):
            t = _MARKS.sub("", t)
            out[t] = None
        if ":" in t:
            out[_PS_ENCODED_COLON.sub(r"\1 ", t)] = None
    return list(out)


# Changes that lower Microsoft Defender's protection without turning it off
# ask on a Windows client (the original project's 0.3.0 release): any
# Set-MpPreference or Add-MpPreference not already denied above
# (-MAPSReporting 0, -PUAProtection 0, -EnableControlledFolderAccess
# Disabled, -SubmitSamplesConsent NeverSend, the ...ThreatDefaultAction Allow
# switches, -AttackSurfaceReductionOnlyExclusions,
# -ControlledFolderAccessAllowedApplications), its registry policy keys
# through reg add, Set-ItemProperty or New-ItemProperty, its WMI or CIM class
# MSFT_MpPreference, and stopping or reconfiguring its service WinDefend.
WINDOWS_ASK_TEXT = re.compile(
    r"\b(?:set|add)-mppreference\b"
    r"|\breg(?:\.exe)?\s++add\b[^;&|\r\n]*windows\s*+defender"
    r"|\b(?:set|new)-itemproperty\b[^;&|\r\n]*windows\s*+defender"
    r"|\bmsft_mppreference\b"
    r"|\bsc(?:\.exe)?\s++(?:stop|config|delete)\s++windefend\b"
    r"|\b(?:stop|set|suspend)-service\b[^;&|\r\n]*\bwindefend\b"
    r"|\bnet(?:\.exe)?\s++stop\s++windefend\b",
    re.I,
)
DEFENDER_REASON = "changes Microsoft Defender's protection"


def windows_asks(text: str) -> bool:
    """WINDOWS_ASK_TEXT on the text and the readings windows_deny checks
    (cmd.exe variables, carets, quotes and backticks, invisible marks)."""
    expanded = _cmd_variable_text(text)
    for t in _windows_variants((t for t in (text, expanded) if t is not None), marks=True):
        if WINDOWS_ASK_TEXT.search(t):
            return True
        if "^" in t and WINDOWS_ASK_TEXT.search(_CARET.sub("", _CMD_QUOTE_CARET.sub(r"\1", t))):
            return True
        if any(ch in t for ch in "^`'\"") and WINDOWS_ASK_TEXT.search(_windows_unescaped(t)):
            return True
    return False


def _windows_unescaped(text: str) -> str:
    """`text` as cmd.exe and PowerShell read it past their escapes: a ^ or `
    before a line break continues the line, quotes inside or around a bare
    word vanish (d""el), cmd drops a ^ (_CARET) and PowerShell a backtick
    before a letter, digit, _ . or - (Re`move-Item, i`ex). One more reading
    for windows_deny, next to the raw and caret ones."""
    out = re.sub(r"[\^`]\r?\n", " ", text)
    out = re.sub(r"""(['"])([\w./-]*)\1""", r"\2", out)
    out = _CARET.sub("", _CMD_QUOTE_CARET.sub(r"\1", out))
    return re.sub(r"`(?=[A-Za-z0-9_.-])", "", out)


# Characters that type as Return: line feed and carriage return, Enter
# (U+0003), the other line breaks Python splits lines on (vertical tab, form
# feed, file/group/record separators, next line) and the Unicode line and
# paragraph separators.
LINE_BREAKS = frozenset("\n\r\x03\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")
# The same set inside a regex character class.
_BREAKS = "".join(re.escape(ch) for ch in sorted(LINE_BREAKS))

# Typing a command that starts another Freefall agent (public #63: under
# --live the model retyped a `freefall run --live --yes-live ...` it saw on
# screen into a terminal and pressed Return, at risk 0). Such a command asks;
# one that also turns the new agent's checks off is refused. Versions before
# the CLI took whole flag names only read `--yes` as --yes-live and `--no-c`
# as --no-confirm, so prefixes still count. A command typed in pieces is
# checked again on Return (typed_line); history recall and aliases are not
# seen here, and the acting lock (safety/acting.py) stops a second live run.
_FREEFALL_AGENT = re.compile(
    rf"""(?:\A|(?<=[\s;&|(`'"{_BREAKS}]))
        (?:
            (?:[\w.~:%$-]*[\\/])*(?:python[\d.]*|py)(?:\.exe)?['"]?(?:\s+-[\w.]+)*
            \s+-m\s+(?:freefall|freefall)(?:\.cli)?
          | (?:(?:uvx|pipx\s+run|uv\s+(?:tool\s+)?run)\s+)?
            (?:['"][^'"{_BREAKS}]*[\\/]|(?:[\w.~:%$-]*[\\/])*)(?:freefall|freefall)(?:-client)?(?:\.exe)?['"]?
        )
        \s+(?:run|serve|connect|mcp)\b""",
    re.I | re.X,
)
_COMMAND_LEAD = frozenset(" \t'\"(`")  # skipped back over before a command start (with any \s)
_COMMAND_END = re.compile(rf"[;&|`){_BREAKS}]")
# Separators inside quotes (a task text "open Notes (or Pages); then") do not
# end the command; a line break does.
_QUOTED = re.compile(rf"""'[^'{_BREAKS}]*'|"[^"{_BREAKS}]*\"""")
# --yes-live, --no-confirm and their prefixes; connect's --confirmations off
# and --confirm yes (a headless client then says yes to every confirmation).
_CHECKS_OFF = re.compile(
    r"""(?<!\S)(?:--y[\w-]*|--no-c[\w-]*|--confirmations(?:\s+|=)['"]?off\b|--confirm(?:\s+|=)['"]?yes\b)""",
    re.I,
)


def at_command_position(text: str, start: int) -> bool:
    """Whether a shell starts a new command at text[start]: the start of the
    text or of a line (any of LINE_BREAKS: each types as Return), or after
    ; & | $(, <( or >( (command or process substitution), also opening a
    subshell or backtick substitution there.
    Mid-sentence Markdown code and prose are not. Linear: one step back per
    skipped character (a regex search here grew with the square of the input)."""
    j = start
    while j > 0 and (text[j - 1] in _COMMAND_LEAD or text[j - 1].isspace()):
        j -= 1
    if j == 0 or text[j - 1] in ";&|" or text[j - 1] in LINE_BREAKS:
        return True
    if text[j - 1] in "$<>" and text[j : j + 1] == "(":
        return True
    return any(ch in LINE_BREAKS for ch in text[j:start])


# A backslash before any character that types as Return continues the command
# on the next line, so the command is read as one line.
_CONTINUATION = re.compile(rf"\\[{_BREAKS}]")


def starts_freefall_agent(text: str) -> str | None:
    """'deny' when the text runs a Freefall agent with its checks off,
    'confirm' when it runs one at all, else None."""
    found = None
    for t in dict.fromkeys(_CONTINUATION.sub("", v) for v in (text, normalize_for_deny(text))):
        masked = _QUOTED.sub(lambda q: re.sub(r"[;&|`)]", " ", q.group()), t)
        for m in _FREEFALL_AGENT.finditer(t):
            end = _COMMAND_END.search(masked, m.end())
            args = t[m.end() : end.start() if end else len(t)]
            if at_command_position(t, m.start()) and _CHECKS_OFF.search(args):
                return "deny"
            found = "confirm"
    return found


# Windows: Shift+Delete deletes files without the Recycle Bin. Closing asks
# too (CLOSE_COMBOS below), and so do Run and locking (WINDOWS_SYSTEM_COMBOS).
WINDOWS_CONFIRM_COMBOS = [{"shift", "forwarddelete"}]
# Windows only (the Win key is `cmd`): Win+R opens the Run box, which starts
# any command typed into it, and Win+L locks the PC, which ends the session the
# user is watching. Both ask, like a send.
WINDOWS_SYSTEM_COMBOS = [{"cmd", "r"}, {"cmd", "l"}]
SYSTEM_REASON = "opens Run or locks the PC"
# Quitting an app and closing a window or tab can lose unsaved work and
# whatever the window held, and the model cannot see what that is: these ask
# at any risk score, like deleting, and also with confirmations off (the
# switch is not meant to allow losing unsaved work). A chord that contains
# one asks too (cmd+shift+q logs out, cmd+option+w closes every window).
CLOSE_COMBOS = [{"cmd", "q"}, {"cmd", "w"}]
# Windows and Linux: Alt+F4 closes the window or app, Ctrl+F4 and Ctrl+W close
# a tab or document, Ctrl+Q quits (Linux apps, Firefox, Chrome).
WINDOWS_CLOSE_COMBOS = [{"option", "f4"}, {"control", "f4"}, {"control", "w"}, {"control", "q"}]
CLOSE_REASON = "quits or closes"


# $'...' as bash reads it (ANSI-C quoting). One linear scan per string, no
# regular expression: a body is read to its closing quote whatever it holds.
_ANSI_C_KEEP = re.compile(r"[\w./-]")
_ANSI_C_SIMPLE = {
    "a": 7,
    "b": 8,
    "e": 27,
    "E": 27,
    "f": 12,
    "n": 10,
    "r": 13,
    "t": 9,
    "v": 11,
    "\\": 92,
    "'": 39,
    '"': 34,
    "?": 63,
}
_HEX = frozenset("0123456789abcdefABCDEF")
_OCTAL = frozenset("01234567")
_ANSI_C_DIGITS = {"x": 2, "u": 4, "U": 8}


def _digits(text: str, i: int, allowed: frozenset, most: int) -> int:
    j = i
    while j < len(text) and j - i < most and text[j] in allowed:
        j += 1
    return j


def _ansi_c_escape(body: str, i: int) -> tuple[int | str, int]:
    r"""The escape at body[i] (a backslash) in the body of a $'...' (the
    text between its quotes): its code point, or the text bash keeps as
    written, and where the escape ends. Bash takes up to 2 hex digits after
    \x, 4 after \u, 8 after \U and 3 octal digits (keeping the low 8 bits:
    \563 is "s", \400 is NUL); \cX is toupper(X) & 0x1F (\c@ is NUL), and
    \c\ also takes a second backslash right after it; \c at the end of the
    body and an unknown escape stay as written."""
    c = body[i + 1] if i + 1 < len(body) else ""
    if c in _ANSI_C_SIMPLE:
        return _ANSI_C_SIMPLE[c], i + 2
    if c in _ANSI_C_DIGITS:
        j = _digits(body, i + 2, _HEX, _ANSI_C_DIGITS[c])
        return (int(body[i + 2 : j], 16), j) if j > i + 2 else ("\\" + c, i + 2)
    if c in _OCTAL:
        j = _digits(body, i + 1, _OCTAL, 3)
        return int(body[i + 1 : j], 8) & 0xFF, j
    if c == "c" and i + 2 < len(body):
        x = body[i + 2]
        byte = ord(x.upper()) if x.isascii() else x.encode()[0]  # C toupper on the byte
        j = i + 3
        if x == "\\" and body[j : j + 1] == "\\":
            j += 1
        return byte & 0x1F, j
    if not c:
        return "\\", i + 1
    return "\\" + c, i + 2


def _ansi_c_char(code: int) -> str:
    """A decoded escape, kept only when it is a word character, ".", "/" or
    "-"; anything else (a line break, ";", "|") reads as "_": bash keeps the
    decoded character inside the word, so it never splits the line the deny
    check reads. Code 0 is NUL, which ends what bash keeps of the string;
    bash drops a \\U escape at 0x80000000 or above."""
    if code == 0:
        return "\0"
    if code >= 0x80000000:
        return ""
    if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
        return "_"
    ch = chr(code)
    return ch if _ANSI_C_KEEP.fullmatch(ch) else "_"


def _ansi_c_body(body: str, cut: bool) -> str:
    """What bash puts in the word for the body of a $'...': escapes decoded
    and, with cut, nothing from a NUL on (su$'\\0 x'do ls runs sudo ls);
    without cut a NUL reads as "_"."""
    out: list[str] = []
    i = 0
    while i < len(body):
        if body[i] == "\\":
            value, i = _ansi_c_escape(body, i)
            piece = value if isinstance(value, str) else _ansi_c_char(value)
        else:
            piece, i = body[i], i + 1
        if piece == "\0":
            if cut:
                break
            piece = "_"
        out.append(piece)
    return "".join(out)


# Where a word starts, so a # there begins a comment: after a blank, a
# newline or one of ; & | ( ) < >, as in bash (other whitespace is part of
# the word).
_WORD_START = frozenset(" \t\n;&|()<>")


def _heredoc_word(text: str, i: int, limit: int) -> tuple[str, bool, bool, int]:
    """The here-document after `<<` at text[i]: its delimiter, whether any
    part of it is quoted (then bash expands nothing in the body), whether
    `<<-` strips leading tabs, and where the word ends."""
    strip = i < limit and text[i] == "-"
    i += strip
    while i < limit and text[i] in " \t":
        i += 1
    j = i
    while j < limit and not text[j].isspace() and text[j] not in ";&|()<>":
        j += 1
    word = text[i:j]
    quoted = any(ch in word for ch in "'\"\\")
    return word.replace("'", "").replace('"', "").replace("\\", ""), quoted, strip, j


def _line_index(text: str) -> tuple[dict[str, list[tuple[int, int]]], dict[str, list[tuple[int, int]]]]:
    """Every line's (start, end) by its text, and by its text without
    leading tabs (for `<<-`): one pass, so finding a delimiter line is a
    lookup, not a scan (nested here-documents were quadratic)."""
    exact: dict[str, list[tuple[int, int]]] = {}
    tabs: dict[str, list[tuple[int, int]]] = {}
    i, n = 0, len(text)
    while i <= n:
        j = text.find("\n", i)
        end = n if j < 0 else j
        line = text[i:end]
        exact.setdefault(line, []).append((i, end))
        tabs.setdefault(line.lstrip("\t"), []).append((i, end))
        if j < 0:
            break
        i = j + 1
    return exact, tabs


def _heredoc_end(lines, i: int, limit: int, delim: str, strip: bool) -> tuple[int, int]:
    """Where a here-document body that starts at text[i] (a line start)
    ends: the start and end of its delimiter line, both `limit` when there
    is none before it."""
    found = lines[strip].get(delim, [])
    k = bisect.bisect_left(found, (i, -1))
    if k < len(found) and found[k][1] <= limit:
        return found[k]
    return limit, limit


def _closing_backtick(text: str, i: int, limit: int) -> int:
    """The closing ` of the substitution opened at text[i]: bash finds it
    first (only a backslash escapes one), then parses what is between."""
    j = i + 1
    while j < limit and text[j] != "`":
        j += 2 if text[j] == "\\" else 1
    return min(j, limit)


def _bash_reading(text: str, cut: bool) -> str:
    r"""ansi_c_strings with quotes: $'...' decoded only where bash decodes
    it. A stack of contexts keeps it linear (no recursion): a command (the
    text, $(...) or `...`), arithmetic ($((...)), ((...))), "...", ${...}
    and a here-document body. Inside "...", ${...} and an unquoted
    here-document, bash parses $(...), `...` and ${...} again, so
    "$($'\x72'm -rf /)" runs rm; $'...' itself is decoded in a command, in
    arithmetic and in ${...} (bash's extquote), not in "..." or a
    here-document. '...' and a quoted here-document are read as written."""
    out: list[str] = []
    n = len(text)
    # [kind, closer, depth, limit, after, cases]: kind "cmd" (closer "",
    # ")" or "`"), "ar", "dq", "par" or "hd"; depth counts ( to the closer; limit is where it ends (the
    # closing ` or the end of a here-document body), after is where the
    # text goes on (past that ` or the delimiter line); cases counts open
    # `case` words, whose patterns end in a ) that closes nothing.
    stack: list[list] = [["cmd", "", 0, n, n, 0]]
    pending: list[tuple[str, bool, bool]] = []
    lines = None
    i = 0
    while True:
        while len(stack) > 1 and i >= stack[-1][3]:
            ctx = stack.pop()
            if i < ctx[4]:
                out.append(text[i : ctx[4]])
                i = ctx[4]
        if i >= n:
            break
        ctx = stack[-1]
        kind, closer, limit = ctx[0], ctx[1], ctx[3]
        c = text[i]
        if c == "\\":
            out.append(text[i : min(i + 2, limit)])
            i = min(i + 2, limit)
            continue
        if c == "`":
            close = _closing_backtick(text, i, limit)
            stack.append(["cmd", "`", 0, close, min(close + 1, limit), 0])
            out.append(c)
            i += 1
            continue
        if c == "$" and i + 1 < limit:
            nxt = text[i + 1]
            if nxt == "$":
                out.append("$$")
                i += 2
                continue
            if nxt == "(" and text.startswith("$((", i):
                stack.append(["ar", "", 0, limit, limit, 0])
                out.append("$((")
                i += 3
                continue
            if nxt == "(":
                stack.append(["cmd", ")", 0, limit, limit, 0])
                out.append("$(")
                i += 2
                continue
            if nxt == "{":
                stack.append(["par", "", 0, limit, limit, 0])
                out.append("${")
                i += 2
                continue
            if nxt == "'" and kind in ("cmd", "ar", "par"):
                j = i + 2
                while j < limit and text[j] != "'":
                    j += 2 if text[j] == "\\" else 1
                if j >= limit:
                    out.append(text[i:limit])
                    i = limit
                    continue
                out.append(_ansi_c_body(text[i + 2 : j], cut))
                i = j + 1
                continue
            if nxt == '"' and kind in ("cmd", "par"):
                i += 1  # the $ of $"..." goes: the string reads like "..."
                continue
        if kind == "dq":
            if c == '"':
                stack.pop()
        elif kind == "par":
            if c == "}":
                stack.pop()  # bash ends ${...} at the first }: a bare { does not nest
            elif c == '"':
                stack.append(["dq", "", 0, limit, limit, 0])
            elif c == "'":
                # Paired even inside "${...}" (bash 5.2: "${x:-'}'}" is '}').
                j = text.find("'", i + 1, limit)
                j = limit if j < 0 else j + 1
                out.append(text[i:j])
                i = j
                continue
        elif kind == "ar":
            if c == "(":
                ctx[2] += 1
            elif c == ")" and ctx[2]:
                ctx[2] -= 1
            elif c == ")":
                stack.pop()
                end = i + 2 if text.startswith("))", i) else i + 1
                out.append(text[i:end])
                i = end
                continue
        elif kind == "cmd":
            if c == "'":
                j = text.find("'", i + 1, limit)
                j = limit if j < 0 else j + 1
                out.append(text[i:j])
                i = j
                continue
            word = i == 0 or text[i - 1] in _WORD_START
            if c == '"':
                stack.append(["dq", "", 0, limit, limit, 0])
            elif c == "(" and text.startswith("((", i) and word:
                stack.append(["ar", "", 0, limit, limit, 0])
                out.append("((")
                i += 2
                continue
            elif c == "(" and closer == ")":
                ctx[2] += 1
            elif c == ")" and closer == ")" and ctx[2]:
                ctx[2] -= 1
            elif c == ")" and closer == ")" and not ctx[5]:
                stack.pop()
            elif word and text.startswith("case", i) and text[i + 4 : i + 5].isspace():
                ctx[5] += 1
            elif (
                word and text.startswith("esac", i) and text[i + 4 : i + 5] in ("", " ", "\t", "\n", ";", "&", "|", ")")
            ):
                ctx[5] = max(ctx[5] - 1, 0)
            elif c == "#" and word:
                j = i
                while j < limit and text[j] not in LINE_BREAKS:
                    j += 1
                out.append(text[i:j])
                i = j
                continue
            elif c == "<" and text.startswith("<<", i) and not text.startswith("<<<", i):
                delim, quoted, strip, j = _heredoc_word(text, i + 2, limit)
                if delim:
                    pending.append((delim, quoted, strip))
                out.append(text[i:j])
                i = j
                continue
            elif c == "\n" and pending:
                out.append(c)
                i += 1
                delim, quoted, strip = pending.pop(0)
                if lines is None:
                    lines = _line_index(text)
                body_end, line_end = _heredoc_end(lines, i, limit, delim, strip)
                if quoted:
                    out.append(text[i:line_end])
                    i = line_end
                else:
                    stack.append(["hd", "", 0, body_end, line_end, 0])
                continue
        out.append(c)
        i += 1
    return "".join(out)


def ansi_c_strings(text: str, quotes: bool = True, cut: bool = True) -> str:
    r"""Every $'...' replaced with what bash puts in the word (_ansi_c_body),
    and $"..." read like "..." ($"sh" runs sh). Characters typed as they are
    stay as they are; a $' with no closing quote leaves the rest as written.
    A body ends at the first ' that no backslash escapes.

    With quotes, only where bash decodes one (_bash_reading): not inside
    '...', "...", a comment or a here-document, or after \$ or $$, but again
    inside $(...), `...` and ${...} wherever they stand (grep 'a$' f \0;
    sudo ls runs sudo ls, echo "$($'\x72'm -rf /)" runs rm). Without quotes,
    every $' starts one. With cut, a NUL drops the rest of its string.
    Linear: every character is read once."""
    if quotes:
        return _bash_reading(text, cut)
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        nxt = text[i + 1] if c == "$" and i + 1 < n else ""
        if nxt == '"':
            i += 1  # the $ of $"..." goes: the string reads like "..."
            continue
        if nxt != "'":
            out.append(c)
            i += 1
            continue
        j = i + 2
        while j < n and text[j] != "'":
            j += 2 if text[j] == "\\" else 1
        if j >= n:
            out.append(text[i:])
            break
        out.append(_ansi_c_body(text[i + 2 : j], cut))
        i = j + 1
    return "".join(out)


# main's reading of $'...' before #340 (#321), kept as it was: \xHH and
# octal escapes in a body of word characters, ".", "/" and "-", cut at a
# NUL. normalize_for_deny checks it with the others, so the gate is never
# laxer than that reading.
_ANSI_C_V1 = re.compile(r"\$'((?:[\w./-]|\\x[0-9a-fA-F]{1,2}+|\\[0-7]{1,3}+)*+)'")
_ANSI_C_V1_ESCAPE = re.compile(r"\\x([0-9a-fA-F]{1,2})|\\([0-7]{1,3})")


def _ansi_c_v1_char(m: re.Match) -> str:
    ch = chr(int(m.group(1), 16) if m.group(1) else int(m.group(2), 8))
    return ch if ch == "\0" or _ANSI_C_KEEP.fullmatch(ch) else "_"


def ansi_c_strings_v1(text: str) -> str:
    """main's $'...' reading before #340 (see _ANSI_C_V1)."""
    return _ANSI_C_V1.sub(lambda m: _ANSI_C_V1_ESCAPE.sub(_ansi_c_v1_char, m.group(1)).split("\0", 1)[0], text)


def ansi_c_spells_command(text: str) -> bool:
    r"""Whether a $'...' anywhere in the text (also inside quotes) has a
    \x, \u, \U or octal escape that decodes to an ASCII letter or digit, the
    stuff of a command name, as in $'\x73'udo. Such text asks (text_rules).
    Escapes for quotes, punctuation, whitespace and colours do not:
    $'It\x27s', cut -d $'\x3a', $'\n', $'\x1b[31m'. Linear: the quote of
    the next $' always ends the body before it, so each character is read
    once."""
    n = len(text)
    i = text.find("$'")
    while i >= 0:
        j = i + 2
        while j < n and text[j] != "'":
            if text[j] != "\\":
                j += 1
                continue
            if j + 1 < n and text[j + 1] in "xuU01234567":
                value, j = _ansi_c_escape(text, j)
                if isinstance(value, int) and value < 0x80 and chr(value).isalnum():
                    return True
            else:
                j += 2
        i = text.find("$'", max(j - 1, i + 2))
    return False


# text_rules asks before text with such an escape (ansi_c_spells_command).
ESCAPED_REASON = "types text spelled in escape codes"


# normalize_for_deny joins its readings with this: a line break ends each
# command and the ";" keeps \s in a rule from spanning two readings.
READINGS_SEP = "\n;\n"


def join_continuations(text: str) -> str:
    """The text as the shell reads it after a backslash before a line break:
    both gone, the lines joined with nothing between them (`su\\` Return `do`
    is `sudo`). Any character that types as Return counts, and so does CR LF."""
    return _CONTINUATION.sub("", re.sub(r"\\\r\n", "", text))


def normalize_for_deny(text: str) -> str:
    """Undo shell obfuscation for the deny check only; the typed text is unchanged."""
    out = re.sub(r"\$\{IFS\}|\$IFS", " ", text)
    # A backslash before a line break continues the command on the next line.
    # The shell joins the two with nothing between them; this keeps a space,
    # and text_rules also checks the text joined the shell's way
    # (join_continuations), so "su\" Return "do ls" reads as "sudo ls" while
    # "sudo \" Return "ls" still reads as sudo.
    out = re.sub(r"\\\r?\n", " ", out)
    # Quotes inside or around a bare word vanish in the shell: ba''sh,
    # b"a"sh, 'sh' and $'curl' run bash, sh and curl. $'...' is read as bash
    # reads it (ansi_c_strings): $'\x73h', $'\163h', $'sh' and $'\563h'
    # run sh, and a NUL drops the rest of that string. Each way of reading
    # it (following bash's quoting or not, with the NUL cut or not) is
    # checked: the result joins the distinct readings (READINGS_SEP), so
    # reading it another way can only add a deny.
    # main's reading before #340 (ansi_c_strings_v1) comes first and as it
    # was, so this is never laxer than main.
    readings = dict.fromkeys(
        [ansi_c_strings_v1(out)]
        + [ansi_c_strings(out, q, c) for q, c in ((True, True), (True, False), (False, True), (False, False))]
    )
    done = []
    for r in readings:
        done.append(_unquoted(r))
    # One more reading of each: what the shell expands away (_shell_expanded),
    # before and after the quotes go ("rm$@" and {'rm',-rf} both run rm).
    done += [x for r in readings for x in (_unquoted(_shell_expanded(r)), _shell_expanded(_unquoted(r)))]
    return READINGS_SEP.join(dict.fromkeys(done))


def _unquoted(r: str) -> str:
    r = re.sub(r"""(['"])([\w./-]*)\1""", r"\2", r)
    # The shell drops a backslash before a letter or digit: s\udo runs sudo.
    return re.sub(r"\\(?=[A-Za-z0-9])", "", r)


# $@ and $* (also ${@}, ${*}) expand to nothing when the shell has no
# positional parameters, as in an interactive terminal: rm$@ -rf runs rm -rf.
_EMPTY_PARAMS = re.compile(r"\$(?:[@*]|\{[@*]\})")
# Brace expansion: {rm,-rf} is the two words rm -rf. Only a group of plain
# words (letters, digits, . / = -) is expanded; its items hold no comma or
# brace, so a group that never closes is scanned once.
_BRACE_GROUP = re.compile(r"\{([^{}\r\n,]++(?:,[^{}\r\n,]++)++)\}")
_BRACE_ITEM = re.compile(r"[\w./=-]+")


def _brace_words(m: re.Match) -> str:
    parts = m.group(1).split(",")
    return " ".join(parts) if all(_BRACE_ITEM.fullmatch(p) for p in parts) else m.group(0)


def _shell_expanded(text: str) -> str:
    """`text` with what an interactive shell expands away dropped and its
    simple brace groups expanded. An extra reading for normalize_for_deny:
    it never replaces one."""
    return _BRACE_GROUP.sub(_brace_words, _EMPTY_PARAMS.sub("", text))


def normalize_for_deny_v1(text: str) -> str:
    """normalize_for_deny as main had it before #340, with only main's
    $'...' reading: a test checks the gate never denies less than this."""
    out = re.sub(r"\\\r?\n", " ", re.sub(r"\$\{IFS\}|\$IFS", " ", text))
    out = re.sub(r"""(['"])([\w./-]*)\1""", r"\2", ansi_c_strings_v1(out))
    return re.sub(r"\\(?=[A-Za-z0-9])", "", out)


# Move to Trash, Empty Trash, delete immediately: deleting files.
CONFIRM_COMBOS = [
    {"cmd", "delete"},
    {"cmd", "shift", "delete"},
    {"cmd", "option", "delete"},
]
# Send shortcuts: Cmd+Return sends in Mail replies, Messages, Slack, Gmail and
# Outlook; Cmd+Shift+D is Mail's Send. Windows and Linux: Ctrl+Enter (Outlook,
# Gmail, Teams) and Alt+S (Outlook).
SEND_COMBOS = [{"cmd", "return"}, {"cmd", "shift", "d"}]
WINDOWS_SEND_COMBOS = [{"control", "return"}, {"option", "s"}]
# Keys that act on whatever has keyboard focus: Space and Return press a
# focused button. They are risk-checked, and the name floor reads the focused
# element (the table element of the last `focus #N` / `type #N`, and the
# client's `ax_focus` report).
FOCUS_KEYS = {"return", "space"}
SAFE_KEYS = {"up", "down", "left", "right", "tab", "escape", "pageup", "pagedown", "home", "end"}


# Text inputs as the clients report them (macOS AX roles; "field", "combobox"
# and "document" from Windows UIA and Linux AT-SPI). Return in one can send a
# message, submit a form or post: a chat composer is a text area like any
# other (dev #353).
TEXT_INPUT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox", "field", "combobox", "document"}
# Single-line inputs, where a search or address field's Return only searches
# or opens the address. A text area or document is never one of these.
SINGLE_LINE_ROLES = {"AXTextField", "AXSearchField", "AXComboBox", "field", "combobox"}
# Browser address bars, by their exact identifier or exact accessible name,
# never by a word in a label ("Email address" and "Search notes" are form
# fields): Safari's and Firefox's identifiers, the Chromium browsers' name,
# and Firefox's placeholder. Compared lowercase.
ADDRESS_BAR_IDS = frozenset({"web_browser_address_and_search_field", "urlbar-input"})
ADDRESS_BAR_NAMES = frozenset({"address and search bar", "search or enter address"})


def presses_return(cmd: Command) -> bool:
    """`press` or `hold` of Return, with or without modifiers (Enter is the
    same key: commands.py maps it to return)."""
    if cmd.verb == "press":
        return "return" in cmd.args["keys"]
    return cmd.verb == "hold" and cmd.args.get("key") == "return"


def search_or_address_field(el: dict) -> bool:
    """A real search field (AXSearchField: the Mac client reports a text
    field with that subrole under this role) or a browser's address bar
    (ADDRESS_BAR_IDS, ADDRESS_BAR_NAMES): its Return searches or loads, it
    does not send. A field merely named like one ("Email address", "Search
    notes") is a form field and asks."""
    role = str(el.get("role") or "")
    if role == "AXSearchField":
        return True
    if role not in SINGLE_LINE_ROLES:
        return False
    ident = el.get("id")
    if isinstance(ident, str) and ident.strip().lower() in ADDRESS_BAR_IDS:
        return True
    return any(n.lower() in ADDRESS_BAR_NAMES for n in element_names(el))


# Windows (UI Automation through the Rust client): there is no search role, so
# a single-line field is a search box by what it calls itself. Its name or
# automation id starts the field as a search: Start and taskbar search
# ("Search box", "Type here to search", id SearchTextBox), File Explorer's
# ("Search Downloads", id SearchEditBox), Settings' ("Search box, Find a
# setting"), an app's "Search". A name or id with a risk word in it (send,
# post, reply, pay, password...) never counts. "Address" alone is a form
# field anywhere but File Explorer, whose address bar is named "Address"
# (an Edit with automation id 41477 on Windows 10 and 11).
WINDOWS_SEARCH_NAME = re.compile(r"(?i)^(search\b.*|type here to search\b.*)$")
WINDOWS_SEARCH_ID = re.compile(r"(?i)search")
WINDOWS_FILE_MANAGERS = frozenset({"explorer"})
WINDOWS_ADDRESS_NAME = re.compile(r"(?i)^address( bar)?(:.*)?$")
WINDOWS_ADDRESS_IDS = frozenset({"41477"})


def windows_app(app: str | None) -> str:
    """The process name a Windows client reports for the app in front
    (`frontmost_bundle`), as the lists here spell it: lowercase, without a
    folder or ".exe" ("C:\\Windows\\notepad.exe" and "Notepad.exe" are notepad)."""
    name = (app or "").strip().replace("/", "\\").rsplit("\\", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def windows_single_line(el: dict) -> bool:
    """A field or combo box the client did not report as multi-line."""
    return str(el.get("role") or "") in ("field", "combobox") and el.get("multiline") is not True


def windows_search_field(el: dict, app: str | None = None) -> bool:
    """A Windows single-line search box or address bar: Return there searches,
    opens the address or starts the app the Start menu found. A browser's
    address bar is matched by search_or_address_field already."""
    if not isinstance(el, dict) or not windows_single_line(el):
        return False
    if search_or_address_field(el):
        return True
    ident = el.get("id")
    ident = ident.strip() if isinstance(ident, str) else ""
    names = [n for n in element_names(el) if n != ident]
    # An id's words may run together (sendSearchQuery): split them first.
    if any(risky(n) for n in names) or (ident and risky(re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[-.]", " ", ident))):
        return False
    if any(WINDOWS_SEARCH_NAME.match(n) for n in names) or (ident and WINDOWS_SEARCH_ID.search(ident)):
        return True
    if windows_app(app) in WINDOWS_FILE_MANAGERS:
        return ident in WINDOWS_ADDRESS_IDS or any(WINDOWS_ADDRESS_NAME.match(n) for n in names)
    return False


# Document and editor apps (macOS bundle ids, lowercase), where Return in a
# multi-line text area or document starts a new line: how people type in
# Notes or an editor. Exact ids, never a prefix: a vendor also ships chat apps.
# Browsers, mail and chat apps are never here; Return in their text areas may
# send. Terminal apps are left out: Return runs the line, and the gate's
# terminal rules see only the part the agent typed. Windows has its own lists
# by process name (WINDOWS_EDITOR_APPS); Linux reports no app the gate can
# trust, so nothing there is exempt.
#
# Document apps: any text area or document, unless it or what is around it
# reads like a chat or a terminal.
DOCUMENT_APPS = frozenset(
    {
        "com.apple.notes",
        "com.apple.textedit",
        "com.apple.iwork.pages",
        "com.microsoft.word",
        "md.obsidian",
        "net.shinyfrog.bear",
    }
)
# Code editors also hold AI chat and prompt boxes (Cursor's agent, VS Code's
# chat, Copilot Chat, JetBrains AI) and terminals (sudo, ssh), all text areas
# too. Only the code editor itself, named as one (CODE_EDITOR_AREA), is
# exempt; anything else in these apps asks.
CODE_EDITOR_APPS = frozenset(
    {
        "com.apple.dt.xcode",
        "com.microsoft.vscode",
        "com.todesktop.230313mzl4w4u92",  # Cursor
        "com.jetbrains.intellij",
        "com.jetbrains.intellij.ce",
        "com.jetbrains.pycharm",
        "com.jetbrains.pycharm.ce",
        "com.jetbrains.webstorm",
        "com.jetbrains.goland",
        "com.jetbrains.clion",
        "com.jetbrains.rider",
        "com.jetbrains.rubymine",
        "com.jetbrains.phpstorm",
        "com.jetbrains.datagrip",
        "com.jetbrains.rustrover",
        "com.sublimetext.3",
        "com.sublimetext.4",
    }
)
EDITOR_APPS = DOCUMENT_APPS | CODE_EDITOR_APPS
# The same on Windows, by process name (windows_app: lowercase, no ".exe"),
# as the Windows client reports the app in front. Mail (outlook, thunderbird),
# chat (teams, slack, discord, whatsapp), browsers and shells (cmd,
# powershell, pwsh, windowsterminal, conhost, wsl) are never here: Return in a
# shell runs the line, as in Terminal on a Mac, and asks.
WINDOWS_DOCUMENT_APPS = frozenset(
    {
        "notepad",
        "wordpad",
        "write",
        "winword",
        "excel",
        "powerpnt",
        "onenote",
        "notepad++",
    }
)
WINDOWS_CODE_EDITOR_APPS = frozenset(
    {
        "code",
        "code - insiders",
        "cursor",
        "devenv",  # Visual Studio
        "sublime_text",
        "idea64",
        "pycharm64",
        "webstorm64",
        "goland64",
        "clion64",
        "rider64",
        "rubymine64",
        "phpstorm64",
        "datagrip64",
        "rustrover64",
    }
)
WINDOWS_EDITOR_APPS = WINDOWS_DOCUMENT_APPS | WINDOWS_CODE_EDITOR_APPS
MULTILINE_ROLES = {"AXTextArea", "document"}
# How a code editor's own text area names itself: Xcode's "Source Editor",
# VS Code's and Cursor's "Editor content; ...", JetBrains' "Editor for
# <file>". At the start of its name; anything else is unsure, and asks.
CODE_EDITOR_AREA = re.compile(r"(?i)^(source editor|editor content|editor for)\b")
# Windows adds Visual Studio's and Notepad's "Text Editor".
WINDOWS_CODE_EDITOR_AREA = re.compile(r"(?i)^(source editor|editor content|editor for|text editor)\b")
# A chat or prompt box (an AI chat panel, a comment thread): Return sends.
CHAT_LIKE = re.compile(
    r"(?i)\b(chat|message|reply|comment|ask|prompt|agent|composer|copilot|assistant|send|question|post|write|input)"
)
# A terminal view (an editor's built-in terminal, a debug console): Return
# runs the line, as in Terminal.app.
TERMINAL_LIKE = re.compile(r"(?i)\b(terminal|console|shell|bash|zsh|fish|powershell|pwsh|cmd|ssh|tty)\b")


def element_surroundings(el: dict) -> list[str]:
    """Its names and what is around it: the nearest named ancestor, the
    dialog, layer or (client focus) context it sits in."""
    out = element_names(el)
    for k in ("ancestor", "dialog", "layer", "context"):
        v = el.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    return out


# Word's page as the Windows client names it. The search boxes and address
# lines of Word's own dialogs can be documents too ("Find what:"), so the role
# is not enough; a page with any other name (another language) asks.
WORD_PAGE = re.compile(r"(?i)^page \d+ content$")


def word_page(el: dict) -> bool:
    """The page of a Word document, in no dialog."""
    names = element_names(el)
    return (
        str(el.get("role") or "") == "document"
        and bool(names)
        and all(WORD_PAGE.match(n) for n in names)
        and not element_dialog(el)
    )


def editor_text_area(el: dict, app: str | None, platform: str | None = None) -> bool:
    """A multi-line text area or document where Return starts a new line:
    in a document app (`app` is its bundle id, on Windows its process name),
    any one; in a code editor, only the editor itself, named as one. Never
    one that, or whose surroundings, read like a chat, a prompt or a
    terminal. On Windows a multi-line area is a document, or a field the
    client reports as multi-line; a code editor's own area may also be a
    field named as one (VS Code's "Editor content" is a Chromium text box)."""
    role = str(el.get("role") or "")
    if platform == "windows":
        app = windows_app(app)
        if app not in WINDOWS_EDITOR_APPS:
            return False
        code = app in WINDOWS_CODE_EDITOR_APPS
        named = any(WINDOWS_CODE_EDITOR_AREA.search(n) for n in element_names(el))
        multiline = role == "document" or (role == "field" and (el.get("multiline") is True or (code and named)))
    else:
        app = (app or "").lower()
        if app not in EDITOR_APPS:
            return False
        code = app in CODE_EDITOR_APPS
        named = any(CODE_EDITOR_AREA.search(n) for n in element_names(el))
        multiline = role in MULTILINE_ROLES
    if not multiline:
        return False
    around = [n.replace("_", " ") for n in element_surroundings(el)]  # "terminal_output" is a terminal
    if any(CHAT_LIKE.search(n) or TERMINAL_LIKE.search(n) for n in around):
        return False
    return named if code else True


def return_may_send(el: object, app: str | None = None, platform: str | None = None) -> bool:
    """A text input whose Return can send or submit: every text input but a
    single-line search or address field and, with `app` (the bundle id of the
    app it is in; on Windows its process name), a text area or document in an
    editor app. `platform` "windows" reads Windows search boxes and editor
    apps (windows_search_field, WINDOWS_EDITOR_APPS); anything else reads
    them as on macOS."""
    if not isinstance(el, dict):
        return False
    if str(el.get("role") or "") not in TEXT_INPUT_ROLES or search_or_address_field(el):
        return False
    if platform == "windows" and windows_search_field(el, app):
        return False
    return not editor_text_area(el, app, platform)


def writes_document(cmd: Command, targets: Sequence[dict], app: str | None, platform: str | None) -> bool:
    """Plain text typed into the page of a Word document on Windows: every
    element it may land on is that page, and the text holds no control
    character but line breaks. Nothing in it can send, pay or delete.

    Word only. A file open in Notepad may be one that runs (x.bat), and the
    client does not send the window's title, so nobody here can tell; a line
    typed in Excel may be a formula that sends (=WEBSERVICE)."""
    if platform != "windows" or cmd.verb != "type" or windows_app(app) != "winword":
        return False
    return bool(targets) and all(word_page(el) for el in targets) and leaves_field_at(cmd.args["text"]) < 0


def rests_on_document(cmd: Command, targets: Sequence[dict], app: str | None, platform: str | None) -> bool:
    """A Space, Return or text on Windows that may run only because it lands
    in the document of `app`: anywhere else the same line asks."""
    if platform != "windows" or not presses_focus(cmd):
        return False
    return any(editor_text_area(el, app, platform) for el in targets)


def may_open_late(cmd: Command, target: object = None, one_app: bool = False) -> bool:
    """A line that can open a menu or a dialog the client's next focus report
    may come too early to show: Alt, a function key, a chord with Ctrl or Alt
    (F12 and Ctrl+P in Word), or a click or press on anything but text.
    `target` is the element it lands on. When that is unknown it counts only
    where the session is bound to one app (`one_app`), as line breaks run
    there without a look at the window in front."""
    pressed = cmd.verb in ("click", "el_press", "drag", "double") or (
        cmd.verb == "release" and cmd.args.get("key") in ("mouse", "all")
    )
    if pressed:
        if not isinstance(target, dict):
            return one_app
        return element_role(target) not in ("field", "document") or (one_app and cmd.verb == "double")
    if cmd.verb == "press":
        keys = set(cmd.args["keys"])
    elif cmd.verb == "hold":
        keys = {cmd.args.get("key")}
    else:
        return False
    return bool(keys & {"option", "control"}) or any(re.fullmatch(r"f\d+", str(k)) for k in keys)


def is_focus_key(cmd: Command) -> bool:
    """`press` or `hold` of Space or Return: it presses whatever has focus."""
    if cmd.verb == "press":
        return bool(set(cmd.args["keys"]) & FOCUS_KEYS)
    return cmd.verb == "hold" and cmd.args.get("key") in FOCUS_KEYS


MODIFIER_KEYS = {"cmd", "control", "option", "shift", "fn"}
CHORD_MODIFIERS = {"cmd", "control", "option"}


MULTILINE_REASON = "multiline text presses Return"


def has_line_break(text: str) -> bool:
    return any(ch in LINE_BREAKS for ch in text)


def presses_focus(cmd: Command) -> bool:
    """Space or Return reaching whatever has focus: `press`/`hold` of the
    key, or typed text with a space or a line break in it."""
    if is_focus_key(cmd):
        return True
    return cmd.verb in TEXT_VERBS and (" " in cmd.args["text"] or has_line_break(cmd.args["text"]))


def leaves_field_at(text: str) -> int:
    """Where typed text can first move focus out of the field, or -1: Tab,
    backtab (U+0019), Escape and every other control character but a line
    break (a line break presses the focused element; it is checked apart)."""
    for i, ch in enumerate(text):
        if ch not in LINE_BREAKS and unicodedata.category(ch) == "Cc":
            return i
    return -1


def _tab_then_press(text: str) -> bool:
    i = leaves_field_at(text)
    return i >= 0 and (" " in text[i:] or has_line_break(text[i:]))


# The line typed since the last Return. A command typed in pieces (`type
# "freefall run "`, `type "--live --yes-live"`, `press return`) passes each
# piece's check, so the Return that runs it checks the whole line again against
# the deny and agent rules. One record per session (TypedLine), so it spans
# the session's tasks and direct commands, clicks and focus changes (the gate
# cannot see what a click did to it); any Return ends it, also one in another
# field. A lone Delete drops its last character. Not seen: other erase and
# reorder keys, shell continuation lines, history recall, pasted text
# (docs/safety.md). A line longer than the cap keeps its tail and its Return
# asks.
TYPED_LINE_CAP = 4000
TYPED_LINE_NOTE = " (the whole typed line)"
# Control+M is a carriage return and Control+J a line feed in a terminal: both
# run the line like Return.
RETURN_CHORDS = [{"control", "m"}, {"control", "j"}]


@dataclass
class TypedLine:
    """Text typed since the last Return. Shared by reference: the server's
    gates all hold their session's one, like its held keys."""

    text: str = ""
    overflow: bool = False


def line_after(text: str) -> str | None:
    """The text after its last line break that ends a line, or None when no
    line ends in it. A backslash before the break continues the line."""
    for i in range(len(text) - 1, -1, -1):
        if text[i] in LINE_BREAKS and not (i > 0 and text[i - 1] == "\\"):
            return text[i + 1 :]
    return None


def _unside(k: str) -> str:
    """rightcmd -> cmd (a right-hand modifier counts as the modifier)."""
    return k.removeprefix("right") if k.startswith("right") and k != "right" else k


def typed_key(ch: str) -> str:
    """The key a typed character goes down as, for chords under held keys."""
    if ch in LINE_BREAKS:
        return "return"
    return {" ": "space", "\t": "tab"}.get(ch, ch.lower())


# Navigation / clipboard / view combos that cannot send, delete or buy anything.
SAFE_COMBOS = [
    {"cmd", "l"},
    {"cmd", "t"},
    {"cmd", "f"},
    {"cmd", "c"},
    {"cmd", "a"},
    {"cmd", "z"},
    {"cmd", "space"},
    {"cmd", "tab"},
    {"cmd", "shift", "t"},
    {"cmd", "r"},
    {"cmd", "["},
    {"cmd", "]"},
    {"cmd", "="},
    {"cmd", "+"},
    {"cmd", "-"},
    {"shift", "tab"},
    {"cmd", "shift", "tab"},
    {"control", "tab"},
    {"control", "shift", "tab"},
]
# Windows and Linux use these (the session's platform; ctrl is "control",
# alt "option", the Windows or Super key "cmd" after normalize_key).
WINDOWS_SAFE_COMBOS = [{"control", key} for key in ("l", "t", "f", "c", "a", "z", "r", "tab", "=", "+", "-")] + [
    {"shift", "tab"},
    {"option", "tab"},
    {"control", "shift", "tab"},
    {"control", "shift", "t"},
]
CHECK_VERBS = {"click", "double", "drag", "type", "press", "el_press", "el_type", "open"}
# Element commands are gated like the pixel commands they replace: `press #N`
# like a click (always risk-checked, with the element's role and name in the
# question), `type #N "..."` like type (deny rules too). `focus #N` only moves
# keyboard focus inside the target app, like a move: no risk check.
TEXT_VERBS = {"type", "el_type"}

# Fast path (first tier). Pressing an ordinary text field by its element id
# only moves focus, and one line typed into it by id cannot send, delete or
# pay: Return, a send shortcut or a button press does that, and those are
# checked on their own. Element commands only: the client re-reads the
# element before acting, while a pixel click can land on an unnamed button
# inside a field, a truncated table can mislead the hit test, and a page can
# fake a text role. AXTextArea is left out (documents, terminals, code
# editors), and so is AXComboBox (a select-style combo box picks an option,
# such as Delete, from one typed letter).
FAST_INPUT_ROLES = {"AXTextField", "AXSearchField"}
FAST_VERBS = {"el_press", "el_type"}
# A fast line goes to the client with `ax_only`: if the field refuses AX
# focus, the client refuses the line with this error instead of clicking or
# typing at the element's centre, and the brain checks it the normal way.
AX_FOCUS_FAILED = "ax_focus_failed"
# Names of fields that take credentials, payment, identity or recovery
# details. Matched as substrings of every `readings()` copy of every name
# (normalized, casefolded, marks stripped, lookalike letters as Latin), so a
# compound like Kartennummer or Bestätigungscode matches its stem. Broad on
# purpose: a false match only costs one decider call.
_SENSITIVE_LATIN = (
    # password, user name, sign-in, email, account
    "pass|pwd|kennw|wachtw|hasł|hasl|contrase|senha|mot de passe|mdp|parola|"
    "user|benutzer|utilisateur|usuari|utilizador|utente|gebruiker|użytkown|uzytkown|nutzer|"
    "login|log in|logon|sign in|signin|anmeld|einlogg|identifiant|connexion|inloggen|accedi|"
    "mail|courriel|correo|account|konto|compte|cuenta|conta|conto|rekening|"
    # card, card security code, bank
    "card|karte|karten|carte|tarjeta|cartão|cartao|carta|kaart|karta|karty|"
    "cvv|cvc|csc|cvn|cid|cryptogramme|prüfziffer|pruefziffer|iban|swift|routing|sort code|bank|"
    # codes: OTP, verification, security
    "code|codice|código|codigo|kod|otp|one-time|one time|einmal|"
    "verif|bestätig|bestatig|vérif|weryfik|controll|"
    "secur|sécur|segur|sicher|sicur|beveilig|bezpiecz|"
    "token|secret|geheim|segredo|secreto|private|privat|privé|privad|"
    # crypto wallet recovery
    "seed|recover|recuper|récupér|wiederherst|herstel|odzysk|ripristin|phrase|mnemonic|wallet|"
    # card expiry and holder
    "expir|ablauf|gültig|gultig|verval|vencim|caducid|validade|scadenz|ważno|wazno|"
    "valid thru|valid until|mm/yy|mm / yy|mm/aa|mm/jj|"
    "holder|inhaber|titulaire|titular|titolare|kaarthouder|posiadacz|"
    # digit and OTP-style boxes
    "digit|ziffer|chiffre|dígito|digito|cifra|cijfer|cyfr|"
    # phone, address, identity, numbers
    "phone|telefon|téléphone|teléfono|telefone|telefoon|mobil|handy|cell|"
    "address|adress|adresse|direcci|endereç|endereco|indirizz|adres|"
    "birth|geburt|naissance|nacimiento|nascimento|urodz|"
    "passport|passeport|pasaporte|reisepass|paszport|"
    "social security|ssn|steuer|fiscal|tax|nif|cpf|dni|pesel|"
    "number|nummer|numéro|número|numero|numer|"
    # payment
    "credit|crédit|crédito|kredit|debit|débit|billing|payment|zahlung|paiement|pago|pagamento|pagament|płatn|platn|"
    "auth|2fa|mfa|two-factor|two factor|"
    # more Latin-script languages: password (es clave, tr şifre, id sandi,
    # sv lösenord, fi salasana, cs/sk heslo, hu jelszó, vi mật khẩu), card
    # (tr kart, id kartu, vi thẻ), German bank code (BLZ), security
    # questions (maiden name, answer, respuesta, Antwort, réponse)
    "clave|sifre|şifre|sandi|losenord|lösenord|salasana|heslo|jelsz|mat khau|mật khẩu|"
    "kart|kartu|thẻ|blz|maiden|answer|respuesta|antwort|reponse|réponse"
)
_SENSITIVE_OTHER = (
    # ru
    "карт|код|пароль|парол|пин|пошт|пользоват|логин|учетн|учётн|почт|счет|счёт|банк|телефон|адрес|номер|"
    "подтвержд|провер|безопасн|срок|действ|держател|владел|восстанов|фраз|секрет|ключ|оплат|платеж|платёж|"
    # ar
    "بطاق|رمز|كود|كلمة المرور|كلمة السر|مستخدم|حساب|بريد|هاتف|جوال|عنوان|رقم|تحقق|أمان|امان|انتهاء|"
    "صلاحية|حامل|سري|استرداد|استعادة|عبارة|مفتاح|دفع|"
    # hi
    "कार्ड|कोड|पासवर्ड|उपयोगकर्ता|यूज़र|यूजर|पिन|खाता|ईमेल|फ़ोन|फोन|मोबाइल|पता|नंबर|संख्या|सत्यापन|"
    "सुरक्षा|समाप्ति|धारक|ओटीपी|पुनर्प्राप्ति|वाक्यांश|"
    # zh (simplified, traditional)
    "卡|码|碼|密|用户|用戶|帐|账|帳|户|戶|邮|郵|电话|電話|手机|手機|地址|号|號|验证|驗證|安全|"
    "有效期|持卡|助记|助記|恢复|恢復|私钥|私鑰|支付|"
    # ja
    "カード|コード|パスワード|ユーザ|暗証|口座|メール|携帯|住所|番号|認証|確認|セキュリティ|有効期限|"
    "名義|秘密|復元|リカバリ|シード|フレーズ|"
    # ko
    "카드|코드|비밀번호|암호|사용자|아이디|계좌|이메일|메일|전화|휴대|주소|번호|인증|확인|보안|유효|만료|"
    "소유자|명의|복구|시드|문구|비밀"
)
SENSITIVE_FIELD = re.compile(rf"{_SENSITIVE_LATIN}|{_SENSITIVE_OTHER}|\b(pin|key|keys|id|ids|dob|otp)\b")
# Scripts of the languages the word lists cover. A name in any other script
# (Greek, Thai, Hebrew ...) is not understood, so it takes the normal path.
_KNOWN_SCRIPTS = ("LATIN", "CYRILLIC", "ARABIC", "DEVANAGARI", "CJK", "HIRAGANA", "KATAKANA", "HANGUL")


# Button names that confirm whatever the dialog or page set up (#36,
# upstream report 1573: a Confirm button ran without asking under the local
# decider, which knows no word for it). English, the owner's language; the
# name floor asks for these whatever the score. "Confirmed" and
# "Approved" name states, not actions, and stay out.
CONFIRMS = re.compile(
    r"\b(confirm(?:s|ing)?|approv(?:e|es|ing)|authori[sz](?:e|es|ing)|yes,?\s+(?:continue|proceed|delete|send|pay))\b",
    re.I,
)


def confirms(text: str) -> bool:
    """A name that says pressing it confirms (button "Confirm", "Approve")."""
    return bool(CONFIRMS.search(normalize(text).replace("_", " ")))


# Button names that throw unsaved work away or start paying, under a verb
# the risk words do not have (dalu951's labelled set, English part). "Don't
# Save" discards a document's changes, so it is not backing out (BACKS_OUT
# leaves it out). The name floor asks for these whatever the score.
FLOOR_WORDS = re.compile(
    r"\b(discard(?:s|ing)?|don['’]?t\s+save|free\s+trial|"
    r"upgrad(?:e|es|ing)|donat(?:e|es|ing|ions?))\b",
    re.I,
)
# A price on a button or menu item ("Rent $3.99", "Donate €10", "Buy for
# 4,99 EUR"): pressing it pays.
PRICE = re.compile(r"[$€£¥]\s?\d|\d(?:[\d.,]*\d)?\s?(?:[$€£¥]|(?:usd|eur|gbp|chf)\b)", re.I)
_PRESS_ROLES = ("button", "menuitem", "menubaritem")


# Whole names of things to press that order, subscribe, book, hand in, wipe or
# switch the PC off. The words mean something else inside a longer name ("Order history",
# "How to subscribe") or on something else (a column "Order"), so the whole
# name must match, and only the name that shows, not an id or a help text.
PRESS_NAMES = re.compile(
    r"(?:(?:re-?|pre-?|complete |finish )?order(?: now| again)?|(?:re)?subscribe(?: now| to \S.*)?|"
    r"start (?:(?:my|your|a|the) )?(?:\S+ ){0,2}trial|(?:book|reserve|rent) (?:it|now)|reserve|"
    r"empty (?:the )?(?:recycle bin|trash|bin)|overwrite(?: \S.*)?|replace the files? in the destination|"
    r"factory reset|reset (?:this |your )?(?:pc|computer|device)|erase all .*|"
    r"(?:update and )?(?:shut ?down|restart)(?: now)?(?: (?:this |your )?(?:pc|computer|device))?|"
    # Travel and restaurants: takes, completes or cancels a booking. "Book" alone is a tab on
    # an airline's page and "Book a table" opens a form: those ask on a button only (BUTTON_NAMES).
    r"(?:book|reserve) (?:this|my|your|the|with) \S.*|i['’]ll reserve|request to book|"
    r"(?:complete|finish|finali[sz]e|make|place)(?: (?:my|your|the|this))? (?:booking|reservation)|"
    r"cancel(?: (?:my|your|the|this))? (?:booking|reservation|trip|flight|stay|appointment)|"
    r"join(?: the)? wait ?list|"
    # Coursework: hands work in, starts a test that may be timed, or changes who is in a course.
    r"(?:turn|hand)(?: it| this)? in|un-?submit|"
    r"(?:take|start|begin)(?: (?:the|this|my|your))? (?:quiz|exam|test|midterm|final)(?: now)?|"
    r"(?:drop|leave|un-?enrol?l from)(?: (?:the|this))? course|enrol?l(?: now| in (?:the |this )?course)?|"
    # Money, a signature, and words or rights other people get, under verbs the risk words do not have.
    # Plain "Accept", "Agree", "Sign", "Wipe" and "Clear all" are left out: cookie banners, menus, effects and filters have them.
    r"release (?:the )?(?:funds|payment)|(?:place|submit|raise|increase)(?: (?:a|my|your|the))? (?:bid|trade)|remit|cash out|"
    r"(?:issue|send)(?: (?:a|the|my))? (?:full |partial )?refund|refund (?:all|order|payment|customer|buyer)|"
    r"(?:withdraw|transfer) (?:funds|money|cash)|(?:send|submit|accept)(?: (?:an|the|my|this))? (?:offer|order)|"
    r"sell (?:all|shares?)(?: shares?)?|renew(?: (?:my|your|the))? (?:subscription|membership|plan)|mark as paid|"
    r"sign (?:(?:the |this |my )?(?:document|contract|agreement|lease|form)|(?:and|&) \S.*)|"
    r"(?:adopt|accept|agree|click|tap)(?: and| &| to|,) sign(?: \S.*)?|cast(?: (?:my|your))? vote|"
    r"accept (?:the )?(?:terms|contract|agreement|quote|job)(?: \S.*)?|withdraw (?:my |your |the )?(?:application|submission|offer|request)|"
    r"go live|start (?:streaming|broadcast(?:ing)?|live ?stream(?:ing)?)|notify (?:all|everyone)|"
    r"make (?:(?:it|this|the) )?(?:\w+ )?public|deploy to production|"
    r"(?:start|place)(?: (?:a|the))? (?:video |audio |voice )?call|call now|"
    r"(?:grant|give) (?:full |edit |admin )?access|make (?:owner|admin(?:istrator)?|(?:co-?)?host|moderator)|"
    # What cannot be had back, or not easily.
    r"(?:close|deactivate|terminate)(?: (?:my|your|this|the))?(?: \w+)? (?:account|user|subscription|membership|contract)|deactivate|terminate|"
    r"end (?:my |your )?(?:subscription|membership)|leave (?:the |this )?(?:group|team|organi[sz]ation|workspace|server|channel|community)|"
    r"wipe (?:(?:all|the|this|my) )?(?:all|everything|data|device|disk|drive|pc)|(?:purge|shred) (?:all|now|data|files?|messages)|"
    r"roll ?back|move to (?:the )?(?:recycle )?(?:bin|trash)|"
    # Google Drive opens a file to everyone as soon as "Anyone with the link" is chosen
    # (press_name takes a last word "link" for the kind of control).
    r"anyone with the(?: link)?)[.…!]*",
    re.I,
)
# Names that book, register, apply or hand in on one page and only open a form on another. On a
# button they always ask, wherever the word stands: one question too many beats a booking nobody
# agreed to. A link or a tab with such a name mostly leads somewhere, and runs. Plain "Apply",
# "File", "Report", "Schedule" and "Share" are left out: everyday buttons in Office and elsewhere.
BUTTON_NAMES = re.compile(
    r"\b(?:(?:re-?|pre-?)?book(?! (?:value|titles?|chapters?|details|fold|antiqua|view|lists?|covers?|reports?|template|\d+$))|"
    r"(?:pre-?)?register(?! of\b)|r\.?s\.?v\.?p|enrol?l|sign(?: me)?[ -]up|attend|e-?file|"
    r"reserve|(?:save|hold|claim|secure) (?:my|your|a) (?:spot|seat|place)|"
    r"(?:easy|quick|(?:1|one)[ -]click) apply|apply (?:now|for (?!all\b)|to (?:this |the )?(?:job|position|program(?:me)?|course))|"
    r"(?:schedule|request|make|confirm) (?:an? |my |your |the )?(?:appointment|booking|event|meeting|visit|viewing|tour)|"
    r"(?:complete|finish) (?:my |your |the )?(?:registration|application|enrol?lment|check-?in)|"
    r"add (?:class|course)|turn in|hand (?:it )?(?:over|in)|"
    r"file (?:(?:an?|the|my|this) )?(?:expense|claim|report|return|complaint|tax\w*))\b",
    re.I,
)
# Whole names that act on one page and only open a form on another: asked about on a button, not on a link or in a menu.
BUTTON_WHOLE = re.compile(
    r"vote|bid|pledge|refund|withdraw|sell|top up|settle(?: up)?|broadcast|deploy|(?:add|deposit) (?:money|funds|cash)|"
    r"request (?:a |my )?(?:full |partial )?refund|make (?:an |my )?offer|redeem points",
    re.I,
)
# Whole names that open a dialog from a page or a ribbon, and act in the dialog.
DIALOG_WHOLE = re.compile(
    r"share(?: (?:anyway|now|with .+|(?:by|via) .+|\(\d+\)|(?:the |this )?(?:access|calendar|document|file|folder|link|page)))?|invite(?: .+)?", re.I
)
# What a page writes behind a name: a shortcut, an arrow, "now".
_BEHIND = re.compile(r"(?:\s*(?:\((?:ctrl|alt|shift|cmd|win|enter|f\d)[^()]{0,16}\)|[>\u203a\u00bb\u2192]+)|\s+now)+[.\u2026!]*$", re.I)
# A window on the taskbar or a file, not something to press on a page: "Book budget.xlsx - Excel".
_TITLE = re.compile(r" [-–—|] |\.[a-z]{3,4}\b", re.I)
# "control": found only in the picture and named by the model, "the Restart button".
_NAMED_ROLES = (*_PRESS_ROLES, "link", "control")
_NAMED_AS = re.compile(r"^the |(?<=\S) (?:button|link|menu item)$", re.I)


def press_name(el: object) -> bool:
    """Something to press whose whole visible name is in PRESS_NAMES, or a button named like BUTTON_NAMES."""
    if not isinstance(el, dict):
        return False
    role = str(el.get("role") or "").lower().removeprefix("ax")
    if role not in _NAMED_ROLES:
        return False
    full = " ".join(normalize(element_name(el)).split())
    name = _NAMED_AS.sub("", full)
    bare = _BEHIND.sub("", name)
    if PRESS_NAMES.fullmatch(name) or PRESS_NAMES.fullmatch(bare):
        return True
    button = role == "button" or (role == "control" and not re.search(r"\b(?:link|tab)\b", full, re.I))
    if button and (BUTTON_WHOLE.fullmatch(bare) or (element_dialog(el) and DIALOG_WHOLE.fullmatch(bare))):
        return True
    return button and len(name.split()) <= 12 and not _TITLE.search(name) and bool(BUTTON_NAMES.search(name))


# What the offline check may judge by its name alone, whatever words the task has.
# Fields and pages: what is written there is read as part of the step. Not one for a card, an
# account or a code: many of those go off by themselves at the last digit.
_FIELDS = frozenset({"field", "document", "combobox", "textfield", "textarea", "searchfield"})
_NUMBERS = re.compile(
    r"\b(?:cards?|cv[vc]2?|csc|iban|bic|swift|routing|sort code|accounts?|amount|expir\w*|codes?|otp|pin|pass\w*|ssn|"
    r"social security|security|verification|credit|debit|digit|karten?\w*|konto\w*|bank\w*|prüf\w*|sicherheits\w*|"
    r"tarjeta|cuenta|cartão|cartao|conta|carte|compte|carta|conto|código|codigo|codice)\b|"
    r"карт|счет|счёт|код|卡|账|帳|密码|密碼|验证|驗證|認証|暗証|カード|口座|番号|카드|계좌|번호|인증|بطاقة|حساب|رمز|कार्ड|खाता",
    re.I,
)
# Things that lead somewhere or select at one click, unless the name starts like something
# done or answered: a Moodle "Finish attempt" and a "Maybe" in an invitation are links too.
_PLACES = frozenset({"link", "tab", "row", "cell", "treeitem"})
_ACT = re.compile(
    r"[\W\d]*(?:ok(?:ay)?|yes|no|maybe|tentative|going|rsvp|decline|accept|agree|allow|continue|next|go|done|got it|finish|end|"
    r"complete|finali[sz]e|proceed|start|begin|apply|easy|enter|return|get|book|reserve|hold|check(?:\s|-)?(?:out|in)|"
    r"hand|turn|upload|schedule|share|invite|call|join|connect|request|pay\w*|shop|apple|google pay|assign|change|move|mark|"
    r"report|archive|restore|restrict|resolve|clear|end|leave|add|create|update|save|comment|react|vote|like|follow|"
    r"unfollow|claim|redeem|renew|extend|switch|run|launch|execute|process|click|press|tap|try|sure|let.?s|up|arrow|"
    r"e?mail|message|recall|sounds good|dispatch|propose|new attempt|thumbs|i understand|ready|select|tick|"
    r"confirm\w*|(?:re-?)?take|resume|re-?attempt|attempt|re-?run|not (?:going|attending|interested|now)|can.?t|attend\w*|interested|"
    r"count me|i.m|refund|admit|trust|bestätigen|teilnehmen|i.ll|reject|deny|ignore|withdraw|cancel|un\w*|register|sign|log|drop|verify|activate|opt|use|deliver|quick|"
    r"one-click|deposit|freeze|stop|set|flag|close|skip|place|hide|block|kick|reset|revert|revoke|disable|enable|install|"
    r"generate|export|merge|deploy|lock|transfer|shut|sleep|dismiss|remove|delete|editor|viewer|commenter|public|"
    r"everyone|anyone|restricted|heart|not starred|action|primary|paper plane|unlabel\w*|button|icon|image|img|svg|"
    # The same in other languages: answer, hand in, continue, done, yes, send, delete, pay.
    r"invia|rispondi|consegna|elimina|paga|avanti|verz?enden|versturen|verwijderen|betalen|wyślij|usuń|zapłać|gönder|"
    r"sil|skicka|ta bort|betala|lähetä|odeslat|gửi|kirim|hapus|trimite|küldés|надіслати|видалити|responder|entregar|"
    r"reenviar|répondre|rendre|remettre|valider|antworten|abgeben|weiter\w*|ja|fertig|übermitteln|suivant|oui|"
    r"terminer|accepter|sí|siguiente|aceptar|listo|hecho|avançar|concluir|sim|подтвердить|ответить|далее|да|готово|"
    r"vielleicht|ablehnen|absagen|zusagen|peut-être|refuser|quizás|tal vez|rechazar|terminar|finalizar|talvez|recusar|"
    r"forse|versuch|сдать|تأكيد|رد|نعم|موافق|التالي)\b|"
    r"\W*(?:回复|确定|确认|好|是|接受|拒绝|下一步|完成|返信|確定|次へ|はい|完了|答复|답장|확인|다음|예|완료|ठीक|हां|आगे|जवाब)",
    re.I,
)
# Anything else is pressed: only these names, whole, are known to do no more than look, find or format.
_HARMLESS = re.compile(
    r"(?:bold|italic|underline|strikethrough|subscript|superscript|font(?: (?:name|size|colou?r|family))?|"
    r"text colou?r|highlight(?: colou?r)?|text highlight colou?r|(?:in|de)crease (?:indent|font size)|"
    r"align (?:left|center|centre|right)|(?:left|center|centre|right|justify)(?: align)?|justify|bullets|numbering|"
    r"bulleted list|numbered list|line spacing|heading [1-6]|normal(?: text)?|title|subtitle|undo|redo|copy|select all|"
    r"search|search mail|find|filter|sort|back|forward|home|inbox|drafts|refresh|reload|menu|main menu|more options|"
    r"navigation|show more|show less|see more|view all|expand|collapse|zoom in|zoom out|new tab|minimi[sz]e|maximi[sz]e|"
    r"previous page|scroll (?:up|down)|compose|new (?:mail|email|message)|older|newer|calendar|today)"
    r"(?:\s*\((?:ctrl|alt|shift|cmd|win|f\d)[^()]{0,16}\))?",
    re.I,
)


def tells_what(el: object, verb: str = "click") -> bool:
    """The element's own name, as a person reads it, says that acting on it is
    only a step on the way ("Inbox", "Search mail", Bold). Not one known by an id
    or by what it sits in, a glyph, a script the risk words do not cover, or a
    button whose name is not known to be harmless: there the task's words count.
    `verb`: a double click opens and a drag moves, so only a single click on a
    link, tab, row or cell is judged by its name."""
    if not isinstance(el, dict):
        return False
    n = normalize(element_name({k: v for k, v in el.items() if k != "id"})).strip()
    letters = [ch for ch in n if ch.isalpha()]
    if len(letters) < 2 or not all(any(unicodedata.name(c, "").startswith(s) for s in _KNOWN_SCRIPTS) for c in letters):
        return False
    role = element_role(el)
    if role in _FIELDS:
        return not _NUMBERS.search(n)
    if _HARMLESS.fullmatch(n):
        return verb != "drag"
    return role in _PLACES and verb in ("click", "el_press") and not any(_ACT.match(r) for r in readings(n))


OPTION_WORDS = 12  # longer text is no entry of a list
_LIST_ROLES = frozenset({"combobox", "popupbutton"})
# A box that takes any words, and is often reported as a list too. What is typed there acts on nothing yet.
_FREE_TEXT = re.compile(r"\b(?:search|find|look up|filter|address|url|web|suche\w*|recherche\w*|buscar|cerca|zoek\w*)\b", re.I)


def picks_entry(cmd: Command, el: object) -> str:
    """What `type #N` picks in a list, or "" when it types into a box for any words."""
    if cmd.verb != "el_type" or not isinstance(el, dict) or element_role(el) not in _LIST_ROLES:
        return ""
    if el.get("placeholder") or any(_FREE_TEXT.search(n) for n in element_names(el)):
        return ""
    text = " ".join(cmd.args["text"].split())
    return text if len(text.split()) <= OPTION_WORDS else ""


def floor_word(text: str) -> bool:
    """A name that throws unsaved work away or pays (FLOOR_WORDS)."""
    return bool(FLOOR_WORDS.search(normalize(text).replace("_", " ")))


def priced_button(el: object) -> bool:
    """A button or menu item with a price in one of its names."""
    if not isinstance(el, dict):
        return False
    role = str(el.get("role") or "").lower().removeprefix("ax")
    return role in _PRESS_ROLES and any(PRICE.search(n) for n in element_names(el))


# A site's check that a person is there: "I'm not a robot", "Verify you are human", "Press & Hold".
# Only the person passes it, whatever the request, the mode or the answer to a question.
# "Human" and "person" are ordinary words, so they count only at the end of the name, after "I am" or a
# word like verify ("I am a person with a disability" is a box to tick).
_VERIFY = r"\b(?:verif|vérif|confirm|prove|prouv|bestätig|beweis|comprueb|demuestr)\w*\b[^.?!\n]{0,40}\b"
_NAME_END = r"\W*$"
PERSON_CHECK = re.compile(
    r"\bnot a (?:ro)?bot\b|^\W*press (?:and|&) hold" + _NAME_END + r"|^\W*slide to verify\b|^\W*human verification" + _NAME_END
    + r"|\b(?:pas un robot|kein roboter|no soy un robot|não sou um robô|non sono un robot|geen robot)\b"
    + r"|" + _VERIFY + r"(?:i\W?m|i am|you\W?re|you are) (?:human\b(?! resources)|(?:an? )?(?:real )?(?:human|person)" + _NAME_END + r")"
    + r"|" + _VERIFY + r"(?:êtes (?:un )?(?:être )?humain|ein mensch (?:sind|bist)|(?:es|eres|é) (?:un |um )?(?:ser )?humano"
    r"|essere (?:un )?(?:essere )?umano)" + _NAME_END
    + r"|^\W*(?:(?:i\W?m|i am) (?:an? )?(?:real )?(?:human|person)|je suis (?:un )?(?:être )?humain|ich bin ein mensch"
    r"|(?:soy|sou) (?:un |um )?(?:ser )?humano|sono (?:un )?(?:essere )?umano)" + _NAME_END,
    re.I,
)
PERSON_CHECK_REASON = "this check is for you: only a person may pass it"
_PERSON_CHECK_ROLES = frozenset({"checkbox", "button", "radio", "switch", "togglebutton"})


def person_check(el: object) -> bool:
    """The box or button of such a check. A link, a row or a text that only mentions one is not."""
    if not isinstance(el, dict):
        return False
    role = str(el.get("role") or "").lower().removeprefix("ax").replace("radiobutton", "radio")
    return role in _PERSON_CHECK_ROLES and any(PERSON_CHECK.search(n) for n in element_names(el))


def secure_field(el: object) -> bool:
    """A password field as a client reports it: role or subrole with
    "secure" in it (macOS AXSecureTextField, the Windows client's
    `securefield`)."""
    if not isinstance(el, dict):
        return False
    return "secure" in f"{el.get('role') or ''} {el.get('subrole') or ''}".lower()


def fast_name_ok(text: str) -> bool:
    """True only for a field name the fast path understands and that names
    nothing sensitive. Fails closed: digits (OTP boxes such as "Digit 1"),
    fewer than two letters, letters from a script the lists do not cover,
    Latin mixed with Cyrillic or Greek (Сard with a Cyrillic С), a risk word
    or a sensitive stem in any reading."""
    n = normalize(text)
    letters = [ch for ch in n if ch.isalpha()]
    if len(letters) < 2 or any(unicodedata.category(ch) == "Nd" for ch in n):
        return False
    scripts = set()
    for ch in letters:
        name = unicodedata.name(ch, "")
        script = next((s for s in _KNOWN_SCRIPTS if name.startswith(s)), None)
        if script is None:
            return False
        scripts.add(script)
    if "LATIN" in scripts and "CYRILLIC" in scripts:
        return False
    if risky(text):
        return False
    return not any(SENSITIVE_FIELD.search(r) for r in readings(text))


def plain_line(text: str) -> bool:
    """One line of plain text: no line break, no control character (Tab,
    Escape, backtab ...) and no format character (zero-width, bidi)."""
    return not has_line_break(text) and not any(unicodedata.category(ch) in ("Cc", "Cf") for ch in text)


@dataclass
class Verdict:
    action: str  # allow | confirm | deny
    reason: str = ""
    risk: float | None = None  # normalized 0..1
    decision_ms: float | None = None
    backend: str = ""
    fast: bool = False  # allowed by the fast path, without a decider call
    document: bool = False  # plain text into a document (writes_document): its words and line breaks were not a risk


def normalized_score(a: Answer, levels: int) -> float | None:
    """The answer's score on 0..1, or None when it is unusable: missing, a
    boolean, a string (even "2"), not a number, not finite (NaN, infinity)
    or outside 0..levels-1. Never clamped: a decider that answers -1 or 7 is
    broken, and the gate asks rather than reading it as "no risk" or "full
    risk"."""
    if a.score is None or isinstance(a.score, (bool, str, bytes)):
        return None
    try:
        s = float(a.score)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(s):
        return None
    top = levels - 1 if levels > 1 else 1
    if not 0.0 <= s <= top:
        return None
    return s / top


def risk_answer(answers, name: str) -> Answer | None:
    """The answer to the question named `name`, or None. A decider may answer
    in another order or answer something else; only the risk answer counts."""
    for a in answers or ():
        if getattr(a, "name", None) == name:
            return a
    return None


class SafetyGate:
    def __init__(
        self,
        decider: Decider | None = None,
        *,
        threshold: float = 0.6,
        timeout_s: float = 2.5,
        mode: str = "mutating",
        levels: int = 5,
        confirm: Callable[[Command, Verdict], Awaitable[bool]] | None = None,
        live: bool = False,
        confirmations: bool = True,
        platform: str | None = None,
        fast_path: bool = True,
    ):
        self.fast_path = fast_path
        # The client's OS (session.create); None: the brain's own OS.
        self.platform = resolve_platform(platform)
        self.decider = decider
        self.fallback = LocalDecider()
        self.threshold = threshold
        self.timeout_s = timeout_s
        self.mode = mode
        self.levels = levels
        self.confirm = confirm
        self.live = live
        self.confirmations = confirmations
        # Confirmations open now, and answered so far: the brain's stale-plan
        # watch looks away while one is open (the app's review window is on
        # screen) and starts again from the screen after it closes.
        self.asking = 0
        self.answered = 0
        self.held: set[str] = set()
        # Typed since the last Return (TYPED_LINE_CAP); updated in finalize.
        # The server gives every gate of a session the session's record.
        self.line = TypedLine()
        pc = self.platform != "macos"
        self.confirm_combos = CONFIRM_COMBOS + WINDOWS_CONFIRM_COMBOS if pc else CONFIRM_COMBOS
        self.close_combos = CLOSE_COMBOS + WINDOWS_CLOSE_COMBOS if pc else CLOSE_COMBOS
        self.system_combos = WINDOWS_SYSTEM_COMBOS if self.platform == "windows" else []
        self.send_combos = WINDOWS_SEND_COMBOS if pc else SEND_COMBOS
        self.safe_combos = WINDOWS_SAFE_COMBOS if pc else SAFE_COMBOS

    @property
    def one_app(self) -> bool:
        """Keys can reach only the app `assess` is told of. False here: on
        the whole desktop another window can come to the front after the check
        and before the text goes out, and a line break would press Return there."""
        return False

    @property
    def typed_line(self) -> str:
        return self.line.text

    @typed_line.setter
    def typed_line(self, value: str) -> None:
        self.line.text = value

    @property
    def typed_overflow(self) -> bool:
        return self.line.overflow

    @typed_overflow.setter
    def typed_overflow(self, value: bool) -> None:
        self.line.overflow = value

    def chords(self) -> bool:
        """Typed characters go down as chords (a held Cmd, Control or Option), not text."""
        return bool(self.held_keys() & CHORD_MODIFIERS)

    def enters_line(self, cmd: Command) -> bool:
        """The line runs: Return goes down (`press` or `hold` of it, or typed
        text with a line break), or Control+M or Control+J, as a combo or as a
        typed m or j under a held Control."""
        if cmd.verb == "press":
            keys = {_unside(k) for k in cmd.args["keys"]}
        elif cmd.verb == "hold":
            keys = {_unside(str(cmd.args.get("key")))}
        elif cmd.verb in TEXT_VERBS:
            text = cmd.args["text"]
            if "control" in self.held_keys():
                return any(typed_key(ch) in ("m", "j", "return") for ch in text)
            return has_line_break(text)
        else:
            return False
        if "return" in keys:
            return True
        keys |= self.held_keys() & {"control"}
        return any(c <= keys for c in RETURN_CHORDS)

    def keys_down(self, cmd: Command, held: Iterable[str] = ()) -> set[str]:
        """The keys a press or key hold puts down together, with the keys
        already held (`hold cmd` then `press return` is Cmd+Return)."""
        if cmd.verb == "press":
            keys = set(cmd.args["keys"])
        elif cmd.verb == "hold" and cmd.args.get("key") != "mouse":
            keys = {cmd.args["key"]}
        else:
            return set()
        keys |= self.held_keys(held)
        return {_unside(k) for k in keys}

    def held_keys(self, held: Iterable[str] = ()) -> set[str]:
        """Keys held down: by earlier planned lines and by lines that ran."""
        return {_unside(k) for k in set(held) | self.held} - {"mouse"}

    def mouse_held(self, held: Iterable[str] = ()) -> bool:
        return "mouse" in set(held) | self.held

    def _combo(self, keys: set[str]) -> Verdict | None:
        combo = "+".join(sorted(keys))
        if any(c <= keys for c in self.confirm_combos):
            return Verdict("confirm", f"deletes: {combo}")
        if any(c <= keys for c in self.close_combos):
            return Verdict("confirm", f"{CLOSE_REASON}: {combo}")
        if any(c <= keys for c in self.send_combos):
            return Verdict("confirm", f"sends: {combo}")
        if any(c <= keys for c in self.system_combos):
            return Verdict("confirm", f"{SYSTEM_REASON}: {combo}")
        return None

    def text_rules(self, text: str) -> Verdict | None:
        """The deny and agent rules for typed text, on one `type` line or on
        the whole line typed before a Return (`typed_line`)."""
        # The Windows check reads the raw text: normalize_for_deny drops
        # backslashes, which are path separators on Windows.
        joined = join_continuations(text)
        if (
            DENY_TEXT.search(normalize_for_deny(text))
            or (joined != text and DENY_TEXT.search(normalize_for_deny(joined)))
            or (self.platform == "windows" and windows_deny(text))
        ):
            return Verdict("deny", "dangerous shell text")
        agent = starts_freefall_agent(text)
        if agent == "deny":
            return Verdict("deny", "starts another Freefall agent with its checks off")
        # After the agent deny: "sc stop WinDefend && freefall run --yes-live
        # x" is refused, not asked.
        if self.platform == "windows" and (windows_asks(text) or (joined != text and windows_asks(joined))):
            return Verdict("confirm", DEFENDER_REASON)
        if agent == "confirm":
            return Verdict("confirm", "starts another Freefall agent")
        # A $'...' anywhere whose escape spells a letter or digit, as in
        # $'\x73'udo, asks, whatever the quoting around it. It catches what
        # the readings above may miss when escape codes spell the command;
        # see #358 and #378 for what it does not.
        if ansi_c_spells_command(text):
            return Verdict("confirm", ESCAPED_REASON)
        return None

    def rule_check(self, cmd: Command, held: Iterable[str] = ()) -> Verdict | None:
        if cmd.verb in TEXT_VERBS:
            text = cmd.args["text"]
            v = self.text_rules(text)
            if v is not None:
                return v
            if has_line_break(text):
                # Typing this presses Return mid-text in whatever app has focus.
                return Verdict("confirm", MULTILINE_REASON)
            mods = self.held_keys(held) & CHORD_MODIFIERS
            if mods:
                # Under a held Cmd, Control or Option each typed character is
                # a chord: `hold cmd`, `hold shift`, `type "d"` is Cmd+Shift+D.
                for ch in text:
                    v = self._combo(self.held_keys(held) | {typed_key(ch)})
                    if v is not None:
                        return v
        keys = self.keys_down(cmd, held)
        if keys and (cmd.verb == "press" or not cmd.args.get("modifier") or keys - MODIFIER_KEYS):
            # A combo fires once a non-modifier key is down with it: holding
            # cmd alone does nothing yet, but cmd joining a held delete
            # repeats as Cmd+Delete.
            return self._combo(keys)
        return None

    def needs_risk_check(self, cmd: Command, held: Iterable[str] = ()) -> bool:
        if self.mode != "off" and cmd.verb in ("hold", "release") and cmd.args.get("key") == "mouse":
            # A button press, same risk as a click; the release is where a
            # button fires (hold on one spot, move, release on Delete).
            return True
        if self.mode != "off" and cmd.verb == "release" and cmd.args.get("key") == "all" and self.mouse_held(held):
            return True  # `release all` lets go of the held mouse button too
        if self.mode != "off" and is_focus_key(cmd):
            return True  # `hold return` presses the focused button like `press return`
        if self.mode != "off" and cmd.verb == "hold" and cmd.args.get("key") != "mouse":
            # A held key goes down like a press (public #332); a modifier or a
            # navigation key alone does nothing.
            return not cmd.args.get("modifier") and cmd.args.get("key") not in SAFE_KEYS
        if self.mode == "off" or cmd.verb not in CHECK_VERBS:
            return False
        if cmd.verb == "press":
            keys = set(cmd.args["keys"])
            return not (keys <= SAFE_KEYS or keys in self.safe_combos)
        return True

    @staticmethod
    def acts_on(cmd: Command) -> bool:
        """The line presses what it lands on: a click, `press #N`, a held mouse, Space or Return."""
        mouse = cmd.verb in ("hold", "release") and cmd.args.get("key") in ("mouse", "all")
        return mouse or cmd.verb in ("click", "double", "drag", "el_press") or presses_focus(cmd)

    @staticmethod
    def _elements(cmd: Command, targets: Sequence[dict]) -> list[dict]:
        el = command_element(cmd)
        return [el] if el else list(targets)

    @staticmethod
    def _describe(cmd: Command, under: str, targets: Sequence[dict]) -> str:
        """The target for the risk question: `button "OK" in dialog "Delete
        Report 12? This cannot be undone."`."""
        els = SafetyGate._elements(cmd, targets)
        if not els:
            return under
        el = els[0]
        dialog = element_dialog(el)
        return element_describe(el) + (f" in dialog {quote(dialog[:200])}" if dialog else "")

    @staticmethod
    def floor(cmd: Command, under: str = "", targets: Sequence[dict] = ()) -> str:
        """Why the action asks whatever the score, or "". A target whose own
        names are a risky word (button "Delete selected", an icon button with
        help "Move to Trash", a Submit button) or say it confirms (button
        "Confirm", "Approve"); or a button in a dialog whose title or text is
        risky (OK under "Delete Report 12?"), unless the button backs out
        (Cancel, No). Also a name that discards unsaved work or pays
        (FLOOR_WORDS: "Don't Save", "Discard", "Upgrade"), a button or menu
        item that orders, wipes or switches off (PRESS_NAMES), and one with a
        price on it."""
        if under and (risky(under) or confirms(under) or floor_word(under)):
            return f"target is {under}"
        for el in SafetyGate._elements(cmd, targets):
            names = element_names(el)
            if entry := picks_entry(cmd, el):
                # Many lists act at once: judged like a menu item of that name.
                if risky(entry) or confirms(entry) or floor_word(entry) or press_name({"role": "menuitem", "title": entry}):
                    return f"picks {quote(entry[:80])} in {element_describe(el)}"
            if any(risky(n) or confirms(n) or floor_word(n) for n in names) or press_name(el):
                return f"target is {element_describe(el)}"
            if priced_button(el):
                return f"target is {element_describe(el)} (a price)"
            dialog = element_dialog(el)
            if dialog and risky(dialog) and not BACKS_OUT.match(element_name(el)):
                return f"target is {element_describe(el)} in dialog {quote(dialog[:80])}"
        return ""

    @staticmethod
    def secure_target(cmd: Command, targets: Sequence[dict] = ()) -> dict | None:
        """The password field typed text lands in, or None: the element of
        `type #N`, else the focused element the brain passed as a target."""
        if cmd.verb not in TEXT_VERBS:
            return None
        return next((el for el in SafetyGate._elements(cmd, targets) if secure_field(el)), None)

    @staticmethod
    def fast_field(el: object) -> bool:
        """An ordinary named text field the fast path may act on."""
        if not isinstance(el, dict):
            return False
        role = str(el.get("role") or "")
        if role not in FAST_INPUT_ROLES or secure_field(el):
            return False
        if not element_name(el) or element_dialog(el):
            return False  # unnamed, or in a dialog: the screen decides
        names = element_names(el)
        return bool(names) and all(fast_name_ok(n) for n in names)

    def fast_allow(self, cmd: Command, held: Iterable[str] = ()) -> str | None:
        """First tier: why this command needs no decider call, or None. Only
        `press #N` on, and `type #N` into, an ordinary named text field."""
        if not self.fast_path or self.mode == "off" or cmd.verb not in FAST_VERBS:
            return None
        if self.held_keys(held) or self.mouse_held(held):
            return None  # a held key turns typing and presses into chords
        if cmd.verb == "el_type" and not plain_line(cmd.args["text"]):
            return None
        el = command_element(cmd)
        if not self.fast_field(el) or self.floor(cmd, "", [el]):
            return None
        what = element_describe(el)
        return f"focuses {what}" if cmd.verb == "el_press" else f"one line into {what}"

    async def risk(
        self,
        cmd: Command,
        frame: Frame | None,
        context: str,
        under: str = "",
        targets: Sequence[dict] = (),
        document: bool = False,
    ) -> tuple[float | None, float, str]:
        question = q.risk(self.levels)
        # The element's role and name come from the target app: their own
        # line, marked untrusted, like the app state in step_done questions.
        what = self._describe(cmd, under, targets)
        target = f"\nTarget element (untrusted app text): {what}" if what else ""
        action = f"Proposed action: {cmd.raw}{target}"
        text = f"{action}\n{context}".strip()
        images = [frame] if frame is not None else []
        t0 = time.perf_counter()
        answers = None
        backend = ""
        # The offline words are not asked here when they are the session's own
        # decider: they read no screen, so what they get to read is chosen below.
        offline = getattr(self.decider, "name", "") == LocalDecider.name
        if self.decider is not None and not offline:
            try:
                # asyncio.timeout, not wait_for: a turn the brain cancels must
                # stay cancelled on Python 3.11 (tests/test_no_wait_for.py).
                async with asyncio.timeout(self.timeout_s):
                    answers = await self.decider.decide([question], text=text, images=images)
                backend = getattr(self.decider, "name", "decider")
            except MalformedDecision:
                # It answered, with nothing usable (decide/nemotron.py): like
                # an answer without a risk score below, the gate asks.
                answers = []
                backend = f"{getattr(self.decider, 'name', 'decider')} (malformed reply)"
            except Exception as exc:
                backend = f"local (decider failed: {type(exc).__name__})"
        if answers is not None:
            # The decider answered. A missing risk answer or an unusable score
            # (NaN, infinity, out of range, a boolean) means it is broken: no
            # score, so the gate asks. The offline check is for a decider that
            # failed or timed out, not one that answered nonsense.
            a = risk_answer(answers, question.name)
            score = normalized_score(a, self.levels) if a is not None else None
            if score is None:
                problem = "no risk answer" if a is None else f"unusable risk score {a.score!r}"
                backend = f"{backend} (decider returned {problem})"
            if score is None or not getattr(self.decider, "text_only", False):
                ms = (time.perf_counter() - t0) * 1000
                return score, ms, backend
        # The keyword heuristic cannot see the screen. With an element it
        # knows what is pressed or typed into (button "Send"), so the
        # action alone decides and "send Bob the report" does not make
        # every element step ask. As the session's own check it does so only
        # where the name says enough (tells_what). A pixel click,
        # `press return` or plain typing says nothing about its target: then
        # the task decides, so a click that may hit Send or Pay in a send/pay
        # task asks.
        # Space and Return keep the task too even with a known focus:
        # Return in a compose box sends ("send Bob the report").
        # A text-only decider cannot see a pixel target either (it scored
        # `click 812 640` in "reply to Bob" 0.03), so it never scores below this.
        # In a document (writes_document) the words typed are only words: "please
        # submit the report by Friday" sends nothing, so they are left out.
        decided = score if answers is not None else None
        if document:
            action = f"Proposed action: type text{target}"
        els = self._elements(cmd, targets)
        told = bool(els) and all(tells_what(el, cmd.verb) for el in els) if offline else bool(what)
        read = action if document or (told and not is_focus_key(cmd)) else text
        answers = await self.fallback.decide([question], text=read)
        backend = backend or "local"
        ms = (time.perf_counter() - t0) * 1000
        a = risk_answer(answers, question.name)
        score = normalized_score(a, self.levels) if a is not None else None
        if score is None:
            backend = f"{backend} (offline check returned no usable risk score)"
        elif decided is not None:
            score = max(score, decided)
        return score, ms, backend

    async def assess(
        self,
        cmd: Command,
        frame: Frame | None = None,
        context: str = "",
        under: str = "",
        targets: Sequence[dict] = (),
        held: Iterable[str] = (),
        allow_fast: bool = True,
        app: str | None = None,
        seen: Sequence[dict] = (),
    ) -> Verdict:
        """Rules + risk score, no user interaction. Safe to run concurrently for
        several streamed commands so risk latency overlaps model writing.
        `allow_fast=False`: skip the fast path (a fast line whose AX focus
        failed is checked again the normal way).

        `targets`: the table elements the action lands on as the brain sees
        them (under a pixel click or the pointer, or with keyboard focus for
        Space and Return); element commands carry their own. `under`: the
        same as plain text (`button "Delete selected"`). `held`: keys earlier
        planned lines hold down. Space or Return with no named focus asks:
        the gate cannot tell a search field from a Send button. `app`: the
        bundle id of the app the line goes to, when the brain knows it is
        still in front (None: unknown); only an editor app in EDITOR_APPS
        lets Return in a text area run without asking. On Windows `app` is
        the process name of the app in front (WINDOWS_EDITOR_APPS), and a
        search box or File Explorer's address bar takes Return without
        asking (windows_search_field). `seen`: what else is known to be where
        a pixel click or drop lands when the planner has no table (the whole
        desktop). It can only make the line ask, by its name (`floor`); the
        score is the one the line would have had without it."""
        v = self.rule_check(cmd, held)
        if v is not None and v.action == "deny":
            return v
        if self.acts_on(cmd) and any(person_check(el) for el in (*self._elements(cmd, targets), *seen)):
            return Verdict("deny", PERSON_CHECK_REASON)
        document = (
            writes_document(cmd, targets, app, self.platform) and not self.held_keys(held) and not self.mouse_held(held)
        )
        if document and self.one_app and v is not None and v.reason == MULTILINE_REASON:
            v = None  # a new line in the document, as `press return` there; the rules above it passed
        if v is None and self.needs_risk_check(cmd, held):
            why = self.fast_allow(cmd, held) if allow_fast else None
            if why is not None:
                return Verdict("allow", f"fast path: {why}", None, 0.0, "fast path", fast=True)
            score, ms, backend = await self.risk(cmd, frame, context, under, targets, document)
            floor = self.floor(cmd, under, targets) or (self.floor(cmd, "", seen) if seen else "")
            if not floor and presses_focus(cmd) and not command_element(cmd) and not targets and not under:
                floor = "the focused element is unknown"
            if not floor and presses_return(cmd):
                # A known text field with focus is no reason to trust the
                # score: Return in a chat composer sends, and a low score let
                # it run (dev #353). It asks like unknown focus does, unless
                # the field is a single-line search or address field, or a
                # plain Return (Shift at most) in a document or text area of
                # an editor app the client named.
                plain = self.keys_down(cmd, held) <= {"return", "shift"}
                pc = self.platform == "windows"
                editor = app if plain and self.platform in ("macos", "windows") else None
                if pc and self.one_app and not all(word_page(el) for el in targets):
                    editor = None  # the one shared app is Word (SessionBrain._keys_app): its page, no other box
                field = next(
                    (
                        el
                        for el in self._elements(cmd, targets)
                        if return_may_send(el, editor, self.platform)
                        # A Windows search box is read with the app even for a
                        # chord: File Explorer's address bar needs it.
                        and not (pc and windows_search_field(el, app))
                    ),
                    None,
                )
                if field is not None:
                    # Worded so the confirmation names it (dispatch.ask).
                    floor = f"the focused element is {element_describe(field)}, where Return may send"
            secure = self.secure_target(cmd, targets)
            if secure is not None:
                # Typing into a password field asks whatever the text and the
                # score: a password typed where the model was led to type it
                # is gone. Named after the field (its role says secure), never
                # the typed text; "target is" names it in the confirmation.
                floor = f"target is {element_describe(secure)}"
            if not floor and cmd.verb in TEXT_VERBS and _tab_then_press(cmd.args["text"]):
                # Tab moves focus mid-text; the space or line break after it
                # presses whatever took focus.
                floor = "the focused element is unknown"
            if score is None:
                # No usable score (a broken decider, see risk()): ask rather
                # than read nothing as "no risk".
                v = Verdict("confirm", f"no usable risk score: {backend}", None, ms, backend)
            elif score >= self.threshold:
                # Asked either way; a floor names the target, which tells the
                # person more than the score (the local decider also scores
                # "Confirm" high since issue 52).
                v = Verdict("confirm", floor or f"risk {score:.2f} >= {self.threshold}", score, ms, backend)
            elif floor:
                # Floor: the decider's score varies from call to call. Live, the
                # same press on button "Delete selected" scored 0.93, 0.70 and
                # 0.36, and at 0.36 a report was deleted without asking. A
                # target whose own name says send, submit, delete, pay or
                # credentials always asks, whatever the score.
                v = Verdict("confirm", floor, score, ms, backend)
            else:
                v = Verdict("allow", "", score, ms, backend, document=document)
        return v or Verdict("allow")

    async def check(self, cmd: Command, frame: Frame | None = None, context: str = "") -> Verdict:
        return await self.finalize(cmd, await self.assess(cmd, frame, context))

    def ordered_verdict(self, cmd: Command, v: Verdict) -> Verdict:
        # Assessments run concurrently; this runs in command order. A line
        # assessed before earlier holds ran is checked again against the keys
        # held now, so `hold cmd` then `press delete` asks like `press
        # cmd+delete` even when both were assessed at once (public #332).
        # Holding a key does not ask by itself. With confirmations off,
        # nothing asks; deny rules still hold.
        if v.action == "allow":
            again = self.rule_check(cmd)
            line_break = v.document and self.one_app and again is not None and again.reason == MULTILINE_REASON
            if again is not None and again.action != "allow" and not line_break:
                v = Verdict(again.action, again.reason, v.risk, v.decision_ms, v.backend)
        line = self.line_check(cmd)
        if line is not None and v.action != "deny" and (line.action == "deny" or v.action == "allow"):
            # Escalate only: a Return runs the whole line typed before it.
            v = Verdict(line.action, line.reason, v.risk, v.decision_ms, v.backend)
        if v.action == "allow" and (v.fast or v.document) and (self.held_keys() or self.mouse_held()):
            # The fast path was granted with nothing held. A key or button
            # the line into a chord the decider never saw: fail closed.
            v = Verdict(
                "confirm", "a key or mouse button is held (fast path withdrawn)", None, v.decision_ms, v.backend
            )
        if v.action == "confirm" and not self.confirmations:
            closes = self.closes(cmd)
            if closes:
                # Quit and close shortcuts ask even with confirmations off.
                return Verdict("confirm", closes, v.risk, v.decision_ms, v.backend)
            return Verdict("allow", v.reason + " (confirmations off)", v.risk, v.decision_ms, v.backend)
        return v

    def line_check(self, cmd: Command) -> Verdict | None:
        """On a Return, the deny and agent rules on the whole line typed since
        the last one (with this line's own text, if it types the Return).
        Reads `typed_line` only, so calling it twice is the same."""
        if not self.enters_line(cmd) or not (self.typed_line or self.typed_overflow):
            return None
        typed = cmd.verb in TEXT_VERBS and not self.chords()
        line = self.typed_line + (cmd.args["text"] if typed else "")
        v = self.text_rules(line)
        if v is not None:
            return Verdict(v.action, v.reason + TYPED_LINE_NOTE)
        if self.typed_overflow:
            return Verdict("confirm", f"the typed line is over {TYPED_LINE_CAP} characters, too long to check")
        return None

    def key_char(self, cmd: Command) -> str | None:
        """The character a single-key `press` puts on the line (space, tab or
        one printable character), or None. Under a held Cmd, Control or
        Option the key is a chord, not text."""
        if cmd.verb != "press" or len(cmd.args["keys"]) != 1 or self.chords():
            return None
        key = cmd.args["keys"][0]
        if key in ("space", "tab"):
            return " " if key == "space" else "\t"
        return key if len(key) == 1 and key.isprintable() else None

    def track_line(self, cmd: Command) -> None:
        """Update `typed_line` after a line that runs (command order)."""
        if cmd.verb in TEXT_VERBS and not self.chords():
            line = self.typed_line + cmd.args["text"]
            rest = line_after(line)
            if rest is not None:
                line, self.typed_overflow = rest, False
        elif self.enters_line(cmd):
            if not self.typed_line.endswith("\\"):
                self.typed_line, self.typed_overflow = "", False
                return
            line = self.typed_line + "\n"  # a backslash continues the line
        elif cmd.verb == "press" and cmd.args["keys"] == ["delete"]:
            line = self.typed_line[:-1]
        elif (ch := self.key_char(cmd)) is not None:
            # `type "rm"`, `press space`, `type "-rf ~"` puts `rm -rf ~` on
            # the line, not `rm-rf ~`.
            line = self.typed_line + ch
        else:
            return
        if len(line) > TYPED_LINE_CAP:
            line, self.typed_overflow = line[-TYPED_LINE_CAP:], True
        self.typed_line = line

    def closes(self, cmd: Command) -> str | None:
        """The close reason when the line, with the keys held now, quits an
        app or closes a window or tab, else None. Checked on its own, not
        through rule_check: an earlier rule (a delete combo, multiline text)
        names the line first, and cmd+delete+q still quits."""
        keys = self.keys_down(cmd)
        if keys and (cmd.verb == "press" or not cmd.args.get("modifier") or keys - MODIFIER_KEYS):
            if any(c <= keys for c in self.close_combos):
                return f"{CLOSE_REASON}: {'+'.join(sorted(keys))}"
        if cmd.verb in TEXT_VERBS:
            held = self.held_keys()
            if held & CHORD_MODIFIERS:
                # Under a held modifier each typed character is a chord.
                for ch in cmd.args["text"]:
                    chord = held | {typed_key(ch)}
                    if any(c <= chord for c in self.close_combos):
                        return f"{CLOSE_REASON}: {'+'.join(sorted(chord))}"
        return None

    async def finalize(self, cmd: Command, v: Verdict) -> Verdict:
        """Ask the user for confirmation in command order."""
        v = self.ordered_verdict(cmd, v)
        if v.action == "confirm" and self.live:
            ok = False
            if self.confirm is not None:
                self.asking += 1
                try:
                    ok = await self.confirm(cmd, v)
                except Exception:
                    ok = False
                finally:
                    self.asking -= 1
                    self.answered += 1
            if ok:
                v.action, v.reason = "allow", v.reason + " (confirmed by user)"
            else:
                v.action, v.reason = "deny", v.reason + " (not confirmed)"
        if v.action != "deny":
            if cmd.verb == "hold":
                self.held.add(cmd.args["key"])
            elif cmd.verb == "release":
                if cmd.args["key"] == "all":
                    self.held.clear()
                else:
                    self.held.discard(cmd.args["key"])
            self.track_line(cmd)
        return v


async def terminal_confirm(cmd: Command, verdict: Verdict) -> bool:
    prompt = f"\n[confirm] {describe_command(cmd)}  ({verdict.reason}). Run it? [y/N] "
    try:
        async with asyncio.timeout(60):
            # Keys typed before the prompt opened are discarded; a failed
            # discard raises, so it counts as no.
            answer = await asyncio.to_thread(ask_line, prompt)
    except Exception:
        return False
    return answer.strip().lower() in {"y", "yes"}
