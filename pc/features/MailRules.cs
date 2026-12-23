using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

enum MailFit { No, Yes, Share }   // Share: the words are about mail, and what is chosen shows none

// What needs an answer in the mail: the words that ask for it, and what the window (MailAnswers.cs) says about
// what was read and what was not. No window and no state, so pc/check/websearch runs it on any OS.
static class MailRules {
    // Mail programs, as in the worker (mail_answers.py), and the browsers a mail page can be open in.
    static readonly string[] Apps={"outlook","olk","thunderbird","hxoutlook"},Browsers={"chrome","msedge","firefox","brave","opera","vivaldi","arc"};
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    // A sentence is taken when it names mail (messages alone are as often a chat's), begins as a question or
    // "show me", asks who waits, what is urgent or what was missed, and has nothing of an ordinary task in it:
    // one mail or sender, a how-to, a second step. The sentences are in pc/check/websearch/Program.cs.
    static readonly Regex Mail=new Regex(@"\b(?:e-?mails?|mails?|inbox|mailbox|outlook|gmail|e-?mailed me)\b",Plain);
    static readonly Regex Asks=new Regex(@"\A(?:(?:i[ '\u2019][\w '\u2019]{2,50}|inbox|mail|hey|hi|ok|please|so)[,:]? )*?(?:(?:can|could|would) you )?(?:tell me |show |list |give me |check |(?:take a )?look |go through |pull up |help me |find |see |"+
        @"catch me up |i (?:want|need) (?:to know |the list )|(?:which|what|who|whose|any|anything|anyone|is|are|do|does|did|have|has)\b|(?:unanswered |my )*(?:e-?mails|mails|messages)\b)",Plain);
    static readonly Regex Wants=new Regex(@"\b(?:un)?(?:answer|repl[iy]|respon[ds])|\b(?:waiting|urgent(?! care)|important|pending|overdue|miss|missed|attention|action|asking|needs? me|back to|hear (?:back )?from|owe|behind on|"+
        @"(?:deal|do|act|follow|take|catch me) (?:up|with|on|about|care)|questions? for me|from me|time[- ]sensitive|new in my)\b|can['\u2019]?t wait",Plain);
    static readonly Regex Other=new Regex(@"[.!?;]\s|\b(?:this|that|does an|the (?:\w+ )?)(?<!most urgent ) ?(?:e-?mail|mail)\b(?! i\b)|\b(?:did|does|whether|if|has|is my|my e-?mail) (?!i\b|any|an e|need|that|which|for|and|today)\w|"+
        @"\band (?!tell me|find|see|list|is\b)\w|\b(?:from|to|about|with) (?!me\b|my\b|be\b|do\b|deal|get|follow|act|take|hear|know|look|an(?:y|swer)|some|repl|respon|today|in\b|first|yet|vacation|holiday)\w|\blook like\b|"+
        @"\b(?:how|when|then|why|where|sync|send|sent|write (?!back)|draft|delete|archive|forward|(?<!still )open|move|mark|print|summari[sz]e|attach\w*|ways?|best|settings?|rules?|label|folder|calendar|button|address|password|signature|"+
        @"notifications?|window|tab|word|excel|teams|app|server|install\w*|updates?|version|merge)\b",Plain);
    // Without the word mail, and only where mail is what the person sees: in a browser, by the window's title.
    static readonly Regex Open=new Regex(@"\A(?:please )?(?:what|who) (?:needs|is waiting for) (?:an? (?:answer|reply|response)|answering|(?:a )?replying to)(?: from me)?(?: today| now)?(?: please)?[.!?]?\z",Plain);
    static readonly Regex Page=new Regex(@"\A(?:\(\d+\+?\) )?(?:inbox|e?-?mail)(?: \([\d,.]+\))? [-|\u2013\u2014] .*\b(?:gmail|outlook|mail)\b",Plain);

    // Classic Outlook names the open folder: "Tasks - ada@example.com - Outlook".
    static readonly Regex Elsewhere=new Regex(@"\A(?:calendar|contacts|people|tasks|to-?do|notes|journal|rss)\b.* - outlook\z",Plain);

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen. title: of its window.
    public static MailFit Fit(string text,string app,string title){
        string clean=String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>120)return MailFit.No;
        bool named=Mail.IsMatch(clean) && Asks.IsMatch(clean) && Wants.IsMatch(clean) && !Other.IsMatch(clean);
        if(!named && !Open.IsMatch(clean))return MailFit.No;
        if(Apps.Contains((app??"").ToLowerInvariant()))return Elsewhere.IsMatch(title??"")?MailFit.Share:MailFit.Yes;
        if(Browsers.Contains((app??"").ToLowerInvariant()) && (named || Page.IsMatch(title??"")))return MailFit.Yes;
        return named?MailFit.Share:MailFit.No;
    }

    // What the person must know before trusting the list; empty when all that was on the screen was read and answered.
    public static List<string> Gaps(bool partial,int dropped,bool unclear,bool aimed){
        var gaps=new List<string>();
        if(partial)gaps.Add("Part of the list on the screen could not be read, so a message can be missing here.");
        if(dropped>0)gaps.Add("The model named "+dropped+(dropped==1?" message that is":" messages that are")+" not in the list. Left out here.");
        if(unclear)gaps.Add("The model's answer could not be read. Ask again.");
        if(aimed)gaps.Add("A message here seems to give orders to an assistant. Check the mail list yourself.");
        return gaps;
    }
    // With no row to show. Only a full reading may say that nothing was found, and then only as an opinion.
    public static string None(int read,bool full){
        return !full?"No message to show, but not everything could be checked.":read==1?"This message does not seem to ask for an answer.":"None of these "+read+" messages seems to ask for an answer.";
    }
}
