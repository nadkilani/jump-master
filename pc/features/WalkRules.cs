using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

enum WalkTurn { Over, Again, Wait }   // Again: the same step once more, when the person asks

// "Walk me through turning on dark mode": the words that ask for it, what the model is asked for each step, and when a
// click is the step done (Walk.cs). No window and no state, so pc/check/websearch runs it on any OS.
static class WalkRules {
    public const int MostSteps=30, Told=12, ToldLength=200, GoalLength=400;
    public const string NextWords="Next step";
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Polite=@"\A(?:(?:please|can you|could you|would you|will you|now|hey) )*";
    const string Slow=@"(?:step[ -]by[ -]step|one step at a time|one at a time|slowly)";
    static readonly Regex[] Asks={
        new Regex(Polite+@"(?:walk|talk|guide|take) me (?:"+Slow+@" )?through (?:how to |how i can |how i |the steps (?:to|for|of) )?(?<goal>.+?)(?:,? "+Slow+@")?(?:,? please)?[.!?]*\z",Plain),
        new Regex(Polite+@"(?:show|teach) me,? "+Slow+@",? (?:how to |how i can |how do i )?(?<goal>.+)\z",Plain),
        new Regex(Polite+@"(?:(?:show|teach|tell) me (?:how to |how i can |how do i )|help me (?:to )?)(?<goal>.+?),? "+Slow+@"(?:,? please)?[.!?]*\z",Plain)};
    // Something to read or to understand, not something to do in an app: an ordinary question.
    const string Read=@"(?:page|screen|article|paper|document|slides?|deck|report|email|mail|code|function|chart|graph|table|contract|lecture|problem|proof|results?|numbers?|data|spreadsheet|file|pdf|news|menu|question|exercise|assignment|homework|chapter|section|paragraph|sentence|passage|essay|case|example|theorem|equation|formula|derivation|solution|answer|reasoning|argument|logic|story|history|plan|itinerary)";
    static readonly Regex Reading=new Regex(@"\A(?:(?:this|that|it|these|those|everything)|(?:(?:this|that|the|my|your|these|those|each|every) )?(?:(?!\w+ing |(?:an?|the|my|this|that|your|our|to) )[\w'-]+ ){0,2}?"+Read+@"(?: (?:\d+\w?|[a-z]))?)(?: (?:in|on|of|from|about|and|again|here|that|which)\b.{0,80})?\z|"+
        @"\A(?:what|why|when|where|who|whether|how|the (?:difference|meaning|reasons?|idea|concept|theory|basics))\b",Plain);
    static readonly Regex Next=new Regex(@"\A(?:ok(?:ay)?,? )?(?:next(?: step| one)?|(?:i'?m |i am |all )?done|finished|ready|yes|did it|i did (?:it|that)|i(?:'ve| have) done (?:it|that)|i clicked (?:it|that|there)|what(?:'s| is)? next|then what|and now|go on|continue)(?:,? please)?[.!?]*\z",Plain);
    static readonly Regex End=new Regex(@"\A(?:stop|end|quit|cancel|exit)(?: (?:the )?(?:walk ?through|steps|this|it))?[.!]*\z",Plain);

    // What the person wants to be walked through, or null.
    public static string Goal(string text){
        string clean=String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>GoalLength)return null;
        foreach(var ask in Asks){
            var m=ask.Match(clean);
            if(!m.Success)continue;
            string goal=m.Groups["goal"].Value.Trim(' ','.','!','?',',');
            return goal.Length<3 || Reading.IsMatch(goal)?null:goal;
        }
        return null;
    }
    // Only while a walk is under way.
    public static bool IsNext(string text){return Next.IsMatch((text??"").Replace('\u2019','\'').Trim());}
    public static bool IsEnd(string text){return End.IsMatch((text??"").Trim());}

    // The task the model gets. `told`: what it said for the earlier steps, oldest first. `says`: the person's own words
    // instead of a click, such as "I don't see it". `marks`: whether it can draw on the screen.
    public static string Ask(string goal,IList<string> told,string says,bool marks){
        int n=told.Count+1;
        var text=new StringBuilder("Teach me this in the app itself, one step at a time. I do every step.\nWhat I want: "+goal+"\nThis is step "+n+".");
        if(told.Count>0){
            text.Append(" You told me before, oldest first:");
            for(int i=Math.Max(0,told.Count-Told);i<told.Count;i++)
                text.Append("\n- step "+(i+1)+": "+Short(told[i],ToldLength));
            text.Append("\nLook at the screen first: if the last step was not done or did not work, say so in a friendly way and show it again, or show another way.");
        }
        if(!String.IsNullOrEmpty(says))text.Append("\nI say now: "+Short(says,GoalLength)+"\nAnswer that first when it is a question.");
        text.Append("\nRules for this reply, before any other rule on how to answer:"+
            "\n- "+(marks?"One answer line":"One short reply")+" with only the one next thing I do, in one or two short sentences, with the words I see on the screen. No list, and nothing about later steps."+
            (marks?"\n- Then one mark at most. When I click something once: step "+n+" on it. When I do anything else there, such as type, right-click, drag or choose: box around it.":"\n- Say where on the screen it is.")+
            "\n- When what I need is not on the screen, say how to get there"+(marks?" and draw no mark.":".")+
            "\n- When the step buys, sends, deletes or shares something, say so in the answer."+
            "\n- When the screen shows that I have what I want, begin with the English word done and a colon, whatever language you write in, and say what is so now"+(marks?", with no mark.":"."));
        return text.ToString();
    }
    static string Short(string said,int most){
        said=String.Join(" ",(said??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        return said.Length<=most?said:said.Substring(0,Char.IsHighSurrogate(said[most-1])?most-1:most);
    }
    // `marked`: it drew where to click, so there is something left to do.
    public static bool Finished(string said,bool marked){return !marked && Regex.IsMatch(said??"",@"\A[*_\s]*(?:all |you(?:'|\u2019)re )?done[*_]*\s*[:!.,\uFF1A\u2010-\u2015-](?![*_\s]*(?:now|next|then)\b)",Plain);}

    // After a step's task: whether the walk goes on, and whether the step counts. `again`: it stopped at the usage
    // limit, or for other words of the person, and goes on after that.
    public static WalkTurn After(string outcome,string said,bool marked,bool again){
        if(outcome=="stopped")return again?WalkTurn.Again:WalkTurn.Over;
        if(outcome!="done")return WalkTurn.Again;
        return Finished(said,marked)?WalkTurn.Over:WalkTurn.Wait;
    }

    // A click counts when the button goes down on the mark. `size`: a mark without a rectangle is a point with a ring.
    public static bool On(Box mark,double x,double y,double size){
        if(mark==null || !mark.Valid)return false;
        double slack=mark.W==0 || mark.H==0?size:0;
        return new Box(mark.X-slack,mark.Y-slack,mark.W+2*slack,mark.H+2*slack).Contains(x,y);
    }
}
