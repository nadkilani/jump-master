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
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Reply="(?:answer|reply|response|repl(?:ies|ying)|respon(?:d|ses|ding)|answer(?:s|ed|ing)|replied|responded)";
    // Mail by name: messages alone are as often a chat's.
    static readonly Regex Mail=new Regex(@"\b(?:e-?mails?|mails?|inbox(?:es)?|mailbox|outlook|gmail|e-?mailed me)\b",Plain);
    // "I have been away, ..." and "Inbox: ..." before the question itself.
    static readonly Regex Before=new Regex(@"\A(?:(?:i(?:['\u2019]ve| have| was|['\u2019]m| am)?|after|since|while) [\w '\u2019]{2,50}, |(?:inbox|mail|e-?mail|outlook|gmail): )",Plain);
    // A question about the list, or "show me" and the like; never the beginning of an order to do something.
    static readonly Regex Asks=new Regex(@"\A(?:(?:hey|hi|ok|okay|please|so|and|quick question)[, ]+)*(?:(?:can|could|would|will) you (?:please )?)?(?:tell me |show (?:me )?|(?:pull|bring) up |help me (?:see|find) |find (?:the |my |all |any )*(?:e-?mails?|mails?) (?=i\b|that|which|needing|waiting)|list |give me |check |(?:take a )?look (?:at|in|through|over) |(?:go|run|read) (?:through|over) |scan |skim |triage |catch me up |see |let me know |find (?:out |(?=what|which|who|any))|"+
        @"i (?:want|need|would like|'d like) to (?:know|see) |i (?:want|need) (?:a|the|my) list of |i wonder |(?:which|what|who|whose|any|anything|anyone|anybody|is|are|am|was|were|do|does|did|have|has|should|must)\b|what['\u2019]s |who['\u2019]s |"+
        @"(?:my )?(?:unanswered |un-?replied |urgent |important |new )*(?:e-?mails|mails|messages)\b|my (?:e-?mail|mail|inbox)\b)",Plain);
    // What is asked: who waits for an answer, what is urgent, what was missed.
    static readonly Regex Wants=new Regex(@"\b(?:needs?|needing|wants?|wanting|requires?|requiring|awaits?|awaiting|expects?|expecting|deserves?|gets?|waiting(?: \w+)? (?:for|on)|due|owe|owed|missing) (?:\w+ ){0,3}"+Reply+@"\b|"+
        @"\b(?:to|should i|must i|do i|i should|i must|haven['\u2019]?t(?: yet)?|have not(?: yet)?|didn['\u2019]?t|did not|not yet|have i not|never|still) (?:\w+ ){0,2}"+Reply+@"\b|\b(?:un-?answered|un-?replied|unresponded)\b|"+
        @"\b(?:needs?|needing|requires?|requiring|wants?|deserves?) (?:my |your |some |any |an? )?(?:attention|action|decision|me|something from me)\b|"+
        @"\bwaiting (?:for|on) (?:me|my)\b|\bwaiting to hear\b|\bkeeping waiting\b|\bwaiting[.?! ]*\z|\bquestions? (?:for|to) me\b|\bto do (?:about|with) (?:my|the)\b|\bwants? something from me\b|\bto (?:deal with|get back to|follow up on|act on|take care of|handle)\b|\b(?:get|got|write|written) back to\b|\bstill waiting\b|\b(?:should|must) (?:i )?(?:deal with|handle|look at|read|start with|take care of|act on|follow up on)\b|"+
        @"\bmiss(?:ed)?\b|\b(?:urgent(?! care)|important|pressing|asap)\b|\bcatch me up\b|\b(?:what(?:['\u2019]s| is)|anything) new in (?:my |the )?(?:e-?mails?|mail|inbox|mailbox)\b|"+
        @"\b(?:outstanding|pending|overdue|behind on|unresolved|priority)\b|\btime[- ]sensitive\b|\bcan(?:['\u2019]?t|not) wait\b|\b(?:owe|owed)\b|\b(?:from|on) me\b|\bask(?:s|ed|ing)? (?:me|for)\b|\bmy (?:input|attention|action|decision)\b|"+
        @"\bneed to (?:look at|read|see|do something)\b|\bexpect(?:s|ing)? (?:\w+ )?from me\b",Plain);
    // One mail, one sender or subject, a how-to, or a second step: that is an ordinary task.
    static readonly Regex Other=new Regex(@"[.!?;:]\s|[\u0022\u201c]|\b(?:this|that|the (?:first|second|third|last|latest|newest|next|open|top|\w+)|(?<!\bowe\b.*)an?(?: \w+)?) (?:e-?mail|mail)\b(?! (?:back|from me|i\b|that|which|waiting))|\bmy (?:e-?mail|mail) (?:get|gets|got|go|went|was|has|reach\w*)\b|look like|\band (?!(?:tell me|show me|give me|list|let me|find|see|say|check|what|which|who|is|are|am|was|were|has|have|haven|do|did|should|need|needs|want|wants|require|requires|expects?|asks?|asking|waiting|still|not|any|anything|i|my|the|people|clients|e-?mails?|mails?|gmail|outlook|inbox|urgent|important|unanswered|pending|overdue)\b)\w|\b(?:from|to|by|with|about|regarding|for) (?!me\b|my\b|be\b|do\b|today|tonight|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|this (?:week|morning|afternoon)|an? |the |any|some|people|others|questions?|deadlines?|e-?mails?\b|mails?\b|messages\b|in\b|at\b|if\b|yet\b|still\b|now\b|and\b|please\b|first\b|your?\b|(?:be )?"+Reply+@"|deal|get|follow|act|take|handle|hear|know|see|look|read|check|attention|action)\w|"+
        @"\b(?:then|and (?:then|also)|how (?:do|can|to|would|does)|why|send|write (?!back)|draft|compose|delete|archive|forward|(?<!still )open|move|ways? to|best|faster|teams|slack|whatsapp|mark|flag|star|pin|snooze|click|press|print|summari[sz]e|attach|unsubscribe|block|type|copy|paste|save|schedule|download|translate|"+
        @"set|turn|change|create|make|add|remove|install|sync|fix|sign|log|search|find (?!out\b|what|which|who|any|(?:the |my |all )*(?:e-?mails?|mails?) (?:i\b|that|which|needing|waiting)|me\b)|sort|filter|export|label|folder|rule|settings?|signature|calendar|automatic|auto-?reply|out of office|notifications?|button|attachments?|links?|pictures?|photos?|password|address|account|template|spam|newsletters?|server|client|app|provider|version|updates?|merge|window|tab|excel|word|spreadsheet|document|notepad|"+
        Reply+@" (?:to )?(?:them|it|him|her|all|everyone|each|every))\b",Plain);
    // Without the word mail. These are taken only where mail is what the person sees; anywhere else, a whole
    // screen too, they stay a task about that app.
    static readonly Regex Open=new Regex(@"\A(?:please )?(?:what|who) (?:needs|is waiting for) (?:an? (?:answer|reply|response)|answering|(?:a )?replying to|to be answered)(?: from me)?(?: today| now)?(?: please)?[.!?]?\z",Plain);

    // What a mail service calls its page: "Inbox (3) - sam@example.com - Gmail", "Mail - Sam Lee - Outlook", with the
    // browser's own words after it. The worker reads the page's title by the same rule (page in mail_answers.py).
    static readonly Regex Service=new Regex(@"\A(?:gmail|outlook(?:\.com| web app)?|[^\s@]+@[^\s@]+)(?: and \d+ more pages?)?\z",Plain);
    static readonly Regex OtherService=new Regex(@"\A(?:.* )?(?:web)?mail(?: and \d+ more pages?)?\z",Plain);
    static readonly Regex Folder=new Regex(@"\A(?:e-?mail|mail|inbox|all inboxes|all mail|junk(?: email)?|spam|archive|deleted items|trash|starred|important|unread|focused|other|search results)\z",Plain);
    static readonly Regex NotMail=new Regex(@"\A(?:.* )?(?:calendar|contacts?|people|to do|tasks?|settings|options|sign in|log in|chat)\z",Plain);
    public static bool Page(string title){
        var parts=Regex.Split(title??"",@"\s[-\u2013\u2014|]\s").Select(p=>p.Trim()).ToList();
        string first=Regex.Replace(parts[0],@"\A\(\d+\+?\)\s*|\s*\([\d,.]+\+?\)\z","");
        return Folder.IsMatch(first) && !parts.Any(p=>NotMail.IsMatch(p)) &&
            parts.Skip(1).Any(p=>Service.IsMatch(p) || (first.Equals("inbox",StringComparison.OrdinalIgnoreCase) && OtherService.IsMatch(p)));
    }

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen. title: of its window.
    public static MailFit Fit(string text,string app,string title){
        if(text==null || text.Length>200)return MailFit.No;
        string clean=String.Join(" ",text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        bool named=clean.Length<=120 && Mail.IsMatch(clean);
        clean=Before.Replace(clean,"");
        named=named && Asks.IsMatch(clean) && Wants.IsMatch(clean) && !Other.IsMatch(clean);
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
        if(dropped>0)gaps.Add("Part of the answer was left out, because the mail does not bear it out.");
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
