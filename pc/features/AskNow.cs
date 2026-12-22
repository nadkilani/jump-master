using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Microsoft.Win32;

partial class Desktop {
    bool AlternateAskKey {get{return cfg.OpenChoice==3 && cfg.OpenModifiers==ModCtrl && cfg.OpenKey=='J';}}
    void UpdateAskKey(){
        if(AskLocal==null || cfg==null)return;
        AskLocal.IsEnabled=previewCancel==null && !Busy && !paused && !live && !liveOn && !livePending && !taskLive;
        AskLocal.ToolTip=!AskLocal.IsEnabled?"Finish the current task or voice session to ask a question.":AlternateAskKey?"Ask on this PC (Ctrl + Shift + J)":"Ask on this PC (Ctrl + J)";
    }
    void Init_AskNow(){
        Ui.Role(AskLocal,Ui.RolePlain);
        ToolTipService.SetShowOnDisabled(AskLocal,true);
        UpdateAskKey();SettingsSaved+=UpdateAskKey;
        AskLocal.Click+=delegate{OpenQuestions();};
        win.PreviewKeyDown+=QuestionKey;
    }
    void QuestionKey(object sender,KeyEventArgs e){
        var modifiers=AlternateAskKey?ModifierKeys.Control|ModifierKeys.Shift:ModifierKeys.Control;
        if(e.Key!=Key.J || Keyboard.Modifiers!=modifiers || (sender==win && !Home.IsVisible))return;
        e.Handled=true;
        if(!e.IsRepeat)OpenQuestions();
    }
    void OpenQuestions(){
        if(PracticeBusy() || sessionLocked || speechPending || liveOn || replacing || mcpTaskId>0){
            // Keep this notice out of the task result and error fields.
            if(!closing && !sessionLocked && !reviewing){
                if(Floating){
                    SetState("shortcuts","Finish the current task or voice session first.",StateAttention+1);
                    escHint.Stop();escHint.Start();
                }else Add("Ask","Finish the current task or voice session first.");
            }
            return;
        }
        reviewing=true;
        try{
            var page=PreviewPage(Floating?bubble:win,"Ask on this PC");
            page.Content=new ScrollViewer{Content=QuestionPanel(page),VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
            page.ShowDialog();
        }catch(Exception){if(!closing)Add("Issue","Could not open the local preview.");}
        finally{reviewing=false;}
    }
    static readonly string[] SampleQuestions={
        "What if "+DayOfWeek.Saturday+" had no school visits?",
        "Cut travel by 10%",
        "Make this less formal",
        "Fit this on one page",
        "Find a time for "+TimeQuestion.Title("new york")+" and "+TimeQuestion.Title("berlin"),
        "Explore numbers",
        "What needs me?",
        ArrivalModel.Question
    };
    StackPanel QuestionPanel(Window page){
        var panel=new StackPanel{Margin=Theme.WindowPad};
        panel.Children.Add(Ui.Text("Ask on this PC",Theme.Heading,Token.Ink));
        panel.Children.Add(Ui.Note("It takes only questions worded like the samples below, about a sample or your own text. No model key needed."));
        var field=Ui.TextField("Your question",181);
        var source=Ui.TextArea("Optional source text or rows",12001);
        source.AcceptsTab=false;
        var status=Ui.Note("");
        PointPicker picker=null;
        QuestionVoice voice=null;
        Action ask=delegate{
            if(picker.Busy || sessionLocked || voice.Running)return;
            status.Text="";
            try{
                if(field.Text.Length>180 || source.Text.Length>12000)throw new FormatException("Shorten the question or the pasted material.");
                ShowAnswer(page,field.Text.Trim(),source.Text,picker.Selection);
            }catch(FormatException problem){status.Text=problem.Message;}
            catch(Exception){status.Text="This preview could not open. Check the source and try again.";}
            field.Focus();
        };
        var line=new DockPanel();
        var go=Ui.Primary("Try","Preview the answer",ask);
        go.Margin=Theme.Before;DockPanel.SetDock(go,Dock.Right);
        voice=new QuestionVoice(page,field,go,status,()=>!sessionLocked && !closing && !picker.Busy);
        DockPanel.SetDock(voice.Button,Dock.Right);
        line.Children.Add(go);line.Children.Add(voice.Button);line.Children.Add(field);
        var question=Ui.Field("What would you like to try?",line);question.Margin=Theme.RowGap;
        panel.Children.Add(question);
        var other=new WrapPanel{Margin=Theme.RowGap};
        var local=Ui.Secondary("Ask a local model","Review a question for a local model",delegate{
            if(picker.Busy || sessionLocked || voice.Running)return;
            string text=source.Text;
            var selected=picker.Selection;
            string material=QuestionWords.Material(text);
            var request=Converse(page,field.Text,QuestionWords.Start,material,q=>QuestionWords.StartingPreview(q,text));
            if(request==null || selected!=picker.Selection || text!=source.Text)return;
            field.Text=request;ask();
        });
        local.Margin=Theme.After;other.Children.Add(local);
        picker=new PointPicker(this,page,other,source,status,voice.End);
        panel.Children.Add(other);
        panel.Children.Add(status);
        var paste=new Expander{Header="Use your own text or rows",Margin=Theme.Above,Content=new StackPanel{Children={
            Ui.Note("Paste a paragraph, two cost columns without headings, or three columns with headings for labels, totals and included counts."),
            source,Ui.Plain("Clear source","Return to samples",delegate{picker.Clear();field.Focus();})
        }}};
        panel.Children.Add(paste);
        var examples=Ui.Note("Try a sample");examples.Margin=Theme.Above;panel.Children.Add(examples);
        source.TextChanged+=delegate{
            voice.End();status.Text="";
            if(picker.Selection!=null)paste.IsExpanded=true;
            examples.Text=source.Text.Length==0?"Try a sample":"Try a question with your material";
            paste.Header=source.Text.Length==0?"Use your own text or rows":"Using your material · "+source.Text.Length+" characters";
        };
        foreach(string example in SampleQuestions){
            var choice=Ui.Plain(example,example,delegate{field.Text=example;ask();});
            choice.HorizontalAlignment=HorizontalAlignment.Left;panel.Children.Add(choice);
        }
        panel.Children.Add(Ui.Note("Esc closes an answer. Close this window to discard the source. Files you explicitly save stay on disk."));
        field.KeyDown+=(s,e)=>{if(e.Key==Key.Enter){e.Handled=true;if(!e.IsRepeat)ask();}};
        page.Loaded+=delegate{field.Focus();};
        return panel;
    }
    void ShowAnswer(Window owner,string request,string source,PointSelection selected=null){
        bool sample=source.Length==0;
        string origin=selected!=null?"Snapshot from "+selected.App:sample?"Sample data":"Pasted material";
        Func<System.Threading.CancellationTokenSource,Task<bool>> check=stop=>
            selected==null?Task.FromResult(true):selected.Check(this,false,stop.Token);
        if(TimeQuestion.Accepts(request)){ShowTime(owner,request);return;}
        if(ChartSource.Question(request)){
            var data=sample?CountTable.SampleCounts():new CountTable(source);
            var chart=PreviewPage(owner,"Ask selection",true);
            var view=QuestionChart(chart,data,origin+" · "+data.Count+" rows",request,data.InitialRow(request,-1));
            view.AddCopy(chart,check);
            if(selected!=null)BesideSource(chart,selected.Handle.ToInt32());
            chart.ShowDialog();return;
        }
        var page=PreviewPage(owner,"Ask on this PC");
        if(selected!=null)BesideSource(page,selected.Handle.ToInt32());
        FrameworkElement answer;
        if(ArrivalModel.Starts(request)){
            if(!sample)throw new FormatException("Clear the source first. This rehearsal uses fictional arrivals only.");
            answer=new ArrivalView();
        }else if(QuestionWords.Decisions(request)){
            var note=new Notebook.Note{Title=origin,Body=sample?QuestionWords.DecisionSample:source};
            answer=new DecisionView(new[]{note},origin);
        }else if(QuantityTool.Accepts(request)){
            string passage=sample?QuantityTool.Sample:source;
            var numbers=new QuantityTool(passage);
            if(!numbers.Parse(request))throw new FormatException("Use two different numbers from the passage. Choose plain positive numbers separated by spaces, without units or commas attached.");
            answer=new QuantityView(numbers,origin,passage,page,Converse);
        }else if(PaperCopy.Accepts(request))answer=new PaperPreview(sample?PaperSample:source,origin,page,()=>CheckCopySource(page,check));
        else if(PlainWriting.Accepts(request)){
            var writing=new PlainWriting(sample?"Please do not hesitate to call at 15:30. In order to join, use the link.":source);
            answer=new WritingView(writing,origin+". Save a separate, unencrypted text file to keep the proposal.","Save a copy",async delegate(string text){
                var picker=new SaveFileDialog{Title="Choose a new text file",Filter="Text file|*.txt",
                    DefaultExt=".txt",AddExtension=true,FileName="Proposal.txt",OverwritePrompt=false};
                if(picker.ShowDialog(page)!=true || !page.IsVisible)return;
                ((FrameworkElement)page.Content).IsEnabled=false;
                try{
                    if(!await CheckCopySource(page,check))return;
                    LocalText.SaveCopy(picker.FileName,text);
                    MessageBox.Show(page,"Saved and verified the new file.");
                }catch(Exception){if(page.IsVisible)MessageBox.Show(page,"Could not verify the copy. Check the destination for a partial file.");}
                finally{if(page.IsVisible)((FrameworkElement)page.Content).IsEnabled=true;}
            });
        }else if(BudgetPlan.Accepts(request)){
            var model=new BudgetPlan(sample?BudgetPlan.Sample:source);
            var budget=new BudgetView(model,origin+". Percentages use the original amounts.","Review changes",
                delegate{ReviewBudgetFile(page,model,origin,check);});
            budget.AddConversation(page,Converse);
            budget.AddPresentation(delegate{return PreviewPage(page,"Budget totals",true);});
            budget.Ask(request);answer=budget;
        }else throw new FormatException("Try one of the questions below. These previews understand a limited set of phrases.");
        page.Content=new ScrollViewer{Content=answer,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        page.ShowDialog();
    }

    async Task<bool> CheckCopySource(Window page,Func<System.Threading.CancellationTokenSource,Task<bool>> check){
        using(var stop=new System.Threading.CancellationTokenSource()){
            EventHandler close=delegate{stop.Cancel();};
            page.Closed+=close;
            try{
                bool same=check==null || await check(stop);
                if(!page.IsVisible || closing || sessionLocked || stop.IsCancellationRequested)return false;
                if(!same)MessageBox.Show(page,"The selection could not be confirmed. Nothing was saved.");
                return same;
            }finally{page.Closed-=close;}
        }
    }

    async Task Check_AskNow(){
        var page=new Window{Width=Theme.PageWidth,Height=Theme.PageWidth+Theme.S8,ShowInTaskbar=false,ShowActivated=false};
        string palette=Theme.Current.Name;
        try{
            page.Content=QuestionPanel(page);
            page.Show();Snapshot("ask-on-this-pc",page);
            // The field sits 12 below the note, and the two other ways to ask 12 below it, side by side.
            ExpectRowGap(TextIn(page,t=>t.StartsWith("It takes only questions worded like the samples below")),TextIn(page,t=>t=="What would you like to try?"),"What would you like to try?");
            ExpectRowGap(ButtonIn(page,"Try"),ButtonIn(page,"Ask a local model"),"Ask a local model");
            ExpectBeside(ButtonIn(page,"Ask a local model"),ButtonIn(page,"Point to a selection"),"Point to a selection");
            // An expander's heading is drawn in the text colour in both palettes, not the Windows default.
            foreach(var name in new[]{"dark","light"}){
                Theme.Use(name);await Settle();
                foreach(var expander in FindAll<Expander>(page)){
                    var head=FindAll<TextBlock>(expander).FirstOrDefault(t=>t.Text==Convert.ToString(expander.Header));
                    var ink=head==null?null:head.Foreground as SolidColorBrush;
                    if(ink==null || ink.Color!=Theme.Current.Ink.Color)
                        throw new Exception(name+": the heading of "+expander.Header+" is not in the text colour");
                }
                if(FindAll<Expander>(page).Count==0)throw new Exception("Ask on this PC has no expander to check");
            }
            var data=CountTable.SampleCounts();
            int target,percent;ChartCommand.Intent intent;
            if(!ChartSource.Question(SampleQuestions[0]) ||
               data.Resolve(SampleQuestions[0],-1,out target,out percent,out intent)!=null ||
               data.Scenario(target,percent)!=1700 || !BudgetPlan.Accepts(SampleQuestions[1]) ||
               !PlainWriting.Accepts(SampleQuestions[2]) || !PaperCopy.Accepts(SampleQuestions[3]) || !TimeQuestion.Accepts(SampleQuestions[4]) ||
               !new QuantityTool(QuantityTool.Sample).Parse(SampleQuestions[5]) || !QuestionWords.Decisions(SampleQuestions[6]) ||
               !ArrivalModel.Starts(SampleQuestions[7]))
                throw new Exception("Missing question example");
        }finally{page.Close();Theme.Use(palette);}
    }
}
