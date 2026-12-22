"""Compile the same C# store the desktop ships. All writes stay in pytest's private folder."""
import os
from pathlib import Path
import subprocess

import pytest

PC = Path(__file__).resolve().parents[1]
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows account encryption")


def run_checks(tmp_path, checks, *sources):
    driver = tmp_path / "Driver.cs"
    driver.write_text("""
using System;
using System.IO;
using System.Linq;
class Driver {
    static void Expect(bool ok){if(!ok)throw new Exception("Assertion failed");}
    static void Main(){
        string folder=Environment.CurrentDirectory;
""" + checks + """
    }
}
""", encoding="utf-8")
    exe = tmp_path / "Test.exe"
    subprocess.run([str(CSC), "/nologo", "/r:System.Security.dll", "/r:System.Web.Extensions.dll",
                    "/out:" + str(exe), str(driver), str(PC / "features/workspace/Notebook.cs"),
                    str(PC / "features/workspace/Lessons.cs"),
                    str(PC / "features/workspace/ProjectVault.cs"),
                    str(PC / "features/workspace/FileHistory.cs"),
                    str(PC / "features/ParallelReviewWatcher.cs"),
                    str(PC / "features/workspace/Sources.cs"),
                    *(str(PC / "features/workspace" / f) for f in sources)],
                   check=True, timeout=30, cwd=tmp_path)
    subprocess.run([str(exe)], check=True, cwd=tmp_path, timeout=15)


def test_encrypted_recall_is_atomic_and_exclusive(tmp_path):
    run_checks(tmp_path, """
        var file=Path.Combine(folder,"workspace.dat");
        using(var b=new Notebook(folder)){
            var n=b.Save(null,"Weekly plan","secret sample");
            bool busy=false;
            try{using(var other=new Notebook(folder)){} }catch(IOException){busy=true;}
            Expect(busy);
            bool failed=false;
            using(var locked=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.Read)){
                try{b.Save(n,"Changed","blocked");}catch(IOException){failed=true;}
            }
            Expect(failed && b.Find("blocked").Count()==0);
        }
        var bytes=File.ReadAllBytes(file);
        Expect(!System.Text.Encoding.UTF8.GetString(bytes).Contains("secret sample"));
        using(var b=new Notebook(folder)){
            var n=b.Find("PLAN sample").Single();
            b.Remove(n);
            Expect(!b.Find("").Any());
            b.Save(null,"A","one");b.Save(null,"B","two");b.Remove(null);
        }
        using(var b=new Notebook(folder)){Expect(!b.Find("").Any());}
        File.WriteAllText(file,"broken");
        bool rejected=false;
        try{using(var b=new Notebook(folder)){} }catch(System.Security.Cryptography.CryptographicException){rejected=true;}
        Expect(rejected && File.ReadAllText(file)=="broken");
    """)

def test_restore_is_an_edit_and_stale_writes_are_rejected(tmp_path):
    run_checks(tmp_path, """
        using(var b=new Notebook(folder)){
            var n=b.Save(null,"Draft","first");
            var now=b.Save(n,"Revised","second");
            bool stale=false;
            try{b.Save(n,"Old","overwrite");}catch(InvalidOperationException){stale=true;}
            Expect(stale);
            var r=now.History.Single();
            now=b.Save(now,r.Title,r.Body,"Restored version 1");
            Expect(now.Number==3 && now.Body=="first" && now.History.First().Body=="second");
            for(int i=0;i<25;i++)now=b.Save(now,"Draft",i.ToString());
        }
        using(var b=new Notebook(folder)){
            var n=b.Find("Draft").Single();
            Expect(n.Number==28 && n.History.Count==20 && n.History.First().Body=="23");
            b.Remove(n);
            Expect(!b.Find("").Any());
        }
    """)

def test_extending_a_word_requires_the_original_line(tmp_path):
    run_checks(tmp_path, r"""
        foreach(var next in new[]{"Reports","PreReport","Report complete","Draft Report"}){
            var step=Notebook.Step.Learn("Report",next);
            Expect(step.WholeLine && step.Apply("Report","")==next);
            bool refused=false;
            try{step.Apply("Budget","");}catch(ArgumentException){refused=true;}
            Expect(refused);
        }
        Expect(Notebook.Step.Learn("Report","Header\r\nReport").Apply("Budget","")=="Header\r\nBudget");
        Expect(Notebook.Step.Learn("Report","Report\nFooter").Apply("Budget","")=="Budget\nFooter");
    """)


def test_demonstration_round_trip_and_safe_rehearsal(tmp_path):
    run_checks(tmp_path, r"""
        var l=new Notebook.Lesson{Name="Weekly"};
        var original="Client pending\r\nReport";
        var first="Client {{input}}\r\nReport";
        l.Steps.Add(Notebook.Step.Learn(original,first));
        l.Steps.Add(Notebook.Step.Learn(first,first+"\r\nFor review"));
        l.Steps.Add(Notebook.Step.Learn("Report","Summary"));
        using(var b=new Notebook(folder)){
            var active=b.Save(null,"Brief",original);
            b.RememberLesson(l);
            b.Save(active,"Brief","Another client");
        }
        using(var b=new Notebook(folder)){
            var saved=b.Recipes().Single();
            foreach(string client in new[]{"A","B"})
                Expect(saved.Rehearse(original,client)=="Client "+client+"\r\nSummary\r\nFor review");
            foreach(string text in new[]{original+"\r\n"+original,"Client pending","unrelated","Client pending\r\nReport overdue"}){
                bool refused=false;
                try{saved.Rehearse(text,"Test");}catch(ArgumentException){refused=true;}
                Expect(refused);
            }
            bool missing=false;
            try{saved.Rehearse(original,"");}catch(ArgumentException){missing=true;}
            Expect(missing && b.Find("").Single().Body=="Another client");
            b.ForgetLesson(saved.Name);
            Expect(!b.Recipes().Any());
        }
    """)

def test_review_recipe_steps_stops_at_first_failed_rule_and_never_applies_a_prefix(tmp_path):
    run_checks(tmp_path, r"""
        var recipe=new Notebook.Lesson{Name="Plan"};
        recipe.Steps.Add(Notebook.Step.Learn("Draft","Draft\nOwner {{input:owner}}"));
        recipe.Steps.Add(Notebook.Step.Learn("Draft","Final"));
        recipe.Steps.Add(Notebook.Step.Learn("Final","Final\nReady"));
        var fields=recipe.Fields().ToDictionary(key=>key,key=>"Maya");
        var good=recipe.ReviewSteps("Draft",fields);
        Expect(good.Count==3 && good.All(s=>s.Error==null));
        Expect(good[0].Before=="Draft" && good[0].After=="Draft\nOwner Maya");
        Expect(good[1].Before==good[0].After && good[1].After=="Final\nOwner Maya");
        Expect(good[2].Before==good[1].After && good[2].After=="Final\nOwner Maya\nReady");
        Expect(recipe.RehearseFields("Draft",fields)==good[2].After);
        foreach(string input in new[]{"Other","Draft\nDraft"}){
            var stopped=recipe.ReviewSteps(input,fields);
            Expect(stopped.Count==2 && stopped.Last().Before==input+"\nOwner Maya");
            Expect(stopped.Last().After==null && stopped.Last().Error.StartsWith("Step 2 stopped."));
            try{recipe.RehearseFields(input,fields);Expect(false);}
            catch(ArgumentException e){Expect(e.Message==stopped.Last().Error);}
        }
        var tooLong=recipe.ReviewSteps(new string('x',32000),fields);
        Expect(tooLong.Count==1 && tooLong[0].Error!=null && tooLong[0].After==null);
        Expect(!recipe.Describe().Contains("Maya"));
    """)


def test_recipe_named_fields_rehearse_without_carrying_values_into_exports(tmp_path):
    run_checks(tmp_path, r"""
        const string before="Draft";
        const string sample="Draft\r\nClient {{input:client}} due {{input:due_date}}";
        const string next="Draft\r\nFor {{input:client}} by {{input:due_date}}\r\nOwner {{input}}";
        var lesson=new Notebook.Lesson{Name="Follow up"};
        lesson.Steps.Add(Notebook.Step.Learn(before,sample));
        lesson.Steps.Add(Notebook.Step.Learn(sample,next));
        Expect(lesson.Fields().SequenceEqual(new[]{"{{input:client}}","{{input:due_date}}","{{input}}"}));
        var values=lesson.Fields().ToDictionary(key=>key,key=>key);
        Expect(lesson.RehearseFields(before,values)==next);
        values["{{input:client}}"]="A $1 {{input:due_date}}";
        values["{{input:due_date}}"]="Friday";
        values["{{input}}"]="Maya";
        string exported=RecipeFormat.Export(lesson);
        var copy=RecipeFormat.Parse(exported);
        Expect(copy.RehearseFields("Plan",values)=="Plan\r\nFor A $1 {{input:due_date}} by Friday\r\nOwner Maya");
        Expect(RecipeFormat.Export(copy)==exported && !exported.Contains("Maya"));
        values.Remove("{{input:due_date}}");
        try{copy.RehearseFields(before,values);Expect(false);}catch(ArgumentException){}
        try{copy.Rehearse(before,"Maya");Expect(false);}catch(ArgumentException){}
        var hint=EditorHint.Check(sample,0);
        Expect(sample.Substring(hint.Start,hint.Length)=="{{input:client}}");
        hint=EditorHint.Check(sample,hint.Start+hint.Length);
        Expect(sample.Substring(hint.Start,hint.Length)=="{{input:due_date}}");
        foreach(var invalid in new[]{"{{input:bad name}}","{{input:}}",
            String.Join(" ",Enumerable.Range(1,9).Select(i=>"{{input:x"+i+"}}"))}){
            var bad=new Notebook.Lesson();
            bad.Steps.Add(Notebook.Step.Learn("A","A\n"+invalid));
            try{bad.Fields();Expect(false);}catch(ArgumentException){}
        }
    ""","EditorHints.cs","RecipeFormat.cs")


def test_recipe_fields_can_match_existing_lines_without_appearing_in_the_output(tmp_path):
    run_checks(tmp_path, r"""
        const string from="Owner {{input:previous}}";
        const string to="Owner {{input:next}}";
        var lesson=new Notebook.Lesson{Name="Change owner"};
        lesson.Steps.Add(Notebook.Step.Learn(from,to));
        using(var store=new Notebook(folder)){store.RememberLesson(lesson);}
        using(var store=new Notebook(folder)){lesson=store.Recipes().Single();}
        var copy=RecipeFormat.Parse(RecipeFormat.Export(lesson));
        Expect(copy.Fields().SequenceEqual(new[]{"{{input:previous}}","{{input:next}}"}));
        var values=copy.Fields().ToDictionary(key=>key,key=>key);
        Expect(copy.RehearseFields(from,values)==to);
        values["{{input:previous}}"]="Maya";
        values["{{input:next}}"]="Ali";
        Expect(copy.RehearseFields("Plan\r\nOwner Maya",values)=="Plan\r\nOwner Ali");
        foreach(var text in new[]{from,"Owner Chen","Owner Maya\nOwner Maya",from+"\nOwner Maya"}){
            var failed=copy.ReviewSteps(text,values).Single();
            Expect(failed.Before==text && failed.Error!=null && failed.After==null);
        }
        var limit=new string('x',500);
        values["{{input:previous}}"]=limit;
        Expect(copy.RehearseFields("Owner "+limit,values)=="Owner Ali");
        values["{{input:previous}}"]=limit+"!";
        try{copy.RehearseFields("Owner "+limit,values);Expect(false);}
        catch(ArgumentException ex){Expect(ex.Message.Contains("500"));}
        values.Remove("{{input:previous}}");
        try{copy.RehearseFields(from,values);Expect(false);}catch(ArgumentException){}
        Expect(!RecipeFormat.Export(copy).Contains("Maya"));
        var clear=new Notebook.Lesson();
        clear.Steps.Add(Notebook.Step.Learn("Owner {{input}}","Unassigned"));
        Expect(clear.Rehearse("Owner Maya","Maya")=="Unassigned");
        foreach(var invalid in new[]{"{{input:bad name}}",
            String.Join(" ",Enumerable.Range(1,8).Select(i=>"{{input:x"+i+"}}"))}){
            var bad=new Notebook.Lesson();
            bad.Steps.Add(Notebook.Step.Learn(invalid,to));
            try{bad.Fields();Expect(false);}catch(ArgumentException){}
        }
    ""","RecipeFormat.cs")


def test_legacy_recipe_source_placeholders_remain_literal_after_reopen_and_export(tmp_path):
    run_checks(tmp_path, r"""
        var originals=new[]{"Owner {{input:old}}","Owner {{input:bad name}}",
            String.Join(" ",Enumerable.Range(1,9).Select(i=>"{{input:v"+i+"}}"))};
        using(var store=new Notebook(folder)){
            for(int i=0;i<originals.Length;i++){
                var text="[\"Jump Master text recipe 1\",\"Old "+i+"\",[[\"replace\",\""+
                    originals[i]+"\",\"Owner {{input:new}}\"]]]";
                var old=RecipeFormat.Parse(text);
                Expect(RecipeFormat.Export(old)==text);
                store.RememberLesson(old);
            }
        }
        using(var store=new Notebook(folder)){
            for(int i=0;i<originals.Length;i++){
                var saved=store.Recipes().Single(l=>l.Name=="Old "+i);
                foreach(var old in new[]{saved,RecipeFormat.Parse(RecipeFormat.Export(saved))}){
                    Expect(old.Fields().SequenceEqual(new[]{"{{input:new}}"}));
                    var values=old.Fields().ToDictionary(k=>k,k=>"Ali");
                    Expect(old.RehearseFields(originals[i],values)=="Owner Ali");
                    Expect(old.ReviewSteps("Owner Maya",values).Single().Error!=null);
                }
            }
        }
    ""","RecipeFormat.cs")


def test_coach_reasons_and_exact_replacement_spans(tmp_path):
    run_checks(tmp_path, r"""
        string body="Draft\r\nDraft\r\n  1.20 + 3 = 5\r\n2026-12-17 Friday\r\n{{input}}";
        var h=EditorHint.Check(body,0);
        Expect(h.Start==7 && h.Replacement=="" && h.Length==7);
        h=EditorHint.Check(body,h.Start+h.Length);
        Expect(h.Replacement=="4.20" && body.Substring(h.Start,h.Length)=="5");
        h=EditorHint.Check(body,h.Start+h.Length);
        Expect(h.Replacement=="Thursday" && body.Substring(h.Start,h.Length)=="Friday");
        h=EditorHint.Check(body,h.Start+h.Length);
        Expect(h.Replacement==null && body.Substring(h.Start,h.Length)=="{{input}}");
        Expect(EditorHint.Check("1.2 + 3 = 4.2\r\n2026-12-17 Thursday\r\n",0)==null);
        Expect(EditorHint.Check("1,200 + 1 = 100\r\n1++2=4\r\n=SUM(A1:A3)\r\n",0)==null);
        Expect(EditorHint.Check("\n\néééé\néééé",0).Start==7);
        Expect(EditorHint.Check("١ + ٣ = 5\n1\u00a0+ 3 = 7\nTitle\n  Title",0)==null);
        Expect(EditorHint.Check("{{input}} {{input}}",9).Start==10);
    ""","EditorHints.cs")


def test_coach_locates_pasted_totals_and_skips_ambiguous_ranges(tmp_path):
    run_checks(tmp_path, r"""
        const string header="Project\tHours\tCost\r\n";
        const string data="West\t2\t10.50\r\nEast\t3\t-2.25\r\n";
        const string body="Report\r\n"+header+data+"Total\t  6 \t 9.00 \r\nDone";
        var first=EditorHint.Check(body,0);
        Expect(first.Reason.Contains("Column 2") && first.Reason.Contains("lines 3 to 4"));
        Expect(first.Replacement=="5" && body.Substring(first.Start,first.Length)=="6");
        var second=EditorHint.Check(body,first.Start+first.Length);
        Expect(second.Replacement=="8.25" && body.Substring(second.Start,second.Length)=="9.00");
        Expect(EditorHint.Check(body,second.Start+second.Length)==null);
        var fixedText=body.Remove(second.Start,second.Length).Insert(second.Start,second.Replacement)
            .Remove(first.Start,first.Length).Insert(first.Start,first.Replacement);
        Expect(fixedText.EndsWith("Total\t  5 \t 8.25 \r\nDone") && EditorHint.Check(fixedText,0)==null);
        foreach(var cell in new[]{"","$20","1,200","=A1+A2","3%","1e3","12:00"})
            Expect(EditorHint.Check(header+data.Replace("10.50",cell)+"Total\t5\t0",0)==null);
        Expect(EditorHint.Check(header+data+"Total\t0\t0\nNext\t3\t2",0)==null);
        Expect(EditorHint.Check(header+data.Replace("West","Subtotal")+"Total\t0\t0",0)==null);
        Expect(EditorHint.Check(header+data.Replace("East\t3","East")+"Total\t0\t0",0)==null);
        Expect(EditorHint.Check("Team\tCount\nRed\t2\nRed\t2\nTotal\t4",0)==null);
        Expect(EditorHint.Check("Report\nReport",0).Replacement=="");
    ""","EditorHints.cs")


def test_blank_lines_and_later_edits_of_substituted_text(tmp_path):
    run_checks(tmp_path, r"""
        var steps=new Notebook.Lesson();
        steps.Steps.Add(Notebook.Step.Learn("A\r\n\r\nB","A\r\nHello {{input}}\r\nB"));
        steps.Steps.Add(Notebook.Step.Learn("Hello {{input}}","Dear {{input}}"));
        Expect(steps.Rehearse("A\r\n\r\nB","Ana")=="A\r\nDear Ana\r\nB");
        Expect(steps.Steps.Last().Apply("Hello Ana\r\nOther Hello {{input}}","Ana")==
            "Dear Ana\r\nOther Hello {{input}}");
    """)

def test_file_checkpoint_conflicts_locks_and_restore(tmp_path):
    run_checks(tmp_path, r"""
        var name=Path.Combine(folder,"report.md");
        File.WriteAllText(name,"Résumé\nA\n",new System.Text.UTF8Encoding(true));
        string id;var start=LocalText.Read(name,out id);
        var updated=LocalText.Encode("New\r\nline",start);
        Expect(updated[0]==239 && LocalText.Decode(updated)=="New\nline");
        using(var b=new Notebook(folder)){
            File.WriteAllText(name,"newer");
            bool refused=false;
            try{b.WriteChecked(name,id,start,updated);}catch(InvalidOperationException){refused=true;}
            Expect(refused && File.ReadAllText(name)=="newer" && !b.FileHistory().Any());
            File.WriteAllBytes(name,start);
            using(var held=File.OpenRead(name)){
                bool busy=false;
                try{b.WriteChecked(name,id,start,updated);}catch(IOException){busy=true;}
                Expect(busy);
            }
            b.WriteChecked(name,id,start,updated);
            Expect(File.ReadAllBytes(name).SequenceEqual(updated));
        }
        using(var b=new Notebook(folder)){
            var old=b.FileHistory().Single();
            b.WriteChecked(old.Path,old.Identity,old.After,old.Before);
            Expect(File.ReadAllBytes(name).SequenceEqual(start));
            Expect(b.FileHistory().Length==2);
            b.ClearFiles();
            Expect(b.FileHistory().Length==0);
        }
    """)

def test_refuses_hardlinks_and_unsupported_or_binary_files(tmp_path):
    (tmp_path/"safe.txt").write_bytes(b"sample")
    os.link(tmp_path/"safe.txt",tmp_path/"other.txt")
    (tmp_path/"binary.md").write_bytes(b"\0\0")
    (tmp_path/"large.txt").write_bytes(b"x"*130000)
    (tmp_path/"script.ps1").write_bytes(b"sample")
    run_checks(tmp_path, """
        foreach(var p in new[]{"safe.txt","other.txt","binary.md","large.txt","script.ps1"}){
            bool refused=false;
            try{LocalText.Read(Path.Combine(folder,p));}catch(IOException){refused=true;}
            Expect(refused);
        }
    """)


def test_save_copy_writes_utf8_once_and_preserves_a_competing_file(tmp_path):
    run_checks(tmp_path, r"""
        var path=Path.Combine(folder,"report.md");
        var text="First line\r\nR\u00e9sum\u00e9\n"+new string('\u4e2d',10000);
        LocalText.SaveCopy(path,text);
        Expect(LocalText.Decode(LocalText.Read(path))==text);
        Expect(File.ReadAllBytes(path).SequenceEqual(System.Text.Encoding.UTF8.GetBytes(text)));
        var raced=Path.Combine(folder,"raced.txt");
        LocalText.ValidatePath(raced,true);
        File.WriteAllText(raced,"another editor");
        foreach(var existing in new[]{raced,path}){
            try{LocalText.SaveCopy(existing,"overwrite");Expect(false);}catch(IOException){}
        }
        Expect(File.ReadAllText(raced)=="another editor" && File.ReadAllText(path)==text);
        var untouched=Path.Combine(folder,"empty.txt");
        foreach(var bad in new[]{"","  ","a\0b",new string('a',32001)}){
            try{LocalText.SaveCopy(untouched,bad);Expect(false);}catch(IOException){}
            Expect(!File.Exists(untouched));
        }
        var wrong=Path.Combine(folder,"wrong.exe");
        try{LocalText.SaveCopy(wrong,"sample");Expect(false);}catch(IOException){}
        Expect(!File.Exists(wrong));
    """)


def test_disk_failure_blocks_the_write_and_interruption_preserves_recovery_text(tmp_path):
    run_checks(tmp_path, """
        var name=Path.Combine(folder,"report.txt");
        File.WriteAllText(name,"original");
        string id;var before=LocalText.Read(name,out id);
        var after=LocalText.Encode("new report",before);
        using(var b=new Notebook(folder)){
            b.Save(null,"seed","seed");
            using(var held=File.OpenRead(Path.Combine(folder,"workspace.dat"))){
                bool locked=false;
                try{b.WriteChecked(name,id,before,after);}catch(IOException){locked=true;}
                Expect(locked && File.ReadAllText(name)=="original" && !b.FileHistory().Any());
            }
            b.WriteChecked(name,id,before,after);
        }
        File.WriteAllText(name,"new");
        using(var b=new Notebook(folder)){
            var item=b.FileHistory().Single();
            Expect(LocalText.Decode(item.Before)=="original");
            bool conflict=false;
            try{b.WriteChecked(name,item.Identity,item.After,item.Before);}catch(InvalidOperationException){conflict=true;}
            Expect(conflict && File.ReadAllText(name)=="new");
        }
    """)

def test_recall_is_explicit_refreshable_and_forgettable(tmp_path):
    run_checks(tmp_path, r"""
        string a=Path.Combine(folder,"group.md"),b=Path.Combine(folder,"other.txt");
        File.WriteAllText(a,"Budget\r\nMaya will review the brief.\r\nVenue booked.");
        File.WriteAllText(b,"Maya will review a different project.");
        using(var book=new Notebook(folder)){
            book.SetSources(new[]{a,a},100);
            int missed;
            var hits=SourceLine.Search(book.Sources(99),"group MAYA",false,out missed);
            Expect(hits.Length==1 && hits[0].Line==2 && hits[0].File==a);
            File.WriteAllText(a,"New version\nAction due now");
            Expect(SourceLine.Search(book.Sources(99),"Maya",false,out missed).Length==0);
            Expect(SourceLine.Search(book.Sources(99),"",true,out missed).Single().Text=="Action due now");
            Expect(!book.Sources(100).Any());
        }
        using(var book=new Notebook(folder)){
            Expect(!book.Sources(101).Any());
            book.SetSources(new[]{a,b},150);
            book.Unlink(a);
            Expect(book.Sources(110).Single()==b);
            int missed;
            var hits=SourceLine.Search(new[]{b,b+"missing"},"maya",false,out missed);
            Expect(hits.Length==1 && missed==1);
            Expect(File.ReadAllText(a).Contains("New version"));
        }
    """)

def test_forget_checkpoint_and_exact_path_preserve_other_history_and_files(tmp_path):
    run_checks(tmp_path, r"""
        var first=Path.Combine(folder,"draft.md");
        var second=Path.Combine(Directory.CreateDirectory("other").FullName,"draft.md");
        File.WriteAllText(first,"initial");
        File.WriteAllText(second,"other");
        using(var b=new Notebook(folder)){
            string id;
            for(int i=0;i<Notebook.FileHistoryLimit;i++){
                var path=i==1?second:first;
                var before=LocalText.Read(path,out id);
                b.WriteChecked(path,id,before,LocalText.Encode("value "+i,before));
            }
            var selected=b.FileHistory().Last();
            using(var locked=File.Open(Path.Combine(folder,"workspace.dat"),FileMode.Open,FileAccess.Read,FileShare.Read)){
                try{b.ForgetCheckpoint(selected,false);Expect(false);}catch(IOException){}
            }
            Expect(b.FileHistory().Length==Notebook.FileHistoryLimit);
            b.ForgetCheckpoint(selected,false);
            Expect(b.FileHistory().Length==Notebook.FileHistoryLimit-1);
            Expect(b.FileHistory().All(e=>LocalText.Decode(e.Before)!="initial"));
            try{b.ForgetCheckpoint(selected,true);Expect(false);}catch(InvalidOperationException){}
            var now=LocalText.Read(first,out id);
            b.WriteChecked(first,id,now,LocalText.Encode("fresh",now));
            b.ForgetCheckpoint(b.FileHistory().First(),true);
            Expect(File.ReadAllText(first)=="fresh" && File.ReadAllText(second)=="value 1");
        }
        using(var b=new Notebook(folder)){
            var kept=b.FileHistory().Single();
            Expect(kept.Path==second && LocalText.Decode(kept.Before)=="other");
            b.ForgetCheckpoint(kept,false);
            Expect(!b.FileHistory().Any());
        }
    """)


def test_replaced_file_and_full_checkpoint_undo(tmp_path):
    run_checks(tmp_path, """
        string name=Path.Combine(folder,"draft.md"),id;
        File.WriteAllText(name,"old");
        var bytes=LocalText.Read(name,out id);
        File.Move(name,name+".aside");
        File.WriteAllBytes(name,bytes);
        using(var b=new Notebook(folder)){
            bool rejected=false;
            try{b.WriteChecked(name,id,bytes,LocalText.Encode("unexpected",bytes));}
            catch(InvalidOperationException){rejected=true;}
            Expect(rejected && File.ReadAllText(name)=="old" && !b.FileHistory().Any());
            bytes=LocalText.Read(name,out id);
            for(int i=0;i<20;i++){
                var after=LocalText.Encode("text "+i,bytes);
                b.WriteChecked(name,id,bytes,after);bytes=after;
            }
            var last=b.FileHistory().First();
            b.WriteChecked(name,id,last.After,last.Before);
            Expect(File.ReadAllText(name)=="text 18" && b.FileHistory().Length==20);
        }
    """)

def test_recipe_exchange_round_trip_rejects_unexpected_operations(tmp_path):
    run_checks(tmp_path, r"""
        var l=new Notebook.Lesson{Name="Brief"};
        l.Steps.Add(Notebook.Step.Learn("Draft","Draft\r\nFor {{input}}"));
        var text=RecipeFormat.Export(l);
        Expect(RecipeFormat.Parse(text).Rehearse("Report","Sam")=="Report\r\nFor Sam");
        foreach(var change in new[]{text.Replace("append","run"),text.Replace("recipe 1","recipe 2"),
            text.Replace("Brief","bad\\nname"),text.Replace("Brief","bad\\u202ename"),
            "[]","{}",text+text,new string('x',32001)}){
            bool refused=false;
            try{RecipeFormat.Parse(change);}catch(Exception){refused=true;}
            Expect(refused);
        }
    ""","RecipeFormat.cs")


def test_large_recipe_file_joiner_and_literal_placeholder(tmp_path):
    run_checks(tmp_path, r"""
        var l=new Notebook.Lesson{Name="Brief"};
        string before=new string('a',17000), after=new string('b',17000)+"\ud83d\udc69\u200d\ud83d\udcbb";
        l.Steps.Add(Notebook.Step.Learn(before,after));
        string path=Path.Combine(folder,"example.txt");
        RecipeFormat.Write(path,l);
        Expect(RecipeFormat.Read(path).Rehearse(before,"")==after);
        bool refused=false;
        try{RecipeFormat.Write(path,l);}catch(IOException){refused=true;}
        Expect(refused);
        var step=Notebook.Step.Learn("{{input}}","Final");
        Expect(step.Apply("\n{{input}}\n","")=="\nFinal\n");
        Expect(step.Apply("\n \n"," ")=="\nFinal\n");
        File.WriteAllBytes(path,new byte[524289]);
        refused=false;
        try{RecipeFormat.Read(path);}catch(IOException){refused=true;}
        Expect(refused);
    ""","RecipeFormat.cs")


def test_recall_keeps_ranked_results_and_honors_cancellation(tmp_path):
    run_checks(tmp_path, r"""
        var file=Path.Combine(folder,"Team Review.txt");
        var entries=Enumerable.Repeat("Maya",200).Concat(Enumerable.Repeat("Review Maya",30))
            .Concat(new[]{"Team Maya review","Team MAYA review due","team maya review"});
        File.WriteAllText(file,"\r\n"+String.Join("\r",entries));
        int missed;
        var hits=SourceLine.Search(new[]{file},"review team Maya maya",false,out missed);
        Expect(missed==0 && hits.Length==20);
        Expect(hits.Take(3).All(h=>h.Score==3) && hits[0].Line==232);
        Expect(hits[3].Score==2 && hits[3].Line==202 && hits.Last().Line==218);
        Expect(SourceLine.Search(new[]{file},"team",true,out missed).Single().Line==233);
        File.WriteAllText(file,String.Join("\n",Enumerable.Repeat("Team Review",40)));
        hits=SourceLine.Search(new[]{file},"review team",false,out missed);
        Expect(hits.Length==20 && hits.Last().Line==20);
        bool stopped=false;
        try{SourceLine.Search(new[]{file},"team",false,out missed,new System.Threading.CancellationToken(true));}
        catch(OperationCanceledException){stopped=true;}
        Expect(stopped);
    """)


def test_recall_ranks_late_matches_and_distinguishes_duplicate_names(tmp_path):
    run_checks(tmp_path, r"""
        var a=Path.Combine(folder,"review.txt");
        var b=Path.Combine(Directory.CreateDirectory("second").FullName,"review.txt");
        File.WriteAllText(a,String.Join("\r",Enumerable.Repeat("Noise",25))+"\rReview first");
        File.WriteAllText(b,String.Join("\r",Enumerable.Repeat("Noise",25))+"\rReview second");
        int missed;
        var hits=SourceLine.Search(new[]{a,b},"review",false,out missed);
        Expect(hits.Length==40 && hits[0].Line==26 && hits[1].Line==26);
        Expect(hits[0].Caption!=hits[1].Caption);
        Expect(!SourceLine.Search(new[]{a},"noise first",false,out missed).Any());
    """)


def test_recall_checks_context_and_drafts_against_current_sources(tmp_path):
    run_checks(tmp_path, r"""
        var a=Path.Combine(folder,"status.txt");
        var b=Path.Combine(folder,"plan.md");
        const string original="Outside\nEarlier\r\n\rOwner Maya\nLater\nEnd\nOutside";
        File.WriteAllText(a,original);
        File.WriteAllText(b,"Owner Jay");
        int missed;
        var hits=SourceLine.Search(new[]{a,b},"owner",false,out missed);
        var hit=hits.Single(h=>h.File==a);
        Expect(hit.Context()=="  2   Earlier\r\n  3   \r\n> 4   Owner Maya\r\n  5   Later\r\n  6   End");
        var token=System.Threading.CancellationToken.None;
        Expect(SourceLine.Draft(new[]{hit},token)==hit.Caption+"\r\nOwner Maya");
        File.WriteAllText(a,original.Replace("Later","Never"));
        try{hit.Context();Expect(false);}catch(IOException){}
        try{SourceLine.Draft(hits,token);Expect(false);}catch(IOException){}
        File.Move(a,a+".old");
        File.WriteAllText(a,original);
        try{hit.Context();Expect(false);}catch(IOException){}
        File.Delete(b);
        try{SourceLine.Draft(new[]{hits.Single(h=>h.File==b)},token);Expect(false);}catch(IOException){}
    """)


def test_result_review_uses_original_lines_and_flags_unseen_figures(tmp_path):
    run_checks(tmp_path, r"""
        var source=new BriefEvidence("Status\r\n\rBudget 12.50\r\nBudget 12.50\nCut by 5%");
        var results=source.Review(" Budget 12.50  \nSpend 12.50\nCut by 50%\nLost -12.50");
        Expect(source.Numbered.Contains("3   Budget 12.50"));
        Expect(results.Contains("Line 3\r\nBudget 12.50") && !results.Contains("Line 4"));
        Expect(results.Contains("Check wording\r\nSpend 12.50"));
        Expect(results.Contains("New figure 50%") && results.Contains("New figure -12.50"));
        foreach(var amount in new[]{".5%","-.5%","\u2212.5%","+.5%"}){
            Expect(source.Review("Cut by "+amount).Contains("New figure "+amount));
            Expect(!new BriefEvidence("Cut by "+amount).Review("Raise by "+amount).Contains("New figure"));
        }
        Expect(!results.Contains("New figure 12.50"));
        Expect(source.Review("  \r\n")=="");
    ""","BriefEvidence.cs")


def test_team_evidence_filters_count_lines_without_matching_report_labels(tmp_path):
    run_checks(tmp_path, r"""
        var source=new BriefEvidence("New figure 20%\r\nBudget 40\r\nBudget 40");
        const string outputs="New figure 20%\n Budget 40  \n\nNew figure 40\nCost -10 and -10\nFrom 20% to 30%";
        int count;
        var figures=source.Review(outputs,BriefEvidence.Filter.NewFigures,out count);
        Expect(count==2 && figures.Contains("New figure -10") && figures.Contains("New figure 30%"));
        Expect(!figures.Contains("New figure 40") && !figures.Contains("New figure 20%"));
        Expect(figures.IndexOf("New figure -10")==figures.LastIndexOf("New figure -10"));
        var changed=source.Review(outputs,BriefEvidence.Filter.Changed,out count);
        Expect(count==3 && changed.Contains("New figure 40") && !changed.Contains("Budget 40"));
        var exact=source.Review(outputs,BriefEvidence.Filter.Matches,out count);
        Expect(count==2 && exact.Contains("Line 2\r\nBudget 40") && !exact.Contains("Check wording"));
        Expect(source.Review("Budget 40",BriefEvidence.Filter.NewFigures,out count)=="" && count==0);
        Expect(source.Review(outputs,BriefEvidence.Filter.All,out count)==source.Review(outputs) && count==5);
    ""","BriefEvidence.cs")
