using System;
using System.IO;

// Writes a whole file so that a failure leaves the old one as it was: the new bytes go to a
// file beside it, reach the disk, and only then take its place. No window and no encryption
// (Settings.cs hands over protected bytes), so it also runs on Linux (pc/check/keys).
static class SettingsFile {
    public static void Write(string path,byte[] bytes){
        string temp=path+"."+Guid.NewGuid().ToString("N");
        string backup=temp+".previous";
        try{
            using(var f=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                f.Write(bytes,0,bytes.Length);
                f.Flush(true);
            }
            if(File.Exists(path))File.Replace(temp,path,backup);
            else File.Move(temp,path);
        }catch(Exception){
            // Windows can fail after it moved the old file aside: it goes back.
            try{if(!File.Exists(path) && File.Exists(backup))File.Move(backup,path);}catch(Exception){}
            throw;
        }finally{
            Remove(temp);
            if(File.Exists(path))Remove(backup);
        }
    }
    static void Remove(string path){
        try{File.Delete(path);}catch(IOException){}catch(UnauthorizedAccessException){}
    }
}
