//! Freefall client for Windows.
//!
//! The session, protocol, safety and privacy rules come from
//! `freefall-client-core`. This crate adds the Windows backends:
//!
//! - capture: Windows.Graphics.Capture. Full screen (the default): one
//!   monitor item. Private mode (opt-in): one item per top-level window of
//!   the bound process (pid plus creation time), composited on black; no
//!   window, no frame ([`frame`], [`winlist`], `win::capture`).
//! - accessibility: UI Automation, one cache request on the target's own
//!   windows; password fields are never read ([`uia`], `win::ax`). On the
//!   whole desktop, the window in front and the taskbar, never an excluded
//!   app's window or this app's own ([`desktop`]).
//! - input: UIA patterns (Invoke, Toggle, Select, Value, SetFocus) for
//!   element lines and posted window messages for raw lines in background
//!   mode, never moving the pointer ([`background`]); SendInput tagged with
//!   EVENT_TAG in drive mode, with the real pointer anywhere on the screen
//!   (or on the bound app's windows in Private mode), refused while the
//!   person holds a modifier ([`keys`]).
//! - open: an app from the Start menu's list, a local folder or an https
//!   link the person approved, through the shell; never a script, a shell
//!   or arguments ([`open`], `win::open`).
//! - user monitor: low-level keyboard and mouse hooks; Esc twice stops
//!   everything, the person's input in Drive stops the running command
//!   (never input on the app's own windows, `--ui-pid`) ([`hooks`],
//!   `win::monitor`).
//!
//! Everything that decides something is OS-neutral and tested on any OS.
//! The `win` module only calls the Windows APIs and is compiled on Windows
//! (checked from a Mac with `make check-windows`).

pub mod background;
pub mod brain;
pub mod desk;
pub mod desktop;
pub mod frame;
pub mod hooks;
pub mod keys;
pub mod mask;
pub mod open;
pub mod reuse;
pub mod sites;
pub mod staging;
pub mod uia;
pub mod winlist;

#[cfg(windows)]
pub mod win;

use freefall_client_core::fakes;
use freefall_client_core::runner::{self, Args, FAKE_TARGET, RunHooks};

pub const CLIENT_NAME: &str = concat!(
    "freefall-windows/",
    env!("CARGO_PKG_VERSION_MAJOR"),
    ".",
    env!("CARGO_PKG_VERSION_MINOR")
);

/// Shown before the first frame: what is shared, with whom, and how to stop.
pub fn disclosure(a: &Args) -> String {
    let display = a.display.unwrap_or(1);
    let what = match &a.private {
        Some(_) if a.desk.is_some() => "only its own browser (a desk), never your screen".to_string(),
        Some(name) => format!("only the windows of {name} (Private mode)"),
        None if a.desktop => "your whole desktop (the display with the window in front)".to_string(),
        None if !a.exclude_apps.is_empty() => format!(
            "your full screen (display {display}), with the windows of {} blacked out",
            a.exclude_apps.join(", ")
        ),
        None => format!("your full screen (display {display})"),
    };
    if a.desk.is_some() {
        // Nothing of the person's is shared or taken, so nothing is promised
        // that only holds for their screen: no border, no Esc twice.
        return format!(
            "Jump Master is sharing {what} with the brain at {} until this run ends. \
             Nothing is drawn on your screen, and your keyboard and pointer are never taken. \
             Esc does not stop a desk: stop it in the Jump Master window, or close this terminal.",
            a.brain
        );
    }
    format!(
        "Jump Master is sharing {what} with the brain at {} until this run ends. \
         Windows draws a yellow border around what is shared. Press Esc twice to stop everything. \
         Esc twice may not reach Jump Master while a window running as administrator has focus, \
         so the agent stops acting until you click a normal window; close this terminal to stop for good.",
        a.brain
    )
}

/// The binary: `--fake` runs the fake backends on any OS; otherwise the real
/// Windows backends (Windows only).
pub fn main() -> i32 {
    let mut args: Vec<String> = std::env::args().skip(1).collect();
    if let [flag, path, page @ ..] = &args[..]
        && flag == "--picture"
    {
        return match page {
            [] => picture(path, 0),
            [n] if n.parse::<u32>().is_ok_and(|n| n > 0) => picture(path, n.parse::<u32>().unwrap_or(1) - 1),
            _ => {
                eprintln!("--picture takes a file and a page number");
                2
            }
        };
    }
    // An empty task goes with a Live session, which needs none.
    if let Ok(task) = std::env::var("FREEFALL_PC_TASK")
        && !task.trim().is_empty()
    {
        args.extend(["--text".to_string(), task]);
    }
    let a = match runner::parse_args(&args) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("{e}");
            return 2;
        }
    };
    let print = |line: String| println!("{line}");
    let result = if a.fake {
        // --fake never starts a brain: it is the Start menu entry's check
        // for one that already answers.
        let backends = fakes::backends(a.private.as_ref().map(|_| FAKE_TARGET)).0;
        runner::run_with_output(CLIENT_NAME, &a, backends, RunHooks::fake(), print).map_err(explain)
    } else if let Some(endpoint) = &a.desk {
        run_desk(&a, endpoint, print)
    } else {
        run_real(&a, print)
    };
    runner::exit_code(result)
}

/// `--picture PATH [PAGE]`: one file as a JPEG on stdout (`win::picture`), of
/// a PDF the page with that number, or the first. Exit code 3: it has no such
/// page. Nothing else starts: no session, no capture, no network.
#[cfg(windows)]
fn picture(path: &str, page: u32) -> i32 {
    use std::io::Write;
    let made = match win::init().and_then(|()| win::picture::picture(path, page)) {
        Ok(Some(jpeg)) => Ok(jpeg),
        Ok(None) => return 3,
        Err(e) => Err(e),
    };
    match made.and_then(|jpeg| std::io::stdout().write_all(&jpeg).map_err(|e| e.to_string())) {
        Ok(()) => 0,
        Err(e) => {
            eprintln!("{e}");
            1
        }
    }
}

#[cfg(not(windows))]
fn picture(_path: &str, _page: u32) -> i32 {
    eprintln!("Pictures of files are made on Windows only.");
    2
}

/// A desk run: the session is bound to the browser at `endpoint`, which the
/// Jump Master app started for it. No hooks watch the person's keyboard or
/// mouse: a desk never takes them, and the app stops a desk by ending it.
fn run_desk(a: &Args, endpoint: &str, output: impl FnMut(String)) -> Result<(), String> {
    eprintln!("{}", disclosure(a));
    let (backends, target) = desk::backends(endpoint)?;
    let hooks = RunHooks {
        target,
        user_events: Box::new(Vec::new),
    };
    runner::run_with_output(CLIENT_NAME, a, backends, hooks, output)
}

/// A real run, with the bundled brain started first when none listens
/// (public #1213), before anything is shared.
fn run_real(a: &Args, print: impl FnMut(String)) -> Result<(), String> {
    let exe = std::env::current_exe().unwrap_or_default();
    let mut started = brain::ensure(&a.brain, &exe, brain::START_WAIT)?;
    if let Some(b) = &started {
        for note in b.notes() {
            eprintln!("brain: {note}");
        }
    }
    eprintln!("{}", disclosure(a));
    let result = real(a, print);
    match &mut started {
        // The brain this run started: if it died, its own output says why.
        Some(b) => result.map_err(|e| match b.exited() {
            Some(why) => format!("{e}\n{why}"),
            None => e,
        }),
        None => result.map_err(explain),
    }
}

/// "cannot reach the brain" alone does not say what to do: add how to start
/// one. Only for a brain this run did not start.
pub fn explain(error: String) -> String {
    if error.starts_with("cannot reach the brain:") {
        format!("{error}\n{}", brain::START_HINT)
    } else {
        error
    }
}

#[cfg(windows)]
fn real(a: &Args, output: impl FnMut(String)) -> Result<(), String> {
    win::init()?;
    let target = a.private.as_deref().map(win::find_target).transpose()?;
    // `--private pid:N`: the session knows the app by its name, not its pid.
    let named;
    let a = match (&a.private, target) {
        (Some(spec), Some(t)) if spec.starts_with("pid:") => {
            let image = win::probe::image_path(t.pid);
            named = Args {
                private: Some(winlist::session_app_name(spec, image.as_deref())),
                ..a.clone()
            };
            &named
        }
        _ => a,
    };
    // An app on the exclusion list is never shared, by name or by pid. Only
    // a known match refuses: an app whose path cannot be read is shared.
    if let Some(t) = target
        && !a.exclude_apps.is_empty()
        && win::probe::image_path(t.pid).is_some_and(|path| mask::is_excluded(&path, &a.exclude_apps))
    {
        return Err("This app is on your list of apps Jump Master never shares.".into());
    }
    if let Ok(expected) = std::env::var("FREEFALL_PC_TARGET") {
        let actual = target.map(|t| format!("{}-{}", t.pid, t.start_time));
        if actual.as_deref() != Some(expected.as_str()) {
            return Err("The selected app changed. Bring it to the front and select it again.".into());
        }
    }
    let backends = win::backends_for(
        target,
        a.mode == freefall_client_core::protocol::Mode::Background,
        &a.exclude_apps,
        a.display.is_some(),
        a.ui_pid.unwrap_or(0),
        &a.exclude_sites,
    )?;
    let scope = if a.mode == freefall_client_core::protocol::Mode::Background {
        target.ok_or("no_target_app")?.pid
    } else {
        0
    };
    let monitor = win::monitor::Monitor::with_ui(scope, a.ui_pid.unwrap_or(0))?;
    let hooks = RunHooks {
        // Unused without --private (full screen binds nothing).
        target: target.unwrap_or(FAKE_TARGET),
        // The session owns the monitor; the hooks come off when it ends.
        user_events: Box::new(move || monitor.drain()),
    };
    runner::run_with_output(CLIENT_NAME, a, backends, hooks, output)
}

#[cfg(not(windows))]
fn real(_: &Args, _: impl FnMut(String)) -> Result<(), String> {
    let _ = RunHooks {
        target: FAKE_TARGET,
        user_events: Box::new(Vec::new),
    };
    Err("the real Windows backends run on Windows only; use --fake here".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn client_name_reports_the_package_release() {
        let release = CLIENT_NAME.strip_prefix("freefall-windows/").unwrap();
        assert!(release.split('.').eq(env!("CARGO_PKG_VERSION").split('.').take(2)));
    }

    #[test]
    fn the_disclosure_names_what_is_shared() {
        let full = runner::parse_args(&["--fake".to_string()]).unwrap();
        assert!(disclosure(&full).contains("full screen"));
        assert!(disclosure(&full).contains("Esc twice"));
        assert!(
            disclosure(&full).contains("running as administrator has focus"),
            "the hooks' known gap is said"
        );
        let private = runner::parse_args(&["--private".to_string(), "notepad".to_string()]).unwrap();
        assert!(disclosure(&private).contains("only the windows of notepad"));
        let pid = runner::parse_args(&["--private".to_string(), "pid:4242".to_string()]).unwrap();
        assert!(disclosure(&pid).contains("only the windows of pid:4242"));
        assert!(disclosure(&full).contains("(display 1)"));
        let desk: Vec<String> = ["--mode", "background", "--desk", "ws://127.0.0.1:9/devtools/browser/a"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        let desk = disclosure(&runner::parse_args(&desk).unwrap());
        assert!(
            desk.contains("only its own browser") && desk.contains("never your screen"),
            "{desk}"
        );
        assert!(
            !desk.contains("Press Esc twice") && !desk.contains("yellow border"),
            "a desk promises nothing that only holds for the screen: {desk}"
        );
        assert!(desk.contains("stop it in the Jump Master window"), "{desk}");
        let second = runner::parse_args(&["--display".to_string(), "2".to_string()]).unwrap();
        assert!(
            disclosure(&second).contains("your full screen (display 2)"),
            "the chosen display is named"
        );
    }

    #[test]
    fn a_refused_brain_says_how_to_start_one() {
        let refused = "cannot reach the brain: connection refused (os error 10061)".to_string();
        let explained = explain(refused.clone());
        assert!(explained.starts_with(&refused));
        assert!(explained.contains("freefall-brain.cmd"), "{explained}");
        assert!(explained.contains("--port"), "{explained}");
        let other = "handshake failed: bad response".to_string();
        assert_eq!(explain(other.clone()), other);
    }

    #[test]
    fn real_backends_say_where_they_run() {
        #[cfg(not(windows))]
        assert!(
            real(&runner::parse_args(&[]).unwrap(), |_| {})
                .unwrap_err()
                .contains("Windows only")
        );
    }
}
