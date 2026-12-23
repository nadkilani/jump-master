using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Controls;

// Apps Jump Master never shares (#17). The native client blacks out password
// fields before a frame is encoded, but only fields an app marks as password
// fields through UI Automation. For apps that hold secrets anywhere else
// (password managers, authenticators, banking apps), this list hides their
// windows: on the primary screen they are blacked out in every frame (never
// the taskbar or the desktop), and they are never the shared app. The names
// are program names compared without case or ".exe"; they go to the worker in
// the request field `exclude_apps` and on to the client as --exclude-app.
// They are never sent to the model. The worker checks the same
// (pc/freefall_pc/features/frame_mask.py).
//
// Websites Jump Master never shares are a list of their own, empty at first. A
// page cannot be blacked out as a window can (its tab, its address and what
// scrolls), so while a browser that would be shown has one of them open the
// client sends nothing at all and does nothing (--exclude-site, `exclude_sites`).
//
// The worker also reports `frames_held` while the client holds frames (a
// password field it cannot place, or the shared app split across displays):
// one plain row, and a caption while it lasts.
partial class Desktop {
    public partial class Profile {
        public string[] HiddenApps=(string[])HiddenDefaults.Clone();
        public string[] HiddenSites=new string[0];
    }

    // Password managers, authenticators and the Windows sign-in prompt, by program name.
    static readonly string[] HiddenDefaults={"1password","bitwarden","keepass","keepassxc","keeperpasswordmanager",
        "nordpass","enpass","lastpass","dashlane","authy desktop","winauth","credentialuibroker"};
    // No count limit. Each name reaches the screen reader as `--exclude-app NAME` on its command
    // line, which Windows caps at 32,767 characters; the list may use half of it.
    const int HiddenNameMax=64, HiddenCommandChars=16000;
    static int HiddenCommandLength(string[] names){return names.Sum(n=>n.Length+17);}
    const int HiddenSitesChars=8000;   // the same command line

    TextBox hiddenText,hiddenSites;

    static string HiddenKey(string name){
        var key=(name??"").Trim().ToLowerInvariant();
        if(key.EndsWith(".exe"))key=key.Substring(0,key.Length-4).Trim();
        return key;
    }
    static string[] HiddenLines(string text){
        return (text??"").Split('\n').Select(l=>l.Trim()).Where(l=>l.Length>0).ToArray();
    }
    bool IsHidden(string app){
        var key=HiddenKey(app);
        return key!="" && (cfg.HiddenApps??new string[0]).Any(n=>HiddenKey(n)==key);
    }
    string HiddenProblem(string[] names){
        if(HiddenCommandLength(names)>HiddenCommandChars)return "The list of hidden apps is longer than Windows can pass on. Remove some names.";
        var seen=new HashSet<string>();
        foreach(var n in names){
            if(n.Length>HiddenNameMax || !System.Text.RegularExpressions.Regex.IsMatch(n,"^[^\\\\/:*?\"<>|\\x00-\\x1f]+$") || HiddenKey(n)=="")
                return "Write each hidden app as its program name, without slashes or colons.";
            if(!seen.Add(HiddenKey(n)))return "Each hidden app can be listed once: "+n+".";
        }
        return null;
    }

    // "https://www.Bank.example/login" is bank.example. Null: not a website's address.
    static string SiteName(string line){
        string s=(line??"").Trim().ToLowerInvariant();
        s=System.Text.RegularExpressions.Regex.Replace(s,"^[a-z]+://","");
        s=System.Text.RegularExpressions.Regex.Replace(s,"[/?#].*$","");
        s=System.Text.RegularExpressions.Regex.Replace(s,":[0-9]+$","");
        s=System.Text.RegularExpressions.Regex.Replace(s,"^(www\\.|\\*\\.)+","");
        bool fits=s.Length<=253 && System.Text.RegularExpressions.Regex.IsMatch(s,@"\A[\p{L}\p{Nd}](?:[\p{L}\p{Nd}]|[.-])*[\p{L}\p{Nd}]\z") &&
            !s.Contains("..") && (s.Contains(".") || s=="localhost");
        return fits?s:null;
    }
    static string[] SiteNames(string text){
        return HiddenLines(text).Select(SiteName).Where(s=>s!=null).Distinct().ToArray();
    }
    static string SitesProblem(string text){
        foreach(var line in HiddenLines(text))
            if(SiteName(line)==null)return "Write each hidden website as its address, such as bank.example: "+(line.Length>60?line.Substring(0,60):line)+".";
        return SiteNames(text).Sum(s=>s.Length+18)>HiddenSitesChars?"The list of hidden websites is longer than Windows can pass on. Remove some.":null;
    }

    void Init_HiddenApps(){
        AddSettingsSection("Apps and websites Jump Master never shares",320,delegate{
            hiddenText=Ui.TextArea("Apps Jump Master never shares",HiddenCommandChars);
            var s=new StackPanel();
            s.Children.Add(Ui.Field("Program names, one per line",hiddenText,Ui.Note(
                "When Jump Master shares your primary screen, the windows of these apps are blacked out, and none of them can be the shared app. "+
                "Jump Master also hides password fields, but only where an app marks them as password fields. It cannot recognise a password or other secret anywhere else, so add any app that shows one.")));
            hiddenSites=Ui.TextArea("Websites Jump Master never shares",HiddenSitesChars);
            s.Children.Add(Ui.Field("Websites, one per line, such as bank.example",hiddenSites,Ui.Note(
                "While a browser window on the shared screen has one of these open, or a page of it, Jump Master sends no picture and no text and does nothing. It goes on when you leave the website; a task that waits 30 seconds for that stops. "+
                "This covers Edge, Chrome and the other well-known browsers, not desks, which use a browser of their own. The title of a tab or window can still be seen on the taskbar or in the row of tabs, and so can the small pictures Windows shows there.")));
            return s;
        },delegate(Profile p){
            hiddenText.Text=String.Join("\n",p.HiddenApps??new string[0]);
            hiddenSites.Text=String.Join("\n",p.HiddenSites??new string[0]);
        },delegate(Profile p){
            p.HiddenApps=HiddenLines(hiddenText.Text);
            p.HiddenSites=SiteNames(hiddenSites.Text);
        },delegate{
            return HiddenProblem(HiddenLines(hiddenText.Text))??SitesProblem(hiddenSites.Text);
        });

        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            var names=cfg.HiddenApps??new string[0];
            if(names.Length>0)request["exclude_apps"]=names;
            var sites=cfg.HiddenSites??new string[0];
            if(sites.Length>0)request["exclude_sites"]=sites;
        });
        AddRunCheck(delegate(RunPlan plan){
            return IsHidden(plan.App)?"This app is on your list of apps Jump Master never shares. Remove it in Settings to share it.":null;
        });
        AddApprovalLine(delegate(RunPlan plan){
            string fields="Password fields are blacked out only where the app marks them as password fields. Jump Master cannot recognise other secrets on screen.";
            int n=(cfg.HiddenApps??new string[0]).Length, w=(cfg.HiddenSites??new string[0]).Length;
            if(w>0)fields+=w==1?" Nothing is sent while a browser shows the website on your hidden list.":" Nothing is sent while a browser shows one of the "+w+" websites on your hidden list.";
            if(!String.IsNullOrEmpty(plan.App) || n==0)return fields;
            return fields+(n==1?" The app on your hidden list is blacked out.":" The "+n+" apps on your hidden list are blacked out.");
        });
        AddAppTag(delegate(Process p){return IsHidden(p.ProcessName)?"never shared":null;});

        On("frames_held",e=>{
            if(e.Text==""){
                ClearState("frames_held");
                Add("Screen","Sharing again.");
            }else{
                SetState("frames_held","Screen paused",StateBusy+10);
                Add("Screen",e.Text);
            }
        });
        TaskEnded+=delegate(TaskResult r){ClearState("frames_held");};
    }

    async Task Check_HiddenApps(){
        var saved=cfg.HiddenApps;var savedSites=cfg.HiddenSites;
        try{
            if(HiddenProblem(HiddenDefaults)!=null)throw new Exception("The default hidden apps are not valid names");
            cfg.HiddenApps=new[]{"KeePass","Bitwarden.exe"};
            Func<RunPlan,Dictionary<string,object>> request=delegate(RunPlan plan){
                var fields=new Dictionary<string,object>();
                foreach(var fill in requestHooks)fill(plan,fields);
                return fields;
            };
            object value;
            if(!request(new RunPlan{App="",Identity="",Vendor=1}).TryGetValue("exclude_apps",out value) || ((string[])value).Length!=2)
                throw new Exception("The hidden apps were not sent with the primary screen");
            if(!runChecks.Any(c=>c(new RunPlan{App="keepass",Identity="10-20",Vendor=1})!=null))throw new Exception("A hidden app could be shared");
            if(!runChecks.Any(c=>c(new RunPlan{App="bitwarden",Identity="10-20",Vendor=1})!=null))throw new Exception("A hidden app named with .exe could be shared");
            if(runChecks.Any(c=>{var m=c(new RunPlan{App="notepad",Identity="10-20",Vendor=1});return m!=null && m.Contains("never shares");}))
                throw new Exception("An app that is not hidden was refused");
            var lines=approvalHooks.Select(h=>h(new RunPlan{App="",Identity="",Vendor=1})).Where(l=>l!=null).ToList();
            if(!lines.Any(l=>l.Contains("only where the app marks them") && l.Contains("2 apps on your hidden list")))
                throw new Exception("The review does not say what is hidden");
            if(HiddenProblem(new[]{"keepass","KeePass.exe"})==null)throw new Exception("A name listed twice was accepted");
            if(HiddenProblem(new[]{"C:\\Tools\\keepass"})==null)throw new Exception("A path was accepted");
            if(HiddenProblem(Enumerable.Range(0,100).Select(i=>"app"+i).ToArray())!=null)throw new Exception("A list of 100 hidden apps was refused");
            if(HiddenProblem(Enumerable.Range(0,HiddenCommandChars/20).Select(i=>"app"+i).ToArray())==null)throw new Exception("A list too long for the command line was accepted");
            // Websites: written in any way, kept as a bare address.
            string typed="https://www.Bank.example/login?x=1\nbank.example\n *.mail.example \nlocalhost:3000\n";
            if(SitesProblem(typed)!=null || String.Join(",",SiteNames(typed))!="bank.example,mail.example,localhost")
                throw new Exception("The hidden websites were read as "+String.Join(",",SiteNames(typed)));
            foreach(var bad in new[]{"bank","my bank","-a.example","a..example","http://"})
                if(SitesProblem(bad)==null)throw new Exception("A line that is not a website was accepted: "+bad);
            cfg.HiddenSites=new string[0];
            if(request(new RunPlan{App="",Identity="",Vendor=1}).ContainsKey("exclude_sites"))throw new Exception("An empty list of websites was sent");
            cfg.HiddenSites=SiteNames(typed);
            foreach(var app in new[]{"","msedge"}){
                var plan=new RunPlan{App=app,Identity=app==""?"":"10-20",Vendor=1};
                if(!request(plan).TryGetValue("exclude_sites",out value) || ((string[])value).Length!=3)throw new Exception("The hidden websites were not sent");
                if(!approvalHooks.Select(h=>h(plan)).Any(l=>l!=null && l.Contains("one of the 3 websites on your hidden list")))throw new Exception("The review does not name the hidden websites");
            }
        }finally{cfg.HiddenApps=saved;cfg.HiddenSites=savedSites;}
        await Task.Yield();
    }
}
