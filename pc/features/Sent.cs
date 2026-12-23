using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;

// What was sent: after a typed task with a model, the pictures and the words that went to the model service, request by
// request, as they went (freefall_pc/features/sent.py tells). They are held in memory for the last task only and are
// gone when the next one starts, when the activity is cleared and when the app closes. Nothing here is written.
partial class Desktop {
    class SentRequest {public int Number; public List<string> Pictures=new List<string>(); public List<KeyValuePair<string,string>> Words=new List<KeyValuePair<string,string>>();}
    const int SentKept=40;   // pictures: the newest ones, about 10 MB
    readonly List<SentRequest> sentRequests=new List<SentRequest>();
    readonly Dictionary<string,byte[]> sentPictures=new Dictionary<string,byte[]>();
    readonly List<string> sentOrder=new List<string>();   // every picture of the task, oldest first
    bool sentOthers;        // a second model or a pointer server was chosen too
    string sentTo="";
    Button sentLink;
    Window sentWindow;

    void Init_Sent(){
        sentLink=Ui.Plain("What was sent","Show the pictures and words this task sent",delegate{OpenSent();});
        sentLink.Padding=Theme.LinkPad;sentLink.Margin=Theme.Between;sentLink.Visibility=Visibility.Collapsed;
        DockPanel.SetDock(sentLink,Dock.Right);DoneLinks.Children.Insert(1,sentLink);
        On("sent_picture",e=>SentPicture(Field(e.Data,"id"),Field(e.Data,"jpeg")));
        On("sent",e=>SentWords(e.Data));
        TaskStarting+=delegate{ForgetSent();sentTo=ServiceWords(cfg.Vendor);};
        TaskEnded+=delegate{ShowSentLink();};
        ConversationCleared+=ForgetSent;HomeReset+=ForgetSent;AppClosing+=ForgetSent;
    }
    void ShowSentLink(){sentLink.Visibility=Show(sentRequests.Count>0);ShowLinks();}
    void ForgetSent(){
        if(sentWindow!=null)sentWindow.Close();
        sentRequests.Clear();sentPictures.Clear();sentOrder.Clear();sentOthers=false;
        ShowSentLink();
    }
    void SentPicture(string id,string jpeg){
        if(String.IsNullOrEmpty(id) || sentOrder.Contains(id))return;
        sentOrder.Add(id);
        try{sentPictures[id]=Convert.FromBase64String(jpeg??"");}catch(FormatException){return;}
        if(sentPictures.Count>SentKept)sentPictures.Remove(sentOrder.First(sentPictures.ContainsKey));
    }
    void SentWords(Dictionary<string,object> data){
        var r=new SentRequest{Number=sentRequests.Count+1};
        object list;
        if(data.TryGetValue("pictures",out list) && list is IEnumerable)r.Pictures=((IEnumerable)list).OfType<string>().ToList();
        if(data.TryGetValue("words",out list) && list is IEnumerable)foreach(var w in ((IEnumerable)list).OfType<Dictionary<string,object>>())
            r.Words.Add(new KeyValuePair<string,string>(Field(w,"role")??"",Field(w,"text")??""));
        sentRequests.Add(r);sentOthers=sentOthers || Flag(data,"others");
    }

    // ---- the window
    static string SentCount(int n,string one){return n+" "+one+(n==1?"":"s");}
    static string SentRole(string role){
        return role=="system"?"What Jump Master tells the model":role=="assistant"?"What the model had answered":"Your request and the screen as text";
    }
    void OpenSent(){
        if(sentWindow!=null){
            if(sentWindow.WindowState==WindowState.Minimized)sentWindow.WindowState=WindowState.Normal;
            sentWindow.Activate();return;
        }
        var view=sentWindow=new Window{Title="What was sent",Width=Theme.PageWidth,Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),
            MinWidth=Theme.PracticeWidth,MinHeight=Theme.DialogWidth,WindowStartupLocation=WindowStartupLocation.CenterScreen,UseLayoutRounding=true};
        DeskStyle(view);
        // No screen capture holds these pictures again, as with Due this week.
        view.SourceInitialized+=delegate{SetWindowDisplayAffinity(new WindowInteropHelper(view).Handle,0x11);};
        view.Closed+=delegate{if(sentWindow==view)sentWindow=null;};
        var pane=new DockPanel{Margin=Theme.WindowPad};
        var head=new StackPanel();DeskDock(pane,head,Theme.Below);
        head.Children.Add(Ui.Text("What was sent",Theme.SayLarge,Token.Ink));
        head.Children.Add(DeskGap(Ui.FactLine("To "+sentTo,SentCount(sentRequests.Count,"request"),SentCount(sentOrder.Count,"picture")),Theme.NoteGap));
        var about=DueText(Theme.Body);
        about.Text="These pictures and words went out for the last task. Black areas were hidden before sending. They are kept in memory only and are gone when the next task starts.";
        head.Children.Add(DeskGap(about,Theme.NoteGap));
        if(sentOthers){
            var more=DueText(Theme.Body);
            more.Text="This task could also use a second model to check steps, or a pointer server. What went there is not shown here.";
            head.Children.Add(DeskGap(more,Theme.NoteGap));
        }
        var body=new StackPanel();
        var shown=new HashSet<string>();
        foreach(var r in sentRequests)body.Children.Add(Ui.Card(SentRow(r,shown)));
        pane.Children.Add(new ScrollViewer{Content=body,VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        view.Content=pane;view.Show();
    }
    // One request: its pictures, then the words that no earlier request carried.
    StackPanel SentRow(SentRequest r,HashSet<string> shown){
        var row=new StackPanel();
        var title=DueText(Theme.BodyStrong);title.Text="Request "+r.Number;row.Children.Add(title);
        if(r.Pictures.Count==0)row.Children.Add(Ui.Note("No picture"));
        foreach(string id in r.Pictures){
            string name="Picture "+(sentOrder.IndexOf(id)+1);
            byte[] jpeg;
            if(!shown.Add(id)){row.Children.Add(Ui.Note(name+", shown above, was sent again"));continue;}
            var image=sentPictures.TryGetValue(id,out jpeg)?DeskImage(jpeg):null;
            if(image==null){row.Children.Add(Ui.Note(name+" is not kept"));continue;}
            row.Children.Add(Ui.Note(name));
            var picture=new Image{Source=image,Stretch=Stretch.Uniform,StretchDirection=StretchDirection.DownOnly,HorizontalAlignment=HorizontalAlignment.Left,Margin=Theme.NoteGap};
            System.Windows.Automation.AutomationProperties.SetName(picture,name);
            row.Children.Add(picture);
        }
        foreach(var w in r.Words){
            row.Children.Add(Ui.Note(SentRole(w.Key)));
            var text=Ui.TextArea(SentRole(w.Key),0);
            text.IsReadOnly=true;text.IsReadOnlyCaretVisible=true;text.Height=Double.NaN;text.MaxHeight=Theme.ReviewMax;text.Margin=Theme.NoteGap;
            text.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;text.Text=w.Value;
            row.Children.Add(text);
        }
        return row;
    }

    // ---- self-test: made-up lines of the worker. No model.
    async Task Check_Sent(){
        string to=sentTo,palette=Theme.Current.Name;
        Func<string> says=delegate{return String.Join(" | ",FindAll<TextBlock>(sentWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Concat(FindAll<TextBox>(sentWindow).Select(t=>t.Text)));};
        Action<string> tell=line=>Dispatch(json.Deserialize<Dictionary<string,object>>(line));
        try{
            Restore();Back();ForgetSent();
            if(sentLink.IsVisible)throw new Exception("What was sent is offered before anything was sent");
            var pixels=new System.Windows.Media.Imaging.WriteableBitmap(320,200,96,96,PixelFormats.Bgr24,null);
            var coder=new System.Windows.Media.Imaging.JpegBitmapEncoder();coder.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(pixels));
            string jpeg;
            using(var bytes=new System.IO.MemoryStream()){coder.Save(bytes);jpeg=Convert.ToBase64String(bytes.ToArray());}
            sentTo="Google Gemini";
            tell("{\"kind\":\"sent_picture\",\"text\":\"\",\"id\":\"a\",\"jpeg\":\""+jpeg+"\"}");
            tell("{\"kind\":\"sent\",\"text\":\"\",\"n\":1,\"pictures\":[\"a\"],\"words\":[{\"role\":\"system\",\"text\":\"You help.\"},{\"role\":\"user\",\"text\":\"reply to the first mail\"}],\"others\":false}");
            tell("{\"kind\":\"sent\",\"text\":\"\",\"n\":2,\"pictures\":[\"a\"],\"words\":[{\"role\":\"assistant\",\"text\":\"press #4\"}],\"others\":true}");
            ShowSentLink();OpenSent();await Settle();
            string all=says();
            foreach(string part in new[]{"To Google Gemini \u00b7 2 requests \u00b7 1 picture","went out for the last task","a second model","Request 1","Picture 1","Picture 1, shown above, was sent again",
                "Your request and the screen as text","reply to the first mail","You help.","press #4"})
                if(!all.Contains(part))throw new Exception("What was sent does not say \""+part+"\": "+all);
            if(FindAll<Image>(sentWindow).Count()!=1)throw new Exception("What was sent does not show the picture once");
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-sent",sentWindow);}
            for(int i=0;i<SentKept+2;i++)SentPicture("p"+i,jpeg);
            if(sentPictures.Count!=SentKept || sentPictures.ContainsKey("a"))throw new Exception("Old pictures are kept: "+sentPictures.Count);
            ForgetSent();
            if(sentWindow!=null || sentLink.IsVisible || sentPictures.Count+sentRequests.Count+sentOrder.Count!=0)throw new Exception("What was sent stayed after it was cleared");
        }finally{ForgetSent();Theme.Use(palette);sentTo=to;Back();}
    }
}
