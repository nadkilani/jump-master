using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

enum SlideAsk { No, File, Subject }
// One slide as the person sees and corrects it. Points: one on each line. Check: figures the file does not have.
class SlideItem {
    public string Title="",Points="",Say="";
    public int Page;
    public List<string> Check=new List<string>();
    public bool Take=true;
    public IEnumerable<string> Lines(){return (Points??"").Split('\n').Select(l=>l.Trim().TrimStart('\u2022','\u00b7').Trim()).Where(l=>l!="");}
}

// "Make slides from this PDF": the words that ask for it, and what is said about the outline (Slides.cs).
// No window and no state, so pc/check/websearch runs it on any OS.
static class SlideRules {
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Polite=@"\A(?:(?:please|can you|could you|would you|now|i need you to|help me|i(?= (?:need|want|would like) )|i(?='d like )) ?)*";
    const string Make=@"(?:make|create|write|build|prepare|draft|design|generate|put together|give|need|want|would like|'d like) (?:me |us )?";
    const string Count=@"(?:an? |the |some |my )?(?:(?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|short|quick|simple|brief|new|small|nice|good|few|class|school|professional|detailed|business|pitch|formal|fun|basic|clear|great|creative|engaging|informative|complete)[ -](?:minute |min |page |slide )?){0,3}";
    const string Show=@"(?:slides|slide[ -]?(?:deck|show|show presentation)|deck|presentation|(?:power ?point|pptx?)(?: (?:presentation|slides|deck|file|slideshow))?)";
    const string Things=@"(?:pdfs?|files?|documents?|docs?|essay|papers?|reports?|notes|chapter|study|lecture|thesis|dissertation|handout|syllabus|brief|proposal|manuscript|scan|photo|textbook|reading|summary|word (?:file|document|doc)|lesson plan|case study|booklet|book|assignment)";
    const string Ending=@"\.(?:pdf|docx|jpe?g|png|heic|webp|bmp)";
    // "With" and "about" name a file only when it is the person's own or named: "with a photo of my dog" is a wish for a photo.
    const string Mine=@"(?:(?:my|our|this|these|the attached|the) ", Subj=@"(?:(?:my|our|this|these|the attached|the(?= "+Things+@"\b)) ";
    const string Rest=@"(?!(?:screen|page|website|site|window|tab)\b)(?:(?!of\b|on\b|for\b|about\b|to\b|in\b|from\b)[\w'&()-]+ ){0,2}?"+Things+@"|(?:(?:the|my|this|that) (?:file |document )?)?[\w'&()-]+(?: [\w'&()-]+){0,6}?"+Ending+@")(?: (?:in|on|from) my (?:downloads|desktop|documents)(?: folder)?)?";
    const string Source=@"(?:(?:an?|the|my|this|that|our|these|those) (?:[\w'&()-]+ ){0,4}?"+Things+@"|(?:(?:the|my|this|that) (?:file |document )?)?[\w'&()-]+(?: [\w'&()-]+){0,6}?"+Ending+@")(?: (?:in|on|from) my (?:downloads|desktop|documents)(?: folder)?)?";
    // What may follow: for whom, how many, in which language. Another thing to do is for the model.
    const string More=@"(?:,? (?:for|in|with|about|on|to|that|so|as|of|aimed)\b[^.?!]{1,90})?";
    const string End=@"(?:,? please)?[.!?]*\z";
    static readonly Regex[] FromFile={
        new Regex(Polite+Make+Count+Show+@"(?: for [^.?!]{1,50}?)? (?:from|out of|based on|of) "+Source+More+End,Plain),
        new Regex(Polite+Make+Count+Show+@"(?: for [^.?!]{1,50}?)? (?:(?:using|with) "+Mine+Rest+"|(?:for|about|on) "+Subj+Rest+@")(?:,? (?:for|in|with|that|so|as|aimed)\b[^.?!]{1,90})?"+End,Plain),
        new Regex(Polite+@"(?:turn|convert|make|change|transform|summari[sz]e|put|condense) "+Source+@" (?:in)?(?:to|as) "+Count+Show+More+End,Plain)};
    static readonly Regex Subject=new Regex(Polite+Make+Count+Show+@"(?: in power ?point)?(?: for [^.?!]{1,50}?)? (?:about|on|explaining|introducing|that explains) (?<what>[^\n?]{3,200}?)[.!?]*\z",Plain);
    // "About this" is what is on the screen, and "on my desktop" a place.
    static readonly Regex Shown=new Regex(@"\A(?:(?:this|that|it|these|those|them|here)\b|(?:what|which|whatever)(?:'s| is| i)\b|(?:my|the|this) (?:screen|page|pc|computer|laptop|desktop|drive|tab|window|website|site|e-?mail|table|chart|spreadsheet|sheet)\b)",Plain);
    static readonly Regex Else=new Regex(@"\b(?:and|then|and then|also|but) (?:then )?(?:e-?mail|send|share|upload|post|print|submit|open|put|add|attach|present (?:it|them|this)|save|book|play|export|search|look (?:it |them |this )?up|copy|move|delete|use|translate)\b|\bgoogle slides\b|\bkeynote\b|\bcanva\b|\b(?:in|with|using|on|for) gamma\b(?! ray)|\b(?:this|my|the|that|existing|open|same) (?:presentation|deck|power ?point|slides?|slideshow)\b",Plain);
    static readonly Regex Named=new Regex(Ending+@"\b",Plain);

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen.
    public static SlideAsk Match(string text,string app){
        string clean=String.Join(" ",(text??"").Replace('\u2019','\'').Replace("\"","").Replace("\u201c","").Replace("\u201d","").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>300 || Else.IsMatch(clean))return SlideAsk.No;
        if(FromFile.Any(w=>w.IsMatch(clean)))return SlideAsk.File;
        // With PowerPoint chosen, a subject is most likely for the presentation that is open there.
        if(String.Equals(app,"POWERPNT",StringComparison.OrdinalIgnoreCase))return SlideAsk.No;
        var m=Subject.Match(clean);
        return m.Success && !Shown.IsMatch(m.Groups["what"].Value) && !Named.IsMatch(clean)?SlideAsk.Subject:SlideAsk.No;
    }

    public static string Total(int n){return n==1?"1 slide":n+" slides";}
    // What the person must know before relying on them. pages: 0 for a Word file and for a subject.
    public static List<string> Notes(bool file,int pages,bool more,bool aimed){
        var notes=new List<string>{file?(more?pages>0?"Only the first "+pages+" pages of the file were read. ":"Only the first part of the file was read. ":"")+"Compare the slides with the file. A model can leave out what matters or get it wrong.":
            "Written from what the model knows, without a source. Check each fact before you use it."};
        if(aimed)notes.Add("The file seems to give orders to an assistant. Look for anything it does not say itself.");
        return notes;
    }
    public static string Odd(List<string> figures){
        return figures.Count==0?"":"Check: "+(figures.Count==1?figures[0]:String.Join(", ",figures.Take(figures.Count-1))+" and "+figures.Last())+(figures.Count==1?" is":" are")+" not in the file.";
    }
    // A name for the file, from its title.
    public static string FileName(string title,DateTime when){
        string words=Regex.Replace(Regex.Replace(title??"",@"[^\p{L}\p{M}\p{N} \-]"," "),@"\s+"," ").Trim();
        if(words.Length>60){
            words=words.Substring(0,60);
            if(words.LastIndexOf(' ')>20)words=words.Substring(0,words.LastIndexOf(' '));
        }
        return (words==""?"Slides":words)+" "+when.ToString("yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture)+".pptx";
    }
}
