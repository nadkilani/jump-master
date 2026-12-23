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
    const string Zone="BEGIN:VTIMEZONE\r\nTZID:Campus time\r\nBEGIN:DAYLIGHT\r\nTZOFFSETFROM:-0800\r\nTZOFFSETTO:-0700\r\nDTSTART:19700308T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\r\nEND:DAYLIGHT\r\n"+
        "BEGIN:STANDARD\r\nTZOFFSETFROM:-0700\r\nTZOFFSETTO:-0800\r\nDTSTART:19701101T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\r\nEND:STANDARD\r\nEND:VTIMEZONE";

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
        Same(f.Line(Now),"4 due this week. Next: Essay, today at 23:00","the home line leaves out what has passed");
        Expect(f.Gaps()=="","nothing left out: "+f.Gaps());
        // The same list a day later, without a new read.
        var later=Now.AddDays(1);
        Expect(List(f,later).StartsWith("Due today at 15:00 Problem set 4 | Due tomorrow Lab report") && List(f,later).EndsWith("Due Tuesday at 10:00 Next week"),"a day later: "+List(f,later));
        // An all-day item is due until its day ends.
        Expect(!f.Items.Single(i=>i.Title.StartsWith("Reading")).Passed(Now.Date.AddHours(23.9)) && f.Items.Single(i=>i.Title.StartsWith("Reading")).Passed(later),"an all-day item lasts its day");
        string hours=Event("DTSTART:20270115T150000Z","SUMMARY:Office hours"), lost=Event("DTSTART:soon","SUMMARY:Exam");
        Same(Read(Now).Line(Now),"Nothing due this week","an empty week");
        Same(Read(Now,hours).Line(Now),"Nothing marked due this week. Next: Office hours, Friday at 10:00","only events");
        // The line never sounds complete when something is missing from it.
        Same(Read(Now,lost).Line(Now),"Some items could not be read. Nothing else is due this week","an empty week with a gap");
        Same(Read(Now,lost,hours).Line(Now),"Some items could not be read. Nothing else is marked due this week. Next: Office hours, Friday at 10:00","events with a gap");
        Same(Read(Now,lost,Event("DTSTART:20270113T200000Z","SUMMARY:Essay due")).Line(Now),"At least 1 due this week (some items could not be read). Next: Essay due, tomorrow at 15:00","one due with a gap");
    }

    // With nothing due in the seven days, the first deadline after them is named.
    static void Next(){
        string hours=Event("DTSTART:20270115T150000Z","SUMMARY:Office hours"), far=Event("DTSTART:20270302T150000Z","SUMMARY:Essay due"), lecture=Event("DTSTART:20270120T150000Z","SUMMARY:Lecture");
        string set=Event("DTSTART;VALUE=DATE:20270119","SUMMARY:Problem set 1 [BIO 101]","UID:event-assignment-1");
        Action<string,string,CalendarFeed> says=(line,listed,f)=>{Same(f.Line(Now),line,"the home line");Same(f.NextDue(Now),listed,"the list");};
        says("Nothing due this week. Next: Problem set 1, Tuesday, January 19","Next due: Problem set 1, Tuesday, January 19",Read(Now,far,lecture,set));
        says("Nothing due this week. Next: Essay due, Tuesday, March 02 at 10:00","Next due: Essay due, Tuesday, March 02 at 10:00",Read(Now,lecture,far));
        says("Nothing marked due this week. Next: Essay due, Tuesday, March 02 at 10:00","Next due: Essay due, Tuesday, March 02 at 10:00",Read(Now,hours,far));
        says("1 due this week. Next: Quiz due, today at 10:00","",Read(Now,far,Event("DTSTART:20270112T150000Z","SUMMARY:Quiz due")));
        says("Nothing due this week. Next: Problem set 1, Tuesday, January 19","Next due: Problem set 1, Tuesday, January 19",Read(Now,set,Event("DTSTART:20270112T130000Z","SUMMARY:Quiz due")));
        says("Nothing due this week","",Read(Now,lecture,Event("DTSTART:20280112T150000Z","SUMMARY:Next year due"),Event("DTSTART:20270302T150000Z","STATUS:CANCELLED","SUMMARY:Off due")));
        foreach(var pair in new[]{new[]{set,"DTSTART:20270119T150000Z"},new[]{"","DTSTART:20270302T150000Z"}})
            Expect(Read(Now,pair[0]==""?Event("DTSTART;VALUE=DATE:20270302","SUMMARY:Whole day due"):pair[0],Event(pair[1],"SUMMARY:Morning due")).NextDue(Now).StartsWith("Next due: Morning due, "),"a time comes before the whole day it is in: "+pair[1]);
        // Six days later, without a new read, it is still a week ahead or this week's.
        Same(Read(Now,far,set).Line(Now.AddDays(6)),"1 due this week. Next: Problem set 1, tomorrow","it comes into the week");
        Same(Read(Now,far).Line(Now.AddDays(6)),"Nothing due this week. Next: Essay due, Tuesday, March 02 at 10:00","it stays the next one");
        // Weeks later, still without a new read: it is due in its week, and gone when it has passed.
        Same(Read(Now,far).Line(new DateTime(2027,3,1,9,0,0)),"1 due this week. Next: Essay due, tomorrow at 10:00","an old list, the day before");
        Same(Read(Now,far).NextDue(new DateTime(2027,3,1,9,0,0)),"","an old list, nothing after the week");
        Same(Read(Now,far).Line(new DateTime(2027,3,3,9,0,0)),"Nothing due this week","an old list, the day after");
        // The first date of a repeat that is not taken out, and one that is read only to its first date.
        string weekly=Event("DTSTART:20270201T150000Z","RRULE:FREQ=WEEKLY","EXDATE:20270201T150000Z","SUMMARY:Log due");
        says("Nothing due this week. Next: Log due, Monday, February 08 at 10:00","Next due: Log due, Monday, February 08 at 10:00",Read(Now,weekly,far));
        var month=Read(Now,Event("DTSTART:20270601T140000Z","RRULE:FREQ=MONTHLY","SUMMARY:Rent due"));
        Same(month.Line(Now)+month.Gaps(),"Nothing due this week. Next: Rent due, Tuesday, June 01 at 10:00","a rule that begins later is no gap");
        // A year of weekly repeats stays quick, and too much of it leaves out only the next deadline.
        var clock=Stopwatch.StartNew();
        var many=new StringBuilder();
        for(int i=0;i<19000;i++)many.Append(Event("DTSTART:20270601T150000Z","RRULE:FREQ=WEEKLY;INTERVAL="+(1+i%4),"SUMMARY:Log "+i+" due")).Append("\r\n");
        Same(Read(Now,many.ToString()).Line(Now),"Nothing due this week. Next: Log 0 due, Tuesday, June 01 at 11:00","a year of repeats");
        many.Clear();
        string off="EXDATE:"+String.Join(",",Enumerable.Range(0,53).Select(w=>new DateTime(2027,2,1).AddDays(7*w).ToString("yyyyMMdd'T'150000'Z'")));
        for(int i=0;i<2000;i++)many.Append(Event("DTSTART:20270201T150000Z","RRULE:FREQ=WEEKLY",off,"SUMMARY:Log due")).Append("\r\n");
        many.Append(far);
        Same(Read(Now,many.ToString()).Line(Now),"Nothing due this week","too much to look through");
        Expect(clock.Elapsed<TimeSpan.FromSeconds(10),"the next deadline in little time: "+clock.Elapsed);
    }

    static void Others(){
        var f=Read(Now,Zone,
            "BEGIN:VTODO\r\nDUE;VALUE=DATE:20270113\r\nDTSTART:20270101T000000Z\r\nSUMMARY:Pay rent\r\nEND:VTODO",
            "BEGIN:VTODO\r\nSUMMARY:No date\r\nEND:VTODO",
            "BEGIN:VTODO\r\nDUE:20270113T170000Z\r\nSTATUS:COMPLETED\r\nSUMMARY:Done\r\nEND:VTODO",
            Event("DTSTART:20270114T170000Z","STATUS:CANCELLED","SUMMARY:Cancelled","UID:event-assignment-9"),
            Event("DTSTART;TZID=\"Campus time\":20270114T090000","SUMMARY:Seminar","BEGIN:VALARM","SUMMARY:Alarm","DTSTART:20270101T000000Z","END:VALARM","LOCATION:Hall"),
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
        // Tuesday and Thursday, five times: the 7th is one, so the 21st is the last.
        string row="SUMMARY:Lecture";
        var f=Read(Now,Event("DTSTART:20270107T150000Z","RRULE:FREQ=WEEKLY;COUNT=5;BYDAY=TU,TH",row,"UID:a"));
        Same(List(f,Now),"Event today at 10:00 Lecture | Event Thursday at 10:00 Lecture","a count");
        Expect(f.Items.Count==4 && f.Items.Last().Start.Day==21,"the count ends it: "+f.Items.Count);
        f=Read(Now,Event("DTSTART:20270105T150000Z","RRULE:FREQ=WEEKLY;UNTIL=20270112T150000Z",row));
        Expect(f.Items.Count==1 && f.Items[0].Start.Day==12,"UNTIL includes its own time");
        f=Read(Now,Event("DTSTART:20270105T150000Z","RRULE:FREQ=WEEKLY;UNTIL=20270112T145959Z",row));
        Expect(f.Items.Count==0 && f.Gaps()=="","UNTIL a second before");
        f=Read(Now,Event("DTSTART;VALUE=DATE:20270105","RRULE:FREQ=WEEKLY;UNTIL=20270112",row));
        Same(List(f,Now),"Event today, all day Lecture","all day until a day");
        // Every other week, from years ago: week 2 of the pair is not this one.
        f=Read(Now,Event("DTSTART:20200107T150000Z","RRULE:FREQ=WEEKLY;INTERVAL=2;WKST=SU",row));
        Expect(f.Items.Count==1 && f.Items[0].Start.Day==((new DateTime(2027,1,12)-new DateTime(2020,1,7)).Days%14==0?12:19),"every other week: "+List(f,Now));
        // Daylight saving: the lecture stays at 9:00 on campus and at 12:00 here.
        var march=new DateTime(2027,3,9,8,0,0);
        f=Read(march,Zone,Event("DTSTART;TZID=Campus time:20270302T090000","RRULE:FREQ=WEEKLY;COUNT=9",row));
        Expect(f.Items.Count==2 && f.Items.All(i=>i.Start.TimeOfDay==TimeSpan.FromHours(12)),"daylight saving in the feed's zone: "+String.Join(", ",f.Items.Select(i=>i.Start.ToString("o"))));
        var utc=Read(march,Event("DTSTART:20270313T170000Z","SUMMARY:Before"),Event("DTSTART:20270315T170000Z","SUMMARY:After"));
        Same(List(utc,march),"Event Saturday at 12:00 Before | Event Monday at 13:00 After","daylight saving on the PC");
        // A date taken out, one moved and one cancelled.
        f=Read(Now,Event("DTSTART:20270105T150000Z","RRULE:FREQ=WEEKLY;BYDAY=TU,WE,TH,FR","EXDATE:20270113T150000Z,20270101T150000Z","EXDATE;VALUE=DATE:20270119",row,"UID:b"),
            Event("DTSTART:20270114T180000Z","RECURRENCE-ID:20270114T150000Z","SUMMARY:Moved","UID:b"),
            Event("DTSTART:20270115T150000Z","RECURRENCE-ID:20270115T150000Z","STATUS:CANCELLED","SUMMARY:Off","UID:b"));
        Same(List(f,Now),"Event today at 10:00 Lecture | Event Thursday at 13:00 Moved","moved and cancelled dates");
        Expect(f.Items.Count(i=>i.Start.Day==19)==0,"a day taken out");
        // Any other rule: the first date only, and it is said when a later one could be missing.
        f=Read(Now,Event("DTSTART:20270113T150000Z","RRULE:FREQ=DAILY",row));
        Same(List(f,Now)+" "+f.Gaps(),"Event tomorrow at 10:00 Lecture 1 item repeats in a way Jump Master does not read, so only the first date can show.","a daily rule");
        f=Read(Now,Event("DTSTART:20260113T150000Z","RRULE:FREQ=DAILY;UNTIL=20260601T000000Z",row),Event("DTSTART:20270601T150000Z","RRULE:FREQ=MONTHLY",row));
        Expect(f.Items.Count==0 && f.Gaps()=="","rules that ended or have not begun say nothing: "+f.Gaps());
        foreach(string rule in new[]{"FREQ=WEEKLY;BYDAY=1TU","FREQ=WEEKLY;INTERVAL=0","FREQ=WEEKLY;COUNT=-1","FREQ=WEEKLY;BYMONTH=1","FREQ=WEEKLY;UNTIL=never","nonsense",";;=;"})
            Expect(Read(Now,Event("DTSTART:20270113T150000Z","RRULE:"+rule,row)).RepeatsUnread==1,"not read: "+rule);
    }

    // A slow and simple reading: every day from the first, one at a time, each tried against the
    // rule. The reader's jumps and windows must agree with it, whatever the two zones are.
    static readonly DateTime Year1=new DateTime(2025,1,1);
    static TimeZoneInfo Made(Random dice,string id,out string told){
        int hours=dice.Next(-12,15), minutes=dice.Next(4)==0 && hours<14?30:0;
        bool summer=dice.Next(2)==0 && hours<13;
        var plain=new TimeSpan(hours,hours<0?-minutes:minutes,0);
        Func<TimeSpan,string> sign=t=>(t<TimeSpan.Zero?"-":"+")+t.ToString("hhmm");
        string from=sign(plain), to=sign(plain+TimeSpan.FromHours(1));
        told="BEGIN:VTIMEZONE\r\nTZID:"+id+"\r\nBEGIN:STANDARD\r\nTZOFFSETFROM:"+(summer?to:from)+"\r\nTZOFFSETTO:"+from+"\r\nDTSTART:19701101T020000\r\n"+
            (summer?"RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU\r\n":"")+"END:STANDARD\r\n"+
            (summer?"BEGIN:DAYLIGHT\r\nTZOFFSETFROM:"+from+"\r\nTZOFFSETTO:"+to+"\r\nDTSTART:19700308T020000\r\nRRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU\r\nEND:DAYLIGHT\r\n":"")+"END:VTIMEZONE";
        return TimeZoneInfo.CreateCustomTimeZone(id,plain,id,id,id,summer?Pc.GetAdjustmentRules():null);
    }
    static void Slowly(){
        var dice=new Random(20270112);
        string[] names={"SU","MO","TU","WE","TH","FR","SA"};
        int wrong=0,shown=0;string example="";
        const int cases=20000;
        for(int c=0;c<cases;c++){
            string told,mine;
            var pc=Made(dice,"Here",out mine);
            var zone=Made(dice,"There",out told);
            bool allDay=dice.Next(4)==0;
            var now=Year1.AddDays(dice.Next(1100)).AddMinutes(dice.Next(1440));
            var first=now.Date.AddDays(-dice.Next(dice.Next(2)==0?20:700)+dice.Next(18));
            // Not between 1 and 3 in the night, which some days have twice or never.
            var start=allDay?first:first.AddMinutes(dice.Next(3*60,25*60-1)%1440);
            var span=dice.Next(3)>0?TimeSpan.Zero:allDay?TimeSpan.FromDays(dice.Next(1,5)):TimeSpan.FromHours(24*dice.Next(3));
            int every=dice.Next(2)==0?1:dice.Next(1,5), week=dice.Next(7), count=dice.Next(3)==0?dice.Next(1,40):0;
            var days=Enumerable.Range(0,7).Where(d=>d==(int)first.DayOfWeek || dice.Next(4)==0).ToList();
            string rule="FREQ=WEEKLY;INTERVAL="+every+";WKST="+names[week]+";BYDAY="+String.Join(",",days.Select(d=>names[d]));
            if(count>0)rule+=";COUNT="+count;
            DateTime? until=null;
            if(count==0 && dice.Next(2)==0){
                var last=now.Date.AddDays(dice.Next(-10,20)).AddMinutes(allDay?0:dice.Next(1440));
                until=last;rule+=";UNTIL="+(allDay?last.ToString("yyyyMMdd"):last.ToString("yyyyMMdd'T'HHmmss'Z'"));
            }
            Func<DateTime,DateTime> utc=w=>w-zone.GetUtcOffset(w), here=w=>allDay?w:TimeZoneInfo.ConvertTimeFromUtc(DateTime.SpecifyKind(utc(w),DateTimeKind.Utc),pc);
            Func<DateTime,DateTime> weekOf=d=>d.Date.AddDays(-(((int)d.DayOfWeek-week+7)%7));
            var want=new List<string>();
            for(DateTime day=first,to=now.Date.AddDays(20);day<=to;day=day.AddDays(1)){
                if((weekOf(day)-weekOf(first)).Days/7%every!=0 || !days.Contains((int)day.DayOfWeek))continue;
                var wall=day+start.TimeOfDay;
                if(until!=null && (allDay?wall:utc(wall))>until)break;
                if(count>0 && count--==1)day=to;   // the last one
                DateTime at=here(wall),end=here(wall+span);
                if(at<now.Date.AddDays(14) && (at>=now.Date || end>now.Date))want.Add(at.ToString("s"));
            }
            string stamp=allDay?";VALUE=DATE:":";TZID=There:", form=allDay?"yyyyMMdd":"yyyyMMdd'T'HHmmss";
            string item=Event("DTSTART"+stamp+start.ToString(form),"DTEND"+stamp+(start+span).ToString(form),"RRULE:"+rule,"SUMMARY:x");
            var got=CalendarFeed.Read(Cal(told,item),now,pc).Items.Select(i=>i.Start.ToString("s")).ToList();
            shown+=want.Count;
            want.Sort();
            if(got.SequenceEqual(want))continue;
            wrong++;
            if(example=="")example="now "+now.ToString("s")+" here "+pc.BaseUtcOffset+"\n"+told+"\n"+item+"\ngot "+String.Join(" ",got)+"\nwant "+String.Join(" ",want);
        }
        Expect(wrong==0 && shown>cases,wrong+" of "+cases+" repeats differ from the slow reading, "+shown+" dates: "+example);
        // The one that was wrong: Sunday 11:59 pm in Los Angeles is Monday 4:59 pm in Tokyo.
        var tokyo=TimeZoneInfo.CreateCustomTimeZone("Tokyo",TimeSpan.FromHours(9),"Tokyo","Tokyo");
        var monday=new DateTime(2027,1,11,9,0,0);
        var f=CalendarFeed.Read(Cal(Zone,Event("DTSTART;TZID=Campus time:20261206T235900","RRULE:FREQ=WEEKLY","SUMMARY:Problem set due")),monday,tokyo);
        Same(List(f,monday),"Due today at 16:59 Problem set due","a deadline on its day, from a zone a day behind");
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
        for(int i=0;i<19000;i++)many.Append(Event("DTSTART:19000102T200000Z","RRULE:FREQ=WEEKLY;COUNT=99999","SUMMARY:a")).Append("\r\n");
        Same(Why(Cal(many.ToString())),"The calendar is too large to read.","too much to count");
        many.Clear();
        for(int i=0;i<20001;i++)many.Append(Event("SUMMARY:a")).Append("\r\n");
        Same(Why(Cal(many.ToString())),"The calendar has too many items to read.","too many");
        Expect(Why(Cal("SUMMARY:"+String.Concat(Enumerable.Repeat("\r\n x",1000000))))=="","a million folds");
        Expect(clock.Elapsed<TimeSpan.FromSeconds(20),"in little time: "+clock.Elapsed);
        // Any cut and any one wrong character is an answer, never another kind of failure.
        string whole=Cal(Zone,Event("DTSTART;TZID=Campus time:20270105T090000","DTEND;TZID=Campus time:20270105T100000","RRULE:FREQ=WEEKLY;UNTIL=20270201T000000Z;BYDAY=TU,TH","EXDATE:20270112T170000Z","SUMMARY:A\\, b [C 1]","URL:https://example.com/"));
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

    static void Words(){
        foreach(string words in new[]{"what is due this week","What\u2019s due this week?","whats due","  show me  what's due tomorrow ","due today","What do I have due this week","What homework is due next?"})
            Expect(DueCommand.Matches(words),"asks for the list: "+words);
        foreach(string words in new[]{null,"","due","what is due in this document","write what is due this week","what is this week","overdue today","what is due to change",new string(' ',300)+"due today"})
            Expect(!DueCommand.Matches(words),"an ordinary task: "+words);
    }

    static int Main(){
        CultureInfo.CurrentCulture=CultureInfo.InvariantCulture;
        Canvas();Next();Others();Kinds();Lasting();Repeats();Slowly();Hostile();Link();Words();
        if(failures>0)return 1;
        Console.WriteLine("due: "+checks+" checks passed");
        return 0;
    }
}
