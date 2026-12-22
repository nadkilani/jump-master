using System;
using System.IO;
using System.Linq;
using System.Threading;

// A watched report compares whole values and shows the text around the first difference.
static class WatchChecks {
    static string Watch(string name,Action<string> first,Action<string> second,out ReportWatch watch){
        string path=Path.Combine(Program.Folder,name);
        watch=new ReportWatch(path);
        first(path);watch.Poll(CancellationToken.None);watch.Poll(CancellationToken.None);
        File.Delete(path);
        second(path);watch.Poll(CancellationToken.None);
        return watch.Poll(CancellationToken.None);
    }
    static Action<string> Book(string cell){
        return path=>{
            var table=new DeskSheet.Table{Columns=new[]{"Comment"}};
            table.Rows.Add(new DeskSheet.Row{Item="A",Cells=new[]{cell}});
            DeskFiles.SaveWorkbook(path,"Report",table,new DateTime(2026,1,1));
        };
    }
    // The same workbook with a formula in B2, which the app never writes itself.
    static Action<string> Formula(string formula,string value){
        return path=>{
            Book("cell")(path);
            using(var file=System.IO.Packaging.Package.Open(path,FileMode.Open,FileAccess.ReadWrite)){
                var part=file.GetPart(new Uri("/xl/worksheets/sheet1.xml",UriKind.Relative));
                string xml;
                using(var read=new StreamReader(part.GetStream(FileMode.Open,FileAccess.Read)))xml=read.ReadToEnd();
                xml=System.Text.RegularExpressions.Regex.Replace(xml,"<c r=\"B2\".*?</c>","<c r=\"B2\"><f>"+formula+"</f><v>"+value+"</v></c>");
                using(var write=new StreamWriter(part.GetStream(FileMode.Create,FileAccess.Write)))write.Write(xml);
            }
        };
    }
    static Action<string> Text(string line){return path=>File.WriteAllText(path,"h\n"+line+"\n");}
    // The two halves of the one change shown.
    static void Shows(string what,ReportWatch watch,string old,string now){
        var change=watch.Changes.Count==1?watch.Changes[0].Value:"";
        var halves=change.Split(new[]{"  \u2192  "},StringSplitOptions.None);
        Program.Expect(watch.Headline=="1 changed" && halves.Length==2 && halves[0].Contains(old) && halves[1].Contains(now) && !halves[1].Contains(old) && halves.All(h=>h.Length<=150),
            what+": "+watch.Headline+" / "+change);
    }
    public static void Run(){
        ReportWatch watch;
        string far=new string('n',310), row=String.Join(",",Enumerable.Range(0,60).Select(i=>"v"+i));
        Watch("far.xlsx",Book(far+"approved 100"),Book(far+"approved 900"),out watch);
        Shows("an Excel edit past character 300",watch,"approved 100","approved 900");
        Watch("cut.xlsx",Book(far+"approved 100"),Book(far),out watch);
        Program.Expect(watch.Headline=="1 changed" && watch.Changes[0].Value.Contains("approved 100  \u2192  "),"text removed past character 300: "+watch.Headline);
        string sum=String.Join("+",Enumerable.Range(1,200).Select(i=>"A"+i));
        Watch("formula.xlsx",Formula(sum+"+B7","5"),Formula(sum+"+B8","5"),out watch);
        Shows("a formula edit past character 500",watch,"+A200+B7   5","+A200+B8   5");
        Watch("far.csv",Text(row+",100"),Text(row+",900"),out watch);
        Shows("a CSV edit past character 140",watch,"v59,100","v59,900");
        Watch("near.csv",Text("Price,13"),Text("Price,18"),out watch);
        Program.Expect(watch.Changes[0].Value=="Price,13  \u2192  Price,18","a short line is shown whole: "+watch.Changes[0].Value);
        Watch("early.csv",Text("Price 13,"+row),Text("Price 18,"+row),out watch);
        Program.Expect(watch.Changes[0].Value.StartsWith("Price 13,v0") && watch.Changes[0].Value.Contains("\u2192  Price 18,v0"),"an early edit starts at the start: "+watch.Changes[0].Value);
        // A pair of characters that make one emoji is never cut in two.
        string faces=String.Concat(Enumerable.Repeat("\ud83d\ude00",100));
        Watch("faces.csv",Text(faces+"x1"),Text(faces+"x2"),out watch);
        Shows("an edit after emoji",watch,"\ud83d\ude00x1","\ud83d\ude00x2");
        Watch("faces.csv",Text("a"+faces+"x1"),Text("a"+faces+"x2"),out watch);
        Shows("an edit after emoji, one along",watch,"\ud83d\ude00x1","\ud83d\ude00x2");
        Program.Expect(DeskFiles.Clean(watch.Changes[0].Value)==watch.Changes[0].Value,"an emoji was cut in two: "+watch.Changes[0].Value);
        // An edit nobody can see is named, not shown as two equal halves.
        Watch("space.csv",Text("A\t12"),Text("A 12"),out watch);
        Program.Expect(watch.Changes[0].Value.StartsWith("Only spaces or hidden characters changed"),"an edit in spacing: "+watch.Changes[0].Value);
        string same=Watch("same.xlsx",Book(far+"approved 100"),Book(far+"approved 100"),out watch);
        Program.Expect(watch.Reviews==1 || same.Contains("No visible text changes"),"a report that did not change: "+same);
    }
}
