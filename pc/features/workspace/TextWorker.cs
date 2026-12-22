using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

// Each job gets one JSON request over a pipe. No file arguments, shell,
// credentials, desktop session or shared conversation. Only the explicit
// notes mode needs access to the user's installed ChatGPT plan CLI.
sealed class TextWorker {
    Process child;
    public bool Stopped {get;private set;}
    public void Stop(){
        Stopped=true;
        try{if(child!=null && !child.HasExited)child.Kill();}
        catch(InvalidOperationException){}
        catch(System.ComponentModel.Win32Exception){}
    }
    public Task<string> Run(string runtime,object job,int milliseconds){
        return RunPipe(runtime,job,milliseconds,false);
    }
    public Task<string> RunNotes(string runtime,string notes){
        return RunPipe(runtime,new {notes=notes},100000,true);
    }
    async Task<string> RunPipe(string runtime,object job,int milliseconds,bool notes){
        if(child!=null || Stopped)throw new InvalidOperationException();
        var json=new JavaScriptSerializer();
        var bytes=Encoding.UTF8.GetBytes(json.Serialize(job)+"\n");
        var start=new ProcessStartInfo(Path.Combine(runtime,"python.exe"),
            notes?"-I -B bridge.py --notes":@"-I -B freefall_pc\team_text.py"){
            WorkingDirectory=runtime,UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardOutputEncoding=Encoding.UTF8};
        start.EnvironmentVariables.Clear();
        foreach(var name in new[]{"SystemRoot","WINDIR","TEMP","TMP"})
            if(Environment.GetEnvironmentVariable(name)!=null)start.EnvironmentVariables[name]=Environment.GetEnvironmentVariable(name);
        if(notes)foreach(var name in new[]{"USERPROFILE","LOCALAPPDATA","APPDATA","PATH","ProgramFiles","ProgramData"})
            if(Environment.GetEnvironmentVariable(name)!=null)start.EnvironmentVariables[name]=Environment.GetEnvironmentVariable(name);
        child=Process.Start(start);
        try{
            var output=child.StandardOutput.ReadToEndAsync();
            var errors=child.StandardError.ReadToEndAsync();
            var process=child;
            var exit=Task.Run(delegate{
                try{
                    process.StandardInput.BaseStream.Write(bytes,0,bytes.Length);
                    process.StandardInput.Close();
                }catch(IOException){}
                process.WaitForExit();
            });
            if(await Task.WhenAny(exit,Task.Delay(milliseconds))!=exit){
                Stop();
                if(await Task.WhenAny(exit,Task.Delay(2000))!=exit)throw new TimeoutException();
            }
            await exit;
            await errors;
            var line=await output;
            if(Stopped || child.ExitCode!=0)throw new InvalidOperationException();
            return json.Deserialize<System.Collections.Generic.Dictionary<string,string>>(line)["result"];
        }finally{
            if(!child.HasExited)Stop();
            child.Dispose();child=null;
        }
    }
}
