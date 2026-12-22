using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Text;

// Scripted cases for the calendar reader (pc/features/CalendarFeed.cs). C# 5, like the app.
// Every feed is made up, in the shape Canvas, Google Calendar and Moodle write.
// Prints one line per failure, and "due: N checks passed" when all pass.
static class Program {
    static int checks, failures;
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }
    static void Same(string got,string want,string what){Expect(got==want,what+": got \""+got+"\", want \""+want+"\"");}

    // The PC is in New York: five hours behind, four from the second Sunday of March on.
    static readonly TimeZoneInfo Pc=TimeZoneInfo.CreateCustomTimeZone("PC",TimeSpan.FromHours(-5),"PC","PC","PC",new[]{
        TimeZoneInfo.AdjustmentRule.CreateAdjustmentRule(DateTime.MinValue.Date,DateTime.MaxValue.Date,TimeSpan.FromHours(1),
            TimeZoneInfo.TransitionTime.CreateFloatingDateRule(new DateTime(1,1,1,2,0,0),3,2,DayOfWeek.Sunday),
            TimeZoneInfo.TransitionTime.CreateFloatingDateRule(new DateTime(1,1,1,2,0,0),11,1,DayOfWeek.Sunday))});
    static readonly DateTime Now=new DateTime(2027,1,12,9,0,0);   // a Tuesday

    static string Cal(params string[] lines){return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"+String.Join("\r\n",lines)+"\r\nEND:VCALENDAR\r\n";}
    static string Event(params string[] lines){return "BEGIN:VEVENT\r\n"+String.Join("\r\n",lines)+"\r\nEND:VEVENT";}
    static CalendarFeed Read(DateTime now,params string[] items){return CalendarFeed.Read(Cal(items),now,Pc);}
    static string List(CalendarFeed f,DateTime now){return String.Join(" | ",f.Week(now).Select(i=>i.When(now)+" "+i.Title));}
    static string Why(string text){
        try{CalendarFeed.Read(text,Now,Pc);return "";}catch(FeedException e){return e.Message;}
    }

    static void Canvas(){
        var f=Read(Now,
            Event("DTEND:20270113T200000Z","DTSTAMP:20270110T000000Z","DTSTART:20270113T200000Z","CLASS:PUBLIC","DESCRIPTION:Read pages 10\\, 11\\nand write","SEQUENCE:0",
                "SUMMARY:Problem set 4 [BIO 101]","UID:event-assignment-1","URL:https://canvas.example.edu/calendar?include_contexts=course_1&month=01&ye"," ar=2027#assignment_1"),
            // Due at 11:59 pm: Canvas sends the day alone.
            Event("DTSTART;VALUE=DATE;VALUE=DATE:20270112","SUMMARY:Reading response\\; week 1\\"," , part 2 [ENG 210]","UID:event-assignment-2"),
            Event("DTSTART;VALUE=DATE:20270114","SUMMARY:Lab report [BIO 101]","UID:event-assignment-override-3"),
            Event("DTSTART:20270115T150000Z","SUMMARY:Office hours [BIO 101]","UID:event-calendar-event-4"),
            Event("DTSTART:20270112T130000Z","SUMMARY:Quiz 1 [BIO 101]","UID:event-assignment-5"),
            Event("DTSTART:20270119T150000Z","SUMMARY:Next week [BIO 101]","UID:event-assignment-6"),
            Event("DTSTART:20270111T150000Z","SUMMARY:Yesterday [BIO 101]","UID:event-assignment-7"),
            // Tomorrow in UTC, still tonight here.
            Event("DTSTART:20270113T040000Z","SUMMARY:Essay [ENG 210]","UID:event-assignment-8"));
        Same(List(f,Now),"Was due today at 08:00 Quiz 1 | Due today at 23:00 Essay | Due today Reading response; week 1, part 2 | "+
            "Due tomorrow at 15:00 Problem set 4 | Due Thursday Lab report | Event Friday at 10:00 Office hours","a Canvas week");
        var one=f.Items.Single(i=>i.Title=="Problem set 4");
        Expect(one.Course=="BIO 101" && one.Link=="https://canvas.example.edu/calendar?include_contexts=course_1&month=01&year=2027#assignment_1","course and folded address: "+one.Course+" "+one.Link);
        Expect(f.Gaps()=="","nothing left out: "+f.Gaps());
        // The same list a day later, without a new read.
        var later=Now.AddDays(1);
        Expect(List(f,later).StartsWith("Due today at 15:00 Problem set 4 | Due tomorrow Lab report") && List(f,later).EndsWith("Due Tuesday at 10:00 Next week"),"a day later: "+List(f,later));
        // An all-day item is due until its day ends.
        Expect(!f.Items.Single(i=>i.Title.StartsWith("Reading")).Passed(Now.Date.AddHours(23.9)) && f.Items.Single(i=>i.Title.StartsWith("Reading")).Passed(later),"an all-day item lasts its day");
    }

    static void Others(){
        var f=Read(Now,
            "BEGIN:VTODO\r\nDUE;VALUE=DATE:20270113\r\nDTSTART:20270101T000000Z\r\nSUMMARY:Pay rent\r\nEND:VTODO",
            "BEGIN:VTODO\r\nSUMMARY:No date\r\nEND:VTODO",
            "BEGIN:VTODO\r\nDUE:20270113T170000Z\r\nSTATUS:COMPLETED\r\nSUMMARY:Done\r\nEND:VTODO",
            Event("DTSTART:20270114T170000Z","STATUS:CANCELLED","SUMMARY:Cancelled","UID:event-assignment-9"),
            Event("DTSTART;TZID=\"UTC\":20270114T170000","SUMMARY:Seminar","BEGIN:VALARM","SUMMARY:Alarm","DTSTART:20270101T000000Z","END:VALARM","LOCATION:Hall"),
            Event("DTSTART;TZID=Nowhere/Known:20270115T090000","SUMMARY:Far away"),
            Event("DTSTART:20270116T090000","SUMMARY:Floating"),
            Event("DTSTART:20270117T170000Z","SUMMARY:Essay is due","CATEGORIES:HIST 5"),
            Event("DTSTART;VALUE=DATE:20270118","UID:x@example.com"),
            Event("DTSTART:20270118T200000Z","SUMMARY:  [CHEM 1]","UID:event-assignment-10"),
            Event("DTSTART:soon","SUMMARY:Bad date"),
            Event("SUMMARY:No date at all"));
        Same(List(f,Now),"Due tomorrow Pay rent | Event Thursday at 12:00 Seminar | Event Friday at 09:00 (time zone not known) Far away | Event Saturday at 09:00 Floating | "+
            "Due Sunday at 12:00 Essay is due | Due Monday at 15:00 Untitled | Event Monday, all day Untitled","tasks, zones, no title, cancelled and done");
        Expect(f.Items.Single(i=>i.Title=="Essay is due").Course=="HIST 5" && f.Items.Any(i=>i.Course=="CHEM 1"),"a course from the category, and with no title");
        Same(f.Gaps(),"2 items are left out because the date could not be read.","an unreadable date is said");
        // Feeds with bare line feeds, tabs for folds, a mark at the start, and small letters.
        var bare=CalendarFeed.Read("\uFEFF"+Cal(Event("dtstart:20270113T200000Z","summary:Prob","\tlem","uid:event-assignment-1")).Replace("\r\n","\n"),Now,Pc);
        Same(List(bare,Now),"Due tomorrow at 15:00 Problem","bare line feeds");
    }

    static void Kinds(){
        // Only what the feed calls an assignment, or a title that says so, is due.
        foreach(string line in new[]{"UID:event-assignment-1","UID:event-assignment-override-1","UID:event-sub-assignment-1","URL:https://canvas.example.edu/calendar?month=01#assignment_1",
            "URL:https://canvas.example.edu/courses/1/assignments/2","SUMMARY:Essay due","SUMMARY:DUE: essay","SUMMARY:Essay is due [ENG 210]",
            "SUMMARY:Quiz 1 closes\r\nCATEGORIES:HIST 5","UID:_blackboard.platform.gradebook2.GradableItem-_123_1"})
            Expect(Read(Now,Event("DTSTART:20270113T200000Z",line)).Items.Single().Due,"due: "+line);
        foreach(string line in new[]{"SUMMARY:Lecture: Due process","SUMMARY:No class due to weather","SUMMARY:Due process","SUMMARY:Residue","SUMMARY:Registration closes",
            "UID:event-calendar-event-1","URL:https://canvas.example.edu/calendar?month=01#calendar_event_1"}){
            var one=Read(Now,Event("DTSTART:20270113T200000Z",line)).Items.Single();
            Expect(!one.Due && one.When(Now)=="Event tomorrow at 15:00","an event: "+line+", "+one.When(Now));
        }
        // The essay is due at 23:59 somewhere, and that may still be to come the day after.
        foreach(var hour in new[]{10,30}){
            var late=CalendarFeed.Read(Cal(Event("DTSTART;TZID=Nowhere/Known:20270111T235900","SUMMARY:Essay","UID:event-assignment-1")),new DateTime(2027,1,11).AddHours(hour),Pc);
            Expect(late.Week(new DateTime(2027,1,11).AddHours(hour)).Count==1,"an item in an unknown zone went early, at hour "+hour);
        }
        var gone=CalendarFeed.Read(Cal(Event("DTSTART;TZID=Nowhere/Known:20270111T235900","SUMMARY:Essay","UID:event-assignment-1")),new DateTime(2027,1,13,1,0,0),Pc);
        Expect(gone.Week(new DateTime(2027,1,13,1,0,0)).Count==0,"an item in an unknown zone stays for ever");
        // Two that look alike are two. The same one twice is one.
        string twin="DTSTART:20270113T200000Z\r\nSUMMARY:Quiz [BIO 101]\r\nUID:event-assignment-";
        Expect(Read(Now,Event(twin+"1"),Event(twin+"2"),Event(twin+"1")).Items.Count==2,"the same title, course and time");
    }

    static void Lasting(){
        // An all-day end is the day after the last.
        var f=Read(Now,Event("DTSTART;VALUE=DATE:20270111","DTEND;VALUE=DATE:20270113","SUMMARY:Exam","UID:event-assignment-1"),
            Event("DTSTART;VALUE=DATE:20270110","DTEND;VALUE=DATE:20270112","SUMMARY:Over"),
            Event("DTSTART;VALUE=DATE:20261201","DTEND;VALUE=DATE:20270301","SUMMARY:Term"),
            Event("DTSTART;VALUE=DATE:20270114","DTEND;VALUE=DATE:20270115","SUMMARY:One day"),
            Event("DTSTART;VALUE=DATE:20270114","DTEND;VALUE=DATE:20270116","SUMMARY:Two days"),
            Event("DTSTART:20270112T030000Z","DTEND:20270112T150000Z","SUMMARY:Night shift"),
            Event("DTSTART:20270112T130000Z","DTEND:20270112T133000Z","SUMMARY:Breakfast"),
            Event("DTSTART:20270112T230000Z","DTEND:20270112T220000Z","SUMMARY:Backwards"),
            Event("DTSTART:20270113T043000Z","DTEND:20270113T050000Z","SUMMARY:Essay due"));
        Same(List(f,Now),"Event now until February 28 Term | Event now until 10:00 Night shift | Due today, the last day Exam | Event today at 08:00 Breakfast | "+
            "Event today at 18:00 Backwards | Due today at 23:30 Essay due | Event Thursday, all day One day | Event Thursday, until Friday Two days","what began earlier and still runs");
        Expect(f.Items.Single(i=>i.Title=="Breakfast").Passed(Now) && !f.Items.Single(i=>i.Title=="Exam").Passed(Now) && f.Items.Single(i=>i.Title=="Exam").Passed(Now.AddDays(1)),"it passes when it ends");
        Expect(!f.Week(Now.AddDays(1)).Any(i=>i.Title=="Exam" || i.Title=="Night shift"),"and is gone the day after");
    }

    static void Repeats(){
        // Repeating items are not followed: the first date shows when it is one, and the list says so.
        const string note="1 item repeats. Repeating items are not followed: only the first date can show.", row="SUMMARY:Lecture";
        foreach(string rule in new[]{"FREQ=WEEKLY","FREQ=WEEKLY;BYDAY=MO,WE","FREQ=MONTHLY;BYDAY=2WE","FREQ=MONTHLY;BYDAY=-3WE","FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=13","FREQ=WEEKLY;UNTIL=20270301T000000Z"}){
            var f=Read(Now,Event("DTSTART:20270113T150000Z","RRULE:"+rule,row,"UID:a"));
            Same(List(f,Now)+" "+f.Gaps(),"Event tomorrow at 10:00 Lecture "+note,rule);
        }
        foreach(string rule in new[]{"FREQ=WEEKLY;BYDAY=MO","FREQ=MONTHLY;BYDAY=1WE","FREQ=MONTHLY;BYMONTHDAY=1","FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1"}){
            var f=Read(Now,Event("DTSTART:20270113T150000Z","RRULE:"+rule,row,"UID:a"));
            Same(List(f,Now)+f.Gaps(),note,"the first date is not one of the rule's: "+rule);
        }
        // Taken out, or moved.
        var g=Read(Now,Event("DTSTART:20270113T150000Z","RRULE:FREQ=WEEKLY","EXDATE:20270113T150000Z",row,"UID:a"),
            Event("DTSTART:20270114T150000Z","RRULE:FREQ=WEEKLY",row,"UID:b"),Event("DTSTART:20270114T180000Z","RECURRENCE-ID:20270114T150000Z","SUMMARY:Moved","UID:b"));
        Same(List(g,Now)+" "+g.Gaps(),"Event Thursday at 13:00 Moved 2 items repeat. Repeating items are not followed: only the first date can show.","taken out and moved");
        // Begun long ago: only the note. Ended, or not begun: nothing.
        g=Read(Now,Event("DTSTART:20260113T150000Z","RRULE:FREQ=WEEKLY",row));
        Same(List(g,Now)+g.Gaps(),note,"a lecture since last year");
        g=Read(Now,Event("DTSTART:20260113T150000Z","RRULE:FREQ=DAILY;UNTIL=20260601T000000Z",row),Event("DTSTART:20270601T150000Z","RRULE:FREQ=MONTHLY",row));
        Same(List(g,Now)+g.Gaps(),"","rules that ended or have not begun");
        var march=new DateTime(2027,3,9,8,0,0);
        var utc=Read(march,Event("DTSTART:20270313T170000Z","SUMMARY:Before"),Event("DTSTART:20270315T170000Z","SUMMARY:After"));
        Same(List(utc,march),"Event Saturday at 12:00 Before | Event Monday at 13:00 After","daylight saving on the PC");
    }

    static void Hostile(){
        const string not="The link did not answer with a calendar. Copy it again from your calendar page.";
        foreach(string page in new[]{null,"","<!DOCTYPE html><title>Log in</title>","{\"error\":1}","END:VCALENDAR"})Same(Why(page),not,"not a calendar");
        Same(Why("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20270113T200000Z\r\nSUMMARY:Cut o"),"Only part of the calendar arrived.","a feed cut short");
        Same(Why("BEGIN:VCALENDAR"+new string(' ',9000001)),"The calendar is too large to read.","too long");
        // Endings without beginnings, no colon, a quote that never ends, a zone that is nonsense.
        var f=Read(Now,"END:VEVENT","END:VALARM","NOTHING","X;Y=\"open:1","BEGIN:VTIMEZONE\r\nTZID:Odd\r\nBEGIN:STANDARD\r\nDTSTART:99999999T999999\r\nTZOFFSETTO:+9999\r\nRRULE:FREQ=YEARLY;BYDAY=5SU;BYMONTH=13\r\nEND:STANDARD\r\nEND:VTIMEZONE",
            Event("DTSTART;TZID=Odd:20270113T090000","SUMMARY:Odd zone"),Event("DTSTART:00010101T000000Z","SUMMARY:Old"),Event("DTSTART:99991231T235959Z","RRULE:FREQ=WEEKLY","SUMMARY:Late"),
            Event("DTSTART:00010102T000000Z","RRULE:FREQ=WEEKLY;COUNT=2000000000","SUMMARY:Ancient"));
        Same(List(f,Now),"Event tomorrow at 09:00 (time zone not known) Odd zone","nonsense is left alone");
        f=Read(Now,Event("DTSTART:20270113T200000Z","SUMMARY:\u202Eevil\u202C\\nsecond\u0007 line "+new string('x',5000),"URL:file:///C:/Windows/System32/calc.exe"));
        Expect(f.Items[0].Title.StartsWith("evil second line x") && f.Items[0].Title.Length<=200 && f.Items[0].Link==null,"a title is one short plain line, and a file is no link: "+f.Items[0].Title);
        foreach(string bad in new[]{"javascript:alert(1)","ms-settings:","\\\\server\\share","https://me:secret@example.com/","//example.com","https:///x",""," "})Expect(CalendarFeed.WebLink(bad)==null,"never opened: "+bad);
        Same(CalendarFeed.WebLink("http://example.com/a b"),"http://example.com/a%20b","a web address");
        // Large feeds end, one way or the other, in little time.
        var clock=Stopwatch.StartNew();
        var many=new StringBuilder();
        for(int i=0;i<1000;i++)many.Append(Event("DTSTART:20270113T200000Z","SUMMARY:Item "+i,"DESCRIPTION:"+new string('d',2000),"UID:event-assignment-"+i)).Append("\r\n");
        Expect(Read(Now,many.ToString()).Items.Count==1000,"a thousand items");
        many.Clear();
        for(int i=0;i<20001;i++)many.Append(Event("SUMMARY:a")).Append("\r\n");
        Same(Why(Cal(many.ToString())),"The calendar has too many items to read.","too many");
        Expect(Why(Cal("SUMMARY:"+String.Concat(Enumerable.Repeat("\r\n x",1000000))))=="","a million folds");
        Expect(clock.Elapsed<TimeSpan.FromSeconds(20),"in little time: "+clock.Elapsed);
        // Any cut and any one wrong character is an answer, never another kind of failure.
        string whole=Cal(Event("DTSTART;TZID=UTC:20270112T090000","DTEND;TZID=UTC:20270112T100000","RRULE:FREQ=WEEKLY;UNTIL=20270201T000000Z;BYDAY=TU,TH","EXDATE:20270112T170000Z","SUMMARY:A\\, b [C 1]","URL:https://example.com/"));
        var odd=new[]{':',';','=','\\','\r','\n','"','9','-','\0','Z'};
        for(int i=0;i<whole.Length;i++){
            Why(whole.Substring(0,i));
            foreach(char c in odd)Why(whole.Substring(0,i)+c+whole.Substring(i+1));
        }
        checks++;
    }

    static void Link(){
        const string secret="user_Zq81", link="https://canvas.example.edu/feeds/calendars/"+secret+".ics";
        foreach(string pasted in new[]{link," "+link+"\r\n","\u201C"+link+"\u201D","webcal"+link.Substring(5)})Same(DueLinkRules.Clean(pasted),link,"what was copied");
        Expect(DueLinkRules.Problem(link)==null && DueLinkRules.Problem("")==null && DueLinkRules.Problem(DueLinkRules.Clean(null))==null,"a link, and none");
        Same(DueLinkRules.Site(link),"canvas.example.edu","the site");
        Expect(DueLinkRules.Site("")=="" && DueLinkRules.Site(null)=="","no site");
        Expect(DueLinkRules.Problem("http"+link.Substring(5)).StartsWith("This link is not secure"),"http");
        foreach(string bad in new[]{secret,link.Substring(8),"file:///C:/"+secret,"https://me:"+secret+"@example.com/","https://","https://a.example.edu/ "+secret,link+"\u200B",link+new string('x',DueLinkRules.Longest)})
            Expect((DueLinkRules.Problem(bad)??"").StartsWith("This is not a calendar link") && !DueLinkRules.Problem(bad).Contains(secret),"not a link: "+bad.Substring(0,Math.Min(40,bad.Length)));
    }


    static int Main(){
        CultureInfo.CurrentCulture=CultureInfo.InvariantCulture;
        Canvas();Others();Kinds();Lasting();Repeats();Hostile();Link();
        if(failures>0)return 1;
        Console.WriteLine("due: "+checks+" checks passed");
        return 0;
    }
}
