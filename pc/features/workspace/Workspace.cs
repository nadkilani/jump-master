using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;

partial class Desktop {
    void Init_Workspace(){
        string lastReply=null,replyIdentity=null;
        On("reply",e=>lastReply=e.Text);
        TaskStarting+=plan=>{lastReply=null;replyIdentity=plan.Identity;};
        HomeReset+=delegate{lastReply=null;};
        ConversationCleared+=delegate{lastReply=null;};
        ScopeChanged+=delegate{
            if(!listing && cfg.ScopeIdentity!=replyIdentity)lastReply=null;
        };
        win.Closing+=(s,e)=>{
            if(!workspaceOpen)return;
            e.Cancel=true;
            foreach(Window w in win.OwnedWindows)if(w is Workspace)w.Activate();
        };
        Ui.Role(WorkspaceButton,Ui.RolePlain);
        Action<bool> open=delegate(bool sample){
            if(workspaceOpen || Busy || live || liveOn || livePending || recording || speech!=null || reviewing || paused){
                Add("Issue","Finish the current task before opening the workspace.");return;
            }
            try{
                workspaceOpen=true;
                using(var book=new Notebook(Folder)){
                    var index=Scope.SelectedIndex;
                    var room=new Workspace(this,book,index>=0 && index<identities.Count &&
                        identities[index]==replyIdentity?lastReply:null);
                    if(sample)room.StartSample();
                    room.ShowDialog();
                }
            }catch(Exception){Add("Issue","Could not open the workspace. Close other copies and check the data folder.");}
            finally{
                workspaceOpen=false;
                var next=afterWorkspace;afterWorkspace=null;
                if(next!=null)win.Dispatcher.BeginInvoke(next);
            }
        };
        WorkspaceButton.Click+=delegate{open(false);};
        sampleAction=delegate{open(true);};
    }

    Action sampleAction;
    void OpenSampleBrief(){if(!PracticeBusy() && sampleAction!=null)sampleAction();}
    bool workspaceOpen;
    // A start (Live, a task, the companion) while the workspace is open closes the
    // workspace first, with its usual question about unsaved edits, then starts.
    Action afterWorkspace;
    bool WorkspaceHolds(Action start){
        if(!workspaceOpen)return false;
        foreach(Window w in win.OwnedWindows){
            var room=w as Workspace;
            if(room!=null)room.Leave(start);
        }
        return true;
    }
    bool WorkspaceHoldsRun(bool resume){
        if(!workspaceOpen)return false;
        // An MCP client is answered at once; its task is not kept for later.
        if(mcpTaskId>0){lastError="Jump Master has the workspace open. Ask again when it is closed.";return true;}
        if(liveStarting)return WorkspaceHolds(StartOrEndLive);
        return WorkspaceHolds(async delegate{
            try{await Run(resume);}catch(Exception e){Add("Issue",e.Message);}
        });
    }
    [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr window);
    sealed partial class Workspace : Window {
        readonly Desktop host;
        readonly Notebook book;
        readonly bool standalone;
        readonly TextBox search=Ui.TextField("Search notes",160), title=Ui.TextField("Note title",100),
            editor=Ui.TextArea("Note text",32000);
        readonly StackPanel results=new StackPanel(), extras=new StackPanel();
        readonly ScrollViewer noteBrowser;
        readonly TextBlock noteCount=Ui.FieldLabel("Saved notes");
        readonly TextBlock pageTitle=Ui.Text("Untitled",Theme.SayLarge,Token.Ink);
        readonly WrapPanel actions=new WrapPanel(), moreActions=new WrapPanel();
        readonly TextBlock status=Ui.Note("");
        readonly TextBlock unsaved=Ui.FactLine("Unsaved edits");
        Notebook.Note active;
        string editSource="Editor";

        public Workspace(Desktop parent,Notebook store,string lastReply=null,bool preview=false){
            book=store;standalone=preview;host=parent;if(!preview)Owner=parent.win;
            Title=preview?"Jump Master preview":"Jump Master workspace";
            Width=Math.Min(Theme.PageWidth+Theme.CardWidth,SystemParameters.WorkArea.Width);
            Height=Math.Min(Theme.PageWidth+Theme.S8,SystemParameters.WorkArea.Height);
            MinWidth=Theme.PracticeWidth;MinHeight=Theme.DialogWidth;
            WindowStartupLocation=preview?WindowStartupLocation.CenterScreen:WindowStartupLocation.CenterOwner;UseLayoutRounding=true;
            StyleWindow(this);
            var root=new DockPanel{Margin=Theme.WindowPad};
            Content=root;
            var sidebar=new DockPanel{Width=Theme.CardWidth-Theme.S8*2,Margin=Theme.After};
            DockPanel.SetDock(sidebar,Dock.Left);root.Children.Add(sidebar);
            // Both column headings in one style, so they share a baseline.
            var heading=new DockPanel();
            var create=Ui.Secondary("New note","New note",delegate{OpenNote(null);});
            create.ToolTip="New note (Ctrl + N)";
            DockPanel.SetDock(create,Dock.Right);heading.Children.Add(create);
            heading.Children.Add(Ui.Text("Workspace",Theme.SayLarge,Token.Ink));DockTop(sidebar,heading);
            search.ToolTip="Search notes (Ctrl + F)";
            DockTop(sidebar,Ui.Note("Saved on this PC and encrypted for your Windows account."));
            DockTop(sidebar,Ui.Field("Search notes",search));
            // Keep search reachable while the list and its actions scroll
            // together. A separate results viewport can shrink to zero.
            var browser=new DockPanel();
            InitNoteSearch(browser);
            var commands=new StackPanel{Margin=Theme.Below};
            daily=Ui.Plain("Today","Review tasks from saved notes",Daily);
            commands.Children.Add(Navigation("\uE787",daily));
            commands.Children.Add(Navigation("\uECA5",Ui.Plain("Boards","Create a view of saved notes",Boards)));
            commands.Children.Add(Navigation("\uE8E5",Ui.Plain("Files","Import, update or restore a file",OpenFiles)));
            var rows=new StackPanel();rows.Children.Add(commands);
            var saved=new StackPanel();saved.Children.Add(noteCount);saved.Children.Add(results);
            saved.Margin=Theme.Below;rows.Children.Add(saved);
            // Notes come first. The rest stays one press away, so the page opens with what most people need.
            var rest=new StackPanel();
            rest.Children.Add(Navigation("\uE81C",Ui.Plain("Project history","Open project history and tools",ProjectHistory)));
            rest.Children.Add(Navigation("\uE721",Ui.Plain("Project recall","Search selected files",Recall)));
            rest.Children.Add(Navigation("\uE9D2",Ui.Plain("Visit chart","Explore a sample week of visits",OpenVisitChart)));
            rest.Children.Add(Link(Ui.Plain("Try a sample brief","Try a sample brief",SampleBrief)));
            rest.Children.Add(Link(Ui.Plain("Rehearse arrivals","Try a fictional museum queue",RehearseArrivals)));
            rest.Children.Add(Link(Ui.Plain("Clear notes","Delete all notes",delegate{Delete(true);})));
            rows.Children.Add(Link(MoreButton(rest)));rows.Children.Add(rest);
            browser.Children.Add(rows);
            noteBrowser=ScrollArea(browser);
            sidebar.Children.Add(noteBrowser);
            var main=new DockPanel{Margin=Theme.Before};root.Children.Add(main);
            pageTitle.MinHeight=Theme.ControlHeight;
            DockTop(main,pageTitle);
            var tools=new StackPanel();tools.Children.Add(actions);tools.Children.Add(moreActions);
            var toolArea=ScrollArea(tools);DockTop(main,toolArea);
            SizeChanged+=delegate{
                sidebar.Width=ActualWidth<Theme.PageWidth+Theme.S8?Theme.CardWidth-Theme.S8*3:Theme.CardWidth-Theme.S8*2;
                toolArea.MaxHeight=ActualHeight<Theme.PageWidth?Theme.ControlHeight*2:Theme.MenuMax;
            };
            DockTop(main,Ui.Field("Title",title));
            var bottom=new StackPanel();
            DockPanel.SetDock(bottom,Dock.Bottom);main.Children.Add(bottom);
            bottom.Children.Add(extras);
            var controls=new WrapPanel{Margin=Theme.Above};
            var save=Ui.Primary("Save note","Save note",SaveNote);save.ToolTip="Save note (Ctrl + S)";
            controls.Children.Add(save);
            controls.Children.Add(Ui.Plain("Delete","Delete this note",delegate{Delete(false);}));
            unsaved.VerticalAlignment=VerticalAlignment.Center;controls.Children.Add(unsaved);
            title.TextChanged+=delegate{ShowUnsaved();};editor.TextChanged+=delegate{ShowUnsaved();};
            ShowUnsaved();
            bottom.Children.Add(controls);bottom.Children.Add(status);
            editor.Height=Double.NaN;editor.VerticalAlignment=VerticalAlignment.Stretch;
            main.Children.Add(editor);
            if(!preview)ActionButton("Last answer",delegate{
                if(String.IsNullOrWhiteSpace(lastReply)){Tell("No answer to bring in yet.");return;}
                Draft("Last answer",lastReply);
            });
            search.TextChanged+=delegate{
                // Show matches first while filtering. Keep tab order aligned
                // with the visible rows and reset a previous scroll position.
                int index=String.IsNullOrWhiteSpace(search.Text)?1:0;
                if(rows.Children[index]!=saved){
                    rows.Children.Remove(saved);
                    rows.Children.Insert(index,saved);
                }
                RefreshNotes();
                noteBrowser.ScrollToTop();
            };
            PreviewKeyDown+=(s,e)=>{
                if(Keyboard.Modifiers!=ModifierKeys.Control || (e.Key!=Key.S && e.Key!=Key.N))return;
                e.Handled=true;
                if(e.IsRepeat)return;
                if(e.Key==Key.S)SaveNote();else OpenNote(null);
            };
            Closing+=(s,e)=>{if(!CanLeaveDraft())e.Cancel=true;};
            ActionButton("Ask selection",AskSelection);
            InitHistory();
            var more=MoreButton(moreActions);more.Padding=Theme.FieldPad;actions.Children.Add(more);
            ActionButton("What if",ExploreBudget,moreActions);
            InitTeaching();InitTeam();InitCoach();
            RefreshNotes();Tell(preview?"Offline preview. Start with a sample brief.":"Start a note or bring in the last answer.");
        }
        partial void InitHistory();
        partial void InitTeaching();
        partial void InitCoach();
        partial void InitTeam();
        void StyleWindow(Window view){
            Ui.Paint(view,Window.BackgroundProperty,Token.Ground);
            Ui.Paint(view,Window.ForegroundProperty,Token.Ink);
            view.SetResourceReference(Window.FontFamilyProperty,"FontSans");view.FontSize=Theme.SizeBody;
            view.SourceInitialized+=delegate{host.Chrome(view);};
        }
        static ScrollViewer ScrollArea(UIElement child){
            return new ScrollViewer{Content=child,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        }
        static void DockTop(DockPanel pane,FrameworkElement row){
            row.Margin=Theme.Below;DockPanel.SetDock(row,Dock.Top);pane.Children.Add(row);
        }
        Button Navigation(string glyph,Button button){
            var line=new DockPanel();
            var icon=Ui.Text(glyph,Theme.Body,Token.InkSoft);icon.FontFamily=Theme.Glyphs;
            icon.Margin=Theme.After;icon.IsHitTestVisible=false;
            DockPanel.SetDock(icon,Dock.Left);line.Children.Add(icon);
            var label=Ui.Text((string)button.Content,Theme.Body,Token.Ink);
            if(button==daily)dailyLabel=label;
            line.Children.Add(label);button.Content=line;return Link(button);
        }
        void ActionButton(string label,Action action,Panel row=null){
            var b=Ui.Plain(label,label,action);b.Padding=Theme.FieldPad;b.Margin=Theme.After;(row??actions).Children.Add(b);
        }
        // "More" shows what is in the panel, "Less" puts it away again.
        static Button MoreButton(Panel rest){
            Button more=null;
            rest.Visibility=Visibility.Collapsed;
            more=Ui.Plain("More","Show more commands",delegate{
                bool open=rest.Visibility!=Visibility.Visible;
                rest.Visibility=Desktop.Show(open);
                more.Content=open?"Less":"More";
                string says=open?"Show fewer commands":"Show more commands";
                more.ToolTip=says;System.Windows.Automation.AutomationProperties.SetName(more,says);
            });
            return more;
        }
        void Tell(string text){status.Text=text;}
        // A text-only button in the sidebar: its words start on the column's edge, like the fields above.
        static Button Link(Button b){b.HorizontalContentAlignment=HorizontalAlignment.Left;b.Padding=Theme.LinkPad;return b;}
        bool leaving;
        public void Leave(Action start){
            if(leaving){host.afterWorkspace+=start;return;}
            Window top=this;
            while(top.OwnedWindows.Count>0)top=top.OwnedWindows[top.OwnedWindows.Count-1];
            top.Activate();
            // An open question or sheet needs its answer first.
            if(!IsWindowEnabled(new WindowInteropHelper(top).Handle))return;
            if(top!=this){
                MessageBox.Show(top,"Finish or close this window first, then close the workspace to start.",Title);
                return;
            }
            leaving=true;host.afterWorkspace=start;
            Dispatcher.BeginInvoke(new Action(delegate{
                try{Close();}finally{leaving=false;}
                if(IsVisible){
                    host.afterWorkspace=null;
                    Tell("The workspace is still open. Save or close it to start.");
                }
            }));
        }
        public void StartSample(){SampleBrief();}
        void SampleBrief(){
            Draft("Monday briefing","# Launch plan\r\nAction due tomorrow. Maya will review the budget.\r\n"+
                "Risk. Venue approval is pending.\r\n\r\n# Budget\r\n120 + 80 = 210\r\n"+
                "Owner needed for travel.\r\nWhich team will confirm the venue?");
        }
        bool Ask(string text){
            return MessageBox.Show(this,text,Title,MessageBoxButton.YesNo,MessageBoxImage.Question,
                MessageBoxResult.No)==MessageBoxResult.Yes;
        }
        void ResetUndo(){
            foreach(var field in new[]{editor,title}){
                field.IsUndoEnabled=false;
                field.IsUndoEnabled=true;
            }
        }
        bool Dirty(){
            return title.Text.Trim()!=(active==null?"":active.Title) || editor.Text!=(active==null?"":active.Body);
        }
        void ShowUnsaved(){
            unsaved.Visibility=Desktop.Show(Dirty());
            pageTitle.Text=String.IsNullOrWhiteSpace(title.Text)?"Untitled":title.Text.Trim();
            pageTitle.ToolTip=pageTitle.Text;
        }
        bool CanLeaveDraft(){
            if(!Dirty())return true;
            var view=Sheet("Unsaved edits");
            view.MinHeight=0;view.Width=Theme.PracticeWidth;view.SizeToContent=SizeToContent.Height;
            var pane=new StackPanel{Margin=Theme.WindowPad};view.Content=pane;
            pane.Children.Add(Ui.Text("Save changes before leaving?",Theme.SayLarge,Token.Ink));
            pane.Children.Add(Ui.Note("Save keeps this note in the encrypted workspace. Discard loses the unsaved edits."));
            var buttons=new WrapPanel{Margin=Theme.Above};pane.Children.Add(buttons);
            bool save=false;
            buttons.Children.Add(Ui.Primary("Save note","Save note",delegate{save=true;view.DialogResult=true;}));
            buttons.Children.Add(Ui.Plain("Discard edits","Discard unsaved edits",delegate{view.DialogResult=true;}));
            var cancel=Ui.Secondary("Keep editing","Keep editing",delegate{view.DialogResult=false;});
            cancel.IsCancel=true;buttons.Children.Add(cancel);
            view.Loaded+=delegate{cancel.Focus();};
            if(view.ShowDialog()!=true)return false;
            if(!save)return true;
            SaveNote(true);
            return !Dirty();
        }
        void RefreshNotes(){
            if(daily!=null)UpdateToday();
            results.Children.Clear();
            foreach(var note in book.Find(search.Text)){
                var item=Ui.Plain(note.Title,note.Title,delegate{OpenSearchResult(note);});
                item.Content=Ui.Text(note.Title,Theme.BodyStrong,Token.Ink);
                Link(item);
                item.ToolTip=note.Title+Environment.NewLine+DateTime.Parse(note.Updated).ToLocalTime().ToString("g");
                results.Children.Add(item);
            }
            noteCount.Text=Ui.Facts(String.IsNullOrWhiteSpace(search.Text)?"Saved notes":"Matching notes",results.Children.Count.ToString());
            if(results.Children.Count==0)results.Children.Add(Ui.Note(search.Text==""?"No saved notes yet.":"No matching notes."));
        }
        void OpenNote(Notebook.Note note){
            if(!CanLeaveDraft())return;
            // A save replaces the notebook snapshot, including other notes.
            if(note!=null){
                string id=note.Id;
                note=book.Find("").FirstOrDefault(n=>n.Id==id);
                if(note==null){Tell("This note is no longer available.");return;}
            }
            active=note;
            editSource="Editor";
            title.Text=note==null?"":note.Title;
            editor.Text=note==null?"":note.Body;
            ResetUndo();ShowUnsaved();
            Tell(note==null?"New note.":"Saved on this PC.");
            if(note==null)title.Focus();else editor.Focus();
        }
        void Draft(string name,string body){
            if(body.Length>editor.MaxLength){Tell("This answer is too long for a note.");return;}
            if(!CanLeaveDraft())return;
            active=null;editSource="Imported draft";title.Text=name;editor.Text=body;ResetUndo();
            ShowUnsaved();
            Tell("Review this draft and save it to keep it.");
        }
        void SaveNote(){SaveNote(false);}
        void SaveNote(bool keepSearch){
            if(String.IsNullOrWhiteSpace(title.Text)){Tell("Give the note a title.");title.Focus();return;}
            if(!Dirty()){Tell("No changes to save.");return;}
            if(!ReviewEdit())return;
            try{
                active=book.Save(active,title.Text,editor.Text,editSource);
                editSource="Editor";
                title.Text=active.Title;
                if(!keepSearch)search.Clear();
                RefreshNotes();ShowUnsaved();Tell("Saved version "+active.Number+" on this PC.");
            }catch(Exception){Tell("Could not save. Your draft is still open. Check storage or shorten the note.");}
        }
        bool ReviewEdit(){
            bool allow=true;
            PreviewChange(ref allow);
            return allow;
        }
        partial void PreviewChange(ref bool allow);
        void Delete(bool all){
            if(!all && active==null){Tell("Open a saved note first.");return;}
            if(!Ask(all?"Permanently delete all saved notes and history? Recipes and unsaved edits stay here.":
                "Permanently delete this saved note and its history? Unsaved edits stay in a new draft."))return;
            try{
                bool keep=Dirty();
                book.Remove(all?null:active);
                active=null;editSource="Editor";
                if(!keep){title.Clear();editor.Clear();}
                ResetUndo();ShowUnsaved();
                search.Clear();RefreshNotes();Tell(keep?"Deleted. Your unsaved draft is still open.":"Deleted from the workspace.");
            }catch(Exception){Tell("Could not delete. Check storage and try again.");}
        }
    }
    async Task Check_Workspace(){
        string folder=Path.Combine(Path.GetTempPath(),"workspace-"+Guid.NewGuid().ToString("N"));
        try{
            using(var first=new Notebook(folder)){
                first.Save(null,"Monday","sample private phrase");
                if(System.Text.Encoding.UTF8.GetString(File.ReadAllBytes(Path.Combine(folder,"workspace.dat"))).Contains("sample private phrase"))
                    throw new Exception("Plain text note");
            }
            using(var book=new Notebook(folder)){
                var note=book.Find("MONday phrase").Single();
                var room=new Workspace(this,book);
                var previous=voiceBegin;
                try{
                    room.Show();await Task.Delay(180);
                    var buttons=FindAll<Button>(room).ToList();
                    int seen=buttons.Count(b=>b.IsVisible);
                    var folds=buttons.Where(b=>Equals(b.Content,"More")).ToList();
                    if(folds.Count!=2 || seen>12)throw new Exception("The workspace opens with "+seen+" buttons and "+folds.Count+" folds");
                    Snapshot("workspace",room);
                    foreach(var b in folds)b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    await Task.Delay(60);
                    if(FindAll<Button>(room).Count(b=>b.IsVisible)<seen+9 || folds.Any(b=>!Equals(b.Content,"Less")))throw new Exception("More does not show the other commands");
                    Snapshot("workspace-more",room);
                    foreach(var b in folds)b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                    workspaceOpen=true;
                    bool started=false;
                    voiceBegin=delegate{started=true;return true;};
                    BeginVoice(true);
                    if(started)throw new Exception("Workspace allowed dictation");
                    workspaceOpen=false;
                    room.CheckWalkthrough();
                }finally{voiceBegin=previous;workspaceOpen=false;room.Close();}
                book.Remove(null);
                if(book.Find("").Any())throw new Exception("Deleted note remained");
            }
        }finally{
            foreach(var file in new[]{"workspace.dat","workspace.dat.lock"})File.Delete(Path.Combine(folder,file));
            if(Directory.Exists(folder))Directory.Delete(folder);
        }
    }
}
