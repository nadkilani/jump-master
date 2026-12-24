using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;

// "Check this email against the price list": the words that ask for it, and what is said about the answer (CheckFile.cs).
// No window and no state, so pc/check/websearch runs it on any OS.
static class CheckRules {
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Polite=@"\A(?:(?:please|can you|could you|would you|now) )*";
    // What is on the screen: "this", "my essay", "the draft".
    const string Shown=@"(?:this|these|my|the)(?: [\w'-]+){0,4}?";
    // What is in a file: a name with an ending, or a thing people have as one. After "to" it needs its article, or
    // "check the box to accept the policy" would be one.
    const string Things=@"(?:[\w'&() .-]*\.(?:pdf|docx|jpe?g|png|heic|webp|bmp)|files?|pdf|documents?|brief|rubric|(?:assignment|requirements|instruction)(?: sheet)?|instructions|guidelines|checklist|"+
        @"syllabus|price ?list|prices|contract|agreement|lease|polic(?:y|ies)|spec(?:s|ification)?|(?:purchase )?order|invoice|receipt|quote|itinerary|booking|confirmation|ticket|scan|photo|picture|screenshot)(?: (?:in|on|from) my (?:downloads|desktop|documents))?";
    const string File=@"(?:(?:an?|the|my|this|that|our|their) )?(?:[\w'&()-]+ ){0,5}?"+Things;
    const string TheFile=@"(?:(?:an?|the|my|this|that|our|their) (?:[\w'&()-]+ ){0,5}?"+Things+@"|[\w'&()-]+(?: [\w'&()-]+){0,5}?\.(?:pdf|docx|jpe?g|png|heic|webp|bmp))";
    const string End=@"(?:,? (?:please|for (?:mistakes|errors|differences)))?[.!?]*\z";
    static readonly Regex[] Words={
        new Regex(Polite+@"(?:check|compare|verify|proofread|review|match) "+Shown+@"(?: for (?:mistakes|errors))? against "+File+End,Plain),
        new Regex(Polite+@"compare "+Shown+@" with "+File+End,Plain),
        new Regex(Polite+@"compare "+Shown+@" to "+TheFile+End,Plain),
        new Regex(Polite+@"(?:check|see|tell me|verify) (?:if|whether|that) "+Shown+@" (?:meets?|follows?|match(?:es)?|agrees? with|covers?|fits?) "+File+End,Plain),
        new Regex(@"\A(?:does|do) "+Shown+@" (?:meet|follow|match|agree with) "+File+End,Plain),
        new Regex(@"\Awhat(?:'s| is| am i| does this) (?:missing|miss|different)(?: (?:in|from) "+Shown+@")? (?:compared (?:to|with)|according to|against) "+File+End,Plain),
        new Regex(@"\Awhat(?:'s| is| am i) missing from (?:the|my|our) (?:[\w'&()-]+ ){0,3}?(?:rubric|brief|requirements|instructions|guidelines)"+End,Plain)};
    // "Compare this photo with the other photo": both are on the screen.
    static readonly Regex Both=new Regex(@"\b(?:with|to|against) (?:the |that |this )?(?:other|second|first|next|previous|last)\b",Plain);
    static readonly Regex Named=new Regex(@"[\w'&()-][\w'&() .-]*\.(?:pdf|docx|jpe?g|png|heic|webp|bmp)\b",Plain);

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen.
    public static TableFit Fit(string text,string app){
        string clean=String.Join(" ",(text??"").Replace('\u2019','\'').Replace("\"","").Replace("\u201c","").Replace("\u201d","").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>200 || Both.IsMatch(clean) || !Array.Exists(Words,w=>w.IsMatch(clean)))return TableFit.No;
        return String.IsNullOrEmpty(app)?TableFit.Share:TableFit.Yes;
    }
    // The file the words name, or "". "the file prices.pdf" gives "prices.pdf": the longest name that `there` knows, else the last word.
    public static string Name(string text,Func<string,bool> there){
        var m=Named.Match(text??"");
        for(string name=m.Value;name!="";){
            if(there(name))return name;
            int space=name.IndexOf(' ');
            name=space<0?"":name.Substring(space+1);
        }
        return "";
    }

    public static bool Word(string file){return file.EndsWith(".docx",StringComparison.OrdinalIgnoreCase);}
    public static string Shares(string file){return (Word(file)?"The words of ":"The first pages of ")+file+" go to the model with the picture of the window. You get a list of what does not agree. Nothing is pressed or changed.";}
    // What the person must know before relying on the list.
    public static List<string> Notes(int check,bool aimed,int pages,bool more,int left=0){
        var notes=new List<string>{"Only what was on the screen was compared"+(pages==0?", with the words of "+(more?"the first part of ":"")+"the file. Pictures, headers, notes and the numbers Word gives to lists were not read.":more?", with the first "+pages+" pages of the file. The file has more.":pages==1?", with the one page of the file.":", with the "+pages+" pages of the file.")+
            " A model can miss a difference or see one that is none, so look at both."};
        if(left>0)notes.Add("The model found "+left+" more. Check a smaller part of the screen to see them.");
        if(check>0)notes.Add((check==1?"1 value is":check+" values are")+" marked \u201ccheck\u201d: not found in the words this window gives, so read from the picture alone.");
        if(aimed)notes.Add("Something on this screen or in the file seems to give orders to an assistant. Compare the list with both.");
        return notes;
    }
}
