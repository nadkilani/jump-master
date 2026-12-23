using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

// "Rename the scans in my Downloads by what they are" (FileNames.cs): which words ask for it, which files can be read,
// and the name made from what the model said. The model gives a date, a sender and a few words, never a file name or a
// path: the name is put together here. The rename and the way back are the ones of TidyRules.cs.
// Checked on any OS by pc/check/websearch.
static class NameRules {
    public const int Most=40;               // one request for each file
    const long Largest=100L*1024*1024;
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Asked=@"\A(?:(?:please|can you|could you|would you) ){0,2}";
    const string Kinds=@"(?:(?:all )?(?:of )?(?:(?<my>my) |the )?(?<kind>downloads(?= (?:by|based))|files|scans|scanned files|scanned documents|pdfs|pdf files|photos|pictures|images|screenshots))";
    const string Where=@"(?: (?:in|on|from)(?: my| the)? (?<place>downloads|desktop|documents|pictures|photos|screenshots)(?: folder)?)?";
    static readonly Regex[] Words={
        new Regex(Asked+"(?:re)?name "+Kinds+Where+
            @"(?<by> (?:by|based on|from|after|according to|for|to match) (?:what (?:they are|is in them|they show|is inside|they contain)|what's (?:in them|inside)|their contents?|content|contents))?(?: please)?[.!?]?\z",Plain),
        new Regex(Asked+"give "+Kinds+Where+@" (?<by>(?:better|proper|clear|clearer|real|good|useful|meaningful|sensible) (?:file ?)?names)(?: please)?[.!?]?\z",Plain)};

    // What the words ask for, or null: then they are a task like any other.
    public static TidyAsk Match(string text){
        if(text==null || text.Length>200)return null;
        string line=String.Join(" ",text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        var m=Words.Select(w=>w.Match(line)).FirstOrDefault(x=>x.Success);
        if(m==null)return null;
        string kind=m.Groups["kind"].Value.ToLowerInvariant(),place=m.Groups["place"].Value.ToLowerInvariant();
        kind=kind.StartsWith("pdf")?"PDFs":kind=="screenshots"?"Screenshots":kind=="photos" || kind=="pictures" || kind=="images"?"Pictures":"";
        if(place=="photos")place="pictures";
        // Without a folder it takes "my" and what to go by: "name the files" and "rename the photos" could mean the app
        // that is open. Papers are looked for in Downloads; the window names the folder before anything is read.
        if(place=="" && m.Groups["my"].Success && m.Groups["by"].Success)place=kind=="Screenshots"?"screenshots":kind=="Pictures"?"pictures":"downloads";
        if(place=="")return null;
        return new TidyAsk{Kind=kind,Place=Char.ToUpperInvariant(place[0])+place.Substring(1)};
    }

    public static readonly string[] Pictures={".jpg",".jpeg",".png",".heic",".webp",".bmp",".tif",".tiff"};
    // Changes nothing: the files that can be read and renamed, those whose name says nothing first, then the newest. One that is only in the cloud is not fetched.
    // With `likely` the files are only read, so ones that belong together are taken too, and the likely ones come first.
    public static TidyPlan Find(TidyAsk ask,string root,Func<string,bool> likely=null){
        const int cloud=0x400000|0x40000|0x1000;
        var plan=new TidyPlan{Root=root};
        var all=new DirectoryInfo(root).EnumerateFiles().ToList();
        var names=new HashSet<string>(all.Select(f=>f.Name),StringComparer.OrdinalIgnoreCase);
        var paired=new HashSet<string>(all.GroupBy(f=>TidyRules.Stem(f.Name,names),StringComparer.OrdinalIgnoreCase).Where(g=>g.Count()>1).Select(g=>g.Key),StringComparer.OrdinalIgnoreCase);
        var user=likely!=null?null:all.FirstOrDefault(f=>TidyRules.Users.Contains(f.Extension.ToLowerInvariant()));
        foreach(var f in all.OrderBy(f=>(likely??Vague)(f.Name)?0:1).ThenByDescending(f=>f.LastWriteTimeUtc).ThenBy(f=>f.Name,StringComparer.OrdinalIgnoreCase)){
            string end=f.Extension.ToLowerInvariant();
            bool picture=Pictures.Contains(end);
            if(!(end==".pdf" || end==".docx" || picture) || !TidyRules.Wanted(ask.Kind,f.Name))continue;
            if(picture && user!=null){plan.Used=user.Name;plan.Left++;continue;}
            if(TidyRules.Skip(f) || ((int)f.Attributes&cloud)!=0 || f.Length==0 || f.Length>Largest ||
                (likely==null && paired.Contains(TidyRules.Stem(f.Name,names))) || TidyRules.Linked(f.FullName)){plan.Left++;continue;}
            if(plan.Files.Count==Most){plan.More=true;break;}
            plan.Files.Add(new TidyFile{Name=f.Name,Size=f.Length,Written=f.LastWriteTimeUtc});
        }
        return plan;
    }

    static readonly Regex Empty=new Regex(@"\A(?:scan|scans|scanned|scanner|img|image|images|picture|pic|photo|photos|screenshot|screen|shot|capture|document|documents|doc|docs|file|files|pdf|untitled|unnamed|download|downloads|"+
        @"new|copy|page|pages|print|output|export|attachment|att|adobe|camscanner|genius|microsoft|lens|office|whatsapp|signal|telegram|messenger|facebook|instagram|snapchat|video|pxl|dsc|dscn|dscf|mvimg|burst|edited|"+
        @"final|the|and|from|am|pm)\z",Plain);
    static readonly Regex Short=new Regex(@"\A[a-z]{1,2}\z",RegexOptions.CultureInvariant);   // "at", "of"; not "CV" or two signs that are a word
    // Does the name say nothing about what is in the file? Then it is chosen for the person to begin with.
    public static bool Vague(string name){
        return Regex.Split(Path.GetFileNameWithoutExtension(name),@"[^\p{L}\p{Nd}]+").All(w=>w=="" || w.Any(Char.IsDigit) || Short.IsMatch(w) || Empty.IsMatch(w));
    }

    // The new name from what the model said, with the ending the file has. Null when it did not say what the file is.
    public static string Name(string date,string from,string what,string old,DateTime now){
        what=Clean(what,60);from=Clean(from,40);
        if(what=="")return null;
        if(what.IndexOf(from,StringComparison.OrdinalIgnoreCase)>=0)from="";
        string day=Day(date,now);
        if(day==""){var written=TidyRules.DateIn(old,now);if(written!=null)day=written.Value.ToString("yyyy-MM-dd",CultureInfo.InvariantCulture);}
        string name=String.Join(" ",new[]{day,from,what}.Where(p=>p!=""));
        // Names Windows keeps for devices.
        if(Regex.IsMatch(name,@"\A(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|\z)",Plain))name="File "+name;
        return name+Path.GetExtension(old);
    }
    public static string Day(string date,DateTime now){
        DateTime day;
        foreach(var form in new[]{"yyyy-MM-dd","yyyy-MM"})
            if(DateTime.TryParseExact(date??"",form,CultureInfo.InvariantCulture,DateTimeStyles.None,out day))
                return day.Year>=1900 && day<now.AddYears(5)?date:"";
        return "";
    }
    // Words for a file name: no sign Windows refuses, none that hides or turns text round, and no long number, such as
    // that of an account or a card.
    public static string Clean(string text,int most){
        var plain=new StringBuilder();
        foreach(char c in text??""){
            var kind=Char.GetUnicodeCategory(c);
            if(c=='\u200d')continue;
            plain.Append("<>:\"/\\|?*".IndexOf(c)>=0?(c=='/' || c=='\\' || c==':'?'-':' '):
                kind==UnicodeCategory.Control || kind==UnicodeCategory.Format || kind==UnicodeCategory.Surrogate || kind==UnicodeCategory.PrivateUse || Char.IsWhiteSpace(c)?' ':c);
        }
        // A long number, also one written in groups: "1234 5678 90".
        string line=Regex.Replace(plain.ToString().Normalize(NormalizationForm.FormC),@"[\p{L}*#]*\p{Nd}(?:[ ._\p{Pd}]*\p{Nd}){5,}[\p{L}]*"," ");
        var words=line.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);
        string made="";
        foreach(var w in words){
            if(made.Length+1+w.Length>most)break;
            made=made==""?w:made+" "+w;
        }
        if(made=="" && words.Length>0)made=words[0].Substring(0,most);
        return made.Trim(' ','.','-',',','~','$','#');
    }

    // Gives each file of `wanted` the name it gets: another one when that name is taken in the folder or by a file before it.
    // The others are left out of the move.
    public static void Give(TidyPlan plan,Dictionary<TidyFile,string> wanted){
        var used=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(var f in plan.Files.Where(f=>f.Moved==null)){
            string want;
            f.Folder=null;f.As=null;
            if(!wanted.TryGetValue(f,out want))continue;
            string name=want;
            for(int n=2;!used.Add(name) || File.Exists(Path.Combine(plan.Root,name)) || Directory.Exists(Path.Combine(plan.Root,name));n++)
                name=Path.GetFileNameWithoutExtension(want)+" ("+n+")"+Path.GetExtension(want);
            f.Folder="";f.As=name;
        }
    }
    public static string Done(TidyPlan plan,int count,bool undo){
        string said=TidyRules.Done(plan,count,undo);
        return said.StartsWith("Moved ")?"Renamed "+said.Substring(6):said.StartsWith("Nothing was moved.")?"Nothing was renamed."+said.Substring(18):
            undo && count>0?(count==1?"1 file has its old name again.":TidyRules.Count(count)+" have their old names again.")+said.Substring(said.IndexOf('.')+1):said;
    }
}
