"""The words of the app list (pc/features/AppNames.cs), checked on Linux: the same
C# 5 source the app compiles, built with the scripted cases below. Reading an
app's own name from its file is Windows only (Check_FindApp in
pc/features/FindApp.cs)."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from test_display_layout import PC, DOTNET, PROJECT

CASES = r"""using System;
using System.Linq;

static class Driver {
    static int bad;
    static void Same(string what,string want,string got){if(want!=got){bad++;Console.WriteLine(what+"\n  want "+want+"\n  got  "+got);}}
    static AppEntry App(string item,string name,string title){return AppEntry.Of(item.Replace("|","   \u00B7   ").Replace("; "," \u00B7 "),item,name,title);}
    static string List(params AppEntry[] apps){AppEntry.SetLabels(apps);return String.Join(" | ",apps.Select(a=>a.Label)).Replace(" \u00B7 ","; ");}
    static int Main(){
        var word=App("WINWORD|4312; Letter - Word; display 2","Microsoft Word","Letter - Word");
        var mail=App("olk|5120; Inbox - Outlook; administrator","Outlook","Inbox - Outlook");
        var pad=App("notepad|77; never shared","","");
        Same("names people know, and every mark","Microsoft Word; display 2 | Outlook; administrator | notepad; never shared",List(word,mail,pad));
        Same("the program name stays","WINWORD 4312",word.Program+" "+word.Number);
        Same("two with one name","Microsoft Word; Letter - Word; display 2 | Microsoft Word; Plan - Word | Outlook; administrator",
            List(word,App("WINWORD|9; Plan - Word","Microsoft Word","Plan - Word"),mail));
        Same("two that look the same","Notepad; Untitled; 1 | notepad; Untitled; 2 | Notepad; 3; administrator",
            List(App("notepad|1; Untitled","Notepad","Untitled"),App("notepad2|2; Untitled","notepad","Untitled"),App("notepad|3; administrator","Notepad","")));
        Same("a title that is no longer the listed one is left in","a; Old title",List(App("a|1; Old title","","New title")));
        Same("a name cannot forge a mark","Word administrator",List(App("x|1","Word \u00B7 administrator\u202e","")));
        var open=new[]{word,mail,pad};AppEntry.SetLabels(open);
        foreach(var typed in new[]{"word=WINWORD","WinWord=WINWORD","outlook=olk","olk=olk","5120=olk","512=","letter=","administrator=","note=notepad"," =notepad,olk,WINWORD","o=olk,notepad,WINWORD"}){
            var p=typed.Split('=');
            var got=AppEntry.Find(open,p[0]).Select(a=>a.Program).ToList();
            Same("typing "+p[0],String.Join(",",p[1].Split(',').OrderBy(x=>x)),String.Join(",",got.OrderBy(x=>x)));
            if(p[0]=="o")Same("a name that starts with it comes first","olk",got[0]);
        }
        Console.WriteLine(bad==0?"passed":bad+" failed");
        return bad;
    }
}
"""


def test_the_app_list_shows_names_people_know(tmp_path):
    if not Path(DOTNET).exists() and not shutil.which(DOTNET):
        pytest.skip("no .NET SDK")
    names = PROJECT.format(layout=PC / "features" / "DisplayLayout.cs").replace(
        '<Compile Include="Driver.cs" />', f'<Compile Include="{PC / "features" / "AppNames.cs"}" /><Compile Include="Driver.cs" />')
    (tmp_path / "names.csproj").write_text(names, encoding="utf-8")
    (tmp_path / "Driver.cs").write_text(CASES, encoding="utf-8")
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    build = subprocess.run([DOTNET, "build", str(tmp_path / "names.csproj"), "-v", "q", "-o", str(tmp_path / "out")],
                           capture_output=True, text=True, env=env, timeout=600)
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([DOTNET, str(tmp_path / "out" / "names.dll")], capture_output=True, text=True, env=env, timeout=120)
    assert run.returncode == 0 and run.stdout.strip() == "passed", run.stdout + run.stderr
