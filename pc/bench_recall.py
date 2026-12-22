"""Compare warm project searches on the same synthetic 30-file corpus on Windows.

Run this script with the path to a checkout to compare another revision.
Compare the digests before interpreting timings. Measures search, not WPF.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


DRIVER = r"""
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;

class Benchmark {
    static void Main(){
        var paths=Enumerable.Range(1,30).Select(i=>Path.GetFullPath("review"+i+".txt")).ToArray();
        foreach(string path in paths)
            File.WriteAllText(path,String.Concat(Enumerable.Repeat("Owner Maya pending\nOther notes\n",1000))+"Review pending\n");
        foreach(var query in new[]{"Maya","review","missing",""}){
            var samples=new long[11];
            string digest="";
            for(int i=-2;i<samples.Length;i++){
                int missed;
                var clock=Stopwatch.StartNew();
                var hits=SourceLine.Search(paths,query,query=="",out missed);
                clock.Stop();
                if(i>=0)samples[i]=clock.ElapsedTicks;
                if(missed!=0)throw new Exception("Could not read the fixtures");
                var report=String.Join(";",hits.Select(h=>h.Caption+"/"+h.Score+"/"+h.Text));
                using(var sha=SHA256.Create()){
                    var hash=BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(report))).Replace("-","");
                    if(digest!="" && digest!=hash)throw new Exception("Search results changed across runs");
                    digest=hash;
                }
            }
            Array.Sort(samples);
            Console.WriteLine("{0,-11} {1,7:0.00} ms  {2}",query==""?"follow-ups":query,
                1000.0*samples[samples.Length/2]/Stopwatch.Frequency,digest);
        }
    }
}
"""


def bench(root):
    source = root.resolve() / "pc/features/workspace"
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory() as folder:
        driver = Path(folder) / "Benchmark.cs"
        driver.write_text(DRIVER, encoding="utf-8")
        files = ["Notebook.cs", "Lessons.cs", "FileHistory.cs", "Sources.cs",
                 "../ParallelReviewWatcher.cs"]
        subprocess.run([compiler, "/nologo", "/optimize+", "/nowarn:0649", "/r:System.Security.dll",
                        "/r:System.Web.Extensions.dll", driver, *(source / f for f in files)],
                       cwd=folder, check=True, timeout=30)
        subprocess.run([driver.with_suffix(".exe")], cwd=folder, check=True, timeout=120)


if __name__ == "__main__":
    bench(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
