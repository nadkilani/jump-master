using System;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

// Writes a whole file so that a failure leaves the old one as it was: the new bytes go to a
// file beside it, reach the disk, and only then take its place. No window and no encryption
// (Settings.cs hands over protected bytes), so it also runs on Linux (pc/check/keys).
static class SettingsFile {
    // One fixed name, so what a crash or a lock leaves behind is found again by the next save or start.
    static string Backup(string path){return path+".previous";}
    public static void Write(string path,byte[] bytes){
        string temp=path+"."+Guid.NewGuid().ToString("N");
        string backup=Backup(path);
        try{
            using(var f=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                f.Write(bytes,0,bytes.Length);
                f.Flush(true);
            }
            if(File.Exists(path)){
                Remove(backup);
                // An old backup that another program holds open must not stop the save: another name.
                if(File.Exists(backup) || Directory.Exists(backup))backup=temp+".previous";
                File.Replace(temp,path,backup);
            }else File.Move(temp,path);
        }catch(Exception){
            // Windows can fail after it moved the old file aside: it goes back.
            try{if(!File.Exists(path) && File.Exists(backup))File.Move(backup,path);}catch(Exception){}
            throw;
        }finally{
            Remove(temp);
            if(File.Exists(path))Remove(backup);
        }
    }
    // Before the settings are read at start. A missing file comes back from its newest backup.
    // Then every left-over goes: a key the person cleared must not live on in one. Only the
    // names Write makes are touched.
    public static void Recover(string path){
        try{
            string folder=Path.GetDirectoryName(path);
            if(!Directory.Exists(folder))return;
            var made=new Regex("^"+Regex.Escape(Path.GetFileName(path))+@"\.(previous|[0-9a-f]{32}(\.previous)?)$");
            var left=Directory.GetFiles(folder).Where(f=>made.IsMatch(Path.GetFileName(f))).ToList();
            if(!File.Exists(path)){
                string back=left.Where(f=>f.EndsWith(".previous",StringComparison.Ordinal)).OrderByDescending(f=>File.GetLastWriteTimeUtc(f)).FirstOrDefault();
                if(back!=null)File.Move(back,path);
            }
            foreach(string f in left)Remove(f);
        }catch(IOException){}catch(UnauthorizedAccessException){}
    }
    static void Remove(string path){
        try{File.Delete(path);}catch(IOException){}catch(UnauthorizedAccessException){}
    }
}
