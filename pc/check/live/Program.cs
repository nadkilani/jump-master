using System;
using System.IO;

// Runs the Live voice, Drive and Whole desktop cases (pc/features/LiveRuleChecks.cs)
// on any OS. With a path argument, that PCM WAV file is also fed through the WAV
// microphone into the null speaker. Prints one line per failure and
// "live rules: N checks passed" when all pass. C# 5, like the app.
static class Program {
    static int checks, failures;
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }
    static int Main(string[] args){
        LiveRuleChecks.Run(Expect);
        StepWordChecks.Run(Expect);
        if(args.Length>0){
            int chunks=0;long bytes=0;
            using(var mic=WavMicrophone.FromFile(args[0],false)){
                var voice=new LiveVoice(new NullSpeaker(),()=>0);
                mic.Start(c=>{chunks++;bytes+=c.Length;voice.Play(c);},why=>Expect(false,"the WAV file failed: "+why));
                voice.Interrupt();
                Expect(chunks>0 && voice.Clock.Queued==0 && voice.Clock.Dropped==chunks,"the WAV file played and was dropped");
            }
            Console.WriteLine(Path.GetFileName(args[0])+": "+chunks+" chunks, "+(bytes*1000/LivePcm.BytesPerSecond)+" ms");
        }
        if(failures>0){Console.WriteLine("live rules: "+failures+" of "+checks+" checks failed");return 1;}
        Console.WriteLine("live rules: "+checks+" checks passed");
        return 0;
    }
}
