using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

// "Sort my Downloads into folders": which words ask for it, what would go where, the move and the way back. Only file
// names, sizes and dates are used. Only the files directly in one of the person's own folders are looked at, never a
// folder in it. Nothing is deleted, overwritten or opened, and a file goes only into a folder inside the one it is in.
// Checked on any OS by pc/check/websearch.
enum TidyBy {Type,Year,Month}
sealed class TidyAsk {
    public string Place;    // Downloads, Desktop, Documents, Pictures, Screenshots or Videos
    public string Kind;     // files of one kind only, or ""
    public TidyBy By;
}
sealed class TidyFile {
    public string Name,Folder,As;   // As: the name it gets there, another one when that is taken
    public long Size;
    public DateTime Written;        // UTC
    public string Moved,Problem;    // where it is now; why it did not move
}
sealed class TidyPlan {
    public string Root;
    public List<TidyFile> Files=new List<TidyFile>();
    public int Left;                // files that stay
    public bool More;               // there are more files than one plan takes
    public string Used;             // a file that may use the pictures, videos and audio beside it, so those stay
    public List<string> Made=new List<string>();   // folders this made
}
static class TidyRules {
    // Only words about files: "undo the sort" can mean a column, and "undo" the last thing in the app that is open.
    static readonly Regex UndoFiles=new Regex(@"\A(?:please )?(?:undo (?:the |my )?(?:last )?(?:file (?:moves?|names?|sort(?:ing)?|renam(?:e|ing))|(?:sorting|renaming|moving|sort|move|rename) (?:of )?(?:the |my )?(?:files|downloads))|(?:put|move) (?:all )?(?:the |my )?(?:files|downloads) back(?: (?:where they were|as they were))?|give (?:the |my )?files their old names back|unsort (?:the |my )?(?:files|downloads|desktop|documents|pictures))(?: please)?\z",Plain);
    public static bool Back(string text){
        return UndoFiles.IsMatch(String.Join(" ",(text??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries)).TrimEnd('.','!'));
    }
    public const int Most=2000;
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    static readonly Regex Words=new Regex(@"\A(?:please |can you |could you )?(?:sort|organi[sz]e|tidy(?: up)?|clean up|group)"+
        @"(?: (?:all )?(?:of )?(?:my |the )?(?<kind>files|photos|pictures|images|screenshots|pdfs|pdf files|documents|videos|everything)(?= (?:in|on|from|by|into) ))?"+
        @"(?:(?: in| on| from)?(?: my| the)? (?<place>downloads|desktop|documents|pictures|photos|screenshots|videos)(?: folder)?)?"+
        @"(?<folders> into (?:separate |different )?(?:sub-?)?folders)?(?: by (?<by>(?:file )?type|kind|year|month|date))?(?<folders> into (?:separate |different )?(?:sub-?)?folders)?"+
        @"(?: please)?[.!?]?\z",Plain);

    static readonly Regex Mine=new Regex(@"\A(?!\s*group\b).*\bmy\b",Plain);
    static readonly Regex Bare=new Regex(@"\A\s*(?:\S+\s+){1,4}(?:documents|photos|pictures|videos|screenshots)\s*[.!?]?\s*\z",Plain);

    // What the words ask for, or null: then they are a task like any other.
    public static TidyAsk Match(string text){
        if(text==null || text.Length>200)return null;
        var m=Words.Match(String.Join(" ",text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries)));
        if(!m.Success)return null;
        string kind=Kind(m.Groups["kind"].Value),place=Place(m.Groups["place"].Value),by=m.Groups["by"].Value.ToLowerInvariant();
        bool folders=m.Groups["folders"].Success;
        // Without "into folders" it takes "my": "sort the photos by year" and "sort downloads by type" could as well
        // mean how the app that is open shows them, and so could "sort my photos".
        if(!folders && (!Mine.IsMatch(text) || (by=="" && (place=="" || Bare.IsMatch(text)))))return null;
        if(place==""){
            // "Sort my photos by year" names its folder; "sort my files" and "sort my PDFs" name none.
            place=kind=="Pictures" || kind=="Videos" || kind=="Screenshots" || kind=="Documents"?kind:"";
            if(place=="")return null;
            if(kind=="Documents")kind="";
        }
        if(by=="date" && !folders)return null;   // that is how a list is shown
        bool dated=by=="year" || by=="month" || by=="date";
        if(by=="" && (place=="Pictures" || place=="Videos" || place=="Screenshots")){dated=true;by=place=="Screenshots"?"month":"year";}
        return new TidyAsk{Place=place,Kind=kind,By=!dated?TidyBy.Type:by=="year"?TidyBy.Year:TidyBy.Month};
    }
    public static string Place(string word){
        word=word.ToLowerInvariant();
        return word==""?"":word=="photos"?"Pictures":Char.ToUpperInvariant(word[0])+word.Substring(1);
    }
    static string Kind(string word){
        switch(word.ToLowerInvariant()){
            case "photos": case "pictures": case "images": return "Pictures";
            case "screenshots": return "Screenshots";
            case "pdfs": case "pdf files": return "PDFs";
            case "documents": return "Documents";
            case "videos": return "Videos";
            default: return "";
        }
    }

    static readonly Dictionary<string,string> Types=Table(
        "PDFs:pdf","Word and text:doc docx docm odt rtf txt md pages","Spreadsheets:xls xlsx xlsm csv tsv ods numbers",
        "Presentations:ppt pptx pptm ppsx odp","Pictures:jpg jpeg png gif webp heic heif bmp tif tiff svg raw dng cr2 cr3 nef arw",
        "Videos:mp4 mov m4v avi mkv webm wmv","Audio:mp3 wav m4a flac aac ogg wma","Zip files:zip 7z rar tar gz tgz",
        "Installers:exe msi msix msixbundle appx appinstaller");
    static Dictionary<string,string> Table(params string[] rows){
        var all=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(var row in rows)foreach(var e in row.Split(':')[1].Split(' '))all["."+e]=row.Split(':')[0];
        return all;
    }
    static readonly Regex Shot=new Regex(@"\A(?:screenshot|screen shot|screen_shot)\b",Plain);
    // The folder for a file by its type; null for a type that is not known.
    public static string TypeOf(string name){
        string type;
        return Types.TryGetValue(Path.GetExtension(name),out type)?type:null;
    }
    public static bool Wanted(string kind,string name){
        string type=TypeOf(name);
        return kind=="" || kind==type || (kind=="Documents" && (type=="PDFs" || type=="Word and text")) ||
            (kind=="Screenshots" && type=="Pictures" && Shot.IsMatch(name));
    }
    static readonly Regex Dated=new Regex(@"(?<!\d)((?:19[89]|20[0-9])\d)([-_.]?)(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?!\d(?!\d{5}(?!\d)))",RegexOptions.CultureInvariant);
    // The day a camera or an app wrote into the name, as in IMG_20240512_101500.jpg.
    public static DateTime? DateIn(string name,DateTime now){
        var m=Dated.Match(name);
        DateTime day;
        return m.Success && DateTime.TryParseExact(m.Groups[1].Value+m.Groups[3].Value+m.Groups[4].Value,"yyyyMMdd",
            System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.None,out day) && day<=now.AddDays(1)?day:(DateTime?)null;
    }

    // Hidden files, downloads that have not finished, shortcuts and the marks of an open Office file stay.
    static readonly string[] Stay={".lnk",".url",".ini",".crdownload",".part",".partial",".download",".tmp",".opdownload"};
    static bool Unseen(FileInfo f){return (f.Attributes&(FileAttributes.Hidden|FileAttributes.System))!=0 || f.Name.StartsWith(".",StringComparison.Ordinal);}
    public static bool Skip(FileInfo f){
        return Unseen(f) || f.Name.StartsWith("~$",StringComparison.Ordinal) || Lists.Contains(f.Name,StringComparer.OrdinalIgnoreCase) || Stay.Contains(f.Extension.ToLowerInvariant());
    }
    // Files that stand beside others under the same name belong to them: a photo and its edits, a film and its subtitles,
    // the parts of an archive.
    public static string Stem(string name,HashSet<string> names){
        string stem=Path.GetFileNameWithoutExtension(name);
        return names.Contains(stem)?Path.GetFileNameWithoutExtension(stem):stem;   // photo.jpg.xmp beside photo.jpg
    }
    static readonly string[] Parts={".dll",".bin",".cab",".pak",".jar"};   // beside a program they are parts of it
    static readonly string[] Lists={"CMakeLists.txt","requirements.txt"};  // text, but part of a project
    // They use the pictures, films and sounds beside them by name.
    public static readonly string[] Users={".tex",".prproj",".aep",".blend",".veg",".kdenlive",".indd",".fcpxml",".drp",".flp",".als"};
    static readonly string[] Media={"Pictures","Videos","Audio"};
    // A link, or a folder that is one, leads somewhere the person was not shown. The app asks Windows (Tidy.cs), because
    // a folder kept in OneDrive has the same mark.
    public static Func<string,bool> Linked=path=>(File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0;
    // A folder whose files belong together: moving them apart would break what they make up.
    static readonly string[] Projects={".git","node_modules","package.json","pyproject.toml","Cargo.toml","Makefile"};
    static readonly string[] ProjectFiles={".sln",".csproj",".vcxproj",".xcodeproj"};
    public static bool Project(string root){
        return Directory.EnumerateFileSystemEntries(root).Any(p=>Projects.Contains(Path.GetFileName(p),StringComparer.OrdinalIgnoreCase) ||
            ProjectFiles.Contains(Path.GetExtension(p),StringComparer.OrdinalIgnoreCase));
    }

    // Changes nothing. `taken` reads the day a picture was taken from the picture, or null.
    public static TidyPlan Plan(TidyAsk ask,string root,DateTime now,Func<string,DateTime?> taken){
        var plan=new TidyPlan{Root=root};
        var used=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var all=new DirectoryInfo(root).EnumerateFiles().OrderBy(f=>f.Name,StringComparer.OrdinalIgnoreCase).ToList();
        bool parts=all.Any(f=>Parts.Contains(f.Extension.ToLowerInvariant()));
        var user=all.FirstOrDefault(f=>Users.Contains(f.Extension.ToLowerInvariant()));
        var goes=new Dictionary<FileInfo,string>();
        foreach(var f in all){
            string folder=Goes(ask,f,now,taken);
            if(folder!=null && parts && TypeOf(f.Name)=="Installers")folder=null;
            if(folder!=null && user!=null && Media.Contains(TypeOf(f.Name))){folder=null;plan.Used=user.Name;}
            goes[f]=folder!=null && (Linked(f.FullName) || (Directory.Exists(Path.Combine(root,folder)) && Linked(Path.Combine(root,folder))))?null:folder;
        }
        // Together, or not at all.
        var names=new HashSet<string>(all.Select(f=>f.Name),StringComparer.OrdinalIgnoreCase);
        foreach(var same in all.GroupBy(f=>Stem(f.Name,names),StringComparer.OrdinalIgnoreCase).Where(g=>g.Select(f=>goes[f]).Distinct().Count()>1))
            foreach(var f in same)goes[f]=null;
        // What Windows hides, such as desktop.ini, is not spoken of.
        plan.Left=goes.Count(g=>g.Value==null && !Unseen(g.Key));
        foreach(var f in all){
            string folder=goes[f];
            if(folder==null)continue;
            if(plan.Files.Count==Most){plan.More=true;break;}
            string into=Path.Combine(root,folder),name=f.Name;
            for(int n=2;!used.Add(Path.Combine(into,name)) || File.Exists(Path.Combine(into,name)) || Directory.Exists(Path.Combine(into,name));n++)
                name=Path.GetFileNameWithoutExtension(f.Name)+" ("+n+")"+f.Extension;
            plan.Files.Add(new TidyFile{Name=f.Name,Folder=folder,As=name,Size=f.Length,Written=f.LastWriteTimeUtc});
        }
        return plan;
    }

    // The folder for one file, or null: it stays. A type that is not known always stays.
    static string Goes(TidyAsk ask,FileInfo f,DateTime now,Func<string,DateTime?> taken){
        string type=TypeOf(f.Name);
        if(type==null || Skip(f) || !Wanted(ask.Kind,f.Name))return null;
        if(ask.By==TidyBy.Type)return ask.Kind=="Screenshots"?ask.Kind:type;
        // Pictures by year means the pictures, not the invoice that lies beside them.
        if(ask.Kind=="" && (ask.Place=="Pictures" || ask.Place=="Screenshots" || ask.Place=="Videos") && type!="Pictures" && type!="Videos")return null;
        var day=DateIn(f.Name,now)??(type=="Pictures"?taken(f.FullName):null)??f.LastWriteTime;
        return day.ToString(ask.By==TidyBy.Year?"yyyy":"yyyy-MM",System.Globalization.CultureInfo.InvariantCulture);
    }

    // Moves the files of the chosen folders. One that changed, went or is in use stays, with the reason.
    public static void Move(TidyPlan plan,ICollection<string> folders){
        foreach(var f in plan.Files)f.Problem=null;
        foreach(var f in plan.Files.Where(f=>f.Moved==null && folders.Contains(f.Folder))){
            string from=Path.Combine(plan.Root,f.Name),into=Path.Combine(plan.Root,f.Folder),to=Path.Combine(into,f.As);
            try{
                var now=new FileInfo(from);
                if(!now.Exists){f.Problem="is not there any more";continue;}
                if(now.Length!=f.Size || now.LastWriteTimeUtc!=f.Written){f.Problem="has changed since";continue;}
                if(File.Exists(into)){f.Problem="needs a folder with the name of a file";continue;}
                if(f.Folder!="" && Directory.Exists(into) && Linked(into)){f.Problem="stayed: that folder leads somewhere else";continue;}
                if(!Directory.Exists(into)){Directory.CreateDirectory(into);plan.Made.Add(into);}
                File.Move(from,to);   // never over another file
                f.Moved=to;
            }catch(Exception e){f.Problem=Why(e);if(f.Problem==null)throw;}
        }
    }
    // Puts back what Move moved, last first, and takes away the folders it made when they are empty.
    public static void Undo(TidyPlan plan){
        foreach(var f in plan.Files)f.Problem=null;
        foreach(var f in Enumerable.Reverse(plan.Files).Where(f=>f.Moved!=null)){
            try{
                if(!File.Exists(f.Moved)){f.Problem="is not there any more";continue;}
                File.Move(f.Moved,Path.Combine(plan.Root,f.Name));
                f.Moved=null;
            }catch(Exception e){f.Problem=Why(e);if(f.Problem==null)throw;}
        }
        foreach(var folder in plan.Made.ToArray()){
            try{if(Directory.Exists(folder) && !Directory.EnumerateFileSystemEntries(folder).Any())Directory.Delete(folder);}
            catch(IOException){continue;}
            catch(UnauthorizedAccessException){continue;}
            if(!Directory.Exists(folder))plan.Made.Remove(folder);
        }
    }
    static string Why(Exception e){
        int code=e.HResult&0xffff;
        return e is UnauthorizedAccessException || e is System.Security.SecurityException?"could not be moved: Windows does not allow it":
            e is IOException?(code==32 || code==33?"is open in another app":code==80 || code==183?"stayed: that name is taken there now":"could not be moved"):null;
    }

    public static string Count(int n){return n==1?"1 file":n.ToString("N0",System.Globalization.CultureInfo.CurrentCulture)+" files";}
    // What a move or an undo came to: how many, and why the others stayed.
    public static string Done(TidyPlan plan,int count,bool undo){
        var stuck=plan.Files.Where(f=>f.Problem!=null).ToList();
        string line=undo?(count==0?"Nothing was put back.":"Put "+Count(count)+" back."):(count==0?"Nothing was moved.":"Moved "+Count(count)+".");
        if(stuck.Count>0)line+=" "+String.Join(" ",stuck.Take(3).Select(f=>f.Name+" "+f.Problem+"."));
        if(stuck.Count>3)line+=" "+Count(stuck.Count-3)+" more stayed too.";
        return line;
    }
}
