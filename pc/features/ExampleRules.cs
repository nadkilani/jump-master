using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

// Something a person can ask for, in words that work as they stand. Site: where it belongs, for the home screen's two.
class AskLine {
    public string Group, Words, Says;
    public AskSite[] Sites;
    public bool Drives;   // it clicks and types: not in Guide
    public AskLine(string group,string words,string says,params AskSite[] sites){Group=group;Words=words;Says=says;Sites=sites;}
}
enum AskSite { Desktop, Page, Mail, Writing, Sheet, Other }

// What the home screen and the list of requests offer (ExampleList.cs). No UI: pc/check/websearch tests on any OS that each
// sentence is still taken by the feature it belongs to, so that none is offered that has stopped working.
static class ExampleRules {
    const string Files="Your files", Screen="What is on the screen", Learn="Learning an app", Rest="Everything else";
    public static readonly AskLine[] All={
        new AskLine(Files,"Sort my Downloads into folders","Shows where each file would go first. You can undo it.",AskSite.Desktop),
        new AskLine(Files,"Find the PDF I downloaded yesterday","By name, day or the words inside. Works without a key.",AskSite.Desktop),
        new AskLine(Files,"Make a spreadsheet from the receipts in my Downloads","Reads the files you tick and adds up the amounts.",AskSite.Desktop),
        new AskLine(Files,"Put the table in a PDF into Excel","A statement, a price list, a timetable. Amounts are checked against the total in the file.",AskSite.Desktop,AskSite.Sheet),
        new AskLine(Files,"Make slides from a PDF","Or from a Word file, or about any subject. You correct them, then PowerPoint opens.",AskSite.Desktop,AskSite.Writing),
        new AskLine(Files,"Make a study guide from a PDF","Or a summary, a quiz or a letter from your CV. You correct it, then Word opens.",AskSite.Writing),
        new AskLine(Files,"Add the dates in a PDF to my calendar","The deadlines of a syllabus, or a trip. You save them yourself.",AskSite.Desktop),
        new AskLine(Files,"Rename the scans in my Downloads by what they are","Reads the files you tick and shows each new name first. You can undo it.",AskSite.Desktop),
        new AskLine(Screen,"Put this list in a spreadsheet","Hotels, prices, people: any list the chosen app shows.",AskSite.Page),
        new AskLine(Screen,"Add these dates to my calendar","Flights, bookings and deadlines. You save each one yourself.",AskSite.Page,AskSite.Mail),
        new AskLine(Screen,"What needs an answer in my mail?","Reads the part of your inbox that is on the screen.",AskSite.Mail),
        new AskLine(Screen,"Check this page against a file","Finds what does not agree with a PDF, a Word file or a picture.",AskSite.Page),
        new AskLine(Screen,"Does this essay follow the rubric?","Asks for the rubric, then lists what seems to be missing.",AskSite.Writing),
        new AskLine(Screen,"Fill in this form from my CV","Or from any PDF, Word file or picture. You check each value first, and send the form yourself.",AskSite.Page),
        new AskLine(Learn,"Walk me through turning on dark mode","One step at a time. You do each one.",AskSite.Desktop),
        new AskLine(Learn,"Walk me through adding page numbers","The same, in the app you chose.",AskSite.Writing),
        new AskLine(Learn,"Walk me through making a chart","The same, in a spreadsheet.",AskSite.Sheet),
        new AskLine(Learn,"Where do I change the settings?","Points at the place in the chosen app.",AskSite.Other,AskSite.Sheet),
        new AskLine(Rest,"Find hotels in Lisbon under $200 a night","Searches the web in browsers that are not signed in. You are asked first.",AskSite.Desktop),
        new AskLine(Rest,"What does this window show?","An answer about whatever is on the screen.",AskSite.Other),
        new AskLine(Rest,"Open Notepad and write a shopping list","Clicks and types for you. Choose Drive first.",AskSite.Desktop){Drives=true}};

    static readonly HashSet<string> Browsers=new HashSet<string>(StringComparer.OrdinalIgnoreCase){"chrome","msedge","firefox","brave","opera","vivaldi","arc"};
    // `process`: the chosen app's, null for a whole screen. `mail`: its window is a mail list.
    public static AskSite Site(string process,string title,bool mail){
        if(String.IsNullOrEmpty(process))return AskSite.Desktop;
        if(mail)return AskSite.Mail;
        if(process.Equals("WINWORD",StringComparison.OrdinalIgnoreCase))return AskSite.Writing;
        if(process.Equals("EXCEL",StringComparison.OrdinalIgnoreCase))return AskSite.Sheet;
        if(!Browsers.Contains(process))return AskSite.Other;
        return Regex.IsMatch(title??""," - Google Docs\\b")?AskSite.Writing:Regex.IsMatch(title??""," - Google Sheets\\b")?AskSite.Sheet:AskSite.Page;
    }
    // Two for the home screen, others each day. `acts`: the mode is Drive. Background works in one app only and cannot open another.
    public static string[] Two(AskSite site,bool acts,DateTime day){
        var fit=All.Where(a=>a.Sites.Contains(site) && (acts || !a.Drives)).ToList();
        int at=(int)(day.Date.Ticks/TimeSpan.TicksPerDay%fit.Count);
        return new[]{fit[at].Words,fit.Count>1?fit[(at+1)%fit.Count].Words:All.First(a=>a.Sites.Contains(AskSite.Other) && a.Words!=fit[at].Words).Words};
    }
    static readonly Regex Help=new Regex(@"\A(?:help(?: me)?|(?:so |ok(?:ay)?,? )?what (?:can|could) (?:you do(?: for me)?|i (?:ask|type|say|do with (?:you|this app|jump master))(?: you)?(?: (?:for|to do))?)|what (?:do you do|are you able to do)|what should i (?:ask|type|say)(?: you)?|(?:show me|tell me) what (?:you can do|i can ask)|(?:show me|give me) (?:some )?examples)[?.!]*\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    public static bool Asked(string text){return Help.IsMatch((text??"").Trim());}
}
