using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

// Export proof (Mission 1): the person picks one PDF or ZIP file as the place an
// export will land, arms the watch, and keeps typing elsewhere. Poll says once,
// in plain words, when a new and finished copy of that one file is there, or why
// the new copy cannot count. It only reads that one file: it never lists a folder,
// writes, extracts, decompresses, opens the content in another program or follows
// a link. Messages name no path and quote no bytes of the file.
//
// The UI creates it on a background thread when the watch is armed, before the
// export starts, and calls Poll from one background thread at a time about every
// 300 ms until it returns a message or the watch is cancelled. Both may throw:
// an ArgumentException (a refused path, with a safe message) from the constructor,
// an OperationCanceledException from Poll, an InvalidOperationException from a
// Poll after the result. The guards follow LocalText (workspace/FileHistory.cs):
// a full drive-letter path on a fixed disk, no link anywhere on the way, and on
// Windows the handle's final path and single hard link through LocalText.Identity.
internal sealed class ExportProof {
    public const long MaxBytes=256L*1024*1024;
    const int SettlePolls=3,SettleMs=900;     // unchanged this long before the file is read
    const int GiveUpPolls=10,GiveUpMs=6000;   // still invalid and unchanged this long: a failure
    const int Edge=1024,MaxDirectory=16*1024*1024;
    // Links, offline files and cloud placeholders (recall on open, recall on data access).
    const FileAttributes Refused=FileAttributes.ReparsePoint|FileAttributes.Offline|FileAttributes.Device|
        FileAttributes.Directory|(FileAttributes)0x40000|(FileAttributes)0x400000;
    static readonly bool Windows=Environment.OSVersion.Platform==PlatformID.Win32NT;
    static readonly Regex XrefStream=new Regex(@"^\d{1,10}\s+\d{1,5}\s+obj\b",RegexOptions.CultureInvariant);

    sealed class Snapshot {
        public string Identity;public long Length;public DateTime Written;
        public bool Same(Snapshot o){return o!=null && o.Identity==Identity && o.Length==Length && o.Written==Written;}
    }
    sealed class Verdict {public bool New;public string Problem,Facts;}
    sealed class RefusedFile:Exception {}

    readonly string path,kind;
    readonly Snapshot before;     // the file when armed, or null when there was none
    readonly byte[] beforeHash;   // its SHA-256, or null when there was none or it was too large
    readonly Stopwatch seenFor=new Stopwatch();
    Snapshot seen;int seenPolls;Verdict verdict;bool finished;

    public ExportProof(string path){
        kind=Check(path)==".pdf"?"PDF":"ZIP";
        this.path=path;
        if(Directory.Exists(path))throw new ArgumentException("Choose a file, not a folder.");
        bool busy;
        FileStream file;
        try{file=OpenShared(out busy);}
        catch(RefusedFile){throw new ArgumentException("Choose a file that is not a link or an online-only placeholder.");}
        catch(IOException){throw new ArgumentException("The chosen file could not be read.");}
        catch(UnauthorizedAccessException){throw new ArgumentException("The chosen file could not be read.");}
        if(busy)throw new ArgumentException("The chosen file is being saved now. Start watching before the export.");
        if(file==null)return;
        using(file){
            try{
                before=Take(file);
                if(before.Length<=MaxBytes)beforeHash=Hash(file,before.Length,CancellationToken.None);
            }catch(RefusedFile){throw new ArgumentException("Choose a file that is not a link or an online-only placeholder.");}
            catch(IOException){throw new ArgumentException("The chosen file could not be read.");}
            catch(UnauthorizedAccessException){throw new ArgumentException("The chosen file could not be read.");}
        }
    }

    // null while waiting; otherwise the one result, success or failure.
    public string Poll(CancellationToken stop){
        stop.ThrowIfCancellationRequested();
        if(finished)throw new InvalidOperationException("The export check already gave its result.");
        string result;
        try{result=Step(stop);}
        catch(OperationCanceledException){throw;}
        catch(ArgumentException){result="The export's folder was removed or changed to a link or another disk, so nothing was counted.";}
        catch(RefusedFile){result="The export became a link or an online-only placeholder, so it was not counted.";}
        catch(IOException){result="The export could not be read, so it was not counted.";}
        catch(UnauthorizedAccessException){result="The export could not be read, so it was not counted.";}
        if(result!=null)finished=true;
        return result;
    }

    string Step(CancellationToken stop){
        Check(path);
        bool busy;
        FileStream file=OpenShared(out busy);
        if(file==null){seen=null;return null;}   // not there yet, or still open for writing
        using(file){
            Snapshot now=Take(file);
            if(!now.Same(seen)){seen=now;seenPolls=1;seenFor.Restart();verdict=null;return null;}
            seenPolls++;
            if(now.Same(before) || now.Length==0)return null;   // the old export, or nothing yet
            if(now.Length>MaxBytes)return "The new export is larger than "+(MaxBytes>>20)+" MB, so it was not checked or counted.";
            if(seenPolls<SettlePolls || seenFor.ElapsedMilliseconds<SettleMs)return null;
            if(verdict==null){
                verdict=Read(file,now,stop);
                if(verdict==null){seen=null;return null;}   // it changed while it was read
            }
            if(!verdict.New)return null;   // rewritten with the same bytes: not a new export
            if(verdict.Problem==null)
                return "The "+kind+" export arrived ("+Size(now.Length)+"). Checked: it is new since watching started, it stayed the same for "+
                    seenPolls+" checks, no app had it open to write, and "+verdict.Facts+". Not checked: whether its contents are what you wanted.";
            if(seenPolls>=GiveUpPolls && seenFor.ElapsedMilliseconds>=GiveUpMs)
                return "The new export stopped changing but is not a complete "+kind+": "+verdict.Problem+". It was not counted.";
            return null;   // maybe a pause in a longer write
        }
    }

    Verdict Read(FileStream file,Snapshot now,CancellationToken stop){
        var v=new Verdict{New=true};
        if(before!=null && before.Length==now.Length){
            byte[] hash=Hash(file,now.Length,stop);
            if(hash==null)return null;
            v.New=beforeHash==null || !Same(hash,beforeHash);
        }
        if(v.New){
            try{
                if(kind=="PDF")v.Problem=Pdf(file,now.Length,out v.Facts);
                else v.Problem=Zip(file,now.Length,stop,out v.Facts);
            }catch(EndOfStreamException){return null;}   // cut shorter while it was read
        }
        return Take(file).Same(now)?v:null;
    }

    // A full local path to one .pdf or .zip in an existing folder with no link on the way.
    static string Check(string path){
        const string Place="Choose a PDF or ZIP file on a disk inside this PC.";
        if(String.IsNullOrEmpty(path) || path.Length>259 || path.IndexOfAny(Path.GetInvalidPathChars())>=0 ||
            path.IndexOfAny(new[]{'*','?','"','<','>','|'})>=0)throw new ArgumentException(Place);
        string full;
        try{full=Path.GetFullPath(path);}catch(Exception){throw new ArgumentException(Place);}
        if(!String.Equals(full,path,StringComparison.Ordinal))throw new ArgumentException(Place);
        if(Windows){
            if(path.Length<4 || !Char.IsLetter(path[0]) || path[1]!=':' || path[2]!='\\' || path.IndexOf(':',2)>=0)
                throw new ArgumentException(Place);
            DriveType type;
            try{type=new DriveInfo(path.Substring(0,3)).DriveType;}catch(Exception){throw new ArgumentException(Place);}
            if(type!=DriveType.Fixed)throw new ArgumentException(Place);
        }else if(path[0]!='/' || path.IndexOf(':')>=0)throw new ArgumentException(Place);
        string name=Path.GetFileName(path),stem=name.Split('.')[0].TrimEnd(' ').ToUpperInvariant();
        if(Regex.IsMatch(stem,"^(CON|PRN|AUX|NUL|CONIN\\$|CONOUT\\$|COM[0-9]|LPT[0-9])$",RegexOptions.CultureInvariant))
            throw new ArgumentException(Place);
        string ext=Path.GetExtension(name).ToLowerInvariant();
        if(ext!=".pdf" && ext!=".zip")throw new ArgumentException("Choose one PDF or ZIP file.");
        for(string p=Path.GetDirectoryName(path);p!=null;p=Path.GetDirectoryName(p)){
            if(!Directory.Exists(p))throw new ArgumentException("The chosen folder is not there.");
            FileAttributes a;
            try{a=File.GetAttributes(p);}
            catch(IOException){throw new ArgumentException("The chosen folder could not be read.");}
            catch(UnauthorizedAccessException){throw new ArgumentException("The chosen folder could not be read.");}
            if((a&FileAttributes.ReparsePoint)!=0)throw new ArgumentException("Choose a folder without links.");
        }
        return ext;
    }

    // Read only, and refuses to share writing: a file another app still has open
    // to write is busy (a sharing violation on Windows), never read half written.
    FileStream OpenShared(out bool busy){
        busy=false;
        if(!File.Exists(path))return null;
        if((File.GetAttributes(path)&Refused)!=0)throw new RefusedFile();
        try{return new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read,65536,FileOptions.SequentialScan);}
        catch(FileNotFoundException){return null;}
        catch(DirectoryNotFoundException){return null;}
        catch(IOException e){
            int code=e.HResult&0xFFFF;
            if(code==32 || code==33){busy=true;return null;}
            throw;
        }
    }

    Snapshot Take(FileStream file){
        if((File.GetAttributes(path)&Refused)!=0)throw new RefusedFile();
        string identity="";
        if(Windows){
            try{identity=LocalText.Identity(file,path);}catch(IOException){throw new RefusedFile();}
        }
        return new Snapshot{Identity=identity,Length=file.Length,Written=File.GetLastWriteTimeUtc(path)};
    }

    // SHA-256 of exactly length bytes, or null when the file is shorter now.
    static byte[] Hash(FileStream file,long length,CancellationToken stop){
        using(var sha=SHA256.Create()){
            var buffer=new byte[1<<20];
            file.Position=0;
            for(long left=length;left>0;){
                stop.ThrowIfCancellationRequested();
                int n=file.Read(buffer,0,(int)Math.Min(buffer.Length,left));
                if(n==0)return null;
                sha.TransformBlock(buffer,0,n,null,0);left-=n;
            }
            sha.TransformFinalBlock(buffer,0,0);
            return sha.Hash;
        }
    }

    static byte[] At(FileStream file,long offset,int count){
        var data=new byte[count];
        file.Position=offset;
        for(int got=0;got<count;){
            int n=file.Read(data,got,count-got);
            if(n==0)throw new EndOfStreamException();
            got+=n;
        }
        return data;
    }

    // A PDF header at the start, an end marker at the end, and the last startxref
    // pointing inside the file at a cross-reference table or stream. Bounded: the
    // first and last 1 KB and 64 bytes at the cross-reference. Objects are not read.
    static string Pdf(FileStream file,long length,out string facts){
        facts="it has a PDF header, an end marker and a cross-reference where the end of the file says";
        string head=Encoding.ASCII.GetString(At(file,0,(int)Math.Min(length,16)));
        if(!Regex.IsMatch(head,@"^%PDF-[12]\.[0-9]",RegexOptions.CultureInvariant))return "it has no PDF header";
        int n=(int)Math.Min(length,Edge);
        string tail=Encoding.ASCII.GetString(At(file,length-n,n)).TrimEnd('\r','\n','\t',' ','\0');
        if(!tail.EndsWith("%%EOF",StringComparison.Ordinal))return "it has no end marker";
        Match m=Regex.Match(tail,@"startxref\s+(\d{1,15})\s+%%EOF$",RegexOptions.CultureInvariant|RegexOptions.RightToLeft);
        if(!m.Success)return "it has no cross-reference before its end marker";
        long at=Int64.Parse(m.Groups[1].Value,CultureInfo.InvariantCulture);
        if(at<9 || at>=length-n+m.Index)return "its cross-reference points outside the file";
        string xref=Encoding.ASCII.GetString(At(file,at,(int)Math.Min(64,length-at)));
        if(!xref.StartsWith("xref",StringComparison.Ordinal) && !XrefStream.IsMatch(xref))
            return "its cross-reference points to the wrong place";
        return null;
    }

    // The end record, then every central directory entry pointing at a local file
    // record whose data ends before the directory. Nothing is decompressed or
    // extracted; ZIP64 and archives in several parts are refused, not read.
    static string Zip(FileStream file,long length,CancellationToken stop,out string facts){
        facts=null;
        if(length<22 || U32(At(file,0,4),0)!=0x04034b50)return "it does not start with a ZIP file record";
        int n=(int)Math.Min(length,22+65535);
        byte[] tail=At(file,length-n,n);
        int e=-1;
        for(int i=n-22;i>=0;i--)
            if(U32(tail,i)==0x06054b50 && i+22+U16(tail,i+20)==n){e=i;break;}
        if(e<0)return "it has no ZIP directory at its end";
        int entries=U16(tail,e+10);
        long size=U32(tail,e+12),offset=U32(tail,e+16),end=length-n+e;
        if(U16(tail,e+4)!=0 || U16(tail,e+6)!=0 || U16(tail,e+8)!=entries || entries==0xFFFF ||
            size==0xFFFFFFFF || offset==0xFFFFFFFF)return "it uses ZIP64 or several parts, which this check does not read";
        if(entries==0)return "it lists no files";
        if(size>MaxDirectory || offset+size!=end)return "its directory is not where its end record says";
        byte[] cd=At(file,offset,(int)size);
        int p=0;
        for(int k=0;k<entries;k++){
            if((k&255)==0)stop.ThrowIfCancellationRequested();
            if(p+46>cd.Length || U32(cd,p)!=0x02014b50)return "its directory is cut short";
            long packed=U32(cd,p+20),local=U32(cd,p+42);
            int name=U16(cd,p+28);
            if(packed==0xFFFFFFFF || local==0xFFFFFFFF || U16(cd,p+34)!=0)return "it uses ZIP64 or several parts, which this check does not read";
            p+=46+name+U16(cd,p+30)+U16(cd,p+32);
            if(name==0 || p>cd.Length)return "its directory is cut short";
            if(local+30>offset)return "an entry points outside the file";
            byte[] lh=At(file,local,30);
            if(U32(lh,0)!=0x04034b50)return "an entry points to the wrong place";
            if(local+30+U16(lh,26)+U16(lh,28)+packed>offset)return "an entry's data runs past the end of the file";
        }
        if(p!=cd.Length)return "its directory has more than it lists";
        facts="its directory lists "+entries+(entries==1?" file":" files")+", each pointing to a file record inside it; nothing was extracted";
        return null;
    }

    static int U16(byte[] b,int i){return b[i]|b[i+1]<<8;}
    static long U32(byte[] b,int i){return (uint)(b[i]|b[i+1]<<8|b[i+2]<<16|b[i+3]<<24);}
    static bool Same(byte[] a,byte[] b){
        if(a.Length!=b.Length)return false;
        for(int i=0;i<a.Length;i++)if(a[i]!=b[i])return false;
        return true;
    }
    static string Size(long bytes){
        if(bytes<1<<20)return Math.Max(1,(bytes+1023)>>10)+" KB";
        return (bytes/1048576.0).ToString("0.0",CultureInfo.InvariantCulture)+" MB";
    }
}
