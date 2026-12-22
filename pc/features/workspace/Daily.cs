using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

sealed class Agenda {
    public Notebook.Note Note;
    public string Text;
    public DateTime Due;
    public int Index;
    public bool Suggested,Priority;
    static readonly Regex TaskLine=new Regex(@"^\s*(?:[-*] )?\[([ xX])\]\s+(.+)$");
    public static bool IsOpen(string text){return TaskLine.Match(text).Groups[1].Value==" ";}
    static readonly Regex Promise=new Regex(@"^\s*(?:I will |we will |follow up |action:|deadline:)",RegexOptions.IgnoreCase);
    static readonly Regex Date=new Regex(@"\bdue (\d{4}-\d{2}-\d{2})\b",RegexOptions.IgnoreCase);
    public static IEnumerable<Agenda> From(Notebook.Note n){
        int start=0;
        foreach(string line in n.Body.Split('\n')){
            string text=line.TrimEnd('\r');
            var check=TaskLine.Match(text);
            if(check.Success?check.Groups[1].Value==" ":Promise.IsMatch(text)){
                DateTime date;
                if(!DateTime.TryParseExact(Date.Match(text).Groups[1].Value,"yyyy-MM-dd",CultureInfo.InvariantCulture,
                    DateTimeStyles.None,out date))date=DateTime.MaxValue;
                yield return new Agenda{Note=n,Text=text,Index=start,Due=date,Suggested=!check.Success,
                    Priority=check.Success && check.Groups[2].Value.StartsWith("!")};
            }
            start+=line.Length+1;
        }
    }
    public static IEnumerable<Agenda> Ordered(IEnumerable<Notebook.Note> notes){
        return notes.SelectMany(From).OrderBy(x=>x.Suggested).ThenBy(x=>x.Due).ThenByDescending(x=>x.Priority);
    }
    // The editor can normalize LF to CRLF. Match by ordinal only while all lines agree.
    public Agenda Locate(string body){
        var copy=new Notebook.Note{Body=body};
        if(Note.Body.Replace("\r\n","\n")==body.Replace("\r\n","\n")){
            int line=Note.Body.Take(Index).Count(c=>c=='\n');
            int at=0;
            while(line-- > 0)at=body.IndexOf('\n',at)+1;
            return From(copy).FirstOrDefault(x=>x.Index==at && x.Text==Text);
        }
        return null;
    }
    public string Caption(){
        var label=Suggested?Text.Trim():TaskLine.Match(Text).Groups[2].Value.Trim();
        if(!Suggested && Due!=DateTime.MaxValue){
            var shorter=Date.Replace(label,"",1).Trim();
            if(shorter!="")return shorter;
        }
        return label;
    }
    public string When(DateTime day){
        return Suggested?"Possible follow-up":Due==DateTime.MaxValue?"No date":Due<day?"Overdue since "+Due.ToString("d"):Due==day?"Today":Due.ToString("d");
    }
}
partial class Desktop {
    Task Check_Agenda(){
        var note=new Notebook.Note{Body="I will call\r\n- [ ] Review due 2027-05-01\n[x] sent\n[ ] ship due 2027-04-30"};
        var list=Agenda.Ordered(new[]{note}).ToArray();
        if(list.Length!=3 || !list[0].When(new DateTime(2027,5,1)).StartsWith("Overdue") || !list[2].Suggested ||
            !note.Body.Substring(list[1].Index).StartsWith("- [ ] Review"))throw new Exception("Agenda order");
        var repeated=new Notebook.Note{Body="[ ] call\n[ ] call"};
        var task=Agenda.From(repeated).Last();
        if(task.Locate("[ ] call\r\n[ ] call").Index!=10 || task.Locate("[ ] call")!=null ||
            list[0].Locate("Different project\n[ ] ship due 2027-04-30")!=null || task.Caption()!="call")throw new Exception("Repeated tasks");
        return Task.FromResult(0);
    }
    sealed partial class Workspace {
        Button daily;
        TextBlock dailyLabel;
        void UpdateToday(){
            int due=book.Find("").SelectMany(Agenda.From).Count(a=>!a.Suggested && a.Due<=DateTime.Today);
            string label=due==0?"Today":"Today   ·   "+due+" due";
            dailyLabel.Text=label;
            System.Windows.Automation.AutomationProperties.SetName(daily,label);
        }
        static void ResultRow(StackPanel list,string label,string body,params Button[] buttons){
            var row=new DockPanel();
            var actions=new WrapPanel{VerticalAlignment=VerticalAlignment.Center};
            DockPanel.SetDock(actions,Dock.Right);row.Children.Add(actions);
            foreach(var b in buttons){b.Margin=Theme.Before;actions.Children.Add(b);}
            var detail=new StackPanel{Margin=Theme.After};
            detail.Children.Add(Ui.FactLine(label));
            var text=Ui.Text(body,Theme.BodyStrong,Token.Ink);
            text.TextWrapping=TextWrapping.Wrap;text.Margin=Theme.NoteGap;
            detail.Children.Add(text);row.Children.Add(detail);
            var rule=new Border{Child=row,Padding=Theme.SurfacePad,BorderThickness=Theme.Rule};
            Ui.Paint(rule,Border.BorderBrushProperty,Token.Line);list.Children.Add(rule);
        }
        void VisitTask(Window page,Agenda item,bool finish){
            page.Close();OpenNote(item.Note);
            if(active==null || active.Id!=item.Note.Id || Dirty())return;
            var target=active.Number==item.Note.Number?item.Locate(editor.Text):null;
            if(target==null){Tell("The task changed. Check the current note.");return;}
            editor.Focus();
            if(finish && !target.Suggested){
                editor.Select(target.Index+target.Text.IndexOf("[ ]",StringComparison.Ordinal)+1,1);
                editor.SelectedText="x";
                Tell("Marked done in your draft. Save the note to keep it or press Ctrl + Z to undo.");
            }
            editor.Select(target.Index,target.Text.Length);
            editor.ScrollToLine(editor.GetLineIndexFromCharacterIndex(target.Index));
        }
        void Daily(){
            var day=DateTime.Today;
            var page=Sheet("Today");
            var pane=new DockPanel{Margin=Theme.WindowPad};page.Content=pane;
            DockTop(pane,Ui.Text(day.ToString("D"),Theme.SayLarge,Token.Ink));
            var filter=Ui.TextField("Find a project or task",160);
            DockTop(pane,Ui.Field("Find a project or task",filter));
            var options=new WrapPanel();DockTop(pane,options);
            options.Children.Add(Ui.Plain("What needs me?","Review marked lines across all saved notes",()=>Decisions(page)));
            if(!standalone)options.Children.Add(Ui.Plain("Due this week","See what is due from your calendar link",()=>host.OpenDue(page)));
            var due=Ui.Toggle("Due or overdue");due.Margin=Theme.After;options.Children.Add(due);
            var suggestions=Ui.Toggle("Include possible follow-ups");options.Children.Add(suggestions);
            var summary=Ui.FactLine("");DockTop(pane,summary);
            var list=new StackPanel();var scroll=ScrollArea(list);pane.Children.Add(scroll);
            var entries=Agenda.Ordered(book.Find("")).ToArray();
            int limit=30;
            Action render=null;
            render=delegate{
                list.Children.Clear();
                var term=filter.Text.Trim();
                var picks=entries.Where(a=>(!a.Suggested || suggestions.IsChecked==true) &&
                    (due.IsChecked!=true || a.Due<=day) &&
                    (a.Note.Title+" "+a.Text).IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0).ToArray();
                int late=picks.Count(a=>!a.Suggested && a.Due<day),today=picks.Count(a=>!a.Suggested && a.Due==day);
                summary.Text=Ui.Facts(late+" overdue",today+" due today",picks.Length+" total");
                foreach(var item in picks.Take(limit)){
                    var open=Ui.Secondary("Open","Open "+item.Note.Title,()=>VisitTask(page,item,false));
                    var done=Ui.Plain("Mark done","Mark done in a draft of "+item.Note.Title,()=>VisitTask(page,item,true));
                    ResultRow(list,Ui.Facts(item.When(day),item.Note.Title),item.Caption(),item.Suggested?new[]{open}:new[]{done,open});
                }
                if(picks.Length>limit)list.Children.Add(Ui.Secondary("Show more","Show more tasks",delegate{limit+=30;render();}));
                if(picks.Length==0){
                    list.Children.Add(Ui.Text(term!=""?"No matches. Try a shorter search.":due.IsChecked==true?
                        "Nothing due today or overdue.":"No open tasks in saved notes.",Theme.Say,Token.Ink));
                    list.Children.Add(Ui.Note("To add a task, save a note with a line like this."));
                    list.Children.Add(Ui.Text("[ ] Review the plan due "+day.ToString("yyyy-MM-dd",CultureInfo.InvariantCulture),Theme.BodyStrong,Token.Ink));
                }
            };
            Action reset=delegate{limit=30;scroll.ScrollToTop();render();};
            filter.TextChanged+=delegate{reset();};suggestions.Click+=delegate{reset();};due.Click+=delegate{reset();};
            page.Loaded+=delegate{filter.Focus();};render();page.ShowDialog();
        }
    }
}
