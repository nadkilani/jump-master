using System;
using System.Collections.Generic;
using System.Linq;

// The decisions behind Live voice, Drive and Whole desktop as plain functions:
// no window, no device, no Windows call. Live.cs uses them; pc/check/live
// builds this file with LiveAudio.cs and MonitorMap.cs for .NET 8 and checks
// them on any OS, and Check_Live runs the same cases in the app.
static class LiveRules {
    // ---- Live providers (request field `live.provider`), as Settings lists them
    public static readonly string[] Providers={"gemini-live","gemini-duplex","openai-realtime"};
    public static readonly string[] ProviderNames={"Gemini live","Gemini full duplex","OpenAI realtime"};
    // The model service (App.cs Vendors) whose saved key a provider can reuse: 3 Gemini, 1 OpenAI.
    public static readonly int[] KeyVendor={3,3,1};

    // A session nobody uses: 0 it goes on, 1 it says that it ends soon, 2 it ends. Time the
    // PC slept counts: whoever closed the lid is not talking.
    // A task that watches for something says so now and then (quiet stays short), so it may go on without the person
    // (alone) for an hour.
    public static int Rest(TimeSpan quiet,TimeSpan alone){return quiet.TotalMinutes>=10 || alone.TotalMinutes>=60?2:quiet.TotalMinutes>=9 || alone.TotalMinutes>=59?1:0;}
    public const string RestSoon="Still there? Live ends in a minute.";
    public const string RestDone="Live ended by itself, because nobody used it. Your screen and microphone are no longer shared.";

    public static int ProviderIndex(int saved){return saved>=0 && saved<Providers.Length?saved:0;}
    // The key a Live session sends as `live_key`: its own, else the saved key of
    // the same company. "" when there is none.
    public static string KeyFor(int provider,string ownKey,string[] vendorKeys){
        if(!String.IsNullOrWhiteSpace(ownKey))return ownKey.Trim();
        int v=KeyVendor[ProviderIndex(provider)];
        return vendorKeys!=null && v<vendorKeys.Length && !String.IsNullOrWhiteSpace(vendorKeys[v])?vendorKeys[v].Trim():"";
    }

    // Pause before acting (`live.silence_ms`, the provider's end-of-speech silence):
    // 0 Quick (300 ms), 1 Balanced (400 ms, the default), 2 Patient (1200 ms). The
    // profile saves the index, so everyone on the default moves with Balanced. Against
    // the real Gemini Live service 400 ms acted about 0.07 s sooner than 700 (median
    // 0.91 against 0.98 s, 180 tries each); the agent holds an act that arrives once
    // the user is talking again, which 400 ms needs at a pause of half a second or more.
    public static readonly int[] SilenceMs={300,400,1200};
    public static readonly string[] SilenceNames={"Quick (300 ms)","Balanced (400 ms)","Patient (1200 ms)"};
    public static int SilenceIndex(int saved){return saved>=0 && saved<SilenceMs.Length?saved:1;}
    public static int SilenceValue(int saved){return SilenceMs[SilenceIndex(saved)];}

    // ---- the request
    // A Live session: no task text, the `live` field and its key. The rest
    // (mode, scope, model service) is the same request as a typed task.
    public static void AddLive(Dictionary<string,object> request,int provider,string model,bool speak,string key,int silenceMs=0,bool semantic=false,bool visual=false){
        var live=new Dictionary<string,object>{{"provider",Providers[ProviderIndex(provider)]},{"speak",speak}};
        if(!String.IsNullOrWhiteSpace(model))live["model"]=model.Trim();
        if(semantic && provider==2)live["semantic_turns"]=true;
        else if(silenceMs>0)live["silence_ms"]=silenceMs;
        if(visual && provider==0)live["visual_changes"]=true;
        request["live"]=live;
        request["live_key"]=key??"";
        request["task"]="";
    }
    // The whole desktop is the scope entry with no app and no display (identity
    // ""): `whole: true`. Not in the offline demo (a simulated screen) and not for
    // local commands, which read one app.
    public static void AddScope(Dictionary<string,object> request,string identity,bool demo,bool localCommands){
        if(demo || localCommands || !String.IsNullOrEmpty(identity))return;
        request["whole"]=true;
    }

    // ---- what is shared, asked once
    // The dialog that says what is shared and with which service is shown once
    // per model service and kind of scope, and remembered in Settings.
    public const string ScopeWhole="whole", ScopeDisplay="display", ScopeApp="app";
    public static string ScopeKind(string identity,string displayPrefix){
        if(String.IsNullOrEmpty(identity))return ScopeWhole;
        return identity.StartsWith(displayPrefix,StringComparison.Ordinal)?ScopeDisplay:ScopeApp;
    }
    // service: the model service and model ("openai gpt-4.1-mini"), or a Live provider.
    public static string SharedKey(string service,string scopeKind){return (service??"").Trim().ToLowerInvariant()+"|"+scopeKind;}
    public static bool Seen(string[] seen,string key){return seen!=null && seen.Contains(key,StringComparer.Ordinal);}
    public static string[] Remember(string[] seen,string key){
        var list=(seen??new string[0]).Where(s=>!String.IsNullOrEmpty(s)).ToList();
        if(!list.Contains(key,StringComparer.Ordinal))list.Add(key);
        return list.ToArray();
    }

    // ---- the microphone while the reply plays
    // Muted: nothing is sent. Headphones: full duplex, the person can talk over
    // the reply. Otherwise speakers: the microphone would hear the reply, so it
    // is held back while the reply plays (and for a short tail after it) unless
    // the person talks over it (BargeIn in LiveAudio.cs decides).
    public static bool SendMicrophone(bool muted,bool headphones,bool replyPlaying){
        return !muted && (headphones || !replyPlaying);
    }
    // What the companion says while a Live session runs. "Listening" from the
    // moment the microphone is open, while the session still connects too:
    // what is said then is kept and heard (EarlyAudio).
    public static string MicState(bool microphoneOpen,bool muted){
        return muted?"Muted":microphoneOpen?"Listening":"Live";
    }

    // What the home screen's heading and the companion bar say during Live:
    // Muted, Speaking (the reply plays), Working (a step or pointer move in the
    // last moment), Listening (the microphone is open), else Starting.
    public static string LiveWord(bool microphoneOpen,bool muted,bool speaking,bool working){
        if(muted)return "Muted";
        if(speaking)return "Speaking";
        if(working)return "Working";
        return microphoneOpen?"Listening":"Starting";
    }

    // ---- the level meter
    // A microphone chunk's level (PCM16 RMS) as a bar height from 0 to 1, on a
    // decibel scale: -54 dBFS and below is 0, -6 dBFS and above is 1.
    public const double MeterFloorDb=-54, MeterTopDb=-6;
    public static double MeterFraction(double rms){
        if(Double.IsNaN(rms) || rms<=0)return 0;
        double db=20*Math.Log10(rms/32768.0);
        return Math.Max(0,Math.Min(1,(db-MeterFloorDb)/(MeterTopDb-MeterFloorDb)));
    }
    // A bar's height for a fraction: at least `min`, at most `max`.
    public static double BarHeight(double fraction,double min,double max){
        if(Double.IsNaN(fraction))fraction=0;
        return min+(max-min)*Math.Max(0,Math.Min(1,fraction));
    }
    // The meter keeps the newest levels, oldest first: push one, the oldest goes.
    public static void Push(double[] history,double value){
        if(history==null || history.Length==0)return;
        Array.Copy(history,1,history,0,history.Length-1);
        history[history.Length-1]=value;
    }

    // ---- words
    // The end of a long line, from a word start, after an ellipsis: the
    // companion bar shows the request being done this way ("…write a shopping list").
    public static string Tail(string text,int max){
        text=String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(max<2 || text.Length<=max)return text;
        // Keep surrogate pairs and combining marks together at the left edge.
        var starts=System.Globalization.StringInfo.ParseCombiningCharacters(text);
        if(starts.Length<=max)return text;
        string cut=text.Substring(starts[starts.Length-(max-1)]);
        int space=cut.IndexOf(' ');
        if(space>=0 && space<cut.Length-1)cut=cut.Substring(space+1);
        return "\u2026"+cut;
    }
    // The label beside the Drive pointer, from the step's verb (a `cursor` state
    // or a `step` line's first word) and the app it lands in: "Clicking in
    // Notepad", "Typing in Notepad". Null for a verb it does not name. The worker
    // sends no name for the control a click lands on, so a label never says "Clicking Save".
    public static string PointerLabel(string verb,string app){
        string what;
        switch((verb??"").Trim().ToLowerInvariant()){
            case "click": case "el_press": what="Clicking"; break;
            case "double": what="Double-clicking"; break;
            case "drag": what="Dragging"; break;
            case "scroll": what="Scrolling"; break;
            case "move": what="Moving"; break;
            case "type": case "el_type": what="Typing"; break;
            case "press": case "hold": return "Pressing keys";
            default: return null;
        }
        app=(app??"").Trim();
        return app.Length==0?what:what+" in "+app;
    }

    // ---- starting and ending
    public const int Start=0, End=1;
    // What the Live control, the talk shortcut, End and Esc twice do now. While
    // a start is under way (from the press until the worker runs) a press ends
    // the start: what was heard goes, the worker stops, nothing is left running.
    public static int Press(bool sessionOn,bool starting){
        return sessionOn || starting?End:Start;
    }
    // The model service (App.cs Vendors) a Live session's request names. Live
    // needs no planner: with the offline demo (0), local commands (7) or a
    // service whose key is missing it names the service of the Live key, and
    // that serves only the Live model's `task` tool.
    public static int Planner(int vendor,bool vendorUsable,int provider){
        if(vendor!=0 && vendor!=7 && vendorUsable)return vendor;
        return KeyVendor[ProviderIndex(provider)];
    }
    // The line Settings shows when Live is pressed with no key it can use.
    public const string KeyNeeded="Live voice needs a Google Gemini or OpenAI key.";
    // Before a run: a mode that cannot use the chosen scope, in plain words, or
    // null. Background acts inside one app's window; the whole desktop and a
    // display have none. Local commands (7) say it their own way; the demo (0)
    // runs on its simulated screen.
    public static string ScopeProblem(int mode,bool appChosen,int vendor){
        if(mode==2 && !appChosen && vendor!=0 && vendor!=7)return "Background works inside one app. Choose an app, or switch to Drive.";
        return null;
    }
    // The last start, after the press, as one plain line for the Live
    // control's tooltip: each stage that was reached, in ms. Null when none.
    public static readonly string[] Stages={"listening","worker_ready","client_connected","first_frame","live_on","first_audio"};
    static readonly string[] StageNames={"microphone open","worker ready","screen client connected","first screen frame","Live connected","model hearing you"};
    public static string StartSummary(IDictionary<string,double> ms){
        if(ms==null)return null;
        var parts=new List<string>();
        for(int i=0;i<Stages.Length;i++){
            double v;
            if(ms.TryGetValue(Stages[i],out v) && v>=0 && !Double.IsNaN(v) && !Double.IsInfinity(v))
                parts.Add(StageNames[i]+" "+Math.Round(v).ToString("0",System.Globalization.CultureInfo.InvariantCulture)+" ms");
        }
        return parts.Count==0?null:"Last start, after the press: "+String.Join(", ",parts)+".";
    }

    // ---- the pointer marker (`cursor {x, y, state}` in physical pixels)
    // Where the marker window goes, in DIPs: a square of `size` DIPs centred
    // on the point, through the display that shows the point. Null when no
    // display shows it.
    public static Box MarkerAt(MonitorArea[] all,double x,double y,double size){
        var on=MonitorMap.Holding(all,new Box(x,y,0,0));
        if(on==null)return null;
        double cx=MonitorMap.DipX(on,x), cy=MonitorMap.DipY(on,y);
        return new Box(cx-size/2,cy-size/2,size,size);
    }
}

// The stuck-key guard: what to release when a Drive or Live worker ends. The
// native client releases what it holds on Esc twice, takeover and exit, but a
// killed process cannot, so the app sends the key-up for any modifier or
// mouse button Windows still reports down.
static class StuckKeys {
    public const int LButton=0x01, RButton=0x02, MButton=0x04, XButton1=0x05, XButton2=0x06;
    public static readonly int[] Modifiers={0xA0,0xA1,0xA2,0xA3,0xA4,0xA5,0x5B,0x5C};   // L/R Shift, Ctrl, Alt, Win
    public static readonly int[] Buttons={LButton,RButton,MButton,XButton1,XButton2};
    // Keys whose up must carry the extended flag: right Ctrl, right Alt, both Win keys.
    public static bool Extended(int vk){return vk==0xA3 || vk==0xA5 || vk==0x5B || vk==0x5C;}

    // Every modifier and button that `down` reports down, modifiers first.
    // GetAsyncKeyState reads the physical mouse buttons; with the buttons
    // swapped in Windows the physical left is the logical right, so the up
    // sent is for the logical button.
    public static List<int> ToRelease(Func<int,bool> down,bool swapped){
        var keys=new List<int>();
        foreach(int vk in Modifiers)if(down(vk))keys.Add(vk);
        foreach(int vk in Buttons)if(down(vk))keys.Add(swapped && vk==LButton?RButton:swapped && vk==RButton?LButton:vk);
        return keys;
    }
    public static bool IsButton(int vk){return Buttons.Contains(vk);}
    // MOUSEEVENTF_*UP for a button, and its mouseData (the X button number).
    public static int UpFlag(int vk,out int data){
        data=0;
        switch(vk){
            case LButton:return 0x0004;
            case RButton:return 0x0010;
            case MButton:return 0x0040;
            case XButton1:data=1;return 0x0100;
            case XButton2:data=2;return 0x0100;
        }
        return 0;
    }
}
