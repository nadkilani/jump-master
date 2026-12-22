using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// A local table and the finished Desks research as one update. Items and facts line up by
// name. A figure the two give differently keeps both values, each with where it came from,
// and is flagged for review: nothing picks a winner. What does not fit is refused, never cut.
static class UpdateCombine {
    public const string Research="browser research";
    const int MostRows=20, ItemChars=90, CellChars=260, SourceChars=1200, NotesChars=320, LabelChars=40;

    // Combined, for the review dialog and UpdateFiles.Save. Throws InvalidDataException with words for the person.
    public static DeskSheet.Table Combine(DeskSheet.Table file,string fileName,DeskSheet.Table research){
        CheckResearch(research);
        if(file==null || !file.FromFile || file.Rows.Count==0)throw new InvalidDataException("Choose a CSV or TSV file with at least 1 item.");
        string label=Words(fileName);
        if(label=="" || label.Length>LabelChars || label.Equals(Research,StringComparison.OrdinalIgnoreCase))label="Your file";
        var fileRows=ByItem(file,"the file");
        var deskRows=ByItem(research,"the research");

        var columns=new List<string>(file.Columns);
        foreach(var c in research.Columns)if(!columns.Any(x=>SameFigure(x,c)))columns.Add(c);
        int shared=file.Columns.Count(c=>research.Columns.Any(r=>SameFigure(r,c)));
        if(shared==0)throw new InvalidDataException("No fact is named the same in the file and the research ("+
            String.Join(", ",research.Columns)+"). Rename a column to match, then try again.");
        if(columns.Count>DeskSheet.MostColumns)throw new InvalidDataException("Together the file and the research have "+columns.Count+
            " different facts. Combine up to "+DeskSheet.MostColumns+": give matching facts the same name or remove some columns.");
        var items=fileRows.Keys.Concat(deskRows.Keys.Where(k=>!fileRows.ContainsKey(k))).ToList();
        if(items.Count>MostRows)throw new InvalidDataException("Together there are "+items.Count+" items. Combine up to "+MostRows+".");

        var table=new DeskSheet.Table{ItemHeading=file.ItemHeading,Columns=columns.ToArray(),CombinedFrom=label};
        foreach(string key in items){
            DeskSheet.Row a=fileRows.ContainsKey(key)?fileRows[key]:null, b=deskRows.ContainsKey(key)?deskRows[key]:null;
            var row=new DeskSheet.Row{Item=(a??b).Item,Finished=true,Cells=new string[columns.Count]};
            int differ=0, agree=0;
            for(int c=0;c<columns.Count;c++){
                string x=Value(file,a,columns[c]), y=Value(research,b,columns[c]);
                if(x=="" || y==""){
                    // Named only where the other side has the fact too but did not give it.
                    row.Cells[c]=x!=""?(b==null || Value(research,b,columns[c],true)==null?x:x+" ("+label+")"):
                        y!=""?(a==null || Value(file,a,columns[c],true)==null?y:y+" ("+Research+")"):"";
                }else if(SameFigure(x,y)){
                    row.Cells[c]=x;agree++;
                }else{
                    row.Cells[c]="Differs \u2013 "+label+": "+x+" | "+Research+": "+y;differ++;
                    table.Review.Add(Words(row.Item)+" \u2013 "+columns[c]+": "+label+" says "+x+(a.Source==""?" (no source given)":" ("+a.Source+")")+
                        "; "+Research+" says "+y+(b.Source==""?" (no source given)":" ("+b.Source+")")+".");
                }
                Fits(row.Cells[c],CellChars,row.Item,columns[c]);
            }
            table.Compared+=differ+agree;
            row.Source=Join(label,a,b,r=>r.Source);
            row.Notes=Join(label,a,b,r=>r.Notes);
            Fits(row.Item,ItemChars,row.Item,file.ItemHeading);
            Fits(row.Source,SourceChars,row.Item,DeskSheet.SourceName);
            Fits(row.Notes,NotesChars,row.Item,"Notes");
            row.Outcome=a==null?"Only in "+Research:b==null?"Only in "+label:
                differ>0?"Review: "+differ+(differ==1?" figure differs":" figures differ"):
                agree>0?"In both; "+agree+(agree==1?" figure agrees":" figures agree"):"In both; no figure given by both to compare";
            if(a!=null && a.Edited)row.Outcome+=". "+DeskSheet.EditedByHand;
            table.Rows.Add(row);
        }
        return table;
    }

    // Before a file is chosen: research that is there, finished on every desk, with named facts.
    public static void CheckResearch(DeskSheet.Table research){
        if(research==null || research.Rows.Count==0)throw new InvalidDataException("Finish browser research in desks first, then combine.");
        var open=research.Rows.Where(r=>!r.Finished).Select(r=>Words(r.Item)).ToList();
        if(open.Count>0)throw new InvalidDataException("Combining needs every desk finished. Run again or clear: "+String.Join(", ",open)+".");
        if(research.Columns.Length==0)throw new InvalidDataException("Combining needs research with named facts, like price. Start the desks with facts to report.");
    }

    static Dictionary<string,DeskSheet.Row> ByItem(DeskSheet.Table table,string where){
        var rows=new Dictionary<string,DeskSheet.Row>(StringComparer.OrdinalIgnoreCase);
        foreach(var r in table.Rows){
            string key=Words(r.Item);
            if(key=="")throw new InvalidDataException("Every item in "+where+" needs a name.");
            if(rows.ContainsKey(key))throw new InvalidDataException(key+" is in "+where+" more than once. Keep 1 row for each item.");
            rows[key]=r;
        }
        return rows;
    }
    // A row's figure for a fact, "" when it gave none. asked: null when its table has no such fact.
    static string Value(DeskSheet.Table table,DeskSheet.Row row,string column,bool asked=false){
        if(row==null)return "";
        int at=Array.FindIndex(table.Columns,c=>SameFigure(c,column));
        if(asked && at<0)return null;
        string value=at<0 || at>=row.Cells.Length?"":row.Cells[at].Trim();
        // The desks are told to write "not found" rather than guess: that is no figure. In the person's file it is their word.
        return !table.FromFile && value.Equals("not found",StringComparison.OrdinalIgnoreCase)?"":value;
    }
    // An item in both keeps each side's words under its name; an item from one side keeps them as they are.
    static string Join(string label,DeskSheet.Row a,DeskSheet.Row b,Func<DeskSheet.Row,string> part){
        if(a==null || b==null)return part(a??b).Trim();
        string x=part(a).Trim(), y=part(b).Trim();
        return x==""?(y==""?"":Research+": "+y):y==""?label+": "+x:label+": "+x+" | "+Research+": "+y;
    }
    static void Fits(string text,int most,string item,string column){
        if(text.Length>most)throw new InvalidDataException(Words(item)+", "+column+": combined it is "+text.Length+
            " characters, over the "+most+" a slide shows whole. Shorten it at its source and try again.");
    }
    static string Words(string text){return Regex.Replace(DeskFiles.Clean(text),@"\s+"," ").Trim();}
    // Compared as written, ignoring case and spacing: "$12" and "12 USD" differ and go to review.
    static bool Same(string a,string b){return String.Equals(Words(a),Words(b),StringComparison.OrdinalIgnoreCase);}
    // Units of an amount that mean something else in the other case: mega, not milli (MW), and bytes,
    // not bits (MBps). Written all in small letters, "mhz" is still mega and "gb" is still bytes.
    static readonly Regex CaseUnit=new Regex(@"(?<=\d\+?[ -]?|\(|/ ?|\b(?i:per|million|billion) )(?:M(?:(?i:wh?|wp|va?|a|pa|hz|j|l|ev|sv|\u03c9|\u2126)|[gt])|mhz|(?i:[kmgtpe]i?)B(?i:p?s)?|[mgtpe]i?bs?)(?!\p{L})",RegexOptions.CultureInvariant);
    // Case is wording ("Yes", "12 usd") except in those units, which are marked before comparing.
    static bool SameFigure(string a,string b){
        return String.Equals(CaseUnit.Replace(Words(a),"$0\u0001"),CaseUnit.Replace(Words(b),"$0\u0001"),StringComparison.OrdinalIgnoreCase);
    }
}

partial class Desktop {
    void ChooseCombinedSource(){
        if(recentUpdate==null || !recentUpdate.FromFile){CombineWithDesks(false);return;}
        var menu=new ContextMenu{PlacementTarget=deskMore,Placement=System.Windows.Controls.Primitives.PlacementMode.Bottom};
        var last=new MenuItem{Header="Use last table ("+DeskShort(recentUpdateTitle,40)+")"};
        last.Click+=delegate{CombineWithDesks(true);};
        var file=new MenuItem{Header="Choose CSV or TSV"};
        file.Click+=delegate{CombineWithDesks(false);};
        menu.Items.Add(last);
        menu.Items.Add(file);
        menu.IsOpen=true;
    }

    async void CombineWithDesks(bool useLast){
        if(savingUpdate || !UpdateReviewAllowed() || deskWindow==null)return;
        if(updateEditor!=null){updateEditor.Window.Activate();return;}
        if(desks.Any(d=>!d.Plan && !d.Ended)){DeskSay("Wait for every desk to finish.");return;}
        var view=deskWindow;
        var research=DeskResults();
        int startedIn=epoch,version=updateReviewVersion;
        savingUpdate=true;
        SetUpdateButtons(false);
        try{
            UpdateCombine.CheckResearch(research);
            var local=recentUpdate;
            var name=recentUpdateTitle;
            if(!useLast){
                var picker=new Microsoft.Win32.OpenFileDialog{
                    Title="Choose a table to combine with browser research",
                    Filter="Tables (*.csv, *.tsv)|*.csv;*.tsv",CheckFileExists=true,Multiselect=false,DereferenceLinks=false
                };
                reviewing=true;
                try{if(picker.ShowDialog(view)!=true)return;}
                finally{reviewing=false;}
                if(version!=updateReviewVersion || view!=deskWindow || !UpdateReviewAllowed())return;
                string path=picker.FileName;
                name=Path.GetFileNameWithoutExtension(path);
                local=await Task.Run(delegate{return UpdateInput.Load(path);});
            }
            var table=UpdateCombine.Combine(local,name,research);
            if(version!=updateReviewVersion || startedIn!=epoch || view!=deskWindow || !UpdateReviewAllowed())return;
            if(!ReviewCombined(table,view) || closing || sessionLocked || startedIn!=epoch || view!=deskWindow)return;
            string parent=deskOutFolder??JumpMasterDocuments();
            string folder=await Task.Run(delegate{return UpdateFiles.Save(parent,name,table);});
            if(closing || sessionLocked || startedIn!=epoch)return;
            RememberUpdate(name,local,null,research);
            if(view!=deskWindow)return;
            DeskSay("Combined update saved",folder+"\nThe email is a text draft. Nothing was sent.");
            if(!testing){
                try{using(System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(folder){UseShellExecute=true})){}}
                catch(System.ComponentModel.Win32Exception){}
                catch(InvalidOperationException){}
            }
        }catch(InvalidDataException e){if(view==deskWindow && startedIn==epoch)DeskSay(e.Message);}
        catch(Exception){if(view==deskWindow)DeskSay("Could not combine these tables. Check the file and your documents folder.");}
        finally{savingUpdate=false;SetUpdateButtons(true);}
    }

    bool ReviewCombined(DeskSheet.Table table,Window owner){
        if(!UpdateReviewAllowed())return false;
        int version=updateReviewVersion;
        reviewing=true;
        try{if(!CombineReview(table,owner))return false;}
        finally{reviewing=false;}
        return version==updateReviewVersion && UpdateReviewAllowed();
    }
    // What will be saved, every differing figure in full, and an explicit choice. Nothing saves on close.
    bool CombineReview(DeskSheet.Table table,Window owner){
        var dialog=new Window{Title="Review combined update",Owner=owner,ShowInTaskbar=false,WindowStartupLocation=WindowStartupLocation.CenterOwner,
            Width=Theme.DialogWidth,SizeToContent=SizeToContent.Height,ResizeMode=ResizeMode.NoResize,UseLayoutRounding=true};
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        var stack=new StackPanel{Margin=Theme.WindowPad};
        int both=table.Rows.Count(r=>!r.Outcome.StartsWith("Only in",StringComparison.Ordinal));
        stack.Children.Add(Ui.FactLine(table.CombinedFrom+" + "+UpdateCombine.Research,
            table.Rows.Count+(table.Rows.Count==1?" item":" items"),both+" in both",
            table.Compared==0?"nothing compared":table.Review.Count+(table.Review.Count==1?" figure differs":" figures differ")));
        stack.Children.Add(Ui.Note(both==0?"No item is in both, so no figures were compared. Items are listed side by side.":
            table.Compared==0?DeskSheet.Table.NothingCompared+" Check that the headings match and the cells are filled in.":
            table.Review.Count==0?"Every figure given by both matches as written.":
            "Both values are kept with their sources and flagged. Nothing is chosen for you."));
        if(table.Review.Count>0){
            var list=new StackPanel();
            foreach(var line in table.Review)list.Children.Add(Ui.Note("\u2022 "+line));
            stack.Children.Add(new ScrollViewer{Content=list,MaxHeight=Theme.DialogWidth*0.6,Margin=Theme.Above,
                VerticalScrollBarVisibility=ScrollBarVisibility.Auto});
        }
        stack.Children.Add(Ui.Note("Saves a workbook, slides and an email draft in your documents, in the Jump Master folder. Nothing is sent. Figures are compared as written, so \u201c$12\u201d and \u201c12 USD\u201d show as different."));
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var cancel=Ui.Secondary("Cancel","Don't save the combined update",delegate{dialog.DialogResult=false;});
        cancel.IsCancel=true;cancel.Margin=Theme.After;
        var save=Ui.Primary("Save update","Save the workbook, slides and email draft",delegate{dialog.DialogResult=true;});
        buttons.Children.Add(cancel);buttons.Children.Add(save);stack.Children.Add(buttons);
        dialog.Content=stack;
        dialog.Loaded+=delegate{cancel.Focus();};
        return dialog.ShowDialog()==true;
    }

    // The tracker says $12 for Alpha, the research $14 with its link: both stay, flagged, in all three files.
    Task Check_CombineUpdate(){
        string dir=Path.Combine(Path.GetTempPath(),"jm-combine-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try{
            string label="Project tracker", file=Path.Combine(dir,label+".csv");
            File.WriteAllText(file,"project,price,owner\r\nalpha,$12,dana\r\nbeta,$20,sam\r\n");
            var research=new DeskSheet.Table{Columns=new[]{"Price","Free plan"}};
            research.Rows.Add(DeskSheet.RowFor("ALPHA","Price: $14; Free plan: no; Source: https://alpha.example/pricing",null,"Finished",true,research.Columns));
            research.Rows.Add(DeskSheet.RowFor("beta","Price: $20; Free plan: not found; Source: https://beta.example/p",null,"Finished",true,research.Columns));
            research.Rows.Add(DeskSheet.RowFor("Gamma","Price: $9; Free plan: yes; Source: https://gamma.example",null,"Finished",true,research.Columns));
            var table=UpdateCombine.Combine(UpdateInput.Load(file),label,research);
            var alpha=table.Rows[0];
            if(table.Rows.Count!=3 || !table.Columns.SequenceEqual(new[]{"price","owner","Free plan"}) ||
                alpha.Cells[0]!="Differs \u2013 "+label+": $12 | "+UpdateCombine.Research+": $14" || alpha.Source!=UpdateCombine.Research+": https://alpha.example/pricing" || alpha.Item!="alpha" ||
                table.Rows[1].Cells[0]!="$20" || table.Rows[1].Cells[2]!="" || table.Rows[2].Outcome!="Only in "+UpdateCombine.Research ||
                table.Review.Count!=1 || !table.Review[0].Contains("$12") || !table.Review[0].Contains("$14 (https://alpha.example/pricing)"))
                throw new InvalidOperationException("Combined table lost a figure, a source or the review flag: "+String.Join(" | ",alpha.Cells)+" / "+String.Join(" ; ",table.Review));
            string folder=UpdateFiles.Save(dir,"",table);
            string draft=File.ReadAllText(Path.Combine(folder,"Draft.txt"));
            if(!File.Exists(Path.Combine(folder,"Update.xlsx")) || !File.Exists(Path.Combine(folder,"Update.pptx")) ||
                !draft.Contains("Needs review") || !draft.Contains(label+" says $12") || !draft.Contains("https://alpha.example/pricing"))
                throw new InvalidOperationException("Combined update files miss the flagged figure:\n"+draft);
            var changed=UpdateInput.Load(file);
            UpdateRevision.SetValue(changed,1,0,"$21");
            table=UpdateCombine.Combine(changed,label,research);
            if(table.Rows[0].Edited || !table.Rows[1].Edited)
                throw new InvalidOperationException("The combined update lost which row was edited by hand");
            // Unfinished research and a fact named in neither are refused, not combined.
            research.Rows[2].Finished=false;
            try{UpdateCombine.Combine(UpdateInput.Load(file),label,research);throw new InvalidOperationException("Combined unfinished research");}
            catch(InvalidDataException){}
            research.Rows[2].Finished=true;
            var other=new DeskSheet.Table{Columns=new[]{"Founded"}};
            other.Rows.Add(DeskSheet.RowFor("Alpha","Founded: 2010",null,"Finished",true,other.Columns));
            try{UpdateCombine.Combine(UpdateInput.Load(file),label,other);throw new InvalidOperationException("Combined with no shared fact");}
            catch(InvalidDataException){}
        }finally{Directory.Delete(dir,true);}
        return Task.FromResult(true);
    }
}
