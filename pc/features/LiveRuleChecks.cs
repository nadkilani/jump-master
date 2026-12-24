using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

// Scripted cases for LiveRules.cs and the audio seam in LiveAudio.cs, with no
// device and no window. The same cases run in pc/check/live (any OS, .NET 8)
// and in Check_Live (JumpMaster.exe --check). `expect(ok, what)` counts a
// failure when ok is false.
static class LiveRuleChecks {
    // A WAV file in memory: a tone, `rate` Hz, `channels`, 16 bit, `ms` long.
    static int Rest(double quiet,double alone){return LiveRules.Rest(TimeSpan.FromMinutes(quiet),TimeSpan.FromMinutes(alone));}
    public static byte[] Tone(int rate,int channels,int ms){
        int frames=rate*ms/1000;
        var data=new byte[frames*channels*2];
        for(int i=0;i<frames;i++){
            short v=(short)(Math.Sin(2*Math.PI*440*i/rate)*8000);
            for(int c=0;c<channels;c++){int o=(i*channels+c)*2;data[o]=(byte)(v&0xFF);data[o+1]=(byte)((v>>8)&0xFF);}
        }
        var s=new MemoryStream();
        var w=new BinaryWriter(s);
        w.Write(System.Text.Encoding.ASCII.GetBytes("RIFF"));w.Write(36+data.Length);w.Write(System.Text.Encoding.ASCII.GetBytes("WAVE"));
        w.Write(System.Text.Encoding.ASCII.GetBytes("fmt "));w.Write(16);w.Write((short)1);w.Write((short)channels);
        w.Write(rate);w.Write(rate*channels*2);w.Write((short)(channels*2));w.Write((short)16);
        w.Write(System.Text.Encoding.ASCII.GetBytes("data"));w.Write(data.Length);w.Write(data);
        w.Flush();
        return s.ToArray();
    }

    public static void Run(Action<bool,string> expect){
        Audio(expect);
        Voice(expect);
        Barge(expect);
        Early(expect);
        Requests(expect);
        Shared(expect);
        Marker(expect);
        Keys(expect);
        Looks(expect);
    }

    // What the home screen, the companion bar and the Drive pointer say and draw during Live.
    static void Looks(Action<bool,string> expect){
        expect(LiveRules.LiveWord(true,false,false,false)=="Listening","an open microphone is listening");
        expect(LiveRules.LiveWord(true,true,true,true)=="Muted","muted says so before anything else");
        expect(LiveRules.LiveWord(true,false,true,true)=="Speaking","a playing reply is speaking");
        expect(LiveRules.LiveWord(true,false,false,true)=="Working","a recent step is working");
        expect(LiveRules.LiveWord(false,false,false,false)=="Starting","no microphone yet is starting");

        expect(LiveRules.MeterFraction(0)==0 && LiveRules.MeterFraction(-1)==0 && LiveRules.MeterFraction(Double.NaN)==0,"silence is an empty bar");
        expect(LiveRules.MeterFraction(32767)==1,"full scale is a full bar");
        double quiet=LiveRules.MeterFraction(BargeIn.FloorRms), speech=LiveRules.MeterFraction(3000);
        expect(quiet>0 && quiet<speech && speech<1,"louder is taller: "+quiet.ToString("0.00")+" < "+speech.ToString("0.00"));
        expect(LiveRules.MeterFraction(BargeIn.Rms(Level(3000,40)))>0.5,"speech fills more than half the bar");
        expect(LiveRules.BarHeight(0,6,34)==6 && LiveRules.BarHeight(1,6,34)==34 && LiveRules.BarHeight(2,6,34)==34 && LiveRules.BarHeight(Double.NaN,6,34)==6,"bar heights stay between the least and the most");
        var history=new double[]{.1,.2,.3,.4,.5};
        LiveRules.Push(history,.9);
        expect(history[0]==.2 && history[4]==.9,"the meter keeps the newest levels, oldest first");

        expect(LiveRules.Tail("Open Notepad and write a shopping list",24)=="\u2026write a shopping list","a long request shows its end from a word start: "+LiveRules.Tail("Open Notepad and write a shopping list",24));
        expect(LiveRules.Tail("  Open   Notepad ",24)=="Open Notepad","a short request shows whole, spaces tidied");
        expect(LiveRules.Tail("abcdef\U0001F680x",3)=="\u2026\U0001F680x","keep both halves of a symbol");
        expect(LiveRules.Tail("abcdefe\u0301x",3)=="\u2026e\u0301x","keep the accent with its letter");
        expect(LiveRules.Tail(null,24)=="","no request, no words");
        expect(LiveRules.Tail(new string('x',40),10)=="\u2026"+new string('x',9),"one long word is cut, not lost");

        expect(LiveRules.PointerLabel("click","Notepad")=="Clicking in Notepad","a click names the app");
        expect(LiveRules.PointerLabel("type","Notepad")=="Typing in Notepad","typing names the app");
        expect(LiveRules.PointerLabel("double","")=="Double-clicking","with no app, the verb alone");
        expect(LiveRules.PointerLabel("press","Notepad")=="Pressing keys","keys stay two words");
        expect(LiveRules.PointerLabel("say","Notepad")==null && LiveRules.PointerLabel(null,null)==null,"a step that is not input has no label");
    }

    // The audio seam: a WAV source becomes 40 ms chunks of 24 kHz mono, the way
    // the microphone delivers them, and every chunk fits one `audio` line.
    static void Audio(Action<bool,string> expect){
        var pcm=LivePcm.FromWav(Tone(16000,2,1000));
        expect(pcm!=null && Math.Abs(pcm.Length-LivePcm.BytesPerSecond)<=4,"a 1 s 16 kHz stereo WAV is 1 s of 24 kHz mono: "+(pcm==null?-1:pcm.Length));
        expect(LivePcm.FromWav(new byte[]{1,2,3})==null && LivePcm.FromWav(null)==null,"something that is not a WAV is refused");
        var same=LivePcm.FromWav(Tone(24000,1,200));
        expect(same!=null && same.Length==LivePcm.BytesPerSecond/5,"24 kHz mono passes through");
        var chunks=new List<byte[]>();
        using(var mic=new WavMicrophone(pcm,false)){
            mic.Start(c=>chunks.Add(c),why=>expect(false,"the WAV source failed: "+why));
            expect(chunks.Count==25,"1 s gives 25 chunks of 40 ms: "+chunks.Count);
            expect(chunks.Take(chunks.Count-1).All(c=>c.Length==LivePcm.ChunkBytes),"every chunk but the last is 40 ms");
            expect(chunks.All(c=>c.Length<=LivePcm.MaxChunkBytes && c.Length%2==0),"every chunk fits one audio line and holds whole samples");
            expect(chunks.Sum(c=>c.Length)==pcm.Length,"no audio is lost or added");
            mic.Stop();
            expect(!mic.Open,"Stop closes the source");
        }
        var chunker=new PcmChunker(LivePcm.ChunkBytes);
        var got=chunker.Add(new byte[1000],1000);
        expect(got.Count==0,"less than a chunk waits");
        got=chunker.Add(new byte[3000],3000);
        expect(got.Count==2 && got.All(c=>c.Length==1920),"4000 bytes give 2 chunks");
        var rest=chunker.Flush();
        expect(rest!=null && rest.Length==160,"the rest is flushed at the end");
        expect(chunker.Flush()==null,"nothing left after a flush");
    }

    // The speaker: queued voice plays by the clock; an interrupt drops it at once.
    static void Voice(Action<bool,string> expect){
        double now=1000;
        var sink=new NullSpeaker();
        var voice=new LiveVoice(sink,()=>now);
        expect(!voice.Playing,"nothing plays at the start");
        for(int i=0;i<10;i++)voice.Play(new byte[LivePcm.ChunkBytes]);
        expect(sink.Chunks==10 && sink.Bytes==10*LivePcm.ChunkBytes,"every voice chunk reaches the speaker");
        expect(Math.Abs(voice.Clock.Until-1400)<0.01,"10 chunks play for 400 ms: "+voice.Clock.Until);
        now=1200;
        expect(voice.Playing,"the reply is playing");
        voice.Interrupt();
        expect(sink.Drops==1 && voice.Clock.Queued==0 && voice.Clock.Dropped==10,"an interrupt drops the queued voice");
        expect(Math.Abs(voice.Clock.Until-1200)<0.01,"after an interrupt nothing is left to play");
        now=1200+VoiceClock.TailMs+1;
        expect(!voice.Playing,"the reply is over after the tail");
        voice.Play(new byte[LivePcm.ChunkBytes]);
        expect(voice.Playing && Math.Abs(voice.Clock.Until-(now+40))<0.01,"new voice after the interrupt plays from now");
        voice.Play(null);voice.Play(new byte[1]);
        expect(sink.Chunks==11,"empty voice is skipped");
        now+=1000;voice.Interrupt();
        expect(sink.Drops==2 && voice.Clock.Dropped==10,"an interrupt after the reply ended drops nothing more");
        voice.Dispose();

        // The microphone while the reply plays.
        expect(Rest(8.9,8.9)==0 && Rest(9,9)==1 && Rest(10,10)==2 && Rest(500,500)==2 && Rest(0.5,45)==0 && Rest(0.5,59)==1 && Rest(0.5,60)==2,"a session nobody uses ends");
        expect(LiveRules.SendMicrophone(false,false,false),"speakers, quiet: the microphone is sent");
        expect(!LiveRules.SendMicrophone(false,false,true),"speakers, reply playing: the microphone is held back");
        expect(LiveRules.SendMicrophone(false,true,true),"headphones: the person can talk over the reply");
        expect(!LiveRules.SendMicrophone(true,true,false) && !LiveRules.SendMicrophone(true,false,false),"muted: nothing is sent");
        expect(LiveRules.MicState(true,false)=="Listening" && LiveRules.MicState(true,true)=="Muted","the companion says it is listening as soon as the microphone is open");
        expect(LiveRules.MicState(false,false)=="Live","with no microphone open it does not say it is listening");
    }

    public static byte[] Level(int value,int ms){
        var b=new byte[LivePcm.BytesPerSecond*ms/1000];
        for(int i=0;i<b.Length;i+=2){b[i]=(byte)(value&0xFF);b[i+1]=(byte)((value>>8)&0xFF);}
        return b;
    }
    // Talking over the reply on speakers: held back while it plays, sent once the person clearly speaks.
    static void Barge(Action<bool,string> expect){
        expect(Math.Abs(BargeIn.Rms(Level(1000,40))-1000)<0.01 && Math.Abs(BargeIn.Rms(Level(-1000,40))-1000)<0.01 && BargeIn.Rms(new byte[0])==0,"the level of a chunk");
        expect(VoiceClock.TailMs==250,"the tail after the reply is 250 ms: "+VoiceClock.TailMs);
        var b=new BargeIn();
        expect(b.Hear(Level(300,40),false,-1).Count==1,"no reply: the microphone goes out");
        // The first 300 ms of a reply: its echo.
        int sent=0;
        for(int i=0;i<8;i++)sent+=b.Hear(Level(300,40),true,0).Count;
        expect(sent==0 && Math.Abs(b.Echo-300)<0.01,"the start of the reply is held and measured as the echo: "+b.Echo);
        expect(Math.Abs(b.Threshold-750)<0.01,"speech must be 2.5 times the echo: "+b.Threshold);
        for(int i=0;i<10;i++)sent+=b.Hear(Level(700,40),true,0).Count;
        expect(sent==0 && b.Count==0,"louder echo below the threshold stays held back");
        for(int i=0;i<3;i++)sent+=b.Hear(Level(2000,40),true,0).Count;
        expect(sent==0 && !b.Fired,"120 ms of speech is not yet a barge-in");
        var out1=b.Hear(Level(2000,40),true,0);
        expect(b.Fired && b.Count==1,"150 ms of speech over the reply is a barge-in");
        expect(out1.Count==12 && out1.Sum(c=>c.Length)==12*LivePcm.ChunkBytes && BargeIn.Rms(out1[out1.Count-1])==2000 && BargeIn.Rms(out1[7])==700,
            "the last 480 ms held back go out, oldest first: "+out1.Count+" chunks");
        expect(b.Hear(Level(10,40),true,0).Count==1 && !b.Fired,"after the barge-in everything goes out while the reply's tail lasts");
        expect(b.Hear(Level(10,40),false,0).Count==1,"after the reply everything goes out");
        // The next reply: the echo estimate moves, the floor still holds.
        for(int i=0;i<8;i++)sent+=b.Hear(Level(100,40),true,5000).Count;
        expect(sent==0 && Math.Abs(b.Echo-240)<0.01,"a running estimate over the replies: "+b.Echo);
        expect(Math.Abs(b.Threshold-BargeIn.FloorRms)<0.01,"a quiet room uses the floor: "+b.Threshold);
        for(int i=0;i<10;i++)sent+=b.Hear(Level(500,40),true,5000).Count;
        expect(sent==0 && b.Count==1,"below the floor is never speech");
        expect(b.HeldBytes<=LivePcm.BytesPerSecond*BargeIn.KeepMs/1000,"the ring keeps 500 ms at most: "+b.HeldBytes);
        // Speech while the echo is still measured does not cut the reply.
        for(int i=0;i<7;i++)sent+=b.Hear(Level(4000,40),true,9000).Count;
        expect(sent==0 && b.Count==1,"nothing fires while the echo is measured");

        // The voice after a barge-in: dropped until the model says it was interrupted.
        double now=0;
        var sink=new NullSpeaker();
        var voice=new LiveVoice(sink,()=>now);
        voice.Play(new byte[LivePcm.ChunkBytes*5]);
        now=50;
        voice.Cut();
        expect(sink.Drops==1 && voice.Clock.Until==50,"a barge-in stops the reply at once");
        voice.Play(new byte[LivePcm.ChunkBytes]);
        expect(sink.Chunks==1 && voice.Hushed==1,"voice still on its way is dropped");
        voice.Interrupt();
        voice.Play(new byte[LivePcm.ChunkBytes]);
        expect(sink.Chunks==2,"after the model's interrupt the next reply plays");
        voice.Cut();
        now+=BargeIn.InFlightMs+1;
        voice.Play(new byte[LivePcm.ChunkBytes]);
        expect(sink.Chunks==3,"with no interrupt from the model voice plays again after "+BargeIn.InFlightMs+" ms");
    }

    // Audio heard before the session is up: kept in order, bounded, sent as soon as it can be.
    static void Early(Action<bool,string> expect){
        var early=new EarlyAudio();
        expect(early.Limit==15*LivePcm.BytesPerSecond,"the newest 15 s are kept");
        var all=new MemoryStream();
        for(int i=0;i<30;i++){
            var c=new byte[i%3==0?960:LivePcm.ChunkBytes];
            for(int b=0;b<c.Length;b++)c[b]=(byte)(i+b);
            early.Add(c);all.Write(c,0,c.Length);
        }
        early.Add(null);early.Add(new byte[0]);
        var lines=early.Drain(LivePcm.MaxChunkBytes);
        var joined=new MemoryStream();foreach(var l in lines)joined.Write(l,0,l.Length);
        expect(joined.ToArray().SequenceEqual(all.ToArray()),"what was heard comes out in order, nothing lost or added");
        expect(lines.All(l=>l.Length<=LivePcm.MaxChunkBytes && l.Length%2==0),"every line fits one audio line and holds whole samples");
        expect(lines.Count<30,"lines are joined: "+lines.Count);
        expect(early.Bytes==0 && early.Drain(LivePcm.MaxChunkBytes).Count==0,"a drain empties it");
        // 20 s while connecting: the oldest 5 s are let go.
        for(int i=0;i<500;i++){var c=new byte[LivePcm.ChunkBytes];c[0]=(byte)(i%251);early.Add(c);}
        expect(early.Bytes==15*LivePcm.BytesPerSecond && early.Dropped==5*LivePcm.BytesPerSecond,"20 s heard, 15 s kept: "+early.Bytes+" kept, "+early.Dropped+" let go");
        lines=early.Drain(LivePcm.MaxChunkBytes);
        expect(lines.Count>0 && lines[0][0]==(byte)(125%251) && lines[lines.Count-1][lines[lines.Count-1].Length-LivePcm.ChunkBytes]==(byte)(499%251),"the newest are the ones kept");
        early.Add(new byte[LivePcm.MaxChunkBytes*2+40]);
        var split=early.Drain(LivePcm.MaxChunkBytes);
        expect(split.Count==3 && split[0].Length==LivePcm.MaxChunkBytes && split[2].Length==40,"a long piece is split into lines");
        early.Add(new byte[100]);early.Clear();
        expect(early.Bytes==0 && early.Drain(100).Count==0,"Clear lets everything go");

        // Starting: a press while a start is under way ends the start.
        expect(LiveRules.Press(false,false)==LiveRules.Start,"a press with no session starts one");
        expect(LiveRules.Press(true,false)==LiveRules.End,"a press during a session ends it");
        expect(LiveRules.Press(false,true)==LiveRules.End && LiveRules.Press(true,true)==LiveRules.End,"a press while one is starting ends the start, it never starts a second");
        var ms=new Dictionary<string,double>{{"listening",3.4},{"worker_ready",182},{"live_on",705.6},{"first_audio",707}};
        expect(LiveRules.StartSummary(ms)=="Last start, after the press: microphone open 3 ms, worker ready 182 ms, Live connected 706 ms, model hearing you 707 ms.","the start in one line: "+LiveRules.StartSummary(ms));
        expect(LiveRules.StartSummary(new Dictionary<string,double>())==null && LiveRules.StartSummary(null)==null,"no line before a start");
    }

    // Requests: Live, Drive and the whole desktop.
    static void Requests(Action<bool,string> expect){
        var keys=new string[12];keys[3]="gem-key";keys[1]="oa-key";
        expect(LiveRules.KeyFor(0,"",keys)=="gem-key" && LiveRules.KeyFor(1,null,keys)=="gem-key","Gemini live reuses the saved Gemini key");
        expect(LiveRules.KeyFor(2,"",keys)=="oa-key","OpenAI realtime reuses the saved OpenAI key");
        expect(LiveRules.KeyFor(2," own ",keys)=="own","a live key of its own comes first");
        expect(LiveRules.KeyFor(0,"",new string[12])=="","no key without one");
        expect(LiveRules.KeyFor(9,"",keys)=="gem-key","an unknown saved provider is Gemini live");

        // A Live key alone starts Live: the request names a service that can take it.
        expect(LiveRules.Planner(0,true,0)==3 && LiveRules.Planner(0,true,2)==1,"the offline demo: Live names the Live key's service");
        expect(LiveRules.Planner(7,true,0)==3,"local commands: Live names the Live key's service");
        expect(LiveRules.Planner(1,false,0)==3,"OpenAI with no key and Gemini live: Gemini");
        expect(LiveRules.Planner(2,true,0)==2 && LiveRules.Planner(5,true,2)==5,"a service that can run keeps planning");
        expect(LiveRules.KeyNeeded.Contains("Gemini") && LiveRules.KeyNeeded.Contains("OpenAI"),"the missing key line names both services");
        // Background needs one app; said before it starts.
        expect(LiveRules.ScopeProblem(2,false,1)=="Background works inside one app. Choose an app, or switch to Drive.","Background on the whole desktop or a display");
        expect(LiveRules.ScopeProblem(2,true,1)==null && LiveRules.ScopeProblem(3,false,1)==null && LiveRules.ScopeProblem(0,false,1)==null,"Background in an app, Drive and dry run anywhere");
        expect(LiveRules.ScopeProblem(2,false,7)==null && LiveRules.ScopeProblem(2,false,0)==null,"local commands and the demo say it their own way");

        var r=new Dictionary<string,object>{{"task","old text"},{"mode","drive"}};
        LiveRules.AddLive(r,0,"",true,"gem-key");
        var live=r["live"] as Dictionary<string,object>;
        expect(live!=null && (string)live["provider"]=="gemini-live" && (bool)live["speak"] && !live.ContainsKey("model"),"live carries the provider and speak");
        expect((string)r["live_key"]=="gem-key" && (string)r["task"]=="" && (string)r["mode"]=="drive","a live request has no task and keeps its mode");
        LiveRules.AddLive(r,2,"gpt-x",false,"k",1200);
        live=(Dictionary<string,object>)r["live"];
        expect((string)live["provider"]=="openai-realtime" && (string)live["model"]=="gpt-x" && !(bool)live["speak"] && (int)live["silence_ms"]==1200,"a chosen model and pause are sent");
        expect(LiveRules.SilenceValue(0)==300 && LiveRules.SilenceValue(1)==400 && LiveRules.SilenceValue(2)==1200 && LiveRules.SilenceValue(99)==400,"pause choices fall back to the balanced 400 ms");

        LiveRules.AddLive(r,2,"",false,"k",700,true);
        live=(Dictionary<string,object>)r["live"];
        expect((bool)live["semantic_turns"] && !live.ContainsKey("silence_ms"),"OpenAI chooses when speech ends");
        LiveRules.AddLive(r,0,"",false,"k",700,true);
        live=(Dictionary<string,object>)r["live"];
        expect(!live.ContainsKey("semantic_turns") && (int)live["silence_ms"]==700,"Gemini keeps its pause");
        expect(!live.ContainsKey("visual_changes"),"pictures alongside controls start off");
        foreach(int service in new[]{0,1,2}){
            LiveRules.AddLive(r,service,"",false,"k",400,false,true);
            live=(Dictionary<string,object>)r["live"];
            expect(live.ContainsKey("visual_changes")==(service==0),"only Gemini Live can follow visual changes");
        }
        var whole=new Dictionary<string,object>();
        LiveRules.AddScope(whole,"",false,false);
        expect(whole.ContainsKey("whole") && (bool)whole["whole"],"the whole desktop sends whole");
        foreach(var c in new[]{Tuple.Create("1234-5678",false,false),Tuple.Create("display:2:0,0,10,10",false,false),Tuple.Create("",true,false),Tuple.Create("",false,true)}){
            var other=new Dictionary<string,object>();
            LiveRules.AddScope(other,c.Item1,c.Item2,c.Item3);
            expect(!other.ContainsKey("whole"),"no whole for an app, a display, the demo or local commands: "+c);
        }
    }

    // What is shared is asked once per service and kind of scope.
    static void Shared(Action<bool,string> expect){
        expect(LiveRules.ScopeKind("",MonitorMap.Prefix)==LiveRules.ScopeWhole,"no identity is the whole desktop");
        expect(LiveRules.ScopeKind("display:2:0,0,1,1",MonitorMap.Prefix)==LiveRules.ScopeDisplay,"a display");
        expect(LiveRules.ScopeKind("4312-1",MonitorMap.Prefix)==LiveRules.ScopeApp,"an app");
        string a=LiveRules.SharedKey("OpenAI gpt-4.1-mini",LiveRules.ScopeWhole);
        string b=LiveRules.SharedKey("OpenAI gpt-4.1-mini",LiveRules.ScopeApp);
        string c=LiveRules.SharedKey("Anthropic claude",LiveRules.ScopeWhole);
        string[] seen=null;
        expect(!LiveRules.Seen(seen,a),"asked the first time");
        seen=LiveRules.Remember(seen,a);
        expect(LiveRules.Seen(seen,a),"not asked again for the same service and scope");
        expect(!LiveRules.Seen(seen,b),"asked again for another kind of scope");
        expect(!LiveRules.Seen(seen,c),"asked again for another service");
        seen=LiveRules.Remember(seen,a);
        expect(seen.Length==1,"remembered once");
        seen=LiveRules.Remember(seen,c);
        expect(seen.Length==2 && LiveRules.Seen(seen,c),"a second service is remembered too");
        expect(LiveRules.SharedKey(" OpenAI X ","whole")==LiveRules.SharedKey("openai x","whole"),"the key ignores case and spaces");
    }

    // The pointer marker: physical pixels to DIPs on the display under the point.
    static void Marker(Action<bool,string> expect){
        var primary=new MonitorArea(new Box(0,0,1920,1080),new Box(0,0,1920,1080),new Box(0,0,1920,1040),1,1,true);
        var left=new MonitorArea(new Box(-2880,0,2880,1620),new Box(-2880,0,2880,1620),new Box(-2880,0,2880,1580),1.5,1.5,false);
        var all=new[]{primary,left};
        var m=LiveRules.MarkerAt(all,960,540,24);
        expect(m!=null && m.SameAs(new Box(948,528,24,24),0.01),"centred on a point of the primary display: "+m);
        m=LiveRules.MarkerAt(all,-1440,810,24);
        expect(m!=null && m.SameAs(new Box(-972,528,24,24),0.01),"a 150% display at a negative origin: "+m);
        // A per-monitor aware view of a 150% primary: one DIP is 1.5 physical pixels.
        var scaled=new MonitorArea(new Box(0,0,3000,2000),new Box(0,0,3000,2000),new Box(0,0,3000,1950),1.5,1.5,true);
        m=LiveRules.MarkerAt(new[]{scaled},1500,1000,20);
        expect(m!=null && m.SameAs(new Box(990,656.67,20,20),0.01),"150% primary: "+m);
        expect(LiveRules.MarkerAt(all,5000,5000,24)==null,"no marker off every display");
        expect(LiveRules.MarkerAt(all,Double.NaN,0,24)==null,"no marker for a bad point");
    }

    // The stuck-key guard: modifiers and buttons still down are released.
    static void Keys(Action<bool,string> expect){
        var down=new HashSet<int>{0xA0,0xA3,0x5B,StuckKeys.LButton,0x41};
        var keys=StuckKeys.ToRelease(vk=>down.Contains(vk),false);
        expect(keys.SequenceEqual(new[]{0xA0,0xA3,0x5B,StuckKeys.LButton}),"left Shift, right Ctrl, left Windows key and the left button, not A: "+String.Join(",",keys));
        expect(StuckKeys.ToRelease(vk=>false,false).Count==0,"nothing down, nothing sent");
        keys=StuckKeys.ToRelease(vk=>vk==StuckKeys.LButton,true);
        expect(keys.SequenceEqual(new[]{StuckKeys.RButton}),"swapped buttons: the physical left is the logical right");
        keys=StuckKeys.ToRelease(vk=>true,false);
        expect(keys.Count==StuckKeys.Modifiers.Length+StuckKeys.Buttons.Length,"every modifier and button can be released");
        expect(StuckKeys.Extended(0xA3) && StuckKeys.Extended(0x5B) && !StuckKeys.Extended(0xA0),"right Ctrl and the Windows keys go up as extended keys");
        int data;
        expect(StuckKeys.UpFlag(StuckKeys.LButton,out data)==4 && data==0,"left up");
        expect(StuckKeys.UpFlag(StuckKeys.XButton2,out data)==0x100 && data==2,"X button 2 up");
        expect(StuckKeys.IsButton(StuckKeys.MButton) && !StuckKeys.IsButton(0xA0),"buttons and keys are told apart");
    }
}
