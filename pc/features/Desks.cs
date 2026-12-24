using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Path = System.IO.Path;

// Desks: several tasks at once, each in a browser of its own, while the person keeps
// their screen, pointer and keyboard.
//
// A desk is one task. The app starts a headless Microsoft Edge with a new profile
// folder (features/DeskBrowser.cs), starts a worker of its own for the task with the
// request field `desk` (freefall_pc/features/desk.py), and the worker's native client
// binds the task to that browser (`--desk`, clients/windows/src/desk.rs). So a desk is
// a Background task bound to one thing: the safety gate, the review of risky steps, the
// time limit and Stop are the worker's own, unchanged.
//
// The window shows every desk as a row: a live picture, what it is doing, and its
// result. "Take over" stops the desk's task, keeps its browser and gives the person the
// page (their clicks and keys go to it through the app's own connection); "Hand back"
// starts a new task on the same page that is told what already ran. The results of all
// desks are one table (features/DeskSheet.cs): each desk reports the same named facts, and the
// table is saved as a workbook, as slides or as a CSV file. One desk can plan the others.
//
// A desk is not a second computer and not a security boundary: its pages run on this PC,
// in the person's Windows account. What keeps it apart is a new profile (signed out,
// deleted when the desk closes), no downloads, no apps or folders, and the gate.
partial class Desktop {
    public partial class Profile { public int DeskCount=3, DeskMinutes=10; }

    const string DeskWaiting="Waiting", DeskStarting="Starting its browser", DeskWorking="Working", DeskPausing="Stopping its task",
        DeskYours="Paused for you", DeskFinished="Finished", DeskStopped="Stopped", DeskFailed="Problem";
    const string DeskUncheckedWords="The model's report, not checked";
    const int DeskStartSeconds=120, DeskPictureQuality=50, DeskPageQuality=70, DeskDoneMost=200;
    // Every press should show its answer within this many milliseconds; the work it starts goes on behind
    // (pc/DESKS.md, "What makes it quick"). The self-test logs the times and does not fail on them yet.
    const int DeskAnswerMs=100;
    const string DeskStoppingWords="Stopping";
    const int DeskFormWords=90;   // the empty window's visible words, with the model's name in the fact line

    // The model a desk's requests go to, taken whole at one moment: a key never meets an address saved later.
    class DeskModelUse {
        public int Vendor; public string Model="", Key="";
        public string Checker="";   // who else receives the desk's task and pictures to check its steps; "" when nobody off this PC does
        public Dictionary<string,object> Fields=new Dictionary<string,object>();
        public string Instructions="";   // the custom instructions that go along: what is saved later reaches no desk that was agreed to before
    }
    partial class Desk {
        public int Number, Steps, Run;
        public string Line, Task, State=DeskWaiting, Step="", Result="", Said="", Problem="", StepFault="", Shape;
        public DeskBrowser Browser; public DeskLink Link; public Process Worker;
        public bool Stopping, Halted, Taken, Finished, CanAddTime, Unchecked;
        // What its answer's own source page says of it (DeskProof), and whether that is still being read.
        public string Proof; public bool Proving; public long ProofMs;
        public bool Plan;   // this desk plans the others: its answer fills the boxes and is no row of the table
        public Task<DeskLoaded> Ahead;      // its worker, loading while its browser starts
        public bool Spared, Unseen;         // it took the browser started ahead; its latest picture is not drawn yet
        public long BrowserMs, WordMs;      // from its start: its browser bound, its worker's first word
        public DeskModelUse Use;   // the model as Settings had it when the desk's batch started, or when it was run again
        public readonly List<string> Done=new List<string>();
        public readonly Stopwatch Clock=new Stopwatch();
        public string ReviewId, ReviewText, QuestionId, QuestionText;
        // While it waits for the key's limit for the minute: why, until when on its clock, and where its row says so.
        public string LimitWhy; public TimeSpan LimitTo; public TextBlock LimitCell;
        public bool ReviewMismatch;
        public byte[] Frame;
        // The row, and the window that shows the desk at full size while the person has it.
        public FrameworkElement Row; public Image Picture, Page; public TextBlock Title, Facts, Text, Ask; public Panel Actions; public TextBox Reply;
        public Window Takeover; public TextBox AddressBox; public TextBlock TakeFacts;
        public bool Active {get{return State==DeskStarting || State==DeskWorking || State==DeskPausing || State==DeskYours;}}
        public bool Ended {get{return State==DeskFinished || State==DeskStopped || State==DeskFailed;}}
        public string Outcome {get{return !String.IsNullOrEmpty(Result)?Result:Said;}}
    }

    readonly List<Desk> desks=new List<Desk>();
    readonly SemaphoreSlim deskGate=new SemaphoreSlim(1,1);   // browsers start one after another
    readonly List<DeskBrowser> deskProving=new List<DeskBrowser>();   // browsers of finished desks, kept while their source is read
    bool deskAhead=true;             // the self-test turns this off to time a start with nothing made ready
    Task<DeskBrowser> deskSpare;     // a browser started while the person reads what they agree to
    Task<DeskLoaded> deskSpareWorker;
    string deskSpareExe;
    readonly DispatcherTimer deskTick=new DispatcherTimer{Interval=TimeSpan.FromSeconds(1)};
    // Esc twice within a second stops every desk, as it stops everything else. No native
    // client watches the person's keys for a desk, so the app does while desks work.
    readonly DispatcherTimer deskKeys=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(35)};
    DateTime deskEsc; bool deskEscDown;
    void DeskEscape(bool down,DateTime now){
        if(down && !deskEscDown){
            if((now-deskEsc).TotalMilliseconds<=1000)DesksStopAll(null);
            deskEsc=now;
        }
        deskEscDown=down;
    }
    Window deskWindow;
    TextBox deskTask, deskLines, deskColumns;
    string[] deskCols=new string[0];   // the facts the desks of the last start report
    string deskTopic="";               // and their task, for the files' first lines
    ComboBox deskCount, deskMinutes;
    Expander deskOptions;   // Desks at once and Time for each desk, closed
    Button deskButton, deskStart, deskPlan, deskStopAll, deskSave, deskMore, deskClear;
    CheckBox deskReviewOnly;
    bool deskEditing;      // results are in, and the person asked for the boxes again
    string deskOutFolder;  // where results are saved; the self-test names its own
    StackPanel deskTry;    // the ready-made examples, while the list is empty
    DeskSheet.Example[] deskExamples=new DeskSheet.Example[0];   // as the window opened: their dates follow that day
    TextBlock deskFacts, deskEmpty, deskClosing, deskHomeFacts, deskDoing, deskTotal;
    StackPanel deskForm;
    ScrollViewer deskFormScroll; RowDefinition deskFormRow;   // the boxes scroll when the window is short
    ScrollViewer deskList;   // the table and the tiles, once there are desks
    Grid deskGrid; string deskGridShape;   // the table the desks fill, as the window shows it
    FrameworkElement deskProblem, deskHome;
    Panel deskRows;   // one tile for each desk, side by side
    StackPanel deskProblemHost;
    string deskFolder, deskExe, deskModel, deskKey;
    // What the desks send about the model, taken with the key when they are started. A desk that
    // waits its turn sends these too: an address saved since never meets the key saved before it.
    Dictionary<string,object> deskModelFields=new Dictionary<string,object>();
    static readonly string[] DeskModelNames={"base_url","key_for","decider","decider_key","model_speed"};
    int deskNumber, deskLimit=1, deskSeconds=600, deskVendor;
    string deskChecker="", deskInstructions="";

    void Init_Desks(){
        deskFolder=Path.Combine(Folder,"desks");
        // On the home screen once a model is chosen: desks cannot start without one, and the
        // first screen (App.cs ShowHome) is for the key alone. The tray item is always there.
        var open=deskButton=Ui.Plain("Desks","Open desks",OpenDesks);open.Margin=Theme.After;
        open.Visibility=Show(!OfflineStart);
        var bar=WorkspaceButton.Parent as Panel;
        if(bar!=null)bar.Children.Insert(bar.Children.IndexOf(WorkspaceButton),open);
        AddTrayItem("Open desks",delegate{Restore();OpenDesks();});
        // While desks work, the home screen says so: what a model receives is never out of sight.
        deskHomeFacts=Ui.FactLine("");
        var row=new DockPanel();
        var show=Ui.Plain("Show desks","Show desks",OpenDesks);DockPanel.SetDock(show,Dock.Right);
        row.Children.Add(show);row.Children.Add(deskHomeFacts);
        deskHome=Ui.Card(row);deskHome.Visibility=Visibility.Collapsed;
        AddDashboardCard(490,delegate{return deskHome;});
        AppClosing+=delegate{DesksClose();};
        deskTick.Tick+=delegate{foreach(var d in desks)if(d.Active)DeskFacts(d);DesksLook();};
        deskHold.Tick+=delegate{DeskHold();};
        deskKeys.Tick+=delegate{DeskEscape(GetAsyncKeyState(27)<0,DateTime.UtcNow);};
        // Profiles a run left behind when it ended without closing its desks.
        if(!testing)Task.Run(delegate{DeskBrowser.Sweep(deskFolder);});
    }

    // ---- the window
    void DeskStyle(Window view){
        Ui.Paint(view,Window.BackgroundProperty,Token.Ground);Ui.Paint(view,Window.ForegroundProperty,Token.Ink);
        view.SetResourceReference(Window.FontFamilyProperty,"FontSans");view.FontSize=Theme.SizeBody;
        view.SourceInitialized+=delegate{Chrome(view);};
    }
    void OpenDesks(){
        if(deskWindow!=null){
            if(deskWindow.WindowState==WindowState.Minimized)deskWindow.WindowState=WindowState.Normal;
            deskWindow.Activate();
            return;
        }
        var view=deskWindow=new Window{Title="Desks",Width=Theme.DeskWidth,Height=Math.Min(Theme.DeskHeight,SystemParameters.WorkArea.Height),
            MinWidth=Theme.PageWidth,MinHeight=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        view.Content=DeskView();
        DeskHoldInit(view,deskList);   // features/DeskPause.cs
        // Closing the window stops every desk (the note under the buttons says so); results stay for the next time it opens.
        // It takes an update table opened from it along, so that table's question comes first.
        view.Closing+=(s,e)=>{
            if(updateEditor!=null && updateEditor.Window.Owner==view && updateEditor.HoldsClose(view.Close))e.Cancel=true;
            else DesksStopAll(null);
        };
        view.Closed+=delegate{
            deskWindow=null;
            DeskSpareDrop();
            foreach(var d in desks){d.Row=null;d.Picture=null;d.Shape=null;}
        };
        // Back from minimised: the pictures that came meanwhile are drawn now (DeskPaint).
        view.StateChanged+=delegate{
            if(view.WindowState==WindowState.Minimized)return;
            foreach(var d in desks)if(d.Unseen && d.Frame!=null)DeskPaint(d,d.Frame);
        };
        foreach(var d in desks)deskRows.Children.Add(DeskRow(d));
        DesksShow();
        view.Show();
    }
    static void DeskDock(DockPanel pane,FrameworkElement e,Thickness gap){
        e.Margin=gap;DockPanel.SetDock(e,Dock.Top);pane.Children.Add(e);
    }
    static FrameworkElement DeskGap(FrameworkElement e,Thickness gap){e.Margin=gap;return e;}
    // The next row of the Desks window, as tall as what it holds unless a share of the room is given.
    static RowDefinition DeskPlace(Grid pane,FrameworkElement e,Thickness gap){return DeskPlace(pane,e,gap,GridLength.Auto);}
    static RowDefinition DeskPlace(Grid pane,FrameworkElement e,Thickness gap,GridLength height){
        var row=new RowDefinition{Height=height};
        pane.RowDefinitions.Add(row);
        e.Margin=gap;Grid.SetRow(e,pane.RowDefinitions.Count-1);pane.Children.Add(e);
        return row;
    }
    // The boxes take the room they need and no more. With less than that they scroll, and
    // the buttons under them stay in view: the room is theirs before it is the boxes'.
    void DeskFormFit(){
        if(deskFormRow==null)return;
        bool shown=deskForm.Visibility==Visibility.Visible;
        deskFormRow.MaxHeight=!shown?0:deskForm.ActualHeight>0?deskForm.ActualHeight:Double.PositiveInfinity;
    }
    FrameworkElement DeskView(){
        var pane=new Grid{Margin=Theme.WindowPad};
        DeskPlace(pane,Ui.Text("Desks",Theme.SayLarge,Token.Ink),Theme.NoBorder);
        deskFacts=Ui.FactLine("");
        DeskPlace(pane,deskFacts,Theme.NoteGap);

        // A first task nobody has to write: one press fills the boxes, and Start desks is next.
        // Above the boxes, on one line: on a laptop screen what is under them is out of view.
        deskTry=new StackPanel{Orientation=Orientation.Horizontal};
        var tryLabel=Ui.Text("Try one",Theme.Small,Token.InkSoft);
        tryLabel.VerticalAlignment=VerticalAlignment.Center;tryLabel.Margin=Theme.After;
        deskTry.Children.Add(tryLabel);
        deskExamples=DeskSheet.Examples(DateTime.Today);
        foreach(var example in deskExamples){
            var e=example;
            var b=Ui.Plain(e.Name,"Fill the boxes with this task. No desk starts until you start them",delegate{DeskExample(e);});
            b.Padding=Theme.LinkPad;b.Margin=Theme.After;
            deskTry.Children.Add(b);
        }
        DeskPlace(pane,deskTry,Theme.Above);

        // The boxes, while nothing works. While desks work the window is theirs: one line says the task.
        deskForm=new StackPanel();
        deskTask=Ui.TextArea("What each desk should do",DeskRules.TaskChars);
        deskForm.Children.Add(DeskGap(Ui.Field("What each desk should do",deskTask),Theme.Above));
        deskLines=Ui.TextArea("What to do it for, one per line",DeskRules.MostLines*(DeskRules.LineChars+2));
        deskForm.Children.Add(DeskGap(Ui.Field("What to do it for, one per line",deskLines,Ui.Note("Leave it empty for one desk.")),Theme.Above));
        deskColumns=Ui.TextField("What to report",DeskSheet.MostColumns*(DeskSheet.ColumnChars+2));
        deskForm.Children.Add(DeskGap(Ui.Field("What to report",deskColumns,Ui.Note("Such as price, free plan. Each is a column.")),Theme.Above));

        deskCount=Ui.Choice("Desks at once",Enumerable.Range(1,DeskRules.MostAtOnce).Select(n=>n.ToString()));
        deskCount.SelectedIndex=Math.Max(0,Math.Min(DeskRules.MostAtOnce,cfg.DeskCount)-1);
        deskMinutes=Ui.Choice("Time for each desk",DeskRules.Minutes.Select(m=>m+" minutes"));
        deskMinutes.SelectedIndex=Math.Max(0,Array.IndexOf(DeskRules.Minutes,cfg.DeskMinutes));
        var choices=new Grid();
        choices.ColumnDefinitions.Add(new ColumnDefinition());choices.ColumnDefinitions.Add(new ColumnDefinition());
        var first=Ui.Field("Desks at once",deskCount);first.Margin=Theme.After;
        var second=Ui.Field("Time for each desk",deskMinutes);second.Margin=Theme.Before;
        Grid.SetColumn(second,1);choices.Children.Add(first);choices.Children.Add(second);
        // How many at once and for how long are decided for the person (their last start, or an
        // example's); they stay closed under one heading.
        deskOptions=new Expander{Header="More options",Content=choices,IsExpanded=false};
        deskForm.Children.Add(DeskGap(deskOptions,Theme.Above));
        deskFormScroll=new ScrollViewer{Content=deskForm,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,Focusable=false};
        deskFormRow=DeskPlace(pane,deskFormScroll,Theme.NoBorder,new GridLength(100000,GridUnitType.Star));
        deskForm.SizeChanged+=delegate{DeskFormFit();};
        deskDoing=Ui.Text("",Theme.Body,Token.Ink);deskDoing.TextWrapping=TextWrapping.Wrap;deskDoing.TextTrimming=TextTrimming.None;
        DeskPlace(pane,deskDoing,Theme.Above);
        // One quiet line over Start desks: the total, worked out here from the boxes as they are.
        deskTotal=Ui.Note("");
        DeskPlace(pane,deskTotal,Theme.Above);
        deskLines.TextChanged+=delegate{DeskTotalShow();};
        deskCount.SelectionChanged+=delegate{DeskTotalShow();};
        deskMinutes.SelectionChanged+=delegate{DeskTotalShow();};
        DeskTotalShow();

        deskStart=Ui.Primary("Start desks","Start desks",DesksStart);deskStart.Margin=Theme.After;
        deskStopAll=Ui.Role(Ui.Secondary("Stop all desks","Stop all desks",delegate{DesksStopAll(null);}),Ui.RoleLive);deskStopAll.Margin=Theme.After;
        deskPlan=Ui.Plain("Plan it for me","Turn what you wrote into a task, a list and columns. No other desk starts until you start them",DesksPlan);deskPlan.Margin=Theme.After;
        deskSave=Ui.Secondary("Open spreadsheet","Save the table as a workbook in your documents and open it",delegate{DeskOpen(false);});deskSave.Margin=Theme.After;
        deskMore=Ui.Plain("More","More to do with the results",delegate{DeskMoreMenu().IsOpen=true;});
        deskClear=Ui.Plain("Clear list","Remove the desks that ended",DesksClear);
        deskUpdate=Ui.Secondary("Create update","Save a workbook, slides and an email draft from the results",delegate{CreateDeskUpdate(null);});
        deskUpdate.Margin=Theme.After;
        deskImport=Ui.Secondary("Create update from a file or notes","Choose a file or spreadsheet cells for your update",ShowUpdateSources);
        deskImport.Margin=Theme.After;
        editRecent=Ui.Secondary("Edit last update","Revise the last update in this chat",ReviseLastUpdate);
        editRecent.Margin=Theme.After;
        EditRecentShow();
        var actions=new WrapPanel();
        foreach(var b in new[]{deskStart,deskPlan,deskImport,editRecent,deskStopAll,deskSave,deskUpdate,deskMore,deskClear})actions.Children.Add(b);
        DeskPlace(pane,actions,Theme.Above);
        deskReviewOnly=Ui.Toggle("Show only results to review");
        deskReviewOnly.Click+=delegate{DesksShow();};
        DeskPlace(pane,deskReviewOnly,Theme.NoteGap);
        // Under Create update from a file or notes while there are no desks, in a row of its own, so it is never cut in half.
        deskEmpty=Ui.Note("Each update includes a workbook, slides and an email draft.");
        DeskPlace(pane,deskEmpty,Theme.NoteGap);
        deskClosing=Ui.Note(DeskClosingWords);
        DeskPlace(pane,deskClosing,Theme.NoteGap);
        deskProblemHost=new StackPanel();
        DeskPlace(pane,deskProblemHost,Theme.NoteGap);

        deskRows=new WrapPanel{ItemWidth=Theme.DeskTileWidth};
        var list=new StackPanel();
        deskGrid=new Grid{Margin=Theme.Below};deskGridShape=null;
        list.Children.Add(deskGrid);list.Children.Add(deskRows);
        deskList=new ScrollViewer{Content=list,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        DeskPlace(pane,deskList,Theme.Above,new GridLength(1,GridUnitType.Star));
        return pane;
    }
    // What else the results allow, one press away under More. Built as it opens, like the app's other
    // menus, so it is in the palette and the state of that moment. Empty with no results.
    ContextMenu DeskMoreMenu(){
        var menu=new ContextMenu{PlacementTarget=deskMore,Placement=System.Windows.Controls.Primitives.PlacementMode.Bottom};
        if(!DeskHasResults())return menu;
        bool busy=desks.Any(d=>d.Active || d.State==DeskWaiting), done=!busy && !deskEditing;
        Action<bool,bool,string,string,Action> add=(offered,ready,text,name,click)=>{
            if(!offered)return;
            var item=new MenuItem{Header=text,ToolTip=name,IsEnabled=ready};
            System.Windows.Automation.AutomationProperties.SetName(item,name);
            item.Click+=delegate{click();};
            menu.Items.Add(item);
        };
        add(true,true,"Open presentation","Save the table as slides in your documents and open them",delegate{DeskOpen(true);});
        add(true,true,"Copy results","Copy the results as a table",DesksCopy);
        add(done,!savingUpdate,"Combine","Compare research with a local table",ChooseCombinedSource);
        add(recentUpdate!=null,!savingUpdate,"Edit last update","Revise the last update in this chat",ReviseLastUpdate);
        add(done,true,"New task","Show the boxes again. The results stay until a different task starts or you clear the list",delegate{deskEditing=true;DesksShow();deskTask.Focus();});
        add(!busy,true,"Clear list","Remove the desks that ended",DesksClear);
        return menu;
    }
    bool DeskHasResults(){return desks.Any(d=>d.Ended && !d.Plan);}
    void DeskTotalShow(){
        if(deskTotal==null)return;
        deskTotal.Text=DeskRules.Total(DeskRules.Lines(deskLines.Text).Length,deskCount.SelectedIndex+1,DeskRules.Minutes[Math.Max(0,deskMinutes.SelectedIndex)]);
    }
    // A desk by the name its row has: its line ("Hooli"), else its number.
    static string DeskName(Desk d){return String.IsNullOrEmpty(d.Line) || d.Plan?"Desk "+d.Number:d.Line;}
    // A problem with the start, said in words on a ruled row. null clears it.
    void DeskSay(string problem){DeskSay("Problem",problem);}
    void DeskSay(string label,string text){
        if(deskProblemHost==null)return;
        deskProblemHost.Children.Clear();
        deskProblem=null;
        if(String.IsNullOrEmpty(text))return;
        deskProblem=Ui.Row(label,text);
        deskProblemHost.Children.Add(deskProblem);
    }
    // An example fills the boxes with a small task on pages anyone can read. Starting is still the person's press.
    void DeskExample(DeskSheet.Example e){
        if(desks.Any(d=>d.Active || d.State==DeskWaiting))return;
        deskTask.Text=e.Task;deskLines.Text=String.Join("\r\n",e.Lines);deskColumns.Text=e.Columns;
        deskCount.SelectedIndex=Math.Min(DeskRules.MostAtOnce,e.Lines.Length)-1;
        deskMinutes.SelectedIndex=Math.Max(0,Array.IndexOf(DeskRules.Minutes,DeskSheet.ExampleMinutes));
        DeskSay(null);
        deskStart.Focus();
    }
    // What to read when the desks have ended: how many finished, and what to do next.
    const string DeskClosingWords="Esc twice or closing this window stops every desk. Minimise it to keep them working.";
    string DeskDoneWords(){
        var ended=desks.Where(d=>d.Ended && !d.Plan).ToList();
        int finished=ended.Count(d=>d.State==DeskFinished);
        if(finished==ended.Count)return (ended.Count==1?"The desk finished":"All "+ended.Count+" desks finished")+". Read the table, then open it as a spreadsheet or as slides.";
        return finished+" of "+DeskCountWords(ended.Count)+" finished. Run the others again from the table, or open what there is.";
    }
    // Over the table while a desk waits for the person: which, and for what. In place of the task, so the buttons keep their place.
    string DeskCallWords(){
        var waits=desks.Where(d=>DeskNeeds(d)!=null).ToList();
        return waits.Count==0?null:DeskRules.Calls(DeskName(waits[0]),DeskNeeds(waits[0]),waits.Count-1);
    }
    void DesksShow(){
        int active=desks.Count(d=>d.Active), waiting=desks.Count(d=>d.State==DeskWaiting);
        bool busy=active+waiting>0;
        if(busy && !deskTick.IsEnabled)deskTick.Start();
        if(!busy)deskTick.Stop();
        if(busy && !deskKeys.IsEnabled && !testing){deskEscDown=false;deskKeys.Start();}
        if(!busy)deskKeys.Stop();
        if(deskHome!=null){
            deskHome.Visibility=Show(busy);
            var who=desks.Where(d=>d.Active || d.State==DeskWaiting).Select(d=>Names[DeskUseOf(d).Vendor]).Distinct().ToArray();
            deskHomeFacts.Text=Ui.Facts(DeskCountWords(active)+" working",waiting>0?waiting+" waiting":"",String.Join(" and ",who)+(who.Length>1?" receive":" receives")+" their pages");
        }
        if(busy)SetState("desks",DeskCountWords(active+waiting)+" working",StateAttention+1);else ClearState("desks");
        if(deskWindow==null)return;
        // Every tile says what its row in the table says: a desk's state can change without its own redraw.
        foreach(var d in desks)DeskShow(d);
        int v=cfg.Vendor;
        deskFacts.Text=Ui.Facts(v==0 || v==7?"":Names[v]+" "+RunModel(v),"Each desk is its own signed-out browser","It never sees your screen");
        // Three views. Nothing yet, or the person asked for the boxes: the boxes and Start desks.
        // Desks at work: their task in a line, and Stop all desks. Desks ended: how it went, the
        // table, and the table as a file as the one filled button.
        bool results=DeskHasResults();
        bool done=!busy && results && !deskEditing;
        deskStart.Visibility=deskPlan.Visibility=deskForm.Visibility=deskTotal.Visibility=Show(!busy && !done);
        DeskFormFit();
        deskDoing.Visibility=Show(busy || done);
        deskDoing.Text=done?DeskDoneWords():DeskCallWords()??DeskShort(deskTask.Text,300);
        deskStopAll.Visibility=Show(busy);
        deskClosing.Visibility=Show(busy);
        deskSave.Visibility=deskMore.Visibility=Show(results);
        deskImport.Visibility=Show(!busy && !done);
        deskUpdate.Visibility=Show(done);
        EditRecentShow();
        Ui.Role(deskSave,done?Ui.RolePrimary:Ui.RoleSecondary);
        deskTry.Visibility=Show(!busy && desks.Count==0);
        // With results it is under More. A plan that ended alone has no results, so no More.
        deskClear.Visibility=Show(!busy && desks.Count>0 && !results);
        deskTask.IsEnabled=deskLines.IsEnabled=deskColumns.IsEnabled=deskCount.IsEnabled=deskMinutes.IsEnabled=!busy;
        deskEmpty.Visibility=Show(desks.Count==0);deskList.Visibility=Show(desks.Count>0);
        int review=desks.Count(DeskNeedsReview);
        bool offer=done && review>0 && desks.Any(d=>!d.Plan && !DeskNeedsReview(d));   // only when it would hide something
        if(!offer)deskReviewOnly.IsChecked=false;
        deskReviewOnly.Visibility=Show(offer);
        deskReviewOnly.Content="Show only results to review ("+review+"). Copies and files include all results.";
        bool filter=offer && deskReviewOnly.IsChecked==true;
        foreach(var d in desks)if(d.Row!=null)d.Row.Visibility=Show(!filter || DeskNeedsReview(d));
        DeskGridShow(filter);
        if(!busy)DeskSignal(false);   // the last desk ended, from wherever it was stopped
        deskHomeDue=done && deskMoved;
        if(deskHomeDue)DeskHold();
        WebSearchWords(done);   // features/WebSearch.cs
    }
    // The table as it fills: a row for each desk, a column for each fact, then the source.
    // It is what the person reads before saving anything, so a desk that has not ended says so
    // in its row and a desk that failed says why.
    // A partial match still needs a reader. A yes/no answer, for example, cannot be checked.
    bool DeskNeedsReview(Desk d){
        if(d.Plan || !d.Ended)return false;
        return d.State!=DeskFinished || d.Proving || deskCols.Length==0 || d.Proof!=DeskProof.FoundWords(deskCols.Length);
    }
    void DeskGridShow(bool filter){
        var shown=desks.Where(d=>!d.Plan && (!filter || DeskNeedsReview(d))).ToList();
        bool on=shown.Count>0, named=deskCols.Length>0;
        deskGrid.Visibility=Show(on);
        string shape=!on?"":String.Join(",",deskCols)+"\n"+String.Join("\n",shown.Select(d=>d.Number+" "+d.State+" "+(d.Ended?d.Outcome+" "+d.Problem:DeskLimited(d)?d.LimitWhy:DeskStateWords(d))));   // not the seconds: the table is not built again for each
        if(shape==deskGridShape)return;
        deskGridShape=shape;
        deskGrid.Children.Clear();deskGrid.RowDefinitions.Clear();deskGrid.ColumnDefinitions.Clear();
        if(!on)return;
        var head=new List<string>{"Item"};
        if(named){head.AddRange(deskCols);head.Add(DeskSheet.SourceName);}else head.Add("Result");
        foreach(var name in head)deskGrid.ColumnDefinitions.Add(new ColumnDefinition());
        Func<int,int,string,TextStyle,string,Border> cell=(row,column,text,style,colour)=>{
            var t=Ui.Text(DeskShort(text,named?200:600),style,colour);t.TextWrapping=TextWrapping.Wrap;t.TextTrimming=TextTrimming.None;t.Margin=Theme.After;
            var b=new Border{BorderThickness=Theme.Rule,Padding=Theme.RowPad,Child=t};
            Ui.Paint(b,Border.BorderBrushProperty,Token.Line);
            Grid.SetRow(b,row);Grid.SetColumn(b,column);deskGrid.Children.Add(b);
            return b;
        };
        deskGrid.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        for(int c=0;c<head.Count;c++)cell(0,c,head[c],Theme.Small,Token.InkSoft);
        int r=0;
        foreach(var d in shown){
            deskGrid.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
            r++;d.LimitCell=null;
            var line=DeskSheet.RowFor(String.IsNullOrEmpty(d.Line)?"Desk "+d.Number:d.Line,d.Ended?d.Outcome:"",d.Problem,d.State,d.State==DeskFinished,deskCols);
            var item=cell(r,0,line.Item,Theme.BodyStrong,Token.Ink);
            if(d.State==DeskStopped || d.State==DeskFailed)DeskAgainBeside(d,item);
            // A desk with nothing to show yet says where it is; one that ended without an answer in the form says what it gave.
            bool said=d.Missed==null && line.Cells.Any(x=>x!="");   // what came after a step that was not done stays in the tile
            string state=DeskStateWords(d);
            string plain=d.State==DeskFinished?line.Notes:line.Notes!=""?state.TrimEnd('.')+". "+line.Notes:state;
            // A desk that waits for the person says so in the text colour. Its state is no fact of the first column, so it takes the empty ones.
            string quiet=(d.State==DeskYours || d.Asked || DeskNeeds(d)!=null) && !d.Stopping?Token.Ink:Token.InkSoft;
            if(!named){
                var only=cell(r,1,plain,Theme.Body,d.State==DeskFinished?Token.Ink:quiet);
                if(DeskLimited(d) && plain==state)d.LimitCell=(TextBlock)only.Child;
                continue;
            }
            if(said)for(int c=0;c<deskCols.Length;c++)cell(r,c+1,line.Cells[c],Theme.Body,Token.Ink);
            else{
                var wait=cell(r,1,plain,Theme.Body,quiet);
                if(DeskLimited(d) && plain==state)d.LimitCell=(TextBlock)wait.Child;   // DeskFacts counts down in it
                Grid.SetColumnSpan(deskGrid.Children[deskGrid.Children.Count-1],line.Source==""?head.Count-1:deskCols.Length);
            }
            if(said || line.Source!="")DeskSourceLink(cell(r,head.Count-1,line.Source,Theme.Small,Token.InkSoft),line.Source);
        }
    }
    // The address in a Source cell opens in the person's own browser, when they press it. Its words are the site
    // it goes to. Anything else the cell says stays above it as text.
    void DeskSourceLink(Border cell,string source){
        string to=DeskProof.Opens(source);
        if(to==null)return;
        string shown=DeskProof.Shown(to);
        var link=Ui.Plain(shown,"Open "+shown+" in your browser",delegate{DeskOpens(to);});
        var words=Ui.Text(shown,Theme.Small,Token.Ink);
        words.TextWrapping=TextWrapping.Wrap;words.TextTrimming=TextTrimming.None;words.TextDecorations=TextDecorations.Underline;
        link.Content=words;link.ToolTip=to;
        link.Padding=Theme.NoBorder;link.MinHeight=0;link.HorizontalAlignment=HorizontalAlignment.Left;link.HorizontalContentAlignment=HorizontalAlignment.Left;
        var said=cell.Child;cell.Child=null;
        var all=new StackPanel();
        if(source.Trim()!=DeskProof.Link(source))all.Children.Add(said);
        all.Children.Add(link);
        cell.Child=all;
    }
    // Run again stands beside the desk's name in the table too: its tile can be below the edge of the window.
    void DeskAgainBeside(Desk d,Border item){
        var name=(TextBlock)item.Child;item.Child=null;
        var again=Ui.Plain("Run again","Start this desk's task again",delegate{DeskAgain(d);});
        again.Padding=Theme.LinkPad;again.MinHeight=0;   // a row of the table stays a row
        name.VerticalAlignment=VerticalAlignment.Center;
        var line=new WrapPanel();
        line.Children.Add(name);line.Children.Add(again);
        item.Child=line;
    }
    static string DeskCountWords(int n){return n==1?"1 desk":n+" desks";}

    // ---- one desk's row
    FrameworkElement DeskRow(Desk d){
        // A tile: the desk's live picture over its words, so several desks are in view at once.
        d.Picture=new Image{Stretch=Stretch.Uniform};
        var frame=new Border{Width=Theme.DeskPictureWidth,Height=Theme.DeskPictureHeight,BorderThickness=Theme.Hairline,Child=d.Picture,
            Margin=Theme.LabelGap,HorizontalAlignment=HorizontalAlignment.Left};
        Ui.Paint(frame,Border.BorderBrushProperty,Token.Line);Ui.Paint(frame,Border.BackgroundProperty,Token.Raised);
        if(d.Frame!=null)d.Picture.Source=DeskImage(d.Frame);
        var s=new StackPanel();
        d.Title=Ui.Text("",Theme.BodyStrong,Token.Ink);
        d.Facts=Ui.FactLine("");d.Facts.Margin=Theme.TryLabelGap;
        d.Text=Ui.Text("",Theme.Body,Token.Ink);d.Text.TextWrapping=TextWrapping.Wrap;d.Text.TextTrimming=TextTrimming.None;
        d.Text.VerticalAlignment=VerticalAlignment.Top;
        var text=new ScrollViewer{Content=d.Text,MaxHeight=Theme.ReviewMax,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,Margin=Theme.NoteGap};
        d.Ask=Ui.Text("",Theme.BodyStrong,Token.Ink);d.Ask.TextWrapping=TextWrapping.Wrap;d.Ask.TextTrimming=TextTrimming.None;d.Ask.Margin=Theme.NoteGap;
        d.Reply=Ui.TextField("Your answer for this desk",500);d.Reply.Margin=Theme.NoteGap;
        d.Reply.KeyDown+=(o,e)=>{if(e.Key==Key.Enter){e.Handled=true;DeskAnswer(d);}};
        d.Actions=new WrapPanel{Margin=Theme.NoteGap};
        s.Children.Add(frame);s.Children.Add(d.Title);s.Children.Add(d.Facts);s.Children.Add(text);s.Children.Add(d.Ask);s.Children.Add(d.Reply);s.Children.Add(d.Actions);
        s.Margin=Theme.GlyphGap;
        d.Row=Ui.Card(s);d.Shape=null;
        DeskShow(d);
        return d.Row;
    }
    static ImageSource DeskImage(byte[] jpeg){
        try{
            var image=new BitmapImage();
            image.BeginInit();image.CacheOption=BitmapCacheOption.OnLoad;image.StreamSource=new MemoryStream(jpeg);image.EndInit();
            image.Freeze();
            return image;
        }catch(NotSupportedException){return null;}
        catch(IOException){return null;}
        catch(ArgumentException){return null;}
    }
    // What stands behind a finished desk's answer: what its source page says of it, or that nothing checked it.
    static string DeskChecked(Desk d){
        if(d.State!=DeskFinished)return "";
        return d.Proving?"Reading its source":d.Proof??(d.Unchecked?DeskUncheckedWords:"");
    }
    static string DeskOutcome(Desk d){
        string words=d.Proving?(d.Unchecked?DeskUncheckedWords:""):DeskChecked(d);
        return words==""?d.State:d.State+". "+words;
    }
    void DeskFacts(Desk d){
        if(d.Facts==null)return;
        if(d.LimitCell!=null && DeskLimited(d))d.LimitCell.Text=DeskStateWords(d);
        string steps=d.Steps==0?"":d.Steps==1?"1 step":d.Steps+" steps";
        d.Facts.Text=Ui.Facts(d.Asked && !d.Stopping?DeskYours:DeskWaits(d)?"Waits for "+DeskNeeds(d):DeskStateWords(d),d.State==DeskWaiting?"":DeskRules.Clock(d.Clock.Elapsed.TotalSeconds),steps,
            DeskChecked(d));
        if(d.TakeFacts!=null)d.TakeFacts.Text=Ui.Facts("Desk "+d.Number,d.Asked?DeskTakeWords(d):d.State==DeskYours?"Your turn. Click and type in the page":d.State,
            d.Link!=null && !String.IsNullOrEmpty(d.Link.LastDialog)?"The page asked: "+DeskShort(d.Link.LastDialog,80)+" It was answered no":"");
    }
    // What a tile and its row say the desk is doing. A press on Stop shows at once; the worker
    // takes a moment to end. A desk the person holds says what to do and where.
    static string DeskStateWords(Desk d){
        if(DeskWaits(d))return DeskRules.InRow(DeskNeeds(d));
        return d.Stopping && d.Active?DeskStoppingWords:d.Asked?DeskCheckWords(d)+(d.CheckGone || d.CheckStays?"":" Choose what to do on its tile."):d.State==DeskYours?DeskRules.YourTurn("Desk "+d.Number):
            DeskLimited(d)?DeskRules.GoesOn(d.LimitWhy,(d.LimitTo-d.Clock.Elapsed).TotalSeconds):d.State;
    }
    static bool DeskLimited(Desk d){return d.LimitWhy!=null && d.State==DeskWorking && !d.Stopping;}
    // A desk at work that asks first, or asks something.
    static bool DeskWaits(Desk d){return d.State==DeskWorking && DeskNeeds(d)!=null;}
    static string DeskShort(string text,int most){
        text=String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        return text.Length<=most?text:text.Substring(0,most).TrimEnd()+" (cut)";
    }
    // Bring a desk's row up to date. The buttons are rebuilt only when what they offer changes,
    // so a step arriving never takes a button from under the pointer.
    void DeskShow(Desk d){
        if(d.Row==null)return;
        d.Title.Text=String.IsNullOrEmpty(d.Line)?"Desk "+d.Number:Ui.Facts("Desk "+d.Number,d.Line);
        DeskFacts(d);
        bool ended=d.Ended;
        string body=ended?d.Outcome:StepWords.Plain(d.Step,"",false);   // a desk acts in its own page
        if(d.State==DeskFailed || (d.State==DeskStopped && d.Problem!=""))body=String.IsNullOrEmpty(body)?d.Problem:d.Problem+"\n\n"+body;
        d.Text.Text=body??"";
        Ui.Paint(d.Text,TextBlock.ForegroundProperty,ended?Token.Ink:Token.InkSoft);
        bool stopping=d.Stopping && d.Active;   // nothing more to press: the desk is on its way out
        bool review=d.ReviewId!=null && d.State==DeskWorking && !stopping, question=d.QuestionId!=null && d.State==DeskWorking && !stopping, asked=d.Asked && !stopping;
        d.Ask.Text=review?(d.ReviewMismatch?DeskRules.Mismatch+"\n\n":"")+"Asks first: "+d.ReviewText:question?d.QuestionText:asked?DeskCheckWords(d)+(d.CheckGone || d.CheckStays?"":" "+DeskPerson.Choices(d.CheckRefused)):"";
        d.Ask.Visibility=Show(review || question || asked);
        d.Reply.Visibility=Show(question);
        string shape=d.State+(stopping?" stopping":"")+(review?" review":"")+(question?" question":"")+(asked?d.CheckStays?" stays":" check":"")+(d.CanAddTime?" time":"");
        if(shape==d.Shape)return;
        d.Shape=shape;
        d.Actions.Children.Clear();d.Allow=null;
        Action<Button> add=b=>{b.Margin=Theme.After;d.Actions.Children.Add(b);};
        if(review){
            add(d.Allow=Ui.Secondary("Allow once","Allow this step once",delegate{DeskDecide(d,true);}));
            d.StoodAt=DeskNow();DeskHold();   // a new button has not stood yet
            add(Ui.Secondary("Decline","Decline this step",delegate{DeskDecide(d,false);}));
        }
        if(question)add(Ui.Secondary("Send answer","Send your answer to this desk",delegate{DeskAnswer(d);}));
        if(d.State==DeskWorking && !stopping){
            if(d.CanAddTime)add(Ui.Secondary("Add time","Give this desk its time again",delegate{DeskAddTime(d);}));
            add(Ui.Secondary("Take over","Stop this desk's task and use its page yourself",delegate{DeskTakeOver(d);}));
        }
        // Two ways on with the same weight, and the person picks.
        if(asked){
            add(Ui.Secondary("Open in my browser","Open this page in your own browser and close the desk",delegate{DeskOpenOwn(d);}));
            if(d.CheckStays)add(Ui.Secondary("Finish here","Finish in this desk's page yourself",delegate{DeskOpenTakeover(d);}));
            else add(Ui.Secondary("Take over","Do the check in this desk's page yourself, then let the desk go on",delegate{DeskOpenTakeover(d);}));
            if(d.State==DeskYours)add(Ui.Plain("Hand back","Let the desk go on with its task from this page",delegate{DeskHandBack(d);}));
        }
        else if(d.State==DeskYours && !stopping){
            add(Ui.Secondary("Show page","Show this desk's page",delegate{DeskOpenTakeover(d);}));
            add(Ui.Secondary("Hand back","Let the desk go on with its task from this page",delegate{DeskHandBack(d);}));
        }
        if(d.Active && !stopping)add(Ui.Plain(d.State==DeskYours?"Close desk":"Stop","Stop this desk and close its browser",delegate{DeskStop(d);}));
        if(d.State==DeskWaiting)add(Ui.Plain("Remove","Remove this desk from the list",delegate{DeskRemove(d);}));
        if(d.State==DeskStopped || d.State==DeskFailed)add(Ui.Plain("Run again","Start this desk's task again",delegate{DeskAgain(d);}));
        d.Actions.Visibility=Show(d.Actions.Children.Count>0);
    }

    // ---- starting
    // Why these words may not go to a desk, or null. The custom instructions go with them, earlier activity does not.
    string DeskPrivate(params string[] typed){
        string held=PrivateWords(cfg.Vendor,typed);
        return held!=null?held.Replace(PrivateHint,""):   // that key is the task field's
            PrivateWords(cfg.Vendor,cfg.Instructions)!=null?"Possible key or password in the instructions. Remove it in Settings.":null;
    }
    // Why desks cannot start now, or null. typed: every word they would send.
    string DeskReady(params string[] typed){
        string held=DeskPrivate(typed);   // Request privacy holds here too
        if(held!=null)return held;
        int v=cfg.Vendor;
        if(v==0 || v==7)return "Desks need a model. Choose one in Settings.";
        if(NeedsKey(v) && String.IsNullOrWhiteSpace(RunKey(v)))return "Add a key for "+Names[v]+" in Settings.";
        if(v==VendorCustom && AddressFor(v)=="")return "Enter the server address in Settings.";
        if(CheckerSpec(cfg)!=null){
            int c=VendorIndex(CheckerVendor(cfg));
            if(NeedsKey(c) && c!=v && String.IsNullOrWhiteSpace(cfg.Keys[c]))return "Add a key for "+Names[c]+" in Settings, or choose the offline check for steps.";
        }
        if(DeskBrowser.Find()==null)return "Desks need Microsoft Edge or Chrome, and neither was found on this PC.";
        UsageMeasure();
        if(usage.Check()!=null)return usage.PauseText()+" Allow more on the home screen, then start the desks.";
        return null;
    }
    // What the person agrees to before desks start: who receives what, and what a desk is.
    string DeskDisclosure(int count){
        int v=cfg.Vendor;
        string message=Names[v]+" receives each task and what its desk shows: the pages the desk opens, as pictures and as lists of their controls. "+
            "It does not receive your screen or anything from your other apps."+
            "\n\nA desk is a browser of its own on this PC, in your Windows account, signed out. It forgets everything when it closes. "+
            "It is not a separate computer: the pages a desk opens run on this PC."+
            "\n\nA desk clicks and types on its pages without asking. A step that sends, deletes, pays or types into a password field asks first in the desk's row and waits up to 10 minutes for you. "+
            "A desk cannot download files or open your apps or folders."+
            "\n\nUse may cost money"+(count>1?": "+count+" desks make about "+count+" times the model requests of 1.":".");
        string spec=CheckerSpec(cfg);
        if(spec!=null){
            int c=VendorIndex(CheckerVendor(cfg));
            message+="\n\n"+(c==VendorOllama || c==VendorLmStudio?"A model on this PC checks each step.":
                (cfg.Checker=="decisions"?"OpenAI Decisions":Names[c])+" ("+VendorHosts[c]+") also receives each task and pictures of its desk, to check each step.");
        }
        if(!String.IsNullOrEmpty(cfg.Instructions))message+="\n\nAlso sent: your custom instructions.";
        return message;
    }
    void DesksStart(){
        if(desks.Any(d=>d.Active || d.State==DeskWaiting))return;
        string task=deskTask.Text.Trim();
        var lines=DeskRules.Lines(deskLines.Text);
        var columns=DeskSheet.Columns(deskColumns.Text);
        string problem=DeskRules.Problem(task,lines)??DeskSheet.Problem(columns)??DeskReady(task,deskLines.Text,deskColumns.Text);
        DeskSay(problem);
        if(problem!=null)return;
        int v=cfg.Vendor, count=Math.Max(1,lines.Length), minutes=DeskRules.Minutes[Math.Max(0,deskMinutes.SelectedIndex)];
        int atOnce=Math.Min(deskCount.SelectedIndex+1,count);
        Button accept;
        var review=Approval(task,Ui.Facts(DeskCountWords(count),atOnce<count?atOnce+" at once":"",minutes+" minutes each",Names[v]+" "+RunModel(v)),
            DeskDisclosure(count),"Start "+DeskCountWords(count),out accept);
        review.Owner=deskWindow;review.WindowStartupLocation=WindowStartupLocation.CenterOwner;
        DeskSpareBegin();
        if(review.ShowDialog()!=true){DeskSpareDrop();return;}
        if(cfg.DeskCount!=deskCount.SelectedIndex+1 || cfg.DeskMinutes!=minutes){cfg.DeskCount=deskCount.SelectedIndex+1;cfg.DeskMinutes=minutes;SaveProfile();}
        DesksBegin(task,lines,columns,atOnce,minutes*60);
    }
    // One desk plans the rest: it turns what the person wrote into a task, a list and the
    // facts to report, and may search the web for the list. Its answer goes into the boxes
    // for the person to read and change. No desk starts from a plan by itself.
    void DesksPlan(){
        if(desks.Any(d=>d.Active || d.State==DeskWaiting))return;
        string goal=deskTask.Text.Trim();
        string problem=DeskRules.Problem(goal,new string[0])??DeskReady(goal);
        if(problem==null && goal.Length<12)problem="Write what you want compared or found, in a sentence, then plan it.";
        DeskSay(problem);
        if(problem!=null)return;
        int v=cfg.Vendor, minutes=DeskRules.Minutes[0];
        Button accept;
        var review=Approval(goal,Ui.Facts("1 desk plans the work",minutes+" minutes at most",Names[v]+" "+RunModel(v)),
            "The plan is a task for each desk, the list to do it for and what to report. It goes into the boxes for you to read and change, and no other desk starts until you start them.\n\n"+
            DeskDisclosure(1),"Start planning",out accept);
        review.Owner=deskWindow;review.WindowStartupLocation=WindowStartupLocation.CenterOwner;
        DeskSpareBegin();
        if(review.ShowDialog()!=true){DeskSpareDrop();return;}
        DesksPlanBegin(goal,minutes*60);
    }
    void DesksPlanBegin(string goal,int seconds,bool pages=true){
        DesksReadyToRun(1,seconds);
        var d=new Desk{Number=++deskNumber,Line="Plan",Task=DeskSheet.PlanTask(goal,pages),Plan=true,Use=DeskBatchUse()};
        desks.Add(d);
        if(deskRows!=null)deskRows.Children.Add(DeskRow(d));
        DesksPump();
    }
    // A planning desk ended: a plan it gave goes into the boxes, and the row says so.
    void DeskPlanned(Desk d){
        if(d.State!=DeskFinished)return;
        var plan=DeskSheet.ReadPlan(d.Outcome);
        if(plan==null){
            d.State=DeskFailed;
            d.Problem="The answer was not a plan. Plan again, or write the task and the list yourself.";
            return;
        }
        d.Result="Planned "+DeskCountWords(plan.Lines.Length)+(plan.Columns.Length>0?" reporting "+String.Join(", ",plan.Columns):"")+
            ". The plan is in the boxes above. Read it, change what you want, then start the desks.";
        if(deskWindow==null)return;
        deskTask.Text=plan.Task;deskLines.Text=String.Join("\r\n",plan.Lines);deskColumns.Text=String.Join(", ",plan.Columns);
    }
    // The approved start: one desk per line, the first ones now and the rest as desks end.
    void DesksBegin(string task,string[] lines,int atOnce,int seconds){DesksBegin(task,lines,new string[0],atOnce,seconds);}
    void DesksReadyToRun(int atOnce,int seconds){
        deskEditing=false;
        var use=DeskUseNow();
        deskVendor=use.Vendor;deskModel=use.Model;deskKey=use.Key;deskModelFields=use.Fields;deskChecker=use.Checker;deskInstructions=use.Instructions;
        deskExe=DeskBrowser.Find();deskLimit=Math.Max(1,Math.Min(DeskRules.MostAtOnce,atOnce));deskSeconds=seconds;
    }
    void DesksBegin(string task,string[] lines,string[] columns,int atOnce,int seconds){
        DesksReadyToRun(atOnce,seconds);
        // More lines for the same task join the table. A different task starts a table of its own.
        if(deskTopic!=task || !deskCols.SequenceEqual(columns))
            foreach(var old in desks.Where(d=>d.Ended).ToArray()){
                desks.Remove(old);
                if(deskRows!=null && old.Row!=null)deskRows.Children.Remove(old.Row);
            }
        deskCols=columns;deskTopic=task;
        var use=DeskBatchUse();
        foreach(var line in lines.Length==0?new[]{""}:lines){
            var d=new Desk{Number=++deskNumber,Line=line,Task=DeskSheet.TaskFor(task,line,columns)+deskOnlyLook,Use=use};
            desks.Add(d);
            if(deskRows!=null)deskRows.Children.Add(DeskRow(d));
        }
        DesksPump();
    }
    // Start waiting desks while there is room.
    void DesksPump(){
        if(!closing){
            while(desks.Count(d=>d.Active)<deskLimit){
                var next=desks.FirstOrDefault(d=>d.State==DeskWaiting);
                if(next==null)break;
                next.State=DeskStarting;
                var ignored=DeskRun(next);
            }
        }
        // A browser made ready that no desk is about to take is not kept (Stop all pressed straight after Start).
        if(!desks.Any(d=>d.State==DeskWaiting || d.State==DeskStarting))DeskSpareDrop();
        DesksShow();
    }
    async Task DeskRun(Desk d){
        d.Clock.Restart();d.Stopping=d.Halted=d.Finished=d.Unchecked=d.Proving=d.Spared=false;d.Proof=d.Missed=null;d.Allowed=0;d.Problem=d.StepFault=d.Step=d.Result=d.Said="";d.Steps=0;d.Done.Clear();
        d.Check=d.Passed=d.Doc=d.Opened=null;d.CheckGone=d.CheckStays=false;d.Alone.Clear();d.Left=deskSeconds;
        d.BrowserMs=d.WordMs=0;
        DeskShow(d);
        try{
            // Its worker loads while its browser starts. The first desk of a start takes the one loaded ahead.
            DeskAheadDrop(d);
            if(deskAhead){
                d.Ahead=deskSpareWorker??Task.Run(()=>DeskLoad());
                deskSpareWorker=null;
            }
            await deskGate.WaitAsync();
            try{
                if(d.Stopping){DeskEnd(d,DeskStopped,null);return;}
                d.Browser=await DeskSpareTake();
                d.Spared=d.Browser!=null;
                if(d.Browser==null)d.Browser=await DeskBrowser.Start(deskExe,deskFolder,DeskStartSeconds);
                if(d.Stopping){DeskEnd(d,DeskStopped,null);return;}
                d.Link=await DeskLink.Connect(d.Browser.Endpoint);
                DeskWatch(d);
                await d.Link.Watch((int)Theme.DeskPictureWidth*2,DeskPictureQuality,3);
                d.BrowserMs=d.Clock.ElapsedMilliseconds;
            }finally{deskGate.Release();}
            if(d.Stopping){DeskEnd(d,DeskStopped,null);return;}
            await DeskWork(d,"");
        }catch(Exception e){
            DeskEnd(d,d.Stopping?DeskStopped:DeskFailed,d.Stopping?null:e.Message);
        }
    }
    // ---- made ready ahead (pc/DESKS.md, "What makes it quick")
    // A worker that has loaded everything and waits for its request (worker.py main, --warm).
    // Until the request comes it holds no key and connects to nothing, as the app's own
    // spare does (features/WarmWorker.cs).
    sealed class DeskLoaded {public Process Worker; public Task<string> Errors;}
    static DeskLoaded DeskLoad(){
        try{
            var p=Process.Start(WorkerStart(true));
            return new DeskLoaded{Worker=p,Errors=p.StandardError.ReadToEndAsync()};
        }catch(Exception){return null;}   // the desk starts its own and says what is wrong
    }
    static void DeskUnload(Task<DeskLoaded> loading){
        if(loading==null)return;
        loading.ContinueWith(t=>{
            var l=t.Status==TaskStatus.RanToCompletion?t.Result:null;
            if(l==null)return;
            Kill(l.Worker);l.Worker.Dispose();
        });
    }
    static void DeskAheadDrop(Desk d){
        var loading=d.Ahead;d.Ahead=null;
        DeskUnload(loading);
    }
    // The person pressed Start desks and is reading what they agree to. The first desk's
    // browser and worker start now, so they are ready when the person says yes. The browser
    // is the one a desk gets: a new profile on a blank page, with nothing sent to it. If the
    // person says no, both end at once.
    void DeskSpareBegin(){
        if(!deskAhead || closing || deskSpare!=null)return;
        string exe=DeskBrowser.Find();
        if(exe==null)return;
        deskSpareExe=exe;
        string folder=deskFolder;
        deskSpare=Task.Run(()=>DeskBrowser.Start(exe,folder,DeskStartSeconds));   // off this thread: the dialog opens first
        DeskLater(deskSpare);
        if(deskSpareWorker==null)deskSpareWorker=Task.Run(()=>DeskLoad());
    }
    void DeskSpareDrop(){
        var ready=deskSpare;deskSpare=null;
        if(ready!=null)ready.ContinueWith(t=>{if(t.Status==TaskStatus.RanToCompletion)t.Result.Close();});
        var loading=deskSpareWorker;deskSpareWorker=null;
        DeskUnload(loading);
    }
    // The browser started ahead, for the desk that is starting now, or null: only one that
    // is up, still running and the browser this start uses.
    async Task<DeskBrowser> DeskSpareTake(){
        var ready=deskSpare;deskSpare=null;
        if(ready==null)return null;
        DeskBrowser b;
        try{b=await ready;}
        catch(Exception){return null;}   // the desk starts its own and says what is wrong
        if(b.Running && deskSpareExe==deskExe)return b;
        b.Close();
        return null;
    }
    // A desk's new picture. Drawn only where somebody can see it: a minimised window keeps
    // its desks working and their latest picture, and draws it when it is back.
    bool DeskSeen(Desk d){
        return d.Page!=null || (d.Picture!=null && deskWindow!=null && deskWindow.WindowState!=WindowState.Minimized);
    }
    void DeskPaint(Desk d,byte[] bytes){
        d.Frame=bytes;
        d.Unseen=!DeskSeen(d);
        if(d.Unseen)return;
        var image=DeskImage(bytes);
        if(image==null)return;
        if(d.Picture!=null)d.Picture.Source=image;
        if(d.Page!=null)d.Page.Source=image;
    }

    // The desk's pictures, and what to do when its browser goes away on its own.
    void DeskWatch(Desk d){
        var link=d.Link;
        link.Frame+=bytes=>{
            if(d.Link!=link)return;
            DeskPaint(d,bytes);
        };
        link.Changed+=delegate{
            if(d.Link!=link)return;
            if(d.AddressBox!=null && !d.AddressBox.IsKeyboardFocused)d.AddressBox.Text=link.Address=="about:blank"?"":link.Address;
            DeskFacts(d);
        };
        link.Closed+=delegate{
            if(d.Link!=link || !d.Active)return;
            // A working desk's client reports the loss itself; a desk the person holds has nobody else to.
            if(d.Worker==null)DeskEnd(d,DeskFailed,DeskRules.ClosedWords);
        };
    }

    // ---- the desk's worker: one task, as App.cs runs the main one
    DeskModelUse DeskUseNow(){
        int v=cfg.Vendor;
        return new DeskModelUse{Vendor=v,Model=RunModel(v),Key=RunKey(v),Checker=DeskCheckerName(),Instructions=cfg.Instructions??"",
            Fields=DeskFeatureFields(new RunPlan{Task="",Scope="Desk",App="",Identity="",Mode=2,Vendor=v})};
    }
    // Who else receives a desk's task and pictures to check its steps, as the start names them:
    // "" when the check is offline or a model on this PC.
    string DeskCheckerName(){
        if(CheckerSpec(cfg)==null)return "";
        int c=VendorIndex(CheckerVendor(cfg));
        return c==VendorOllama || c==VendorLmStudio?"":cfg.Checker=="decisions"?"OpenAI Decisions":Names[c];
    }
    // The model the desks of the last start share. Each desk keeps it as its own, so a later
    // start with other settings changes nothing for a desk that is waiting or is run again.
    DeskModelUse DeskBatchUse(){
        return new DeskModelUse{Vendor=deskVendor,Model=deskModel,Key=deskKey,Fields=deskModelFields,Checker=deskChecker,Instructions=deskInstructions};
    }
    DeskModelUse DeskUseOf(Desk d){return d.Use??DeskBatchUse();}
    Dictionary<string,object> DeskRequest(Desk d,string context){
        var use=DeskUseOf(d);
        var fields=new Dictionary<string,object>{{"vendor",Vendors[use.Vendor]},{"model",use.Model},{"key",use.Key},
            {"task",d.Task},{"context",context},{"instructions",cfg.Instructions},{"desktop",true},{"mode","background"},{"app",""},
            {"identity",""},{"approved",true},{"time_limit",d.Given=d.Left>0?d.Left:deskSeconds},
            {"desk",new Dictionary<string,object>{{"endpoint",d.Browser.Endpoint}}}};
        // Of what the features add to a task's request, a desk takes the model's address,
        // the step check and the usage limit. The rest is about an app or the screen.
        // The model's fields and the custom instructions are the ones taken with the key; only what is left to use is read now.
        fields["instructions"]=use.Instructions;
        foreach(var name in DeskModelNames)
            if(use.Fields.ContainsKey(name))fields[name]=use.Fields[name];
        var now=DeskFeatureFields(new RunPlan{Task=d.Task,Scope="Desk "+d.Number,App="",Identity="",Mode=2,Vendor=use.Vendor});
        if(now.ContainsKey("usage_budget"))fields["usage_budget"]=now["usage_budget"];
        return fields;
    }
    Dictionary<string,object> DeskFeatureFields(RunPlan plan){
        var extra=new Dictionary<string,object>();
        foreach(var fill in requestHooks)fill(plan,extra);
        return extra;
    }
    static bool DeskSend(Desk d,string op,Dictionary<string,object> fields){
        var w=d.Worker;
        if(w==null)return false;
        var msg=new Dictionary<string,object>{{"op",op}};
        if(fields!=null)foreach(var f in fields)msg[f.Key]=f.Value;
        try{
            var bytes=Encoding.UTF8.GetBytes(new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(msg)+"\n");
            w.StandardInput.BaseStream.Write(bytes,0,bytes.Length);w.StandardInput.BaseStream.Flush();
            return true;
        }catch(IOException){return false;}
        catch(InvalidOperationException){return false;}
    }
    // Ask the worker to stop; end it if it is still there 1.5 s later (App.cs StopWorker).
    void DeskStopWorker(Desk d){
        var w=d.Worker;
        if(w==null)return;
        if(closing || !DeskSend(d,"stop",null)){Kill(w);return;}
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(1500)};
        timer.Tick+=delegate{timer.Stop();if(d.Worker==w)Kill(w);};
        timer.Start();
    }
    async Task DeskWork(Desk d,string context){
        d.State=DeskWorking;d.Missed=d.LimitWhy=null;d.Stopping=d.Halted=d.Finished=false;d.Problem=d.StepFault="";d.Run++;d.WorkFrom=d.Clock.Elapsed;d.Sights=0;
        d.Link.AnswersDialogs=false;d.Link.LastDialog=null;
        string request=json.Serialize(DeskRequest(d,context));
        int code=-1;
        workspaceCalls++;UsageMeasure();   // a working desk is time in use (features/Usage.cs)
        try{
            // The worker that loaded while the browser started, if it is still there, else a new one.
            var loading=d.Ahead;d.Ahead=null;
            var loaded=loading==null?null:await loading;
            if(loaded!=null && loaded.Worker.HasExited){loaded.Worker.Dispose();loaded=null;}
            // Stop or Take over came while the worker was being fetched: it never gets the task.
            bool wanted=!d.Stopping && !d.Taken;
            if(!wanted && loaded!=null){Kill(loaded.Worker);loaded.Worker.Dispose();}
            if(wanted)using(var w=d.Worker=loaded!=null?loaded.Worker:Process.Start(WorkerStart(false))){
                DeskShow(d);DesksShow();
                var errors=loaded!=null?loaded.Errors:w.StandardError.ReadToEndAsync();
                var bytes=Encoding.UTF8.GetBytes(request+"\n");
                w.StandardInput.BaseStream.Write(bytes,0,bytes.Length);w.StandardInput.BaseStream.Flush();
                string line;
                while((line=await w.StandardOutput.ReadLineAsync())!=null){
                    Dictionary<string,object> data;
                    try{data=json.Deserialize<Dictionary<string,object>>(line);}catch(ArgumentException){continue;}catch(InvalidOperationException){continue;}
                    if(data!=null)DeskEvent(d,data);
                }
                await errors;w.WaitForExit();code=w.ExitCode;
            }
        }catch(Exception e){
            if(!d.Stopping && !d.Taken && d.Problem=="")d.Problem=e.Message;
        }finally{
            d.Worker=null;workspaceCalls--;UsageMeasure();UsageShow();
        }
        d.ReviewId=d.QuestionId=null;d.CanAddTime=false;
        await DeskEndsAtCheck(d);
        if(d.Taken && d.Link!=null && d.Link.Open && !closing){
            if(d.Check!=null)d.Result=d.Said="";
            // The person has the desk: its browser stays, and the page's own dialogs are answered for them.
            d.State=DeskYours;d.Link.AnswersDialogs=true;
            DeskShow(d);DesksShow();
            return;
        }
        if(d.Stopping || d.Taken)DeskEnd(d,DeskStopped,null);
        else if(d.Halted)DeskEnd(d,DeskStopped,d.Problem!=""?d.Problem:null);
        else if(DeskRules.Ending(d.Finished,code,d.Problem,d.StepFault,d.Outcome)!=null)DeskEnd(d,DeskFailed,DeskRules.Ending(d.Finished,code,d.Problem,d.StepFault,d.Outcome));
        else{
            // The answer is in the table at once. Its source page is read after that, by the desk's
            // own browser, which closes when that is done.
            var link=d.Link;var browser=d.Browser;
            string[] columns=deskCols;
            bool prove=!d.Plan && columns.Length>0 && link!=null && link.Open && browser!=null && !closing;
            if(prove){d.Link=null;d.Browser=null;d.Proving=true;deskProving.Add(browser);link.AnswersDialogs=true;}
            DeskEnd(d,DeskFinished,null);
            if(!prove)return;
            int run=d.Run;
            string proof=null;
            var took=Stopwatch.StartNew();
            try{
                var reading=DeskProve(d.Outcome,columns,link);
                if(await Task.WhenAny(reading,Task.Delay(DeskProof.WaitMs+4000))==reading)proof=await reading;
                else DeskLater(reading);
            }catch(InvalidOperationException){}
            catch(TimeoutException){}
            finally{
                link.Close();browser.Close();deskProving.Remove(browser);
            }
            if(d.Run!=run || d.State!=DeskFinished)return;
            d.Proving=false;d.Proof=proof;d.ProofMs=took.ElapsedMilliseconds;
            DeskShow(d);DesksShow();
        }
    }
    // A finished desk's answer against the page it named as its source, read by the desk's own
    // browser. Nothing is asked of a model, and the browser goes nowhere the desk has not been.
    // Returns what to say, or null when there was nothing to read or to look for.
    static async Task<string> DeskProve(string answer,string[] columns,DeskLink link){
        string rest;
        var cells=DeskSheet.Cells(answer,columns.Concat(new[]{DeskSheet.SourceName}).ToArray(),out rest);
        string source=DeskProof.Link(cells[columns.Length]), page=DeskProof.Address(source);
        if(page=="")return null;
        if(DeskProof.Address(link.Address)!=page && !link.Had(source))return DeskProof.NotOpenedWords;
        var values=cells.Take(columns.Length).ToArray();
        string text=await link.SourceText(source,DeskProof.WaitMs,t=>!(DeskProof.Words(columns,values,t)??"").StartsWith(DeskProof.MissingWords(new string[0]),StringComparison.Ordinal));
        if(text==null)return null;
        // Behind a check there is nothing of the source to compare with.
        if(DeskPerson.Read(await link.ReadApart(DeskPerson.Look)).Kind!=DeskPerson.Kind.None)return null;
        // Off the window's thread: a long page takes a while to look through.
        return await Task.Run(()=>DeskProof.Words(columns,values,text));
    }
    static string DeskWord(Dictionary<string,object> data,string key){
        object v;
        return data.TryGetValue(key,out v)?v as string:null;
    }
    void DeskEvent(Desk d,Dictionary<string,object> data){
        string kind=DeskWord(data,"kind"), text=DeskWord(data,"text")??"";
        if(d.WordMs==0)d.WordMs=d.Clock.ElapsedMilliseconds;
        if(d.Check!=null && kind!="completed" && kind!="usage")return;   // what a task says as it is stopped at a check for a person
        if(kind=="dismiss")DeskUnanswered(d,DeskWord(data,"id"));
        switch(kind){
            case "step": d.Steps++;d.Step=text;d.StepFrom=d.Link==null?null:d.Link.Address;break;
            case "completed": if(d.Done.Count<DeskDoneMost)d.Done.Add(text);d.Opened=DeskPerson.Opens(text)?text:null;break;
            case "summary": d.Result=text;break;
            case "reply": d.Said=text;break;
            case "error":
                // The client held back a step at a check. What follows is that task's end.
                if(DeskPerson.Said(text)){DeskCall(d,false,false,true);break;}
                // The client's last word on a task the brain stopped names no reason; the reason came just before it.
                if(text=="task stopped" && d.Problem!="")break;
                // One step's failure is kept apart: it is the desk's problem only when no answer comes (DeskRules.Ending).
                if(DeskRules.StepFault(text)){if(d.StepFault=="")d.StepFault=text;break;}
                // A step that was not done after its question: nobody answered, or the person declined it.
                // What the task says after that is only its end.
                if(d.Missed!=null){if(text==DeskRules.NotRun)d.Problem=DeskRules.NobodyAnswered(d.Missed,d.ReviewWait);if(d.Problem!="")break;}
                d.Problem=DeskRules.Plain(text);break;
            case "done": d.Finished=true;break;
            case "task_report":
                // The model said it was done and nothing checked that: the row and the table say so.
                object flag;
                d.Unchecked=data.TryGetValue("result_unchecked",out flag) && flag is bool && (bool)flag;
                break;
            case "stopped": d.Halted=true;break;
            case "review": d.ReviewId=DeskWord(data,"id");d.ReviewText=DeskRules.Review(text,DeskWord(data,"destination"));d.ReviewMismatch=ReviewMismatch(data);if(d.ReviewId!=null)DeskAlert();break;
            case "dismiss": if(d.ReviewId!=null && DeskWord(data,"id")==d.ReviewId)DeskReviewed(d);break;
            case "question":
                if(DeskPerson.Said(text)){DeskCall(d,false,false);break;}
                d.QuestionId=DeskWord(data,"id");d.QuestionText=DeskShort(text,600);if(d.QuestionId!=null)DeskAlert();break;
            case "question_end": d.QuestionId=null;break;
            case "time_left":
                string state=DeskWord(data,"state");
                object more;
                d.CanAddTime=(state=="warning" || state=="holding") && data.TryGetValue("can_continue",out more) && more is bool && (bool)more;
                if(state=="ended" && text!="")d.Problem=text;
                break;
            case "usage":
                if(d.LimitWhy!=null){d.LimitWhy=null;DesksShow();}   // it asks again, so the wait is over
                DeskUsage(d,data);break;
            case "key_limit":
                var wait=UsageInt(data,"seconds");
                d.LimitWhy=wait==null?null:text;
                if(wait!=null)d.LimitTo=d.Clock.Elapsed+TimeSpan.FromSeconds(wait.Value);
                // Used up for today, or no credit: a desk that still waits for its turn on this key would start for nothing.
                else foreach(var w in desks.Where(x=>x.State==DeskWaiting && DeskOneKey(DeskUseOf(x),DeskUseOf(d))).ToArray()){w.State=DeskStopped;w.Problem=text;DeskShow(w);}
                break;
            case "usage_limit": d.Problem="Stopped at your usage limit.";break;
            default: return;
        }
        if(kind=="review")DeskAsks(d,text,(int)(UsageInt(data,"seconds")??ReviewSeconds));else if(kind=="question")d.Called=false;
        DeskShow(d);
        // Its row and the line over the table say that it waits, and that it no longer does.
        if(kind=="review" || kind=="dismiss" || kind=="question" || kind=="question_end" || kind=="key_limit")DesksShow();
    }
    static bool DeskOneKey(DeskModelUse a,DeskModelUse b){
        object at,bt;
        a.Fields.TryGetValue("base_url",out at);b.Fields.TryGetValue("base_url",out bt);
        return a.Vendor==b.Vendor && a.Model==b.Model && a.Key==b.Key && Equals(at,bt);
    }
    // A desk's model requests count toward the session's usage and its limit, as every task's do.
    // The request that uses the last of the allowance was allowed: it goes through, and so does its
    // answer. No desk that still waits starts after it, and a desk that starts a request past the
    // limit stops there. (Each worker also refuses, before sending, what its own share does not cover.)
    const string DeskLimitWords="Stopped at your usage limit. Allow more on the home screen, then run it again.";
    void DeskUsage(Desk d,Dictionary<string,object> data){
        string call=DeskWord(data,"call"), phase=DeskWord(data,"phase");
        if(call==null)return;
        call="desk "+d.Number+"."+d.Run+" "+call;
        bool past=phase=="start" && ((usage.RequestLimit>0 && usage.RequestsLeft==0) || (usage.UsdLimit>0m && usage.UsdLeft<=0m));
        if(phase=="start")usage.Start(call,(int)Math.Min(1000,UsageInt(data,"images")??0));
        else if(phase=="end")usage.End(call,UsageInt(data,"input_tokens"),UsageInt(data,"output_tokens"),UsageDecimal(data,"cost_usd"));
        if(data.ContainsKey("checks_uncounted"))usage.ChecksUncounted=true;
        UsageMeasure();
        string reached=usage.Check();
        if(reached==null){UsageShow();return;}
        if(reached=="time")DesksStopAll(DeskLimitWords);
        else{
            foreach(var w in desks.Where(x=>x.State==DeskWaiting).ToArray()){w.State=DeskStopped;w.Problem=DeskLimitWords;DeskShow(w);}
            if(past && d.Active){
                if(d.Problem=="")d.Problem=DeskLimitWords;
                DeskStop(d);
            }
            DesksShow();
        }
        UsagePause(true);
    }
    void DeskDecide(Desk d,bool allow){
        string id=d.ReviewId;
        if(allow && !DeskMayAllow(d))return;
        if(id!=null)DeskReviewed(d);
        if(id!=null && DeskSend(d,"review",new Dictionary<string,object>{{"id",id},{"approve",allow}}) && allow)d.Allowed++;
        DeskShow(d);DesksShow();
    }
    void DeskAnswer(Desk d){
        string id=d.QuestionId, text=d.Reply==null?"":d.Reply.Text.Trim();
        if(id==null || text=="")return;
        string held=DeskPrivate(text);
        if(held!=null){DeskSay(held);return;}   // the answer stays in its box
        if(DeskSend(d,"answer",new Dictionary<string,object>{{"id",id},{"text",text}})){d.QuestionId=null;d.Reply.Clear();}
        DeskShow(d);DesksShow();
    }

    // ---- stopping and ending
    void DeskStop(Desk d){
        if(d.State==DeskWaiting){d.State=DeskStopped;DeskShow(d);DesksShow();return;}
        if(!d.Active)return;
        if(d.Asked && d.Problem=="")d.Problem=DeskPerson.Left(d.Check);
        d.Stopping=true;d.Taken=false;
        DeskShow(d);   // the press shows before the worker has ended
        if(d.Worker!=null)DeskStopWorker(d);
        else if(d.State==DeskYours)DeskEnd(d,DeskStopped,null);
        // A desk that is still starting ends when its browser is up (DeskRun).
    }
    void DesksStopAll(string why){
        foreach(var d in desks.ToArray()){
            if(d.State==DeskWaiting){d.State=DeskStopped;if(why!=null)d.Problem=why;DeskShow(d);}
            else if(d.Active){
                if(why!=null && d.Problem=="")d.Problem=why;
                DeskStop(d);
            }
        }
        DesksShow();
    }
    // The app is closing: nothing waits, every worker and browser ends now.
    void DesksClose(){
        foreach(var d in desks.ToArray()){
            d.Stopping=true;
            var w=d.Worker;
            if(w!=null)Kill(w);
            DeskAheadDrop(d);
            if(d.Link!=null){d.Link.Close();d.Link=null;}
            if(d.Browser!=null){d.Browser.Close();d.Browser=null;}
        }
        foreach(var b in deskProving.ToArray())b.Close();
        deskProving.Clear();
        DeskSpareDrop();
        if(deskWindow!=null)deskWindow.Close();
    }
    void DeskEnd(Desk d,string state,string problem){
        if(d.Check!=null)d.Result=d.Said="";   // whatever was said at a check for a person is no answer
        d.State=state;d.Taken=false;d.Clock.Stop();
        d.ReviewId=d.QuestionId=null;d.CanAddTime=false;d.Check=null;
        if(problem==DeskRules.ClosedWords)problem=DeskRules.BrowserClosed(DeskName(d));   // say which desk and what next
        if(problem!=null)d.Problem=problem;
        if(state!=DeskFinished && !d.Plan)d.Problem=DeskRules.MayRepeat(d.Problem,d.Allowed);
        if(d.Plan)DeskPlanned(d);
        DeskAheadDrop(d);
        var take=d.Takeover;
        if(take!=null){d.Takeover=null;d.Page=null;d.AddressBox=null;d.TakeFacts=null;take.Close();}
        var link=d.Link;d.Link=null;
        if(link!=null)link.Close();
        var browser=d.Browser;d.Browser=null;
        if(browser!=null)browser.Close();
        if(d.Plan)WebSearchPlanned(d);   // a search asked for in one sentence goes on from its plan (features/WebSearch.cs)
        DeskShow(d);
        DesksPump();
        TestLogDesksEnded();   // the run's entry in the test log, once the last desk has ended (features/TestLog.cs)
    }
    void DeskRemove(Desk d){
        if(d.State!=DeskWaiting)return;
        desks.Remove(d);
        if(deskRows!=null && d.Row!=null)deskRows.Children.Remove(d.Row);
        DesksShow();
    }
    // A desk's start named who receives its pages. Run again keeps to that: another model, or a
    // check of its steps by someone the start did not name, is another start.
    string DeskAgainProblem(Desk d){
        var was=DeskUseOf(d);
        if(cfg.Vendor!=was.Vendor)return "This desk started with "+Names[was.Vendor]+". Start it as a new task to use "+Names[cfg.Vendor]+".";
        string checker=DeskCheckerName();
        if(checker!="" && checker!=was.Checker)return "This desk started without "+checker+" checking its steps. Start it as a new task to use that check.";
        return null;
    }
    void DeskAgain(Desk d){
        if(d.State!=DeskStopped && d.State!=DeskFailed)return;
        string problem=DeskReady(d.Task)??DeskAgainProblem(d);
        DeskSay(problem);
        if(problem!=null)return;
        // Run again is checked against Settings as they are now, so it runs with them: an address or
        // a key corrected since the desks started is the one used. The other desks keep theirs.
        d.Use=DeskUseNow();
        d.State=DeskWaiting;d.Missed=null;d.Problem=d.StepFault=d.Step=d.Result=d.Said="";d.Steps=0;d.Frame=null;d.Clock.Reset();
        if(d.Picture!=null)d.Picture.Source=null;
        DeskShow(d);
        DesksPump();
    }
    void DesksClear(){
        if(desks.Any(d=>d.Active || d.State==DeskWaiting))return;
        desks.Clear();deskEditing=false;
        if(deskRows!=null)deskRows.Children.Clear();
        DeskSay(null);
        DesksShow();
    }

    // ---- the results of every desk as one table
    DeskSheet.Table DeskResults(){
        var table=new DeskSheet.Table{Columns=deskCols};
        foreach(var d in desks.Where(x=>x.Ended && !x.Plan))
            table.Rows.Add(DeskSheet.RowFor(String.IsNullOrEmpty(d.Line)?"Desk "+d.Number:d.Line,d.Outcome,d.Problem,
                DeskOutcome(d),d.State==DeskFinished,deskCols));
        return table;
    }
    List<string[]> DeskTable(){return DeskResults().Flat();}
    // Where Jump Master saves what it makes for the person: Documents\Jump Master.
    static string JumpMasterDocuments(){return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),"Jump Master");}
    // The table as a file in the person's documents, under a name that says when and what. Returns its path.
    string DeskSaveFile(bool slides,string folder){
        Directory.CreateDirectory(folder);
        var when=DateTime.Now;
        string path=DeskFiles.NewPath(folder,DeskFiles.FileName(deskTopic,when,slides?".pptx":".xlsx"));
        if(slides)DeskFiles.SavePresentation(path,deskTopic,DeskResults(),when);
        else DeskFiles.SaveWorkbook(path,deskTopic,DeskResults(),when);
        return path;
    }
    // One press from the table to the file open in front of the person. The app that opens it is the
    // PC's own; with none, the file's folder opens with the file selected. The row says where it is.
    void DeskOpen(bool slides){
        if(!desks.Any(d=>d.Ended && !d.Plan))return;
        string path;
        try{
            path=DeskSaveFile(slides,deskOutFolder??JumpMasterDocuments());
        }catch(IOException e){DeskSay((slides?"The presentation":"The spreadsheet")+" was not saved. "+e.Message);return;}
        catch(UnauthorizedAccessException e){DeskSay((slides?"The presentation":"The spreadsheet")+" was not saved. "+e.Message);return;}
        bool opened=testing;   // the self-test writes the file and opens no app
        if(!testing){
            try{using(var shown=Process.Start(new ProcessStartInfo(path){UseShellExecute=true}))opened=true;}
            catch(System.ComponentModel.Win32Exception){}
            catch(InvalidOperationException){}
            if(!opened){
                try{using(var shown=Process.Start(new ProcessStartInfo("explorer.exe","/select,\""+path+"\""){UseShellExecute=false})){}}
                catch(System.ComponentModel.Win32Exception){}
                catch(InvalidOperationException){}
            }
        }
        DeskSay("Saved",opened?path:path+"\n\nNo app on this PC opened it, so its folder is open.");
    }
    void DesksCopy(){
        try{Clipboard.SetText(DeskRules.Tabbed(DeskTable()));DeskSay(null);}
        catch(System.Runtime.InteropServices.ExternalException){DeskSay("The clipboard is in use by another app. Copy the results again.");}
    }

    // ---- take over, and hand back
    void DeskTakeOver(Desk d){
        if(d.State!=DeskWorking || d.Link==null || !d.Link.Open)return;
        d.Taken=true;d.State=DeskPausing;
        DeskStopWorker(d);
        DeskShow(d);
        DeskOpenTakeover(d);
    }
    static int DeskModifiers(){
        var m=Keyboard.Modifiers;
        return ((m&ModifierKeys.Alt)!=0?1:0)|((m&ModifierKeys.Control)!=0?2:0)|((m&ModifierKeys.Windows)!=0?4:0)|((m&ModifierKeys.Shift)!=0?8:0);
    }
    static int DeskButtons(MouseEventArgs e){
        return (e.LeftButton==MouseButtonState.Pressed?1:0)|(e.RightButton==MouseButtonState.Pressed?2:0)|(e.MiddleButton==MouseButtonState.Pressed?4:0);
    }
    static int DeskBit(MouseButton b){return b==MouseButton.Left?1:b==MouseButton.Right?2:b==MouseButton.Middle?4:0;}
    static string DeskButton(MouseButton b){return b==MouseButton.Left?"left":b==MouseButton.Right?"right":b==MouseButton.Middle?"middle":"none";}
    // The desk at full size. The person's clicks and keys in the picture go to the desk's
    // page, and only once the desk's own task has stopped.
    void DeskOpenTakeover(Desk d){
        if(d.Takeover!=null){d.Takeover.Activate();return;}
        if(d.Link==null || !d.Link.Open)return;
        var view=d.Takeover=new Window{Title="Desk "+d.Number,Width=Math.Min(Theme.TakeoverWidth,SystemParameters.WorkArea.Width),
            Height=Math.Min(Theme.TakeoverHeight,SystemParameters.WorkArea.Height),MinWidth=Theme.PageWidth,MinHeight=Theme.DialogWidth,
            WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var bar=new DockPanel();
        var back=Ui.Plain("Back","Go back one page",delegate{DeskBack(d);});back.Margin=Theme.After;
        DockPanel.SetDock(back,Dock.Left);bar.Children.Add(back);
        var close=Ui.Secondary("Close desk","Stop this desk and close its browser",delegate{DeskStop(d);});
        DockPanel.SetDock(close,Dock.Right);bar.Children.Add(close);
        var hand=Ui.Primary("Hand back","Let the desk go on with its task from this page",delegate{DeskHandBack(d);});hand.Margin=Theme.Between;
        DockPanel.SetDock(hand,Dock.Right);bar.Children.Add(hand);
        var go=Ui.Secondary("Open","Open this address in the desk",delegate{DeskGo(d);});go.Margin=Theme.Before;
        DockPanel.SetDock(go,Dock.Right);bar.Children.Add(go);
        d.AddressBox=Ui.TextField("Address or search",2000);
        d.AddressBox.Text=d.Link.Address=="about:blank"?"":d.Link.Address;
        d.AddressBox.KeyDown+=(o,e)=>{if(e.Key==Key.Enter){e.Handled=true;DeskGo(d);}};
        bar.Children.Add(d.AddressBox);
        DeskDock(pane,bar,Theme.NoBorder);
        d.TakeFacts=Ui.FactLine("");
        DeskDock(pane,d.TakeFacts,Theme.NoteGap);

        d.Page=new Image{Stretch=Stretch.Uniform};
        if(d.Frame!=null)d.Page.Source=DeskImage(d.Frame);
        var surface=new Border{Child=d.Page,Focusable=true,Background=Brushes.Transparent,BorderThickness=Theme.Hairline,Margin=Theme.Above};
        Ui.Paint(surface,Border.BorderBrushProperty,Token.Line);
        System.Windows.Automation.AutomationProperties.SetName(surface,"The desk's page");
        pane.Children.Add(surface);
        view.Content=pane;

        var moved=Stopwatch.StartNew();
        int clicks=1;
        // The pointer's place on the page. While a button is held (the pointer is captured) a place
        // outside the picture counts as its edge, so a drag that leaves the picture still ends.
        Func<MouseEventArgs,Point?> at=e=>{
            if(d.State!=DeskYours || d.Link==null || d.Page==null)return null;
            var p=e.GetPosition(d.Page);
            double x,y,w=d.Page.ActualWidth,h=d.Page.ActualHeight;
            if(surface.IsMouseCaptured){p.X=Math.Max(0,Math.Min(w,p.X));p.Y=Math.Max(0,Math.Min(h,p.Y));}
            return DeskRules.PagePoint(p.X,p.Y,w,h,out x,out y)?new Point(x,y):(Point?)null;
        };
        surface.MouseDown+=(o,e)=>{
            surface.Focus();
            var p=at(e);
            if(p==null)return;
            surface.CaptureMouse();
            clicks=e.ClickCount;
            d.Link.Mouse("mousePressed",p.Value.X,p.Value.Y,DeskButton(e.ChangedButton),DeskButtons(e),clicks,DeskModifiers());
            e.Handled=true;
        };
        surface.MouseUp+=(o,e)=>{
            var p=at(e);
            surface.ReleaseMouseCapture();
            if(p==null)return;
            d.Link.Mouse("mouseMoved",p.Value.X,p.Value.Y,"none",DeskButtons(e)|DeskBit(e.ChangedButton),0,DeskModifiers());   // a drag ends where the pointer is
            d.Link.Mouse("mouseReleased",p.Value.X,p.Value.Y,DeskButton(e.ChangedButton),DeskButtons(e),clicks,DeskModifiers());
            e.Handled=true;
        };
        surface.MouseMove+=(o,e)=>{
            if(moved.ElapsedMilliseconds<15)return;
            var p=at(e);
            if(p==null)return;
            moved.Restart();
            d.Link.Mouse("mouseMoved",p.Value.X,p.Value.Y,"none",DeskButtons(e),0,DeskModifiers());
        };
        surface.MouseWheel+=(o,e)=>{
            var p=at(e);
            if(p==null)return;
            d.Link.Wheel(p.Value.X,p.Value.Y,-e.Delta,DeskModifiers());
            e.Handled=true;
        };
        surface.PreviewKeyDown+=(o,e)=>{
            if(d.State!=DeskYours || d.Link==null)return;
            int vk=KeyInterop.VirtualKeyFromKey(e.Key==Key.System?e.SystemKey:e.Key), mods=DeskModifiers();
            string key,code,text;
            if((mods&2)!=0 && (mods&1)==0){
                if(vk==86){
                    string pasted="";
                    try{pasted=Clipboard.ContainsText()?Clipboard.GetText():"";}catch(System.Runtime.InteropServices.ExternalException){}
                    d.Link.Type(pasted);e.Handled=true;return;
                }
                if(vk==67){e.Handled=true;var ignored=DeskCopySelection(d);return;}
                string command=DeskRules.Command(vk);
                if(command!=null){
                    d.Link.Key(true,vk,Char.ToLowerInvariant((char)vk).ToString(),"Key"+(char)vk,null,mods,command);
                    d.Link.Key(false,vk,Char.ToLowerInvariant((char)vk).ToString(),"Key"+(char)vk,null,mods,null);
                    e.Handled=true;return;
                }
            }
            if(vk==37 && mods==1){DeskBack(d);e.Handled=true;return;}
            if(!DeskRules.Key(vk,out key,out code,out text))return;
            d.Link.Key(true,vk,key,code,(mods&3)==0?text:null,mods,null);
            e.Handled=true;
        };
        surface.PreviewKeyUp+=(o,e)=>{
            if(d.State!=DeskYours || d.Link==null)return;
            int vk=KeyInterop.VirtualKeyFromKey(e.Key==Key.System?e.SystemKey:e.Key);
            string key,code,text;
            if(!DeskRules.Key(vk,out key,out code,out text))return;
            d.Link.Key(false,vk,key,code,null,DeskModifiers(),null);
            e.Handled=true;
        };
        surface.PreviewTextInput+=(o,e)=>{
            if(d.State!=DeskYours || d.Link==null)return;
            string typed=new String((e.Text??"").Where(c=>!Char.IsControl(c)).ToArray());
            if(typed.Length>0){d.Link.Type(typed);e.Handled=true;}
        };
        view.Closed+=delegate{
            if(d.Takeover!=view)return;
            d.Takeover=null;d.Page=null;d.AddressBox=null;d.TakeFacts=null;d.CheckSince=DateTime.UtcNow;
            // Back to small pictures. The desk stays paused for the person until they hand it back or close it.
            if(d.Link!=null && d.Link.Open)DeskLater(d.Link.Watch((int)Theme.DeskPictureWidth*2,DeskPictureQuality,3));
        };
        DeskFacts(d);
        DeskLater(d.Link.Watch(DeskRules.ViewWidth,DeskPageQuality,1));
        view.Show();
        surface.Focus();
    }
    static void DeskLater(Task work){
        work.ContinueWith(t=>{var ignored=t.Exception;},TaskContinuationOptions.OnlyOnFaulted);
    }
    void DeskGo(Desk d){
        if(d.State!=DeskYours || d.Link==null || d.AddressBox==null)return;
        string url=DeskRules.Address(d.AddressBox.Text);
        if(url!=null)DeskLater(d.Link.Go(url));
    }
    void DeskBack(Desk d){
        if(d.State==DeskYours && d.Link!=null)DeskLater(d.Link.Read("history.back()"));
    }
    async Task DeskCopySelection(Desk d){
        try{
            string text=await d.Link.Read("String(window.getSelection())");
            if(text.Length>0)Clipboard.SetText(text);
        }catch(InvalidOperationException){}
        catch(TimeoutException){}
        catch(System.Runtime.InteropServices.ExternalException){}
    }
    // Hand the desk back: a new task on the same browser, told that the page may have changed and what already ran.
    void DeskHandBack(Desk d){
        if(d.State!=DeskYours || d.Link==null || !d.Link.Open)return;
        if(d.Check!=null){DeskLater(DeskHandLook(d));return;}   // with the time it had left
        d.Left=deskSeconds;
        DeskResume(d,"");
    }
    // The worker gives its task the same time again, and what is left after a pause counts it.
    void DeskAddTime(Desk d){
        d.CanAddTime=false;
        if(DeskSend(d,"time_continue",null))d.Left+=d.Given;
        DeskShow(d);
    }
    void DeskResume(Desk d,string first){
        d.Taken=false;d.Step="";d.StepFrom=d.Opened=null;   // the person may have left the page those were about
        var take=d.Takeover;
        if(take!=null)take.Close();
        string context=first+"The person took over this desk and may have changed the page. Look at the page as it is now before you act. "+
            "Keep what they changed. Do not repeat steps that already ran. Steps that ran: "+String.Join("; ",d.Done);
        context=context.Substring(0,Math.Min(ContextChars,context.Length));
        var ignored=DeskResumed(d,context);
    }
    async Task DeskResumed(Desk d,string context){
        try{await DeskWork(d,context);}
        catch(Exception e){DeskEnd(d,DeskFailed,e.Message);}
    }

    // ---- self-test
    static void DeskExpect(bool ok,string what){if(!ok)throw new Exception("Desks: "+what);}
    static async Task<bool> DeskUntil(Func<bool> done,int ms){
        var clock=Stopwatch.StartNew();
        while(!done()){
            if(clock.ElapsedMilliseconds>ms)return false;
            await Task.Delay(50);
        }
        return true;
    }
    static async Task<bool> DeskUntilReads(DeskLink link,string expression,string want,int ms){
        var clock=Stopwatch.StartNew();
        while(true){
            try{if(await link.Read(expression)==want)return true;}
            catch(InvalidOperationException){}
            if(clock.ElapsedMilliseconds>ms)return false;
            await Task.Delay(100);
        }
    }
    const string DeskCheckPage="data:text/html,<title>Desk check</title><body style='margin:0;background:%23fff'>"+
        "<button id=b style='position:fixed;left:100px;top:100px;width:200px;height:60px' onclick='n.textContent=+n.textContent+1'>Count</button>"+
        "<input id=f style='position:fixed;left:100px;top:200px;width:300px;height:40px' onkeydown=\"if(event.key=='Enter')e.textContent='entered'\">"+
        "<p id=n style='position:fixed;left:400px;top:100px'>0</p><p id=e style='position:fixed;left:400px;top:200px'>waiting</p>"+
        "<p id=s style='position:fixed;left:0;top:300px'></p><script>s.textContent=innerWidth+'x'+innerHeight</script>";
    // For the self-test's whole-chain run: one server on 127.0.0.1 that is the model service
    // (OpenAI Chat Completions, streamed: one scripted line per request, the last one repeats)
    // and the page the desk visits (a button that reports its click).
    sealed class DeskCheckServer:IDisposable {
        readonly System.Net.Sockets.TcpListener listener=new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback,0);
        readonly List<string> hits=new List<string>();
        string[] plan=new string[0];
        int turn;
        public volatile bool Passed;   // the person has done the check at /gate
        public readonly string Url;
        public DeskCheckServer(){
            listener.Start();
            Url="http://127.0.0.1:"+((System.Net.IPEndPoint)listener.LocalEndpoint).Port;
            Task.Run(delegate{
                try{
                    while(true){
                        var client=listener.AcceptTcpClient();
                        Task.Run(delegate{try{using(client)Serve(client);}catch(IOException){}catch(InvalidOperationException){}});
                    }
                }catch(System.Net.Sockets.SocketException){}
                catch(ObjectDisposedException){}
                catch(InvalidOperationException){}
            });
        }
        public void Plan(params string[] lines){lock(hits){plan=lines.Select(l=>l.Replace("PAGE",Url+"/page").Replace("GATE",Url+"/gate")).ToArray();turn=0;}}
        public int Hits(string path){lock(hits)return hits.Count(h=>h==path);}
        public int Asked {get{lock(hits)return turn;}}
        void Serve(System.Net.Sockets.TcpClient client){
            var stream=client.GetStream();
            stream.ReadTimeout=10000;
            var head=new List<byte>();
            while(head.Count<4 || !(head[head.Count-4]==13 && head[head.Count-3]==10 && head[head.Count-2]==13 && head[head.Count-1]==10)){
                int b=stream.ReadByte();
                if(b<0 || head.Count>65536)return;
                head.Add((byte)b);
            }
            var lines=Encoding.ASCII.GetString(head.ToArray()).Split(new[]{"\r\n"},StringSplitOptions.RemoveEmptyEntries);
            var first=lines[0].Split(' ');
            int length=0;
            foreach(var l in lines.Skip(1))
                if(l.StartsWith("content-length:",StringComparison.OrdinalIgnoreCase))Int32.TryParse(l.Substring(15).Trim(),out length);
            var body=new byte[Math.Min(length,8<<20)];
            for(int got=0;got<body.Length;){
                int n=stream.Read(body,got,body.Length-got);
                if(n<=0)return;
                got+=n;
            }
            string type="text/html", text="", status="200 OK";
            if(first[0]=="POST"){
                string line;
                lock(hits){line=plan.Length==0?"done \"nothing to do\"":plan[Math.Min(turn,plan.Length-1)];turn++;}
                var say=new System.Web.Script.Serialization.JavaScriptSerializer();
                type="text/event-stream";
                text="data: "+say.Serialize(new Dictionary<string,object>{{"choices",new[]{new Dictionary<string,object>{{"delta",new Dictionary<string,object>{{"content",line+"\n"}}},{"finish_reason",null}}}}})+"\n\n"+
                    "data: "+say.Serialize(new Dictionary<string,object>{{"choices",new[]{new Dictionary<string,object>{{"delta",new Dictionary<string,object>()},{"finish_reason","stop"}}}}})+"\n\n"+
                    "data: [DONE]\n\n";
            }else{
                string path=first.Length>1?first[1]:"";
                lock(hits)hits.Add(path);
                if(path=="/pass")Passed=true;
                if(path=="/gate" && !Passed)status="403 Forbidden";
                if(path=="/gate")text=Passed?"<title>Rates</title><p>Example Inn, 54 a night</p>":"<title>Just a moment</title><body style='margin:0'><p>Verify that you are a human.</p>"+
                    "<button style='position:fixed;left:100px;top:100px;width:200px;height:60px' onclick=\"fetch('/pass').then(function(){location.reload()})\">I am here</button>";
                if(path=="/page")text="<title>Desk check</title><body style='margin:0'><button style='position:fixed;left:100px;top:100px;width:200px;height:60px' "+
                    "onclick=\"fetch('/clicked');this.textContent='Counted to 1'\">Count</button>";
            }
            var data=Encoding.UTF8.GetBytes(text);
            const string eol="\r\n";
            var reply=Encoding.ASCII.GetBytes("HTTP/1.1 "+status+eol+"Content-Type: "+type+eol+"Content-Length: "+data.Length+eol+"Connection: close"+eol+eol);
            stream.Write(reply,0,reply.Length);stream.Write(data,0,data.Length);stream.Flush();
        }
        public void Dispose(){listener.Stop();}
    }
    // The whole chain on this PC, with a scripted model: the app starts a desk, the desk's worker
    // binds to the desk's browser, opens a page and clicks, and the result comes back. Then a
    // desk that would never end: take over, click as the person, hand back, stop.
    async Task DeskCheckChain(){
        int vendor=cfg.Vendor;
        string address=cfg.Addresses[VendorCustom], model=cfg.Models[VendorCustom], key=cfg.Keys[VendorCustom];
        var kept=desks.ToArray();
        var cols=deskCols;
        string topic=deskTopic;
        // With the window open, so a plan has boxes to go into and every desk has a row.
        bool opened=deskWindow==null;
        if(opened)OpenDesks();
        var typed=new[]{deskTask.Text,deskLines.Text,deskColumns.Text};
        desks.Clear();deskRows.Children.Clear();
        System.Runtime.ExceptionServices.ExceptionDispatchInfo failure=null;
        using(var server=new DeskCheckServer()){
            try{
                cfg.Vendor=VendorCustom;cfg.Addresses[VendorCustom]=server.Url+"/v1";cfg.Models[VendorCustom]="m";cfg.Keys[VendorCustom]="";
                DeskExpect(DeskReady()==null,"desks are not ready with a model server and a browser: "+DeskReady());
                bool check=cfg.DraftCheck,local=cfg.LocalTasksOnly;
                try{
                    cfg.DraftCheck=cfg.LocalTasksOnly=true;
                    DeskExpect((DeskReady("Find a hotel")??"").StartsWith("Only the offline demo"),"desks pass the limit to local tasks");
                    cfg.LocalTasksOnly=false;
                    DeskExpect((DeskReady("Find a hotel","password: tulip-raven")??"").StartsWith("Possible key or password") && DeskReady("Find a hotel")==null,"desks pass the password check, or are stopped without a password");
                }finally{cfg.DraftCheck=check;cfg.LocalTasksOnly=local;}
                // A planning desk: its answer becomes the task, the list and the facts in the boxes, and starts nothing.
                server.Plan("done \"task: count the presses of the button on this page; columns: presses; items: the first page; the second page\"");
                DesksPlanBegin("Count the presses on two pages",300);
                var planner=desks[0];
                DeskExpect(await DeskUntil(()=>planner.Ended,180000),"the planning desk did not end: "+planner.State+" "+planner.Step);
                DeskExpect(planner.State==DeskFinished && planner.Result.StartsWith("Planned 2 desks reporting ") && planner.Result.IndexOf("presses.",StringComparison.OrdinalIgnoreCase)>0,"the planning desk gave no plan: "+planner.State+" "+planner.Problem+" "+planner.Result);
                DeskExpect(desks.Count==1 && deskTask.Text=="count the presses of the button on this page" && String.Equals(deskColumns.Text,"presses",StringComparison.OrdinalIgnoreCase) &&
                    DeskRules.Lines(deskLines.Text).SequenceEqual(new[]{"the first page","the second page"}) && planner.Text.Text==planner.Result,"a plan did not go into the boxes, or started desks by itself");
                DeskExpect(DeskTable().Count==1,"the planning desk is a row of the results");
                DesksClear();
                // What Start desks makes ready while the person reads what they agree to: a browser and a loaded worker.
                DeskSpareBegin();
                DeskExpect(deskSpare!=null && deskSpareWorker!=null,"nothing was made ready ahead of the start");
                DeskExpect(await DeskUntil(()=>deskSpare.IsCompleted && deskSpareWorker.IsCompleted,120000) && deskSpare.Status==TaskStatus.RanToCompletion &&
                    deskSpareWorker.Result!=null,"the browser or the worker made ready ahead did not start");
                var readied=deskSpare.Result;
                var press=Stopwatch.StartNew();
                var clock=Stopwatch.StartNew();
                server.Plan("open \"PAGE\"","click 200 130","done \"presses: counted to 1; source: PAGE\"");
                DesksBegin("Count once",new string[0],new[]{"presses"},1,300);
                long startMs=press.ElapsedMilliseconds;
                var first=desks[0];
                DeskExpect(first.Row!=null && first.Row.IsVisible && first.Facts.Text.StartsWith(DeskStarting),"a start did not show its desk at once");
                DeskExpect(first.Task.Contains("presses: ") && first.Task.Contains(DeskSheet.SourceName+": the address"),"a desk that reports facts was not told the form of its answer");
                DeskExpect(await DeskUntil(()=>first.Ended,180000),"a desk did not end: "+first.State+", "+first.Steps+" steps, "+first.Step);
                DeskExpect(first.State==DeskFinished,"a desk did not finish: "+first.State+": "+first.Problem);
                DeskExpect(server.Hits("/clicked")==1,"the desk's click did not reach its page: "+server.Hits("/clicked")+" clicks, "+server.Hits("/page")+" page loads, "+first.Steps+" steps, last: "+first.Step);
                DeskExpect(first.Result.Contains("counted to 1"),"the desk's result is not the model's answer: "+first.Result);
                var counted=DeskTable();
                DeskExpect(counted[0].SequenceEqual(new[]{"Item","presses","Source","Notes","Outcome"}) && counted[1][0]=="Desk "+first.Number && counted[1][1]=="counted to 1" &&
                    counted[1][2]==server.Url+"/page","the desk's answer is not read into the table by name: "+String.Join(" | ",counted[1]));
                DeskExpect(first.Unchecked && (first.Proving || first.Proof!=null) && (first.Proof!=null || counted[1][4]==DeskFinished+". "+DeskUncheckedWords),
                    "a result nothing checked yet is not marked as the model's report: "+counted[1][4]);
                DeskExpect(first.Frame!=null && DeskImage(first.Frame)!=null,"the desk left no picture");
                DeskExpect(first.Browser==null && first.Link==null && first.Worker==null,"a finished desk kept its browser");
                DeskExpect(usage.Requests>0,"the desk's model requests were not counted");
                long finished=clock.ElapsedMilliseconds;
                // Its source page is read by its own browser, with no model: what it reported is on the page it named.
                DeskExpect(await DeskUntil(()=>!first.Proving,20000),"reading a finished desk's source did not end");
                DeskExpect(first.Proof==DeskProof.FoundWords(1) && DeskTable()[1][4]==DeskFinished+". "+DeskProof.FoundWords(1),"an answer that is on its source page is not said to be: "+first.Proof+" / "+DeskTable()[1][4]);
                DeskExpect(deskProving.Count==0,"the browser kept to read a source did not close");
                CheckLog("desks: reading the answer's source page took "+first.ProofMs+" ms: "+first.Proof);
                DeskExpect(first.Spared && deskSpare==null && deskSpareWorker==null && first.Ahead==null,"the desk did not take the browser and the worker made ready for it");
                DeskExpect(await Task.Run(()=>readied.WaitForExit(15000)),"the browser made ready ahead outlived its desk");

                // A minimised window keeps the latest picture and draws nothing; back again, it shows it.
                var drawn=first.Picture.Source;
                deskWindow.WindowState=WindowState.Minimized;
                DeskPaint(first,first.Frame);
                DeskExpect(first.Unseen && first.Picture.Source==drawn,"a minimised window still draws its desks' pictures");
                deskWindow.WindowState=WindowState.Normal;
                DeskExpect(await DeskUntil(()=>!first.Unseen,10000) && first.Picture.Source!=drawn,"a window that is back does not show its desks' latest pictures");

                // The same start twice more, once with nothing made ready and once with everything, to say what
                // that is worth on this PC. Both are logged and neither is required to win: the first desk above
                // also pays for everything the window draws for the first time, and a shared runner's times wander.
                deskAhead=false;
                server.Plan("done \"presses: none; source: none\"");
                DesksBegin("Count once",new string[0],new[]{"presses"},1,300);
                var plain=desks[desks.Count-1];
                DeskExpect(await DeskUntil(()=>plain.Ended,180000) && plain.State==DeskFinished && !plain.Spared,"a desk did not finish with nothing made ready for it: "+plain.State+" "+plain.Problem);
                deskAhead=true;
                DeskSpareBegin();
                DeskExpect(await DeskUntil(()=>deskSpare.IsCompleted && deskSpareWorker.IsCompleted,120000) && deskSpare.Status==TaskStatus.RanToCompletion,"a second browser made ready ahead did not start");
                server.Plan("done \"presses: none; source: none\"");
                DesksBegin("Count once",new string[0],new[]{"presses"},1,300);
                var again=desks[desks.Count-1];
                DeskExpect(await DeskUntil(()=>again.Ended,180000) && again.State==DeskFinished && again.Spared,"a second desk did not take what was made ready for it: "+again.State+" "+again.Problem);
                CheckLog("desks: from its start to its browser, and to its worker's first word: made ready ahead "+again.BrowserMs+" ms and "+again.WordMs+
                    " ms; nothing made ready "+plain.BrowserMs+" ms and "+plain.WordMs+" ms; the first desk of the run, made ready, "+first.BrowserMs+" ms and "+first.WordMs+" ms");
                // A start that was made ready and then refused leaves nothing behind.
                DeskSpareBegin();
                var refused=deskSpare;
                DeskExpect(await DeskUntil(()=>refused.IsCompleted,120000) && refused.Status==TaskStatus.RanToCompletion,"a browser made ready ahead did not start");
                DeskSpareDrop();
                DeskExpect(deskSpare==null && deskSpareWorker==null && await Task.Run(()=>refused.Result.WaitForExit(15000)),"a start that was refused left its browser running");

                await DeskCheckPerson(server);

                server.Plan("open \"PAGE\"","wait 2000");
                DesksBegin("Wait there",new string[0],1,300);
                var second=desks[desks.Count-1];
                DeskExpect(desks.Count==1,"a different task did not start a table of its own");
                DeskExpect(deskCols.Length==0 && second.Task=="Wait there","a start with no facts kept the last start's");
                // Waiting is not a step, so the sign that the page is open is the model being asked again.
                DeskExpect(await DeskUntil(()=>second.State==DeskWorking && second.Done.Count>=1 && server.Asked>=2,120000),"the second desk did not get to work: "+second.State+" "+second.Problem);
                press.Restart();
                DeskTakeOver(second);
                long takeMs=press.ElapsedMilliseconds;
                DeskExpect(second.Takeover!=null && second.Takeover.IsVisible && second.Page.Source!=null && second.Facts.Text.StartsWith(DeskPausing),
                    "taking over did not show the desk's page at once");
                DeskExpect(await DeskUntil(()=>second.State==DeskYours,20000),"taking over did not stop the desk's task: "+second.State);
                DeskExpect(second.Takeover!=null && second.Browser!=null && second.Browser.Running && second.Worker==null,"a desk that was taken over lost its browser");
                // The person's click goes to the page through the app's own link, now that no task runs.
                second.Link.Mouse("mousePressed",200,130,"left",1,1,0);second.Link.Mouse("mouseReleased",200,130,"left",0,1,0);
                DeskExpect(await DeskUntil(()=>server.Hits("/clicked")==2,10000),"the person's click did not reach the desk's page");
                int asked=server.Asked, run=second.Run;
                DeskHandBack(second);
                DeskExpect(await DeskUntil(()=>second.State==DeskWorking && second.Run==run+1 && server.Asked>asked,120000),"handing back did not start the desk's task again: "+second.State+" "+second.Problem);
                DeskExpect(second.Takeover==null,"handing back left the desk's page open in its window");
                var browser=second.Browser;
                press.Restart();
                DeskStop(second);
                long stopMs=press.ElapsedMilliseconds;
                // The press shows before the worker has ended, and leaves nothing to press twice.
                DeskExpect(!second.Ended && second.Facts.Text.StartsWith(DeskStoppingWords) && second.Actions.Children.Count==0,"Stop did not show at once: "+second.Facts.Text);
                DeskExpect(await DeskUntil(()=>second.Ended,20000) && second.State==DeskStopped,"Stop did not stop the desk: "+second.State);
                DeskExpect(second.Facts.Text.StartsWith(DeskStopped),"a stopped desk still says it is stopping: "+second.Facts.Text);
                CheckLog("desks: a press showed after "+startMs+" ms (start), "+takeMs+" ms (take over) and "+stopMs+" ms (stop); the budget is "+DeskAnswerMs+" ms");
                DeskExpect(await Task.Run(()=>browser.WaitForExit(15000)),"a stopped desk's browser is still running");
                CheckLog("desks: a scripted task finished on a desk in "+finished+" ms; take over, hand back and Stop passed");
            }catch(Exception e){failure=System.Runtime.ExceptionServices.ExceptionDispatchInfo.Capture(e);}
            // Whatever happened, nothing is left running and the settings are the person's again.
            deskAhead=true;DeskSpareDrop();
            if(deskWindow!=null && deskWindow.WindowState==WindowState.Minimized)deskWindow.WindowState=WindowState.Normal;
            foreach(var d in desks.ToArray())if(d.Active || d.State==DeskWaiting)DeskStop(d);
            await DeskUntil(()=>!desks.Any(d=>d.Active),20000);
            cfg.Vendor=vendor;cfg.Addresses[VendorCustom]=address;cfg.Models[VendorCustom]=model;cfg.Keys[VendorCustom]=key;
            desks.Clear();desks.AddRange(kept);deskCols=cols;deskTopic=topic;
            if(deskWindow!=null){
                deskRows.Children.Clear();
                deskTask.Text=typed[0];deskLines.Text=typed[1];deskColumns.Text=typed[2];
                if(opened)deskWindow.Close();else foreach(var d in desks)deskRows.Children.Add(DeskRow(d));
            }
            DesksShow();
        }
        if(failure!=null)failure.Throw();
    }
    // What a failed check of a desk needs to be understood: whether the page was ever opened, and what the app's own link shows.
    static string DeskTold(Desk d,DeskCheckServer server,DeskLink link){
        return d.State+" "+d.Problem+" "+d.Outcome+", "+server.Asked+" requests, "+server.Hits("/gate")+" gate loads, "+d.Steps+" steps, last: "+d.Step+", fault: "+d.StepFault+
            ", link: "+(link==null?"none":(link.Open?"open":"closed")+(link.HasPage?" at ":" without a page, last at ")+link.Address)+", sights "+d.Sights+(d.Looking?", looking":"");
    }
    // A page that asks for a person: the desk waits, no answer is taken from there, and it goes on by
    // itself once the person has done the check. Or the person opens the page in their own browser.
    async Task DeskCheckPerson(DeskCheckServer server){
        server.Passed=false;
        server.Plan("open \"GATE\"","done \"rate: 99; source: GATE\"");
        DesksBegin("Find the rate",new string[0],new[]{"rate"},1,300);
        var asked=desks[desks.Count-1];
        DeskLink had=null;   // the desk lets go of its link as it ends
        DeskExpect(await DeskUntil(()=>{had=asked.Link??had;return asked.State==DeskYours || asked.Ended;},180000) && asked.State==DeskYours,"a desk at a check for a person did not wait for them: "+DeskTold(asked,server,had));
        deskWindow.UpdateLayout();
        DeskExpect(asked.Check=="127.0.0.1" && asked.CheckUrl==server.Url+"/gate" && asked.Browser!=null && asked.Browser.Running && asked.Worker==null && DeskTable().Count==1,"a desk that waits at a check lost its browser, or reports something from there: "+asked.Check+" "+asked.CheckUrl);
        DeskExpect(DeskStateWords(asked).StartsWith("127.0.0.1 wants to check that you are a person.") && asked.Ask.IsVisible && asked.Ask.Text.Contains("Some sites do not allow automated tools") &&
            asked.Actions.Children.OfType<Button>().Select(b=>(string)b.Content).SequenceEqual(new[]{"Open in my browser","Take over","Hand back","Close desk"}),"a desk at a check does not say so and offer its choices: "+asked.Ask.Text);
        // The window comes to the choices by itself, as they can be below its edge.
        DeskExpect(await DeskUntil(()=>asked.Called,5000),"nobody was taken to a desk at a check");
        await Settle();
        double choices=asked.Actions.TransformToAncestor(deskList).Transform(new Point(0,asked.Actions.ActualHeight)).Y;
        DeskExpect(choices<=deskList.ViewportHeight+1 && choices>0,"the choices of a desk at a check are out of sight: "+choices+" of "+deskList.ViewportHeight);
        Look("desks-check",deskWindow,0,false,new FrameworkElement[]{deskStopAll});
        // Handed back while it still looks like one: the desk says so and stays with the person, and its model gets no turn.
        int before=server.Asked, was=asked.Run;
        DeskHandBack(asked);
        DeskExpect(await DeskUntil(()=>asked.CheckStays || asked.State!=DeskYours,10000) && asked.State==DeskYours && asked.Run==was && server.Asked==before && asked.Worker==null,"a page that still looks like a check was handed to the model: "+asked.State);
        DeskExpect(asked.Ask.Text==DeskPerson.Stays("127.0.0.1",false) && DeskStateWords(asked)==asked.Ask.Text && !DeskGoesOnAlone(asked,new DeskPerson.Page()) &&
            asked.Actions.Children.OfType<Button>().Select(b=>(string)b.Content).SequenceEqual(new[]{"Open in my browser","Finish here","Hand back","Close desk"}),"a page that stays with the person does not say so and offer its two ways: "+asked.Ask.Text);
        asked.CheckStays=false;DeskShow(asked);   // as if it had not been handed back, for the rest of this check
        int left=asked.Left;
        var stood=asked.Clock.Elapsed;
        server.Plan("done \"rate: 54; source: GATE\"");
        DeskOpenTakeover(asked);
        DeskExpect(asked.Takeover!=null && asked.TakeFacts.Text.Contains("goes on by itself") && left>0 && left<300 && asked.Clock.Elapsed==stood,"taking over at a check does not show the page and what to do, or the desk's time runs on: "+left);
        asked.Link.Mouse("mousePressed",200,130,"left",1,1,0);asked.Link.Mouse("mouseReleased",200,130,"left",0,1,0);
        DeskExpect(await DeskUntil(()=>asked.Ended,120000) && asked.State==DeskFinished && asked.Result.Contains("54") && asked.Takeover==null && asked.Left==left && server.Hits("/pass")==1,
            "a desk did not go on by itself after the person's check: "+asked.State+" "+asked.Problem+" "+asked.Outcome+", "+server.Hits("/pass")+" checks done");
        DeskExpect(await DeskUntil(()=>!asked.Proving,20000) && asked.Proof==DeskProof.FoundWords(1),"the page behind the check is not the source that was read: "+asked.Proof);
        // This time the model does nothing, so it is the look at the page that finds the check.
        server.Passed=false;
        server.Plan("open \"GATE\"","wait 2000");
        DesksBegin("Find the rate",new string[0],new[]{"rate"},1,300);
        var own=desks[desks.Count-1];
        had=null;
        DeskExpect(await DeskUntil(()=>{had=own.Link??had;return own.State==DeskYours || own.Ended;},180000) && own.State==DeskYours && own.CheckSeen,"a check was not seen on the page: "+DeskTold(own,server,had));
        var savedLink=openLink;
        string went=null;
        openLink=delegate(string url){went=url;};
        try{DeskOpenOwn(own);}finally{openLink=savedLink;}
        DeskExpect(went==server.Url+"/gate" && own.State==DeskStopped && own.Problem==DeskPerson.Opened("127.0.0.1") && own.Browser==null && own.Outcome=="","the person's own browser did not get the page, or the desk went on beside it: "+went+" "+own.State+" "+own.Problem);
        // A model that acts at the check at once: its press is held back and calls the person. The check
        // then goes by itself, and the desk goes on once with nobody there.
        server.Plan("open \"GATE\"","click 200 130","done \"rate: 54; source: GATE\"");
        DesksBegin("Find the rate",new string[0],new[]{"rate"},1,300);
        var quick=desks[desks.Count-1];
        DeskExpect(await DeskUntil(()=>(quick.State==DeskYours && quick.CheckSeen) || quick.Ended,180000) && quick.State==DeskYours && server.Hits("/pass")==1 && !server.Passed,
            "a model's press reached a check, or did not call the person: "+quick.State+" "+quick.Problem+", "+server.Hits("/pass")+" checks done");
        server.Plan("done \"rate: 54; source: GATE\"");
        server.Passed=true;
        await quick.Link.Go(server.Url+"/gate");
        DeskExpect(await DeskUntil(()=>quick.Ended,120000) && quick.State==DeskFinished && quick.Result.Contains("54") && quick.Alone.Contains("127.0.0.1"),"a desk did not go on once a check had gone by itself: "+quick.State+" "+quick.Problem+" "+quick.Outcome);
        DeskExpect(quick.Step=="" && quick.Opened==null,"a step from before the check is still taken for what the desk did last: "+quick.Step+" "+quick.Opened);
        // An address the model opens at the check does not run, and the person's browser gets the page the desk had opened.
        // Left with the person and then closed, the desk's row says that nothing was read there.
        server.Passed=false;
        int passes=server.Hits("/pass");
        server.Plan("open \"GATE\"","open \""+server.Url+"/pass\"","done \"rate: 99; source: GATE\"");
        DesksBegin("Find the rate",new string[0],new[]{"rate"},1,300);
        var past=desks[desks.Count-1];
        DeskExpect(await DeskUntil(()=>past.State==DeskYours || past.Ended,180000) && past.State==DeskYours && past.CheckUrl==server.Url+"/gate" && server.Hits("/pass")==passes,"a model left a check for another page: "+past.CheckUrl+", "+DeskTold(past,server,past.Link));
        // The same where the app sees the check before the client says that it held the step back.
        past.State=DeskWorking;past.Taken=false;past.Check=null;
        DeskEvent(past,new Dictionary<string,object>{{"kind","step"},{"text","open \""+server.Url+"/pass\""}});
        DeskCall(past,true,false);past.State=DeskYours;
        DeskExpect(past.CheckUrl==server.Url+"/gate","an address held back at a check became the person's page: "+past.CheckUrl);
        DeskEvent(past,new Dictionary<string,object>{{"kind","completed"},{"text","click 10 10"}});
        DeskExpect(past.Opened==null,"a page from before a click is taken for the one the check stands on: "+past.Opened);
        DeskStop(past);
        DeskExpect(past.State==DeskStopped && past.Problem==DeskPerson.Left("127.0.0.1") && past.Outcome=="","a desk closed at a check does not say what was not read: "+past.State+" "+past.Problem);
        // A page that cannot be read at the end: the answer may come from a check, so there is none.
        var unread=new Desk{Number=98,Task="t",Finished=true,Result="rate: 99",Said="rate: 99"};
        DeskUnread(unread);
        DeskExpect(unread.Outcome=="" && DeskRules.Ending(unread.Finished,0,unread.Problem,unread.StepFault,unread.Outcome)==DeskPerson.Unread,"an answer from a page nobody could read is taken: "+unread.Outcome+" "+unread.Problem);
        // Nobody comes: the desk ends and says so, with nothing in its place.
        var alone=new Desk{Number=99,Task="t",State=DeskYours,Check="shop.example",Result="rate: 99",CheckSince=DateTime.UtcNow.AddSeconds(-DeskPerson.WaitSeconds-1)};
        DeskExpect(DeskGoesOnAlone(alone,new DeskPerson.Page()) && !DeskGoesOnAlone(alone,new DeskPerson.Page()),"a check that comes and goes by itself has a desk go on again and again");
        desks.Add(alone);
        DesksLook();
        DeskExpect(alone.State==DeskFailed && alone.Problem==DeskPerson.NobodyCame("shop.example",false) && alone.Outcome=="","a desk nobody came to did not end honestly: "+alone.State+" "+alone.Problem);
        desks.Remove(alone);DesksShow();
        CheckLog("desks: a check for a person was waited for, passed by hand and left to the person's own browser");
    }
    // What More offers under these words, or null. The menu is built, not opened: a popup needs the foreground.
    MenuItem DeskMoreItem(string words){return DeskMoreMenu().Items.OfType<MenuItem>().FirstOrDefault(i=>(string)i.Header==words);}
    async Task Check_Desks(){
        // The rules.
        DeskExpect(DeskRules.Lines(" Acme \r\n\r\nGlobex\n").SequenceEqual(new[]{"Acme","Globex"}),"lines are not read one per desk");
        DeskExpect(DeskRules.TaskFor(" Find the price ","Acme")=="Find the price\n\nDo this for: Acme" && DeskRules.TaskFor("Find it","")=="Find it","a desk's task is not the task and its line");
        DeskExpect(DeskRules.Problem("",new string[0])!=null && DeskRules.Problem("Find it",new string[0])==null &&
            DeskRules.Problem("Find it",Enumerable.Repeat("x",DeskRules.MostLines+1).ToArray())!=null,"the start is not checked");
        DeskExpect(DeskRules.Endpoint("9222\n/devtools/browser/0a1b-2c3d\n")=="ws://127.0.0.1:9222/devtools/browser/0a1b-2c3d","the browser's address is not read from its port file");
        foreach(var bad in new[]{"","9222","0\n/devtools/browser/a","70000\n/devtools/browser/a","9222\n/devtools/page/a","9222\n/devtools/browser/a/b","9222\n@evil.example/devtools/browser/a"})
            DeskExpect(DeskRules.Endpoint(bad)==null,"a port file that is not a browser's was accepted: "+bad);
        foreach(var bad in new[]{"ws://localhost:9222/devtools/browser/a","ws://127.0.0.1:9222/devtools/browser/a\n","wss://127.0.0.1:9222/devtools/browser/a","ws://127.0.0.1:9222/devtools/browser/a?x"})
            DeskExpect(!DeskRules.EndpointOk(bad),"an address that is not a browser on this PC was accepted: "+bad);
        DeskExpect(DeskRules.Address("example.com/a")=="https://example.com/a" && DeskRules.Address("http://example.com")=="http://example.com/" &&
            DeskRules.Address("price of tea")=="https://duckduckgo.com/?q=price%20of%20tea" && DeskRules.Address("file:///c:/x").StartsWith("https://duckduckgo.com/?q=") &&
            DeskRules.Address(" ")==null,"a typed address is not read as a web address or a search");
        string key,code,text;
        DeskExpect(DeskRules.Key(13,out key,out code,out text) && key=="Enter" && text=="\r" && DeskRules.Key(37,out key,out code,out text) && key=="ArrowLeft" && text==null &&
            !DeskRules.Key(65,out key,out code,out text),"keys are not named for the page");
        double px,py;
        DeskExpect(DeskRules.PagePoint(320,200,640,400,out px,out py) && px==640 && py==400 && !DeskRules.PagePoint(700,10,640,400,out px,out py),"a point in the picture is not the same point on the page");
        DeskExpect(DeskRules.Clock(75.9)=="1:15","the time is not minutes and seconds");
        var table=new List<string[]>{new[]{"Desk","Result"},new[]{"1","=SUM(1,2)"},new[]{"2","said \"hi\"\nthen left"}};
        DeskExpect(DeskRules.Csv(table)=="\"Desk\",\"Result\"\r\n\"1\",\"'=SUM(1,2)\"\r\n\"2\",\"said \"\"hi\"\"\nthen left\"\r\n","the results are not a safe CSV table");
        DeskExpect(DeskRules.Tabbed(table)=="Desk\tResult\r\n1\t'=SUM(1,2)\r\n2\tsaid \"hi\" then left","the results do not paste as a table");
        DeskExpect(DeskRules.ProfileName(Guid.NewGuid().ToString("N")) && !DeskRules.ProfileName("..") && !DeskRules.ProfileName("Default"),"a profile folder is not told from any other folder");
        DeskExpect(!DeskBrowser.Remove(Path.Combine(Path.GetTempPath(),"not-a-desk")),"a folder that is not a desk's profile would be deleted");

        // A desk's request: bound to its browser, in Background, with nothing of an app or the screen.
        int savedVendor=cfg.Vendor;
        var probe=new Desk{Number=7,Task="Find it",Browser=new DeskBrowser{Endpoint="ws://127.0.0.1:9222/devtools/browser/abc"}};
        deskVendor=3;deskModel="m";deskKey="k";deskSeconds=600;
        var fields=DeskRequest(probe,"");
        DeskExpect((string)fields["mode"]=="background" && (string)fields["app"]=="" && (string)fields["identity"]=="" && (int)fields["time_limit"]==600 &&
            (string)((Dictionary<string,object>)fields["desk"])["endpoint"]==probe.Browser.Endpoint,"a desk's request is not bound to its browser");
        foreach(var never in new[]{"display","exclude_apps","open_allowed","marks","pace","live","screenshot","routine","handoff","guide_act","app_notes","video_search","avoid_toolbar"})
            DeskExpect(!fields.ContainsKey(never),"a desk's request carries "+never);
        deskVendor=savedVendor;

        // A desk that waits its turn sends the key and the address its batch started with,
        // whatever is saved in Settings meanwhile: a new address never gets the key of the old one.
        string savedAddress=cfg.Addresses[VendorCustom], savedKey=cfg.Keys[VendorCustom], savedKeyAddress=cfg.KeyAddresses[VendorCustom], savedExe=deskExe;
        int savedLimit=deskLimit, savedSeconds=deskSeconds;
        bool savedEditing=deskEditing;
        cfg.Vendor=VendorCustom;
        cfg.Addresses[VendorCustom]=cfg.KeyAddresses[VendorCustom]="https://one.example/v1";cfg.Keys[VendorCustom]="key-one";
        DesksReadyToRun(1,600);
        cfg.Addresses[VendorCustom]=cfg.KeyAddresses[VendorCustom]="https://two.example/v1";cfg.Keys[VendorCustom]="key-two";
        var queued=DeskRequest(probe,"");
        DeskExpect((string)queued["key"]=="key-one" && (string)queued["base_url"]=="https://one.example/v1" && (string)queued["key_for"]=="https://one.example/v1",
            "a desk that waited sends the old key to a server address saved since: "+queued["key"]+" to "+(queued.ContainsKey("base_url")?queued["base_url"]:"no address"));
        // A desk run again takes what Settings hold then, and only that desk does.
        var again=new Desk{Number=8,Task="Find it",Browser=probe.Browser,Use=DeskBatchUse()};
        DeskExpect(DeskAgainProblem(again)==null,"a desk cannot be run again with the model it started with");
        again.Use=DeskUseNow();
        var retried=DeskRequest(again,"");
        queued=DeskRequest(probe,"");
        DeskExpect((string)retried["key"]=="key-two" && (string)retried["base_url"]=="https://two.example/v1" && (string)retried["key_for"]=="https://two.example/v1",
            "a desk run again goes to the address its batch started with: "+(retried.ContainsKey("base_url")?retried["base_url"]:"no address"));
        DeskExpect((string)queued["key"]=="key-one" && (string)queued["base_url"]=="https://one.example/v1","running one desk again changed where the others send");
        // Who receives a desk's pages is the desk's own, from its start: desks started later with
        // another model change neither where a waiting desk sends nor whether an older one can run again.
        string savedChecker=cfg.Checker, savedDeskChecker=deskChecker;
        cfg.Checker="";
        var older=new Desk{Number=9,Task="Find it",Browser=probe.Browser,Use=DeskUseNow()};
        cfg.Vendor=3;
        DeskExpect((DeskAgainProblem(older)??"").Contains("Start it as a new task"),"a desk can be run again with a model its start never named");
        DesksReadyToRun(1,600);
        DeskExpect((string)DeskRequest(older,"")["key"]=="key-two" && (string)DeskRequest(older,"")["vendor"]==Vendors[VendorCustom],"desks started later changed where an older desk sends");
        cfg.Vendor=VendorCustom;
        DeskExpect(DeskAgainProblem(older)==null,"desks started later with another model stop an older desk from running again with its own");
        cfg.Checker="decisions";
        DeskExpect((DeskAgainProblem(older)??"").Contains("OpenAI Decisions"),"a desk run again sends its pages to a checker its start never named");
        older.Use=DeskUseNow();
        DeskExpect(DeskAgainProblem(older)==null,"a desk started with a checker cannot be run again with it");
        cfg.Checker="";
        DeskExpect(DeskAgainProblem(older)==null,"a desk cannot be run again with fewer receivers than it started with");
        cfg.Checker=savedChecker;
        DesksReadyToRun(1,600);
        var fresh=DeskRequest(probe,"");
        DeskExpect((string)fresh["key"]=="key-two" && (string)fresh["base_url"]=="https://two.example/v1","desks started after a change in Settings do not use it");
        cfg.Vendor=savedVendor;cfg.Addresses[VendorCustom]=savedAddress;cfg.Keys[VendorCustom]=savedKey;cfg.KeyAddresses[VendorCustom]=savedKeyAddress;
        deskVendor=savedVendor;deskExe=savedExe;deskLimit=savedLimit;deskSeconds=savedSeconds;deskEditing=savedEditing;
        deskModelFields=new Dictionary<string,object>();deskChecker=savedDeskChecker;

        // The usage limit, shared by the desks: the request that uses the last of it goes through with
        // its answer, a desk still waiting never starts, and a request past the limit stops its desk.
        int savedRequests=cfg.UsageRequests, savedMinutes=cfg.UsageMinutes; decimal savedUsd=cfg.UsageUsd;
        var held=desks.ToArray();
        string statusWas=Status.Text;
        try{
            cfg.UsageRequests=2;cfg.UsageMinutes=0;cfg.UsageUsd=0m;UsageReset();
            desks.Clear();
            Desk one=new Desk{Number=1,State=DeskWorking}, two=new Desk{Number=2,State=DeskWorking}, third=new Desk{Number=3};
            desks.Add(one);desks.Add(two);desks.Add(third);
            Func<string,string,Dictionary<string,object>> said=(id,phase)=>new Dictionary<string,object>{{"call",id},{"phase",phase}};
            DeskUsage(one,said("a","start"));
            DeskExpect(usage.Paused==null && !one.Stopping && third.State==DeskWaiting,"a desk stopped with a request still left");
            DeskUsage(two,said("b","start"));
            DeskExpect(!one.Stopping && !two.Stopping,"the last allowed request was cut off as it started");
            DeskExpect(third.State==DeskStopped && third.Problem==DeskLimitWords,"a desk still waiting would start past the usage limit");
            DeskUsage(two,said("b","end"));DeskUsage(one,said("a","end"));
            DeskExpect(!one.Stopping && !two.Stopping,"a desk was stopped before the answer it was allowed could be used");
            DeskUsage(one,said("c","start"));
            DeskExpect(one.Stopping && one.Problem==DeskLimitWords && !two.Stopping,"a request past the usage limit did not stop its desk, or stopped another");
            DeskExpect(usage.Paused=="requests","the session is not paused at its usage limit");
        }finally{
            desks.Clear();desks.AddRange(held);
            cfg.UsageRequests=savedRequests;cfg.UsageMinutes=savedMinutes;cfg.UsageUsd=savedUsd;UsageReset();DesksShow();
            Status.Text=statusWas;
        }

        // A real browser, when this PC has one. The Windows runner must (FREEFALL_DESK_E2E).
        byte[] picture=null;
        string exe=DeskBrowser.Find();
        bool must=Environment.GetEnvironmentVariable("FREEFALL_DESK_E2E")=="1";
        if(exe==null){
            DeskExpect(!must,"no Microsoft Edge or Chrome was found");
            CheckLog("desks: no browser on this PC, so the browser was not checked");
        }else{
            string folder=Path.Combine(Path.GetTempPath(),"jump-master-desk-check");
            var clock=Stopwatch.StartNew();
            var browser=await DeskBrowser.Start(exe,folder,DeskStartSeconds);
            DeskLink link=null;
            try{
                long ready=clock.ElapsedMilliseconds;
                string profile=browser.Profile;
                link=await DeskLink.Connect(browser.Endpoint);
                int frames=0;
                link.Frame+=bytes=>{frames++;picture=bytes;};
                await link.Watch((int)Theme.DeskPictureWidth*2,DeskPictureQuality,1);
                await link.Go(DeskCheckPage);
                DeskExpect(await DeskUntilReads(link,"document.title","Desk check",15000),"the browser did not open a page");
                DeskExpect(await link.Read("s.textContent")==DeskRules.ViewWidth+"x"+DeskRules.ViewHeight,"the page is not "+DeskRules.ViewWidth+" by "+DeskRules.ViewHeight+": "+await link.Read("s.textContent"));
                // The person's click and keys, as a takeover sends them.
                link.Mouse("mousePressed",200,130,"left",1,1,0);link.Mouse("mouseReleased",200,130,"left",0,1,0);
                DeskExpect(await DeskUntilReads(link,"n.textContent","1",5000),"a click in the picture did not reach the page");
                link.Mouse("mousePressed",150,220,"left",1,1,0);link.Mouse("mouseReleased",150,220,"left",0,1,0);
                link.Type("Ada");
                DeskExpect(await DeskUntilReads(link,"f.value","Ada",5000),"typed text did not reach the page");
                link.Key(true,13,"Enter","Enter","\r",0,null);link.Key(false,13,"Enter","Enter",null,0,null);
                DeskExpect(await DeskUntilReads(link,"e.textContent","entered",5000),"a key did not reach the page");
                link.Key(true,65,"a","KeyA",null,2,"selectAll");link.Key(false,65,"a","KeyA",null,2,null);
                DeskExpect(await DeskUntilReads(link,"String(f.selectionEnd-f.selectionStart)","3",5000),"select all did not reach the page");
                // The live picture: frames arrive as the page changes, and one can be asked for.
                bool streamed=await DeskUntil(()=>frames>0,5000);
                var still=await link.Picture(0.375,DeskPictureQuality);
                DeskExpect(still.Length>100 && still[0]==0xFF && still[1]==0xD8,"the desk gave no picture");
                if(picture==null)picture=still;
                DeskExpect(DeskImage(picture)!=null,"the desk's picture is not an image");
                // A page that asks a question is answered no while the person has the desk.
                link.AnswersDialogs=true;
                DeskLater(link.Read("n.textContent=confirm('Leave?')?'yes':'no'"));
                DeskExpect(await DeskUntilReads(link,"n.textContent","no",8000) && link.LastDialog=="Leave?","a page's question was not answered no");
                // A new tab: the link follows it, as the worker's client does.
                await link.Call("Target.createTarget",DeskLink.Args("url","data:text/html,<title>Second tab</title>"),false);
                DeskExpect(await DeskUntilReads(link,"document.title","Second tab",8000),"the link did not follow a new tab");
                CheckLog("desks: "+Path.GetFileName(exe)+" ready in "+ready+" ms, "+(streamed?frames+" stream pictures":"no stream picture, one asked for")+", held by Windows: "+(browser.Held?"yes":"no"));
                link.Close();link=null;
                // Closing ends the browser and deletes its profile.
                browser.Close();
                DeskExpect(await DeskUntil(()=>!Directory.Exists(profile),15000),"a closed desk's profile was not deleted");
            }finally{
                if(link!=null)link.Close();
                browser.Close();
            }
            // Jump Master going away for any reason takes its browsers with it.
            var orphan=await DeskBrowser.Start(exe,folder,DeskStartSeconds);
            try{
                if(orphan.Held){
                    orphan.Abandon();
                    DeskExpect(await Task.Run(()=>orphan.WaitForExit(15000)),"a desk's browser outlives Jump Master");
                }else DeskExpect(!must,"Windows did not hold the desk's browser for Jump Master");
            }finally{orphan.Close();}
        }

        if(exe!=null && must){
            DeskExpect(File.Exists(Path.Combine(Root,"runtime","python.exe")),"the runtime is missing, so a desk's task cannot be checked");
            await DeskCheckChain();
        }

        // The home screen offers desks once a model is chosen, and never on the first screen, which is for the key.
        ShowHome();
        DeskExpect((deskButton.Visibility==Visibility.Visible)==!OfflineStart,"the home screen offers desks before a model is chosen, or does not offer them after");

        // The window: nothing running, then desks in every state.
        var kept=desks.ToArray();
        desks.Clear();
        OpenDesks();
        try{
            deskWindow.UpdateLayout();
            Look("desks",deskWindow,0,true);
            // The form asks the question, the list and what to report; how many at once and for how
            // long are decided and wait, closed, under More options. Its words stay within the budget.
            int formWords=Words(deskWindow);
            DeskExpect(deskTask.IsVisible && deskLines.IsVisible && deskColumns.IsVisible && deskOptions.IsVisible && !deskOptions.IsExpanded &&
                !deskCount.IsVisible && !deskMinutes.IsVisible && formWords<=DeskFormWords,
                "the form for desks shows "+formWords+" words (budget "+DeskFormWords+"), or shows its choices of desks at once and time");
            // Over Start desks, the total from the boxes as they are; the subtitle keeps only the privacy facts and a chosen model.
            Func<string> total=()=>DeskRules.Total(DeskRules.Lines(deskLines.Text).Length,deskCount.SelectedIndex+1,DeskRules.Minutes[Math.Max(0,deskMinutes.SelectedIndex)]);
            DeskExpect(deskTotal.IsVisible && deskTotal.Text==total() && !deskFacts.Text.Contains("No model") && deskFacts.Text.Contains("It never sees your screen"),
                "the total over the start button says \""+deskTotal.Text+"\", want \""+total()+"\"; the subtitle says "+deskFacts.Text);
            // A first task nobody has to write: an example fills the boxes and starts nothing.
            var offered=deskExamples.Select(e=>FindAll<Button>(deskTry).FirstOrDefault(b=>(string)b.Content==e.Name)).ToList();
            DeskExpect(deskTry.IsVisible && offered.All(b=>b!=null && b.IsVisible) &&
                !deskSave.IsVisible && !deskMore.IsVisible && DeskMoreItem("Open presentation")==null && DeskMoreItem("New task")==null,"the empty window does not offer its examples, or offers results it does not have");
            // Nothing a first run needs is under the fold, whatever the screen: the examples and Start are in view as the window opens.
            double floor=((FrameworkElement)deskWindow.Content).ActualHeight;
            DeskExpect(offered.Concat(new[]{deskStart}).All(b=>b.TransformToAncestor((Visual)deskWindow.Content).Transform(new Point(0,b.ActualHeight)).Y<=floor),
                "an example or the start button is out of view until the window is scrolled or made taller");
            // In the shortest window there is, the boxes scroll and the buttons under them are still in view.
            double tall=deskWindow.Height;
            deskWindow.Height=deskWindow.MinHeight;
            deskWindow.UpdateLayout();deskWindow.UpdateLayout();
            floor=((FrameworkElement)deskWindow.Content).ActualHeight;
            DeskExpect(offered.Concat(new[]{deskStart,deskPlan}).All(b=>b.TransformToAncestor((Visual)deskWindow.Content).Transform(new Point(0,b.ActualHeight)).Y<=floor),
                "in a short window the start button is cut off under the boxes");
            DeskExpect(deskFormScroll.ScrollableHeight>0 && deskFormScroll.ViewportHeight>=Theme.TaskMax,
                "in a short window the boxes do not scroll, or too little of them shows: "+deskFormScroll.ViewportHeight+" of "+deskFormScroll.ExtentHeight);
            string shortLog=deskFormScroll.ViewportHeight+" of "+deskFormScroll.ExtentHeight;
            Look("desks-short",deskWindow,0,true);
            deskWindow.Height=tall;
            deskWindow.UpdateLayout();deskWindow.UpdateLayout();
            CheckLog("desks: in a window "+deskWindow.MinHeight+" high the boxes show "+shortLog+" and scroll; at "+Math.Round(tall)+" high "+(deskFormScroll.ScrollableHeight>0?"they scroll by "+Math.Round(deskFormScroll.ScrollableHeight):"they show whole"));
            offered[0].RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            DeskExpect(deskTask.Text==deskExamples[0].Task && DeskRules.Lines(deskLines.Text).SequenceEqual(deskExamples[0].Lines) &&
                deskColumns.Text==deskExamples[0].Columns && deskCount.SelectedIndex==2 && DeskRules.Minutes[deskMinutes.SelectedIndex]==DeskSheet.ExampleMinutes &&
                desks.Count==0 && DeskRules.Problem(deskTask.Text,DeskRules.Lines(deskLines.Text))==null,"an example did not fill the boxes, or started desks by itself");
            DeskExpect(deskTotal.Text==DeskRules.Total(deskExamples[0].Lines.Length,deskCount.SelectedIndex+1,DeskSheet.ExampleMinutes),
                "the total over the start button did not follow the example: "+deskTotal.Text);
            deskWindow.UpdateLayout();
            // The line about updates shows whole: no scroller of its own, and inside the window.
            floor=((FrameworkElement)deskWindow.Content).ActualHeight;
            // It does not use the boxes over it, so it names what it does use. The one for results is Create update.
            DeskExpect(deskImport.IsVisible && (string)deskImport.Content=="Create update from a file or notes" && !deskUpdate.IsVisible,"the update button under the boxes does not name what it starts from");
            double noteEnd=deskEmpty.TransformToAncestor((Visual)deskWindow.Content).Transform(new Point(0,deskEmpty.ActualHeight)).Y;
            DeskExpect(deskEmpty.IsVisible && !deskList.IsVisible && noteEnd<=floor+0.5,"the line about updates is cut off: it ends at "+noteEnd+" of "+floor);
            Look("desks-example",deskWindow,0,true);
            deskTask.Text="Find the price of the cheapest paid plan";deskLines.Text="Acme\nGlobex\nInitech";deskColumns.Text="Price, free plan";
            deskCols=DeskSheet.Columns(deskColumns.Text);deskTopic=deskTask.Text;
            deskVendor=3;deskLimit=2;
            var working=new Desk{Number=1,Line="Acme",Task="t",State=DeskWorking,Step="click 412 318",Steps=6,Frame=picture,ReviewId="r",ReviewText="Press the button that sends the contact form"};
            var yours=new Desk{Number=2,Line="Globex",Task="t",State=DeskYours,Steps=3,Frame=picture};
            var done=new Desk{Number=3,Line="Initech",Task="t",State=DeskFinished,Steps=9,Frame=picture,Result="Price: 12 USD a month; Free plan: yes, for 3 users; Source: https://initech.example/pricing"};
            var failed=new Desk{Number=4,Line="Hooli",Task="t",State=DeskFailed,Problem=DeskRules.BrowserClosed("Hooli")};
            var waiting=new Desk{Number=5,Line="Umbrella",Task="t"};
            foreach(var d in new[]{working,yours,done,failed,waiting}){desks.Add(d);deskRows.Children.Add(DeskRow(d));}
            DesksShow();
            deskWindow.UpdateLayout();
            // Acme asks first: its row, its tile and the line over the table say so, and the window goes to its question.
            DeskExpect(!DeskInView(working),"the choices of a desk that asks first are in view by themselves, so this checks nothing");
            DesksCall();await Settle();
            DeskExpect(DeskInView(working) && working.Called && working.Ask.TranslatePoint(new Point(0,0),deskList).Y>=0,"the question of a desk that asks first is out of sight");
            DeskExpect(deskDoing.Text=="Acme waits for your OK." && working.Facts.Text.StartsWith("Waits for your OK"),"a desk that asks first does not say so: "+deskDoing.Text+" "+working.Facts.Text);
            // The window has just moved: a press meant for what stood there before allows nothing, and the button shows that.
            DeskDecide(working,true);
            DeskExpect(working.ReviewId=="r" && !working.Allow.IsEnabled && working.Actions.Children.OfType<Button>().Skip(1).All(b=>b.IsEnabled),"a press right after the window moved allowed a step, or the buttons that decline and stop wait too");
            DeskExpect(await DeskUntil(()=>working.Allow.IsEnabled,5000) && DeskMayAllow(working),"Allow once stays off");
            // It moves again when the table over it grows.
            deskGrid.Margin=Theme.WindowPad;await Settle();
            DeskExpect(!working.Allow.IsEnabled,"Allow once stays on when it moves under the pointer");
            deskGrid.ClearValue(FrameworkElement.MarginProperty);DeskBring(working);
            DeskExpect(await DeskUntil(()=>working.Allow.IsEnabled,5000),"Allow once stays off after it moved");
            Look("desks-working",deskWindow,0,false,new FrameworkElement[]{deskStopAll});
            DeskExpect(deskStart.Visibility!=Visibility.Visible && deskStopAll.IsVisible && deskHome.Visibility==Visibility.Visible,"working desks do not show Stop all desks and the line on the home screen");
            DeskExpect(working.Actions.Children.OfType<Button>().Select(b=>(string)b.Content).SequenceEqual(new[]{"Allow once","Decline","Take over","Stop"}),"a working desk that asks first does not offer its four buttons");
            DeskExpect(yours.Actions.Children.OfType<Button>().Select(b=>(string)b.Content).SequenceEqual(new[]{"Show page","Hand back","Close desk"}),"a desk the person holds does not offer its three buttons");
            DeskExpect(working.Text.Text=="Clicked","a working desk shows its step as "+working.Text.Text+", not in words");
            DeskExpect(done.Text.Text.StartsWith("Price: 12 USD") && failed.Text.Text=="Hooli's browser closed. Run it again.","an ended desk does not show its result or its problem");
            var rows=DeskTable();
            DeskExpect(rows.Count==3 && rows[0].SequenceEqual(new[]{"Item","Price","Free plan","Source","Notes","Outcome"}) &&
                rows[1].SequenceEqual(new[]{"Initech","12 USD a month","yes, for 3 users","https://initech.example/pricing","",DeskFinished}) &&
                rows[2].SequenceEqual(new[]{"Hooli","","","","Hooli's browser closed. Run it again.",DeskFailed}),"the results table is not the ended desks, read by name");
            DeskExpect(deskSave.IsEnabled && deskMore.IsVisible && deskMore.IsEnabled && DeskMoreItem("Open presentation")!=null && DeskMoreItem("Open presentation").IsEnabled &&
                DeskMoreItem("Clear list")==null && deskPlan.Visibility!=Visibility.Visible,"results cannot be saved while desks work, or a plan can be started");
            // The table in the window: a header and 5 desks. One that reported has an item, 2 facts and a source;
            // the others have an item and one line across the 3 empty columns.
            var tableCells=deskGrid.Children.OfType<Border>().ToList();
            Func<Border,string> cellText=b=>FindAll<TextBlock>(b).Last().Text;   // FindAll starts at the end: a name with Run again beside it comes last
            var shownCells=tableCells.Select(cellText).ToList();
            Func<int,string[],bool> rowIs=(n,want)=>tableCells.Where(b=>Grid.GetRow(b)==n).Select(cellText).SequenceEqual(want) &&
                tableCells.Where(b=>Grid.GetRow(b)==n).Sum(b=>Grid.GetColumnSpan(b))==4;
            DeskExpect(deskGrid.IsVisible && deskGrid.RowDefinitions.Count==6 && rowIs(0,new[]{"Item","Price","Free plan","Source"}) &&
                rowIs(1,new[]{"Acme",DeskRules.InRow(DeskRules.Ok)}) && rowIs(3,new[]{"Initech","12 USD a month","yes, for 3 users","initech.example/pricing"}) &&
                rowIs(4,new[]{"Hooli",DeskFailed+". Hooli's browser closed. Run it again."}) && rowIs(5,new[]{"Umbrella",DeskWaiting}) &&
                rowIs(2,new[]{"Globex",DeskRules.YourTurn("Desk 2")}) && !deskTotal.IsVisible && yours.Facts.Text.StartsWith(DeskRules.YourTurn("Desk 2")) && deskForm.Visibility!=Visibility.Visible && deskDoing.IsVisible,
                "the window's table is not the desks and what they reported: "+String.Join(" | ",shownCells));
            // The source is a link the keyboard reaches. It opens the person's own browser, and only when pressed.
            var sources=FindAll<Button>(deskGrid).Where(b=>System.Windows.Automation.AutomationProperties.GetName(b)=="Open initech.example/pricing in your browser").ToList();
            DeskExpect(sources.Count==1 && sources[0].IsVisible && sources[0].Focusable && sources[0].IsTabStop && (sources[0].ToolTip as string)=="https://initech.example/pricing","the source is not one link with its address: "+sources.Count);
            var savedOpen=openLink;string opened=null;
            openLink=delegate(string url){opened=url;};
            try{
                sources[0].RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                DeskExpect(opened=="https://initech.example/pricing","the source opened "+opened);
                var cellOf=new Border{Child=new TextBlock()};
                DeskSourceLink(cellOf,"the price list, https://bank.example@evil.example/");
                DeskExpect(cellOf.Child is TextBlock,"an address with a name before an @ is a link");
                DeskSourceLink(cellOf,"the price list, https://evil.example/");
                DeskExpect(cellOf.Child is StackPanel && ((StackPanel)cellOf.Child).Children.Count==2,"the words beside an address are gone");
            }finally{openLink=savedOpen;}
            var turn=(TextBlock)tableCells.First(b=>Grid.GetRow(b)==2 && Grid.GetColumn(b)==1).Child;
            DeskExpect(((SolidColorBrush)turn.Foreground).Color==Theme.Current.Ink.Color,"a desk that waits for the person says so in the quiet colour");
            // A second desk that waits does not take the first from under the person. It is named, the taskbar button
            // calls for it with the window in front too, and it is shown once the first has its answer.
            waiting.State=DeskWorking;
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","question"},{"id","q"},{"text","Which plan do you mean?"}});
            deskWindow.UpdateLayout();DesksCall();await Settle();
            DeskExpect(deskDoing.Text=="Acme and 1 more wait for you." && !waiting.Called && !DeskInView(waiting) && DeskInView(working) &&
                deskWindow.TaskbarItemInfo!=null && deskWindow.TaskbarItemInfo.ProgressState==System.Windows.Shell.TaskbarItemProgressState.Paused,"a second desk that waits is not called for, or took the first one's place: "+deskDoing.Text);
            // Under the person's press the window stays where it is.
            working.ReviewId=null;DeskShow(working);DesksShow();deskPressAt=DeskNow();DesksCall();await Settle();
            DeskExpect(!waiting.Called && !DeskInView(waiting),"the window moved right after a press");
            deskPressAt=-60;DesksCall();await Settle();
            DeskExpect(waiting.Called && DeskInView(waiting) && deskDoing.Text=="Umbrella waits for your answer.","the next desk that waits was not shown after the first: "+deskDoing.Text);
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","question_end"}});
            DesksCall();
            DeskExpect(deskDoing.Text==DeskShort(deskTask.Text,300) && deskWindow.TaskbarItemInfo.ProgressState==System.Windows.Shell.TaskbarItemProgressState.None,"the window calls with nobody waiting: "+deskDoing.Text);
            // Nobody answers in time: the row says that the step was not done, whatever the task says after it.
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","review"},{"id","r2"},{"seconds",600},{"text","type #3 \"hunter2\" (field \"password\")\n\nVisible fields\nx"},{"mismatch",true}});
            DeskExpect(waiting.Ask.Text.StartsWith("The screen may not match what you asked for.\n\nAsks first: type #3"),"what may not match the request is not first on the tile: "+waiting.Ask.Text);
            waiting.Allowed=1;
            DeskExpect(!waiting.Allow.IsEnabled,"Allow once is on as the question appears");
            waiting.ReviewSince=DateTime.UtcNow.AddSeconds(-600);
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","dismiss"},{"id","r2"}});
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","error"},{"text",DeskRules.NotRun}});
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","error"},{"text","click was not confirmed (timed out or declined)"}});
            DeskExpect(waiting.Problem=="Nobody answered in 10 minutes, so this step was not done: typing into password. Run it again.","a step nobody answered for ended as: "+waiting.Problem);
            DeskEnd(waiting,DeskFailed,null);
            DeskExpect(waiting.Problem.EndsWith("typing into password. You allowed 1 step before that. Running it again may repeat it."),"an end does not say what running the desk again may repeat: "+waiting.Problem);
            DeskExpect(!DeskRules.Tabbed(DeskTable()).Contains("hunter2") && DeskRules.Tabbed(DeskTable()).Contains("typing into password"),"the table holds what a step would have typed");
            waiting.Problem="";waiting.Missed=null;waiting.Allowed=0;waiting.State=DeskWaiting;working.ReviewId="r";
            DeskShow(waiting);DeskShow(working);DesksShow();
            // The two files, written and opened again.
            string folder=Path.Combine(Path.GetTempPath(),"desk-files-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(folder);
            try{
                string book=Path.Combine(folder,"r.xlsx"), show=Path.Combine(folder,"r.pptx");
                DeskFiles.SaveWorkbook(book,deskTopic,DeskResults(),DateTime.Now);
                DeskFiles.SavePresentation(show,deskTopic,DeskResults(),DateTime.Now);
                using(var file=System.IO.Packaging.Package.Open(book,FileMode.Open,FileAccess.Read))
                    DeskExpect(file.PartExists(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative)) && file.PartExists(new Uri("/xl/worksheets/sheet2.xml",UriKind.Relative)),"the workbook has no sheets");
                using(var file=System.IO.Packaging.Package.Open(show,FileMode.Open,FileAccess.Read))
                    // A title, one table and one slide for each of the 2 rows.
                    DeskExpect(file.PartExists(new Uri("/ppt/slides/slide4.xml",UriKind.Relative)) && !file.PartExists(new Uri("/ppt/slides/slide5.xml",UriKind.Relative)),"the presentation is not a title, a table and a slide for each row");
                CheckLog("desks: a workbook of "+new FileInfo(book).Length+" bytes and a presentation of "+new FileInfo(show).Length+" bytes were written and opened again");
            }finally{Directory.Delete(folder,true);}
            // A task the brain stopped keeps the brain's reason, not the client's last word.
            DeskEvent(failed,new Dictionary<string,object>{{"kind","error"},{"text","Stopped after 15 turns without finishing"}});
            DeskEvent(failed,new Dictionary<string,object>{{"kind","error"},{"text","task stopped"}});
            DeskExpect(failed.Problem==DeskRules.StepsOutWords && failed.Text.Text==failed.Problem,"a stopped desk lost the reason it stopped");
            // One step's failure is kept apart from the desk's problem: the model may get past it and answer.
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","error"},{"text","c_000000000003 ok=false stale_target"}});
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","summary"},{"text","Price: 12 USD"}});
            DeskExpect(waiting.Problem=="" && waiting.StepFault!="" && DeskRules.Ending(true,0,waiting.Problem,waiting.StepFault,waiting.Outcome)==null,"a step the model got past became the desk's problem");
            waiting.StepFault=waiting.Result="";DeskShow(waiting);
            // A wait for the key's limit for the minute: the tile and the row say why and for how long, and its Stop is there.
            string was=waiting.State;
            const string few="Google Gemini allows this key only a few requests a minute.", out_="This key has used up what Google Gemini allows it for today.";
            waiting.State=DeskWorking;
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","key_limit"},{"text",few},{"limit","minute"},{"seconds",31}});
            DeskExpect(waiting.Facts.Text.StartsWith(few+" Goes on in 31 s.") && waiting.LimitCell!=null && waiting.LimitCell.Text==few+" Goes on in 31 s." &&
                waiting.Actions.Children.OfType<Button>().Any(b=>b.Content as string=="Stop"),"a desk that waits for its key's limit says: "+waiting.Facts.Text+" / "+(waiting.LimitCell==null?"no row":waiting.LimitCell.Text));
            waiting.LimitTo-=TimeSpan.FromSeconds(11);DeskFacts(waiting);
            DeskExpect(waiting.LimitCell.Text==few+" Goes on in 20 s.","the row does not count down: "+waiting.LimitCell.Text);
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","usage"}});
            DeskExpect(waiting.LimitWhy==null && !waiting.Facts.Text.Contains("Goes on") && waiting.LimitCell==null,"a desk that asked again still says that it waits: "+waiting.Facts.Text);
            // Used up for today: a desk on the same key does not start, one on another key does.
            var same=new Desk{Number=8,Use=DeskUseOf(waiting)}; var other=new Desk{Number=9,Use=new DeskModelUse{Vendor=2,Model="m",Key="another"}};
            desks.Add(same);desks.Add(other);
            DeskEvent(waiting,new Dictionary<string,object>{{"kind","key_limit"},{"text",out_},{"limit","day"},{"seconds",null}});
            DeskExpect(same.State==DeskStopped && same.Problem==out_ && other.State==DeskWaiting,"the day's limit did not hold back the desks on that key alone: "+same.State+" "+other.State);
            desks.Remove(same);desks.Remove(other);
            waiting.State=was;DeskShow(waiting);DesksShow();
            // Stop all: waiting desks never start, and nothing is left working.
            working.State=DeskStopped;yours.State=DeskStopped;working.ReviewId=null;
            // Esc twice within a second is Stop all desks; one press, or two a while apart, is not.
            var esc=DateTime.UtcNow;
            DeskEscape(true,esc);DeskEscape(false,esc);
            DeskEscape(true,esc.AddMilliseconds(1500));DeskEscape(false,esc.AddMilliseconds(1500));
            DeskExpect(waiting.State==DeskWaiting,"Esc pressed twice a while apart stopped the desks");
            DeskSignal(true);
            DeskEscape(true,esc.AddMilliseconds(1900));DeskEscape(false,esc.AddMilliseconds(1900));
            DeskExpect(waiting.State==DeskStopped && !desks.Any(d=>d.Active) && deskHome.Visibility!=Visibility.Visible,"Stop all desks left a desk waiting or working");
            DeskExpect(deskWindow.TaskbarItemInfo.ProgressState==System.Windows.Shell.TaskbarItemProgressState.None,"the taskbar button calls with every desk ended");
            // After Stop all, every tile agrees with the table, and the ones the top line sends the person to can run again.
            foreach(var d in desks.Where(x=>!x.Plan)){
                bool runAgain=d.Actions.Children.OfType<Button>().Any(b=>(string)b.Content=="Run again");
                DeskExpect(d.Facts.Text.StartsWith(d.State) && runAgain==(d.State==DeskStopped || d.State==DeskFailed) && d.Ask.Visibility!=Visibility.Visible &&
                    !(d.Step!="" && d.Text.Text.Contains(d.Step)),"desk "+d.Number+"'s tile says "+d.Facts.Text+" "+d.Text.Text+" while the table says "+d.State);
            }
            // Desks ended: the window says how it went and keeps the table in view, and the one filled button opens it as a file.
            deskWindow.UpdateLayout();
            DeskExpect(!deskForm.IsVisible && !deskStart.IsVisible && deskDoing.IsVisible && deskDoing.Text.StartsWith("1 of 5 desks finished.") && deskGrid.IsVisible &&
                deskSave.IsVisible && Ui.Filled(deskSave) && deskMore.IsVisible && !Ui.Filled(deskMore) && DeskMoreItem("Open presentation")!=null && DeskMoreItem("New task")!=null && !deskTry.IsVisible,
                "ended desks do not show how it went with the table and its files: "+deskDoing.Text);
            // Two actions and More, which Tab reaches; everything else is in More, enabled and under its full name.
            var toolbar=((Panel)deskSave.Parent).Children.OfType<Button>().Where(b=>b.IsVisible).ToList();
            DeskExpect(toolbar.Select(b=>(string)b.Content).SequenceEqual(new[]{"Open spreadsheet","Create update","More"}) && toolbar.All(b=>b.IsEnabled && b.Focusable && b.IsTabStop),
                "the toolbar of ended desks shows "+String.Join(" | ",toolbar.Select(b=>b.Content)));
            foreach(var tucked in new[]{new[]{"Open presentation","Save the table as slides in your documents and open them"},new[]{"Copy results","Copy the results as a table"},
                new[]{"Combine","Compare research with a local table"},new[]{"New task","Show the boxes again. The results stay until a different task starts or you clear the list"},
                new[]{"Clear list","Remove the desks that ended"}}){
                var item=DeskMoreItem(tucked[0]);
                DeskExpect(item!=null && item.IsEnabled && System.Windows.Automation.AutomationProperties.GetName(item)==tucked[1],"More lost "+tucked[0]+", or its accessible name");
            }
            DeskExpect(desks.Where(d=>!d.Plan).All(DeskNeedsReview) && !deskReviewOnly.IsVisible,"a table that is all to review offers to hide the rest");
            var reruns=deskGrid.Children.OfType<Border>().SelectMany(b=>FindAll<Button>(b)).Where(b=>b.Content is string).ToList();   // a source's link has a text block
            DeskExpect(reruns.Count==4 && reruns.All(b=>(string)b.Content=="Run again" && b.TranslatePoint(new Point(0,b.ActualHeight),deskList).Y<=deskList.ViewportHeight),
                "the desks that did not finish cannot be run again from the table in view: "+reruns.Count);
            await LookBoth("desks-done",deskWindow,0,true,null);
            string savedProof=done.Proof;
            done.Proof=DeskProof.FoundWords(1);
            DeskExpect(DeskNeedsReview(done),"a partial source match still needs review");
            done.Proof=DeskProof.FoundWords(deskCols.Length);
            deskReviewOnly.IsChecked=true;DesksShow();
            DeskExpect(deskReviewOnly.IsVisible && done.Row.Visibility==Visibility.Collapsed && failed.Row.IsVisible &&
                deskGrid.RowDefinitions.Count==5 && DeskTable().Count==6,"review keeps failed rows and the complete export");
            deskReviewOnly.IsChecked=false;done.Proof=savedProof;DesksShow();
            DeskExpect(done.Row.IsVisible && deskGrid.RowDefinitions.Count==6,"clearing review restores the table and tiles");
            deskOutFolder=Path.Combine(Path.GetTempPath(),"desk-out-"+Guid.NewGuid().ToString("N"));
            try{
                DeskOpen(false);DeskOpen(false);DeskOpen(true);
                var saved=Directory.GetFiles(deskOutFolder).Select(Path.GetFileName).OrderBy(n=>n).ToList();
                DeskExpect(saved.Count==3 && saved.Count(n=>n.EndsWith(".xlsx"))==2 && saved.Any(n=>n.EndsWith(" (2).xlsx")) && saved.All(n=>n.StartsWith("Desks 2") && n.Contains("Find the price of the cheapest paid plan")) &&
                    deskProblem!=null,"opening the results did not save them under names of their own: "+String.Join(" | ",saved));
            }finally{
                if(Directory.Exists(deskOutFolder))Directory.Delete(deskOutFolder,true);
                deskOutFolder=null;
            }
            // New task: the boxes come back with Start desks, and the results stay.
            DeskMoreItem("New task").RaiseEvent(new RoutedEventArgs(MenuItem.ClickEvent));
            deskWindow.UpdateLayout();
            DeskExpect(deskForm.IsVisible && deskStart.IsVisible && deskSave.IsVisible && !Ui.Filled(deskSave) && deskGrid.IsVisible && DeskMoreItem("New task")==null && DeskMoreItem("Clear list")!=null,"New task did not bring the boxes back beside the results");
        }finally{
            desks.Clear();
            if(deskWindow!=null)deskWindow.Close();
            deskVendor=savedVendor;deskCols=new string[0];deskTopic="";deskEditing=false;
            desks.AddRange(kept);
            DesksShow();
        }
    }
}
