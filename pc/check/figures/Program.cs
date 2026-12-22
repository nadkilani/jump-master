using System;
using System.IO;
using System.IO.Packaging;
using System.Linq;
using System.Reflection;

// Runs every class here whose name ends in Checks, in a folder of its own. Prints one line for each
// failure and "figure rules: N checks passed" when all pass. C# 5, like the app.
static class Program {
    static int checks, failures;
    public static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }
    public static string Folder;
    // One part of a saved workbook or presentation, as its XML.
    public static string Part(string file,string part){
        using(var package=Package.Open(file,FileMode.Open,FileAccess.Read))
        using(var text=new StreamReader(package.GetPart(new Uri(part,UriKind.Relative)).GetStream()))return text.ReadToEnd();
    }
    static int Main(){
        Folder=Path.Combine(Path.GetTempPath(),"figure-rules-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Folder);
        try{
            foreach(var type in typeof(Program).Assembly.GetTypes().Where(t=>t.Name.EndsWith("Checks")).OrderBy(t=>t.Name))
                try{type.GetMethod("Run",BindingFlags.Public|BindingFlags.Static).Invoke(null,null);}
                catch(TargetInvocationException e){Expect(false,type.Name+" threw "+e.InnerException);}
        }finally{Directory.Delete(Folder,true);}
        if(failures==0)Console.WriteLine("figure rules: "+checks+" checks passed");
        return failures==0?0:1;
    }
}
