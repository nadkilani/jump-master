using System;
using System.Collections.Generic;
using System.Linq;

// An open app as the lists show it. No window and no process here, so it also runs on Linux
// (pc/tests/test_app_list.py). The entry in the list itself stays "WINWORD   \u00B7   4312 \u00B7 Letter - Word":
// notes, routines, hidden apps and the run checks go by the program name in it.
sealed class AppEntry {
    public string Item, Id, Program, Number, Name, Title, Marks, Label;
    // name: what the app calls itself, or "" when that is not known. title: its window's title as the
    // entry says it. What else the entry says ("display 2", "administrator") is always shown.
    public static AppEntry Of(string item,string id,string name,string title){
        int cut=item.IndexOf("   \u00B7   ",StringComparison.Ordinal);
        var parts=item.Substring(cut+7).Split(new[]{" \u00B7 "},StringSplitOptions.None).ToList();
        var app=new AppEntry{Item=item,Id=id,Program=item.Substring(0,cut),Number=parts[0],Name=DisplayLayout.Title(name),Title=""};
        if(app.Name=="")app.Name=app.Program;
        parts.RemoveAt(0);
        if(!String.IsNullOrEmpty(title) && parts.Remove(title))app.Title=title;
        app.Marks=String.Concat(parts.Select(p=>" \u00B7 "+p));
        return app;
    }
    // The name alone, unless another open app has the same one. Then the window's title tells them
    // apart, and the process number when that is the same too.
    public static void SetLabels(IList<AppEntry> apps){
        foreach(var alike in apps.GroupBy(a=>a.Name,StringComparer.OrdinalIgnoreCase))
            foreach(var a in alike){
                bool one=alike.Count()==1, told=one || (a.Title!="" && alike.Count(b=>b.Title.Equals(a.Title,StringComparison.OrdinalIgnoreCase))==1);
                a.Label=a.Name+(one || a.Title==""?"":" \u00B7 "+a.Title)+(told?"":" \u00B7 "+a.Number)+a.Marks;
            }
    }
    // Typing finds an app by its own name or its program name (word and winword), or by its whole number.
    public static IEnumerable<AppEntry> Find(IEnumerable<AppEntry> apps,string typed){
        string q=typed.Trim();
        return apps.Where(a=>a.Name.IndexOf(q,StringComparison.OrdinalIgnoreCase)>=0 || a.Program.IndexOf(q,StringComparison.OrdinalIgnoreCase)>=0 || a.Number==q)
            .OrderByDescending(a=>a.Name.StartsWith(q,StringComparison.OrdinalIgnoreCase) || a.Program.StartsWith(q,StringComparison.OrdinalIgnoreCase))
            .ThenBy(a=>a.Label,StringComparer.OrdinalIgnoreCase);
    }
}
