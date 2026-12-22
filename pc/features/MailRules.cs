using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

enum MailFit { No, Yes, Share }   // Share: the words are about mail, and no app that can show mail is chosen

// What needs an answer in the mail: the words that ask for it, and what the window says about what
// was read and what was not (MailAnswers.cs). No window and no state, so pc/check/websearch runs it on any OS.
static class MailRules {
    // Mail programs, as in the worker (mail_answers.py), and the browsers a mail page can be open in.
    public static readonly string[] Apps={"outlook","olk","thunderbird","hxoutlook"};
    static readonly string[] Browsers={"chrome","msedge","firefox","brave","opera","vivaldi","arc"};
    const string Mails="(?:e-?mails?|mails?)", Answer="(?:an? (?:answer|reply|response)|answering|(?:a )?replying to|to be answered)";
    static readonly Regex Named=new Regex(
        @"\A(?:please )?(?:(?:(?:which|what) "+Mails+" (?:needs?|wants?) "+Answer+
        @"|(?:which|what) "+Mails+@" (?:do I (?:need|have) to|should I) (?:answer|reply to)"+
        @"|what did I miss in (?:my |the )?(?:e-?mails?|mail|inbox|outlook|gmail)"+
        @"|(?:who|what) needs "+Answer+@" in (?:my |the )?(?:e-?mails?|mail|inbox|outlook|gmail)))(?: today| now)?(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    // These words do not say mail. They are taken only where mail is what the person sees; anywhere else, a
    // whole screen too, they stay a task about that app.
    static readonly Regex Open=new Regex(@"\A(?:please )?(?:what|who) (?:needs|is waiting for) "+Answer+@"(?: from me)?(?: today| now)?(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);

    // What a mail service calls its page: "Inbox (3) - sam@example.com - Gmail", "Mail - Sam Lee - Outlook", with the
    // browser's own words after it. The worker reads the page's title by the same rule (page in mail_answers.py).
    static readonly Regex Service=new Regex(@"\A(?:gmail|outlook(?:\.com| web app)?)(?: and \d+ more pages?)?\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex OtherService=new Regex(@"\A(?:.* )?(?:web)?mail(?: and \d+ more pages?)?\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex Address=new Regex(@"\A[^\s@]+@[^\s@]+\z",RegexOptions.CultureInvariant);
    static readonly Regex Folder=new Regex(@"\A(?:e-?mail|mail|inbox|all inboxes|all mail|junk email|spam|archive|deleted items|trash|starred|important|unread|focused|other)\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex NotMail=new Regex(@"\A(?:(?:.* )?calendar|people|contacts|to do|tasks|notes|files|settings|sent(?: mail| items)?|drafts?|outbox|scheduled)\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    public static bool Page(string title){
        var parts=Regex.Split(title??"",@"\s[-\u2013\u2014|]\s").Select(p=>p.Trim()).ToList();
        string first=Regex.Replace(parts[0],@"\A\(\d+\+?\)\s*|\s*\([\d,.]+\+?\)\z","");
        if(NotMail.IsMatch(first))return false;
        var rest=parts.Skip(1).ToList();
        bool address=rest.Any(p=>Address.IsMatch(p));
        return rest.Any(p=>Service.IsMatch(p))?address || Folder.IsMatch(first):address && rest.Any(p=>OtherService.IsMatch(p));
    }

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen. title: of its window.
    public static MailFit Fit(string text,string app,string title){
        if(text==null || text.Length>200)return MailFit.No;
        string clean=String.Join(" ",text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        bool named=Named.IsMatch(clean);
        if(!named && !Open.IsMatch(clean))return MailFit.No;
        string name=(app??"").ToLowerInvariant();
        if(Apps.Contains(name) || (Browsers.Contains(name) && (named || Page(title))))return MailFit.Yes;
        return named?MailFit.Share:MailFit.No;
    }

    public static string Read(int n){
        return "Read "+n+(n==1?" message that was":" messages that were")+" on the screen. Older ones were not read, and no mail was opened.";
    }
    // What the person must know before trusting the list; empty when all that was on the screen was read and checked.
    public static List<string> Gaps(bool partial,int dropped,bool cut,bool aimed){
        var gaps=new List<string>();
        if(partial)gaps.Add("Part of the list on the screen could not be read, so a message can be missing here.");
        if(dropped>0)gaps.Add("Part of the answer was left out, because its words are not in the mail.");
        if(cut)gaps.Add("The answer was cut short, so a message can be missing here.");
        if(aimed)gaps.Add("A message here seems to give orders to an assistant. Check the mail list yourself.");
        return gaps;
    }
    // With no row to show. Only a full reading may say that nothing was found, and then only as an opinion.
    public static string None(int read,bool full){
        return !full?"No message to show, but not everything could be checked.":
            read==1?"This message does not seem to ask for an answer.":"None of these "+read+" messages seems to ask for an answer.";
    }
}
