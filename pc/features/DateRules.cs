using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

// One thing for the calendar, as the worker found it (freefall_pc/dates.py). Start and End are the times where it happens.
sealed class DateItem {
    public string What="",Place="",Zone="",EndZone="";
    public DateTime Start;
    public DateTime? End;
    public bool AllDay;
    public List<string> Check=new List<string>();
    public bool Take=true;
}

// "Add this flight to my calendar": the words that ask for it, and what a calendar gets (Dates.cs). No window and no
// state, so pc/check/websearch runs it on any OS. `zone` gives the PC's time zone for a name such as Europe/Lisbon, or null.
static class DateRules {
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Polite=@"\A(?:(?:please|can you|could you|would you|now) )*";
    // What is on the screen. A day or an hour in the words is something to write, not something to read: an ordinary task.
    const string Not=@"(?!(?:at|on|in|with|for|from|to|and|then|next|tomorrow|today|tonight|every|\w+day|changes?|columns?|slides?|files?|pictures?|photos?|jan(?:uary)?|feb(?:ruary)?|march|april|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|\d{1,2}(?::\d\d)?(?:am|pm)|\d{1,2}:\d\d)\b)";
    // After "my" and "the" only what a screen can show with a date: "my mom's birthday" is something to write.
    const string Things=@"(?:flights?|trips?|journeys?|bookings?|reservations?|hotels?|stays?|itinerar(?:y|ies)|appointments?|meetings?|events?|dates?|deadlines?|assignments?|homework|exams?|quizzes|class(?:es)?|lectures?|seminars?|schedule|timetable|syllabus|shifts?|games?|matches|fixtures|concerts?|shows?|trains?|tickets?|invit(?:es?|ations?)|calls?|interviews?|holidays|due dates|webinars?|conferences?|workshops?|sessions?)(?: details)?";
    const string These=@"(?:it|them|(?:this|these|(?:all|both)(?: of)?(?: (?:this|these|the|my|our))?)(?: "+Not+@"[a-z0-9'-]+){0,4}?|(?:the|my|our)(?: "+Not+@"[a-z0-9'-]+){0,2}? "+Things+")";
    const string Mine=@"(?:(?:my|the|our) )?(?:(?:google|outlook|work|personal|private|family|school|shared) )?calendar";
    static readonly Regex[] Words={
        new Regex(Polite+@"(?:add|put|save|get|copy|enter|import) "+These+@"(?: (?:on|from|in|for) (?:this|the|my) (?:page|screen|site|list|e-?mail|mail|message|syllabus|booking|confirmation|itinerary|class|course|table|document|chat|invitation|ticket))? (?:to|in|into|on|onto) "+Mine+@"(?:,? (?:please|thanks|thank you))?[.!?]*\z",Plain),
        new Regex(Polite+@"(?:make|create|add) (?:an? |the )?(?:events?|calendar (?:events?|entry|entries)|(?:entry|entries)(?=.* calendar\b)) (?:for|from|of|out of) "+These+@"(?: (?:in|to|on) "+Mine+@")?(?:,? (?:please|thanks|thank you))?[.!?]*\z",Plain)};

    // "Add the deadlines in my syllabus.pdf to my calendar": a file the person picks (FileDates.cs), not what the screen shows.
    // No words that make it something to write: "a reminder to sign lease.pdf", "my call about report.pdf".
    const string Write=@"(?!(?:about|with|for|to|from|at|on|by|this|that|the|an?|tomorrow|today|meetings?|reminders?|calls?|notes?|events?|appointments?|tasks?|time)\b )";
    const string AFile=@"(?:(?:an?|the|my|this|that|our|these|those) (?:"+Write+@"[\w'&()-]+ ){0,4}?(?:pdfs?|files?|word (?:file|document|doc)s?|docx|scan|photo|picture|screenshot|image)|(?:(?:the|my|this|that) (?:file )?)?"+Write+@"[\w'&(),.-]+(?: "+Write+@"[\w'&(),.-]+){0,6}?\.(?:pdf|docx|jpe?g|png|heic|webp|bmp))(?: (?:in|on|from) my (?:downloads|desktop|documents)(?: folder)?)?";
    const string Kinds=@"(?:everything|"+Things+@"|tests?|quiz|finals?|midterms?|projects?|papers?|essays?|readings?)";
    const string Which=@"(?:all )?(?:(?:of )?(?:the|my|our|every|each|any) )?(?:(?!an?\b )"+Not+@"[a-z0-9'-]+ ){0,3}?"+Kinds+@"(?:(?:,|,? and) (?:the )?(?:[a-z]+ )?"+Kinds+@"){0,3}";
    const string Done=@"(?:,? (?:please|thanks|thank you))?[.!?]*\z";
    static readonly Regex[] FileWords={
        new Regex(Polite+@"(?:add|put|save|get|copy|enter|import|find) "+Which+@" (?:from|in|of|on|out of) "+AFile+@" (?:to|in|into|on|onto) "+Mine+Done,Plain),
        new Regex(Polite+@"(?:add|put|save|get|copy|enter|import) "+Which+@" (?:to|in|into|on|onto) "+Mine+@" (?:from|out of) "+AFile+Done,Plain),
        new Regex(Polite+@"(?:add|put|import) "+AFile+@" (?:to|in|into|on|onto) "+Mine+@"(?:,? (?:please|thanks|thank you))?[.!?]*\z",Plain),
        new Regex(Polite+@"(?:make|create|add) (?:an? |the )?(?:events?|calendar (?:events?|entry|entries)|(?:entry|entries)(?=.* calendar\b)) (?:for|from|of|out of) (?:(?:all )?(?:the )?"+Things+@" (?:from|in|of|on) )?"+AFile+@"(?: (?:in|to|on) "+Mine+@")?(?:,? (?:please|thanks|thank you))?[.!?]*\z",Plain)};
    public static bool FromFile(string text){
        string clean=String.Join(" ",(text??"").Replace('\u2019','\'').Replace("\"","").Replace("\u201c","").Replace("\u201d","").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        return clean.Length<=250 && Array.Exists(FileWords,w=>w.IsMatch(clean));
    }

    // app: the process name of the chosen app; null with none chosen, "" for a whole screen.
    public static TableFit Fit(string text,string app){
        string clean=String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        if(clean.Length>200 || !Array.Exists(Words,w=>w.IsMatch(clean)))return TableFit.No;
        return String.IsNullOrEmpty(app)?TableFit.Share:TableFit.Yes;
    }

    // The worker's answer; null when it is not one.
    public static DateItem Item(string what,string place,string start,string end,string zone,string endZone,IEnumerable<string> check){
        var item=new DateItem{What=what??"",Place=place??"",Zone=zone??"",EndZone=endZone??"",Check=check.ToList()};
        DateTime at;bool day;
        if(item.What=="" || !When(start,out at,out day))return null;
        item.Start=at;item.AllDay=day;
        if(!String.IsNullOrEmpty(end) && When(end,out at,out day) && day==item.AllDay)item.End=at;
        return item;
    }
    static bool When(string text,out DateTime at,out bool day){
        day=(text??"").Length==10;
        return DateTime.TryParseExact(text,day?"yyyy-MM-dd":"yyyy-MM-dd HH:mm",CultureInfo.InvariantCulture,DateTimeStyles.None,out at) && at.Year>=1900 && at.Year<=2200;
    }

    // The moment in world time, or null when the zone is not known: then the time counts as this PC's.
    static DateTime? World(DateTime at,string name,Func<string,TimeZoneInfo> zone){
        var there=name==""?null:zone(name);
        if(there==null)return null;
        at=DateTime.SpecifyKind(at,DateTimeKind.Unspecified);
        // An hour that does not exist when the clocks go forward: the one after it.
        return TimeZoneInfo.ConvertTimeToUtc(there.IsInvalidTime(at)?at.AddHours(1):at,there);
    }
    static DateTime World(DateTime at,string name,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc){
        at=DateTime.SpecifyKind(at,DateTimeKind.Unspecified);
        return World(at,name,zone)??TimeZoneInfo.ConvertTimeToUtc(pc.IsInvalidTime(at)?at.AddHours(1):at,pc);
    }
    static string City(string zone){return zone.Substring(zone.LastIndexOf('/')+1).Replace('_',' ');}

    // "Thu 12 Feb 2026, 10:05 to 13:20 (New York time)".
    public static string Say(DateItem item,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc,CultureInfo way){
        const string date="ddd d MMM yyyy";
        if(item.AllDay)return item.Start.ToString(date,way)+(item.End!=null && item.End>item.Start?" to "+item.End.Value.ToString(date,way):"")+", all day";
        bool two=item.End!=null && item.EndZone!=item.Zone;
        string text=item.Start.ToString(date,way)+", "+item.Start.ToString("t",way)+(two?In(item.Zone,zone):"");
        if(item.End!=null)text+=" to "+(item.End.Value.Date!=item.Start.Date?item.End.Value.ToString("ddd d MMM",way)+", ":"")+item.End.Value.ToString("t",way);
        text+=In(item.End!=null?item.EndZone:item.Zone,zone);
        var here=TimeZoneInfo.ConvertTimeFromUtc(World(item.Start,item.Zone,zone,pc),pc);
        return here==item.Start?text:text+". On this PC\u2019s clock it starts "+(here.Date!=item.Start.Date?here.ToString("ddd d MMM",way)+", ":"at ")+here.ToString("t",way);
    }
    static string In(string name,Func<string,TimeZoneInfo> zone){return name!="" && zone(name)!=null?" ("+City(name)+" time)":"";}

    // A time whose place nobody names. In a file that is most of them, so there it is said once (Placeless).
    public static bool NoPlace(DateItem item){return !item.AllDay && item.Zone=="" && item.EndZone=="";}
    public const string Placeless="The file does not say where every time is, so those count as this PC\u2019s time.";
    // What to look at before saving it. file: it is from a file, not from a window.
    public static List<string> Notes(DateItem item,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc,bool file=false){
        var notes=new List<string>(item.Check);
        if(!item.AllDay){
            if(NoPlace(item)){if(!file)notes.Add("The window does not say where this is, so the time counts as this PC\u2019s time.");}
            else foreach(string name in new[]{item.Zone,item.End==null?item.Zone:item.EndZone}.Distinct())if(name=="" || zone(name)==null)
                notes.Add((name==""?"The "+(file?"file":"window")+" does not say where it starts":"This PC does not know the time zone "+name)+", so that time counts as this PC\u2019s time.");
            Clocks(notes,"start",item.Start,item.Zone,zone,pc);
            if(item.End!=null)Clocks(notes,"end",item.End.Value,item.EndZone,zone,pc);
        }
        if(item.End!=null && (item.AllDay?item.End<item.Start:World(item.End.Value,item.EndZone,zone,pc)<=World(item.Start,item.Zone,zone,pc)))notes.Add("It ends before it starts, so the end is left out.");
        return notes;
    }
    static void Clocks(List<string> notes,string name,DateTime at,string there,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc){
        var used=(there==""?null:zone(there))??pc;
        if(used.IsInvalidTime(at))notes.Add("The clocks go forward then, so the time of the "+name+" does not exist. It counts as one hour later.");
        else if(used.IsAmbiguousTime(at))notes.Add("The clocks go back then, so the time of the "+name+" comes twice. It counts as the second one.");
    }
    // Start and end for a calendar. The end of whole days is the day after, as both formats want it. Null: no end is known.
    static void Times(DateItem item,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc,out string start,out string end){
        if(item.AllDay){
            var last=item.End!=null && item.End>item.Start?item.End.Value:item.Start;
            start=item.Start.ToString("yyyyMMdd",CultureInfo.InvariantCulture);end=last.AddDays(1).ToString("yyyyMMdd",CultureInfo.InvariantCulture);
            return;
        }
        const string shape="yyyyMMdd'T'HHmmss'Z'";
        var from=World(item.Start,item.Zone,zone,pc);
        var to=item.End==null?from:World(item.End.Value,item.EndZone,zone,pc);
        start=from.ToString(shape,CultureInfo.InvariantCulture);
        end=(to<=from?from:to).ToString(shape,CultureInfo.InvariantCulture);
    }

    // Over for good on that day: a syllabus keeps the weeks that have passed.
    public static bool Over(DateItem item,DateTime today){return item.Start.Date<today.Date && (item.End==null || item.End.Value.Date<today.Date);}

    // The page where Google Calendar takes a whole file. The person chooses the file and the calendar there.
    public const string Import="https://calendar.google.com/calendar/r/settings/export";
    // The form for a new event in Google Calendar, filled in. The person saves it there.
    public static string Google(DateItem item,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc,CultureInfo way){
        string start,end;
        Times(item,zone,pc,out start,out end);
        // Windows opens no address without end: the name and the place are cut, never the time.
        Func<string,string> part=s=>Uri.EscapeDataString(s.Length<=100?s:s.Substring(0,Char.IsHighSurrogate(s[99])?99:100));
        return "https://calendar.google.com/calendar/render?action=TEMPLATE&text="+part(item.What)+"&dates="+start+"/"+end+
            (item.Place==""?"":"&location="+part(item.Place))+"&details="+Uri.EscapeDataString(Say(item,zone,pc,way));
    }
    // One calendar file (RFC 5545) for Outlook, Windows and others.
    public static string File(IEnumerable<DateItem> items,Func<string,TimeZoneInfo> zone,TimeZoneInfo pc,CultureInfo way,DateTime now,Func<string> id){
        var text=new StringBuilder();
        Action<string> line=s=>{
            // At most 75 bytes in a line; the next one starts with a space. Never in the middle of a character.
            int bytes=0;
            for(int i=0;i<s.Length;i++){
                int more=Char.IsHighSurrogate(s[i]) && i+1<s.Length?2:1;
                int size=Encoding.UTF8.GetByteCount(s.Substring(i,more));
                if(bytes+size>74){text.Append("\r\n ");bytes=1;}
                text.Append(s,i,more);bytes+=size;i+=more-1;
            }
            text.Append("\r\n");
        };
        line("BEGIN:VCALENDAR");line("VERSION:2.0");line("PRODID:-//jump-master//dates//EN");line("METHOD:PUBLISH");
        foreach(var item in items){
            string start,end;
            Times(item,zone,pc,out start,out end);
            string kind=item.AllDay?";VALUE=DATE:":":";
            line("BEGIN:VEVENT");line("UID:"+id());line("DTSTAMP:"+now.ToString("yyyyMMdd'T'HHmmss'Z'",CultureInfo.InvariantCulture));
            line("DTSTART"+kind+start);
            if(end!=start)line("DTEND"+kind+end);
            line("SUMMARY:"+Escape(item.What));
            if(item.Place!="")line("LOCATION:"+Escape(item.Place));
            line("DESCRIPTION:"+Escape(Say(item,zone,pc,way)));
            line("END:VEVENT");
        }
        line("END:VCALENDAR");
        return text.ToString();
    }
    static string Escape(string text){
        text=Regex.Replace(text,@"[\x00-\x1f\x7f]"," ");
        return text.Replace("\\","\\\\").Replace(";","\\;").Replace(",","\\,");
    }
}
