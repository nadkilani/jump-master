using System;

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
        foreach(var prefix in new[]{"AI"+"za","AQ"+".","sk-","something"})
            Expect(!KeyRules.ForAnother(Fake(prefix)) && KeyRules.NotForGoogle(Fake(prefix),names)==null,"may go to Google: "+prefix);
        Expect(KeyRules.NotForGoogle(null,names)==null && KeyRules.NotForGoogle("",names)==null,"no key, nothing to say");
    }

    static int Main(string[] args){
        names=args;
        OtherServices();
        if(failures>0)return 1;
        Console.WriteLine("key rules: "+checks+" checks passed");
        return 0;
    }
}
