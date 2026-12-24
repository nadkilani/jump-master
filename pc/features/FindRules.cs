using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

// "Find the PDF I downloaded yesterday": which words ask for a file on this PC, and which files fit. File names, dates
// and sizes are read here; the words inside files come from Windows' own search index (FindFile.cs). No model, nothing
// is sent, nothing is changed. Checked on any OS by pc/check/websearch.
sealed class FindAsk {
    public string Kind="";          // a type of TidyRules, "Documents", "Screenshots" or "" for any
    public string Place="";         // Downloads, Documents, Desktop or Pictures, or "" for all of them
    public DateTime? Since,Until;   // the days that count: from the first, up to but not with the second
    public string When="";          // the same in the person's words
    public bool Made,Changed;       // which date was meant; neither: any of the two
    public List<string[]> Words=new List<string[]>();   // every one must be there; within one, any will do
}
sealed class FindHit {
    public string Path;
    public DateTime Made,Changed;
    public long Size;
    public bool Inside;             // the words are in the file, not in its name
}
static class FindRules {
    public const int Most=30, Files=60000, Depth=20;
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    // What people call a file by what is in it. The word itself is looked for, and only with "I downloaded" or a folder.
    const string Papers="invoices?|receipts?|contracts?|leases?|bills?|statements?|tickets?|boarding pass(?:es)?|certificates?|transcripts?|syllabus|agenda|budget|notes|reports?";
    const string Kinds="(?<kind>pdfs?(?: (?:files?|documents?))?|word (?:files?|docs?|documents?)|documents?|docs?|essays?|papers?|letters?|cv|resume|r\u00e9sum\u00e9|spreadsheets?|workbooks?|excel (?:files?|sheets?|spreadsheets?|workbooks?|documents?)|"+
        "presentations?|powerpoints?(?: (?:files?|presentations?|decks?))?|slide ?decks?|slides|(?:photo|picture|image|video) files?|photos?|pictures?|images?|screenshots?|videos?|files?|downloads?)";
    static readonly Regex Asks=Ask(Kinds), AsksPaper=Ask("(?<kind>"+Papers+")");
    static Regex Ask(string kinds){return new Regex(@"\A(?:(?:please|can you|could you) )?(?<open>(?:find|look for|search for)(?: me)?|show me|where(?:'s| is| are)|where did i (?:save|put))(?: (?:all|both)(?: of)?)?"+
        @"(?: (?<det>my|the|that|those|a|an|any|some))?(?: (?<new>latest|newest|last|recent|most recent))?(?<before>(?: [\w\-]+){0,3}?) "+kinds+@"(?<rest>(?: .*)?)\z",Plain);}
    static readonly Regex Got=new Regex(@"\Awhat (?:files |else )?(?:did i|have i) (?<did>download(?:ed)?|saved?)(?<rest>(?: .*)?)\z",Plain);

    const string Months="january|february|march|april|may|june|july|august|september|october|november|december";
    const string Days="monday|tuesday|wednesday|thursday|friday|saturday|sunday";
    static readonly Regex When=new Regex(@" (?:(?<from>from|in|on|during|of|since) )?(?<when>today|this morning|yesterday|last night|recently|this (?:week|month|year)|last (?:week|month|year|"+Days+@")|(?:the )(?:last|past) (?<roll>week|month|year)|(?<n>\d{1,2}|one|a|two|three|four|a few|a couple of) (?<unit>days?|weeks?|months?) (?<ago>ago)|(?:the )?(?:last|past) (?<n>\d{1,2}|two|three|four|few|couple of) (?<unit>days|weeks|months)|(?:on )?(?<day>"+Days+@")|(?<=(?:from|in|on|during|of|since) )(?:(?<dom>[0-3]?\d)(?:st|nd|rd|th)?(?: of)? (?<month>"+Months+@")|(?<month>"+Months+@") (?<dom>[0-3]?\d)(?:st|nd|rd|th)?|(?<month>"+Months+@")(?: (?<year>(?:19|20)\d\d))?)|(?<only>(?<=(?:from|in|during|since) )(?:19|20)\d\d))\z",Plain);
    static readonly Regex In=new Regex(@" (?:in|on|from|to) (?:my |the )?(?<place>downloads|documents|desktop|pictures)(?: folder)?\z",Plain);
    static readonly Regex Did=new Regex(@"(?: (?:that|which))?(?: (?:i|we)(?: have|'ve| had| was| were)?(?: just| recently| last)? (?<did>download(?:ed)?|saved?|got|made|created|wrote|written|edited|changed|worked(?: on)?|working(?: on)?|took|taken|put)(?: it)?)\z",Plain);
    static readonly Regex About=new Regex(@"\A (?<how>about|on|called|named|titled|with|mentioning|that mentions|for|from|of|to|by)(?: (?:the|my|a|an|our))? (?<what>.+)\z",Plain);
    // Words of a page or an app that is open, of another place, or of more work to do: a task, not a search on this PC.
    static readonly Regex Elsewhere=new Regex(@"\b(?:here|this (?:page|app|window|document|file|email|mail|form|site|chat)|in (?:this|the (?:chat|email|mail|app|menu|toolbar|ribbon|sidebar))|menus?|buttons?|tabs?|icons?|settings?|options?|toolbar|ribbon|cells?|columns?|rows?|"+
        @"web|online|internet|website|google|gmail|drive|dropbox|sharepoint|teams|slack|canvas|github|email|e-mail|mail|inbox|attachments?|attached|trash|recycle bin|youtube|facebook|instagram|onedrive|icloud|notion|spotify|netflix|tiktok|whatsapp|linkedin|outlook|twitter|reddit|discord|zoom|pinterest|amazon)\b|"+
        @"\b(?:and|then) (?:then )?(?:open|fix|send|attach|e-?mail|delete|move|copy|rename|change|add|print|read|summari[sz]e|tell|show|put|upload|share|make|turn|convert|write|edit|play|check|compare|explain|translate|update|fill|use|count|list|extract|rewrite|correct|proofread|shorten|answer|reply|replace|remove|sort|format|save|paste|merge|combine|give|help|create|see|look|let|sum|total|highlight)\b",Plain);
    // Before the kind of file: a place in something that is open. Anywhere else: a time or a size that is not understood here.
    static readonly Regex Within=new Regex(@"\b(?:in|on|at|to|into|from|of|for|with|about|and|or|by|as|where|how|what)\b",Plain);
    static readonly Regex Unknown=new Regex(@"\b(?:ago|night|days?|weeks?|months?|years?|evening|morning|afternoon|weekend|hours?|minutes?|before|after|between|largest|biggest|smallest|oldest|longest|duplicates?|unused|except|without|not|opened|used|bigger|larger|smaller|older|newer)\b|\b\d+(?:st|nd|rd|th)? (?:"+Months+@")\b|\b(?:"+Months+@") \d{1,2}\b",Plain);
    static readonly HashSet<string> Small=new HashSet<string>(("the a an my our your that this those these with of for to about from and or in on at by i we it is was are were some any all "+
        "called named file files document documents one").Split(' '),StringComparer.OrdinalIgnoreCase);

    // "where did I save the budget": any kind of file.
    static readonly Regex Put=new Regex(@"\Awhere did i (?<did>save|put|download) (?:my|the|that) (?<what>.+)\z",Plain);
    static readonly Regex DidFirst=First(Did), WhenFirst=First(When);
    // The same words, where more follows them.
    static Regex First(Regex last){return new Regex(@"\A"+last.ToString().Replace(@"\z","(?= )"),Plain);}

    public static FindAsk Match(string text,DateTime now){
        if(text==null || text.Length>160)return null;
        string s=String.Join(" ",text.Replace('\u2019','\'').Split((char[])null,StringSplitOptions.RemoveEmptyEntries)).TrimEnd('.','?','!',' ');
        s=Regex.Replace(s,@",? please\z","",Plain);
        if(Elsewhere.IsMatch(s))return null;
        var ask=new FindAsk();
        string rest,before="",kind,did="";
        bool mine,named=false;
        var m=Got.Match(s);
        if(m.Success){kind="files";did=m.Groups["did"].Value;rest=m.Groups["rest"].Value;mine=true;}
        else{
            m=Asks.Match(s);
            if(!m.Success)m=AsksPaper.Match(s);
            var put=m.Success?null:Put.Match(s);
            if(put!=null && put.Success)m=Asks.Match("where did i save the files called "+put.Groups["what"].Value);
            if(!m.Success)return null;
            did=put!=null?put.Groups["did"].Value:Regex.Match(m.Groups["open"].Value,"save|put",Plain).Value;
            kind=m.Groups["kind"].Value.ToLowerInvariant();rest=m.Groups["rest"].Value;before=m.Groups["before"].Value;
            mine=m.Groups["det"].Value.Equals("my",StringComparison.OrdinalIgnoreCase) || m.Groups["open"].Value.StartsWith("where did",StringComparison.OrdinalIgnoreCase) || kind=="downloads" || Regex.IsMatch(m.Groups["det"].Value+kind,@"\Afiles?\z",Plain) && When.IsMatch(rest);
            if(Within.IsMatch(before))return null;
            if(m.Groups["new"].Success)mine=mine || m.Groups["det"].Value.Equals("the",StringComparison.OrdinalIgnoreCase) && m.Groups["new"].Value.ToLowerInvariant()!="last" && Regex.IsMatch(kind,"file|screenshot|download",Plain);
        }
        // What stands at the end is taken off, in any order, until nothing more is known.
        for(bool more=true;more;){
            more=false;
            var w=When.Match(rest);
            if(w.Success && ask.When=="" && Day(ask,w,now)){rest=rest.Substring(0,w.Index);more=true;continue;}
            var i=In.Match(rest);
            if(i.Success && ask.Place==""){ask.Place=TidyRules.Place(i.Groups["place"].Value);rest=rest.Substring(0,i.Index);more=true;continue;}
            var d=Did.Match(rest);
            if(d.Success && did==""){did=d.Groups["did"].Value;rest=rest.Substring(0,d.Index);more=true;}
        }
        rest=rest.TrimEnd();
        var first=DidFirst.Match(rest);   // "the letter I wrote to Anna"
        if(first.Success && did==""){did=first.Groups["did"].Value;rest=rest.Substring(first.Length);}
        var began=WhenFirst.Match(rest);
        if(began.Success && ask.When=="" && Day(ask,began,now))rest=rest.Substring(began.Length);
        if(rest!=""){
            var a=About.Match(rest);
            if(!a.Success)return null;
            string how=a.Groups["how"].Value.ToLowerInvariant();
            if(how=="to" && did=="" && !kind.StartsWith("letter",StringComparison.Ordinal))return null;
            named=how=="called" || how=="named" || how=="titled" || how=="mentioning" || how=="that mentions" || (how=="about" && !Regex.IsMatch(m.Groups["det"].Value,@"\A(?:an?|any|some)?\z",Plain));
            rest=a.Groups["what"].Value;
        }
        if(Unknown.IsMatch(before+" "+rest))return null;
        bool paper=Regex.IsMatch(kind,"\\A(?:"+Papers+")\\z",Plain);
        if(paper && did=="" && ask.Place=="")return null;
        // Without one of these it could as well be a wish for the web, or for something in the open app.
        if(!mine && !named && did=="" && ask.When=="" && ask.Place=="")return null;
        if(!mine && did=="" && ask.Place=="" && !named && Regex.IsMatch(m.Groups["det"].Value,@"\A(?:an?|any|some)?\z",Plain))return null;
        did=did.ToLowerInvariant();
        ask.Made=did.StartsWith("download",StringComparison.Ordinal) || did=="got" || did=="made" || did=="created";
        ask.Changed=did=="edited" || did=="changed" || did.StartsWith("work",StringComparison.Ordinal) || did=="wrote" || did=="written";
        if(ask.Place=="" && (did.StartsWith("download",StringComparison.Ordinal) || kind.StartsWith("download",StringComparison.Ordinal)))ask.Place="Downloads";
        ask.Kind=KindOf(kind);
        if(kind=="cv" || kind=="resume" || kind=="r\u00e9sum\u00e9")ask.Words.Add(new[]{"cv","resume","curriculum"});
        else if(kind.StartsWith("essay",StringComparison.Ordinal) || kind.StartsWith("letter",StringComparison.Ordinal)){}   // seldom in the name: every document counts
        if(paper)ask.Words.Add(new[]{Root(kind.Split(' ')[0])});
        foreach(string word in Split(before+" "+rest))if(!Small.Contains(word) && ask.Words.Count<6 && !ask.Words.Any(g=>g.Contains(word)))ask.Words.Add(new[]{word});
        return ask;
    }
    static string KindOf(string kind){
        if(kind.StartsWith("pdf",StringComparison.Ordinal))return "PDFs";
        if(kind.StartsWith("word",StringComparison.Ordinal))return "Word and text";
        if(Regex.IsMatch(kind,@"\A(?:doc|essay|paper|letter|cv|resume|r\u00e9sum)",Plain))return "Documents";
        if(Regex.IsMatch(kind,@"\A(?:spread|work|excel)",Plain))return "Spreadsheets";
        if(Regex.IsMatch(kind,@"\A(?:presentation|power|slide)",Plain))return "Presentations";
        if(Regex.IsMatch(kind,@"\A(?:photo|picture|image)",Plain))return "Pictures";
        if(kind.StartsWith("screenshot",StringComparison.Ordinal))return "Screenshots";
        return kind.StartsWith("video",StringComparison.Ordinal)?"Videos":"";
    }
    static bool Day(FindAsk ask,Match m,DateTime now){
        string said=m.Groups["when"].Value.ToLowerInvariant();
        DateTime day=now.Date,monday=day.AddDays(-(((int)day.DayOfWeek+6)%7)),month=new DateTime(day.Year,day.Month,1);
        DateTime from,to=day.AddDays(1);
        if(said=="today" || said=="this morning")from=day;
        else if(said=="yesterday" || said=="last night"){from=day.AddDays(-1);to=day;}
        else if(said=="recently")from=day.AddDays(-14);
        else if(said=="this week")from=monday;
        else if(said=="last week"){from=monday.AddDays(-7);to=monday;}
        else if(said=="this month")from=month;
        else if(said=="last month"){from=month.AddMonths(-1);to=month;}
        else if(said=="this year")from=new DateTime(day.Year,1,1);
        else if(said=="last year"){from=new DateTime(day.Year-1,1,1);to=new DateTime(day.Year,1,1);}
        else if(m.Groups["roll"].Success){
            string unit=m.Groups["roll"].Value.ToLowerInvariant();
            from=unit=="week"?day.AddDays(-7):unit=="month"?day.AddMonths(-1):day.AddYears(-1);
        }
        else if(m.Groups["unit"].Success){
            string n=m.Groups["n"].Value.ToLowerInvariant();
            int many=n=="one" || n=="a"?1:n=="two" || n.EndsWith("couple of",StringComparison.Ordinal)?2:n=="three" || n.EndsWith("few",StringComparison.Ordinal)?3:n=="four"?4:Int32.Parse(n,CultureInfo.InvariantCulture);
            string unit=m.Groups["unit"].Value.ToLowerInvariant();
            bool ago=m.Groups["ago"].Success;
            // "2 weeks ago" is a guess, so it has some days on both sides.
            if(ago)to=unit.StartsWith("day",StringComparison.Ordinal)?day.AddDays(1-many):unit.StartsWith("week",StringComparison.Ordinal)?day.AddDays(4-7*many):day.AddMonths(-many).AddDays(15);
            from=unit.StartsWith("day",StringComparison.Ordinal)?day.AddDays(-many):unit.StartsWith("week",StringComparison.Ordinal)?day.AddDays(-7*many):day.AddMonths(-many);
            if(ago && !unit.StartsWith("day",StringComparison.Ordinal))from=from.AddDays(unit.StartsWith("week",StringComparison.Ordinal)?-3:-15);
        }
        else if(m.Groups["only"].Success){int y=Int32.Parse(said,CultureInfo.InvariantCulture);if(y>day.Year)return false;from=new DateTime(y,1,1);to=new DateTime(y+1,1,1);}
        else if(m.Groups["month"].Success){
            int which=Array.IndexOf(Months.Split('|'),m.Groups["month"].Value.ToLowerInvariant())+1;
            int y=m.Groups["year"].Success?Int32.Parse(m.Groups["year"].Value,CultureInfo.InvariantCulture):which>day.Month?day.Year-1:day.Year;
            from=new DateTime(y,which,1);to=from.AddMonths(1);
            if(m.Groups["dom"].Success){
                int dom=Int32.Parse(m.Groups["dom"].Value,CultureInfo.InvariantCulture);
                if(dom<1 || dom>DateTime.DaysInMonth(y,which))return false;
                from=new DateTime(y,which,dom);
                if(from>day)from=from.AddYears(-1);
                to=from.AddDays(1);
            }
        }
        else{
            // A weekday is the last one that was.
            string name=said.Split(' ').Last();
            int wanted=(Array.IndexOf(Days.Split('|'),name)+1)%7,back=((int)day.DayOfWeek-wanted+7)%7;
            from=day.AddDays(-(back==0?7:back));to=from.AddDays(1);
        }
        bool since=m.Groups["from"].Value.Equals("since",StringComparison.OrdinalIgnoreCase);
        ask.Since=from;ask.Until=since?day.AddDays(1):to;ask.When=(since?"since ":"")+said;
        return true;
    }
    static IEnumerable<string> Split(string text){return Bare(text).Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);}
    // Small letters without accents, and a blank for everything that is no letter or digit.
    public static string Bare(string text){
        var bare=new StringBuilder();
        text=text??"";
        // A name can hold half a character, which cannot be taken apart further.
        try{text=text.Normalize(NormalizationForm.FormD);}catch(ArgumentException){}
        foreach(char c in text){
            if(CharUnicodeInfo.GetUnicodeCategory(c)==UnicodeCategory.NonSpacingMark)continue;
            bare.Append(Char.IsLetterOrDigit(c)?Char.ToLowerInvariant(c):' ');
        }
        return bare.ToString();
    }
    static string Root(string word){return word.Length>3 && word.EndsWith("s",StringComparison.Ordinal)?word.Substring(0,word.Length-1):word;}
    // A short word must stand alone: "cv" is not in "MCV2".
    static bool Has(string bare,string word){
        return word.Length>3?bare.Contains(Root(word)):(" "+bare+" ").Contains(" "+word+" ");
    }
    // `below`: the path under the folder that was searched, whose folders count as names too.
    public static bool Named(FindAsk ask,string below){
        string bare=Bare(below);
        return ask.Words.All(g=>g.Any(w=>Has(bare,w)));
    }
    public static bool Fits(FindAsk ask,FindHit hit){
        if(!TidyRules.Wanted(ask.Kind,Path.GetFileName(hit.Path)))return false;
        if(ask.Since==null)return true;
        Func<DateTime,bool> then=d=>d>=ask.Since.Value && d<ask.Until.Value;
        return (!ask.Changed && then(hit.Made)) || (!ask.Made && then(hit.Changed));
    }
    public static DateTime Day(FindAsk ask,FindHit hit){
        // Of two dates, the one that was asked for: a photo keeps the day it was taken, and gets the day it was copied.
        if(ask.Since!=null && !ask.Made && !ask.Changed && hit.Made>=ask.Since && hit.Made<ask.Until!=(hit.Changed>=ask.Since && hit.Changed<ask.Until))
            return hit.Made>=ask.Since && hit.Made<ask.Until?hit.Made:hit.Changed;
        return ask.Made?hit.Made:ask.Changed?hit.Changed:hit.Made>hit.Changed?hit.Made:hit.Changed;
    }
    // The best first: the words in the name before the words inside, then the newest. One line per file.
    public static List<FindHit> Order(FindAsk ask,IEnumerable<FindHit> hits){
        return hits.GroupBy(h=>h.Path,StringComparer.OrdinalIgnoreCase).Select(g=>g.OrderBy(h=>h.Inside).First()).
            OrderBy(h=>h.Inside).ThenByDescending(h=>Day(ask,h)).ThenBy(h=>h.Path,StringComparer.OrdinalIgnoreCase).ToList();
    }
    // A file the index named, if it is there, in sight and under a folder that was asked about.
    public static FindHit Read(string path,IEnumerable<string> roots){
        try{
            var file=new FileInfo(path);
            if(!file.Exists || (file.Attributes&(FileAttributes.Hidden|FileAttributes.System))!=0 || file.Name.StartsWith("~$",StringComparison.Ordinal) ||
                !roots.Any(r=>file.FullName.StartsWith(r.TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)))return null;
            return new FindHit{Path=file.FullName,Made=file.CreationTime,Changed=file.LastWriteTime,Size=file.Length,Inside=true};
        }catch(Exception e){if(e is IOException || e is UnauthorizedAccessException || e is ArgumentException || e is NotSupportedException)return null;throw;}
    }
    // The files under one folder that fit by name and date. `left`: how many more entries may be looked at; below 0 it stopped.
    public static List<FindHit> Walk(FindAsk ask,string root,ref int left,Func<bool> stop){
        var hits=new List<FindHit>();
        var next=new Queue<KeyValuePair<DirectoryInfo,int>>();
        next.Enqueue(new KeyValuePair<DirectoryInfo,int>(new DirectoryInfo(root),0));
        while(next.Count>0){
            var at=next.Dequeue();
            FileSystemInfo[] inside;
            try{inside=at.Key.GetFileSystemInfos();}
            catch(UnauthorizedAccessException){continue;}
            catch(IOException){continue;}
            foreach(var entry in inside){
                if(--left<0 || stop()){left=-1;return hits;}
                if((entry.Attributes&(FileAttributes.Hidden|FileAttributes.System))!=0 || entry.Name.StartsWith(".",StringComparison.Ordinal) || entry.Name.StartsWith("~$",StringComparison.Ordinal))continue;
                var folder=entry as DirectoryInfo;
                if(folder!=null){
                    if(at.Value<Depth && folder.Name!="node_modules" && !TidyRules.Linked(folder.FullName))next.Enqueue(new KeyValuePair<DirectoryInfo,int>(folder,at.Value+1));
                    continue;
                }
                var file=(FileInfo)entry;
                var hit=new FindHit{Path=file.FullName,Made=file.CreationTime,Changed=file.LastWriteTime,Size=file.Length};
                if(Fits(ask,hit) && Named(ask,file.FullName.Substring(root.Length)))hits.Add(hit);
            }
        }
        return hits;
    }
    // The question for Windows' search index: files under the folders with the words inside. The words hold letters and digits only.
    public static string Query(FindAsk ask,IEnumerable<string> roots){
        string words=String.Join(" AND ",ask.Words.Select(g=>"("+String.Join(" OR ",g.Select(w=>"\""+(w.Length>3?Root(w)+"*":w)+"\""))+")"));
        string where=String.Join(" OR ",roots.Select(r=>"SCOPE='file:"+r.Replace('\\','/').Replace("'","''")+"'"));
        // The index keeps its days in another time zone: a day more is asked for, and Fits decides.
        string since=ask.Since==null?"":ask.Since.Value.AddDays(-1).ToString("yyyy-MM-dd",CultureInfo.InvariantCulture);
        string days=since==""?"":String.Format(" AND (System.DateModified >= '{0}' OR System.DateCreated >= '{0}')",since);
        return String.Format("SELECT TOP 2000 System.ItemUrl FROM SystemIndex WHERE ({0}) AND CONTAINS(*,'{1}'){2} ORDER BY System.DateModified DESC",where,words,days);
    }
    // "file:C:/Users/ann/a.pdf", as the index names it, as a path.
    public static string PathOf(string url){
        if(url==null || !url.StartsWith("file:",StringComparison.OrdinalIgnoreCase))return null;
        string path=url.Substring(5);
        if(path.StartsWith("///",StringComparison.Ordinal))path=path.Substring(3);
        return path.Replace('/','\\');
    }
    // What was looked for, as facts: "PDFs", "yesterday", "lease".
    public static string[] Said(FindAsk ask){
        string kind=ask.Kind==""?"Files":ask.Kind=="Documents"?"PDFs and Word files":ask.Kind;
        string did=ask.When==""?"":ask.Place=="Downloads" && ask.Made?"downloaded ":ask.Made?"made ":ask.Changed?"changed ":"";
        return new[]{kind,ask.When==""?"":did+(Regex.IsMatch(ask.When,Days+"|"+Months,Plain)?CultureInfo.InvariantCulture.TextInfo.ToTitleCase(ask.When).Replace("Last ","last "):ask.When),
            ask.Words.Count==0?"":"\u201C"+String.Join(" ",ask.Words.Select(g=>g[0]))+"\u201D"};
    }
    public static string Size(long bytes){
        return bytes<1024?"under 1 KB":bytes<1024*1024?(bytes/1024)+" KB":bytes<1024L*1024*1024?(bytes/1048576.0).ToString("0.#",CultureInfo.CurrentCulture)+" MB":(bytes/1073741824.0).ToString("0.#",CultureInfo.CurrentCulture)+" GB";
    }
    // Opened from the list: what a person reads, looks at or hears. A program or an archive is only shown in its folder.
    public static bool Opens(string path){
        string type=TidyRules.TypeOf(path);
        return type!=null && type!="Installers" && type!="Zip files";
    }
}
