using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

// The decisions of a hands-free session (issues 3, 4 and 5) as pure functions of what
// was heard and the session's state: no window, microphone, speech engine or clock.
// HandsFree.cs and Preparation.cs call them. pc/check/voice runs them on any OS with
// scripted utterances (pc/tests/test_hands_free.py), and Check_HandsFree drives the
// session itself on the Windows runner. Only System types here, so both builds compile it.

// What one final utterance is.
enum Address { Unrelated, Uncertain, Directed, Mute, Stop }

// What the session does with it. There is no "approve": an utterance can start a request,
// answer a running task's question, mute or end. Approval is a click or key in Jump Master's window.
enum Heard { Ignore, Ask, Submit, Answer, Mute, End }

static class Spoken {
    // The wake word as Windows dictation writes it: "Jump Master", "Jumpmaster" or "Jump-Master",
    // optionally after "hey" or "okay". Not inside a longer word ("Jump Masters", "Jump Master's").
    // The old wake word ("Freefall") and "Jump" alone are unrelated speech.
    const string Wake=@"jump[\s-]?master(?=$|[\s,.:;!?-])";
    const string Gap=@"[\s,.:;!?-]*";
    static readonly Regex Lead=new Regex(@"^(?:(?:hey|ok|okay)[\s,]+)?"+Wake+Gap+@"(.*)$",RegexOptions.IgnoreCase|RegexOptions.Singleline);
    static readonly Regex Again=new Regex(@"^(?:"+Wake+Gap+@")+",RegexOptions.IgnoreCase);
    static readonly Regex Preview=new Regex(@"^(?:find|show me|where is|click|select|open)\s+(?:the\s+)?(.{2,60})$",RegexOptions.IgnoreCase|RegexOptions.Singleline);

    public const float Sure=.5f;      // Mute and Stop
    public const float Request=.55f;  // a new request

    // ---- cleaning: what was said, without what the recognizer wrote for noise
    // A group in square brackets, between asterisks or of note signs is how a recognizer
    // writes non-speech ("[BLANK_AUDIO]", "*coughs*", "♪"): dropped when a word in it names
    // non-speech. Round brackets are also how a person dictates an aside, so "(play music)"
    // stays; a round group goes only when every word in it names non-speech ("(coughing)").
    // A group with a digit ("(2024)") always stays.
    static readonly Regex Tags=new Regex(@"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫]+");
    static readonly Regex Word=new Regex(@"[\p{L}\p{N}]+");
    static readonly HashSet<string> TagWords=new HashSet<string>(new[]{
        "blank","audio","silence","silent","pause","noise","noises","music","laughs","laughing","laughter",
        "cough","coughs","coughing","sigh","sighs","sighing","applause","clapping","claps","beep","beeps",
        "static","rustling","shuffling","unintelligible","inaudible","indistinct","mumbling","humming",
        "singing","breathing","typing","ringing","barking"},StringComparer.OrdinalIgnoreCase);

    public static string Clean(string text){
        string s=Tags.Replace(text??"",m=>Annotation(m.Value)?" ":m.Value);
        if(!s.Any(Char.IsLetterOrDigit))return "";
        return String.Join(" ",s.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
    }
    static bool Annotation(string group){
        var words=Word.Matches(group).Cast<Match>().Select(m=>m.Value).ToList();
        if(words.Count==0)return true;
        if(group.Any(Char.IsDigit))return false;
        return group[0]=='(' ? words.All(TagWords.Contains) : words.Any(TagWords.Contains);
    }

    // ---- spoken stop: the whole utterance is one stop phrase or several in a row
    // ("stop stop stop", "stop it, stop it"), so "stop the timer" stays a request.
    static readonly HashSet<string> StopPhrases=new HashSet<string>{
        "stop","stop it","stop now","stop that","cancel","cancel that","cancel it",
        "abort","halt","never mind","nevermind","freeze"};
    const int StopMaxWords=2;
    static readonly Regex Polite=new Regex(@"^(?:(?:hey|ok|okay|please|jump[\s-]?master)\s+)+|(?:\s+(?:please|jump[\s-]?master))+$");

    static string Norm(string text){
        var b=new StringBuilder();
        foreach(char c in (text??"").Replace('’','\'').ToLowerInvariant())
            b.Append(Char.IsPunctuation(c) && c!='\'' && c!='-' ? ' ' : c);
        return String.Join(" ",b.ToString().Split((char[])null,StringSplitOptions.RemoveEmptyEntries)).Trim(' ','\'','-');
    }
    public static bool IsStop(string text){
        string s=Polite.Replace(Norm(Clean(text)),"").Trim();
        var words=s.Split((char[])null,StringSplitOptions.RemoveEmptyEntries);
        if(words.Length==0)return false;
        var ends=new bool[words.Length+1];ends[0]=true;
        for(int end=1;end<=words.Length;end++)
            for(int n=1;n<=Math.Min(end,StopMaxWords) && !ends[end];n++)
                ends[end]=ends[end-n] && StopPhrases.Contains(String.Join(" ",words,end-n,n));
        return ends[words.Length];
    }

    // ---- what an utterance is
    // playback: Jump Master's own voice or other audio was playing while it was spoken.
    // running: a task runs or waits on a review. Then a stop phrase without the wake word
    // also stops: a missed stop is the unsafe direction, an extra one only ends listening.
    public static Address Classify(string words,float confidence,bool playback,bool running,out string request){
        request="";
        string text=Clean(words).Trim();
        var match=Lead.Match(text);
        if(!match.Success)return running && confidence>=Sure && IsStop(text)?Address.Stop:Address.Unrelated;
        string body=Again.Replace(match.Groups[1].Value.Trim(),"").Trim().TrimEnd('.','!','?',',',';',':').Trim();
        if(confidence>=Sure && Norm(body)=="mute")return Address.Mute;
        if(confidence>=Sure && IsStop(body))return Address.Stop;
        if(playback)return Address.Unrelated;
        // Any words after the wake word are a request, as in the original. Speech still never
        // answers an open review: Decide ignores everything but Mute and Stop while one is open.
        if(confidence<Request || body.Length==0 || body.Length>3000)return Address.Uncertain;
        request=body;
        return Address.Directed;
    }

    // ---- what the session does with it
    // listening: the session is on, not muted, and its app is still there.
    // busy: a task runs. reviewing: an approval or a review of one action is open.
    // draft: the person has typed something. answering: the running task waits for an
    // answer and a feature takes it (HandsFree.cs, liveAnswer).
    public static Heard Decide(Address intent,bool listening,bool busy,bool reviewing,bool draft,bool answering){
        if(!listening)return Heard.Ignore;
        if(intent==Address.Mute)return Heard.Mute;
        if(intent==Address.Stop)return Heard.End;
        if(intent==Address.Unrelated || reviewing || draft)return Heard.Ignore;
        if(busy)return intent==Address.Directed && answering?Heard.Answer:Heard.Ignore;
        return intent==Address.Uncertain?Heard.Ask:Heard.Submit;
    }

    // ---- the local Watch for a button (ControlWatch.cs), local commands only (cfg.Vendor==7)
    // heard: what Decide made of the final result. local: the local commands provider.
    // watching: the watch that was open when the phrase began is still the open one; a watch
    // opened since then is a replacement and is never closed by this phrase.
    // "Jump Master stop watching", exactly, cancels that watch instead of becoming a request.
    // Only where the phrase would otherwise have been submitted: a final result above the
    // request bar, no playback, listening, nothing running, no review and no typed draft.
    public const string StopWatching="stop watching";
    public static bool StopsWatch(Heard heard,string request,bool local,bool watching){
        return heard==Heard.Submit && local && watching &&
            String.Equals(request,StopWatching,StringComparison.OrdinalIgnoreCase);
    }
    // "Jump Master stop" ends the session and also closes that watch. A stop without the wake
    // word (said while a task runs) ends the session as before and leaves the watch alone.
    public static bool EndsWatch(Heard heard,string words,bool local,bool watching){
        return heard==Heard.End && local && watching && Lead.IsMatch(Clean(words).Trim());
    }

    // A partial result acts only to stop a running task, at once, without waiting for the
    // final result. Nothing else is done from a partial.
    public static bool StopOnPartial(string words,float confidence,bool running){
        string ignored;
        return running && Classify(words,confidence,false,true,out ignored)==Address.Stop;
    }

    // Only complete, explicit pointing requests can refer to a numbered result.
    // Never interpret a bare number, a click, or an approval as a choice.
    public static int ControlNumber(string task){
        if(String.IsNullOrEmpty(task) || task.Length>80)return 0;
        string text=task.Trim().TrimEnd('.','!','?').ToLowerInvariant();
        var m=Regex.Match(text,@"^(?:show me|point to|highlight)\s+(?:(?:number\s+|#\s*)(one|two|three|four|five|[1-5])|(?:the\s+)?(first|second|third|fourth|fifth)\s+(?:one|result|control))$");
        if(!m.Success)return 0;
        var numbers=new[]{"one","two","three","four","five","first","second","third","fourth","fifth"};
        string number=m.Groups[1].Value+m.Groups[2].Value;
        return number.Length==1?number[0]-'0':1+Array.IndexOf(numbers,number)%5;
    }

    // The control name a partial asks for ("Jump Master find the Export button" gives
    // "Export button"), for a local, read-only lookup. Null when it asks for none.
    public static string PreviewName(string words){
        var lead=Lead.Match(Clean(words).Trim());
        if(!lead.Success)return null;
        var match=Preview.Match(Again.Replace(lead.Groups[1].Value.Trim(),"").Trim());
        return match.Success?match.Groups[1].Value.Trim():null;
    }
}

// Versions of the partial request being prepared (issue 5). A new partial, a correction,
// a final result or a cancel makes every earlier version stale, and a lookup's result is
// shown only while its version is current. A partial must stay unchanged for SettleMs
// before its lookup starts.
sealed class Partials {
    public const int SettleMs=275;
    int revision;
    string held="";
    public int Revision { get{return revision;} }
    public bool Holding(string words){return held==(words??"");}
    public void Hold(string words){held=words??"";}
    public void Cancel(){revision++;held="";}
    public bool Current(int version){return version==revision;}
}
