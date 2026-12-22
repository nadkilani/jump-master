using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

// Publish all three files together. A second save never replaces an earlier update.
static class UpdateFiles {
    public static string Save(string parent,string topic,DeskSheet.Table table){
        if(table==null)throw new ArgumentNullException("table");
        if(table.Rows.Count==0)throw new ArgumentException("There are no results to save.","table");
        parent=Path.GetFullPath(parent);
        topic=Line(topic);
        if(topic=="")topic=table.CombinedFrom!=null?"Combined update":table.FromFile?"File summary":"Research update";
        var when=DateTime.Now;
        string name=Regex.Replace(DeskFiles.FileName(topic,when,""),"^Desks ","Update ").TrimEnd();
        string stage=Path.Combine(parent,".saving-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(stage);
        try{
            DeskFiles.SaveWorkbook(Path.Combine(stage,"Update.xlsx"),topic,table,when);
            DeskFiles.SavePresentation(Path.Combine(stage,"Update.pptx"),topic,table,when);
            File.WriteAllText(Path.Combine(stage,"Draft.txt"),Draft(topic,table),Encoding.UTF8);
            for(int n=1;;n++){
                string folder=Path.Combine(parent,n==1?name:name+" ("+n+")");
                if(Directory.Exists(folder) || File.Exists(folder))continue;
                try{
                    Directory.Move(stage,folder);
                    return folder;
                }catch(IOException){
                    if(!Directory.Exists(folder) && !File.Exists(folder))throw;
                }
            }
        }catch{
            try{Directory.Delete(stage,true);}
            catch(IOException){}
            catch(UnauthorizedAccessException){}
            throw;
        }
    }

    // Keep each field on one line, including the subject. Never shorten a source address.
    static string Line(string text,int limit=Int32.MaxValue){
        string value=Regex.Replace(DeskFiles.Clean(text),@"[\s\p{Cc}\u202a-\u202e\u2066-\u2069]+"," ").Trim();
        if(value.Length<=limit)return value;
        return DeskFiles.Clean(value.Substring(0,limit-1)).TrimEnd()+"\u2026";
    }

    static string Draft(string topic,DeskSheet.Table table){
        if(table.CombinedFrom!=null)return CombinedDraft(topic,table);
        var finished=table.Rows.Where(r=>r.Finished).ToList();
        int left=table.Rows.Count-finished.Count;
        var mail=new StringBuilder();
        mail.AppendLine("Subject: "+Line(topic,96)).AppendLine().AppendLine("Hi,").AppendLine();
        if(table.FromFile)
            mail.AppendLine("Here's a summary of the "+table.Rows.Count+(table.Rows.Count==1?" row":" rows")+" in the table.");
        else
            mail.AppendLine("Jump Master finished "+finished.Count+" of "+table.Rows.Count+
                (table.Rows.Count==1?" item.":" items."));
        mail.AppendLine();
        foreach(var row in finished.Take(4)){
            var facts=table.Columns.Zip(row.Cells,(column,cell)=>new {column,cell})
                .Where(f=>!String.IsNullOrWhiteSpace(f.cell)).Take(3)
                .Select(f=>Line(f.column)+" "+Line(f.cell,100));
            string result=String.Join(" | ",facts);
            if(result=="")result=Line(row.Notes,200);
            mail.AppendLine("- "+Line(row.Item,72)+" \u2013 "+(result==""?"No result reported.":result)+
                (row.Edited && !table.FromFile?" (edited by hand)":""));
            string source=Line(row.Source);
            if(source.Length>200)source="See the full source in the workbook.";
            if(source!="" || !table.FromFile)
                mail.AppendLine("  Source: "+(source==""?"No separate source listed.":source));
        }
        if(finished.Count>4)mail.AppendLine("The workbook lists the remaining results.");
        if(left>0){
            var pending=table.Rows.Where(r=>!r.Finished).Take(4).Select(r=>Line(r.Item,60));
            mail.AppendLine().AppendLine("Still incomplete \u2013 "+String.Join(", ",pending)+
                (left>4?" and "+(left-4)+" more":"")+".");
        }
        return mail.AppendLine().AppendLine(table.FromFile?"Please let me know if any of the entries need updating.":
            "Please check the results against the original sources before using them.").ToString();
    }

    // Every figure that differs, whole and with both sources: the reader decides, not the draft.
    static string CombinedDraft(string topic,DeskSheet.Table table){
        var mail=new StringBuilder();
        mail.AppendLine("Subject: "+Line(topic,96)).AppendLine().AppendLine("Hi,").AppendLine();
        mail.AppendLine("This update combines "+Line(table.CombinedFrom)+" with finished Jump Master browser research: "+
            table.Rows.Count+(table.Rows.Count==1?" item.":" items."));
        mail.AppendLine();
        if(table.Review.Count==0){
            mail.AppendLine(table.Compared==0?DeskSheet.Table.NothingCompared:"No differences found among the figures available from both sources.");
            foreach(var row in table.Rows.Take(4)){
                var values=table.Columns.Zip(row.Cells,(c,v)=>String.IsNullOrWhiteSpace(v)?"":Line(c)+" "+Line(v))
                    .Where(x=>x!="").Take(3);
                mail.AppendLine("- "+Line(row.Item)+" – "+String.Join(" | ",values)+" ("+Line(row.Outcome)+")");
            }
        }
        else{
            mail.AppendLine("Needs review \u2013 "+table.Review.Count+(table.Review.Count==1?" figure differs":" figures differ")+
                ". Both values are kept; neither has been chosen.");
            foreach(var line in table.Review)mail.AppendLine("- "+Line(line));
        }
        return mail.AppendLine().AppendLine("The workbook lists every item with both sources. "+
            "Please check the figures against their sources before using them.").ToString();
    }
}
