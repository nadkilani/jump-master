using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

// "Put the table in this PDF into Excel": the words that ask for it, and what is said about the table (FileTable.cs).
// No window and no state, so pc/check/websearch runs it on any OS.
static class FileTableRules {
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Polite=@"\A(?:(?:please|can you|could you|would you|now|help me|i need you to) )*";
    const string Verb=@"(?:put|turn|copy|get|pull|make|convert|collect|extract|list|export|import|change|transform|transfer|organi[sz]e)";
    // What of it: "the transactions from". Few words, and none that point at the screen.
    const string Of=@"(?:(?!this |that |these |those )(?:all (?:of )?)?(?:(?:the|every|each|any|its) )?(?:[\w',&/-]+ ){1,8}?(?:in|from|of|on|out of) )?";
    // Files of another kind are not in the picker.
    const string Few=@"(?:(?!(?:of|in|on|for|about|from|with|to|at|by|that|and|excel|csv|tsv|text|txt|json|xml|html?|zip|log|xlsx?|pptx?|power ?point|audio|video|music|sound|code|config|numbers)\b)[\w'&()-]+ ){0,3}?";
    const string There=@"(?: (?:in|on|from) my (?:downloads|desktop|documents)(?: folder)?)?";
    const string ByName=@"(?:(?:the|my|this|that) (?:file |document )?)?[\w'&(),-]+(?: [\w'&(),-]+){0,6}?\.(?:pdf|docx|jpe?g|png|heic|webp|bmp)";
    const string OneFile=@"(?:(?:an?|the|my|this|that|our) "+Few+@"(?:pdf|file|word (?:file|document|doc)|docx|scan|photo|picture|image|screenshot)|pdfs?|"+ByName+")"+There;
    // By its kind; with an app chosen it is most likely what is open there.
    const string Paper=@"(?:my|our|this|the|an?) "+Few+@"(?:statement|price ?list|invoice|timetable|time ?table|time ?sheet|bill|inventory|order form|packing list|roster|pay ?slip)"+There;
    const string Sheet=@"(?:an? )?(?:(?:new|simple|google|excel) )*(?:spreadsheet|table|sheet|csv(?: file)?|excel(?: file| sheet| table| spreadsheet| workbook| format)?|workbook|google sheets?|xlsx(?: file)?)";
    const string Tail=@"(?:[.,;:]? (?:with|include|including|showing|show|columns?|for|by|sorted by)\b[^.?!]{1,120})?(?:,? (?:please|thanks|thank you))?[.!? ]*\z";
    static Regex[] Ways(string source){
        return new[]{new Regex(Polite+"(?:"+Verb+"|i (?:want|need|would like|'d like)) "+Of+source+" (?:in|into|to|as|on) "+Sheet+Tail,Plain),
            new Regex(Polite+@"(?:make|build|create|give|get|write|i (?:want|need|would like))(?: me)? "+Sheet+" (?:of|from|out of|with|using) "+Of+source+Tail,Plain),
            new Regex(Polite+@"(?:extract|get|pull|copy|export) (?:all )?(?:the )?(?:[\w'-]+ ){0,2}?(?:tables?|transactions|line items) (?:from|out of|in) "+source+@"(?:,? please)?[.!? ]*\z",Plain)};
    }
    static readonly Regex[] File=Ways(OneFile),Kind=Ways(Paper);
    static readonly Regex Shown=new Regex(@"\b(?:in|on|into|to|from|at) (?:this|the|my|that|these) (?:open |current |browser |web ?)?(?:spreadsheet|sheet|workbook|page|app|window|form|e-?mail|mail|chat|folder|drive|tab|screen|site|website|pc|computer|laptop)\b|\b(?:largest|biggest|changes|names?) (?:of|in) \b",Plain);

    // "Put this picture in Excel" is a wish for the picture itself, and with an app chosen "convert this file to Excel" is about the open one.
    static readonly Regex Whole=new Regex(@"\b(?:put|copy|get|import|paste|transfer|want|need) (?:an?|the|my|this|that) (?:[\w-]+ ){0,2}?(?:photo|picture|image|screenshot)\b",Plain),
        Open=new Regex(Polite+@"(?:convert|export|turn|make|change|transform|import|put|get) (?:this|the|my|that) file\b",Plain);
    // apps: whether an app is chosen, which "my bank statement" is most likely open in.
    public static bool Match(string text,bool apps){
        string clean=String.Join(" ",(text??"").Replace('\u2019','\'').Replace("\"","").Replace("\u201c","").Replace("\u201d","").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        return clean.Length<=300 && !Shown.IsMatch(clean) && !TableRules.Second(clean) && !Whole.IsMatch(clean) && !(apps && Open.IsMatch(clean)) && (File.Any(w=>w.IsMatch(clean)) || (!apps && Kind.Any(w=>w.IsMatch(clean))));
    }

    public class Sum {public string Column="",Added="",Said="";public bool Agrees;}
    // Rows the window shows: each cell is drawn, so fewer of a wide table.
    public static int Seen(int columns){return Math.Max(20,Math.Min(200,2400/Math.Max(1,columns)));}
    public static string Rows(int n){return n+(n==1?" row":" rows");}
    // What does not add up comes first and is told apart, as a value to look at.
    public static List<string> Odd(List<Sum> sums){
        return sums.Where(s=>!s.Agrees).Select(s=>"\u201c"+s.Column+"\u201d adds up to "+s.Added+", but the file says "+s.Said+". A row may be missing or misread.").ToList();
    }
    // Amounts of a column that are no plain number: Excel leaves them out of a sum.
    public static string Texts(string column,int count){return (count==1?"1 value in \u201c"+column+"\u201d is":count+" values in \u201c"+column+"\u201d are")+" no plain number, so a sum in Excel leaves "+(count==1?"it":"them")+" out.";}
    public static string Unchecked(string column){return "The total of \u201c"+column+"\u201d could not be checked. Compare it with the file.";}
    public static List<string> Notes(List<Sum> sums,int rows,int seen,int check,int left,bool cut,string last,int others,int pages,bool more,bool aimed){
        var notes=sums.Where(s=>s.Agrees).Select(s=>"\u201c"+s.Column+"\u201d adds up to "+s.Added+", the total in the file.").ToList();
        if(cut)notes.Add("The answer ended before the table did. The last row read starts with \u201c"+last+"\u201d. Ask again for the part after it.");
        if(more)notes.Add(pages>0?"Only the first "+pages+" pages of the file were read.":"Only the first part of the file was read.");
        if(left>0)notes.Add(Rows(left)+" could not be read and "+(left==1?"is":"are")+" not in the table.");
        notes.Add("Compare it with the file. A model can misread a value or leave out a row.");
        if(check>0)notes.Add((check==1?"1 value is":check+" values are")+" marked \u201ccheck\u201d: the file does not have "+(check==1?"it":"them")+" written like that. In Excel "+(check==1?"it stays":"they stay")+" text.");
        if(others>0)notes.Add("The file has "+(others==1?"1 other table":others+" other tables")+". Say which one you want to get it.");
        if(rows>seen)notes.Add("The first "+seen+" rows are shown here. The copy and the workbook have all "+rows+".");
        if(aimed)notes.Add("The file seems to give orders to an assistant. Compare the table with it closely.");
        return notes;
    }
}
