using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

// When a task in the person's own words is a saved routine asked for again
// (issue 41), with no window or file, so pc/check/followup runs these rules on
// any OS (pc/tests/test_follow_up_rules.py). pc/features/Routines.cs applies them.
//
// A routine types words of its saved task into search fields; each such word is a
// blank. The person is always asked before a match runs. Strict all the same, so that
// ordinary tasks are not met with a question:
//   Exact  every other word is the same, in the same order, whatever the case and the
//          punctuation at the end of a word, and each new value is one plain word.
//   Near   the same, but a few words are left over or one small word is missing. The
//          question shows them. Never a word that turns the task round or goes on with more
//          to do: "open settings and ..." and "show ..." for a saved "don't show ..." are tasks.
//   null   anything else, and whenever two routines or two readings fit.
// The brain reads the filled task again and has the last word on each value: its lists of
// private and risky words are not copied here (src/freefall/tasks/routines.py, _word).

sealed class SavedRoutine {
    public string Name="", Request="";
    public int[] Blanks=new int[0];   // positions of the words it types, the first word is 1
}

sealed class RoutineMatch {
    public SavedRoutine Routine;
    public string Request;            // the saved task with the new values in its blanks
    public string[] Values;           // the new values, in the order of their blanks
    public string Unused="", Missing="";   // Near: the words it would leave out, or the one the person left out
    public bool Exact{get{return Unused.Length==0 && Missing.Length==0;}}
}

static class RoutineRules {
    const int MaxRequest=512, MaxValue=40, MaxUnused=10;   // the first two are the brain's
    static HashSet<string> Set(string words){return new HashSet<string>(words.Split(' '),StringComparer.Ordinal);}
    // Before the routine's own words, these ask politely and change nothing.
    static readonly HashSet<string> Polite=Set("please can could would will you i i'd want need like to let's just now ok okay hey also then so and again");
    // These start an exception or a second thing to do: a task with one more or one less is another task.
    static readonly HashSet<string> Turn=Set("but not no never except excluding without unless only just and or then if instead minus skip also don't");
    // After the routine's words, these alone change nothing.
    static readonly HashSet<string> Closing=Set("please now again");
    static readonly HashSet<string> Small=Set("a an the my this that these those for in on of to from at by with as when until who which where");
    // Words that point at something else are never a value.
    static readonly HashSet<string> Pointing=Set("it its them they him her me us you something anything everything someone anyone everyone nothing here there all both none nobody neither more another other others out mine");
    static readonly HashSet<string> Search=Set("search find look filter");

    static string[] Split(string text){return (text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries);}
    static string Bare(string word){
        var w=word.TrimEnd('.',',',';',':','!','?');
        return w.Length==0?word:w;
    }
    static string Key(string word){return Bare(word).Replace('\u2019','\'').ToLowerInvariant();}
    static bool IsSmall(string key){return Small.Contains(key) || Turn.Contains(key) || Closing.Contains(key);}
    static bool IsValue(string word){
        var w=Bare(word);var key=Key(word);
        return w.Length>=2 && w.Length<=MaxValue && w.All(Char.IsLetter) && !IsSmall(key) && !Polite.Contains(key) && !Pointing.Contains(key);
    }

    // The one routine this task asks for, or null. `saved`: the routines of the shared app.
    public static RoutineMatch Match(string task,IEnumerable<SavedRoutine> saved){
        task=(task??"").Trim();
        if(task.Length==0 || task.Length>MaxRequest ||
           task.Any(c=>Char.IsControl(c) || CharUnicodeInfo.GetUnicodeCategory(c)==UnicodeCategory.Format))return null;
        var asked=Split(task);
        var found=saved.Select(r=>One(asked,r)).Where(m=>m!=null).ToList();
        var exact=found.Where(m=>m.Exact).ToList();
        if(exact.Count>0)return exact.Count==1?exact[0]:null;
        return found.Count==1?found[0]:null;
    }

    // What a Live session gets of the saved routines (request field live_routines): those of the
    // shared app or, on the whole desktop (app ""), of every app that is not hidden. For the worker
    // on this PC only: it gives the voice service the names and nothing else (features/routines.py).
    public static List<object> ForLive(IEnumerable<string[]> saved,string app,Func<string,bool> hidden,Func<string,object> read){
        return saved.Where(r=>app.Length>0?r[1]==app:!hidden(r[1]))
            .Select(r=>(object)new Dictionary<string,object>{{"name",r[0]},{"plan",read(r[2])}}).ToList();
    }

    // The saved routine of the same app that already answers to the words of `r`, or null.
    // With both saved, those words would fit two routines and bring neither.
    public static SavedRoutine SameWords(SavedRoutine r,IEnumerable<SavedRoutine> saved){
        return saved.FirstOrDefault(s=>Fits(r,s) || Fits(s,r));
    }
    static bool Fits(SavedRoutine asked,SavedRoutine r){
        var m=One(Split(asked.Request),r);
        return m!=null && m.Exact;
    }
    // Whether the words go back into the task field after a problem. Not when a Background routine
    // stopped with a step done, or one that may be: Enter would repeat it. `done`: the steps the app
    // acknowledged; `problem`: the worker's line (say_what_next in features/routines.py).
    public static bool Refill(bool routine,int mode,string done,string problem){
        return !routine || mode!=2 || (String.IsNullOrEmpty(done) && (problem??"").IndexOf("so it may have run",StringComparison.Ordinal)<0);
    }

    static RoutineMatch One(string[] asked,SavedRoutine r){
        var words=Split(r.Request);
        int n=words.Length;
        var blank=new bool[n];
        foreach(int b in r.Blanks){
            if(b<1 || b>n)return null;
            blank[b-1]=true;
        }
        int left=asked.Length-n;
        if(n==0 || left<-1 || left>MaxUnused)return null;
        if(left==0)return Read(asked,words,blank,Enumerable.Range(0,n).ToArray(),r,"","");
        var readings=new List<RoutineMatch>();
        if(left<0){
            // One small word of the saved task is missing. All the others are there.
            for(int gone=0;gone<n;gone++){
                if(blank[gone] || !IsSmall(Key(words[gone])) || Turn.Contains(Key(words[gone])))continue;
                int g=gone;
                readings.Add(Read(asked,words,blank,Enumerable.Range(0,n).Select(i=>i==g?-1:i>g?i-1:i).ToArray(),r,"",Bare(words[g])));
            }
        }else for(int lead=0;lead<=left;lead++){
            // Polite words first, then at most one run of other words, after saved word `at`.
            if(lead>0 && !Polite.Contains(Key(asked[lead-1])))break;
            int run=left-lead;
            for(int at=1;at<=n;at++){
                if(run>0 && !Loose(asked.Skip(lead+at).Take(run).Select(Key).ToList(),blank[at-1],at<n && blank[at]))continue;
                int l=lead,a=at;
                var map=Enumerable.Range(0,n).Select(i=>l+i+(i>=a?run:0)).ToArray();
                readings.Add(Read(asked,words,blank,map,r,String.Join(" ",asked.Where((w,i)=>!map.Contains(i))),""));
                if(run==0)break;
            }
        }
        readings.RemoveAll(m=>m==null);
        // Two readings that would type different words: do not choose.
        return readings.Select(m=>m.Request).Distinct().Count()==1?readings[0]:null;
    }
    // Words that can stand outside the routine. Beside a blank they could be part of a longer value
    // ("old invoices", "flights to Paris"), so there only the closing words can.
    static bool Loose(List<string> run,bool afterBlank,bool beforeBlank){
        if(run.Any(Turn.Contains))return false;
        if(run.All(Closing.Contains))return true;
        return !afterBlank && Small.Contains(run[0]) && (!beforeBlank || run.All(IsSmall));
    }
    // `map`: where each saved word stands in the asked words, -1 for the missing one.
    static RoutineMatch Read(string[] asked,string[] words,bool[] blank,int[] map,SavedRoutine r,string unused,string missing){
        var filled=words.ToArray();
        var values=new List<string>();
        bool same=true;
        for(int i=0;i<words.Length;i++){
            if(map[i]<0)continue;
            var word=asked[map[i]];
            if(!blank[i]){
                if(Key(words[i])!=Key(word))return null;
                continue;
            }
            if(Key(words[i])==Key(word)){values.Add(words[i]);continue;}
            // The saved word elsewhere in the task ("compare Ana with Ana's file") would still say the old one.
            var old=Key(words[i]);
            if(!IsValue(word) || words.Where((w,j)=>j!=i).Any(w=>Key(w)==old || Key(w)==old+"'s"))return null;
            filled[i]=Bare(word);values.Add(filled[i]);same=false;
        }
        var match=new RoutineMatch{Routine=r,Request=String.Join(" ",filled),Values=values.ToArray(),Unused=unused,Missing=missing};
        // In other than the saved words, the words around the blanks must say what the routine does:
        // "go to Ana" or "open Ana" would otherwise take over "go to settings".
        if(!(match.Exact && same)){
            var said=words.Where((w,i)=>!blank[i]).Select(Key).Where(k=>!IsSmall(k) && !Polite.Contains(k)).ToList();
            if(said.Count<2 && !said.Any(Search.Contains))return null;
        }
        return match;
    }

    // What the question says besides the steps. `steps`: the saved lines ("Press checkbox \"Dark mode\"").
    public static string[] Notes(RoutineMatch match,string[] steps){
        var notes=new List<string>();
        if(match.Unused.Length>0)notes.Add("This routine would not use these words: \u201c"+match.Unused+"\u201d.");
        if(match.Missing.Length>0)notes.Add("This routine was saved with the word \u201c"+match.Missing+"\u201d, which you left out.");
        for(int i=0;i<steps.Length;i++)
            if(Regex.IsMatch(steps[i]??"","^Press (checkbox|AXCheckBox)\\b"))notes.Add("Step "+(i+1)+" switches a setting: if it is already on, this turns it off.");
        // Windows lists many switches as a button or a menu item, so a step cannot say which it is.
        if(steps.Any(s=>Regex.IsMatch(s??"","^Press (button|menuitem|AXButton|AXMenuItem)\\b")))
            notes.Add("Pressing a button that turns something on may turn it off if it is already on.");
        notes.Add("This only repeats the steps. It does not answer a question.");
        return notes.ToArray();
    }

    // A saved step in plain words, with the word it types ("Type word 3 of the task into ...").
    public static string StepWords(string step,string request){
        return Regex.Replace(step??"",@"^Type word (\d{1,3}) of the task into",delegate(Match m){
            int n=Int32.Parse(m.Groups[1].Value,CultureInfo.InvariantCulture);
            var words=Split(request);
            return n>=1 && n<=words.Length?"Type \""+words[n-1]+"\" into":m.Value;
        });
    }
}
