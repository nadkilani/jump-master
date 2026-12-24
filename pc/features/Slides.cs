using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;

// "Make slides from this PDF": the person picks the file, a worker of its own (OwnWorker.cs, freefall_pc/features/
// view_slides.py) asks the model once, and a window lists the slides to correct or untick. "Make" writes a new PowerPoint
// file (SlideFile.cs) and opens it. Or about a subject, without a file. "Make a study guide from this PDF" is the same with
// parts in place of slides and a Word file (PaperFile.cs). The words are in SlideRules.cs.
partial class Desktop {
    Window slideWindow;
    StackPanel slideHead,slideList;
    TextBox slideTitle,slideUnder;
    List<SlideItem> slideItems=new List<SlideItem>();
    Button slideGo,slideStop;
    TextBlock slideSaid;
    Process slideWorker;
    TextBlock slideFacts;
    bool slideStopped,slideLimit,slideSaved,slidePaper;
    string slideFile,slideProblem;   // "" for a subject; what the worker said went wrong

    void Init_Slides(){AppClosing+=delegate{if(slideWindow!=null)slideWindow.Close();};}

    // From Run (App.cs): true when the words were taken.
    bool TrySlides(string task){
        if(live || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        int index=Scope.SelectedIndex;
        var ask=SlideRules.Match(task,index<0?null:ScreenAt(index)?"":VideoApp());
        if(ask==SlideAsk.No || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        int v=cfg.Vendor;
        if(v==0 || v==7){Add("Issue","Making "+(ask==SlideAsk.Paper?"a document":"slides")+" needs a model. Choose one in Settings, then ask again.");return true;}
        if(NeedsKey(v) && String.IsNullOrWhiteSpace(RunKey(v))){Restore();Edit();Secret.Focus();return true;}
        if(SlidesHeld())return true;
        string not=OwnProblem(v,task);
        if(not!=null){Add("Issue",not);return true;}
        string file="";
        if(ask!=SlideAsk.Subject){
            if(index>=identities.Count)return false;
            file=ChosenFile(index,task,ask==SlideAsk.Paper?"Choose the file it is made from":"Choose the file for the slides",ask==SlideAsk.Paper?"nothing was made":"no slides were made");
            if(file==null)return true;
        }
        Prompt.Clear();
        SlidesShow(file,ask==SlideAsk.Paper);
        var t=SlidesWrite(task);
        return true;
    }

    // The window that is open still has work or corrections to lose.
    bool SlidesHeld(){
        if(slideWindow==null){
            if(slideWorker!=null)Add("Issue",(slidePaper?"The last document is":"The last slides are")+" ending. Ask again in a moment.");
            return slideWorker!=null;
        }
        if(slideWorker==null && (slideItems.Count==0 || slideSaved))return false;
        slideSaid.Text=slideWorker!=null?(slidePaper?"This document is":"These slides are")+" not ready yet. Press Stop first, or ask again afterwards.":
            slidePaper?"This document is not saved. Make it or close this window, then ask again.":"These slides are not saved. Make them or close this window, then ask again.";
        slideWindow.Activate();
        return true;
    }

    // ---- the window
    void SlidesShow(string file,bool paper=false){
        if(slideWindow!=null)slideWindow.Close();
        slideFile=file;slidePaper=paper;slideItems=new List<SlideItem>();slideSaved=false;
        string title=file==""?"Slides":(paper?"Document from ":"Slides from ")+Path.GetFileName(file);
        var view=slideWindow=new Window{Title=title,Width=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Width),
            MinWidth=Theme.PracticeWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);FitPage(view);
        // No screen capture holds the words of the file, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{SlidesStop();if(slideWindow==view)slideWindow=null;};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        slideHead=new StackPanel();DeskDock(pane,slideHead,Theme.Below);
        slideHead.Children.Add(Ui.Text(title,Theme.SayLarge,Token.Ink));
        var foot=new StackPanel{Margin=Theme.Above};DockPanel.SetDock(foot,Dock.Bottom);pane.Children.Add(foot);
        var actions=new WrapPanel();foot.Children.Add(actions);
        slideGo=Ui.Primary("Make","Make a "+(paper?"Word file of the ticked parts":"PowerPoint file of the ticked slides"),delegate{SlidesSave();});slideGo.Margin=Theme.After;actions.Children.Add(slideGo);
        slideStop=Ui.Secondary("Stop","Stop writing",delegate{SlidesStop();});actions.Children.Add(slideStop);
        slideSaid=Ui.Note(file==""?"Writing the slides. This can take a minute.":"Reading the file and writing"+(paper?"":" the slides")+". This can take a minute.");foot.Children.Add(slideSaid);
        slideList=new StackPanel();
        pane.Children.Add(new ScrollViewer{Content=slideList,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled});
        view.Content=pane;SlidesCount();
        view.Show();
    }
    void SlidesCount(){
        if(slideWindow==null)return;
        int n=slideItems.Count(s=>s.Take);
        slideGo.Content=slidePaper?"Make Word file":"Make "+SlideRules.Total(n);slideGo.IsEnabled=n>0;slideGo.Visibility=Show(slideItems.Count>0);
        slideStop.Visibility=Show(slideWorker!=null);
    }
    void SlidesStop(){slideStopped=true;if(slideWorker!=null)Kill(slideWorker);}

    Dictionary<string,object> SlidesRequest(string task){
        var fields=OwnRequest(cfg.Vendor,slidePaper?"Make a document":"Make slides");
        fields["slides"]=new Dictionary<string,object>{{"ask",task},{"file",slideFile},{"paper",slidePaper}};
        return fields;
    }
    async Task SlidesWrite(string task){
        string not=OwnProblem(cfg.Vendor,task);
        if(not!=null){slideSaid.Text=not;return;}
        var view=slideWindow;
        slideStopped=slideLimit=false;slideProblem=null;
        string problem=await OwnWork(SlidesRequest(task),w=>{slideWorker=w;SlidesCount();},()=>slideStopped,data=>{if(slideWindow==view)SlidesEvent(data);});
        if(slideWindow!=view || closing || slideItems.Count>0)return;
        slideSaid.Text=slideStopped?"You stopped it. Nothing was made.":slideProblem??(slideLimit?"It stopped at your usage limit.":problem??"It ended early. Ask again.");
    }
    void SlidesEvent(Dictionary<string,object> data){
        // One request was allowed, and so is its answer: the worker ends by itself.
        if(OwnUsage(data,stop=>{slideLimit=true;}))return;
        string kind=DeskWord(data,"kind");
        if(kind=="error"){slideProblem=slideProblem??DeskWord(data,"text");return;}
        if(kind!="slides_ready")return;
        slideProblem=DeskWord(data,"problem");
        if(!String.IsNullOrEmpty(slideProblem))return;
        object value;data.TryGetValue("slides",out value);
        slideItems=(value as IEnumerable??new object[0]).Cast<object>().OfType<Dictionary<string,object>>().Select(d=>{
            object points,check;d.TryGetValue("points",out points);d.TryGetValue("check",out check);
            return new SlideItem{Title=Field(d,"title")??"",Points=String.Join("\n",TableTexts(points)),Say=Field(d,"say")??"",Page=(int)(UsageInt(d,"page")??0),Check=TableTexts(check)};
        }).ToList();
        SlidesFill(Field(data,"title")??"",Field(data,"under")??"",(int)(UsageInt(data,"pages")??0),Flag(data,"more"),Flag(data,"aimed"));
    }
    void SlidesFill(string title,string under,int pages,bool more,bool aimed){
        slideFacts=Ui.FactLine(SlideRules.Total(slideItems.Count,slidePaper),"Nothing is saved yet");slideHead.Children.Add(DeskGap(slideFacts,Theme.NoteGap));
        foreach(string note in SlideRules.Notes(slideFile!="",pages,more,aimed,slidePaper))slideHead.Children.Add(Ui.Note(note));
        slideTitle=Ui.TextField(slidePaper?"Title of the document":"Title of the presentation",200);slideTitle.Text=title;
        slideUnder=Ui.TextField("Line under the title",200);slideUnder.Text=under;slideUnder.Margin=Theme.NoteGap;
        var first=new StackPanel{Margin=Theme.After};
        first.Children.Add(Ui.Text(slidePaper?"Title":"Title slide",Theme.BodyStrong,Token.Ink));
        slideTitle.Margin=Theme.NoteGap;first.Children.Add(slideTitle);first.Children.Add(slideUnder);
        slideList.Children.Add(Ui.Card(first));
        for(int n=0;n<slideItems.Count;n++){
            var s=slideItems[n];string name=(slidePaper?"Part ":"Slide ")+(n+1);
            var row=new StackPanel{Margin=Theme.After};
            var box=Ui.Toggle(name);box.IsChecked=true;
            RoutedEventHandler changed=delegate{s.Take=box.IsChecked==true;slideSaved=false;SlidesCount();};
            box.Checked+=changed;box.Unchecked+=changed;
            row.Children.Add(box);
            var head=Ui.TextField((slidePaper?"Heading of ":"Title of ")+name.ToLowerInvariant(),slidePaper?400:200);head.Text=s.Title;head.FontWeight=Theme.BodyStrong.Weight;head.Margin=Theme.NoteGap;
            head.TextChanged+=delegate{s.Title=head.Text;slideSaved=false;};row.Children.Add(head);
            var lines=Ui.TextArea("Lines of "+name.ToLowerInvariant(),slidePaper?20000:2400);lines.Height=Double.NaN;lines.MinHeight=Theme.AreaHeight;lines.Text=s.Points;lines.Margin=Theme.NoteGap;
            lines.TextChanged+=delegate{s.Points=lines.Text;slideSaved=false;};row.Children.Add(lines);
            if(s.Say!="")row.Children.Add(Ui.Note("To say: "+s.Say));
            if(s.Page>0 && s.Page<=pages && pages>1)row.Children.Add(Ui.Note("From page "+s.Page));
            string odd=SlideRules.Odd(s.Check);
            if(odd!=""){var look=Ui.Note(odd);Ui.Paint(look,TextBlock.ForegroundProperty,Token.Signal);row.Children.Add(look);}
            slideList.Children.Add(Ui.Card(row));
        }
        slideSaid.Text=slideItems.Any(s=>s.Say!="")?"What to say goes into the notes under each slide.":"";
        SlidesCount();FitMore(slideWindow);
    }
    // The new file's path, or null when it was not saved.
    string SlidesSave(string folder=null){
        string path;
        try{
            folder=folder??JumpMasterDocuments();Directory.CreateDirectory(folder);
            path=DeskFiles.NewPath(folder,SlideRules.FileName(slideTitle.Text,DateTime.Now,slidePaper));
            if(slidePaper)DeskFiles.SavePaper(path,slideTitle.Text.Trim(),slideUnder.Text.Trim(),slideItems.Where(s=>s.Take),DeskFiles.OnLetter(System.Globalization.RegionInfo.CurrentRegion.TwoLetterISORegionName));
            else DeskFiles.SaveOutline(path,slideTitle.Text.Trim(),slideUnder.Text.Trim(),slideItems.Where(s=>s.Take));
        }catch(IOException e){slideSaid.Text="It was not saved. "+e.Message;return null;}
        catch(UnauthorizedAccessException e){slideSaid.Text="It was not saved. "+e.Message;return null;}
        slideSaved=true;slideFacts.Text=SlideRules.Total(slideItems.Count,slidePaper);slideSaid.Text="Saved: "+path;
        if(testing)return path;   // the self-test opens no app
        try{using(var shown=Process.Start(new ProcessStartInfo(path){UseShellExecute=true})){}}
        catch(System.ComponentModel.Win32Exception){slideSaid.Text+="\nNo app on this PC opened it.";}
        return path;
    }

    // ---- self-test: the worker's words as they come. No model, no dialog, no other app.
    async Task Check_Slides(){
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex;string palette=Theme.Current.Name,key=cfg.Keys[1];int picked=0;
        string root=Path.Combine(Path.GetTempPath(),"jm-slides-"+Guid.NewGuid().ToString("N"));
        checkPick=delegate{picked++;return null;};
        try{
            Restore();Back();
            Scope.SelectedIndex=-1;   // no app is needed
            cfg.Vendor=0;
            if(TrySlides("Make me a sandwich") || !TrySlides("Make slides from this PDF") || picked>0)throw new Exception("Other words are taken, or a file is asked for without a model");
            cfg.Vendor=1;cfg.Keys[1]="sk-test";
            if(!TrySlides("Make slides from this PDF") || picked!=1 || slideWindow!=null)throw new Exception("With no file chosen something began");
            bool check=cfg.DraftCheck,local=cfg.LocalTasksOnly;string before=previous,notes=cfg.Instructions;
            try{
                cfg.DraftCheck=true;cfg.LocalTasksOnly=true;
                if(!TrySlides("Make slides from this PDF") || picked!=1 || !lastError.Contains("Only the offline demo"))throw new Exception("Slides pass the limit to local tasks: "+lastError);
                cfg.LocalTasksOnly=false;
                if(!TrySlides("Make slides about the login page, password: tulip-raven") || picked!=1 || !lastError.Contains("Possible key or password"))throw new Exception("Slides pass the password check: "+lastError);
                // Earlier activity and instructions do not go with a file.
                previous=cfg.Instructions="password: tulip-raven";
                if(OwnProblem(1,"Make slides from this PDF")!=null)throw new Exception("Words that are not sent stop slides");
            }finally{cfg.DraftCheck=check;cfg.LocalTasksOnly=local;previous=before;cfg.Instructions=notes;}
            SlidesShow(@"C:\x\bees.pdf");await Settle();
            var asked=SlidesRequest("Make slides from this PDF");var asks=(Dictionary<string,object>)asked["slides"];
            if((string)asks["ask"]!="Make slides from this PDF" || (string)asks["file"]!=@"C:\x\bees.pdf" || asks.Count!=3 || (bool)asks["paper"] || (string)asked["app"]!="" || (string)asked["identity"]!="")throw new Exception("What the worker is asked");
            if(slideGo.IsVisible || !slideSaid.Text.StartsWith("Reading the file"))throw new Exception("Before the slides: "+slideSaid.Text);
            SlidesEvent(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"slides_ready\",\"title\":\"How bees find flowers\",\"under\":\"Biology, week 3\",\"pages\":20,\"more\":true,\"aimed\":false,\"slides\":["+
                "{\"title\":\"Bees see colours we cannot\",\"points\":[\"Ultraviolet marks lead to the nectar\",\"Red looks black to a bee\"],\"say\":\"Start with the photo of the poppy.\",\"page\":2,\"check\":[]},"+
                "{\"title\":\"Scent guides them from afar\",\"points\":[\"They smell a field from 2 km\"],\"say\":\"\",\"page\":4,\"check\":[\"42\",\"1300\"]}]}"));
            await Settle();
            string all=String.Join(" | ",FindAll<TextBlock>(slideWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Slides from bees.pdf","2 slides \u00b7 Nothing is saved yet","Only the first 20 pages","To say: Start with the photo","From page 2","Check: 42 and 1300 are not in the file.","Make 2 slides"})
                if(!all.Contains(part))throw new Exception("The slides do not say \""+part+"\": "+all);
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-slides",slideWindow);}
            FindAll<CheckBox>(slideWindow).First(b=>System.Windows.Automation.AutomationProperties.GetName(b)=="Slide 2" || Equals(b.Content,"Slide 2")).IsChecked=false;
            FindAll<TextBox>(slideWindow).First(t=>t.Text=="Bees see colours we cannot").Text="What bees see";
            slideTitle.Text="Bees / flowers";
            if(!Equals(slideGo.Content,"Make 1 slide") || slideItems[0].Title!="What bees see")throw new Exception("What the person corrects is not what is made: "+slideGo.Content);
            // A second wish does not throw corrections away.
            if(!TrySlides("Make slides about bees") || slideItems.Count!=2 || !slideSaid.Text.StartsWith("These slides are not saved") || picked!=1)throw new Exception("Corrected slides are thrown away: "+slideSaid.Text);
            string made=SlidesSave(root),again=SlidesSave(root);
            if(made==null || again==null || made==again || !Path.GetFileName(made).StartsWith("Bees flowers ") || new FileInfo(made).Length<2000 || !slideSaid.Text.Contains(again) || slideFacts.Text.Contains("Nothing is saved") || SlidesHeld())throw new Exception("The slides were not saved: "+slideSaid.Text);
            // A document is the same with parts, and a Word file.
            if(!TrySlides("Make a study guide from this PDF") || picked!=2)throw new Exception("A document does not ask for its file");
            SlidesShow(@"C:\x\bees.pdf",true);
            SlidesEvent(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"slides_ready\",\"title\":\"Bees\",\"under\":\"Study guide\",\"pages\":3,\"more\":false,\"aimed\":false,\"slides\":["+
                "{\"title\":\"What bees see\",\"points\":[\"Bees see ultraviolet light, which leads them to the nectar.\",\"- Red looks black to them\"],\"say\":\"\",\"page\":2,\"check\":[]}]}"));
            await Settle();Snapshot(Theme.Look+"-light-document",slideWindow);
            all=String.Join(" | ",FindAll<TextBlock>(slideWindow).Where(t=>t.IsVisible).Select(t=>t.Text));
            foreach(string part in new[]{"Document from bees.pdf","1 part \u00b7 Nothing is saved yet","Compare the document with the file","Make Word file"})if(!all.Contains(part))throw new Exception("The document does not say \""+part+"\": "+all);
            made=SlidesSave(root);
            if(made==null || !Path.GetFileName(made).StartsWith("Bees ") || !made.EndsWith(".docx") || new FileInfo(made).Length<2000)throw new Exception("The document was not saved: "+slideSaid.Text);
            // What went wrong is said, and nothing can be made of it.
            SlidesShow("");SlidesEvent(new Dictionary<string,object>{{"kind","slides_ready"},{"text",""},{"problem","The model made no slides of this."}});
            if(slideGo.IsVisible || slideItems.Count>0 || slideProblem!="The model made no slides of this.")throw new Exception("A fault is not kept: "+slideProblem);
            // The whole way, from the words to the list, with a worker made up here.
            Dictionary<string,object> sent=null;
            ownCheck=async delegate(Dictionary<string,object> fields,Action<Dictionary<string,object>> heard){
                sent=fields;await Settle();
                heard(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"slides_ready\",\"title\":\"Bees\",\"under\":\"\",\"pages\":0,\"more\":false,\"aimed\":false,\"slides\":[{\"title\":\"Why they dance\",\"points\":[\"To show the way\"],\"say\":\"\",\"page\":0,\"check\":[]}]}"));
            };
            Prompt.Text="Make slides about bees";
            if(!TrySlides(Prompt.Text))throw new Exception("The words are not taken");
            await Settle();await Settle();
            var wish=sent==null?null:(Dictionary<string,object>)sent["slides"];
            if(wish==null || (string)wish["file"]!="" || (bool)wish["paper"] || Prompt.Text!="" || slideItems.Count!=1 || !slideGo.IsVisible)throw new Exception("From the words to the slides: "+lastError+" "+slideSaid.Text);
            slideWindow.Close();sent=null;
            string own=Path.Combine(root,"bees.pdf");File.WriteAllText(own,"%PDF-1.4");checkPick=delegate{return own;};
            Prompt.Text="Make a quiz from this PDF";
            if(!TrySlides(Prompt.Text))throw new Exception("The words for a document are not taken");
            await Settle();await Settle();
            wish=sent==null?null:(Dictionary<string,object>)sent["slides"];
            if(wish==null || (string)wish["file"]!=own || !(bool)wish["paper"] || slideItems.Count!=1 || !Equals(slideGo.Content,"Make Word file"))throw new Exception("From the words to the document: "+lastError+" "+slideSaid.Text);
        }finally{
            checkPick=null;ownCheck=null;cfg.Vendor=vendor;cfg.Keys[1]=key;Theme.Use(palette);if(slideWindow!=null)slideWindow.Close();Scope.SelectedIndex=scope;Prompt.Clear();Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
