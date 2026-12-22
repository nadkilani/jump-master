using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

// The few Windows parts the rules name. Which files may be opened, a running Excel and the windows
// are checked on Windows by the app's self-test, not here.
namespace System.Windows {class None{}}
namespace System.Windows.Controls {class None{}}
namespace System.Windows.Input {class None{}}
namespace System.Windows.Threading {class None{}}

static class Overlay {public static int ProcessOf(IntPtr window){throw new NotSupportedException();}}
static class Marshal {
    public static int SizeOf(Type type){return System.Runtime.InteropServices.Marshal.SizeOf(type);}
    public static object GetActiveObject(string name){throw new NotSupportedException();}
    public static int GetLastWin32Error(){return System.Runtime.InteropServices.Marshal.GetLastWin32Error();}
    public static bool IsComObject(object value){return false;}
    public static int ReleaseComObject(object value){return 0;}
}
static class Ui {
    public static string Facts(params string[] facts){return String.Join(" · ",facts.Where(f=>!String.IsNullOrWhiteSpace(f)));}
}
sealed class ProjectVault {
    public sealed class Version {public Dictionary<string,byte[]> Files=new Dictionary<string,byte[]>();}
}
sealed class OnlineOnlyException:IOException {public const string Words="online only";}
static class LocalText {
    public static void ValidateReport(string path){}
    public static string Identity(FileStream stream,string path){return "";}
    public static byte[] Bytes(FileStream file,int limit=128003){
        var all=new MemoryStream();file.CopyTo(all);return all.ToArray();
    }
    public static string Decode(byte[] data){return new UTF8Encoding(false,true).GetString(data);}
}
