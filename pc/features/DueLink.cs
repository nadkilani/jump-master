using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;

// The calendar link behind Due this week: the only code that holds it. It is saved with the
// service keys (settings.dat, encrypted for this Windows user), never shown or logged, and
// leaves the app in one place: the read below, where it goes to its own site.
partial class Desktop {
    public partial class Profile { public string DueLink=""; }
    string DueLinkNow{get{return cfg.DueLink??"";}}
    Process dueReader;

    void Init_DueLink(){
        AppClosing+=delegate{var p=dueReader;if(p!=null)Kill(p);};
    }

    // Save the link, or with "" remove it. False when it could not be written: then nothing changed.
    bool SaveDueLink(string link){
        string before=cfg.DueLink;
        cfg.DueLink=link;
        if(SaveProfile())return true;
        cfg.DueLink=before;
        return false;
    }

    // The feed behind the link, read by the worker's Python (pc/freefall_pc/calendar_link.py),
    // which gets the link on its input: a command line can be seen by other programs.
    // Throws a FeedException with words for the person.
    Task<string> FetchCalendar(string link){
        return Task.Run(async delegate{
            string runtime=Path.Combine(Root,"runtime");
            using(var p=Process.Start(new ProcessStartInfo(Path.Combine(runtime,"python.exe"),"-I -B -m freefall_pc.calendar_link"){
                UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=runtime,RedirectStandardInput=true,
                RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8})){
                dueReader=p;
                try{
                    var output=p.StandardOutput.ReadToEndAsync();
                    var errors=p.StandardError.ReadToEndAsync();
                    var bytes=Encoding.UTF8.GetBytes(link+"\n");
                    p.StandardInput.BaseStream.Write(bytes,0,bytes.Length);p.StandardInput.Close();
                    if(await Task.WhenAny(output,Task.Delay(TimeSpan.FromSeconds(45)))!=output)throw new FeedException("The site took too long to answer.");
                    await errors;
                    string said=output.Result;
                    int end=said.IndexOf('\n');
                    string first=end<0?"":said.Substring(0,end).TrimEnd('\r');
                    if(first=="ok")return said.Substring(end+1);
                    throw new FeedException(first.StartsWith("error ",StringComparison.Ordinal)?first.Substring(6):"The calendar could not be read.");
                }finally{
                    dueReader=null;
                    try{Kill(p);}catch(System.ComponentModel.Win32Exception){}   // it was just ending
                }
            }
        });
    }
}
