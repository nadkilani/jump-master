using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    int workspaceCalls;
    sealed partial class Workspace {
        readonly string[] roles={"Outline","Actions","Risks"};
        readonly string[] prompts={"Summarize the key decisions and supporting evidence.",
            "Extract next actions with owners and deadlines. Flag missing owners.",
            "Review the brief for risks, contradictions and unsupported claims."};
        sealed class Lane {
            public string Role;
            public TextBlock State;
            public TextBox Request,Output;
            public TextWorker Worker;
            public Button Stop,Use,Run;
        }
        partial void InitTeam(){ActionButton("Team",OpenTeam,moreActions);}
        static bool Confirm(Window view,string text){
            return MessageBox.Show(view,text,view.Title,MessageBoxButton.YesNo,MessageBoxImage.Question,
                MessageBoxResult.No)==MessageBoxResult.Yes;
        }
        void CheckBrief(Window parent,BriefEvidence evidence,List<Lane> lanes){
            var view=Sheet("Check sources");view.Owner=parent;
            var pane=new DockPanel{Margin=Theme.WindowPad};view.Content=pane;
            DockTop(pane,Ui.Text("Check sources",Theme.SayLarge,Token.Ink));
            DockTop(pane,Ui.FactLine("Line numbers show exact matches after trimming spaces. Check other wording and numbers against the original brief. A match does not verify a claim."));
            var filters=new System.Windows.Controls.Primitives.UniformGrid{Columns=2};
            var group=Ui.Choice("Filter results",new[]{"All lines","Changed wording","New figures","Exact matches"});
            var role=Ui.Choice("Filter by task",new[]{"All tasks"}.Concat(lanes.Select(l=>l.Role)));
            group.Margin=Theme.After;role.Margin=Theme.Before;
            filters.Children.Add(group);filters.Children.Add(role);DockTop(pane,filters);
            var count=Ui.FactLine();DockTop(pane,count);
            var split=new System.Windows.Controls.Primitives.UniformGrid{Columns=2};
            var close=Ui.Secondary("Back to results","Back to results",delegate{view.Close();});
            close.HorizontalAlignment=HorizontalAlignment.Right;close.Margin=Theme.Above;
            DockPanel.SetDock(close,Dock.Bottom);pane.Children.Add(close);
            pane.Children.Add(split);
            var results=ReadBox("Results to review","");
            Action show=delegate{
                if(group.SelectedIndex<0 || role.SelectedIndex<0)return;
                var parts=new List<string>();
                int total=0;
                for(int i=0;i<lanes.Count;i++){
                    if(role.SelectedIndex!=0 && role.SelectedIndex!=i+1)continue;
                    int lines;
                    string text=evidence.Review(lanes[i].Output.Text,(BriefEvidence.Filter)group.SelectedIndex,out lines);
                    if(lines==0)continue;
                    parts.Add(lanes[i].Role+"\r\n"+text);
                    total+=lines;
                }
                results.Text=String.Join("\r\n",parts);results.ScrollToHome();
                count.Text=total==0?"No lines match these filters.":total==1?"1 line shown":total+" lines shown";
            };
            group.SelectionChanged+=delegate{show();};role.SelectionChanged+=delegate{show();};
            group.SelectedIndex=role.SelectedIndex=0;
            foreach(bool right in new[]{false,true}){
                var col=new DockPanel{Margin=right?Theme.Before:Theme.After};split.Children.Add(col);
                var caption=right?"Results to review":"Brief used for this run";
                DockTop(col,Ui.FactLine(caption));
                col.Children.Add(right?results:ReadBox(caption,evidence.Numbered));
            }
            if(teamTest!=null && host.testing){
                if(!results.Text.Contains("Line 2") || evidence.Numbered.Contains("Changed after the team finished"))
                    throw new InvalidOperationException("Review lost the original brief");
                view.ContentRendered+=delegate{host.Snapshot("workspace-review",view);view.Close();};
            }
            view.ShowDialog();
        }
        void OpenTeam(){
            var view=Sheet("Team");
            var pane=new DockPanel{Margin=Theme.WindowPad};view.Content=pane;
            DockTop(pane,Ui.Text("Parallel desk",Theme.SayLarge,Token.Ink));
            var vendor=host.cfg.Vendor;
            bool local=!standalone && (vendor==5 || vendor==6);
            string address=local?host.AddressFor(vendor):"";
            int port=vendor==5?11434:1234;
            if(address!=""){
                Uri url;
                local=Uri.TryCreate(address,UriKind.Absolute,out url) && url.Scheme=="http" &&
                    (url.Host=="127.0.0.1" || url.Host=="localhost") && url.AbsolutePath=="/v1" &&
                    url.UserInfo=="" && url.Fragment=="" && url.Query=="" && url.Port>0;
                if(local)port=url.Port;
            }
            var model=local?host.cfg.Models[vendor]:"";
            var options=new List<string>{"Offline tools"};
            if(local)options.Add(Ui.Facts(Names[vendor],model,"127.0.0.1:"+port));
            var choice=Ui.Choice("Processing",options);choice.SelectedIndex=0;
            DockTop(pane,choice);
            var explanation=Ui.FactLine();DockTop(pane,explanation);
            var source=Ui.TextArea("Shared brief",32000);source.Text=editor.Text;
            DockTop(pane,Ui.Field("Shared brief",source));
            var bottom=new StackPanel();
            DockPanel.SetDock(bottom,Dock.Bottom);pane.Children.Add(bottom);
            var toolbar=new WrapPanel{Margin=Theme.Above};bottom.Children.Add(toolbar);
            var feedback=Ui.Note("Results stay here until you take them into a draft.");
            bottom.Children.Add(feedback);
            var columns=new System.Windows.Controls.Primitives.UniformGrid{Columns=3};
            pane.Children.Add(columns);
            var lanes=new List<Lane>();
            bool running=false,taken=false,closing=false;
            string carry=null;
            for(int i=0;i<roles.Length;i++){
                var col=new DockPanel{Margin=Theme.After};
                var lane=new Lane{Role=roles[i],State=Ui.FactLine("Ready"),
                    Request=Ui.TextArea(roles[i]+" task",500),Output=Ui.TextArea(roles[i]+" result",32000)};
                lanes.Add(lane);columns.Children.Add(col);
                lane.Output.Height=Double.NaN;lane.Output.IsReadOnly=true;lane.Request.Text=prompts[i];
                DockTop(col,Ui.Text(lane.Role,Theme.BodyStrong,Token.Ink));
                DockTop(col,lane.Request);DockTop(col,lane.State);
                var buttons=new WrapPanel{Margin=Theme.Above};
                lane.Run=Ui.Plain("Run only","Run only this task",null);
                buttons.Children.Add(lane.Run);
                lane.Stop=Ui.Plain("Stop","Stop "+lane.Role,delegate{
                    if(lane.Worker!=null){lane.Worker.Stop();lane.State.Text="Stopping";}
                });
                lane.Stop.IsEnabled=false;buttons.Children.Add(lane.Stop);
                lane.Use=Ui.Plain("Use as brief","Use as the next brief",delegate{
                    if(!String.IsNullOrWhiteSpace(lane.Output.Text) && Confirm(view,"Replace the shared brief with this result?"))
                        source.Text=lane.Output.Text;
                });
                lane.Use.IsEnabled=false;buttons.Children.Add(lane.Use);
                // Stop starts on the column's edge, over the result box.
                Link(lane.Stop);Link(lane.Use).Margin=Theme.BeforeWide;
                DockPanel.SetDock(buttons,Dock.Bottom);col.Children.Add(buttons);
                col.Children.Add(lane.Output);
            }
            Action explain=delegate{
                bool ai=choice.SelectedIndex==1;
                explanation.Text=ai?"Three requests send the brief and each task to the selected local server. It may forward text. No screen access.":
                    address!="" && !local?"Use a local HTTP address ending in /v1 for team tasks. Only offline tools are available.":
                    standalone?"Headings and keywords identify actions and risks on this PC. Edit the results before collecting them.":
                    "On this PC, headings and keywords identify actions and risks. For model tasks choose Ollama or LM Studio in Settings.";
                foreach(var l in lanes)l.Request.Visibility=Desktop.Show(ai);
            };
            choice.SelectionChanged+=delegate{explain();};explain();
            var stop=Ui.Secondary("Stop all","Stop all",delegate{
                foreach(var l in lanes)if(l.Worker!=null)l.Worker.Stop();
            });
            var take=Ui.Secondary("Collect results","Collect results into a draft",delegate{
                var parts=lanes.Where(l=>!String.IsNullOrWhiteSpace(l.Output.Text)).Select(l=>l.Role+"\r\n"+l.Output.Text).ToArray();
                var combined=String.Join("\r\n\r\n",parts);
                if(combined.Length==0 || combined.Length>32000){feedback.Text="Keep one to 32,000 characters across the results.";return;}
                if((editor.Text.Length>0 || title.Text.Length>0) &&
                   !Compare("Collect results",title.Text,editor.Text,title.Text,combined,"Replace draft",view))return;
                carry=combined;taken=true;view.Close();
            });
            stop.IsEnabled=false;
            BriefEvidence evidence=null;
            string evidenceSource=null;
            var review=Ui.Secondary("Check sources","Check results against the original brief",delegate{
                if(evidence!=null)CheckBrief(view,evidence,lanes);
            });
            var save=Ui.Secondary("Save a result","Save one result as a new note",delegate{
                SaveTeamResult(view,lanes,feedback);
            });
            Action refresh=delegate{
                foreach(var lane in lanes)lane.Use.IsEnabled=!running && !String.IsNullOrWhiteSpace(lane.Output.Text);
                bool any=lanes.Any(l=>l.Use.IsEnabled);
                save.IsEnabled=take.IsEnabled=any;
                review.IsEnabled=any && evidence!=null;
            };
            foreach(var lane in lanes)lane.Output.TextChanged+=delegate{refresh();};
            refresh();
            var start=Ui.Primary("Run team","Run team",null);
            foreach(var b in new[]{start,stop,review,save,take}){b.Margin=Theme.After;toolbar.Children.Add(b);}
            Func<Lane,Task> run=async single=>{
                if(running)return;
                if(String.IsNullOrWhiteSpace(source.Text)){feedback.Text="Add a brief first.";return;}
                var selected=single==null?lanes.ToArray():new[]{single};
                bool changed=source.Text!=evidenceSource;
                if(single!=null && changed && lanes.Any(l=>l.Output.Text.Length>0)){
                    feedback.Text="The brief changed. Restore it or run the whole team so all results use the same source.";return;
                }
                bool ai=choice.SelectedIndex==1;
                if(ai && (String.IsNullOrWhiteSpace(model) || selected.Any(l=>String.IsNullOrWhiteSpace(l.Request.Text)))){
                    feedback.Text="Choose a model and fill in the tasks you want to run.";return;
                }
                if(selected.Any(l=>l.Output.Text.Length>0) && !Confirm(view,single==null?
                    "Replace the current results with new ones?":"Replace only the result for "+single.Role+"?"))return;
                string tasks=single==null?"three tasks":"the task for "+single.Role;
                if(ai && !Confirm(view,"Send the visible brief and "+tasks+" to "+Names[vendor]+" on 127.0.0.1:"+port+" using "+model+"?"))return;
                host.UsageMeasure();
                if(ai && (host.usage.Check()!=null || (host.usage.RequestLimit>0 && host.usage.RequestsLeft<selected.Length))){
                    var meter=host.usage;
                    if(host.usageInterrupted!=null){feedback.Text="Resume or stop the paused task from the main window first.";return;}
                    int extra=meter.RequestLimit==0?0:Math.Max(0,selected.Length-meter.RequestsLeft);
                    bool time=meter.MinuteLimit>0 && meter.SecondsLeft<=0;
                    if(!Confirm(view,"Increase this session limit by "+extra+(extra==1?" request":" requests")+
                        (time?" and "+meter.MinuteLimit+" minutes":"")+" for this run?"))return;
                    meter.RequestAllowance+=extra;
                    if(time)meter.SecondAllowance=meter.ActiveSeconds+meter.MinuteLimit*60.0;
                    meter.Paused=null;host.ClearState("usage");host.UsageShow();
                }
                var original=source.Text;
                evidenceSource=original;evidence=new BriefEvidence(original);
                running=true;refresh();
                foreach(var l in lanes){
                    l.Run.IsEnabled=false;
                    if(changed)l.Output.Clear();
                }
                start.IsEnabled=choice.IsEnabled=source.IsEnabled=false;
                stop.IsEnabled=true;
                feedback.Text=single==null?"Working on three tasks. Stop any one to keep the others running.":
                    "Running "+single.Role+" only. Your other results stay here.";
                int limit=ai && host.usage.MinuteLimit>0?(int)Math.Min(95000,host.usage.SecondsLeft*1000):95000;
                var jobs=selected.Select(l=>DoJob(l,original,ai?Vendors[vendor]:"offline",model,port,limit)).ToArray();
                await Task.WhenAll(jobs);
                if(closing)return;
                running=false;
                stop.IsEnabled=false;
                choice.IsEnabled=source.IsEnabled=start.IsEnabled=true;
                refresh();
                foreach(var l in lanes)l.Run.IsEnabled=true;
                feedback.Text="Edit any result, run one task again, or collect the results into a draft.";
            };
            start.Click+=async delegate{await run(null);};
            foreach(var l in lanes)l.Run.Click+=async delegate{await run(l);};
            view.Closing+=(sender,e)=>{
                if(!taken && (running || lanes.Any(l=>l.Output.Text.Length>0) || source.Text!=editor.Text)
                    && !Confirm(view,"Stop all tasks and discard the team drafts? Saved notes will stay in your workspace.")){e.Cancel=true;return;}
                closing=true;
                foreach(var l in lanes)if(l.Worker!=null)l.Worker.Stop();
            };
            if(teamTest!=null)teamTest(view,source,start,take,review,lanes.ToArray());
            view.ShowDialog();
            if(carry!=null){
                editor.SelectAll();editor.SelectedText=carry;
                if(title.Text.Length==0)title.Text="Team brief";
                editSource="Team";Tell("Results are in your draft. Review before saving.");
            }
        }
        async Task DoJob(Lane lane,string source,string vendor,string model,int port,int limit){
            var call=Guid.NewGuid().ToString("N");
            bool ai=vendor!="offline";
            lane.Worker=new TextWorker();
            lane.Output.IsReadOnly=true;lane.Use.IsEnabled=false;
            lane.Stop.IsEnabled=true;lane.Request.IsEnabled=false;lane.State.Text="Working";
            try{
                if(ai){host.workspaceCalls++;host.usage.Start(call,0);host.UsageMeasure();}
                string text=await lane.Worker.Run(Path.Combine(Root,"runtime"),
                    new{approved=true,role=lane.Role,task=lane.Request.Text,source=source,vendor=vendor,model=model,port=port},limit);
                lane.Output.Text=text;lane.State.Text="Ready to edit";
            }catch(Exception){
                lane.State.Text=Ui.Facts(lane.Worker.Stopped?"Stopped":"Failed. Check the service.",
                    lane.Output.Text.Length>0?"Previous result kept":null);
            }finally{
                if(ai){host.workspaceCalls--;host.usage.End(call,null,null);host.UsageMeasure();host.UsageShow();}
                lane.Output.IsReadOnly=false;lane.Request.IsEnabled=true;lane.Stop.IsEnabled=false;lane.Worker=null;
            }
        }
    }
    async Task Check_WorkspaceTeam(){
        var tasks=new[]{"Outline","Actions","Risks"}.Select(role=>new TextWorker().Run(Path.Combine(Root,"runtime"),
            new{approved=true,role=role,vendor="offline",source="# Budget\nAction due today\nRisk pending"},15000)).ToArray();
        var result=await Task.WhenAll(tasks);
        if(!result.SequenceEqual(new[]{"# Budget","Action due today","Risk pending"}))throw new Exception("Unexpected team output");
        var worker=new TextWorker();
        var run=worker.Run(Path.Combine(Root,"runtime"),new{approved=true,vendor="offline",role="Outline",source="# Demo"},15000);
        worker.Stop();
        try{await run;}catch(Exception){if(worker.Stopped)return;throw;}
        throw new Exception("Cancelled job returned an answer");
    }
}
