using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

// Reads a calendar feed (iCal, RFC 5545) into the items of the coming days, in the PC's time
// zone, and says when each is due. The feed comes from outside: it is only data, every size is
// bounded, and only an http or https address is kept. No window, no network and no file, so it
// also runs on Linux (pc/check/due, pc/tests/test_due.py). Due.cs shows it.
sealed class DueItem {
    public string Title, Course, Link;   // Course "" and Link null when the feed names none
    public DateTime Start;               // in the PC's time zone; midnight of its day for an all-day item
    public DateTime? End;                // when the feed gives one: for an all-day item the midnight after its last day
    public bool AllDay, Due, ZoneUnknown;

    // A time in a zone nobody knows may still be to come for most of a day after the PC's clock says it.
    public bool Passed(DateTime now){return ZoneUnknown && !AllDay?(End??Start).AddDays(1)<=now:AllDay?(End??Start.AddDays(1))<=now:End!=null?End<=now:Start<now;}
    bool Runs(DateTime now){return End!=null && (AllDay?Start<now.Date:Start<=now) && !Passed(now);}
    static string Day(DateTime day,DateTime today){
        return day==today?"today":day==today.AddDays(1)?"tomorrow":
            day>today && day<today.AddDays(CalendarFeed.Days)?day.ToString("dddd",CultureInfo.InvariantCulture):day.ToString("M");
    }
    string Until(DateTime today){
        if(AllDay)return Day(End.Value.AddDays(-1),today);
        return (End.Value.Date==today?"":Day(End.Value.Date,today)+" at ")+End.Value.ToString("t");
    }
    // "tomorrow at 3:00 PM". An all-day item has a day and no time: Canvas sends work due at
    // 11:59 pm that way, so midnight would be wrong by a day.
    public string At(DateTime now){
        string zone=ZoneUnknown?" (time zone not known)":"";
        if(Runs(now))return AllDay && End==now.Date.AddDays(1)?"today, the last day":"now until "+Until(now.Date)+zone;
        bool days=End!=null && (AllDay || End.Value.Date>Start.Date);
        return Day(Start.Date,now.Date)+(AllDay?"":" at "+Start.ToString("t"))+zone+(days?", until "+Until(now.Date):"");
    }
    // Only what the feed calls due is due. Anything else is an event.
    public string When(DateTime now){
        if(!Due)return "Event "+At(now)+(AllDay && End==null?", all day":"");
        return (Passed(now)?"Was due ":"Due ")+At(now);
    }
}

// The feed is not one this can read. The message is for the person and quotes nothing from it.
sealed class FeedException : Exception { public FeedException(string words):base(words){} }

sealed class CalendarFeed {
    public const int Days=7;             // the list: today and the six days after it
    const int Ahead=2*Days;              // read further, so a list that cannot be refreshed still moves on
    const int Farthest=365;              // how far ahead the next deadline is looked for: then its day and month name one day
    const int MaxText=9000000, MaxLine=65536, MaxItems=20000, MaxSteps=2000000;
    public readonly List<DueItem> Items=new List<DueItem>();   // the days read, then the first deadline after them
    public int RepeatsUnread;            // items that repeat in a way this does not read: only the first date is there
    public int DatesUnread;              // items left out because their date is not one

    // The items of the seven days from now, soonest first, and before them what began earlier and still runs.
    public List<DueItem> Week(DateTime now){
        return Items.Where(i=>i.Start<now.Date?!i.Passed(now):i.Start<now.Date.AddDays(Days)).ToList();
    }
    // The first deadline after the seven days when nothing in them is still due, or null.
    DueItem Later(DateTime now){
        if(Week(now).Any(i=>i.Due && !i.Passed(now)))return null;
        return Items.FirstOrDefault(i=>i.Due && i.Start>=now.Date.AddDays(Days));
    }
    static string Named(DueItem later,DateTime now){return later.Title+", "+later.Start.ToString("dddd",CultureInfo.InvariantCulture)+", "+later.At(now);}
    // The list's words for it, or "".
    public string NextDue(DateTime now){
        var later=Later(now);
        return later==null?"":"Next due: "+Named(later,now);
    }
    // The home screen's one line. With gaps it is never the whole truth, and says so.
    public string Line(DateTime now){
        var open=Week(now).Where(i=>!i.Passed(now)).ToList();
        int due=open.Count(i=>i.Due);
        bool gaps=Gaps()!="";
        var next=open.FirstOrDefault(i=>i.Due || due==0);
        string line=due>0?(gaps?"At least ":"")+due+" due this week"+(gaps?" (some items could not be read)":""):
            (gaps?"Some items could not be read. Nothing else is ":"Nothing ")+(next==null?"":"marked ")+"due this week";
        var later=Later(now);
        if(later!=null)return line+". Next: "+Named(later,now);
        return next==null?line:line+". Next: "+next.Title+", "+next.At(now);
    }
    // What the list leaves out or cannot show, or "".
    public string Gaps(){
        var said=new List<string>();
        if(RepeatsUnread>0)said.Add((RepeatsUnread==1?"1 item repeats":RepeatsUnread+" items repeat")+" in a way Jump Master does not read, so only the first date can show.");
        if(DatesUnread>0)said.Add((DatesUnread==1?"1 item is":DatesUnread+" items are")+" left out because the date could not be read.");
        return String.Join(" ",said);
    }

    // ---- reading
    class Stamp { public DateTime Wall; public bool AllDay, Utc; public string Zone; }
    class Prop { public string Value; public Dictionary<string,string> With; }
    class Raw {
        public bool Todo;
        public DueItem Item;   // what it is called, once asked
        public Dictionary<string,Prop> Props=new Dictionary<string,Prop>();
        public List<Prop> Except=new List<Prop>();
        public Prop Get(string name){Prop p;return Props.TryGetValue(name,out p)?p:null;}
        public string Text(string name){var p=Get(name);return p==null?"":p.Value;}
    }
    static readonly HashSet<string> Wanted=new HashSet<string>{"UID","SUMMARY","DTSTART","DTEND","DUE","URL","STATUS","RRULE","RDATE","RECURRENCE-ID","CATEGORIES"};
    readonly Dictionary<string,FeedZone> zones=new Dictionary<string,FeedZone>(StringComparer.OrdinalIgnoreCase);
    readonly TimeZoneInfo pc;
    int steps;
    CalendarFeed(TimeZoneInfo zone){pc=zone;}

    public static CalendarFeed Read(string text,DateTime today,TimeZoneInfo zone){
        var feed=new CalendarFeed(zone);
        var raws=feed.Parse(text??"");
        feed.Fill(raws,today.Date);
        return feed;
    }

    // Lines with their folds undone: a line that starts with a space or a tab continues the one before.
    static IEnumerable<string> Lines(string text){
        var line=new StringBuilder();
        for(int at=0;at<text.Length;){
            int end=text.IndexOfAny(new[]{'\r','\n'},at);
            if(end<0)end=text.Length;
            bool more=end>at && (text[at]==' ' || text[at]=='\t');
            if(!more){
                if(line.Length>0)yield return line.ToString();
                line.Clear();
            }
            int from=more?at+1:at;
            line.Append(text,from,Math.Min(end-from,MaxLine-line.Length));
            at=end+1;
            if(end<text.Length && text[end]=='\r' && at<text.Length && text[at]=='\n')at++;
        }
        if(line.Length>0)yield return line.ToString();
    }
    // NAME;PARAMETER=value;OTHER="a:b":value. A colon or a semicolon in quotes separates nothing.
    static bool Split(string line,out string name,out Prop prop){
        name=null;prop=new Prop{With=new Dictionary<string,string>()};
        bool quoted=false;int from=0;
        for(int i=0;i<line.Length;i++){
            char c=line[i];
            if(c=='"')quoted=!quoted;
            if(quoted || (c!=':' && c!=';'))continue;
            string part=line.Substring(from,i-from);from=i+1;
            if(name==null)name=part.Trim().ToUpperInvariant();
            else{
                int eq=part.IndexOf('=');
                if(eq>0)prop.With[part.Substring(0,eq).Trim().ToUpperInvariant()]=part.Substring(eq+1).Trim().Trim('"');
            }
            if(c==':'){prop.Value=line.Substring(from);return name.Length>0;}
        }
        return false;
    }
    List<Raw> Parse(string text){
        if(text.Length>MaxText)throw new FeedException("The calendar is too large to read.");
        text=text.TrimStart('\uFEFF',' ','\t','\r','\n');
        if(!text.StartsWith("BEGIN:VCALENDAR",StringComparison.OrdinalIgnoreCase))
            throw new FeedException("The link did not answer with a calendar. Copy it again from your calendar page.");
        var raws=new List<Raw>();
        Raw item=null;
        FeedZone zone=null;
        int inner=0;bool ended=false;   // inner: how deep inside the item, where an alarm has a SUMMARY of its own
        foreach(string line in Lines(text)){
            string name;Prop p;
            if(!Split(line,out name,out p))continue;
            string kind=p.Value.Trim().ToUpperInvariant();
            if(name=="BEGIN"){
                if(item!=null)inner++;
                else if(zone!=null)zone.Begin();
                else if(kind=="VEVENT" || kind=="VTODO")item=new Raw{Todo=kind=="VTODO"};
                else if(kind=="VTIMEZONE")zone=new FeedZone();
            }else if(name=="END"){
                if(item!=null && inner-->0)continue;
                if(item!=null){
                    if(raws.Count==MaxItems)throw new FeedException("The calendar has too many items to read.");
                    raws.Add(item);item=null;inner=0;
                }
                else if(kind=="VTIMEZONE" && zone!=null){
                    if(zone.Id!=null && zone.Usable)zones[zone.Id]=zone;
                    zone=null;
                }
                else if(kind=="VCALENDAR")ended=true;
            }
            else if(zone!=null)zone.Add(name,p.Value);
            else if(item!=null && inner==0){
                if(name=="EXDATE")item.Except.Add(p);
                else if(Wanted.Contains(name) && !item.Props.ContainsKey(name))item.Props[name]=p;
            }
        }
        if(!ended)throw new FeedException("Only part of the calendar arrived.");
        return raws;
    }

    static Stamp ReadStamp(string value,Dictionary<string,string> with){
        value=value.Trim().ToUpperInvariant();
        DateTime at;
        if(DateTime.TryParseExact(value,"yyyyMMdd",CultureInfo.InvariantCulture,DateTimeStyles.None,out at))
            return new Stamp{Wall=at,AllDay=true};
        bool utc=value.EndsWith("Z",StringComparison.Ordinal);
        if(!DateTime.TryParseExact(utc?value.Substring(0,value.Length-1):value,"yyyyMMdd'T'HHmmss",CultureInfo.InvariantCulture,DateTimeStyles.None,out at))return null;
        string zone=null;
        if(!utc && with!=null)with.TryGetValue("TZID",out zone);
        return new Stamp{Wall=at,Utc=utc,Zone=zone};
    }
    static Stamp ReadStamp(Prop p){return p==null?null:ReadStamp(p.Value,p.With);}

    // The PC's time for a time in the feed. Its zone is the feed's own description of it, else
    // the zone Windows knows by that name, else not known: then the time is as written.
    DateTime Local(Stamp s,DateTime wall,out bool unknown){
        unknown=false;
        if(s.AllDay || (!s.Utc && String.IsNullOrEmpty(s.Zone)) || wall.Year<1900 || wall.Year>2200)return wall;
        TimeSpan? offset=TimeSpan.Zero;
        if(!s.Utc)offset=Offset(s.Zone,wall);
        if(offset==null){unknown=true;return wall;}
        return TimeZoneInfo.ConvertTimeFromUtc(DateTime.SpecifyKind(wall-offset.Value,DateTimeKind.Utc),pc);
    }
    DateTime Local(Stamp s){bool unknown;return Local(s,s.Wall,out unknown);}
    readonly Dictionary<string,TimeZoneInfo> known=new Dictionary<string,TimeZoneInfo>();
    TimeSpan? Offset(string id,DateTime wall){
        FeedZone own;
        if(zones.TryGetValue(id,out own))return own.Offset(wall);
        if(id=="UTC" || id=="GMT" || id=="Etc/UTC")return TimeSpan.Zero;
        TimeZoneInfo named;
        if(!known.TryGetValue(id,out named)){
            try{named=TimeZoneInfo.FindSystemTimeZoneById(id);}
            catch(Exception){named=null;}   // not a name this PC has, or a hostile one
            known[id]=named;
        }
        return named==null?(TimeSpan?)null:named.GetUtcOffset(DateTime.SpecifyKind(wall,DateTimeKind.Unspecified));
    }

    // Two zones are up to 26 hours apart, so a time here can have a date two days off in the feed.
    static readonly TimeSpan Apart=TimeSpan.FromDays(2), Longest=TimeSpan.FromDays(3660);
    // When an item ends, or null for a moment, one whole day, or a deadline with a time: that is its start.
    DateTime? Ends(Stamp start,Stamp stop,DateTime wall,DateTime at,TimeSpan span,bool due){
        if(stop==null || stop.AllDay!=start.AllDay || (due && !start.AllDay))return null;
        bool unknown;
        var end=stop.Utc==start.Utc && stop.Zone==start.Zone?Local(start,wall+span,out unknown):at+(Local(stop)-Local(start));
        return end<=(start.AllDay?at.AddDays(1):at)?(DateTime?)null:end;
    }
    void Fill(List<Raw> raws,DateTime today){
        // One date of a repeating item that was moved or cancelled has an item of its own.
        var moved=new HashSet<string>();
        foreach(var r in raws){
            var from=ReadStamp(r.Get("RECURRENCE-ID"));
            if(from!=null)moved.Add(r.Text("UID")+"\n"+Local(from).Ticks);
        }
        Take(raws,moved,today,today.AddDays(Ahead),false);
        var ordered=Items.OrderBy(i=>i.Start.Date).ThenBy(i=>i.AllDay).ThenBy(i=>i.Start).ThenBy(i=>i.Title,StringComparer.OrdinalIgnoreCase).ToList();
        Items.Clear();Items.AddRange(ordered);
        // The next deadline is an extra: a calendar it takes too long in keeps its list and names none,
        // and what is not read that far ahead is no gap in this week.
        int unread=RepeatsUnread;steps=0;
        try{
            var far=Take(raws,moved,today.AddDays(Ahead),today.AddDays(Farthest),true);
            if(far!=null)Items.Add(far);   // after all the others, so it comes into the week or passes like them
        }catch(FeedException){}
        RepeatsUnread=unread;
    }
    // Adds what the days from today to end hold to Items; or with next gives the first deadline
    // that starts in them. Then each one found ends the days that are left to look in.
    DueItem Take(List<Raw> raws,HashSet<string> moved,DateTime today,DateTime end,bool next){
        DueItem far=null;
        var seen=new HashSet<string>();
        foreach(var r in raws){
            string status=r.Text("STATUS").Trim().ToUpperInvariant();
            if(status=="CANCELLED" || status=="COMPLETED")continue;
            var date=r.Get(r.Todo?"DUE":"DTSTART");
            if(date==null && r.Todo)continue;   // a task without a due date
            var start=ReadStamp(date);
            if(start==null){if(!next)DatesUnread++;continue;}
            var stop=r.Todo?null:ReadStamp(r.Get("DTEND"));
            var span=stop==null || stop.AllDay!=start.AllDay || stop.Wall<=start.Wall?TimeSpan.Zero:stop.Wall-start.Wall;
            if(span>Longest)span=Longest;
            var item=r.Item??(r.Item=Describe(r));
            if(next && !item.Due)continue;
            foreach(DateTime wall in Dates(r,start,today-Apart-span,end+Apart)){
                bool unknown;
                var at=Local(start,wall,out unknown);
                DateTime? ends=Ends(start,stop,wall,at,span,item.Due);
                var by=next && start.AllDay?at.AddDays(1):at;   // an all-day deadline lasts its day, so one at a time that day is before it
                if(by>=end || (at<(unknown?today.AddDays(-1):today) && !(ends>today)) || Excepted(r,at) ||
                    (next && at<today) || ((r.Get("RRULE")??r.Get("RDATE"))!=null && moved.Contains(r.Text("UID")+"\n"+at.Ticks)))continue;
                // The same item twice, never two that only look alike.
                if(!seen.Add(r.Text("UID")+"\n"+item.Title+"\n"+item.Course+"\n"+at.Ticks+start.AllDay))continue;
                var one=new DueItem{Title=item.Title,Course=item.Course,Link=item.Link,Due=item.Due,Start=at,End=ends,AllDay=start.AllDay,ZoneUnknown=unknown};
                if(!next){Items.Add(one);continue;}
                far=one;end=by;
            }
        }
        return far;
    }
    bool Excepted(Raw r,DateTime at){
        foreach(var p in r.Except)foreach(string one in p.Value.Split(',')){
            if(++steps>MaxSteps)throw new FeedException("The calendar is too large to read.");
            var s=ReadStamp(one,p.With);
            if(s!=null && (s.AllDay?s.Wall==at.Date:Local(s)==at))return true;
        }
        return false;
    }

    // The dates of an item from one day to another, in its own zone's wall time so that daylight
    // saving moves none of them. Weekly repeats are followed; of any other rule only the first
    // date is known.
    IEnumerable<DateTime> Dates(Raw r,Stamp start,DateTime from,DateTime to){
        string rule=r.Text("RRULE");
        if(rule=="" && r.Get("RDATE")==null)return new[]{start.Wall};
        var weekly=rule=="" || r.Get("RDATE")!=null?null:Weekly(rule,start,from,to);
        if(weekly!=null)return weekly;
        var until=ReadStamp(Regex.Match(rule,@"UNTIL=([0-9TZ]+)",RegexOptions.IgnoreCase).Groups[1].Value,null);
        if(start.Wall<to && (until==null || until.Wall>=from))RepeatsUnread++;
        return FirstFits(rule,start.Wall)?new[]{start.Wall}:new DateTime[0];
    }
    // True when the date an item starts with is one its rule names. "The last weekday of the
    // month" is not worked out here: then no date shows, rather than one that may be wrong.
    static bool FirstFits(string rule,DateTime day){
        string name="SUMOTUWETHFRSA".Substring(2*(int)day.DayOfWeek,2);
        int left=DateTime.DaysInMonth(day.Year,day.Month)-day.Day;
        foreach(string part in rule.Trim().ToUpperInvariant().Split(';')){
            if(!part.StartsWith("BY",StringComparison.Ordinal))continue;
            var fits=part.StartsWith("BYDAY=",StringComparison.Ordinal)?new[]{name,(day.Day-1)/7+1+name,"+"+((day.Day-1)/7+1)+name,"-"+(left/7+1)+name}:
                part.StartsWith("BYMONTHDAY=",StringComparison.Ordinal)?new[]{day.Day.ToString(CultureInfo.InvariantCulture),"-"+(left+1)}:
                part.StartsWith("BYMONTH=",StringComparison.Ordinal)?new[]{day.Month.ToString(CultureInfo.InvariantCulture)}:new string[0];
            if(!part.Substring(part.IndexOf('=')+1).Split(',').Any(v=>fits.Contains(v)))return false;
        }
        return true;
    }
    static readonly string[] DayNames={"SU","MO","TU","WE","TH","FR","SA"};
    List<DateTime> Weekly(string rule,Stamp start,DateTime from,DateTime to){
        int every=1,count=0,weekStart=1;Stamp until=null;
        var days=new HashSet<int>();
        bool weekly=false;
        foreach(string part in rule.Trim().ToUpperInvariant().Split(';')){
            if(part=="")continue;
            var pair=part.Split(new[]{'='},2);
            string value=pair.Length==2?pair[1]:"";
            switch(pair[0]){
                case "FREQ":weekly=value=="WEEKLY";break;
                case "INTERVAL":if(!Int32.TryParse(value,NumberStyles.None,CultureInfo.InvariantCulture,out every) || every<1 || every>520)return null;break;
                case "COUNT":if(!Int32.TryParse(value,NumberStyles.None,CultureInfo.InvariantCulture,out count) || count<1)return null;break;
                case "UNTIL":until=ReadStamp(value,null);if(until==null)return null;break;
                case "WKST":weekStart=Array.IndexOf(DayNames,value);if(weekStart<0)return null;break;
                case "BYDAY":foreach(string d in value.Split(',')){int n=Array.IndexOf(DayNames,d);if(n<0)return null;days.Add(n);}break;
                default:return null;
            }
        }
        var first=start.Wall.Date;
        int own=(int)first.DayOfWeek;
        if(days.Count==0)days.Add(own);
        if(!weekly || !days.Contains(own) || first.Year<1900 || first.Year>2200)return null;
        var found=new List<DateTime>();
        var week=first.AddDays(-((own-weekStart+7)%7));
        // Without a count nothing before the first day asked for needs counting.
        if(count==0 && week<from)week=week.AddDays((int)((from-week).TotalDays/7/every)*7*every);
        for(int n=0;week<=to;week=week.AddDays(7*every))
            for(int i=0;i<7;i++){
                if(++steps>MaxSteps)throw new FeedException("The calendar is too large to read.");
                var day=week.AddDays(i);
                if(day<first || !days.Contains((int)day.DayOfWeek))continue;
                var wall=day+start.Wall.TimeOfDay;
                if(until!=null && After(start,wall,until))return found;
                if(count>0 && ++n>count)return found;
                if(wall>=from.Date)found.Add(wall);
            }
        return found;
    }
    bool After(Stamp start,DateTime wall,Stamp until){
        if(start.AllDay || until.AllDay)return wall.Date>until.Wall.Date;
        if(!until.Utc)return wall>until.Wall;
        bool unknown;
        return Local(start,wall,out unknown)>Local(until);
    }

    // ---- what an item is called
    static readonly Regex InBrackets=new Regex(@"\A(.*?)\s*\[([^\[\]]{1,80})\]\z",RegexOptions.Singleline);
    // A deadline: Canvas says "assignment" in the UID and in the address, others in the title
    // ("Essay is due", "Due: essay"), Moodle with "Quiz 1 closes" and the course as its category,
    // Blackboard in the UID. "Lecture: Due process" is none.
    static readonly Regex Assignment=new Regex(@"\Aevent-(?:sub-)?assignment-|GradableItem",RegexOptions.IgnoreCase);
    static readonly Regex AssignmentPage=new Regex(@"#assignment_\d|/courses/\d+/assignments/\d");
    static readonly Regex SaysDue=new Regex(@"\Adue:|\bdue\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static readonly Regex Closes=new Regex(@"\bcloses\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    static DueItem Describe(Raw r){
        string title=Clean(r.Text("SUMMARY")), course="";
        var m=InBrackets.Match(title);   // Canvas: "Problem set 4 [BIO 101]"
        if(m.Success){title=m.Groups[1].Value.Trim();course=m.Groups[2].Value.Trim();}
        else course=Clean(r.Text("CATEGORIES"));   // Moodle
        if(title=="")title="Untitled";
        string link=WebLink(r.Text("URL"));
        bool due=r.Todo || Assignment.IsMatch(r.Text("UID")) || AssignmentPage.IsMatch(link??"") || SaysDue.IsMatch(title) ||
            (Closes.IsMatch(title) && r.Text("CATEGORIES").Trim()!="");
        return new DueItem{Title=Short(title,200),Course=Short(course,60),Link=link,Due=due};
    }
    // Escapes undone, on one line, and without the marks that turn the reading direction.
    static string Clean(string text){
        var b=new StringBuilder();
        for(int i=0;i<text.Length && b.Length<1000;i++){
            char c=text[i];
            if(c=='\\' && i+1<text.Length){c=text[++i];if(c=='n' || c=='N')c=' ';}
            if(Char.IsWhiteSpace(c) || Char.IsControl(c)){if(b.Length>0 && b[b.Length-1]!=' ')b.Append(' ');}
            else if(!((c>='\u202A' && c<='\u202E') || (c>='\u2066' && c<='\u2069') || c=='\u200E' || c=='\u200F'))b.Append(c);
        }
        return b.ToString().Trim();
    }
    static string Short(string text,int most){
        if(text.Length<=most)return text;
        int cut=Char.IsHighSurrogate(text[most-2])?most-2:most-1;
        return text.Substring(0,cut).TrimEnd()+"\u2026";
    }
    // Only a web address is ever opened, and none that carries a name and password.
    public static string WebLink(string text){
        Uri at;
        text=(text??"").Trim();
        if(text.Length==0 || text.Length>2000 || !Uri.TryCreate(text,UriKind.Absolute,out at) ||
            (at.Scheme!="https" && at.Scheme!="http") || at.UserInfo!="" || at.Host=="")return null;
        return at.AbsoluteUri;
    }
}
