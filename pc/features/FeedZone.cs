using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

// A time zone as the feed describes it (VTIMEZONE): when each offset starts, once or every year.
// Windows does not know the names most feeds use ("America/New_York"), so this is what is used.
sealed class FeedZone {
    class Change {
        public DateTime? Start;public TimeSpan? From, To;
        public bool Yearly;public int Month,Nth;public DayOfWeek Day;public DateTime Until=DateTime.MaxValue;
        // The last time at or before `wall` that this offset started, or null.
        public DateTime? Last(DateTime wall){
            if(!Yearly)return Start<=wall?Start:null;
            for(int year=Math.Min(wall.Year,Until.Year),n=0;n<2;n++,year--){
                if(year<Start.Value.Year)return null;
                var at=On(year);
                if(at<=wall && at>=Start && at<=Until)return at;
            }
            return null;
        }
        DateTime On(int year){
            var first=new DateTime(year,Month,1);
            if(Nth>0)first=first.AddDays(((int)Day-(int)first.DayOfWeek+7)%7+7*(Nth-1));
            else{first=first.AddMonths(1).AddDays(-1);first=first.AddDays(-(((int)first.DayOfWeek-(int)Day+7)%7)+7*(Nth+1));}
            return first+Start.Value.TimeOfDay;
        }
    }
    public string Id;
    readonly List<Change> changes=new List<Change>();
    bool odd;   // something in it is not read here: then none of it is used
    public bool Usable{get{return !odd && changes.Count>0 && changes.All(c=>c.Start!=null && c.To!=null);}}
    public void Begin(){changes.Add(new Change());if(changes.Count>200)odd=true;}
    static readonly Regex Rule=new Regex(@"\ABYDAY=([+-]?[1-4])(SU|MO|TU|WE|TH|FR|SA)\z");
    public void Add(string name,string value){
        value=value.Trim();
        if(name=="TZID" && changes.Count==0)Id=value;
        if(changes.Count==0 || odd)return;
        var c=changes[changes.Count-1];
        if(name=="DTSTART"){
            DateTime at;
            if(DateTime.TryParseExact(value,"yyyyMMdd'T'HHmmss",CultureInfo.InvariantCulture,DateTimeStyles.None,out at) && at.Year<2200)c.Start=at;else odd=true;
        }
        else if(name=="TZOFFSETTO")c.To=Shift(value);
        else if(name=="TZOFFSETFROM")c.From=Shift(value);
        else if(name=="RDATE")odd=true;
        else if(name=="RRULE"){
            c.Yearly=true;
            foreach(string part in value.ToUpperInvariant().Split(';')){
                var day=Rule.Match(part);
                DateTime until;
                if(part=="FREQ=YEARLY" || part=="INTERVAL=1" || part=="" || part.StartsWith("WKST=",StringComparison.Ordinal))continue;
                if(day.Success){c.Nth=Int32.Parse(day.Groups[1].Value,NumberStyles.AllowLeadingSign,CultureInfo.InvariantCulture);c.Day=(DayOfWeek)("SUMOTUWETHFRSA".IndexOf(day.Groups[2].Value,StringComparison.Ordinal)/2);}
                else if(part.StartsWith("BYMONTH=",StringComparison.Ordinal) && Int32.TryParse(part.Substring(8),NumberStyles.None,CultureInfo.InvariantCulture,out c.Month) && c.Month>=1 && c.Month<=12)continue;
                // A day's slack: UNTIL is in UTC and the changes are not, and no two are that close.
                else if(part.StartsWith("UNTIL=",StringComparison.Ordinal) && part.Length>=14 && DateTime.TryParseExact(part.Substring(6,8),"yyyyMMdd",CultureInfo.InvariantCulture,DateTimeStyles.None,out until) && until.Year<9999)c.Until=until.AddDays(2);
                else odd=true;
            }
            if(c.Month==0 || c.Nth==0)odd=true;
        }
    }
    static TimeSpan? Shift(string v){
        int n;
        if((v.Length!=5 && v.Length!=7) || (v[0]!='+' && v[0]!='-') || !Int32.TryParse(v.Substring(1,4),NumberStyles.None,CultureInfo.InvariantCulture,out n) || n>1800)return null;
        var t=new TimeSpan(n/100,n%100,0);
        return v[0]=='-'?-t:t;
    }
    public TimeSpan Offset(DateTime wall){
        Change now=null;var at=DateTime.MinValue;
        foreach(var c in changes){
            var last=c.Last(wall);
            if(last!=null && last.Value>=at){now=c;at=last.Value;}
        }
        if(now!=null)return now.To.Value;
        var first=changes.OrderBy(c=>c.Start).First();   // before the first change it describes
        return first.From??first.To.Value;
    }
}
