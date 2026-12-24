using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;

// Scripted cases for the key rules (pc/features/KeyRules.cs). C# 5, like the app. The
// arguments are the service names from App.cs, in order, so a moved name fails here.
// Every key is made up: a service's prefix and one letter repeated.
// Prints one line per failure, and "key rules: N checks passed" when all pass.
static class Program {
    static int checks, failures;
    static string[] names;
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }
    static int At(string name){return Array.IndexOf(names,name);}
    static string Fake(string prefix){return prefix+new string('x',40);}

    static void OtherServices(){
        foreach(var c in new[]{new[]{"sk-"+"proj-","OpenAI"},new[]{"sk-"+"svcacct-","OpenAI"},new[]{"sk-"+"ant-","Anthropic"},
            new[]{"sk-"+"or-v1-","OpenRouter"},new[]{"vck"+"_","Vercel AI Gateway"}}){
            string key=Fake(c[0]), said=KeyRules.NotForGoogle(key,names);
            Expect(KeyRules.Vendor(key)==At(c[1]),"service of "+c[0]);
            Expect(KeyRules.ForAnother(key) && said!=null && said.StartsWith("This key is for "+c[1]+", not Google Gemini. It was not sent."),"kept from Google: "+c[0]);
            Expect(said!=null && !said.Contains("xxxx"),"the key is not in the text: "+c[0]);
        }
        // Gemini keys go to Google, and so does a shape nobody knows.
        foreach(var prefix in new[]{"AI"+"za","AQ"+".","something"})
            Expect(!KeyRules.ForAnother(Fake(prefix)) && KeyRules.NotForGoogle(Fake(prefix),names)==null,"may go to Google: "+prefix);
        // Not Gemini's, and no telling whose: kept from Google, and no service is guessed.
        foreach(var prefix in new[]{"sk-","sk-"+"admin-","gs"+"k_","\u201Csk-"}){
            string said=KeyRules.NotForGoogle(Fake(prefix),names);
            Expect(said!=null && said.StartsWith("This is not a Google Gemini key. It was not sent.") && !said.Contains("xxxx"),"kept from Google: "+prefix);
            Expect(!KeyRules.ForAnother(Fake(prefix)),"no service is guessed: "+prefix);
        }
        Expect(KeyRules.NotForGoogle(null,names)==null && KeyRules.NotForGoogle("",names)==null,"no key, nothing to say");
    }

    static void Around(){
        string key=Fake("AI"+"za");
        foreach(var copied in new[]{key,"\""+key+"\"","'"+key+"'","\u201C"+key+"\u201D","\u2018"+key+"\u2019","\u201E"+key+"\u201C","\u00AB\u00A0"+key+"\u00A0\u00BB",
            "`"+key+"`"," \t"+key+"\r\n","\r\n \" "+key+" \" \n","\uFEFF"+key+"\u200B","\""+key})
            Expect(KeyRules.Clean(copied)==key && KeyRules.Plain(KeyRules.Clean(copied)),"what is around a key goes: "+copied);
        Expect(KeyRules.Clean(null)=="" && KeyRules.Clean("")=="" && KeyRules.Clean(" \u201C\u201D ")=="","nothing but quotes is no key");
        Expect(KeyRules.Clean("a\"b c")=="a\"b c","what is inside a key stays");
        // A quoted key is still known by its service.
        Expect(KeyRules.ForAnother("\u201C"+Fake("sk-"+"proj-")+"\u201D"),"a quoted key of another service");
        // What a request header cannot carry is said, not sent.
        foreach(var odd in new[]{"\u201D","\u00E9","\u2013","\n","\u200B"}){
            string bad=key+odd+"xx";
            Expect(!KeyRules.Plain(bad) && KeyRules.NotForGoogle(bad,names)==KeyRules.NotPlain,"not plain: U+"+((int)odd[0]).ToString("X4"));
        }
        Expect(KeyRules.Plain("") && KeyRules.Plain(null) && KeyRules.Plain("aZ09-_.~!"),"plain");
    }

    static void TwoKeysInOneVisit(){
        int openAi=At("OpenAI"), gemini=At("Google Gemini"), custom=At("Custom server");
        string first=Fake("sk-"+"proj-"), second=Fake("AI"+"za");
        Func<UnsavedServices> open=delegate{
            var keys=new string[names.Length];keys[gemini]="saved-gemini";
            var models=new string[names.Length];for(int i=0;i<models.Length;i++)models[i]="m";
            return new UnsavedServices(gemini,models,keys,new string[names.Length]);
        };
        // Nothing typed: only the chosen service is written, as before.
        var u=open();
        u.Selected(openAi);
        Expect(String.Join(",",u.ToSave())==openAi.ToString(),"an untouched service is not written");
        u.Selected(gemini);
        // An OpenAI key, then the service switched to Gemini and its key, then Save.
        u.Keys[openAi]=first;u.Keys[gemini]=second;
        Expect(String.Join(",",u.ToSave())==gemini+","+openAi && u.Keys[openAi]==first && u.Keys[gemini]==second,"both keys are saved");
        // A custom server's address is written with its key, never one without the other.
        u=open();u.Addresses[custom]="https://gw.example.com/v1";u.Keys[custom]="made-up";
        Expect(u.ToSave().Contains(custom) && u.Addresses[custom]=="https://gw.example.com/v1","the address goes with its key");
        // A key typed for one address is not kept when the saved address is put back. Another spelling is no other address.
        Func<string,string> normal=a=>(a??"").Trim().TrimEnd('/');
        var saved=new string[names.Length];saved[custom]="https://a.example.com/v1";
        u=new UnsavedServices(custom,new string[names.Length],new string[names.Length],saved);
        Expect(!u.Readdressed(custom,"https://a.example.com/v1/",normal),"a slash at the end is no other address");
        Expect(u.Readdressed(custom,"https://b.example.com/v1",normal) && u.Addresses[custom]=="https://b.example.com/v1","another address");
        Expect(u.Readdressed(custom,"https://a.example.com/v1",normal),"the saved address put back is another address than the one before");
        // An OpenAI key pasted over a Gemini key typed just before: both stay, each at its service.
        u=open();u.Keys[gemini]=second;u.Move(gemini,openAi,first);
        Expect(u.Keys[gemini]==second && u.Keys[openAi]==first,"a pasted key moves, the one before it stays");
        // Typed letter by letter: the letters before it was known are not left as the Gemini key.
        u=open();u.Keys[gemini]=first.Substring(0,19);u.Move(gemini,openAi,first);
        Expect(u.Keys[gemini]=="saved-gemini" && !u.Changed(gemini) && u.Keys[openAi]==first,"the start of a typed key is not kept for the wrong service");
    }

    // Save stops at a service with a problem and shows it: tasks keep the service that was chosen.
    static void SaveKeepsTheChosenService(){
        int gemini=At("Google Gemini"), vercel=At("Vercel AI Gateway"), openAi=At("OpenAI");
        var u=new UnsavedServices(0,new string[names.Length],new string[names.Length],new string[names.Length]);
        Expect(u.Chosen==0 && u.Shown==0,"the saved service");
        u.Selected(vercel);u.Keys[vercel]="made-up";u.Selected(gemini);
        Expect(u.Problem(gemini,"Enter the model name.",names)=="Enter the model name.","a problem at the chosen service");
        Expect(u.Problem(vercel,"Enter the model name.",names)=="Enter the model name. This is for Vercel AI Gateway. Your tasks will use Google Gemini.","a problem at another service");
        u.Shown=vercel;u.Selected(vercel);
        Expect(u.Chosen==gemini && u.ToSave()[0]==gemini && u.ToSave().Contains(vercel),"tasks keep the chosen service");
        // Not a dead end: the note names both, and the shown one can be taken although the list is on it already.
        string note=u.TasksNote(names);
        Expect(note.Contains("Your tasks will use Google Gemini.") && note.Contains("To use Vercel AI Gateway"),"the note while they differ");
        u.Selected(vercel);
        Expect(u.Chosen==gemini && u.TasksNote(names)!="","the list alone cannot say it");
        u.UseShown();
        Expect(u.Chosen==vercel && u.ToSave()[0]==vercel && u.TasksNote(names)=="","the shown service taken, and the note gone");
        u.Selected(openAi);
        Expect(u.Chosen==openAi,"another service picked afterwards");
        u.Selected(vercel);
        Expect(u.Chosen==vercel,"the same service picked by the person");
    }

    static void NotSaved(){
        Expect(KeyRules.NotSaved(true)==null && KeyRules.SavedStatus(true)=="Key saved on this PC","a saved key");
        Expect(KeyRules.SavedStatus(false)=="Key not saved" && (KeyRules.NotSaved(false)??"").Contains("it was not saved"),"a key that was not saved is said");
    }

    static void ModelTest(){
        foreach(string name in names){
            string note=ModelTestRules.Note(At(name),names);
            bool here=name=="Ollama" || name=="LM Studio", none=name=="Offline demo" || name=="Local commands";
            Expect(note.Contains(" on this PC")==here,"where the model test goes: "+name);
            Expect(note.Contains("It may use a few tokens.")==(!here && !none),"what the model test costs: "+name);
            Expect(none || name=="Custom server" || note.Contains(" to "+name),"the service is named: "+name);
        }
        Expect(ModelTestRules.Note(At("Custom server"),names).Contains("your custom server"),"a custom server");
        Expect(ModelTestRules.Note(-1,names)=="","no service chosen");
    }

    // A disk with no room left, as Linux can play it: this process may not write past `most` bytes of a file.
    [StructLayout(LayoutKind.Sequential)] struct Limit {public ulong Now, Most;}
    [DllImport("libc",SetLastError=true)] static extern int setrlimit(int what,ref Limit limit);
    [DllImport("libc")] static extern IntPtr signal(int number,IntPtr handler);
    static void NoRoomPast(ulong most){
        signal(25,new IntPtr(1));   // SIGXFSZ ignored: the write fails with an error, as on a full disk
        var limit=new Limit{Now=most,Most=UInt64.MaxValue};
        if(setrlimit(1,ref limit)!=0)throw new InvalidOperationException("setrlimit "+Marshal.GetLastWin32Error());
    }
    static void AFailedSaveKeepsTheOldFile(){
        string folder=Path.Combine(Path.GetTempPath(),"jm-keys-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try{
            string path=Path.Combine(folder,"settings.dat");
            byte[] first=Enumerable.Repeat((byte)1,5000).ToArray(), second=Enumerable.Repeat((byte)2,9000).ToArray();
            SettingsFile.Write(path,first);
            Expect(File.ReadAllBytes(path).SequenceEqual(first),"the first save");
            SettingsFile.Write(path,second);
            Expect(File.ReadAllBytes(path).SequenceEqual(second) && Directory.GetFiles(folder).Length==1,"a save over an old file, with nothing left beside it");
            bool failed=false;
            NoRoomPast(4096);
            try{SettingsFile.Write(path,first);}catch(Exception){failed=true;}finally{NoRoomPast(UInt64.MaxValue);}
            Expect(failed,"a full disk is reported");
            Expect(File.ReadAllBytes(path).SequenceEqual(second),"a full disk keeps the old settings");
            Expect(Directory.GetFiles(folder).Length==1,"a full disk leaves no file behind");
            // The new file cannot take the place: a folder has that name.
            string taken=Path.Combine(folder,"taken");Directory.CreateDirectory(taken);
            failed=false;
            try{SettingsFile.Write(taken,first);}catch(IOException){failed=true;}
            Expect(failed && Directory.GetFiles(folder).Length==1,"a file that cannot take its place is removed");
        }finally{Directory.Delete(folder,true);}
    }

    static void LeftOversAtStart(){
        string folder=Path.Combine(Path.GetTempPath(),"jm-keys-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try{
            string path=Path.Combine(folder,"settings.dat"), backup=path+".previous";
            string temp=path+"."+Guid.NewGuid().ToString("N"), older=path+"."+Guid.NewGuid().ToString("N")+".previous", oldest=path+"."+Guid.NewGuid().ToString("N")+".previous";
            Action<string,string> put=(name,text)=>File.WriteAllText(name,text);
            Func<string> files=()=>String.Join(" ",Directory.GetFiles(folder).Select(f=>Path.GetFileName(f)).OrderBy(f=>f,StringComparer.Ordinal));
            // A folder that is not there yet, and an empty one.
            SettingsFile.Recover(Path.Combine(folder,"none","settings.dat"));SettingsFile.Recover(path);
            Expect(files()=="","nothing to do");
            // Settings are there: every left-over goes, and nothing else in the folder.
            foreach(string name in new[]{path,backup,temp,older})put(name,name==path?"now":"old");
            string[] others={"routines.dat","settings.dat.bak","settings.dat.1234","settings.dat.previous.txt","my settings.dat.previous","workspace.dat."+Guid.NewGuid().ToString("N")};
            foreach(string name in others)put(Path.Combine(folder,name),"kept");
            SettingsFile.Recover(path);
            Expect(File.ReadAllText(path)=="now" && files()==String.Join(" ",others.Concat(new[]{"settings.dat"}).OrderBy(f=>f,StringComparer.Ordinal)),"left-overs go and other files stay: "+files());
            foreach(string name in others)File.Delete(Path.Combine(folder,name));
            // Stopped in the middle of a save: the backup is put back, not an unfinished new file.
            File.Delete(path);put(backup,"before");put(temp,"unfini");put(older,"older");File.SetLastWriteTimeUtc(older,DateTime.UtcNow.AddDays(-1));
            SettingsFile.Recover(path);
            Expect(files()=="settings.dat" && File.ReadAllText(path)=="before","the backup comes back: "+files());
            // The same from a version that named each backup anew: the newest one.
            File.Delete(path);put(oldest,"oldest");put(older,"older");File.SetLastWriteTimeUtc(oldest,DateTime.UtcNow.AddDays(-2));
            SettingsFile.Recover(path);
            Expect(files()=="settings.dat" && File.ReadAllText(path)=="older","an older version's backup comes back: "+files());
            // A save takes away a backup that a lock kept at the save before.
            put(backup,"a key cleared since");
            SettingsFile.Write(path,new byte[]{1,2});
            Expect(files()=="settings.dat" && File.ReadAllBytes(path).Length==2,"a save removes an old backup: "+files());
            // A backup that cannot be removed (here a folder has its name) neither stops a save nor a start.
            Directory.CreateDirectory(backup);
            SettingsFile.Write(path,new byte[]{1,2,3});SettingsFile.Recover(path);
            Expect(files()=="settings.dat" && File.ReadAllBytes(path).Length==3,"a backup that stays: "+files());
        }finally{Directory.Delete(folder,true);}
    }

    static int Main(string[] args){
        names=args;
        OtherServices();
        Around();
        TwoKeysInOneVisit();
        SaveKeepsTheChosenService();
        NotSaved();
        ModelTest();
        if(RuntimeInformation.IsOSPlatform(OSPlatform.Linux))AFailedSaveKeepsTheOldFile();
        LeftOversAtStart();
        if(failures>0)return 1;
        Console.WriteLine("key rules: "+checks+" checks passed");
        return 0;
    }
}
