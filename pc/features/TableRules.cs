using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;

enum TableFit { No, Yes, Share }   // Share: the words ask for it, and no single app is chosen

// "Put these hotels in a spreadsheet": the words that ask for a table of what is on the screen, and what is said
// about it. No window and no state, so pc/check/websearch runs it on any OS.
static class TableRules {
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Sheet=@"(?:(?:new|simple|google|excel) )*(?:spreadsheet|table|sheet|csv|excel(?: file| sheet| table)?|google sheets?)\b";
    const string Words=@"[\w' ,&/$%()-]*?";
    // What is on the screen, said as such: "these", "on this page". "This table" is a thing in the app, for a task, and "this month" is no thing on it.
    const string Here=@"(?:\b(?:this|these|those)\b(?! (?:table|spreadsheet|sheet|workbook|file|cells?|columns?|rows?|month|week|weekend|year|quarter|semester|term|time|way|morning|afternoon|evening|\w+day|coming|next)\b)|"+
        @"\bon (?:the|my|this) (?:screen|page|site)\b|\b(?:from|in|of) (?:the|my) (?:page|screen|results|list|e-?mail|mail|inbox)\b)";
    // After it only what the table should hold, and thanks. Anything else can be a second step, so the whole is an ordinary task.
    const string Tail=@"(?:[.,;:]? (?:with|include|including|showing|show|columns?|for|by|sorted by|ordered by)\b"+Words+@")?(?:[.,!]? (?:please|thanks|thank you))?[.!? ]*\z";
    const string Polite=@"\A(?:(?:please|can you|could you|would you|now) )*";
    static readonly Regex Into=new Regex(Polite+@"(?:put|turn|copy|get|pull|make|convert|collect|extract|list|organi[sz]e)\b"+Words+Here+Words+@"\b(?:in|into|to|as|on) (?:an? )?"+Sheet+Tail,Plain);
    static readonly Regex Of=new Regex(Polite+@"(?:make|build|create|give|get|show|write|i (?:want|need|would like))\b(?: me)? (?:an? )?"+Sheet+@" (?:with "+Words+@" )?(?:of|from|out of|with) (?!contents\b)"+Words+Here+Words+Tail,Plain);
    // A second step, or work inside a sheet: an ordinary task.
    static readonly Regex Other=new Regex(@"(?:\b(?:and|then)|,) (?:then |also )?(?:e-?mail (?:it|this|them)|send|share|sort|chart|plot|open|save|upload|print|format|add|fill|paste|type|click|press|delete|remove|book (?:the|a|one|it)|reply|close|highlight|colou?r)\b|"+
        @"\bmy (?:budget|existing|old|other)\b|\b(?:existing|called|named)\b|\b(?:bold|wider|formula|pivot|chart|slides?|powerpoint|how|insert|times table|button|shortcut)\b",Plain);
    static readonly string[] SheetApps={"excel","et","soffice","soffice.bin","scalc"};

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen.
    public static TableFit Fit(string text,string app){
        string clean=String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>300 || !(Into.IsMatch(clean) || Of.IsMatch(clean)) || Other.IsMatch(clean))return TableFit.No;
        if(String.IsNullOrEmpty(app))return TableFit.Share;
        return Array.IndexOf(SheetApps,app.ToLowerInvariant())>=0?TableFit.No:TableFit.Yes;
    }

    // What the person must know before using the table.
    public static List<string> Notes(int check,bool aimed){
        var notes=new List<string>{"Only what was on the screen is here. Scroll and ask again for more."};
        if(check>0)notes.Add((check==1?"1 value is":check+" values are")+" marked \u201ccheck\u201d: not found in the words this window gives, so read from the picture alone.");
        if(aimed)notes.Add("Something on this screen seems to give orders to an assistant. Compare the table with the screen.");
        return notes;
    }
}
