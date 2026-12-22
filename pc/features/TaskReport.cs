using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Task report (#45): after a task finishes or fails, the home screen shows its
// timing on one fact line and offers "Save report". The report comes from the
// worker (pc/freefall_pc/features/task_report.py) and stays in memory. It is
// written only when the person saves it, to the place they pick, and is the
// exact text the preview shows. By default it leaves out the task, typed text,
// key names, labels and window titles; a check box adds the task and the
// steps in full. Screenshots are never in it. Nothing is uploaded.
partial class Desktop {
    string reportText, reportDetailed;
    bool reportLive;               // the report is a Live session's: offered after Stop too
    TextBlock reportFacts, resultLine;
    FrameworkElement reportCard;   // the Save report link

    void Init_TaskReport(){
        // The result of the last task, as one sentence directly under the field.
        resultLine=Ui.Text("",Theme.Body,Token.Ink);
        resultLine.TextWrapping=TextWrapping.Wrap;resultLine.TextTrimming=TextTrimming.None;resultLine.Visibility=Visibility.Collapsed;
        AddDashboardCard(100,delegate{return resultLine;});
        // The timings and Save report: quiet links in the row under the activity (Main.xaml DoneLinks).
        reportFacts=Ui.FactLine();
        reportFacts.TextWrapping=TextWrapping.NoWrap;reportFacts.TextTrimming=TextTrimming.CharacterEllipsis;
        reportFacts.VerticalAlignment=VerticalAlignment.Center;
        var save=Ui.Plain("Save report","Save a report of this task",delegate{SaveReport();});save.Padding=Theme.LinkPad;save.Margin=Theme.Between;
        DockPanel.SetDock(save,Dock.Right);
        DoneLinks.Children.Insert(1,save);DoneLinks.Children.Add(reportFacts);
        reportCard=save;

        On("task_report",e=>{
            object uncheckedFlag;
            reportUnchecked=e.Data.TryGetValue("result_unchecked",out uncheckedFlag) && true.Equals(uncheckedFlag);
            reportText=Text(e.Data,"report");reportDetailed=Text(e.Data,"detailed");
            object liveFlag;
            reportLive=e.Data.TryGetValue("live",out liveFlag) && true.Equals(liveFlag);
            // Only when all three were measured: a timing that is not known is left out, not shown.
            string screen=Millis(e.Data,"screen_ms"), model=Millis(e.Data,"model_ms"), app=Millis(e.Data,"app_ms");
            reportFacts.Text=screen==null || model==null || app==null?"":
                Ui.Facts("Screen to model "+screen,"model to first step "+model,"app response "+app);
        });
        TaskStarting+=delegate{reportText=reportDetailed=null;reportLive=false;ShowResult(null);ShowReportCard(false);};
        // The heading says the outcome (OutcomeHeading, App.cs ShowHome). The line under the field
        // says it in full only when the heading had to shorten it, so no fact shows twice. The demo's
        // heading and its rows say that it finished and sent nothing.
        TaskEnded+=r=>{
            string sentence=ResultSentence(r);
            ShowResult(sentence,!(demoRan && r.Outcome=="done") && (doneHeading==null || (r.Outcome!="stopped" && !HeadingSaysAll(doneHeading,sentence))));
            ShowReportCard(OfferReport(r.Outcome));ShowHome();
        };
        SettingsSaved+=delegate{ShowReportCard(false);};
        // The report belongs to the activity above it: when that is cleared, so is the offer.
        ConversationCleared+=delegate{reportText=reportDetailed=null;reportLive=false;ShowResult(null);ShowReportCard(false);};
        HomeReset+=delegate{reportText=reportDetailed=null;reportLive=false;ShowResult(null);ShowReportCard(false);};
        ShowReportCard(false);
    }
    // A stopped task has no report. A Live session does: End is how it finishes.
    bool OfferReport(string outcome){
        return (outcome!="stopped" || reportLive) && reportText!=null;
    }
    // "Dry run finished, nothing was sent to your apps." from the task's answer or problem.
    string ResultSentence(TaskResult r){
        string said=r.Outcome=="stopped"?(reportLive?"Live ended":"You stopped the task"):r.Outcome=="done"?r.Answer:lastError;
        if(String.IsNullOrWhiteSpace(said))said=r.Outcome=="done"?"Done":"The task did not finish";
        said=said.Replace('\n',' ').Trim();
        said=Char.ToUpperInvariant(said[0])+said.Substring(1);
        return ".?".IndexOf(said[said.Length-1])>=0?said:said+".";
    }
    // A finished task's heading: the first line of its answer or problem (the heading cuts it
    // at the window's edge); else "Done", "Stopped" or "The task did not finish".
    static string OutcomeHeading(TaskResult r,string problem){
        if(r.Outcome=="stopped")return "Stopped";
        string said=r.Outcome=="done"?r.Answer:problem;
        if(String.IsNullOrWhiteSpace(said))return r.Outcome=="done"?"Done":"The task did not finish";
        said=said.Trim().Split('\n')[0].Trim();
        return Char.ToUpperInvariant(said[0])+said.Substring(1);
    }
    // Longer than this, a heading may be cut at the window's edge (34 px semibold in about 670 px).
    const int HeadingChars=36;
    // Does the heading say all of the result sentence, so the line under the field would repeat it?
    static bool HeadingSaysAll(string heading,string sentence){
        return heading!=null && heading.Length<=HeadingChars && SameWords(heading,sentence);
    }
    // The last activity row, left out while the result sentence above says the same.
    FrameworkElement sameAsResult;
    void ShowResult(string sentence,bool line=true){
        resultLine.Text=sentence??"";
        resultLine.Visibility=Show(sentence!=null && line);
        if(sameAsResult!=null){sameAsResult.Visibility=Visibility.Visible;sameAsResult=null;}
        var last=Feed.Children.Count==0?null:Feed.Children[Feed.Children.Count-1] as FrameworkElement;
        if(sentence!=null && last!=null && RowTexts(last).Any(t=>SameWords(t,sentence))){
            last.Visibility=Visibility.Collapsed;sameAsResult=last;
        }
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
    }
    // Every text of an activity row (its label and its words).
    static IEnumerable<string> RowTexts(DependencyObject row){
        var t=row as TextBlock;
        if(t!=null)yield return t.Text??"";
        foreach(var child in LogicalTreeHelper.GetChildren(row).OfType<DependencyObject>())
            foreach(var s in RowTexts(child))yield return s;
    }
    // The same words, whatever the case, the spaces at the ends and a closing full stop.
    static bool SameWords(string a,string b){
        Func<string,string> norm=x=>(x??"").Trim().TrimEnd('.').Trim().ToLowerInvariant();
        return norm(a).Length>0 && norm(a)==norm(b);
    }
    void ShowReportCard(bool on){
        reportCard.Visibility=Show(on);
        reportFacts.Visibility=Show(on && reportFacts.Text.Length>0);
        Fill(Dashboard,dashboardSlots);
        // No empty gap on the home screen while no block is showing.
        Dashboard.Visibility=Show(Dashboard.Children.OfType<UIElement>().Any(c=>c.Visibility==Visibility.Visible));
        ShowLinks();
        FitFeed(Scroll.Visibility==Visibility.Visible && !liveOn);
    }
    static string Text(Dictionary<string,object> data,string key){
        object v;return data.TryGetValue(key,out v)?v as string:null;
    }
    // "16 ms", or null when the worker measured nothing. Never 0 for unknown.
    static string Millis(Dictionary<string,object> data,string key){
        object v;
        if(!data.TryGetValue(key,out v) || v==null || v is bool)return null;
        try{
            double ms=Convert.ToDouble(v,System.Globalization.CultureInfo.InvariantCulture);
            return ms<1?"under 1 ms":Math.Round(ms).ToString("0")+" ms";
        }
        catch(Exception){return null;}
    }

    // What the file will hold: the worker's report and this PC's versions.
    string ReportPreview(bool detailed){
        string body=detailed?reportDetailed:reportText;
        if(body==null)return null;
        return body+VersionLines();
    }
    // This PC's versions, as the last lines of a report.
    static string VersionLines(){
        var exe=System.Diagnostics.FileVersionInfo.GetVersionInfo(typeof(Desktop).Assembly.Location).FileVersion;
        return "Jump Master: "+(String.IsNullOrEmpty(exe) || exe=="0.0.0.0"?"unknown":exe)+"\nWindows build: "+(WindowsValue("CurrentBuildNumber")??"unknown")+"\n";
    }
    // A text value of the Windows version key, or null.
    static string WindowsValue(string name){
        try{
            using(var k=Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion"))
                if(k!=null && k.GetValue(name) is string)return (string)k.GetValue(name);
        }catch(Exception){}
        return null;
    }
    static void WriteReport(string path,string text){
        File.WriteAllText(path,text,new UTF8Encoding(false));
    }

    // The preview, then the place to save. Nothing is written before Save report and a chosen file.
    void SaveReport(){
        if(reportText==null || Busy)return;
        var dialog=new Window{Title="Save report",Owner=win,ShowInTaskbar=false,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            Width=Theme.DialogWidth,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,UseLayoutRounding=true};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        var stack=new StackPanel{Margin=Theme.WindowPad};
        stack.Children.Add(Ui.FactLine("Report of this task","Nothing is saved until you choose a place"));
        var detailed=Ui.Toggle("Include the task, spoken and typed text, key names and labels");detailed.Margin=Theme.NoteGap;
        stack.Children.Add(detailed);
        var preview=Ui.TextArea("Report preview",0);
        preview.IsReadOnly=true;preview.IsReadOnlyCaretVisible=true;preview.Height=Theme.MenuMax;preview.Margin=Theme.NoteGap;
        preview.Text=ReportPreview(false);
        detailed.Checked+=delegate{preview.Text=ReportPreview(true);};
        detailed.Unchecked+=delegate{preview.Text=ReportPreview(false);};
        stack.Children.Add(preview);
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var cancel=Ui.Secondary("Don't save","Don't save the report",delegate{dialog.DialogResult=false;});
        cancel.IsCancel=true;cancel.IsDefault=true;cancel.Margin=Theme.After;
        var save=Ui.Primary("Save report","Save report",delegate{
            var pick=new Microsoft.Win32.SaveFileDialog{FileName="jump-master-report-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".txt",
                DefaultExt=".txt",Filter="Text file|*.txt",AddExtension=true,OverwritePrompt=true};
            if(pick.ShowDialog(dialog)!=true)return;
            try{WriteReport(pick.FileName,preview.Text);dialog.DialogResult=true;}
            catch(Exception x){MessageBox.Show(dialog,"Could not save the report. "+x.Message,"Save report");}
        });
        buttons.Children.Add(cancel);buttons.Children.Add(save);stack.Children.Add(buttons);
        dialog.Content=stack;
        dialog.Loaded+=delegate{cancel.Focus();};
        dialog.ShowDialog();
    }

    async Task Check_TaskReport(){
        const string sentinel="SENTINEL-73519";
        Restore();Back();
        Prompt.Text="Fill in "+sentinel;
        await Run();
        if(!finished || failed)throw new Exception("Demo failed before the report check");
        if(reportText==null || reportCard.Visibility!=Visibility.Visible)throw new Exception("No report after a finished task");
        // The demo measures no app response, so the timings are left out rather than shown as not known.
        if(reportFacts.Text.Length>0 || reportFacts.Visibility==Visibility.Visible)throw new Exception("Timings shown with one not known: "+reportFacts.Text);
        // The outcome leads: the demo's own heading on the first screen, else the outcome in one
        // line. The sentence under the field shows only when the heading shortened it.
        string want=demoRan?"Demo finished":OutcomeHeading(new TaskResult{Outcome="done",Answer=answer},"");
        if(Headline.Text!=want || (!demoRan && doneHeading!=want))throw new Exception("After a finished task the heading is "+Headline.Text+", want "+want);
        if(resultLine.Text.Length==0 || (resultLine.Visibility==Visibility.Visible)==(demoRan || HeadingSaysAll(Headline.Text,resultLine.Text)))
            throw new Exception("The result sentence is missing or repeats the heading: "+Headline.Text+" / "+resultLine.Text);
        // The activity does not end with the same words again.
        var shownRows=Feed.Children.OfType<FrameworkElement>().Where(r=>r.Visibility==Visibility.Visible).ToList();
        if(shownRows.Count>0 && RowTexts(shownRows[shownRows.Count-1]).Any(t=>SameWords(t,resultLine.Text)))
            throw new Exception("The last activity row repeats the result: "+resultLine.Text);
        OutcomeHeadings();
        string plain=ReportPreview(false), full=ReportPreview(true);
        // "hello from " starts the line the demo model types (src/freefall/providers/fake.py).
        if(plain.Contains(sentinel) || plain.Contains("hello from "))throw new Exception("The default report holds typed text");
        if(!full.Contains(sentinel) || !full.Contains("hello from "))throw new Exception("The detailed report lacks the task or typed text");
        if(!plain.Contains("screen to model ") || !plain.Contains("Model: demo"))throw new Exception("The report lacks timings or the model");
        string path=Path.Combine(Path.GetTempPath(),"jump-master-report-check.txt");
        try{
            WriteReport(path,plain);
            if(File.ReadAllText(path,Encoding.UTF8)!=plain || File.ReadAllBytes(path).Length!=new UTF8Encoding(false).GetByteCount(plain))
                throw new Exception("The saved report differs from the preview");
        }finally{if(File.Exists(path))File.Delete(path);}
        // A stopped task has no report; a new task hides the old one.
        var pending=Run();
        if(reportCard.Visibility==Visibility.Visible)throw new Exception("The old report is still offered during a new task");
        Stop();await pending;
        if(reportCard.Visibility==Visibility.Visible)throw new Exception("A stopped task offers a report");
        if(Headline.Text!=(demoRan?"Demo stopped":"Stopped"))throw new Exception("After Stop the heading is "+Headline.Text);
        await Run();
        if(reportCard.Visibility!=Visibility.Visible)throw new Exception("No report after the second finished task");
        // A Live session finishes with End, which is a stop: its report is still offered.
        if(OfferReport("stopped"))throw new Exception("A stopped task would offer a report");
        Dispatch(new Dictionary<string,object>{{"kind","task_report"},{"report","Live report\n"},{"detailed","Live report, in full\n"},{"live",true}});
        if(!reportLive || !OfferReport("stopped") || !ReportPreview(true).StartsWith("Live report, in full"))
            throw new Exception("Ending a Live session offers no report");
        Dispatch(new Dictionary<string,object>{{"kind","task_report"},{"report","Task report\n"},{"detailed","Task report\n"}});
        if(reportLive || OfferReport("stopped"))throw new Exception("A task report was taken for a Live one");
        Back();
        if(reportCard.Visibility==Visibility.Visible || reportText!=null)throw new Exception("The report outlived the cleared activity");
        if(doneHeading!=null || Headline.Text=="Demo finished" || Headline.Text=="Stopped")throw new Exception("The outcome heading outlived the cleared activity: "+Headline.Text);
    }
    // OutcomeHeading on its own: one short line from the answer or problem, or a plain word.
    static void OutcomeHeadings(){
        var cases=new[]{
            Tuple.Create("done","Saved the shopping list in Notepad.\nIt has 4 items.","","Saved the shopping list in Notepad."),
            Tuple.Create("done","","","Done"),
            Tuple.Create("stopped","Half done","","Stopped"),
            Tuple.Create("failed","","notepad closed before the list was saved","Notepad closed before the list was saved"),
            Tuple.Create("failed","","","The task did not finish"),
        };
        foreach(var c in cases){
            string got=OutcomeHeading(new TaskResult{Outcome=c.Item1,Answer=c.Item2},c.Item3);
            if(got!=c.Item4)throw new Exception("OutcomeHeading("+c.Item1+") is \""+got+"\", want \""+c.Item4+"\"");
        }
    }
}
