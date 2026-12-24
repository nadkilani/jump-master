using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net.WebSockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

// The parts of a desk that are not interface (features/Desks.cs is the window):
//
//   DeskRules    pure rules: the tasks a start makes, the browser's command line,
//                its address, keys, and the results as a table. No Windows calls.
//   DeskBrowser  one headless Microsoft Edge (or Chrome) with a profile folder of its
//                own, started and closed by the app. The profile is deleted on close.
//   DeskLink     the app's own connection to that browser over the DevTools protocol:
//                the live picture, and the person's clicks and keys during a takeover.
//
// The worker's native client connects to the same browser on its own
// (clients/windows/src/desk.rs, `--desk`); nothing here acts for the model.
static class DeskRules {
    public const int ViewWidth=1280, ViewHeight=800, MostAtOnce=5, MostLines=40, TaskChars=2000, LineChars=300;
    // Minutes a desk may work; the worker takes these as seconds (freefall_pc/features/time_limit.py).
    public static readonly int[] Minutes={5,10,15,30};
    public const string PortFile="DevToolsActivePort";

    // One desk per line; no lines means one desk with the task alone.
    public static string[] Lines(string text){
        return (text??"").Replace("\r","").Split('\n').Select(l=>l.Trim()).Where(l=>l.Length>0).ToArray();
    }
    // A step that asks first, as its tile shows it. Its lines stay lines: one field must not read as several.
    public const int ReviewChars=600;   // the worker fits what it asks into this (review.py, DESK_CHARS)
    // Where the step goes ("To · bob@example.com") stands over them, whole, when they do not hold it (tile_shows there).
    public static string Review(string text,string where){
        var lines=(text??"").Replace("\r","").Split('\n').Select(l=>String.Join(" ",l.Split((char[])null,StringSplitOptions.RemoveEmptyEntries)));
        text=String.Join("\n",lines).Trim();
        string first="";
        if(!String.IsNullOrEmpty(where)){
            int dot=where.IndexOf(" \u00B7 ",StringComparison.Ordinal);
            string value=dot<0?where:where.Substring(dot+3);
            if(!text.Contains("\""+value+"\"") && !text.Split('\n').Any(l=>l.EndsWith(": "+value,StringComparison.Ordinal)))first=where+"\n";
        }
        int most=Math.Max(0,ReviewChars-first.Length);
        return first+(text.Length<=most?text:text.Substring(0,most).TrimEnd()+"\n(cut)");
    }
    // The line over a review whose screen may not match the request (match_check.py). Never the model's words.
    public const string Mismatch="The screen may not match what you asked for.";
    public static string TaskFor(string task,string line){
        task=(task??"").Trim();
        return String.IsNullOrEmpty(line)?task:task+"\n\nDo this for: "+line;
    }
    public static string Problem(string task,string[] lines){
        task=(task??"").Trim();
        if(task.Length==0)return "Write what each desk should do.";
        if(task.Length>TaskChars)return "Keep the task under "+TaskChars.ToString("N0",CultureInfo.InvariantCulture)+" characters.";
        if(lines.Length>MostLines)return "Desks take up to "+MostLines+" lines at a time. Remove some.";
        if(lines.Any(l=>l.Length>LineChars))return "Keep each line under "+LineChars+" characters.";
        return null;
    }

    // One step's result as the worker passes the client's line on ("c_000000000003 ok=false
    // stale_target"), not the end of a task.
    static readonly Regex stepFault=new Regex("^c_[0-9]+ ok=false ");
    public static bool StepFault(string text){return stepFault.IsMatch(text??"");}
    public const string StaleWords="The page changed under a step. Run this desk again.";
    public const string EndedEarlyWords="The desk's task ended early. Check that the runtime folder is intact, then run it again.";
    // Why a desk's task failed, or null when it finished. A step that failed is the model's to
    // get past: with a real model a press was refused as stale while a page loaded, and the
    // model went on and answered. It is the desk's problem only when no answer came.
    public static string Ending(bool finished,int code,string problem,string stepFault,string answer){
        if(!String.IsNullOrEmpty(problem))return problem;
        if(!finished || code!=0 || String.IsNullOrEmpty(answer)){
            if(!String.IsNullOrEmpty(stepFault))return stepFault.Contains("stale_target")?StaleWords:stepFault;
            if(!finished || code!=0)return EndedEarlyWords;
        }
        return null;
    }

    // The line above Start desks: how many, how many at a time and how long it can take, from
    // the boxes as they are. Rounds of desks at once, each up to its minutes.
    public static string Total(int lines,int atOnce,int minutes){
        if(lines<=1)return "1 desk, up to "+minutes+" minutes.";
        int together=Math.Max(1,Math.Min(atOnce,lines)), rounds=(lines+together-1)/together;
        // One round takes as long as one desk, which is already said.
        return lines+" lines, "+together+" at a time, up to "+minutes+" minutes each."+(rounds==1?"":" This can take up to "+rounds*minutes+" minutes.");
    }
    // A desk the person holds, and a desk whose browser went away: what to do next, by its name.
    public static string YourTurn(string desk){return "Your turn. Click and type in "+desk+".";}
    public const string ClosedWords="The desk's browser closed.";   // what the link says when the browser goes
    public static string BrowserClosed(string name){return name+"'s browser closed. Run it again.";}
    // A desk that asks first, or asks something: whose turn it is, on its tile, in its row and over the table.
    public const string Ok="your OK", Answer="your answer";
    public static string InRow(string need){return "Waits for "+need+(need==Ok?". Allow or decline the step on its tile.":". Write it on its tile.");}
    // A desk that waits for the key's limit for the minute (freefall_pc/features/desk.py): why, and for how long.
    public static string GoesOn(string why,double seconds){
        return why+" Goes on "+(seconds<1?"now.":"in "+(int)Math.Ceiling(seconds)+" s.");
    }
    // The line over the table while desks wait: the first by name, then how many more. `need` is what the first
    // waits for ("your OK"), or "you" at a site's check.
    public static string Calls(string name,string need,int more){
        return name+(more==0?" waits for "+need:" and "+more+" more wait for you")+".";
    }
    // The worker's words for a step it did not run after its question (freefall_pc/features/review.py). The
    // same words end a step the person declined, so the app says which it was.
    public const string NotRun="Review cancelled or expired. The action was declined.";
    // `kind` is what StepKind says of the step, never the step itself: these words go on to the table, the
    // files and the test log.
    public static string Wait(int seconds){return seconds>=120?seconds/60+" minutes":seconds+" seconds";}
    public static string NobodyAnswered(string kind,int seconds){
        return "Nobody answered in "+Wait(seconds)+", so this step was not done"+(String.IsNullOrEmpty(kind)?"":": "+kind)+". Run it again.";
    }
    // Why a desk ended without finishing, with what running it again can do: the steps the person allowed in
    // this run may be done already. Said before the words that send the person to Run again; plain "Run it
    // again." makes way for it. Every such end passes here once (DeskEnd).
    static readonly Regex runAgain=new Regex("(?:^|(?<=[.] ))[^.]*\\brun (?:it|this desk) again\\b[^.]*[.]$",RegexOptions.IgnoreCase);
    public static string MayRepeat(string problem,int allowed){
        problem=(problem??"").Trim();
        if(allowed<=0)return problem;
        string sentence="You allowed "+(allowed==1?"1 step":allowed+" steps")+(problem==""?"":" before that")+". Running it again may repeat "+(allowed==1?"it.":"them.");
        var m=runAgain.Match(problem);
        string before=(m.Success?problem.Substring(0,m.Index):problem).Trim(), after=m.Success && m.Value!="Run it again."?" "+m.Value:"";
        if(before!="" && !before.EndsWith(".",StringComparison.Ordinal))before+=".";
        return (before==""?"":before+" ")+sentence+after;
    }
    // What kind of step the worker's question is about, and on what: "typing into Password", "pressing Send".
    // A control can go by what was typed ("Search for hunter2"), so its name is given only when every word of
    // it is one of these. "" when that cannot be told for certain. The question holds what is typed, which may be a password, so
    // the whole line must have the one form the brain writes (commands.py, describe_command) to be read at all.
    const string quoted="\"((?:[^\"\\\\]|\\\\.)*)\"";
    const string target=" \\((?:target is )?([a-z]+) "+quoted+"(?: in dialog "+quoted+")?(?: \\(a price\\))?\\)(?: \\((?:held: |may already have run )[^\"]*\\))?$";
    static readonly Regex typing=new Regex("^type #[0-9]+ "+quoted+target), pressing=new Regex("^(?:press|click) (?:#[0-9]+|[0-9]+ [0-9]+|space)"+target);
    public static string StepKind(string step){
        step=(step??"").Trim();
        var m=typing.Match(step);
        if(m.Success){
            string typed=m.Groups[1].Value.Trim(), name=StepName(m.Groups[3].Value);
            // A field can go by what is in it, in common words too.
            bool holds=typed!="" && (name.IndexOf(typed,StringComparison.OrdinalIgnoreCase)>=0 || typed.IndexOf(name,StringComparison.OrdinalIgnoreCase)>=0);
            return name=="" || holds?"typing":"typing into "+name;
        }
        if(step.StartsWith("type ",StringComparison.Ordinal))return "typing";
        m=pressing.Match(step);
        if(!m.Success || m.Groups[1].Value.Contains("field") || m.Groups[1].Value=="document")return "";
        string pressed=StepName(m.Groups[2].Value);
        return "pressing "+(pressed==""?"a button":pressed);
    }
    static readonly HashSet<string> controlWords=new HashSet<string>((
        "send submit save delete remove pay buy order book reserve post share publish reply forward sign log in up out continue next back ok yes no "+
        "cancel close confirm accept agree apply add create edit update upload search find go done finish start stop open print subscribe unsubscribe "+
        "checkout check place request contact join register login message comment password email e mail address name first last full user username phone "+
        "number card security code subject to cc bcc recipient recipients title body text note notes date time city country zip postal company amount "+
        "quantity your the a and for now all my").Split(' '),StringComparer.OrdinalIgnoreCase);
    static string StepName(string name){
        name=new string(name.Replace("\\n"," ").Replace("\\t"," ").Replace("\\","").Where(c=>CharUnicodeInfo.GetUnicodeCategory(c)!=UnicodeCategory.Format && !Char.IsControl(c)).ToArray());
        name=String.Join(" ",name.Split((char[])null,StringSplitOptions.RemoveEmptyEntries)).TrimEnd('.','?',':');
        return name.Length<=60 && name.Split(' ','-').All(w=>controlWords.Contains(w))?name:"";
    }
    // Allow once counts for a question the person has had in front of them: it was asked, and its button has
    // stood where it is, for this long. A second press meant for another desk's step finds it not enabled.
    public const double StandSeconds=1;
    // Whether it moved: half its height from where it began to stand. Less, also in several steps, leaves the
    // pointer on the same button, so a busy tile over it does not keep holding it back.
    public static bool Moved(double x,double y,double height){return Math.Max(Math.Abs(x),Math.Abs(y))>=height/2;}
    public static bool MayAllow(double sinceAsked,double sinceMoved){return sinceAsked>=StandSeconds && sinceMoved>=StandSeconds;}
    // The window moves by itself only when nobody is pressing in it.
    public static bool MayMove(bool pressed,double sincePress){return !pressed && sincePress>=StandSeconds;}
    // The brain counts turns, which the window shows nowhere: the desk used up the steps it may take.
    static readonly Regex turnsOut=new Regex("^Stopped after [0-9]+ turns? without finishing$");
    public const string StepsOutWords="It used all the steps it may take before it had an answer. Run it again, or ask it for less.";
    public static string Plain(string problem){return turnsOut.IsMatch(problem??"")?StepsOutWords:problem;}

    // The browser's command line. Headless: a real window takes the foreground and stops
    // painting when it is minimised or off screen (measured on a Windows runner, pc/DESKS.md).
    // Port 0 lets the browser pick a free one; it listens on 127.0.0.1 only.
    public static string[] BrowserArgs(string profile){
        return new[]{"--headless=new","\"--user-data-dir="+profile+"\"","--remote-debugging-port=0","--no-first-run",
            "--no-default-browser-check","--disable-sync","--mute-audio","--window-size="+ViewWidth+","+ViewHeight,"about:blank"};
    }
    static readonly Regex endpoint=new Regex("^ws://127\\.0\\.0\\.1:([1-9][0-9]{0,4})/devtools/browser/[A-Za-z0-9-]{1,64}\\z");
    // The same rule the worker and the native client apply: this PC only, the browser's own socket.
    public static bool EndpointOk(string url){
        var m=endpoint.Match(url??"");
        return m.Success && Int32.Parse(m.Groups[1].Value,CultureInfo.InvariantCulture)<=65535;
    }
    // The browser writes its port and socket path to a file in its profile once it listens.
    public static string Endpoint(string portFile){
        var lines=Lines(portFile);
        int port;
        if(lines.Length<2 || !Int32.TryParse(lines[0],NumberStyles.None,CultureInfo.InvariantCulture,out port))return null;
        string url="ws://127.0.0.1:"+port.ToString(CultureInfo.InvariantCulture)+lines[1];
        return EndpointOk(url)?url:null;
    }
    static readonly Regex profileName=new Regex("^[0-9a-f]{32}\\z");
    public static bool ProfileName(string name){return profileName.IsMatch(name??"");}

    // What the person typed in a takeover's address field: a web address, or words to search for.
    public static string Address(string typed){
        string t=(typed??"").Trim();
        if(t.Length==0 || t.Length>2000)return null;
        Uri u;
        if(Regex.IsMatch(t,"^https?://",RegexOptions.IgnoreCase))
            return Uri.TryCreate(t,UriKind.Absolute,out u) && u.Host.Length>0?u.AbsoluteUri:null;
        if(t.IndexOf(' ')<0 && t.IndexOf('.')>0 && t.IndexOf(':')<0 && Uri.TryCreate("https://"+t,UriKind.Absolute,out u) && u.Host.IndexOf('.')>0)
            return u.AbsoluteUri;
        return "https://duckduckgo.com/?q="+Uri.EscapeDataString(t);
    }

    // A key that is not text, by its Windows virtual key: the names the DevTools protocol
    // wants. `text` is what the key types (Enter), or null. False: not such a key.
    public static bool Key(int vk,out string key,out string code,out string text){
        text=null;
        switch(vk){
            case 8:key=code="Backspace";return true;
            case 9:key=code="Tab";return true;
            case 13:key=code="Enter";text="\r";return true;
            case 27:key=code="Escape";return true;
            case 33:key=code="PageUp";return true;
            case 34:key=code="PageDown";return true;
            case 35:key=code="End";return true;
            case 36:key=code="Home";return true;
            case 37:key=code="ArrowLeft";return true;
            case 38:key=code="ArrowUp";return true;
            case 39:key=code="ArrowRight";return true;
            case 40:key=code="ArrowDown";return true;
            case 46:key=code="Delete";return true;
        }
        key=code=null;
        return false;
    }
    // Ctrl with a letter, as an editing command of the page: A, Z. (C and V use the clipboard.)
    public static string Command(int vk){return vk==65?"selectAll":vk==90?"undo":null;}

    // A point in the picture to a point on the desk's page.
    public static bool PagePoint(double x,double y,double width,double height,out double px,out double py){
        px=py=0;
        if(width<=0 || height<=0 || x<0 || y<0 || x>width || y>height)return false;
        px=Math.Round(x/width*ViewWidth,1);py=Math.Round(y/height*ViewHeight,1);
        return true;
    }

    public static string Clock(double seconds){
        int s=(int)Math.Max(0,Math.Floor(seconds));
        return (s/60).ToString(CultureInfo.InvariantCulture)+":"+(s%60).ToString("00",CultureInfo.InvariantCulture);
    }

    // The results as a table. A cell that a spreadsheet would run as a formula gets a
    // leading apostrophe: the text comes from web pages by way of a model.
    static string Guarded(string value){
        string v=(value??"").Replace("\r\n","\n").Replace('\r','\n');
        return v.Length>0 && "=+-@\t".IndexOf(v[0])>=0?"'"+v:v;
    }
    public static string Csv(IEnumerable<string[]> rows){
        return String.Join("\r\n",rows.Select(r=>String.Join(",",r.Select(c=>"\""+Guarded(c).Replace("\"","\"\"")+"\""))))+"\r\n";
    }
    // For the clipboard: pastes into a spreadsheet as rows and columns.
    // numbers: -3 and -$50.00 go as they are, to be numbers there (features/ScreenTable.cs).
    public static string Tabbed(IEnumerable<string[]> rows,bool numbers=false){
        string sign;
        return String.Join("\r\n",rows.Select(r=>String.Join("\t",r.Select(c=>Regex.Replace(numbers && DeskFiles.Value(c,out sign)!=null?c.Trim():Guarded(c),"[\\t\\n]+"," ")))));
    }
    // A heading with the currency of its numbers, unless it names it.
    public static string Named(string heading,string unit){
        return unit=="" || Regex.IsMatch(heading,"(?<!\\w)"+Regex.Escape(unit)+"(?!\\w)",RegexOptions.IgnoreCase)?heading:heading+" ("+unit+")";
    }
    // The same with the numbers read already (values, as in DeskFiles.SaveTable), written as this PC writes them: where
    // the decimals stand behind a comma, 3.50 pastes as a date.
    public static string Pasted(IList<string[]> rows,IList<string[]> values,string mark){
        return String.Join("\r\n",rows.Select((r,n)=>String.Join("\t",r.Select((c,i)=>{
            if(n==0 && mark!="."){
                // Its signs are left out below, so the heading has them.
                var signs=values.Select(v=>Regex.Match(v[i],"[$\u00a3\u20ac]").Value).Where(s=>s!="").Distinct().ToArray();
                if(signs.Length==1)c=Named(c,signs[0]);
            }
            string plain=n==0?"":values[n-1][i];
            if(plain!="")return mark=="."?plain:Regex.Replace(plain,"[$\u00a3\u20ac]","").Replace(".",mark);
            return Regex.Replace(Guarded(c),"[\\t\\n]+"," ");
        }))));
    }
}

// One headless browser with a profile of its own. Windows closes it, and every process
// it started, when Jump Master exits for any reason: the browser is held in a job object
// whose only handle is ours.
class DeskBrowser {
    public string Profile, Endpoint;
    Process process;
    IntPtr job;

    [StructLayout(LayoutKind.Sequential)]
    struct JobLimits {
        public long ProcessTime, JobTime; public uint Flags; public UIntPtr MinSet, MaxSet; public uint ActiveProcesses;
        public UIntPtr Affinity; public uint Priority, Scheduling;
        public ulong Io1, Io2, Io3, Io4, Io5, Io6;
        public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob;
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateJobObject(IntPtr attributes,string name);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(IntPtr job,int kind,ref JobLimits limits,int length);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateJobObject(IntPtr job,uint code);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool CloseHandle(IntPtr handle);

    public bool Running {get{var p=process;try{return p!=null && !p.HasExited;}catch(InvalidOperationException){return false;}}}
    public int ProcessId {get{var p=process;return p==null?0:p.Id;}}
    // Whether Windows holds the browser for us. False: closing still kills the browser itself.
    public bool Held {get{return job!=IntPtr.Zero;}}

    // Microsoft Edge ships with Windows 11; Chrome is the fallback.
    public static string Find(){
        var roots=new[]{Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
            Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)};
        foreach(var tail in new[]{"Microsoft\\Edge\\Application\\msedge.exe","Google\\Chrome\\Application\\chrome.exe"})
            foreach(var root in roots){
                if(String.IsNullOrEmpty(root))continue;
                string path=Path.Combine(root,tail);
                if(File.Exists(path))return path;
            }
        return null;
    }

    // Start a browser with a new profile under `folder` and wait until it listens.
    // `extra`: more flags, for the check that runs this on another OS (pc/check/desk).
    public static async Task<DeskBrowser> Start(string exe,string folder,int seconds,string extra=null){
        var b=new DeskBrowser{Profile=Path.Combine(folder,Guid.NewGuid().ToString("N"))};
        try{
            Directory.CreateDirectory(b.Profile);
            b.process=Process.Start(new ProcessStartInfo(exe,String.Join(" ",DeskRules.BrowserArgs(b.Profile))+(extra==null?"":" "+extra)){UseShellExecute=false,CreateNoWindow=true});
            b.Hold();
            string portFile=Path.Combine(b.Profile,DeskRules.PortFile);
            var clock=Stopwatch.StartNew();
            while(true){
                if(!b.Running)throw new InvalidOperationException("The desk's browser closed as it started.");
                b.Endpoint=DeskRules.Endpoint(ReadShared(portFile));
                if(b.Endpoint!=null)return b;
                if(clock.Elapsed.TotalSeconds>seconds)throw new TimeoutException("The desk's browser did not start in "+seconds+" seconds.");
                await Task.Delay(100);
            }
        }catch(Exception){
            b.Close();
            throw;
        }
    }
    static string ReadShared(string path){
        try{
            using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
            using(var r=new StreamReader(f,Encoding.UTF8))return r.ReadToEnd();
        }catch(IOException){return "";}
        catch(UnauthorizedAccessException){return "";}
    }
    void Hold(){
        if(Environment.OSVersion.Platform!=PlatformID.Win32NT)return;
        job=CreateJobObject(IntPtr.Zero,null);
        if(job==IntPtr.Zero)return;
        var limits=new JobLimits{Flags=0x2000};   // kill on job close
        if(!SetInformationJobObject(job,9,ref limits,Marshal.SizeOf(typeof(JobLimits))) || !AssignProcessToJobObject(job,process.Handle)){
            CloseHandle(job);job=IntPtr.Zero;
        }
    }
    // Let go of the job without ending it by name: what Windows does to our handles when
    // Jump Master exits. Only the self-test calls this, to see that the browser then closes.
    public void Abandon(){
        if(job!=IntPtr.Zero){CloseHandle(job);job=IntPtr.Zero;}
    }
    public bool WaitForExit(int ms){
        var p=process;
        try{return p==null || p.WaitForExit(ms);}catch(InvalidOperationException){return true;}
    }

    // End the browser and everything it started, then delete its profile. Safe to call twice.
    public void Close(){
        var p=process;process=null;
        if(job!=IntPtr.Zero){TerminateJobObject(job,1);CloseHandle(job);job=IntPtr.Zero;}
        if(p!=null){
            try{if(!p.HasExited)p.Kill();}
            catch(InvalidOperationException){}
            catch(System.ComponentModel.Win32Exception){}
            p.Dispose();
        }
        string dir=Profile;Profile=null;
        if(dir!=null)Task.Run(delegate{Remove(dir);});
    }
    // Delete one profile folder. Its files stay locked for a moment after the browser ends, and a
    // process of the browser that ends last can make the folder again, so it has to stay gone for a second.
    public static bool Remove(string dir){
        if(!DeskRules.ProfileName(Path.GetFileName(dir)))return false;
        int gone=0;
        for(int i=0;i<44 && gone<5;i++){
            if(i>0)Thread.Sleep(250);
            try{
                if(Directory.Exists(dir)){gone=0;Directory.Delete(dir,true);}
                gone++;
            }catch(IOException){}
            catch(UnauthorizedAccessException){}
        }
        return gone>=5;
    }
    // Profiles left by a run that ended without closing its desks. No desk is open when this runs.
    public static void Sweep(string folder){
        try{
            if(!Directory.Exists(folder))return;
            foreach(var dir in Directory.GetDirectories(folder))
                if(DeskRules.ProfileName(Path.GetFileName(dir))){
                    try{Directory.Delete(dir,true);}
                    catch(IOException){}
                    catch(UnauthorizedAccessException){}
                }
        }catch(IOException){}
        catch(UnauthorizedAccessException){}
    }
}

// The app's connection to a desk's browser. It follows the newest page, as the worker's
// client does, and asks that page for a stream of pictures. Every member is used from the
// thread that made the link (the UI thread): awaits come back to it.
class DeskLink {
    readonly ClientWebSocket socket=new ClientWebSocket();
    readonly JavaScriptSerializer json=new JavaScriptSerializer{MaxJsonLength=Int32.MaxValue,RecursionLimit=200};
    class Pending {public TaskCompletionSource<Dictionary<string,object>> Done=new TaskCompletionSource<Dictionary<string,object>>(); public string Session;}
    readonly Dictionary<int,Pending> waiting=new Dictionary<int,Pending>();
    readonly Dictionary<string,string> addresses=new Dictionary<string,string>();   // page id to its address
    readonly SemaphoreSlim sending=new SemaphoreSlim(1,1);
    readonly CancellationTokenSource closing=new CancellationTokenSource();
    readonly List<string> pages=new List<string>();
    readonly List<string> spent=new List<string>();   // sessions the shown page had before one was ready
    const int MostBytes=32<<20, MostTries=3;
    // How long the browser gets for an answer. Only the scripted check changes it.
    public static int AnswerMs=20000;
    int next, pictureWidth, pictureQuality, pictureEvery;
    string page, session, want;
    bool following, watching, closed, ready;

    // The newest picture of the page, as JPEG bytes.
    // The addresses the pages of this browser have had, oldest first (DeskProof.Address of each).
    const int MostSeen=400;
    readonly List<string> seen=new List<string>();
    public event Action<byte[]> Frame;
    // The page's address changed, or the link answered one of its dialogs.
    public event Action Changed;
    // The browser went away.
    public event Action Closed;
    public string Address="";
    // While nobody else drives the desk, the link answers a page's own dialogs so the page
    // is not left waiting: a notice is accepted, a question is answered no.
    public bool AnswersDialogs;
    // The last question it answered no, for the person to see.
    public string LastDialog;
    public bool Open {get{return !closed && socket.State==WebSocketState.Open;}}
    // A page is attached and has its size.
    public bool HasPage {get{return session!=null && ready;}}

    public static async Task<DeskLink> Connect(string endpoint){
        if(!DeskRules.EndpointOk(endpoint))throw new ArgumentException("That is not the address of a desk on this PC.");
        var link=new DeskLink();
        try{
            await link.socket.ConnectAsync(new Uri(endpoint),link.closing.Token);
            var pump=link.Pump();
            // The browser answers with every page it has, then tells of each new one.
            await link.Call("Target.setDiscoverTargets",Args("discover",true),false);
            for(int i=0;i<50 && !link.HasPage && link.Open;i++)await Task.Delay(100);
            if(!link.HasPage)throw new InvalidOperationException("The desk's browser has no page open.");
            return link;
        }catch(Exception){
            link.Close();
            throw;
        }
    }
    public static Dictionary<string,object> Args(params object[] pairs){
        var d=new Dictionary<string,object>();
        for(int i=0;i+1<pairs.Length;i+=2)d[(string)pairs[i]]=pairs[i+1];
        return d;
    }

    async Task Pump(){
        var buffer=new byte[1<<16];
        var message=new MemoryStream();
        try{
            while(socket.State==WebSocketState.Open){
                var got=await socket.ReceiveAsync(new ArraySegment<byte>(buffer),closing.Token);
                if(got.MessageType==WebSocketMessageType.Close)break;
                message.Write(buffer,0,got.Count);
                if(message.Length>MostBytes)break;
                if(!got.EndOfMessage)continue;
                string text=Encoding.UTF8.GetString(message.GetBuffer(),0,(int)message.Length);
                message.SetLength(0);
                Dictionary<string,object> data;
                try{data=json.Deserialize<Dictionary<string,object>>(text);}
                catch(ArgumentException){continue;}
                catch(InvalidOperationException){continue;}
                if(data!=null){
                    try{Handle(data);}
                    catch(InvalidCastException){}
                    catch(KeyNotFoundException){}
                    catch(FormatException){}
                }
            }
        }catch(WebSocketException){}
        catch(OperationCanceledException){}
        catch(ObjectDisposedException){}
        catch(IOException){}
        catch(InvalidOperationException){}
        bool told=closed;
        closed=true;
        foreach(var w in waiting.Values.ToArray())w.Done.TrySetException(new InvalidOperationException(DeskRules.ClosedWords));
        waiting.Clear();
        if(!told && Closed!=null)Closed();
    }
    static Dictionary<string,object> Part(Dictionary<string,object> data,string key){
        object v;
        return data.TryGetValue(key,out v)?v as Dictionary<string,object>:null;
    }
    static string Word(Dictionary<string,object> data,string key){
        object v;
        return data!=null && data.TryGetValue(key,out v)?v as string:null;
    }
    void Handle(Dictionary<string,object> data){
        object id;
        if(data.TryGetValue("id",out id) && id!=null){
            Pending call;
            int n=Convert.ToInt32(id,CultureInfo.InvariantCulture);
            if(!waiting.TryGetValue(n,out call))return;
            waiting.Remove(n);
            var error=Part(data,"error");
            if(error!=null)call.Done.TrySetException(new InvalidOperationException(Word(error,"message")??"The desk's browser refused that."));
            else call.Done.TrySetResult(Part(data,"result")??new Dictionary<string,object>());
            return;
        }
        string method=Word(data,"method"), from=Word(data,"sessionId");
        var args=Part(data,"params")??new Dictionary<string,object>();
        if(method=="Target.targetCreated" || method=="Target.targetInfoChanged"){
            var info=Part(args,"targetInfo");
            if(info==null || Word(info,"type")!="page")return;
            string target=Word(info,"targetId");
            addresses[target]=Word(info,"url")??"";
            string had=DeskProof.Address(addresses[target]);
            if(had!="" && !seen.Contains(had)){
                if(seen.Count>=MostSeen)seen.RemoveAt(0);
                seen.Add(had);
            }
            if(method=="Target.targetCreated" && !pages.Contains(target)){pages.Add(target);want=target;Later(Follow());}
            if(target==page)Tell();
        }else if(method=="Target.targetDestroyed"){
            string target=Word(args,"targetId");
            addresses.Remove(target);
            if(!pages.Remove(target))return;
            if(target==page)Lost();
            want=pages.LastOrDefault();
            Later(Follow());
        }else if(method=="Target.detachedFromTarget"){
            if(Word(args,"sessionId")==session){Lost();Later(Follow());}
        }else if(method=="Page.screencastFrame"){
            if(from!=session)return;
            Post("Page.screencastFrameAck",Args("sessionId",args["sessionId"]));
            var bytes=Convert.FromBase64String((string)args["data"]);
            if(Frame!=null)Frame(bytes);
        }else if(method=="Page.javascriptDialogOpening"){
            if(from!=session || !AnswersDialogs)return;
            string kind=Word(args,"type");
            bool accept=kind=="alert" || kind=="beforeunload";
            Post("Page.handleJavaScriptDialog",Args("accept",accept));
            if(accept)return;
            LastDialog=Word(args,"message")??"";
            if(Changed!=null)Changed();
        }
    }
    // The followed page is gone: what was asked of it will never be answered.
    void Lost(){
        string gone=session;
        page=null;session=null;ready=false;
        if(gone!=null)Unanswered(gone);
    }
    void Unanswered(string gone){
        foreach(var w in waiting.Where(x=>x.Value.Session==gone).ToArray()){
            waiting.Remove(w.Key);
            w.Value.Done.TrySetException(new InvalidOperationException("The desk's page closed."));
        }
    }
    // The followed page's address, told when it changes.
    void Tell(){
        string now;
        if(page==null || !addresses.TryGetValue(page,out now) || now==Address)return;
        Address=now;
        if(Changed!=null)Changed();
    }
    static void Later(Task work){
        work.ContinueWith(t=>{var ignored=t.Exception;},TaskContinuationOptions.OnlyOnFaulted);
    }
    // Ask for the page once more, where the browser had left it unanswered.
    public void Again(){if(!ready)Later(Follow());}
    // Attach to the page that should be shown, until that stops changing and the page is ready. An answer that does
    // not come is asked for again: a link without a page would see no check for a person for as long as the desk
    // works. Until a page is ready, input goes where it went before.
    async Task Follow(){
        if(following)return;
        following=true;
        int late=0;string tried=null;
        try{
            while((want!=page || !ready) && Open){
                string target=want;
                if(target==null){Lost();break;}
                if(target!=tried){tried=target;late=0;}
                try{
                    if(session!=null && ready && watching)await Call("Page.stopScreencast",null,true);
                }catch(InvalidOperationException){}
                catch(TimeoutException){}   // the page that is left: go to the next one without it
                try{
                    ready=false;
                    var got=await Call("Target.attachToTarget",Args("targetId",target,"flatten",true),false);
                    if(page!=target)spent.Clear();
                    else if(session!=null)spent.Add(session);
                    session=(string)got["sessionId"];page=target;
                    await Call("Page.enable",null,true);
                    // The size the worker's client gives the page too, so a point in the picture is
                    // the same point on the page whether or not a task is running.
                    await Call("Emulation.setDeviceMetricsOverride",Args("width",DeskRules.ViewWidth,"height",DeskRules.ViewHeight,
                        "deviceScaleFactor",1,"mobile",false),true);
                    await Call("Emulation.setFocusEmulationEnabled",Args("enabled",true),true);
                    ready=true;
                    Tell();
                    // Not before: ending the session of a page that shows a question answers it "no".
                    foreach(var old in spent){Unanswered(old);Later(Call("Target.detachFromTarget",Args("sessionId",old),false));}
                    spent.Clear();
                    if(watching)await StartPictures();
                }catch(InvalidOperationException){
                    // The page closed while we attached: the one before it, if any.
                    pages.Remove(target);
                    if(page==target)Lost();
                    if(want==target)want=pages.LastOrDefault();
                }catch(TimeoutException){
                    if(!ready && want==target && ++late==MostTries)break;
                }
            }
        }
        finally{following=false;}
    }

    // One call to the browser, or to the followed page. Throws InvalidOperationException
    // when the browser refuses or is gone, TimeoutException when it does not answer.
    public async Task<Dictionary<string,object>> Call(string method,Dictionary<string,object> args,bool onPage){
        if(!Open)throw new InvalidOperationException(DeskRules.ClosedWords);
        string to=session;
        if(onPage && to==null)throw new InvalidOperationException("The desk has no page open.");
        int id=++next;
        var message=new Dictionary<string,object>{{"id",id},{"method",method},{"params",args??new Dictionary<string,object>()}};
        if(onPage)message["sessionId"]=to;
        var call=new Pending{Session=onPage?to:null};
        var done=call.Done;
        waiting[id]=call;
        var bytes=Encoding.UTF8.GetBytes(json.Serialize(message));
        await sending.WaitAsync();
        try{
            await socket.SendAsync(new ArraySegment<byte>(bytes),WebSocketMessageType.Text,true,closing.Token);
        }catch(Exception e){
            waiting.Remove(id);
            if(e is WebSocketException || e is OperationCanceledException || e is ObjectDisposedException || e is IOException)
                throw new InvalidOperationException(DeskRules.ClosedWords);
            throw;
        }finally{sending.Release();}
        if(await Task.WhenAny(done.Task,Task.Delay(AnswerMs))!=done.Task){
            waiting.Remove(id);
            throw new TimeoutException("The desk's browser did not answer.");
        }
        return await done.Task;
    }
    // A call nobody waits for: input and acknowledgements, in the order they were made.
    public void Post(string method,Dictionary<string,object> args){
        if(!Open || session==null)return;
        Later(Call(method,args,true));
    }

    // Ask the followed page for pictures no wider than `width`, and keep asking as the desk changes page.
    public async Task Watch(int width,int quality,int every){
        pictureWidth=width;pictureQuality=quality;pictureEvery=every;
        if(watching && session!=null){
            try{await Call("Page.stopScreencast",null,true);}catch(InvalidOperationException){}
        }
        watching=true;
        Again();
        if(session!=null)await StartPictures();
    }
    async Task StartPictures(){
        await Call("Page.startScreencast",Args("format","jpeg","quality",pictureQuality,"maxWidth",pictureWidth,
            "maxHeight",pictureWidth*DeskRules.ViewHeight/DeskRules.ViewWidth,"everyNthFrame",pictureEvery),true);
    }
    // One picture now, `scale` of full size: a page that is not changing sends no stream.
    public async Task<byte[]> Picture(double scale,int quality){
        var got=await Call("Page.captureScreenshot",Args("format","jpeg","quality",quality,"clip",
            Args("x",0,"y",0,"width",DeskRules.ViewWidth,"height",DeskRules.ViewHeight,"scale",scale)),true);
        return Convert.FromBase64String((string)got["data"]);
    }
    // Whether a page of this browser has had this address since the link was made.
    public bool Had(string address){
        string a=DeskProof.Address(address);
        return a!="" && seen.Contains(a);
    }
    // A script's value, read apart from the page's own scripts: it sees the page's
    // elements and text, and nothing the page did to the browser's functions.
    public async Task<string> ReadApart(string expression){
        var tree=await Call("Page.getFrameTree",null,true);
        var frame=Part(Part(tree,"frameTree")??new Dictionary<string,object>(),"frame");
        string id=frame==null?null:Word(frame,"id");
        if(id==null)throw new InvalidOperationException("The desk has no page open.");
        var world=await Call("Page.createIsolatedWorld",Args("frameId",id,"worldName","jump-master-desk"),true);
        var got=await Call("Runtime.evaluate",Args("expression",expression,"contextId",world["executionContextId"],"returnByValue",true),true);
        var result=Part(got,"result");
        object v;
        return result!=null && result.TryGetValue("value",out v) && v!=null?Convert.ToString(v,CultureInfo.InvariantCulture):"";
    }
    public async Task<string> Read(string expression){
        var got=await Call("Runtime.evaluate",Args("expression",expression,"returnByValue",true),true);
        var result=Part(got,"result");
        object v;
        return result!=null && result.TryGetValue("value",out v) && v!=null?Convert.ToString(v,CultureInfo.InvariantCulture):"";
    }
    public Task Go(string url){return Call("Page.navigate",Args("url",url),true);}

    // The text of the page a desk named as its source, or null when it does not open in time. `enough`:
    // whether that text answers. A results page writes its facts after it has loaded, so one that had
    // to be opened again is read until they are there or the time is up.
    public async Task<string> SourceText(string source,int most,Func<string,bool> enough){
        string page=DeskProof.Address(source), text=null;
        bool opened=DeskProof.Address(Address)!=page;
        string left=Address;
        if(opened)await Go(source);
        var clock=Stopwatch.StartNew();
        while(true){
            // Opened just now, it may have been renamed by its site already. The page that was there before is not it.
            Func<bool> here=()=>DeskProof.Address(Address)==page || (opened && Address!=left && DeskProof.Renamed(source,Address));
            bool there=here();
            if(there && await ReadApart("document.readyState")=="complete"){
                text=await ReadApart(DeskProof.ReadText);
                there=here();   // a page may send its reader on while it is read: then this is another page's text
                if(!there)text=null;
                else if(!opened || enough(text))return text;
            }
            if(clock.ElapsedMilliseconds>most)return text;
            await Task.Delay(there && text!=null?500:100);
        }
    }

    // ---- the person's own input during a takeover
    // A press lasts until its release and a move with a button down is a drag, as with a real pointer.
    public DateTime Touched;   // the person's last press or key; a pointer passing over the page is neither
    public void Mouse(string type,double x,double y,string button,int buttons,int clicks,int modifiers){
        if(type!="mouseMoved" || buttons!=0)Touched=DateTime.UtcNow;
        if(type=="mouseMoved" && button=="none")button=(buttons&1)!=0?"left":(buttons&2)!=0?"right":(buttons&4)!=0?"middle":"none";
        Post("Input.dispatchMouseEvent",Args("type",type,"x",x,"y",y,"button",button,"buttons",buttons,"clickCount",clicks,"modifiers",modifiers));
    }
    public void Wheel(double x,double y,double dy,int modifiers){
        Post("Input.dispatchMouseEvent",Args("type","mouseWheel","x",x,"y",y,"deltaX",0,"deltaY",dy,"modifiers",modifiers));
    }
    public void Key(bool down,int vk,string key,string code,string text,int modifiers,string command){
        Touched=DateTime.UtcNow;
        var a=Args("type",!down?"keyUp":text!=null?"keyDown":"rawKeyDown","windowsVirtualKeyCode",vk,"key",key,"code",code,"modifiers",modifiers);
        if(down && text!=null)a["text"]=text;
        if(down && command!=null)a["commands"]=new[]{command};
        Post("Input.dispatchKeyEvent",a);
    }
    public void Type(string text){
        Touched=DateTime.UtcNow;
        if(!String.IsNullOrEmpty(text))Post("Input.insertText",Args("text",text));
    }

    public void Close(){
        closed=true;
        closing.Cancel();
        try{socket.Abort();}catch(ObjectDisposedException){}
        socket.Dispose();
    }
}
