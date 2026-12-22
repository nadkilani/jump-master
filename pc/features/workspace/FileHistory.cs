using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

// The checkpoint is durable before a write. Validate and write through the
// SAME exclusive handle. A process crash can interrupt an in-place write.
// A partial file is never silently treated as either side of an edit.
sealed partial class Notebook {
    public sealed partial class Data {
        public List<FileEdit> Files=new List<FileEdit>();
    }
    public sealed class FileEdit {
        public string Path,When,Identity;
        public byte[] Before,After;
    }
    public const int FileHistoryLimit=20;
    public FileEdit[] FileHistory(){return current.Files.ToArray();}
    // History is newest first. Only a continuous sequence on the same file
    // instance can be collapsed into one reviewed write. Never skip a gap.
    public FileEdit[] UndoSteps(FileEdit selected){
        int index=current.Files.IndexOf(selected);
        if(index<0)return new FileEdit[0];
        var edits=current.Files.Take(index+1).Where(e=>String.Equals(e.Path,selected.Path,
            StringComparison.OrdinalIgnoreCase)).ToArray();
        for(int i=0;i<edits.Length;i++){
            if(edits[i].Identity!=selected.Identity ||
                (i>0 && !edits[i-1].Before.SequenceEqual(edits[i].After)))return new[]{selected};
        }
        return edits;
    }
    public void ForgetCheckpoint(FileEdit selected,bool allAtPath){
        // Change clones the list. Resolve the selected object before cloning,
        // so a stale selection cannot remove another entry at the same index.
        int index=current.Files.IndexOf(selected);
        if(index<0)throw new InvalidOperationException("Choose a current checkpoint.");
        Change(d=>{
            if(allAtPath)d.Files.RemoveAll(e=>e.Path==selected.Path);
            else d.Files.RemoveAt(index);
        },true);
    }
    public void ClearFiles(){Change(d=>d.Files.Clear(),true);}
    public FileEdit WriteChecked(string path,string identity,byte[] expected,byte[] content){
        if(expected.SequenceEqual(content))throw new InvalidOperationException("The file already has this text.");
        bool full=current.Files.Count>=FileHistoryLimit;
        int inverse=full?current.Files.FindIndex(e=>e.Path==path && e.Identity==identity &&
            e.After.SequenceEqual(expected) && e.Before.SequenceEqual(content)):-1;
        if(full && inverse<0)throw new InvalidOperationException("File history is full.");
        LocalText.Decode(content);
        using(var file=LocalText.Open(path,true)){
            if(LocalText.Identity(file,path)!=identity)throw new InvalidOperationException("The selected file was replaced.");
            var original=LocalText.Bytes(file);
            if(!original.SequenceEqual(expected))throw new InvalidOperationException("The file changed. Read it again before writing.");
            var edit=new FileEdit{Path=path,Identity=identity,When=DateTime.UtcNow.ToString("o"),Before=original,After=content};
            Change(d=>{
                if(inverse>=0)d.Files.RemoveAt(inverse);
                d.Files.Insert(0,edit);
            },true);
            try{Put(file,content);}
            catch(IOException){
                Put(file,original);
                throw;
            }
            return edit;
        }
    }
    static void Put(FileStream file,byte[] content){
        file.Position=0;file.Write(content,0,content.Length);
        file.SetLength(content.Length);file.Flush(true);
        if(!LocalText.Bytes(file).SequenceEqual(content))throw new IOException();
    }
}

// Reading a file whose contents are only online would start a download.
sealed class OnlineOnlyException:IOException {
    public const string Words="This file is only online. Right-click it and choose: Always keep on this device.";
    public OnlineOnlyException():base(Words){}
}

static class LocalText {
    const int MaxBytes=128003;
    static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);
    static readonly byte[] Bom={239,187,191};
    [StructLayout(LayoutKind.Sequential)]
    struct Info {
        public uint Attributes,CreatedLow,CreatedHigh,ReadLow,ReadHigh,WriteLow,WriteHigh,
            Volume,SizeHigh,SizeLow,Links,IndexHigh,IndexLow;
    }
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetFileInformationByHandle(SafeFileHandle file,out Info info);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern uint GetFinalPathNameByHandle(SafeFileHandle file,StringBuilder name,uint length,uint flags);
    public static string Identity(FileStream stream,string path){
        var name=new StringBuilder(1024);
        uint length=GetFinalPathNameByHandle(stream.SafeFileHandle,name,(uint)name.Capacity,0);
        Info info;
        if(length==0 || length>=name.Capacity ||
            !String.Equals(name.ToString(),@"\\?\"+path,StringComparison.OrdinalIgnoreCase) ||
            !GetFileInformationByHandle(stream.SafeFileHandle,out info) || info.Links!=1)
            throw new IOException();
        // OneDrive may have freed the space since the path was checked. Asked of the open file, before a byte is read.
        if(ParallelReviewFileStamp.IsOnlineOnly(info.Attributes))throw new OnlineOnlyException();
        return String.Format("{0:X8}-{1:X8}-{2:X8}-{3:X8}-{4:X8}",info.Volume,info.IndexHigh,info.IndexLow,
            info.CreatedHigh,info.CreatedLow);
    }
    public static void ValidatePath(string path,bool creating){ValidatePath(path,creating,false);}
    public static void ValidatePage(string path){ValidatePath(path,true,true);}
    public static void ValidateReport(string path){
        var types=new[]{".xlsx",".csv"};
        ValidateLocal(path,true,types);
        OwnFile(path);
    }
    // The file itself, with its contents on this PC. Everything OneDrive syncs is a reparse point, so that
    // alone is no reason to refuse it (ParallelReviewWatcher.cs).
    static void OwnFile(string path){
        if(ParallelReviewFileStamp.IsLink(path))throw new IOException();
        if(ParallelReviewFileStamp.IsOnlineOnly(path))throw new OnlineOnlyException();
    }
    static void ValidatePath(string path,bool creating,bool page){
        ValidateLocal(path,creating,page?new[]{".html"}:new[]{".txt",".md"});
    }
    static void ValidateLocal(string path,bool creating,string[] extensions){
        if(String.IsNullOrEmpty(path) || path.Length<4 || path[1]!=':' || path[2]!='\\' ||
            path.IndexOf(':',2)>=0 || !String.Equals(Path.GetFullPath(path),path,StringComparison.Ordinal) ||
            !extensions.Contains(Path.GetExtension(path),StringComparer.OrdinalIgnoreCase) ||
            new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed)throw new IOException();
        for(string p=Path.GetDirectoryName(path);p!=null;p=Path.GetDirectoryName(p))
            if(ParallelReviewFileStamp.IsLink(p))throw new IOException();
        if(!creating)OwnFile(path);
    }
    public static FileStream Open(string path,bool write,int limit=MaxBytes){
        ValidatePath(path,false);
        var stream=new FileStream(path,FileMode.Open,write?FileAccess.ReadWrite:FileAccess.Read,
            write?FileShare.None:FileShare.Read);
        try{
            Identity(stream,path);
            if(stream.Length>limit || !stream.CanSeek)throw new IOException();
            return stream;
        }catch{stream.Dispose();throw;}
    }
    public static byte[] Bytes(FileStream file,int limit=MaxBytes){
        file.Position=0;
        if(file.Length>limit)throw new IOException();
        var data=new byte[(int)file.Length];
        int offset=0;
        while(offset<data.Length){
            int size=file.Read(data,offset,data.Length-offset);
            if(size==0)throw new EndOfStreamException();
            offset+=size;
        }
        return data;
    }
    public static byte[] Read(string path){
        string id;return Read(path,out id);
    }
    public static byte[] Read(string path,out string id){
        using(var f=Open(path,false)){id=Identity(f,path);var b=Bytes(f);Decode(b);return b;}
    }
    public static void SaveCopy(string path,string text){
        if(String.IsNullOrWhiteSpace(text) || text.Length>32000 || text.Contains("\0"))throw new IOException();
        var bytes=Utf8.GetBytes(text);
        ValidatePath(path,true);
        // CreateNew also refuses a file that appeared during the preview.
        // Verify the opened handle before writing and read back through it.
        using(var file=new FileStream(path,FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None)){
            Identity(file,path);
            file.Write(bytes,0,bytes.Length);
            file.Flush(true);
            if(!Bytes(file).SequenceEqual(bytes))throw new IOException();
        }
    }
    public static string Decode(byte[] data){
        if(data.Length>MaxBytes)throw new IOException();
        int start=data.Take(3).SequenceEqual(Bom)?3:0;
        string text=Utf8.GetString(data,start,data.Length-start);
        if(text.Length>32000 || text.Contains("\0"))throw new IOException();
        return text;
    }
    public static byte[] Encode(string text,byte[] original){
        string old=Decode(original);
        // Keep LF-only files LF even when edited in a Windows text box.
        if(old.Contains("\n") && !old.Contains("\r"))text=text.Replace("\r\n","\n");
        var b=Utf8.GetBytes(text);
        return original.Take(3).SequenceEqual(Bom)?Bom.Concat(b).ToArray():b;
    }
}
