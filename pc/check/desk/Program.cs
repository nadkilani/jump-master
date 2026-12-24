using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

// Scripted cases for a desk's rules, browser and link (pc/features/DeskBrowser.cs) and for the table
// the desks make and its two files (pc/features/DeskSheet.cs). C# 5, like the app.
// With a browser's path as the first argument it starts that browser the way the app does and drives
// it through the link: the live picture, the clicks and keys of a takeover, a page's own dialog, a
// new tab, and closing. Prints one line per failure and "desk link: N checks passed" when all pass.
static class Program {
    static int checks, failures;
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }

    // Awaits here come back to one thread, as they do on the app's UI thread: the link is written for that.
    sealed class OneThread:SynchronizationContext {
        readonly Queue<KeyValuePair<SendOrPostCallback,object>> work=new Queue<KeyValuePair<SendOrPostCallback,object>>();
        public override void Post(SendOrPostCallback d,object state){
            lock(work){work.Enqueue(new KeyValuePair<SendOrPostCallback,object>(d,state));Monitor.Pulse(work);}
        }
        public void Run(Task until){
            while(!until.IsCompleted){
                KeyValuePair<SendOrPostCallback,object> next;
                lock(work){
                    if(work.Count==0){Monitor.Wait(work,50);continue;}
                    next=work.Dequeue();
                }
                next.Key(next.Value);
            }
        }
    }

    static void Rules(){
        Expect(DeskRules.Lines(" Acme \r\n\r\nGlobex\n").SequenceEqual(new[]{"Acme","Globex"}),"lines");
        Expect(DeskRules.TaskFor(" Find the price ","Acme")=="Find the price\n\nDo this for: Acme" && DeskRules.TaskFor("Find it","")=="Find it","task for a line");
        Expect(DeskRules.Problem("",new string[0])!=null && DeskRules.Problem("Find it",new string[0])==null,"an empty task");
        Expect(DeskRules.Problem("Find it",Enumerable.Repeat("x",DeskRules.MostLines+1).ToArray())!=null,"too many lines");
        Expect(DeskRules.Problem("Find it",new[]{new string('x',DeskRules.LineChars+1)})!=null,"a long line");
        Expect(DeskRules.Problem(new string('x',DeskRules.TaskChars+1),new string[0])!=null,"a long task");
        // A step that asks first keeps its lines, and a cut is said on a line of its own.
        Expect(DeskRules.Review(" press  #2\r\n\r\nVisible fields\nTo:  Ann \n",null)=="press #2\n\nVisible fields\nTo: Ann","the lines of a review: "+DeskRules.Review(" press  #2\r\n\r\nVisible fields\nTo:  Ann \n",null));
        Expect(DeskRules.Review(new string('x',601),null)==new string('x',600)+"\n(cut)" && DeskRules.Review(new string('x',600),"").Length==600 && DeskRules.Review(null,null)=="","a long review");
        // The destination first, unless a field or the step holds it whole.
        Expect(DeskRules.Review("press #2\n\nVisible fields\nTo: a@b.example","To \u00B7 a@b.example").StartsWith("press #2") && DeskRules.Review("open \"https://a.example\"","Opens \u00B7 https://a.example").StartsWith("open"),"a destination that shows is not said twice");
        Expect(DeskRules.Review("press #2\nTo: a@b.example.evil","To \u00B7 a@b.example")=="To \u00B7 a@b.example\npress #2\nTo: a@b.example.evil" &&
            DeskRules.Review(new string('x',600),"To \u00B7 y").StartsWith("To \u00B7 y\nxxx") && DeskRules.Review(new string('x',600),"To \u00B7 y").Length==600+"\n(cut)".Length,"a destination that does not show comes first");
        // The line above Start desks: rounds of desks at once, each up to its minutes.
        Expect(DeskRules.Total(5,3,10)=="5 lines, 3 at a time, up to 10 minutes each. This can take up to 20 minutes.",DeskRules.Total(5,3,10));
        Expect(DeskRules.Total(0,3,10)=="1 desk, up to 10 minutes." && DeskRules.Total(1,5,30)=="1 desk, up to 30 minutes.",DeskRules.Total(0,3,10));
        Expect(DeskRules.Total(3,5,5)=="3 lines, 3 at a time, up to 5 minutes each.",DeskRules.Total(3,5,5));
        Expect(DeskRules.Total(40,1,15).EndsWith("up to 600 minutes."),DeskRules.Total(40,1,15));
        Expect(DeskRules.YourTurn("Desk 2")=="Your turn. Click and type in Desk 2." &&
            DeskRules.BrowserClosed("Hooli")=="Hooli's browser closed. Run it again.","the next step in a desk's words");
        // A desk that waits for the person says for what, and one that nobody answered says what was not done.
        Expect(DeskRules.InRow(DeskRules.Ok).StartsWith("Waits for your OK. ") && DeskRules.InRow(DeskRules.Answer).StartsWith("Waits for your answer. "),"a row that waits");
        Expect(DeskRules.GoesOn("Why.",30.2)=="Why. Goes on in 31 s." && DeskRules.GoesOn("Why.",0.4)=="Why. Goes on now." && DeskRules.GoesOn("Why.",-9)=="Why. Goes on now.","a wait for the key's limit");
        Expect(DeskRules.Calls("Acme",DeskRules.Ok,0)=="Acme waits for your OK." && DeskRules.Calls("Acme",DeskRules.Ok,2)=="Acme and 2 more wait for you.","the line over the table");
        Expect(DeskRules.Wait(600)=="10 minutes" && DeskRules.Wait(45)=="45 seconds","how long a question waits");
        Expect(DeskRules.NobodyAnswered("pressing Buy",45)=="Nobody answered in 45 seconds, so this step was not done: pressing Buy. Run it again." &&
            DeskRules.NobodyAnswered("",45)=="Nobody answered in 45 seconds, so this step was not done. Run it again.","a step nobody answered for");
        // Every end after a step the person allowed says that running the desk again may repeat it, before it says to.
        const string repeats="You allowed 1 step before that. Running it again may repeat it.";
        foreach(var end in new[]{
            new[]{DeskRules.NobodyAnswered("pressing Buy",45),"Nobody answered in 45 seconds, so this step was not done: pressing Buy. "+repeats},
            new[]{DeskRules.BrowserClosed("Hooli"),"Hooli's browser closed. "+repeats},
            new[]{DeskRules.StepsOutWords,"It used all the steps it may take before it had an answer. "+repeats+" Run it again, or ask it for less."},
            new[]{DeskRules.StaleWords,"The page changed under a step. "+repeats+" Run this desk again."},
            new[]{DeskRules.EndedEarlyWords,"The desk's task ended early. "+repeats+" Check that the runtime folder is intact, then run it again."},
            new[]{"Stopped at your usage limit. Allow more on the home screen, then run it again.","Stopped at your usage limit. "+repeats+" Allow more on the home screen, then run it again."},
            new[]{"Time limit reached after 10 minutes. 2 steps ran: a; b. The rest of the task did not run.","Time limit reached after 10 minutes. 2 steps ran: a; b. The rest of the task did not run. "+repeats},
            new[]{DeskRules.NotRun,DeskRules.NotRun+" "+repeats},new[]{"c_1 ok=false gone","c_1 ok=false gone. "+repeats},
            new[]{"","You allowed 1 step. Running it again may repeat it."},new[]{null,"You allowed 1 step. Running it again may repeat it."}})
            Expect(DeskRules.MayRepeat(end[0],1)==end[1] && DeskRules.MayRepeat(end[0],0)==(end[0]??""),"an end after an allowed step: "+DeskRules.MayRepeat(end[0],1));
        Expect(DeskRules.MayRepeat("It ended.",3)=="It ended. You allowed 3 steps before that. Running it again may repeat them.","an end after 3 allowed steps");
        // The kind of step, never what it types. A line that has not exactly the brain's form gives no name.
        foreach(var c in new[]{
            new[]{"type #3 \"hunter2\" (field \"Password\")","typing into Password"},
            new[]{"type #3 \"a \\\"hunter2\\\" (field \\\"x\\\")\" (field \"Password\" in dialog \"Sign in\")","typing into Password"},
            new[]{"type #3 \"a \\\"hunter2\\\"\" (target is field \"Password\" in dialog \"Sign in\") (held: shift)","typing into Password"},
            new[]{"type #3 \"a\" (field \"hunter2\") b\" (field \"Password\")","typing"},
            new[]{"type \"a\" (field \"hunter2\")","typing"},new[]{"type hunter2","typing"},new[]{"type #3 \"hunter2\"","typing"},
            new[]{"type #3 \"hunter2\" (field \"Note hunter2\")","typing"},new[]{"type #3 \"hunter2 for Ann\" (field \"Ann\")","typing"},
            new[]{"type #3 \"hunter2\" (field in \"Sign in\")","typing"},
            new[]{"press #2 (button \"Send\")","pressing Send"},new[]{"click 412 318 (target is button \"Pay\\nnow\" (a price))","pressing Pay now"},
            new[]{"press space (button \"Delete \\\"A\\\"\") (may already have run before you changed the task)","pressing a button"},
            new[]{"press #2 (button \"Search for hunter2\")","pressing a button"},new[]{"press #2 (link \"hunter2\")","pressing a button"},
            new[]{"type #3 \"x\" (field \"Search for hunter2\")","typing"},new[]{"type #3 \"my password\" (field \"Password\")","typing"},
            new[]{"press #2 (button \"Sign in\")","pressing Sign in"},new[]{"type #3 \"hunter2\" (field \"E-mail address\")","typing into E-mail address"},
            new[]{"press h","" },new[]{"press return (field \"hunter2\")",""},new[]{"press #4 (field \"hunter2\")",""},new[]{"open \"https://a.example/?q=hunter2\"",""},
            new[]{"drag 1 2 3 4",""},new[]{"",""},new[]{null,""}})
            Expect(DeskRules.StepKind(c[0])==c[1] && !DeskRules.StepKind(c[0]).Contains("hunter2"),c[0]+" is said as "+DeskRules.StepKind(c[0]));
        // A press counts for a question that was there, and stood still, for a second. The window keeps still under a press.
        Expect(!DeskRules.MayAllow(0,9) && !DeskRules.MayAllow(9,0) && !DeskRules.MayAllow(0.99,0.99) && DeskRules.MayAllow(1,1),"when Allow once counts");
        Expect(!DeskRules.Moved(0,17,36) && !DeskRules.Moved(-17,-17,36) && DeskRules.Moved(0,18,36) && DeskRules.Moved(-18,0,36),"when a button counts as moved");
        Expect(!DeskRules.MayMove(true,9) && !DeskRules.MayMove(false,0.99) && DeskRules.MayMove(false,1),"when the window may move by itself");
        Expect(DeskRules.Plain("Stopped after 15 turns without finishing")==DeskRules.StepsOutWords && DeskRules.Plain("Stopped after 1 turn without finishing")==DeskRules.StepsOutWords &&
            !DeskRules.StepsOutWords.Contains("turn") && DeskRules.Plain("task stopped")=="task stopped" && DeskRules.Plain(null)==null,"the brain's turns in the window's words");
        // A step that failed on the way to an answer is the model's to get past (seen with a real
        // model: a press refused as stale while the page loaded, then the answer). It ends a desk
        // only when no answer came.
        string fault="c_000000000003 ok=false stale_target", other="c_000000000012 ok=false background_focus: focusing would steal the foreground";
        Expect(DeskRules.StepFault(fault) && DeskRules.StepFault(other) && !DeskRules.StepFault("Stopped after 30 turns without finishing") &&
            !DeskRules.StepFault("task stopped") && !DeskRules.StepFault("the step c_1 ok=false") && !DeskRules.StepFault(null),"a step's result told from a task's end");
        Expect(DeskRules.Ending(true,0,"",fault,"Capital: Tokyo")==null,"an answer after a refused step is the desk's answer");
        Expect(DeskRules.Ending(true,0,"",fault,"")==DeskRules.StaleWords && DeskRules.Ending(false,0,"",fault,"")==DeskRules.StaleWords,"no answer after a stale step");
        Expect(DeskRules.Ending(false,0,"",other,"")==other,"another step's fault is said as it came");
        Expect(DeskRules.Ending(true,0,"Stopped at your usage limit.",fault,"Capital: Tokyo")=="Stopped at your usage limit.","the task's own problem comes first");
        Expect(DeskRules.Ending(false,0,"","","")==DeskRules.EndedEarlyWords && DeskRules.Ending(true,1,"","","Capital: Tokyo")==DeskRules.EndedEarlyWords,"a task that ended early");
        Expect(DeskRules.Ending(true,0,"","","")==null && DeskRules.Ending(true,0,"","","Capital: Tokyo")==null,"a finished task");
        Expect(DeskRules.Endpoint("9222\n/devtools/browser/0a1b-2c3d\n")=="ws://127.0.0.1:9222/devtools/browser/0a1b-2c3d","the port file");
        foreach(var bad in new[]{"","9222","0\n/devtools/browser/a","70000\n/devtools/browser/a","9222\n/devtools/page/a","9222\n/devtools/browser/a/b",
            "9222\n@evil.example/devtools/browser/a","-1\n/devtools/browser/a","9222\n/devtools/browser/"})
            Expect(DeskRules.Endpoint(bad)==null,"a port file that is not a browser's: "+bad.Replace("\n","\\n"));
        foreach(var bad in new[]{"ws://localhost:9222/devtools/browser/a","ws://127.0.0.1:9222/devtools/browser/a\n","wss://127.0.0.1:9222/devtools/browser/a",
            "ws://127.0.0.1:9222/devtools/browser/a?x","ws://127.0.0.1:99999/devtools/browser/a","ws://127.0.0.2:9222/devtools/browser/a",null})
            Expect(!DeskRules.EndpointOk(bad),"an address that is not this PC's browser: "+bad);
        Expect(DeskRules.Address("example.com/a")=="https://example.com/a","an address without its scheme");
        Expect(DeskRules.Address("http://example.com")=="http://example.com/","an address with its scheme");
        Expect(DeskRules.Address("price of tea")=="https://duckduckgo.com/?q=price%20of%20tea","words to search for");
        Expect(DeskRules.Address("file:///c:/x").StartsWith("https://duckduckgo.com/?q=") && DeskRules.Address("javascript:alert(1)").StartsWith("https://duckduckgo.com/?q="),"an address that is not a web address is searched for, never opened");
        Expect(DeskRules.Address(" ")==null,"an empty address");
        string key,code,text;
        Expect(DeskRules.Key(13,out key,out code,out text) && key=="Enter" && text=="\r","Enter");
        Expect(DeskRules.Key(37,out key,out code,out text) && key=="ArrowLeft" && text==null,"an arrow key");
        Expect(!DeskRules.Key(65,out key,out code,out text),"a letter is text, not a key");
        Expect(DeskRules.Command(65)=="selectAll" && DeskRules.Command(90)=="undo" && DeskRules.Command(66)==null,"editing commands");
        double px,py;
        Expect(DeskRules.PagePoint(320,200,640,400,out px,out py) && px==640 && py==400,"a point in the picture");
        Expect(!DeskRules.PagePoint(700,10,640,400,out px,out py) && !DeskRules.PagePoint(1,1,0,0,out px,out py),"a point outside the picture");
        Expect(DeskRules.Clock(75.9)=="1:15" && DeskRules.Clock(-3)=="0:00" && DeskRules.Clock(3600)=="60:00","the clock");
        var table=new List<string[]>{new[]{"Desk","Result"},new[]{"1","=SUM(1,2)"},new[]{"2","said \"hi\"\nthen left"},new[]{"3","@x"},new[]{"4","-1"},new[]{"5","+1"},new[]{"6",null}};
        Expect(DeskRules.Csv(table)=="\"Desk\",\"Result\"\r\n\"1\",\"'=SUM(1,2)\"\r\n\"2\",\"said \"\"hi\"\"\nthen left\"\r\n\"3\",\"'@x\"\r\n\"4\",\"'-1\"\r\n\"5\",\"'+1\"\r\n\"6\",\"\"\r\n","the CSV table");
        Expect(DeskRules.Tabbed(table.Take(3))=="Desk\tResult\r\n1\t'=SUM(1,2)\r\n2\tsaid \"hi\" then left","the pasted table");
        Expect(DeskRules.ProfileName(Guid.NewGuid().ToString("N")) && !DeskRules.ProfileName("..") && !DeskRules.ProfileName("Default") && !DeskRules.ProfileName(null),"a profile's folder name");
        Expect(!DeskBrowser.Remove(Path.Combine(Path.GetTempPath(),"not-a-desk")),"only a profile folder is deleted");
        // A process of the browser that ends last writes its folder again after it was deleted.
        string late=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(late);
        var removed=Task.Run(()=>DeskBrowser.Remove(late));
        for(int i=0;i<400 && Directory.Exists(late);i++)Thread.Sleep(5);
        Directory.CreateDirectory(Path.Combine(late,"Default"));
        Expect(removed.Result && !Directory.Exists(late),"a profile that comes back is deleted again");
        var args=DeskRules.BrowserArgs("/tmp/p");
        Expect(args.Contains("--headless=new") && args.Contains("--remote-debugging-port=0") && args.Contains("\"--user-data-dir=/tmp/p\"") &&
            !args.Any(a=>a.Contains("remote-allow-origins") || a.Contains("remote-debugging-address")),"the browser's command line");
    }

    static async Task<bool> Until(Func<bool> done,int ms){
        var clock=Stopwatch.StartNew();
        while(!done()){
            if(clock.ElapsedMilliseconds>ms)return false;
            await Task.Delay(50);
        }
        return true;
    }
    static async Task<bool> Reads(DeskLink link,string expression,string want,int ms){
        var clock=Stopwatch.StartNew();
        string got=null;
        while(true){
            try{got=await link.Read(expression);if(got==want)return true;}
            catch(InvalidOperationException e){got=e.Message;}
            if(clock.ElapsedMilliseconds>ms){Console.WriteLine("   "+expression+" is "+got+", not "+want);return false;}
            await Task.Delay(100);
        }
    }
    const string Page="data:text/html,<title>Desk check</title><body style='margin:0;background:%23fff'>"+
        "<button id=b style='position:fixed;left:100px;top:100px;width:200px;height:60px' onclick='n.textContent=+n.textContent+1'>Count</button>"+
        "<input id=f style='position:fixed;left:100px;top:200px;width:300px;height:40px' onkeydown=\"if(event.key=='Enter')e.textContent='entered'\">"+
        "<p id=n style='position:fixed;left:400px;top:100px'>0</p><p id=e style='position:fixed;left:400px;top:200px'>waiting</p>"+
        "<p id=s style='position:fixed;left:0;top:300px'></p><p id=t style='position:fixed;left:0;top:400px'>0</p>"+
        "<script>s.textContent=innerWidth+'x'+innerHeight;onmousemove=function(v){t.textContent=v.clientX+','+v.clientY}</script>";

    // Made-up pages on this computer: a path, the status it is sent with and what it holds.
    sealed class Site:IDisposable {
        readonly System.Net.HttpListener listener=new System.Net.HttpListener();
        public readonly string Url;
        public Site(Func<string,KeyValuePair<int,string>> page){
            var free=new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback,0);
            free.Start();Url="http://127.0.0.1:"+((System.Net.IPEndPoint)free.LocalEndpoint).Port+"/";free.Stop();
            listener.Prefixes.Add(Url);listener.Prefixes.Add(Url.Replace("127.0.0.1","localhost"));listener.Start();
            Task.Run(delegate{
                try{
                    while(true){
                        var asked=listener.GetContext();
                        string path=asked.Request.Url.AbsolutePath;
                        var answer=path=="/favicon.ico"?Sent(404,""):page(path);
                        var bytes=System.Text.Encoding.UTF8.GetBytes(answer.Value);
                        asked.Response.StatusCode=answer.Key;asked.Response.ContentType="text/html; charset=utf-8";
                        asked.Response.OutputStream.Write(bytes,0,bytes.Length);asked.Response.Close();
                    }
                }catch(Exception){}   // closed
            });
        }
        public void Dispose(){listener.Close();}
    }
    static string PortOf(string path){return path.Substring(path.LastIndexOf('/')+1);}
    static KeyValuePair<int,string> Sent(int status,string html){return new KeyValuePair<int,string>(status,html);}

    // A made-up browser that has page A and opens others when told to. It leaves the first `Deaf` calls of `Method` to
    // the page `On` unanswered, or refuses them. Each attachment has a session of its own, as in a real browser.
    sealed class SlowBrowser:IDisposable {
        readonly System.Net.HttpListener listener=new System.Net.HttpListener();
        readonly SemaphoreSlim sending=new SemaphoreSlim(1,1);
        System.Net.WebSockets.WebSocket socket;
        int sessions;
        public readonly string Endpoint;
        public readonly string On, Method;
        public readonly int Deaf;
        public volatile int Asked;
        public bool Refuses;
        public Func<int,Task> AsAsked=n=>Task.FromResult(0);   // what else happens at the n-th of those calls
        public string Typed="", Filmed="", Left="";            // the pages keys went to, that were asked for pictures and whose session was ended
        public SlowBrowser(string on,string method,int deaf){
            On=on;Method=method;Deaf=deaf;
            var free=new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback,0);
            free.Start();int port=((System.Net.IPEndPoint)free.LocalEndpoint).Port;free.Stop();
            Endpoint="ws://127.0.0.1:"+port+"/devtools/browser/11111111-2222-3333-4444-555555555555";
            listener.Prefixes.Add("http://127.0.0.1:"+port+"/");listener.Start();
            Task.Run(async delegate{
                try{
                    var asked=await listener.GetContextAsync();
                    socket=(await asked.AcceptWebSocketAsync(null)).WebSocket;
                    var buffer=new byte[65536];
                    while(true){
                        var got=await socket.ReceiveAsync(new ArraySegment<byte>(buffer),CancellationToken.None);
                        if(got.MessageType==System.Net.WebSockets.WebSocketMessageType.Close)return;
                        await Answer(System.Text.Encoding.UTF8.GetString(buffer,0,got.Count));
                    }
                }catch(Exception){}   // closed
            });
        }
        static string Of(string text,string key){return System.Text.RegularExpressions.Regex.Match(text,"\""+key+"\":\"?([^\",}]*)").Groups[1].Value;}
        async Task Answer(string call){
            string method=Of(call,"method"), page=method=="Target.attachToTarget"?Of(call,"targetId"):Of(call,"sessionId").Split(' ')[0];
            if(method=="Input.dispatchKeyEvent")Typed+=page;
            if(method=="Page.startScreencast")Filmed+=page;
            if(method=="Target.detachFromTarget")Left+=page;
            if(method==Method && page==On){
                int n=++Asked;
                await AsAsked(n);
                if(n<=Deaf){
                    if(Refuses)await Send("{\"id\":"+Of(call,"id")+",\"error\":{\"message\":\"no such page\"}}");
                    return;
                }
            }
            await Send("{\"id\":"+Of(call,"id")+",\"result\":{"+(method=="Target.attachToTarget"?"\"sessionId\":\""+page+" "+(++sessions)+"\"":
                method=="Runtime.evaluate"?"\"result\":{\"value\":\""+page+"\"}":"")+"}}");
            if(method=="Target.setDiscoverTargets")await Opens("A");
        }
        public Task Opens(string page){
            return Send("{\"method\":\"Target.targetCreated\",\"params\":{\"targetInfo\":{\"targetId\":\""+page+
                "\",\"type\":\"page\",\"url\":\"https://example.com/"+page+"\"}}}");
        }
        async Task Send(string text){
            await sending.WaitAsync();
            try{
                await socket.SendAsync(new ArraySegment<byte>(System.Text.Encoding.UTF8.GetBytes(text)),System.Net.WebSockets.WebSocketMessageType.Text,true,CancellationToken.None);
            }finally{sending.Release();}
        }
        public void Dispose(){listener.Close();}
    }
    // Page B opens; the link must end on the page `ends`, or give B up after three tries (`ends` is null).
    static async Task Follows(SlowBrowser browser,bool watched,string ends,string what,Func<DeskLink,Task> then=null){
        using(browser){
            var link=await DeskLink.Connect(browser.Endpoint);
            try{
                if(watched)await link.Watch(480,50,1);
                await browser.Opens("B");
                if(ends==null){
                    Expect(await Until(()=>browser.Asked==3,30000),what+": it asked three times, not "+browser.Asked);
                    await Task.Delay(DeskLink.AnswerMs+700);
                    Expect(link.Open && !link.HasPage && browser.Asked==3,what+": it stopped then, after "+browser.Asked);
                }else await On(link,browser,ends,what);
                if(then!=null)await then(link);
            }finally{link.Close();}
        }
    }
    static async Task On(DeskLink link,SlowBrowser browser,string page,string what){
        string read=null;
        var clock=Stopwatch.StartNew();
        while(clock.ElapsedMilliseconds<30000 && (read!=page || !link.HasPage || link.Address!="https://example.com/"+page || browser.Asked==0)){
            await Task.Delay(50);
            try{read=link.HasPage?await link.Read("page"):null;}catch(InvalidOperationException){}catch(TimeoutException){}
        }
        Expect(read==page && link.HasPage,what+": it reads "+(read??"no page")+" and not "+page+", after "+browser.Asked);
    }
    static async Task Slow(){
        int had=DeskLink.AnswerMs;DeskLink.AnswerMs=1500;
        try{
            var closes=new SlowBrowser("B","Target.attachToTarget",1){Refuses=true};
            var third=new SlowBrowser("B","Page.enable",99);third.AsAsked=n=>n==3?third.Opens("C"):Task.FromResult(0);
            var pictures=new SlowBrowser("B","Page.startScreencast",99);pictures.AsAsked=n=>n==1?pictures.Opens("C"):Task.FromResult(0);
            var later=new SlowBrowser("B","Page.enable",3);
            var never=new SlowBrowser("B","Target.attachToTarget",99);
            await Task.WhenAll(
                Follows(new SlowBrowser("B","Page.enable",0),true,"B","a page that answers"),
                Follows(new SlowBrowser("B","Target.attachToTarget",1),true,"B","attaching was not answered"),
                Follows(new SlowBrowser("B","Page.enable",1),true,"B","a new page did not answer"),
                Follows(new SlowBrowser("B","Emulation.setDeviceMetricsOverride",2),false,"B","a new page did not answer twice"),
                Follows(new SlowBrowser("A","Page.stopScreencast",1),true,"B","the page that is left did not answer"),
                Follows(new SlowBrowser("B","Page.startScreencast",1),true,"B","the pictures did not start"),
                Follows(closes,true,"A","a page that closed at once"),
                Follows(third,true,"C","another page opened at the last try"),
                Follows(pictures,true,"C","another page opened while the pictures did not start"),
                Follows(later,false,null,"a page that is silent for long",async link=>{
                    link.Key(true,13,"Enter","Enter","\r",0,null);
                    Expect(await Until(()=>later.Typed!="",10000) && later.Typed=="B","a person's keys still go to a page that is silent, not to "+later.Typed);
                    await link.Watch(1280,80,1);
                    await On(link,later,"B","a page that answers later is asked for again when somebody watches");
                    Expect(later.Left=="BBB","the sessions it did not need are ended, not "+later.Left);
                }),
                Follows(never,true,null,"a page that cannot be attached",async link=>{
                    link.Key(true,13,"Enter","Enter","\r",0,null);
                    await link.Watch(1280,80,1);
                    Expect(await Until(()=>never.Filmed=="AA",10000) && never.Typed=="A","keys and pictures stay with the same page: "+never.Typed+", "+never.Filmed);
                }));
        }finally{DeskLink.AnswerMs=had;}
    }

    // A page shows a question that the worker's client holds for the person. A second link that attaches to the page
    // meanwhile, and may get no answer for it at first, must not answer the question by asking again or by leaving.
    static async Task Held(string endpoint){
        int had=DeskLink.AnswerMs;
        var holder=await DeskLink.Connect(endpoint);
        try{
            var where=DeskLink.Args("targetId",(await holder.Call("Target.createTarget",DeskLink.Args("url",
                "data:text/html,<title>asked</title><script>setTimeout(function(){document.title=confirm('Send it?')?'yes':'no'},1500)</script>"),false))["targetId"]);
            Func<Task<string>> title=async delegate{return (string)((Dictionary<string,object>)(await holder.Call("Target.getTargetInfo",where,false))["targetInfo"])["title"];};
            Expect(await Until(()=>holder.HasPage && holder.Address.Contains("asked"),1400),"the page with a question is attached before it asks");
            await Task.Delay(2000);
            DeskLink.AnswerMs=700;
            try{
                var second=await DeskLink.Connect(endpoint);
                await Task.Delay(1500);
                second.Close();
            }catch(InvalidOperationException){}   // it had no page to show, and left
            await Task.Delay(300);
            string before=await title();
            Expect(before=="asked","a second link leaves a page's question open, not answered "+before);
            holder.Post("Page.handleJavaScriptDialog",DeskLink.Args("accept",true));
            for(int k=0;k<30 && await title()!="yes";k++)await Task.Delay(100);
            Expect(await title()=="yes","the holder's own answer still counts, not "+await title());
            await holder.Call("Target.closeTarget",where,false);
        }finally{DeskLink.AnswerMs=had;holder.Close();}
    }
    static async Task Browser(string exe,string extra){
        string folder=Path.Combine(Path.GetTempPath(),"jump-master-desk-check");
        var clock=Stopwatch.StartNew();
        // No page here reaches another computer: the check services' frames are named and never loaded.
        var browser=await DeskBrowser.Start(exe,folder,120,(extra+" \"--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE localhost\" --no-proxy-server").Trim());
        DeskLink link=null;
        string profile=browser.Profile;
        try{
            long ready=clock.ElapsedMilliseconds;
            Expect(DeskRules.EndpointOk(browser.Endpoint) && browser.Running && Directory.Exists(profile),"the browser started with a profile of its own");
            link=await DeskLink.Connect(browser.Endpoint);
            Expect(link.Open && link.HasPage,"the link has the browser's page");
            int frames=0;byte[] last=null;
            link.Frame+=bytes=>{frames++;last=bytes;};
            await link.Watch(480,50,1);
            await link.Go(Page);
            Expect(await Reads(link,"document.title","Desk check",15000),"the page opened");
            Expect(await Reads(link,"s.textContent","1280x800",3000),"the page is 1280 by 800");
            Expect(await Until(()=>link.Address.StartsWith("data:text/html,<title>Desk check"),5000),"the link knows the page's address");
            link.Mouse("mouseMoved",640,400,"none",0,0,0);
            Expect(await Reads(link,"t.textContent","640,400",5000),"the pointer moved on the page");
            link.Mouse("mousePressed",200,130,"left",1,1,0);link.Mouse("mouseReleased",200,130,"left",0,1,0);
            Expect(await Reads(link,"n.textContent","1",5000),"a click reached the page");
            link.Mouse("mousePressed",150,220,"left",1,1,0);link.Mouse("mouseReleased",150,220,"left",0,1,0);
            link.Type("Ada");
            Expect(await Reads(link,"f.value","Ada",5000),"typed text reached the page");
            link.Key(true,13,"Enter","Enter","\r",0,null);link.Key(false,13,"Enter","Enter",null,0,null);
            Expect(await Reads(link,"e.textContent","entered",5000),"Enter reached the page");
            link.Key(true,65,"a","KeyA",null,2,"selectAll");link.Key(false,65,"a","KeyA",null,2,null);
            Expect(await Reads(link,"String(f.selectionEnd-f.selectionStart)","3",5000),"select all reached the page");
            link.Key(true,8,"Backspace","Backspace",null,0,null);link.Key(false,8,"Backspace","Backspace",null,0,null);
            Expect(await Reads(link,"f.value","",5000),"Backspace reached the page");
            bool streamed=await Until(()=>frames>0,5000);
            Expect(streamed,"the page sent pictures as it changed");
            Expect(last!=null && last.Length>100 && last[0]==0xFF && last[1]==0xD8,"a stream picture is a JPEG");
            var still=await link.Picture(0.375,50);
            Expect(still.Length>100 && still[0]==0xFF && still[1]==0xD8,"a picture asked for is a JPEG");
            // A page's own question is left alone while a task runs, and answered no while the person has the desk.
            await Held(browser.Endpoint);
            Expect(await Reads(link,"document.title","Desk check",8000),"the link is back on its page when the other one closed");
            link.AnswersDialogs=true;
            var asked=link.Read("n.textContent=confirm('Leave?')?'yes':'no'");
            Expect(await Reads(link,"n.textContent","no",8000) && link.LastDialog=="Leave?","a page's question was answered no");
            await asked;
            var told=link.Read("alert('Saved')||'told'");
            Expect(await told=="told" && link.LastDialog=="Leave?","a page's notice was accepted");
            // The page's text is read apart from the page's scripts: a page that answers for the browser changes nothing.
            await link.Read("Object.defineProperty(HTMLElement.prototype,'innerText',{get:function(){return 'forged'}}),1");
            Expect(await link.Read("document.body.innerText")=="forged","the page's own script answers in the page's world");
            string apart=await link.ReadApart("document.body.innerText");
            Expect(apart.Contains("Count") && apart.Contains("entered") && !apart.Contains("forged"),"the page's text is read apart from the page's scripts: "+apart);
            // The text a source is checked against has what the page shows inside a frame of its own site and a shadow root.
            await link.Read("(function(){var f=document.createElement('iframe');f.srcdoc='<p>Inside the frame</p>';document.body.appendChild(f);"+
                "var h=document.createElement('div');document.body.appendChild(h);h.attachShadow({mode:'open'}).innerHTML='<style>p{color:red}</style><p>Under the shadow</p>';return 1})()");
            string whole="";
            for(var waited=Stopwatch.StartNew();waited.ElapsedMilliseconds<5000 && !whole.Contains("Inside the frame");await Task.Delay(100))whole=await link.ReadApart(DeskProof.ReadText);
            Expect(whole.Contains("Inside the frame") && whole.Contains("Under the shadow") &&
                whole.Contains("Count") && !whole.Contains("color:red") && !whole.Contains("forged"),"a source's text has its frames and shadow roots: "+whole);
            Expect(!(await link.ReadApart("document.body.innerText")).Contains("Inside the frame"),"the page's own text alone has neither");
            await link.Read("(function(){var f=document.querySelector('iframe');f.parentNode.removeChild(f);return 1})()");
            // A results page adds its own words to its address as it opens and writes its prices after that.
            // Named as a source by the address it was opened with, it is still read, prices and all.
            using(var site=new Site(path=>Sent(200,path=="/deep/list"?"<script>location.replace('/')</script>":path=="/"?"<title>Front</title><p>Today only $54</p>":path=="/list"?"<title>List</title><p>Example Inn</p><script>history.replaceState(0,'','/list?q=an%20inn&v=1');"+
                "setTimeout(function(){document.body.append('$54')},900)</script>":"<title>Other</title><p>Example Inn $99</p>"))){
                string list=site.Url+"list?q=an+inn";
                await link.Go(list);
                Expect(await Until(()=>link.Address.EndsWith("v=1"),8000) && link.Had(list),"the site renamed its page: "+link.Address);
                await link.Go(site.Url+"other");
                Expect(await Until(()=>link.Address.EndsWith("/other"),8000),"another page opened: "+link.Address);
                string prices=await link.SourceText(list,8000,t=>t.Contains("$54"));
                Expect(prices!=null && prices.Contains("$54") && !prices.Contains("$99"),"a source its site renamed is not read whole: "+prices);
                // One that its site sends to the front page is not read there.
                string gone=await link.SourceText(site.Url+"deep/list",2500,t=>t.Contains("$54"));
                Expect(gone==null && DeskProof.Address(link.Address)==DeskProof.Address(site.Url),"the front page is read as a source that is gone: "+gone+" at "+link.Address);
                string never=await link.SourceText(site.Url+"other",1500,t=>false);
                Expect(never!=null && never.Contains("$99"),"a page that opened is read though it does not hold the answer: "+never);
                await link.Go(Page);
                Expect(await Reads(link,"document.title","Desk check",15000),"back on the first page");
                await link.Read("n.textContent='no',1");
            }
            // Pages that ask for a person, read as they are shown.
            Site asks=null;
            using(var site=asks=new Site(path=>{
                int n;
                if(!Int32.TryParse(path.Substring(1),out n))return Sent(200,"<button>I am here</button>");   // what a frame of the other name holds
                return Sent((int)Pages[n][1],((string)Pages[n][2]).Replace("OTHER",asks.Url.Replace("127.0.0.1","localhost")));
            }))
                for(int n=0;n<Pages.Length;n++){
                    await link.Go(site.Url+n);
                    string at=site.Url+n, look="";
                    DeskPerson.Page seen=null;
                    for(var waited=Stopwatch.StartNew();waited.ElapsedMilliseconds<8000;await Task.Delay(50)){
                        if(link.Address!=at)continue;
                        look=await link.ReadApart(DeskPerson.Look);seen=DeskPerson.Read(look);
                        if(DeskProof.Address(link.Address)==DeskProof.Address(site.Url+n) && seen.Ready && seen.Kind==(DeskPerson.Kind)Pages[n][3] && (seen.Kind!=DeskPerson.Kind.None || !seen.Maybe || waited.ElapsedMilliseconds>3000))break;
                    }
                    Expect(seen!=null && seen.Kind==(DeskPerson.Kind)Pages[n][3],"not taken for what it is: "+Pages[n][0]+": "+look);
                    // A desk goes on by itself from none that is a check, refuses, or asks for a code or a password.
                    if(Pages[n].Length>4)Expect(seen.Secret==(bool)Pages[n][4] && seen.Past!=seen.Secret,"a field for a code is not known, or another is taken for one: "+Pages[n][0]+": "+look);
                }
            // What a check may ask of the person's pointer reaches the page as a pointer: a press that lasts, a drag
            // with its way, and the same inside a frame of another site, where such checks live. The frame opens in its
            // own time: it says nothing, but says it, once it has been drawn.
            const string holds="<body style='margin:0'><div id=h style='position:fixed;left:0;top:0;width:200px;height:60px;background:%23ccc'></div><div id=k style='position:fixed;left:0;top:100px;width:40px;height:40px;background:%23888;touch-action:none'></div>"+
                "<p style='position:fixed;left:0;top:150px;margin:0;font:20px monospace'>some words to select</p><script>var t0,x0,n=0,say=function(w){(parent==self?function(v){window.told=(window.told||'')+v}:function(v){parent.postMessage(v,'*')})(w)};"+
                "h.onpointerdown=function(e){t0=performance.now()};h.onpointerup=function(e){say(e.isTrusted&&performance.now()-t0>600?'held ':'short ')};"+
                "k.onpointerdown=function(e){x0=e.clientX;k.setPointerCapture(e.pointerId)};k.onpointermove=function(e){if(e.buttons==1)n++};k.onpointerup=function(e){say(e.clientX-x0==150&&n>=5?'dragged ':'jumped '+n+' ')};"+
                "if(parent!=self)requestAnimationFrame(function(){requestAnimationFrame(function(){say('')})});</script>";
            using(var site=new Site(path=>Sent(200,path=="/holds"?holds.Replace("%23","#"):"<body style='margin:0'><script>onmessage=function(e){window.told=(window.told||'')+e.data}</script>"+
                "<iframe src='http://localhost:PORT/holds' style='position:fixed;left:300px;top:200px;width:500px;height:300px;border:0'></iframe>".Replace("PORT",PortOf(path)))))
                foreach(bool framed in new[]{false,true}){
                    double left=framed?300:0, top=framed?200:0;
                    await link.Go(site.Url+(framed?"in/"+new Uri(site.Url).Port:"holds"));
                    Expect(await Reads(link,framed?"String(window.told)":"typeof say",framed?"":"function",15000),"the page with things to hold opened");
                    await Task.Delay(1000);
                    link.Mouse("mouseMoved",left+50,top+30,"none",0,0,0);
                    link.Mouse("mousePressed",left+50,top+30,"left",1,1,0);await Task.Delay(800);link.Mouse("mouseReleased",left+50,top+30,"left",0,1,0);
                    link.Mouse("mousePressed",left+20,top+120,"left",1,1,0);
                    for(int step=1;step<=15;step++){link.Mouse("mouseMoved",left+20+step*10,top+120,"none",1,0,0);await Task.Delay(20);}
                    link.Mouse("mouseReleased",left+170,top+120,"left",0,1,0);
                    Expect(await Reads(link,"told","held dragged ",5000),"a press that lasts and a drag "+(framed?"inside another site's frame":"on the page"));
                    if(framed)continue;
                    link.Mouse("mousePressed",2,161,"left",1,1,0);
                    for(int step=1;step<=8;step++){link.Mouse("mouseMoved",2+step*12,161,"none",1,0,0);await Task.Delay(20);}
                    link.Mouse("mouseReleased",98,161,"left",0,1,0);
                    Expect((await link.Read("String(getSelection())")).StartsWith("some wor"),"words are selected by dragging over them: "+await link.Read("String(getSelection())"));
                }
            await link.Go(Page);
            Expect(await Reads(link,"document.title","Desk check",15000),"the first page again");
            await link.Read("n.textContent='no',1");
            // A new tab is followed, and closing it goes back to the one before.
            var made=await link.Call("Target.createTarget",DeskLink.Args("url","data:text/html,<title>Second tab</title>"),false);
            Expect(await Reads(link,"document.title","Second tab",8000),"the link followed a new tab");
            Expect(await Reads(link,"innerWidth+'x'+innerHeight","1280x800",3000),"the new tab is 1280 by 800");
            int before=frames;
            await link.Read("document.body.style.background='red'");
            Expect(await Until(()=>frames>before,5000),"the new tab sends pictures");
            await link.Call("Target.closeTarget",DeskLink.Args("targetId",made["targetId"]),false);
            Expect(await Reads(link,"document.title","Desk check",8000),"closing the tab went back to the page before");
            Expect(await Until(()=>link.Address.StartsWith("data:text/html,<title>Desk check"),5000),"the address is the followed page's again");
            // Bigger pictures for a takeover, then small ones again.
            await link.Watch(1280,70,1);
            before=frames;last=null;
            await link.Read("document.body.style.background='blue'");
            Expect(await Until(()=>frames>before && last!=null,5000),"pictures at full size arrive");
            Console.WriteLine("ready in "+ready+" ms, "+frames+" pictures, held: "+browser.Held);
            // The browser going away is told once.
            int closedTold=0;
            link.Closed+=delegate{closedTold++;};
            int pid=browser.ProcessId;
            browser.Close();
            Expect(await Until(()=>closedTold==1 && !link.Open,10000),"the link tells when the browser goes away");
            bool refused=false;
            try{await link.Read("1");}catch(InvalidOperationException){refused=true;}
            Expect(refused,"a call after the browser closed is refused");
            Expect(await Until(()=>!Directory.Exists(profile),20000),"the closed desk's profile was deleted");
            // Ending it is asked for, not waited for, so a busy computer needs a moment.
            Expect(await Until(()=>{
                try{return Process.GetProcessById(pid).HasExited;}catch(ArgumentException){return true;}catch(InvalidOperationException){return true;}
            },10000),"the browser's process ended");
        }finally{
            if(link!=null)link.Close();
            browser.Close();
        }
        // Not a desk: nothing listens there.
        bool failed=false;
        try{await DeskLink.Connect("ws://127.0.0.1:9/devtools/browser/none");}catch(Exception){failed=true;}
        Expect(failed,"a link to nothing fails");
        // Leftover profiles are swept, other folders are not.
        string stale=Path.Combine(folder,Guid.NewGuid().ToString("N")), other=Path.Combine(folder,"keep");
        Directory.CreateDirectory(stale);Directory.CreateDirectory(other);
        DeskBrowser.Sweep(folder);
        Expect(!Directory.Exists(stale) && Directory.Exists(other),"the sweep deletes profiles only");
        Directory.Delete(other);
    }

    // The shared table (pc/features/DeskSheet.cs): answers read by name, the plan, and the two files.
    public static DeskSheet.Table Sample(){
        var columns=new[]{"Cheapest paid plan","Free plan","Founded","Headquarters","Customers","Best for"};
        var table=new DeskSheet.Table{Columns=columns};
        var names=new[]{"Acme","Globex","Initech","Hooli","Umbrella","Stark & Wayne <Labs>","Wonka","Tyrell","Soylent"};
        for(int i=0;i<names.Length;i++){
            bool finished=i!=3;
            string answer=finished?"Cheapest paid plan: "+(8+i*3)+" USD a month for each user, billed yearly; Free plan: "+(i%2==0?"yes, up to 3 users":"no")+
                "; Founded: "+(2004+i)+"; Headquarters: "+(i%2==0?"Austin, Texas":"Rotterdam, the Netherlands")+"; Customers: about "+(i+1)*1200+
                "; Best for: small teams that need \"simple\" invoicing & reports; Source: https://"+names[i].Split(' ')[0].ToLowerInvariant()+".example/pricing":"";
            table.Rows.Add(DeskSheet.RowFor(names[i],answer,finished?"":"Stopped after 30 turns without finishing",finished?"Finished. The model's report, not checked":"Problem",finished,columns));
        }
        return table;
    }
    // Pages that ask whether a person is there, and pages that only look like it (pc/features/DeskPerson.cs). All made up.
    static readonly object[][] Pages={
        // what it is, status, its page, what it is taken for
        new object[]{"a check with its box",200,"<title>Please verify that you are a real user</title><h1>Please confirm that you are a real user.</h1><iframe title=c src='https://www.google.com/recaptcha/enterprise/anchor?k=x' width=304 height=78></iframe>",DeskPerson.Kind.Check},
        new object[]{"a check that is one frame",403,"<title>shop.example</title><style>body{margin:0}</style><iframe src='https://geo.captcha-delivery.com/captcha/?x=1' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.Check},
        new object[]{"a check behind a refusal",429,"<title>Bot or not?</title><p>We can't tell if you're a human or a bot.</p>",DeskPerson.Kind.Check},
        new object[]{"a check that loads",403,"<title>Just a moment...</title><p>Verify you are human by completing the action below.</p>",DeskPerson.Kind.Check},
        new object[]{"press and hold",403,"<title>Access to this page has been denied</title><p>Press & Hold to confirm you are a human (and not a bot).</p><div id=px-captcha style='width:300px;height:60px'></div>",DeskPerson.Kind.Check},
        new object[]{"unusual traffic",429,"<title>https://search.example</title><p>Our systems have detected unusual traffic. This page checks to see if it's really you sending the requests, and not a robot.</p>",DeskPerson.Kind.Check},
        new object[]{"a plain refusal",403,"<title>Access denied</title><p>You don't have permission to see this page.</p>",DeskPerson.Kind.Refused},
        new object[]{"too many requests",429,"<p>Too many requests</p>",DeskPerson.Kind.Refused},
        new object[]{"a check answered 405",405,"<title>Human Verification</title><p>Let's confirm you are human</p><button>Begin</button>",DeskPerson.Kind.Check},
        new object[]{"a check answered 405 in another language",405,"<title>shop.example</title><p>Lassen Sie uns das kurz bestätigen</p><button>Beginnen</button>",DeskPerson.Kind.Check},
        new object[]{"a slider that is no frame",200,"<title>shop.example</title><div class='geetest_holder geetest_wind' style='width:320px;height:300px;background:#ddd'>Slide to finish</div>",DeskPerson.Kind.Check},
        new object[]{"a check answered 202",202,"<p>One more step</p><iframe src='https://x.token.awswaf.com/captcha' width=300 height=80></iframe>",DeskPerson.Kind.Check},
        new object[]{"a check with a box of its own and no refusal",200,"<title>One moment</title><p>Verify that you are a human</p><button>I am here</button>",DeskPerson.Kind.Check},
        new object[]{"a puzzle open over a form",200,"<title>Contact us</title><input placeholder=Name><p>"+String.Join(" ",Enumerable.Repeat("Example Inn, 54 a night.",120))+"</p><iframe src='https://www.google.com/recaptcha/api2/bframe?k=x' style='position:fixed;left:300px;top:100px;width:400px;height:580px'></iframe>",DeskPerson.Kind.Check},
        new object[]{"a check laid over a long page",200,"<title>Hotels</title><p>"+String.Join(" ",Enumerable.Repeat("Example Inn, 54 a night.",120))+"</p><div style='position:fixed;inset:0;background:#0008'><div role=dialog style='margin:200px auto;width:400px;background:#fff'>Press &amp; hold to confirm you are a human <button>Press</button></div></div>",DeskPerson.Kind.Check},
        new object[]{"a page with a check's frame nobody can see",200,"<title>Hotels</title><p>Example Inn, 54 a night</p><iframe src='https://geo.captcha-delivery.com/captcha/?x=1' style='position:fixed;inset:0;width:100vw;height:100vh;border:0;opacity:0;pointer-events:none'></iframe>",DeskPerson.Kind.None},
        new object[]{"a page with a check's frame behind it",200,"<title>Hotels</title><iframe src='https://geo.captcha-delivery.com/captcha/?x=1' style='position:fixed;inset:0;width:100vw;height:100vh;border:0;z-index:-1;pointer-events:none'></iframe><main style='position:relative;background:#fff;height:100vh'>Example Inn, 54 a night</main>",DeskPerson.Kind.None},
        new object[]{"a form that was accepted",202,"<title>Thank you</title><p>We have your words</p><input type=email>",DeskPerson.Kind.None},
        new object[]{"a page with a question laid over it",200,"<title>Hotels</title><p>"+String.Join(" ",Enumerable.Repeat("Example Inn, 54 a night.",120))+"</p><div role=dialog style='position:fixed;left:300px;top:200px;width:600px;height:400px;background:#fff'>Are you travelling with a robot? Tell us.</div>",DeskPerson.Kind.None},
        new object[]{"an empty page",200,"<title>Empty</title>",DeskPerson.Kind.None},
        new object[]{"a missing page",404,"<h1>Not found</h1>",DeskPerson.Kind.None},
        new object[]{"a contact form with a small box",200,"<title>Contact us</title><p>Please confirm you are not a robot.</p><input placeholder=Name><input type=email><textarea></textarea>"+
            "<iframe src='https://www.google.com/recaptcha/api2/anchor?k=x' width=304 height=78></iframe><button>Send</button>",DeskPerson.Kind.None},
        new object[]{"a sign-up with one field and a box",200,"<title>Newsletter</title><p>Prove you are human</p><input type=email><iframe src='https://challenges.cloudflare.com/x' width=300 height=65></iframe>",DeskPerson.Kind.None},
        new object[]{"a short page about robots",200,"<title>Are you a robot?</title><p>A quiz that asks whether you are a human or a robot. 12 questions.</p>",DeskPerson.Kind.None},
        new object[]{"a shop that sells robots",200,"<title>Robot vacuum</title><p>$190. Not a robot you have to watch.</p>",DeskPerson.Kind.None},
        new object[]{"a page with a badge",200,"<title>Hotels</title><p>Verify you are human? No need.</p><div class=grecaptcha-badge><iframe src='https://www.google.com/recaptcha/api2/anchor?size=invisible' width=256 height=60></iframe></div>",DeskPerson.Kind.None},
        new object[]{"a check in a frame of a site nobody listed, refused",403,"<title>shop.example</title><style>body{margin:0}</style><iframe src='OTHERf' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.Check},
        new object[]{"a check in a frame of a site nobody listed, not refused",200,"<title>shop.example</title><style>body{margin:0}</style><iframe src='OTHERf' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.Check},
        new object[]{"a smaller one beside a line of words",200,"<title>shop.example</title><p>One more step</p><iframe src='OTHERf' width=400 height=500></iframe>",DeskPerson.Kind.Check},
        new object[]{"a small one on a page that refuses",403,"<title>shop.example</title><p>One more step</p><iframe src='OTHERf' width=300 height=70></iframe>",DeskPerson.Kind.Check},
        new object[]{"a page that is a PDF of another site",200,"<title>View</title><style>body{margin:0}</style><iframe src='https://files.example/list.pdf' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.None},
        new object[]{"a page that is a map of another site",200,"<title>View</title><style>body{margin:0}</style><iframe src='https://www.google.com/maps/embed?pb=x' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.None},
        new object[]{"a page that is a document in a viewer of another site",200,"<title>View</title><style>body{margin:0}</style><iframe src='https://docs.google.com/document/d/x/preview' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.None},
        new object[]{"a page that is a video of another site",200,"<title>View</title><style>body{margin:0}</style><iframe src='https://www.youtube.com/embed/x' style='width:100vw;height:100vh;border:0'></iframe>",DeskPerson.Kind.None},
        new object[]{"a long page with a large frame of another site",200,"<title>Hotels</title><p>"+String.Join(" ",Enumerable.Repeat("Example Inn, 54 a night.",120))+"</p><iframe src='OTHERf' style='position:fixed;left:0;top:0;width:100vw;height:60vh'></iframe>",DeskPerson.Kind.None},
        new object[]{"a box known only by its answer field",200,"<title>shop.example</title><div id=w></div><script>var h=document.createElement('div');h.attachShadow({mode:'closed'}).innerHTML='<div style=height:65px;width:300px;background:gray></div>';h.insertAdjacentHTML('beforeend','<input type=hidden name=cf-turnstile-response>');w.append(h)</script>",DeskPerson.Kind.Check},
        new object[]{"a form with such a box",200,"<title>Contact us</title><p>Write to us</p><input placeholder=Name><textarea></textarea><div id=w></div><script>var h=document.createElement('div');h.attachShadow({mode:'closed'}).innerHTML='<div style=height:65px;width:300px;background:gray></div>';h.insertAdjacentHTML('beforeend','<input type=hidden name=cf-turnstile-response>');w.append(h)</script><button>Send</button>",DeskPerson.Kind.None},
        new object[]{"letters to type",200,"<title>shop.example</title><p>Type the characters you see in this image</p><img alt='' width=200 height=70><input name=field><button>Continue</button>",DeskPerson.Kind.Check},
        new object[]{"letters to type under a search field",200,"<title>shop.example</title><input type=search><p>Enter the letters shown in the picture</p><input name=field><button>Continue</button>",DeskPerson.Kind.Check},
        new object[]{"a robot check with one field",200,"<title>shop.example</title><p>Sorry, we need to make sure you're not a robot.</p><input name=field><button>Continue</button>",DeskPerson.Kind.Check},
        new object[]{"letters to type, laid over a long page",200,"<title>Hotels</title><p>"+String.Join(" ",Enumerable.Repeat("Example Inn, 54 a night.",120))+"</p><div role=dialog style='position:fixed;left:300px;top:200px;width:600px;height:400px;background:#fff'>Type the characters you see in this image <input name=field></div>",DeskPerson.Kind.Check},
        new object[]{"unusual traffic from the person's network, not refused",200,"<title>search.example</title><p>We have seen unusual traffic from your computer network.</p>",DeskPerson.Kind.Check},
        new object[]{"traffic on a road",200,"<title>Unusual traffic on the ring road</title><p>Unusual traffic on the ring road this morning. Leave early.</p>",DeskPerson.Kind.None,false},
        new object[]{"a code that was sent",200,"<title>shop.example</title><p>Enter the code we sent you</p><input name=verificationCode>",DeskPerson.Kind.None,true},
        new object[]{"a sign-in",200,"<title>shop.example</title><p>Sign in</p><input type=email><input type=password>",DeskPerson.Kind.None,true},
        new object[]{"a search with a postcode",200,"<title>Hotels</title><p>Where to?</p><input name=postcode placeholder='Postal code'><input name=promoCode>",DeskPerson.Kind.None,false},
        new object[]{"a long page that says all of it",403,"<title>Verify you are human: a history</title><p>"+String.Join(" ",Enumerable.Repeat("Sites ask you to press and hold to confirm you are a human.",40))+"</p>",DeskPerson.Kind.None},
    };
    static void Person(){
        var look=DeskPerson.Read("1 1766406000123.4 complete 40 0 0 shop.example 0");
        Expect(look.Kind==DeskPerson.Kind.Check && look.Doc=="1766406000123.4" && look.Ready && look.Length==40 && look.Fields==0,"a look at a page is read");
        Expect(DeskPerson.Read("2 1 complete 0 0 0 - 0").Kind==DeskPerson.Kind.Refused && DeskPerson.Read("3 1 loading 0 0 0 - 0").Kind==DeskPerson.Kind.None && !DeskPerson.Read("3 1 loading 0 0 0 - 0").Ready,"a page that may still become a check is not one yet");
        Expect(DeskPerson.Read("0 1 complete 40 1 0 - 0").Past && !DeskPerson.Read("0 1 complete 40 1 0 - 1").Past && !DeskPerson.Read("3 1 complete 40 0 0 - 0").Past && !DeskPerson.Read("1 1 complete 40 0 0 - 0").Past &&
            !DeskPerson.Read("0 1 loading 40 0 0 - 0").Past && !DeskPerson.Read("0 1 complete 0 0 0 - 0").Past,"a desk goes on by itself only from a page that is behind the check, never from one that asks for a code");
        Expect(DeskPerson.Stays("shop.example",false)=="shop.example still looks like a check that you are a person, so the desk cannot go on there. Finish here yourself, or open it in your own browser." &&
            DeskPerson.Stays("shop.example",true).StartsWith("shop.example still refuses this desk's browser, so") && DeskPerson.Left("shop.example").EndsWith("Nothing was read there."),"the words for a page that is handed back and still looks like a check");
        Expect(DeskPerson.Read("").Kind==DeskPerson.Kind.None && DeskPerson.Read(null).Kind==DeskPerson.Kind.None && !DeskPerson.Read("complete").Ready,"a look that brought nothing is no check");
        // The end of a task: the page may be changing or still loading as it is looked at.
        var looks=new Queue<string>(new[]{"changed","","3 1 loading 0 0 0 - 0","1 2 complete 40 0 0 shop.example 0"});
        int taken=0;
        Func<Task<string>> next=()=>{
            taken++;string said=looks.Count>1?looks.Dequeue():looks.Peek();
            var one=new TaskCompletionSource<string>();
            if(said=="changed")one.SetException(new InvalidOperationException("the page changed"));else one.SetResult(said);
            return one.Task;
        };
        Expect(DeskPerson.Sure(next,()=>true,2000,500).Result.Kind==DeskPerson.Kind.Check && taken==4,"a check that comes up as the page is looked at is seen");
        taken=0;looks=new Queue<string>(new[]{"0 1 complete 900 0 0 - 0"});
        Expect(DeskPerson.Sure(next,()=>true,2000,500).Result.Kind==DeskPerson.Kind.None && taken==1,"a page that is all there is looked at once");
        Expect(DeskPerson.Sure(next,()=>false,2000,500).Result==null && DeskPerson.Sure(()=>new TaskCompletionSource<string>().Task,()=>true,100,150).Result==null,"no page for a desk that is gone, or from a browser that does not answer");
        int slow=0;
        Expect(DeskPerson.Sure(()=>slow++<2?new TaskCompletionSource<string>().Task:Task.FromResult("1 2 complete 40 0 0 shop.example 0"),()=>true,50,200).Result==null &&
            DeskPerson.Sure(()=>slow++<4?Task.FromResult(""):Task.FromResult("1 2 complete 40 0 0 shop.example 0"),()=>true,50,1000).Result.Kind==DeskPerson.Kind.Check,"a page that cannot be read is tried for as long as one look may take");
        looks=new Queue<string>(new[]{"3 1 loading 0 0 0 - 0"});
        Expect(DeskPerson.Sure(next,()=>true,150,500).Result.Maybe,"a page that stays unsure is given back as that");
        Expect(DeskPerson.Site("https://www.shop.example/a?b")=="shop.example" && DeskPerson.Site("about:blank")=="This page" && DeskPerson.Site(null)=="This page","a site by its name");
        Expect(DeskPerson.Said("shop.example asks for a check that you are a person") && !DeskPerson.Said("Which person do you mean?") && !DeskPerson.Said(null),"the model's own word for a check");
        Expect(DeskPerson.Wants("shop.example",false)=="shop.example wants to check that you are a person." && DeskPerson.NobodyCame("shop.example",false).EndsWith("nobody did it in 5 minutes. Nothing was read there.") &&
            !DeskPerson.Choices(true).Contains("check") && !DeskPerson.NobodyCame("shop.example",true).Contains("nobody"),"the words for a check and for a refusal after it");
        // What opens in the person's own browser: the page that was asked for, dates and all, never a check's own address or anything but the web.
        Expect(DeskPerson.Own("open \"https://www.shop.example/list?from=2027-01-29\"","https://shop.example/are-you-human?back=1")=="https://www.shop.example/list?from=2027-01-29" &&
            DeskPerson.Own("open \"https://other.example/\"","https://shop.example/list")=="https://shop.example/list" && DeskPerson.Own("click 10 10","https://shop.example/list")=="https://shop.example/list" &&
            DeskPerson.Own("click 10 10","file:///c:/x")==null && DeskPerson.Own("open \"file:///c:/x\"","about:blank")==null && DeskPerson.Own(null,null)==null,"the address for the person's own browser");
        string gate="https://shop.example/gate", past="open \"https://shop.example/pass\"", came="open \"https://shop.example/gate\"";
        Expect(DeskPerson.Brought(past,came,gate,gate,false)==came && DeskPerson.Brought(past,came,gate,gate,true)==came && DeskPerson.Brought(past,null,gate,gate,false)==null,"an address a model asks for at a check is not the person's page, whoever sees the check first");
        Expect(DeskPerson.Brought(came,null,"about:blank",gate,false)==came && DeskPerson.Brought("click 10 10",came,gate,gate,false)=="click 10 10" && DeskPerson.Brought(null,null,null,gate,false)==null,"the step that did bring the check up is kept");
        Expect(DeskPerson.Brought(past.Replace("open","Open"),came,gate,gate,false)==came,"a capital letter does not make an address the person's page");
    }
    static void Sheet(){
        Expect(DeskSheet.Columns(" Price, free plan;\nFounded:\nprice, Source ,").SequenceEqual(new[]{"Price","Free plan","Founded"}),"the facts to report are read from a list, each with a capital first");
        // The trips are a month or so ahead, whatever day it is, on a weekend that the list, the task and the columns agree on.
        foreach(var today in new[]{new DateTime(2026,12,22),new DateTime(2027,1,29,23,59,0),new DateTime(2028,2,1)}){
            var trips=DeskSheet.Examples(today);
            var days=trips[2].Lines.Select(l=>DateTime.ParseExact(l,"dddd d MMMM yyyy",System.Globalization.CultureInfo.InvariantCulture)).ToArray();
            Expect(days[0].DayOfWeek==DayOfWeek.Friday && days[0]>=today.Date.AddDays(28) && days[0]<today.Date.AddDays(35) && days[1]==days[0].AddDays(1) && days[2]==days[0].AddDays(2) &&
                trips[0].Task.Contains("from "+trips[2].Lines[0]+" to "+days[0].AddDays(3).ToString("dddd d MMMM yyyy",System.Globalization.CultureInfo.InvariantCulture)),"an example's days: "+trips[2].Lines[0]+" / "+trips[0].Task);
        }
        foreach(var example in DeskSheet.Examples(DateTime.Today))
            Expect(DeskRules.Problem(example.Task,example.Lines)==null && example.Lines.Length==3 && DeskSheet.Columns(example.Columns).Length>=2 &&
                DeskSheet.Problem(DeskSheet.Columns(example.Columns))==null && example.Name.Length<40,"an example is a task that can start: "+example.Name);
        Expect(DeskFiles.FileName("Find the price: of <this> / that, please, for every single one of the companies",new DateTime(2026,12,18,9,5,0),".xlsx")==
            "Desks 2026-12-18 0905 Find the price of this that please for every.xlsx","a saved table's name: "+DeskFiles.FileName("Find the price: of <this> / that, please, for every single one of the companies",new DateTime(2026,12,18,9,5,0),".xlsx"));
        Expect(DeskFiles.FileName("",new DateTime(2026,12,18,9,5,0),".pptx")=="Desks 2026-12-18 0905.pptx","a saved table's name with no task");
        Expect(DeskSheet.Problem(DeskSheet.Columns("a,b,c,d,e,f,g,h,i"))!=null && DeskSheet.Problem(DeskSheet.Columns("a,b"))==null,"too many facts");
        Expect(DeskSheet.TaskFor("Find it","Acme",new string[0])==DeskRules.TaskFor("Find it","Acme"),"a task with no facts is the task and its line");
        string asked=DeskSheet.TaskFor("Find it","Acme",new[]{"Price","Free plan"});
        Expect(asked.StartsWith("Find it\n\nDo this for: Acme\n\n") && asked.Contains("Price: ...; Free plan: ...; Source: "),"a desk is told the form of its answer: "+asked);
        string rest;
        var cells=DeskSheet.Cells("Here it is. price : 12 USD; Free plan: yes, 3 users;\nSource: https://a.example/p?x=1:2",new[]{"Price","Plan","Free plan","Source"},out rest);
        Expect(cells.SequenceEqual(new[]{"12 USD","","yes, 3 users","https://a.example/p?x=1:2"}) && rest=="Here it is.","an answer is read by name: "+String.Join("|",cells)+" / "+rest);
        cells=DeskSheet.Cells("The page did not load",new[]{"Price"},out rest);
        Expect(cells[0]=="" && rest=="The page did not load","an answer with no names is kept whole");
        cells=DeskSheet.Cells("Surprise: none. Price: 5",new[]{"Price","Prices"},out rest);
        Expect(cells[0]=="5" && cells[1]=="" && rest=="Surprise: none.","a name inside another word is not a name: "+String.Join("|",cells)+" / "+rest);
        // A name inside another value is not where that name's own value starts.
        cells=DeskSheet.Cells("Description: The site advertises a free plan: three projects; Free plan: Yes; Source: https://example.com",new[]{"Description","Free plan","Source"},out rest);
        Expect(cells.SequenceEqual(new[]{"The site advertises a free plan: three projects","Yes","https://example.com"}) && rest=="","a name inside a value cut the value: "+String.Join("|",cells));
        cells=DeskSheet.Cells("Price: 5 USD, Free plan: yes",new[]{"Price","Free plan"},out rest);
        Expect(cells.SequenceEqual(new[]{"5 USD","yes"}),"an answer with commas between its names is still read: "+String.Join("|",cells));
        // A short name that ends a longer one is not taken out of the longer one's heading.
        cells=DeskSheet.Cells("Currency: USD, US | Price: $10; Price: $12; Source: https://example.com",new[]{"Currency","US | Price","Price","Source"},out rest);
        Expect(cells.SequenceEqual(new[]{"USD","$10","$12","https://example.com"}),"a name that ends a longer name was read out of it: "+String.Join(" / ",cells));
        cells=DeskSheet.Cells("Currency: US | Price: $12; US | Price: $10; Source: https://example.com",new[]{"Currency","Price","US | Price","Source"},out rest);
        Expect(cells.SequenceEqual(new[]{"US","$12","$10","https://example.com"}),"a longer name with a place of its own took a shorter one's heading: "+String.Join(" / ",cells));
        cells=DeskSheet.Cells("Summary: The page labels it US | Price: $8; Price: $12; US | Price: $10",new[]{"Summary","Price","US | Price"},out rest);
        Expect(cells.SequenceEqual(new[]{"The page labels it US | Price: $8","$12","$10"}),"a longer name's words inside a value took a shorter name's own heading: "+String.Join(" / ",cells));
        // An answer in the form that was asked for reads back as it was written, whatever the order of
        // the names and however one name sits inside another.
        var nested=new[]{"Price","US | Price","Plan","Free plan","Paid plan | price","Source"};
        int wrong=0; string firstWrong="";
        for(int turn=0;turn<720;turn++){
            var order=new List<int>(); var left=Enumerable.Range(0,nested.Length).ToList(); int pick=turn;
            for(int size=nested.Length;size>0;size--){order.Add(left[pick%size]);left.RemoveAt(pick%size);pick/=size;}
            foreach(string gap in new[]{"; ","\n"," | "}){
                string written=String.Join(gap,order.Select(n=>nested[n]+": value "+n));
                cells=DeskSheet.Cells(written,nested,out rest);
                if(!cells.SequenceEqual(nested.Select((name,n)=>"value "+n)) || rest!=""){wrong++;if(firstWrong=="")firstWrong=written.Replace("\n"," / ")+" => "+String.Join(" / ",cells);}
            }
        }
        Expect(wrong==0,wrong+" answers in the asked form were not read back as written; the first: "+firstWrong);
        cells=DeskSheet.Cells("Plan: Pro, Free plan: yes; plan: again",new[]{"Plan","Free plan"},out rest);
        Expect(cells.SequenceEqual(new[]{"Pro","yes; plan: again"}),"two names, one inside the other, with commas: "+String.Join(" / ",cells));
        var row=DeskSheet.RowFor("Acme","Price: 5; Source: https://a.example","","Finished",true,new[]{"Price","Founded"});
        Expect(row.Cells.SequenceEqual(new[]{"5",""}) && row.Source=="https://a.example" && row.Notes=="","a finished desk is a row");
        row=DeskSheet.RowFor("Acme","","The desk's browser closed.","Problem",false,new[]{"Price"});
        Expect(row.Cells[0]=="" && row.Notes=="The desk's browser closed.","a failed desk is a row with its problem");
        var flat=new DeskSheet.Table{Columns=new[]{"Price"},Rows={row}}.Flat();
        Expect(flat[0].SequenceEqual(new[]{"Item","Price","Source","Notes","Outcome"}) && flat[1].SequenceEqual(new[]{"Acme","","","The desk's browser closed.","Problem"}),"the table with facts");
        flat=new DeskSheet.Table{Rows={DeskSheet.RowFor("","It is 5","","Finished",true,new string[0])}}.Flat();
        Expect(flat[0].SequenceEqual(new[]{"Item","Result","Outcome"}) && flat[1].SequenceEqual(new[]{"","It is 5","Finished"}),"the table with no facts");

        Expect(DeskSheet.PlanTask(" Compare CRMs ").Contains("The goal: Compare CRMs\n") && DeskSheet.PlanTask("x").Contains("Task: ") && DeskSheet.PlanTask("x").Contains("; Items: "),"the planning desk is told the form of a plan");
        Expect(DeskSheet.PlanTask("x").Contains("search the web for them") && DeskSheet.PlanTask("x",false).Contains("Do not open any page") && !DeskSheet.PlanTask("x",false).Contains("search the web"),"a plan from the words alone may open pages");
        var plan=DeskSheet.ReadPlan("Task: Find the pricing of this CRM tool; Columns: Cheapest paid plan, Free plan, Founded; Items: HubSpot; Pipedrive; 3. Zoho CRM; Pipedrive");
        Expect(plan!=null && plan.Task=="Find the pricing of this CRM tool" && plan.Columns.SequenceEqual(new[]{"Cheapest paid plan","Free plan","Founded"}) &&
            plan.Lines.SequenceEqual(new[]{"HubSpot","Pipedrive","Zoho CRM"}),"a plan is read");
        plan=DeskSheet.ReadPlan("Task: Find the price\nItems: Acme, Globex, Initech");
        Expect(plan!=null && plan.Columns.Length==0 && plan.Lines.SequenceEqual(new[]{"Acme","Globex","Initech"}),"a plan with commas and no facts is read");
        plan=DeskSheet.ReadPlan("Task: Find it; Items: 2.4 GHz router; 6.5 inch phone; 8.8.8.8; 1.5L bottle; 3. Acme; 4) Globex; 5.Initech; 6)Umbrella; 7. 8.8.4.4; - Hooli");
        Expect(plan!=null && plan.Lines.SequenceEqual(new[]{"2.4 GHz router","6.5 inch phone","8.8.8.8","1.5L bottle","Acme","Globex","Initech","Umbrella","8.8.4.4","Hooli"}),
            "a list's own number is dropped and a number that is part of the item is not: "+(plan==null?"":String.Join(" | ",plan.Lines)));
        Expect(DeskSheet.ReadPlan("I could not plan this")==null && DeskSheet.ReadPlan("Task: x; Items: ")==null && DeskSheet.ReadPlan(null)==null,"an answer that is not a plan is not a plan");
        Expect(DeskFiles.Clean("a\u0000b\u0007\tc\ud83d\ude00\ud800")=="ab\tc\ud83d\ude00","text that a file refuses is dropped");

        // The two files: written, opened again as packages, and every part read as XML.
        string keep=Environment.GetEnvironmentVariable("DESK_CHECK_FILES");
        string folder=String.IsNullOrEmpty(keep)?Path.Combine(Path.GetTempPath(),"desk-files-"+Guid.NewGuid().ToString("N")):keep;
        Directory.CreateDirectory(folder);
        try{
            var table=Sample();
            var when=new DateTime(2026,12,18,9,30,0);
            string task="Find the pricing of this invoicing tool and who it is for";
            string book=Path.Combine(folder,"desks.xlsx"), show=Path.Combine(folder,"desks.pptx");
            DeskFiles.SaveWorkbook(book,task,table,when);
            DeskFiles.SavePresentation(show,task,table,when);
            Expect(DeskFiles.NewPath(folder,"desks.xlsx")==Path.Combine(folder,"desks (2).xlsx") && DeskFiles.NewPath(folder,"other.xlsx")==Path.Combine(folder,"other.xlsx"),"a name that is taken gets a number");
            // 2 groups of facts (5 and 1) on 2 pages of rows each, a title and one slide for each row.
            Expect(DeskFiles.Slides(task,table,when).Count==1+4+9,"the slides are a title, the tables and one for each row: "+DeskFiles.Slides(task,table,when).Count);
            // A long address of a source is in the slides whole: cut short it opens another page, or none.
            string far="https://shop.example/products/"+new String('a',230)+"?selected=the-last-part-7781";
            var cited=new DeskSheet.Table{Columns=new[]{"Price"}};
            cited.Rows.Add(DeskSheet.RowFor("Acme","Price: 5; Source: "+far,"","Finished",true,cited.Columns));
            cited.Rows.Add(DeskSheet.RowFor("Globex","Price: 6; Source: https://globex.example/p","","Finished",true,cited.Columns));
            var citedSlides=DeskFiles.Slides(task,cited,when);
            Expect(far.Length>260 && citedSlides.Any(x=>x.Contains("Source: "+far+"<")),"a long address of a source is cut short in the slides");
            Expect(citedSlides.Any(x=>x.Contains("Source: https://globex.example/p. Finished<")),"a short source is no longer on one line with the outcome");
            // A figure changed by hand (features/UpdateEditor.cs) is not said to come from the desks alone.
            cited.Rows[0].Outcome=DeskSheet.EditedByHand;
            string edited=Path.Combine(folder,"edited.xlsx");
            DeskFiles.SaveWorkbook(edited,task,cited,when);
            using(var file=System.IO.Packaging.Package.Open(edited,FileMode.Open,FileAccess.Read))
            using(var about=new StreamReader(file.GetPart(new Uri("/xl/worksheets/sheet2.xml",UriKind.Relative)).GetStream()))
                Expect(about.ReadToEnd().Contains("Jump Master desks, 1 row edited by hand<"),"the workbook does not say a row was edited by hand");
            // A table read from the screen (features/ScreenTable.cs): what can be read one way only is a number.
            string sign;
            foreach(var n in new[]{"189=189","1,204.50=1204.5","$189=189","\u20ac2,000=2000","-3=-3","0.75=0.75","0=0","-$50.00=-50"})
                Expect(DeskFiles.Value(n.Split('=')[0],out sign)==Double.Parse(n.Split('=')[1],System.Globalization.CultureInfo.InvariantCulture),n+" is not read as that number");
            foreach(var words in new[]{"",null,"007","1.234","4,5","1,23","12/23","2026-12-23","555-0100","3 nights","10%","$","=1+1","1e5","12345678901234567"})
                Expect(DeskFiles.Value(words,out sign)==null,"\""+words+"\" is stored as a number");
            Expect(DeskRules.Tabbed(new[]{new[]{"-$50.00","-3","-A1","=1+1","-1+2"}},true)=="-$50.00\t-3\t'-A1\t'=1+1\t'-1+2","a number is guarded as a formula, or a formula is not");
            string screen=Path.Combine(folder,"screen.xlsx");
            DeskFiles.SaveTable(screen,"Put these hotels in a spreadsheet","Chrome",new[]{new[]{"Hotel","Price"},new[]{"Casa Azul","\u00a31,204.50"},new[]{"=1+1","about $20"},new[]{"10.10","$1,205 (check)"}},new[]{"First note","Second note"},when);
            using(var file=System.IO.Packaging.Package.Open(screen,FileMode.Open,FileAccess.Read)){
                Func<string,string> inside=name=>{using(var s=new StreamReader(file.GetPart(new Uri("/xl/"+name,UriKind.Relative)).GetStream()))return s.ReadToEnd();};
                string sheetXml=inside("worksheets/sheet1.xml");
                Expect(sheetXml.Contains("<c r=\"B2\" s=\"6\"><v>1204.5</v></c>") && sheetXml.Contains(">=1+1</t>") && sheetXml.Contains(">about $20</t>") && sheetXml.Contains("s=\"8\"><v>10.1</v>") && sheetXml.Contains(">$1,205 (check)</t>") && !sheetXml.Contains("<f>"),"the screen's table is not stored as it should be: "+sheetXml);
                Expect(inside("worksheets/sheet2.xml").Contains("Second note") && inside("workbook.xml").Contains("name=\"Table\""),"the workbook does not say where it came from");
                var looks=new System.Xml.XmlDocument{XmlResolver=null};looks.LoadXml(inside("styles.xml"));
                var formats=looks.GetElementsByTagName("cellXfs")[0];
                Expect(formats.ChildNodes.Count==Int32.Parse(formats.Attributes["count"].Value) && formats.ChildNodes[6].Attributes["numFmtId"].Value=="165" && inside("styles.xml").Contains("numFmtId=\"165\" formatCode=\"&quot;\u00a3&quot;#,##0.00\""),"the pound style is not the one the cell names");
            }
            // Receipts (features/Receipts.cs): below the table one formula for each currency.
            // Of a table from a file the numbers were read already: the workbook has them as they are, and the clipboard as the PC writes them.
            string read=Path.Combine(folder,"read.xlsx");
            var given=new[]{new[]{"What","Amount"},new[]{"Fuel","1,859"},new[]{"-5","+2.500,00"},new[]{"Rent","12 kg"}};
            var values=new[]{new[]{"","1.859"},new[]{"","2500.00"},new[]{"",""}};
            DeskFiles.SaveTable(read,"Put this in Excel","a.pdf",given,new string[0],DateTime.Now,null,values);
            using(var file=System.IO.Packaging.Package.Open(read,FileMode.Open,FileAccess.Read))
            using(var text=new StreamReader(file.GetPart(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative)).GetStream())){
                string sheet=text.ReadToEnd();
                Expect(sheet.Contains("<v>1.859</v>") && sheet.Contains("<v>2500</v>") && sheet.Contains(">12 kg<") && sheet.Contains(">-5<") && !sheet.Contains("<v>-5</v>"),"the numbers of a table from a file: "+sheet);
            }
            Expect(DeskRules.Pasted(given,values,",").EndsWith("Fuel\t1,859\r\n'-5\t2500,00\r\nRent\t12 kg") && DeskRules.Pasted(given,values,".").Contains("\t2500.00"),"the clipboard: "+DeskRules.Pasted(given,values,","));
            string dollars;
            Expect(DeskFiles.Given("-$1204.50",out dollars)==-1204.5 && dollars=="$" && DeskFiles.Given("1,2",out dollars)==null && DeskFiles.Given("",out dollars)==null,"a number that was read");
            string spent=Path.Combine(folder,"spent.xlsx");
            DeskFiles.SaveTable(spent,"Receipts","",new[]{new[]{"Date","Paid to","For","Amount","Currency","File"},new[]{"2026-12-01","A","hotel","312.40","EUR","a.pdf"},new[]{"2026-12-02","=1+1","taxi","","USD","b.pdf"},new[]{"2026-12-03","C","meal","0.10","EUR","c.pdf"}},new[]{"Note"},when,new[]{"EUR","USD"});
            using(var file=System.IO.Packaging.Package.Open(spent,FileMode.Open,FileAccess.Read))
            using(var s=new StreamReader(file.GetPart(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative)).GetStream())){
                string xml=s.ReadToEnd();new System.Xml.XmlDocument{XmlResolver=null}.LoadXml(xml);
                Expect(xml.Contains("<c r=\"D6\" s=\"8\"><f>SUMIF($E$2:$E$4,E6,$D$2:$D$4)</f><v>312.5</v></c>") && xml.Contains("<c r=\"D7\" s=\"8\"><f>SUMIF($E$2:$E$4,E7,$D$2:$D$4)</f><v>0</v></c>") && xml.Contains("<autoFilter ref=\"A1:F4\"/>") && xml.Contains(">=1+1</t>"),"the sums of the receipts: "+xml);
            }
            DeskFiles.SaveTable(spent+"3.xlsx","Receipts","",new[]{new[]{"Date","Paid to","For","Amount","Currency","File"},new[]{"","A","fuel","1.2340","KWD","a.pdf"},new[]{"","B","fuel","2.3450","KWD","b.pdf"}},new[]{"Note"},when,new[]{"KWD"});
            using(var file=System.IO.Packaging.Package.Open(spent+"3.xlsx",FileMode.Open,FileAccess.Read))
            using(var s=new StreamReader(file.GetPart(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative)).GetStream())){
                string xml=s.ReadToEnd();
                Expect(xml.Contains("<c r=\"D5\" s=\"4\"><f>SUMIF($E$2:$E$3,E5,$D$2:$D$3)</f><v>3.579</v></c>"),"a sum with three decimals: "+xml);
            }
            // The facts end above where the source starts, however long its address is.
            var crowded=new DeskSheet.Table{Columns=new[]{"Price","Free plan","Founded","Seats","Support","Storage","Trial","Contract"}};
            string full=String.Join("; ",crowded.Columns.Select(c=>c+": "+String.Join(" ",Enumerable.Repeat("a long answer about "+c.ToLowerInvariant(),9))));
            crowded.Rows.Add(DeskSheet.RowFor("Acme",full+"; Source: https://shop.example/"+new String('b',1180),"","Finished",true,crowded.Columns));
            crowded.Rows.Add(DeskSheet.RowFor("Globex",full+"; Source: https://globex.example/p","","Finished",true,crowded.Columns));
            if(!String.IsNullOrEmpty(keep))DeskFiles.SavePresentation(Path.Combine(folder,"crowded.pptx"),task,crowded,when);
            var crowdedSlides=DeskFiles.Slides(task,crowded,when);
            foreach(string slide in crowdedSlides.Skip(crowdedSlides.Count-2)){
                var facts=System.Text.RegularExpressions.Regex.Match(slide,"name=\"Facts\".*?<a:off x=\"\\d+\" y=\"(\\d+)\"/><a:ext cx=\"\\d+\" cy=\"(\\d+)\"/>");
                var source=System.Text.RegularExpressions.Regex.Match(slide,"name=\"Source\".*?<a:off x=\"\\d+\" y=\"(\\d+)\"/>");
                Expect(facts.Success && source.Success,"a result's slide has no facts or no source");
                if(!facts.Success || !source.Success)continue;
                long factsEnd=Int64.Parse(facts.Groups[1].Value)+Int64.Parse(facts.Groups[2].Value), sourceTop=Int64.Parse(source.Groups[1].Value);
                Expect(factsEnd<sourceTop,"the facts reach "+factsEnd+" and the source starts at "+sourceTop);
            }
            foreach(var path in new[]{book,show})
                using(var file=System.IO.Packaging.Package.Open(path,FileMode.Open,FileAccess.Read)){
                    int parts=0;
                    foreach(var part in file.GetParts()){
                        if(part.ContentType.EndsWith("relationships+xml"))continue;
                        var doc=new System.Xml.XmlDocument{XmlResolver=null};
                        using(var stream=part.GetStream())doc.Load(stream);
                        parts++;
                        Expect(doc.DocumentElement!=null && !doc.OuterXml.Contains("<f>") && !doc.OuterXml.Contains("hlinkClick"),"a part of "+Path.GetFileName(path)+" has a formula or a link: "+part.Uri);
                    }
                    Expect(parts==(path==book?4:4+14),"the parts of "+Path.GetFileName(path)+": "+parts);
                }
            // A source is a link in the workbook, to the site its cell shows. Any other cell stays text.
            var named=new DeskSheet.Table{Columns=new[]{"Price"}};
            string[] opens={"https://a.example/p?x=1&y=2#z","HTTP://B.example",""};
            foreach(var source in opens.Concat(new[]{"https://bank.example@evil.example/","https://b\u00fccher.example/","from https://c.example/","file:///c:/x","=HYPERLINK(\"https://d.example\")",
                "https://\u0430pple.com/xn--pple-43d.com","https://\u202Eelpmaxe.knab//:sptth","https://a.example/\u202Ecod","https://a.example.","https://"}))
                named.Rows.Add(new DeskSheet.Row{Item="A",Cells=new[]{"5"},Source=source});
            string sources=Path.Combine(folder,"sources.xlsx");
            DeskFiles.SaveWorkbook(sources,task,named,when);
            using(var file=System.IO.Packaging.Package.Open(sources,FileMode.Open,FileAccess.Read)){
                var part=file.GetPart(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative));
                var goes=part.GetRelationships().Where(r=>r.TargetMode==System.IO.Packaging.TargetMode.External).ToDictionary(r=>r.Id,r=>r.TargetUri.OriginalString);
                string xml;using(var reader=new StreamReader(part.GetStream()))xml=reader.ReadToEnd();
                Expect(goes.Count==2 && goes["rId2"]==opens[0] && goes["rId3"]=="http://b.example/" && !xml.Contains("<f>") &&
                    xml.Contains("<autoFilter ref=\"A1:E14\"/><hyperlinks><hyperlink ref=\"C2\" r:id=\"rId2\"/><hyperlink ref=\"C3\" r:id=\"rId3\"/></hyperlinks></worksheet>"),
                    "the sources the workbook links: "+String.Join(" ",goes.Values));
            }
            using(var file=System.IO.Packaging.Package.Open(book,FileMode.Open,FileAccess.Read)){
                var doc=new System.Xml.XmlDocument{XmlResolver=null};
                using(var stream=file.GetPart(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative)).GetStream())doc.Load(stream);
                var texts=doc.GetElementsByTagName("t").Cast<System.Xml.XmlNode>().Select(n=>n.InnerText).ToList();
                Expect(texts.Count==10*10 && texts[0]=="Item" && texts[1]=="Cheapest paid plan" && texts[10]=="Acme" && texts[11].StartsWith("8 USD") &&
                    texts.Contains("Stark & Wayne <Labs>") && texts.Contains("Stopped after 30 turns without finishing"),"the workbook's first sheet is the table: "+texts.Count);
                Expect(doc.OuterXml.Contains("state=\"frozen\"") && doc.OuterXml.Contains("<autoFilter ref=\"A1:J10\""),"the workbook's header is frozen and filters are on");
            }
        }finally{
            if(String.IsNullOrEmpty(keep))Directory.Delete(folder,true);
        }
    }

    // A reported value against the text of the page it came from: no model, only what is written.
    static void Proof(){
        Expect(DeskProof.Flat("Population: 10,639,726 (2023)\n10.6 million; 1 234 567")=="population 10639726 2023 10.6 million 1234567","text is compared flat: "+DeskProof.Flat("Population: 10,639,726 (2023)\n10.6 million; 1 234 567"));
        string page=" "+DeskProof.Flat("Portugal. Capital: Lisbon. Population 10,639,726 (2023 estimate). Currency: Euro (EUR). Plans start at $12 a month.")+" ";
        Expect(DeskProof.OnPage("Lisbon",page)==true && DeskProof.OnPage("lisbon.",page)==true && DeskProof.OnPage("Porto",page)==false,"a name is on the page or it is not");
        Expect(DeskProof.OnPage("10,639,726",page)==true && DeskProof.OnPage("10639726 (2023)",page)==true && DeskProof.OnPage("10.6 million",page)==false &&
            DeskProof.OnPage("639",page)==false,"a number is found whole, however its digits are grouped, and never as a part of another");
        Expect(DeskProof.OnPage("Euro, the EUR",page)==true && DeskProof.OnPage("Euro or dollar",page)==false,"without a number, every word that says something must be there");
        Expect(DeskProof.OnPage("$12 a month",page)==true && DeskProof.OnPage("12 USD a month",page)==true && DeskProof.OnPage("$12 per user per month",page)==true &&
            DeskProof.OnPage("13 USD a month",page)==false && DeskProof.OnPage("\u20AC12 a month",page)==false,"with a number, the numbers must be there and the words around them are the model's own");
        // Seen with a real model: "$15 per user/month" given for a plan whose page said $10, and
        // counted as found because the page also said "15 pipelines". An amount is looked for with
        // its sign; a number given bare is found with or without one.
        string movements=" "+DeskProof.Flat("Change \u221212% Amount -$80 Growth +9% Range 10-15")+" ";
        Expect(DeskProof.OnPage("12%",movements)==false && DeskProof.OnPage("-12%",movements)==true &&
            DeskProof.OnPage("-9%",movements)==false && DeskProof.OnPage("9%",movements)==true &&
            DeskProof.OnPage("$80",movements)==false && DeskProof.OnPage("$-80",movements)==true &&
            DeskProof.OnPage("-80",movements)==true && DeskProof.OnPage("15",movements)==true,"direction matters: "+movements);
        // "Premium - $12" is a label and its price, and "$10 - $20" a range: no minus in either. A
        // dash that begins its line or its cell, or follows a colon, still is one.
        string dashes=" "+DeskProof.Flat("Premium - $12/month\nTeam $10 - $20\nActive 2020 - 2023\nAmount\t- $80\nChange: - 7%\n- 5%")+" ";
        Expect(DeskProof.OnPage("$12",dashes)==true && DeskProof.OnPage("$10-$20",dashes)==true && DeskProof.OnPage("$20",dashes)==true && DeskProof.OnPage("2020-2023",dashes)==true &&
            DeskProof.OnPage("-$20",dashes)==false && DeskProof.OnPage("-$12",dashes)==false && DeskProof.OnPage("-2023",dashes)==false,"a dash between two things is not a minus: "+dashes);
        Expect(DeskProof.OnPage("$80",dashes)==false && DeskProof.OnPage("-$80",dashes)==true && DeskProof.OnPage("7%",dashes)==false && DeskProof.OnPage("-7%",dashes)==true &&
            DeskProof.OnPage("5%",dashes)==false,"a spaced minus is still a minus: "+dashes);
        string losses=" "+DeskProof.Flat("Net $ - 80\nEPS | - 5%\nTeam 12 \u20AC - 20 \u20AC")+" ";
        Expect(DeskProof.OnPage("80",losses)==false && DeskProof.OnPage("-80",losses)==true && DeskProof.OnPage("5%",losses)==false && DeskProof.OnPage("-5%",losses)==true &&
            DeskProof.OnPage("20 \u20AC",losses)==true && DeskProof.OnPage("-20 \u20AC",losses)==false,"a minus after a currency sign or a bar is a minus, and one after an amount is not: "+DeskProof.Flat(losses));
        string prices=" "+DeskProof.Flat("Basic\n$10 per user/month\nBusiness\n$16 per user/month\nReleases\n15 pipelines\nStandard\n$\n8.48 per seat\nPremium $5USD\nSave 20% a year\nPro US$7 or 12 \u20AC")+" ";
        Expect(DeskProof.OnPage("$15 per user/month",prices)==false && DeskProof.OnPage("$15",prices)==false && DeskProof.OnPage("$10 per user/month",prices)==true &&
            DeskProof.OnPage("15 pipelines",prices)==true && DeskProof.OnPage("10 per user",prices)==true,"an amount is found with its sign, never as a bare number elsewhere: "+prices);
        Expect(DeskProof.OnPage("$8.48",prices)==true && DeskProof.OnPage("$5",prices)==true && DeskProof.OnPage("5 USD",prices)==true && DeskProof.OnPage("US $7",prices)==true &&
            DeskProof.OnPage("$7",prices)==true && DeskProof.OnPage("12\u20AC",prices)==true && DeskProof.OnPage("\u20AC12",prices)==false && DeskProof.OnPage("$12",prices)==false,"a sign stays with its number however the page spaces them: "+prices);
        string comma=" "+DeskProof.Flat("Ab \u20AC12,50 pro Monat. Team 1.234,5 \u20AC. Enterprise 8,10,12 seats. 10,639,726 users")+" ";
        Expect(DeskProof.OnPage("\u20AC12",comma)==false && DeskProof.OnPage("50",comma)==false && DeskProof.OnPage("\u20AC12,50",comma)==true && DeskProof.OnPage("\u20AC12.50",comma)==true &&
            DeskProof.OnPage("1.234,5 \u20AC",comma)==true && DeskProof.OnPage("234",comma)==false && DeskProof.OnPage("10 seats",comma)==true && DeskProof.OnPage("10,639,726",comma)==true,
            "a decimal comma keeps an amount whole: "+comma);
        Expect(DeskProof.OnPage("20%",prices)==true && DeskProof.OnPage("20",prices)==true && DeskProof.OnPage("15%",prices)==false,"a per cent sign stays with its number");
        Expect(DeskProof.OnPage("",page)==null && DeskProof.OnPage("not found",page)==null && DeskProof.OnPage("Yes",page)==null && DeskProof.OnPage("no",page)==null,"a bare yes or no, or nothing, is not looked for");
        // A model may group digits with ordinary spaces. Only the reported value is read that way: on a
        // page "5 100 g packs" may be two numbers.
        Expect(DeskProof.OnPage("10 639 726",page)==true && DeskProof.OnPage("about 10 639 726 people (2023)",page)==true && DeskProof.OnPage("10 639 727",page)==false &&
            DeskProof.OnPage("\u20AC1 200,50"," "+DeskProof.Flat("Total \u20AC1,200.50")+" ")==true && DeskProof.OnPage("10 639 726"," population 10 639 726 people ")==true && DeskProof.OnPage("5 100 g packs"," 5 100 g packs ")==true,"digits grouped with spaces in a value are one number");
        Expect(DeskProof.OnPage("Q1 200 users"," q1 grew to 200 users ")==true && DeskProof.OnPage("1 200 guests"," 1 room 200 seats ")==false && DeskProof.OnPage("5100"," 5 100 g packs ")==false && DeskProof.OnPage("5,100"," 5 100 g packs ")==false,"numbers that stand apart are not one number");
        // What a page denies is not found on it, and a value that denies something needs the page to say so.
        Func<string,string,DeskProof.Mark> look=(value,text)=>DeskProof.Look(value,new DeskProof.Page(text));
        Func<string,string,bool?> says=(value,text)=>{var mark=look(value,text);return mark==DeskProof.Mark.Nothing?(bool?)null:mark==DeskProof.Mark.Found;};
        foreach(var pair in new[]{new[]{"No free plan","Free plan available for everyone"},new[]{"Not included","Included in every plan"},new[]{"Not available","Available now"},
            new[]{"no trial","Start your free trial"},new[]{"Isn't included","Included"},new[]{"Doesn\u2019t expire","Links expire"},new[]{"Never expires","Expires"},new[]{"None included","Included"},
            new[]{"Without ads","Ads"},new[]{"Free plan unavailable","Phone support unavailable. Free plan available"},new[]{"Free plan not available","Phone support not available. Free plan available"},
            new[]{"$12, no contract","$12 a month with a contract"},new[]{"not $12","$12"},
            // The denial is another line's, another cell's or another sentence's.
            new[]{"No free plan","SSO\tNo\nFree plan\tYes"},new[]{"No free plan","SSO: no, free plan: yes"},new[]{"No free plan","Card needed? No. Free plan available"},new[]{"No free plan","Trial only? No \u2013 free plan available"}})
            Expect(says(pair[0],pair[1])==false,"a value that denies is found on a page that does not: "+pair[0]+" / "+pair[1]);
        foreach(var pair in new[]{new[]{"No free plan","There is no free plan, only a trial."},new[]{"Not included","Priority support: Not included."},new[]{"No free plan.","Pricing\nNo free plan\nTeam $12"},
            new[]{"Isn\u2019t included","SSO isn't included"},new[]{"Free plan: no","Free plan\tNo\tNo"},new[]{"$12, no contract","Team is $12, no contract."},new[]{"Without ads","Watch without ads"}})
            Expect(says(pair[0],pair[1])==true,"a value that denies as its page does is missing: "+pair[0]+" / "+pair[1]);
        foreach(string text in new[]{"No free plan","We don't offer a free plan","We don\u2019t offer a free plan","The free plan is not available","Free plan unavailable","Try it without a free plan","There was never a free plan",
            "No contract, free plan or trial","There is not a free plan, no card required","No card, no free plan","Free plan\tNo","Free plan: no","Free plan\nNo\nTrial\nYes","Free plan\nNot available","Is there a free plan? No.","Do you have a free plan?\nWe do not. Try Team.","None of the tools has a free plan"})
            Expect(says("Free plan",text)==false,"a value is found on a page that denies it: "+text);
        foreach(string text in new[]{"Free plan available for everyone","Free plan available, no card required.","Free plan (no credit card needed)","Free plan \u2014 no long-term contract","Not sure? Start with the free plan.","No contract. Free plan for everyone.","No ads\nFree plan\nNo card needed","Free plan\tYes\nSSO\tNo","We don't offer a free plan for teams.\nPersonal\nFree plan"})
            Expect(says("Free plan",text)==true,"a denial of something else hides a value: "+text);
        Expect(says("$12","Team is $12 a month, no contract")==true && says("14-day trial","No 14-day trial")==false && says("14-day trial","We don't have a 14-day trial")==false &&
            says("No.",page)==null && says("None",page)==null && says("Not found.",page)==null,"a number is found unless its own words are denied");
        // A number that names a thing, not an amount, is denied with it.
        foreach(var pair in new[]{new[]{"24/7 support","24/7 support\tNo"},new[]{"24/7 support","24/7 support\nNot available"},new[]{"SOC 2","SOC 2: No"},new[]{"SOC 2","Are you SOC 2 certified?\nWe are not."},
            new[]{"14-day trial","Is there a 14-day trial? No."},new[]{"14-day trial","A 14-day trial is not available."}})
            Expect(says(pair[0],pair[1])==false,"a number is found in what the page denies: "+pair[0]+" / "+pair[1]);
        foreach(var pair in new[]{new[]{"14-day trial","14-day trial, no credit card required"},new[]{"24/7 support","24/7 support\tYes\nSSO\tNo"},new[]{"SOC 2","No ads. SOC 2 certified."},new[]{"1.2 kg","Weight: 1.2 kg"},new[]{"5 GB","Starter\t5 GB\tYes\nSSO\tNo"}})
            Expect(says(pair[0],pair[1])==true,"a denial of something else hides a number: "+pair[0]+" / "+pair[1]);
        // A line that only denies speaks of the line before it.
        foreach(var pair in new[]{new[]{"Free plan","Free plan\nNo longer available"},new[]{"SSO","SSO\nNot available on this plan"},new[]{"SSO","SSO\nNot yet supported"},new[]{"SSO","SSO\nNot currently offered."},new[]{"SOC 2","SOC 2\nNot included in Team"},new[]{"SSO","SSO\nUnavailable on Free"}})
            Expect(says(pair[0],pair[1])==false,"a value is found though the next line denies it: "+pair[0]+" / "+pair[1]);
        Expect(says("SSO","SSO\nNot sure which plan to take? Ask us.")==true && says("Free plan","Free plan\nNo ads and no tracking")==true,"a line that denies something of its own hides the line before it");
        // An amount and a denial that stand apart on the page may belong to different plans.
        foreach(string text in new[]{"Team\n$12 per user\nmonth\nNo contract","Team $12 per user / month\nNo contract","$12 per user / month\nNo contract on Enterprise only"})
            Expect(look("$12, no contract",text)==DeskProof.Mark.Doubtful && says("$12",text)==true,"an amount with a denial that may be another plan's is not left to the person: "+text);
        Expect(says("$12, no contract","$12, no contract")==true,"an amount and the denial after it in the same words");
        foreach(string text in new[]{"Starter $12 a month\nYearly contract\nTeam $20 a month\nNo contract","No contract\nTeam $20\n$12 setup","$12 a month\nNo trial. Contract needed.","$20 per user\nNo contract"})
            Expect(says("$12, no contract",text)==false,"an amount and another plan's denial are found as one: "+text);
        // "Non-" is a part of its word, and a fee that is not charged is not the amount after it.
        Expect(says("Refundable","Non-refundable")==false && says("Members","Non-members $15")==false &&
            says("$12","Not $12 and $15")==false && says("$15","Not $12 and $15")==false && says("$12","No Basic and $12 plans")==false,"a value is found in what a no may be about");
        // There, but beside a no that may be about something else: the person looks. Never called missing.
        foreach(var pair in new[]{new[]{"$12","No contract, $12 a month"},new[]{"$12","No contract - $12 a month"},new[]{"$12","$12 a month, not billed yearly"},new[]{"$15","Non-members $15"},new[]{"$12","No setup fee and $12 a month"},new[]{"5 users","No contract, 5 users"},
            new[]{"1.2 kg","Weight: 1.2 kg without the stand"},new[]{"5 GB","Starter\t5 GB\tNo\tYes"},new[]{"1998","Founded in 1998, the company has never raised money."},new[]{"30 days","Returns within 30 days, no questions asked"},
            new[]{"SSO","SSO\tNo\tYes\tYes"},new[]{"99.9% uptime SLA","99.9% uptime SLA\tNo"},new[]{"20% student discount","Is there a 20% student discount? No."},new[]{"Hidden costs","Are there any hidden costs?\nOne price, no hidden costs."},
            new[]{"Free trial","Is there a free trial? No.\nFeel free to contact us.\nArchive a trial project."},new[]{"14-day trial","No 14-day trial.\nReturns within 14 days."},
            new[]{"Lock-in","Is there a lock-in?\nPay monthly, no contract."},new[]{"No free plan","Free plan available for everyone"},new[]{"Free plan","No free plan"}})
            Expect(look(pair[0],pair[1])==DeskProof.Mark.Doubtful,"a value beside a no is not left to the person: "+pair[0]+" / "+pair[1]+": "+look(pair[0],pair[1]));
        Expect(says("Free plan","Is there a free plan?\nYes, no card required.")==true && look("Free plan","Team $12")==DeskProof.Mark.Missing && look("No free plan","Team $12")==DeskProof.Mark.Missing,"a question answered with yes, and values the page does not have");
        // Two numbers side by side are not always one: a name's, and an amount with its unit.
        Expect(says("iPhone 15 256 GB","iPhone 15 Pro, Blue, 256 GB")==true && says("iPhone 15 256GB","iPhone 15 (256 GB)")==true && says("iPhone 15 256 GB","iPhone 15 Pro, 512 GB")==false && says("iPhone 15 256 GB","iPhone 14 with 256 GB, 15 in stock")==false &&
            says("about 1 200 guests","about 1 hour, 200 guests")==false && says("Room for 1 200 guests","Room for 1 bus and 200 guests")==false && says("iPhone 15 256 GB in 2024","iPhone 15, 256 GB")==false,"a name's number and the amount after it");
        // The closing aside is the answer itself for a value that names what it is about.
        foreach(var pair in new[]{new[]{"Contract","Is there a contract?\nPay monthly, no contract."},new[]{"Contracts","Contracts, no contract"},new[]{"Credit card required","Credit card required?\nStart free, no credit card required."},
            new[]{"Setup fee","Setup fee - no fee"},new[]{"Annual commitment","Annual commitment, no commitment"},new[]{"Free plan","We don't have a free plan with no credit card required"}})
            Expect(says(pair[0],pair[1])==false,"a value is found in what an aside denies: "+pair[0]+" / "+pair[1]);
        foreach(string text in new[]{"Free plan with no credit card required","Free plan, no sign-up fee","Free plan, no signup fees"})
            Expect(says("Free plan",text)==true,"an aside hides the value before it: "+text);
        var names=new[]{"Capital","Population","Free plan"};
        // Trips: made-up results in the shapes that travel pages write them.
        string trip="SFO\u2013JFK\n7:15\u202FAM \u2013 3:48\u202FPM\nNonstop\n5 hr 33 min\n$190\nround trip\nExample Air\n6:05 p.m.\u20132:40 a.m.+1\n1 stop\n$1,204";
        foreach(string right in new[]{"$190","$190 round trip","SFO-JFK","7:15 AM","7:15","7:15 AM - 3:48 PM","3:48 pm","Nonstop","5 hr 33 min","6:05 PM","2:40 AM","$1,204","Example Air"})
            Expect(says(right,trip)==true,"a fact of a flight is not found: "+right+" / "+DeskProof.Flat(trip));
        // An hour with and without its minutes is one time, each with its half of the day.
        foreach(var pair in new[]{new[]{"11 PM","Fri 5 PM\u201311 PM"},new[]{"9 AM","Opens 9:00 AM"},new[]{"9:00 AM","Opens 9 AM"},new[]{"9am","Opens 09:00 a.m."},new[]{"12:30 PM to 11 PM","12:30\u202FPM\u201311\u202FPM"},new[]{"11:00","Closes 11 PM"},new[]{"5-11 PM","5 PM\u201311 PM"},new[]{"5 to 11 PM","5\u201311 PM"}})
            Expect(DeskProof.Look(pair[0],new DeskProof.Page(pair[1]))==DeskProof.Mark.Found,"an hour on the page is not found: "+pair[0]+" in "+pair[1]);
        foreach(var pair in new[]{new[]{"11 PM","Opens 11 AM"},new[]{"11 PM","Room 11, open to 9 PM"},new[]{"9 AM","Opens 9:30 AM"},new[]{"9 AM","Closes 9:00 PM"},new[]{"1 PM","Closes 11 PM"}})
            Expect(DeskProof.Look(pair[0],new DeskProof.Page(pair[1]))==DeskProof.Mark.Missing,"an hour that is not on the page is found: "+pair[0]+" in "+pair[1]);
        foreach(string wrong in new[]{"7:48 AM","3:15 PM","7:15 PM","7:15 AM - 3:15 PM","15:48","$19","$204","$1,190"})
            Expect(says(wrong,trip)==false,"a fact that no flight has is found: "+wrong+" / "+DeskProof.Flat(trip));
        Expect(says("$190","Non-stop flight $190")==true && says("Non-stop","Non-stop flight $190")==true && says("$190","Not non-stop, $190")==false,"a non-stop flight denies its own price");
        string places="Example Inn\n$153\n4.4/5\n(6.5K)\n \u00B7 4-star hotel\nExample Grill\n4.7(1,250) \u00B7 $$ \u00B7 Italian\nOpen \u00B7 Closes 11:30 PM\nExample Bar\n4.1 \u00B7 $20\u201330";
        foreach(string right in new[]{"$153 a night","4.4/5 (6.5K)","4.4","4-star","$$","4.7 (1,250)","$$, Italian","closes 11:30 PM","$20-30","Italian"})
            Expect(says(right,places)==true,"a fact of a hotel or a restaurant is not found: "+right+" / "+DeskProof.Flat(places));
        foreach(string wrong in new[]{"$$$","$$$, 4.7","4.5/5","$15","closes 11:00 PM"})
            Expect(says(wrong,places)==false,"a fact that no place has is found: "+wrong+" / "+DeskProof.Flat(places));
        Expect(DeskProof.Words(names,new[]{"Lisbon","10,639,726","yes"},page)=="2 values found on its source page","every value that can be looked for is there: "+DeskProof.Words(names,new[]{"Lisbon","10,639,726","yes"},page));
        Expect(DeskProof.Words(names,new[]{"Lisbon","10.6 million","no"},page)=="Not on its source page as written: Population","a value that is not there as written is named");
        Expect(DeskProof.Words(names,new[]{"Lisbon","10,639,726","Free plan"},"Lisbon 10,639,726\nNo free plan")=="Its source page may say otherwise: Free plan" &&
            DeskProof.Words(names,new[]{"Porto","10,639,726","Free plan"},"Lisbon 10,639,726\nNo free plan")=="Not on its source page as written: Capital. Its source page may say otherwise: Free plan","a value beside a no is named: "+
            DeskProof.Words(names,new[]{"Porto","10,639,726","Free plan"},"Lisbon 10,639,726\nNo free plan"));
        Expect(DeskProof.Words(names,new[]{"Lisbon","","not found"},page)=="1 value found on its source page" && DeskProof.Words(names,new[]{"","not found","yes"},page)==null,"one value, and none");
        // What a source opens, and the words of its link: the real site, first and whole.
        string deep="https://"+String.Join(".",Enumerable.Repeat("accounts",24))+".evil.example";
        foreach(var pair in new[]{new[]{"see https://a.example/p?x=1&y=2#z.","https://a.example/p?x=1&y=2#z","a.example/p?x=1&y=2#z"},new[]{"HTTP://A.example:8080","http://a.example:8080/","a.example:8080"},
            new[]{"https://\u0430pple.com/id","https://xn--pple-43d.com/id","xn--pple-43d.com/id"},
            new[]{"https://a.example/caf\u00e9\u202ecod","https://a.example/caf%C3%A9%E2%80%AEcod","a.example/caf%C3%A9%E2%80%AEcod"},
            new[]{deep+"/"+new String('p',300),deep+"/"+new String('p',300),deep.Substring(8)+"/"+new String('p',118)+"\u2026"}}){
            string to=DeskProof.Opens(pair[0]);
            Expect(to==pair[1] && DeskProof.Shown(to)==pair[2],"what a source opens: "+pair[0]+" => "+to+" "+(to==null?"":DeskProof.Shown(to)));
        }
        foreach(var none in new[]{null,"","a.example/p","the pricing page","file:///c:/x","javascript:alert(1)","ms-settings:home","https://bank.example@evil.example/","https://bank.example:x@evil.example/","https://bank.example\\@evil.example/","https://a.example/"+new String('p',2000)})
            Expect(DeskProof.Opens(none)==null,"a source that opens nothing opens "+DeskProof.Opens(none));
        Expect(DeskProof.Link("see https://a.example/p?x=1 (pricing).")=="https://a.example/p?x=1" && DeskProof.Link("<https://a.example/p>.")=="https://a.example/p" &&
            DeskProof.Link("(https://en.wikipedia.org/wiki/Mercury_(planet))")=="https://en.wikipedia.org/wiki/Mercury_(planet)" && DeskProof.Link("(https://a.example/p).")=="https://a.example/p" &&
            DeskProof.Link("the pricing page")=="" && DeskProof.Link("file:///c:/users")=="" && DeskProof.Link("javascript:alert(1)")=="","the address in a source cell: "+DeskProof.Link("see https://a.example/p?x=1 (pricing)."));
        Expect(DeskProof.Address("https://www.A.example/Pricing/#plans")==DeskProof.Address("http://a.example/Pricing") && DeskProof.Address("https://a.example/Pricing")=="a.example/Pricing" &&
            DeskProof.Address("https://a.example/pricing")!=DeskProof.Address("https://a.example/Pricing") && DeskProof.Address("https://a.example/p?x=1")!=DeskProof.Address("https://a.example/p?x=2") &&
            DeskProof.Address("https://a.example:8443/p")=="a.example:8443/p" && DeskProof.Address("https://en.wikipedia.org/wiki/S%C3%A3o_Tom%C3%A9")==DeskProof.Address("https://en.wikipedia.org/wiki/São_Tomé") &&
            DeskProof.Address("https://a.example/s?q=tea%26sort%3Dprice")!=DeskProof.Address("https://a.example/s?q=tea&sort=price") && DeskProof.Address("https://a.example/a%2Fb")!=DeskProof.Address("https://a.example/a/b") &&
            DeskProof.Address("https://a.example/s?q=a%2Bb")!=DeskProof.Address("https://a.example/s?q=a+b") && DeskProof.Address("https://a.example/%7Euser?q=%c3%a9")==DeskProof.Address("https://a.example/~user?q=\u00E9") &&
            DeskProof.Address("https://a.example/s?q=tea+cup")==DeskProof.Address("https://a.example/s?q=tea%20cup") && DeskProof.Address("https://a.example/a+b")!=DeskProof.Address("https://a.example/a%20b") &&
            DeskProof.Renamed("https://www.a.example/s/an+inn","https://a.example/s/an+inn/@1,2?hl=en") && DeskProof.Renamed("https://a.example/s?q=an+inn","https://a.example/s?q=an%20inn&v=1") &&
            !DeskProof.Renamed("https://a.example/deep/list","https://a.example/") && !DeskProof.Renamed("https://a.example/deep/list","https://a.example/deep/lists") && !DeskProof.Renamed("https://a.example/","https://a.example/deals") &&
            !DeskProof.Renamed("https://a.example/room?id=5","https://a.example/room") && !DeskProof.Renamed("https://a.example/room?id=5","https://a.example/room?id=55") &&
            !DeskProof.Renamed("https://a.example/s","https://b.example/s") && !DeskProof.Renamed("https://a.example/s","about:blank") &&
            DeskProof.Address("about:blank")=="" && DeskProof.Address(null)=="","two addresses of the same page are the same: "+DeskProof.Address("https://www.A.example/Pricing/#plans"));
    }
    // Slides from a file (features/SlideFile.cs): every part is XML, every link inside leads somewhere, and nothing leads out.
    static void Outline(){
        string keep=Environment.GetEnvironmentVariable("DESK_CHECK_FILES"),path=Path.Combine(String.IsNullOrEmpty(keep)?Path.GetTempPath():keep,"outline-"+Guid.NewGuid().ToString("N")+".pptx");
        var items=new List<SlideItem>{
            new SlideItem{Title="Bees see colours we cannot",Points="Ultraviolet marks lead to the nectar\n\n \u2022 Red looks black to a bee\nA <bee> & \"its\" eye\u0001",Say="Start with the photo.",Page=2},
            new SlideItem{Title="A title that goes on for so long that it needs a second line on the slide to be read at all",Points=String.Join("\n",Enumerable.Repeat("A line that is long enough to be broken in two on a slide of the usual width, as many are",7))},
            new SlideItem{Title="Only a title"},new SlideItem{Title=new String('\u05d0',100),Points="2. \u05d3\u05d1\u05d5\u05e8\u05d9\u05dd"}};
        try{
            DeskFiles.SaveOutline(path,"How bees find flowers","Biology, week 3",items);
            var seen=new Dictionary<string,string>();
            using(var file=System.IO.Packaging.Package.Open(path,FileMode.Open,FileAccess.Read)){
                foreach(var part in file.GetParts()){
                    if(part.ContentType.EndsWith("relationships+xml"))continue;
                    foreach(var link in part.GetRelationships())Expect(link.TargetMode==System.IO.Packaging.TargetMode.Internal && file.PartExists(System.IO.Packaging.PackUriHelper.ResolvePartUri(part.Uri,link.TargetUri)),"a link in "+part.Uri+" leads nowhere: "+link.TargetUri);
                    var doc=new System.Xml.XmlDocument{XmlResolver=null};
                    using(var stream=part.GetStream())doc.Load(stream);
                    seen[part.Uri.ToString()]=doc.OuterXml;
                    foreach(System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(doc.OuterXml,"r:id=\"(\\w+)\""))Expect(part.RelationshipExists(m.Groups[1].Value),part.Uri+" names a link it does not have: "+m.Value);
                }
            }
            Expect(seen.Keys.Count(k=>k.StartsWith("/ppt/slides/"))==5 && seen.Keys.Count(k=>k.StartsWith("/ppt/notesSlides/"))==1 && seen["/ppt/notesSlides/notesSlide1.xml"].Contains("Start with the photo."),"the parts of the slides: "+String.Join(" ",seen.Keys));
            string one=seen["/ppt/slides/slide2.xml"];
            Expect(one.Contains("<a:t>Red looks black to a bee</a:t>") && one.Contains("A &lt;bee&gt; &amp; \"its\" eye</a:t>") && System.Text.RegularExpressions.Regex.Matches(one,"<a:p>").Count==1+3+1,"the lines of a slide: "+one);
            Expect(seen["/ppt/slides/slide3.xml"].Contains("fontScale") && !one.Contains("fontScale"),"long text is not made small, or short text is");
            Expect(!one.Contains("rtl=") && seen["/ppt/slides/slide5.xml"].Contains("<a:pPr algn=\"r\" rtl=\"1\" />") && seen["/ppt/slides/slide5.xml"].Contains("fontScale=\"75000\""),"Hebrew runs from left to right, or a long title is not made small");
        }finally{if(String.IsNullOrEmpty(keep))File.Delete(path);}
    }
    // A document from a file (features/PaperFile.cs).
    static void Paper(){
        Expect(DeskFiles.OnLetter("US") && DeskFiles.OnLetter("ca") && !DeskFiles.OnLetter("DE") && !DeskFiles.OnLetter(null),"the paper of a country");
        string keep=Environment.GetEnvironmentVariable("DESK_CHECK_FILES"),path=Path.Combine(String.IsNullOrEmpty(keep)?Path.GetTempPath():keep,"paper-"+Guid.NewGuid().ToString("N")+".docx");
        var parts=new List<SlideItem>{
            new SlideItem{Title="What bees see",Points="Bees see ultraviolet light, which leads them to the nectar. A <bee> & \"its\" eye\u0001.\n\n- Red looks black to them\n\u2022 Blue is bright"},
            new SlideItem{Points="A part without a heading."},new SlideItem{Title="\u05d3\u05d1\u05d5\u05e8\u05d9\u05dd",Points="- \u05d3\u05d1\u05e9"}};
        try{
            DeskFiles.SavePaper(path,"","",new List<SlideItem>{new SlideItem{Points="Dear Ann"}},false);
            using(var file=System.IO.Packaging.Package.Open(path,FileMode.Open,FileAccess.Read))Expect(!file.PartExists(new Uri("/word/footer1.xml",UriKind.Relative)) && file.PartExists(new Uri("/word/settings.xml",UriKind.Relative)),"a letter has a page number");
            File.Delete(path);
            DeskFiles.SavePaper(path,"How bees find flowers","Study guide",parts,true);
            var seen=new Dictionary<string,string>();
            using(var file=System.IO.Packaging.Package.Open(path,FileMode.Open,FileAccess.Read)){
                foreach(var part in file.GetParts()){
                    if(part.ContentType.EndsWith("relationships+xml"))continue;
                    foreach(var link in part.GetRelationships())Expect(link.TargetMode==System.IO.Packaging.TargetMode.Internal && file.PartExists(System.IO.Packaging.PackUriHelper.ResolvePartUri(part.Uri,link.TargetUri)),part.Uri+" leads nowhere, or out");
                    var doc=new System.Xml.XmlDocument{XmlResolver=null};
                    using(var stream=part.GetStream())doc.Load(stream);
                    seen[part.Uri.ToString()]=doc.OuterXml;
                }
            }
            string text=seen["/word/document.xml"];
            foreach(System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(text,"w:pStyle w:val=\"(\\w+)\""))Expect(seen["/word/styles.xml"].Contains("w:styleId=\""+m.Groups[1].Value+"\""),"no style "+m.Groups[1].Value);
            Expect(System.Text.RegularExpressions.Regex.Matches(text,"\"ListBullet\"").Count==3 && System.Text.RegularExpressions.Regex.Matches(text,"\"Heading1\"").Count==2 && System.Text.RegularExpressions.Regex.Matches(text,"<w:p>").Count==9 && text.Contains(">Red looks black to them<") &&
                text.Contains("A &lt;bee&gt; &amp; \"its\" eye.") && System.Text.RegularExpressions.Regex.Matches(text,"<w:bidi />").Count==2 && text.Contains("w:w=\"12240\""),"the words of the document: "+text);
        }finally{if(String.IsNullOrEmpty(keep))File.Delete(path);}
    }
    static int Main(string[] argv){
        Rules();
        Sheet();
        Outline();
        Paper();
        Proof();
        Person();
        var one=new OneThread();
        SynchronizationContext.SetSynchronizationContext(one);
        var slow=Slow();
        one.Run(slow);
        if(slow.IsFaulted){failures++;Console.WriteLine("FAIL the slow browser check threw: "+slow.Exception.InnerException);}
        if(argv.Length>0){
            var run=Browser(argv[0],argv.Length>1?argv[1]:null);
            one.Run(run);
            if(run.IsFaulted){failures++;Console.WriteLine("FAIL the browser check threw: "+run.Exception.InnerException);}
        }else Console.WriteLine("no browser given: rules only");
        if(failures==0)Console.WriteLine("desk link: "+checks+" checks passed");
        return failures==0?0:1;
    }
}
