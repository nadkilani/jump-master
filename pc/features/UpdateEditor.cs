using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Packaging;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Path = System.IO.Path;

// Temporary in-memory revision editor for an update table.
// Never modifies the original file or caller table, never runs a model and never sends email.
static class UpdateRevision {
    public static DeskSheet.Table Clone(DeskSheet.Table source){
        if(source==null)throw new ArgumentNullException("source");
        var copy=new DeskSheet.Table{
            ItemHeading=String.IsNullOrEmpty(source.ItemHeading)?"Item":source.ItemHeading,
            FromFile=source.FromFile,LocalOrigin=source.LocalOrigin,
            Columns=(source.Columns??new string[0]).ToArray()
        };
        foreach(var row in source.Rows){
            var cells=new string[copy.Columns.Length];
            for(int i=0;i<cells.Length;i++)
                cells[i]=row.Cells!=null && i<row.Cells.Length?(row.Cells[i]??""):"";
            copy.Rows.Add(new DeskSheet.Row{
                Item=row.Item??"",
                Cells=cells,
                Source=row.Source??"",
                Notes=row.Notes??"",
                Outcome=row.Outcome??"",
                Finished=row.Finished
            });
        }
        return copy;
    }

    public static void SetValue(DeskSheet.Table table,int rowIndex,int columnIndex,string value){
        var row=table.Rows[rowIndex];
        string text=value??"";
        if(columnIndex>=row.Cells.Length || (columnIndex<0?row.Notes:row.Cells[columnIndex])==text)return;
        if(columnIndex<0)row.Notes=text;
        else row.Cells[columnIndex]=text;
        // The old outcome vouched for the old figure. An unfinished row still says why it is unfinished.
        if(!row.Edited)row.Outcome=(row.Finished || row.Outcome==""?"":row.Outcome+". ")+DeskSheet.EditedByHand;
    }

    public static string DisplayTitle(string title,DeskSheet.Table table){
        string clean=(title??"").Trim();
        if(clean!="")return clean;
        return table.FromFile?"File summary":"Research update";
    }
}

partial class Desktop {
    const int UpdateWords=40;   // the visible words of the update editor and of the dialog before it, fields aside
    UpdateEditorDialog updateEditor;

    void PickUpdateToEdit(){
        if(savingUpdate || !UpdateReviewAllowed())return;
        int version=updateReviewVersion;
        var picker=new Microsoft.Win32.OpenFileDialog{
            Title="Choose a table to revise",
            Filter="Tables (*.csv, *.tsv)|*.csv;*.tsv",
            CheckFileExists=true,Multiselect=false,DereferenceLinks=false
        };
        reviewing=true;
        try{if(picker.ShowDialog(deskWindow)!=true)return;}
        finally{reviewing=false;}
        if(version==updateReviewVersion && !savingUpdate && UpdateReviewAllowed())LoadUpdateToEdit(picker.FileName);
    }

    void LoadUpdateToEdit(string path){
        DeskSheet.Table loaded;
        try{
            loaded=UpdateInput.Load(path);
        }catch(InvalidDataException e){
            DeskSay(e.Message);
            return;
        }catch(Exception){
            DeskSay("Could not open the selected file. Choose a local CSV or TSV file.");
            return;
        }
        DeskSay(null);
        OpenUpdateEditor(Path.GetFileNameWithoutExtension(path),loaded);
    }

    // Reusable entry point so callers can open the revision editor directly from an in-memory table.
    internal void OpenUpdateEditor(string title,DeskSheet.Table table,DeskSheet.Table proposal=null){
        if(!UpdateReviewAllowed() || savingUpdate)return;
        if(updateEditor!=null){updateEditor.Window.Activate();return;}
        var editor=CreateUpdateEditor(title,table);
        if(editor==null)return;
        if(proposal!=null)editor.Prefill(proposal);
        updateEditor=editor;
        editor.Window.Closed+=delegate{updateEditor=null;};
        editor.Window.Show();
        editor.FocusFirst();
    }

    sealed class UpdateEditorDialog {
        sealed class CellInput {
            public int Row, Column;
            public TextBox Box;
        }

        readonly Desktop owner;
        readonly string title;
        readonly DeskSheet.Table research, origin;
        readonly List<CellInput> inputs=new List<CellInput>();
        readonly TextBlock status;
        readonly Button saveButton, cancelButton;
        readonly Action closeWithApp;
        DeskSheet.Table working;
        bool saving, closed;
        public readonly Window Window;

        public bool Cleared {get{return working==null && inputs.Count==0;}}
        public bool Saving {get{return saving;}}
        public string Status {get{return status.Text;}}
        public void Say(string text){status.Text=text;}
        public bool Edits(DeskSheet.Table table){return origin==table;}

        public UpdateEditorDialog(Desktop host,string updateTitle,DeskSheet.Table source){
            owner=host;
            origin=source;
            working=UpdateRevision.Clone(source);
            if(source==host.recentUpdate)research=host.recentResearch;
            title=UpdateRevision.DisplayTitle(updateTitle,working);

            // A saved update still names the draft it came from, but it is no longer one.
            bool aiDraft=source!=host.recentUpdate && (working.LocalOrigin==LiveDraftOrigin || working.LocalOrigin==NotesDraftOrigin);
            string heading=!aiDraft?"Revise update":working.LocalOrigin==LiveDraftOrigin?"Review live draft":"Review draft";
            bool wide=working.Columns.Length>=3;
            Window=new Window{
                Title=heading,
                Width=Math.Min(wide?Theme.DeskWidth:Theme.PageWidth,SystemParameters.WorkArea.Width),
                Height=Math.Min(Theme.PageWidth,SystemParameters.WorkArea.Height),
                MinWidth=Theme.PageWidth,
                MinHeight=Theme.DialogWidth,
                WindowStartupLocation=WindowStartupLocation.CenterScreen,
                UseLayoutRounding=true
            };
            if(owner.deskWindow!=null && owner.deskWindow.IsVisible){
                Window.Owner=owner.deskWindow;
                Window.WindowStartupLocation=WindowStartupLocation.CenterOwner;
            }
            owner.DeskStyle(Window);

            var pane=new Grid{Margin=Theme.WindowPad};
            DeskPlace(pane,Ui.Text(heading,Theme.SayLarge,Token.Ink),Theme.NoBorder);
            string rows=working.Rows.Count==1?"1 row":working.Rows.Count+" rows";
            DeskPlace(pane,aiDraft?Ui.FactLine(working.LocalOrigin,rows,"Unsaved"):
                Ui.FactLine(title,rows,"Original files stay unchanged"),Theme.NoteGap);
            DeskPlace(pane,Ui.Note(aiDraft?"Check the figures before saving a workbook, slides and an unsent email draft.":
                research==null?"Edit the table and save a new workbook, slides and email draft.":
                "Edit your figures. Review them against the same research before saving."),Theme.NoteGap);

            var grid=BuildTableGrid();
            var scroll=new ScrollViewer{
                Content=grid,
                VerticalScrollBarVisibility=ScrollBarVisibility.Auto,
                HorizontalScrollBarVisibility=ScrollBarVisibility.Auto
            };
            DeskPlace(pane,scroll,Theme.Above,new GridLength(1,GridUnitType.Star));

            status=Ui.Note("");
            DeskPlace(pane,status,Theme.NoteGap);

            saveButton=Ui.Primary(aiDraft?"Save update":"Save revised update",
                aiDraft?"Save workbook, slides and email draft":"Save revised workbook, slides and email draft",delegate{var ignored=SaveAsync();});
            saveButton.Margin=Theme.After;
            cancelButton=Ui.Secondary(aiDraft?"Discard":"Cancel","Discard changes and close",delegate{if(!saving)Window.Close();});
            cancelButton.IsCancel=true;
            var actions=new StackPanel{Orientation=Orientation.Horizontal};
            actions.Children.Add(saveButton);
            actions.Children.Add(cancelButton);
            DeskPlace(pane,actions,Theme.Above);

            Window.Content=pane;
            closeWithApp=delegate{if(!closed)Window.Close();};
            owner.AppClosing+=closeWithApp;
            Window.Closed+=delegate{Cleanup();};
        }

        Grid BuildTableGrid(){
            var grid=new Grid();
            bool named=working.Columns.Length>0;
            int editableCount=named?working.Columns.Length:1;
            grid.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(1,GridUnitType.Star),MinWidth=Theme.RowLabelWidth});
            for(int c=0;c<editableCount;c++)
                grid.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(1,GridUnitType.Star),MinWidth=Theme.RowLabelWidth});

            grid.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
            AddHeader(grid,0,working.ItemHeading);
            if(named){
                for(int c=0;c<working.Columns.Length;c++)AddHeader(grid,c+1,working.Columns[c]);
            }else AddHeader(grid,1,"Result");

            int defaultMax=working.FromFile?260:DeskSheet.CellChars;
            for(int r=0;r<working.Rows.Count;r++){
                var row=working.Rows[r];
                grid.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
                var item=Ui.Text(row.Item,Theme.BodyStrong,Token.Ink);
                item.TextWrapping=TextWrapping.Wrap;
                item.TextTrimming=TextTrimming.None;
                item.Margin=Theme.After;
                var itemWrap=new Border{Padding=Theme.RowPad,Child=item};
                Grid.SetRow(itemWrap,r+1);
                Grid.SetColumn(itemWrap,0);
                grid.Children.Add(itemWrap);

                if(named){
                    for(int c=0;c<working.Columns.Length;c++){
                        string current=c<row.Cells.Length?(row.Cells[c]??""):"";
                        AddInput(grid,r,c,c+1,row.Item+" "+working.Columns[c],current,Math.Max(defaultMax,current.Length));
                    }
                }else{
                    string current=row.Notes??"";
                    AddInput(grid,r,-1,1,row.Item+" result",current,Math.Max(DeskSheet.CellChars,current.Length));
                }
            }
            return grid;
        }

        static void AddHeader(Grid grid,int column,string text){
            var label=Ui.Text(text,Theme.Small,Token.InkSoft);
            label.TextWrapping=TextWrapping.Wrap;
            label.TextTrimming=TextTrimming.None;
            label.Margin=Theme.After;
            var border=new Border{BorderThickness=Theme.Rule,Padding=Theme.RowPad,Child=label};
            Ui.Paint(border,Border.BorderBrushProperty,Token.Line);
            Grid.SetRow(border,0);
            Grid.SetColumn(border,column);
            grid.Children.Add(border);
        }

        void AddInput(Grid grid,int rowIndex,int columnIndex,int gridColumn,string accessibleName,string value,int maxLength){
            var box=Ui.TextField(accessibleName,maxLength);
            box.Text=value;
            box.Margin=Theme.After;
            box.VerticalAlignment=VerticalAlignment.Center;
            var wrap=new Border{Padding=Theme.RowPad,Child=box};
            Grid.SetRow(wrap,rowIndex+1);
            Grid.SetColumn(wrap,gridColumn);
            grid.Children.Add(wrap);
            inputs.Add(new CellInput{Row=rowIndex,Column=columnIndex,Box=box});
        }

        public void FocusFirst(){
            if(inputs.Count>0)inputs[0].Box.Focus();
        }

        // The table as it stands in the window, with the edits not saved yet.
        public DeskSheet.Table Current(){
            var now=UpdateRevision.Clone(working);
            foreach(var field in inputs)UpdateRevision.SetValue(now,field.Row,field.Column,field.Box.Text);
            return now;
        }

        // Keep the saved values in working so a proposed correction can be
        // changed or discarded before it becomes part of the edit summary.
        public void Prefill(DeskSheet.Table proposal){
            foreach(var field in inputs){
                var row=proposal.Rows[field.Row];
                field.Box.Text=field.Column<0?row.Notes:row.Cells[field.Column];
            }
        }

        public TextBox InputAt(int rowIndex,int columnIndex){
            var found=inputs.FirstOrDefault(i=>i.Row==rowIndex && i.Column==columnIndex);
            return found==null?null:found.Box;
        }

        public void Discard(){
            cancelButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        }

        // Retain a short account of this save, never the whole previous table.
        string DescribeEdits(){
            int count=0;
            var changes=new List<string>();
            foreach(var field in inputs){
                var row=working.Rows[field.Row];
                int c=field.Column;
                string before=c<0?row.Notes:row.Cells[c];
                string after=field.Box.Text;
                if(before==after)continue;
                count++;
                if(count>3)continue;
                string name=c<0?"Result":working.Columns[c];
                changes.Add(DeskShort(row.Item,40)+" · "+DeskShort(name,35)+"   "+
                    (before==""?"(empty)":DeskShort(before,50))+" → "+
                    (after==""?"(empty)":DeskShort(after,50)));
            }
            if(count==0)return "No values changed in the last save.";
            if(count>3)changes.Add("Plus "+(count-3)+" more in the saved files.");
            return String.Join("\n",changes);
        }

        public async Task<string> SaveAsync(){
            if(saving || closed || working==null || owner.savingUpdate || !owner.UpdateReviewAllowed())return null;
            saving=true;
            saveButton.IsEnabled=false;
            cancelButton.IsEnabled=false;
            foreach(var field in inputs)field.Box.IsEnabled=false;
            status.Text="Saving workbook, slides and email draft.";

            var snapshot=Current();
            string parent=owner.deskOutFolder??JumpMasterDocuments();
            string topic=title;
            try{
                var output=snapshot;
                if(research!=null){
                    output=UpdateCombine.Combine(snapshot,title,research);
                    if(!owner.ReviewCombined(output,Window) || closed || owner.savingUpdate)
                        throw new OperationCanceledException();
                }
                string folder=await Task.Run(delegate{return UpdateFiles.Save(parent,topic,output);});
                if(closed || owner.closing)return folder;
                owner.RememberUpdate(title,snapshot,DescribeEdits(),research);
                owner.DeskSay("Update saved",folder+"\nThe email is a text draft. Nothing was sent.");
                if(!owner.testing && !owner.sessionLocked){
                    try{using(Process.Start(new ProcessStartInfo(folder){UseShellExecute=true})){}}
                    catch(System.ComponentModel.Win32Exception){}
                    catch(InvalidOperationException){}
                }
                Window.Close();
                return folder;
            }catch(Exception error){
                if(!closed){
                    status.Text=error is OperationCanceledException?"Nothing saved.":error is InvalidDataException?error.Message:
                        "Could not save the revised update. Check the folder and try again.";
                    saveButton.IsEnabled=true;
                    cancelButton.IsEnabled=true;
                    foreach(var field in inputs)field.Box.IsEnabled=true;
                }
                saving=false;
                return null;
            }
        }

        void Cleanup(){
            if(closed)return;
            closed=true;
            owner.AppClosing-=closeWithApp;
            if(working!=null)working.Rows.Clear();
            working=null;
            inputs.Clear();
        }
    }

    UpdateEditorDialog CreateUpdateEditor(string title,DeskSheet.Table table){
        if(table==null || table.Rows.Count==0){
            DeskSay("There are no rows to revise.");
            return null;
        }
        return new UpdateEditorDialog(this,title,table);
    }

    static string ReadPackageText(string path,params string[] partPaths){
        using(var file=Package.Open(path,FileMode.Open,FileAccess.Read)){
            var parts=new List<string>();
            foreach(var partPath in partPaths){
                var uri=new Uri(partPath,UriKind.Relative);
                if(!file.PartExists(uri))continue;
                using(var reader=new StreamReader(file.GetPart(uri).GetStream(FileMode.Open,FileAccess.Read)))
                    parts.Add(reader.ReadToEnd());
            }
            return String.Join("\n",parts);
        }
    }

    // A picture of the editor with a draft made from notes. The people and figures are made up.
    async Task LookUpdateDraft(){
        var table=new DeskSheet.Table{ItemHeading="Project",FromFile=true,LocalOrigin=NotesDraftOrigin,Columns=new[]{"Owner","Progress","Next step"}};
        table.Rows.Add(new DeskSheet.Row{Item="Website",Cells=new[]{"Maya","92%","Check the forms"},Finished=true});
        table.Rows.Add(new DeskSheet.Row{Item="Mobile app",Cells=new[]{"Sam","71%","Fix sign-in"},Finished=true});
        table.Rows.Add(new DeskSheet.Row{Item="Launch video",Cells=new[]{"Ana","40%",""},Finished=true});
        var draft=CreateUpdateEditor("Weekly update",table);
        try{
            draft.Window.ShowInTaskbar=false;
            draft.Window.ShowActivated=false;
            draft.Window.Show();
            await LookBoth("update-draft",draft.Window,UpdateWords,true,null);
        }finally{draft.Window.Close();}
    }

    async Task Check_UpdateEditor(){
        await LookUpdateDraft();
        string dir=Path.Combine(Path.GetTempPath(),"jm-revise-"+Guid.NewGuid().ToString("N"));
        string outDir=Path.Combine(dir,"out");
        Directory.CreateDirectory(outDir);
        string savedOut=deskOutFolder;
        deskOutFolder=outDir;
        UpdateEditorDialog cancelEditor=null, editor=null;
        try{
            string file=Path.Combine(dir,"launch.csv");
            string data=String.Join("\r\n",new[]{
                "Project,progress,source,notes",
                "Website,85%,https://example.test/status,ready on Friday",
                ""
            });
            File.WriteAllText(file,data);
            var loaded=UpdateInput.Load(file);

            // Cancel discards temporary edits, writes nothing and clears on close.
            cancelEditor=CreateUpdateEditor("launch",loaded);
            cancelEditor.Window.ShowInTaskbar=false;
            cancelEditor.Window.ShowActivated=false;
            cancelEditor.Window.Show();
            cancelEditor.InputAt(0,0).Text="99%";
            int priorTask=mcpTaskId;
            try{
                mcpTaskId=7;
                if(await cancelEditor.SaveAsync()!=null)
                    throw new InvalidOperationException("An external task could save an update.");
            }finally{mcpTaskId=priorTask;}
            cancelEditor.Discard();
            if(Directory.GetDirectories(outDir).Length!=0 || loaded.Rows[0].Cells[0]!="85%" || File.ReadAllText(file)!=data)
                throw new InvalidOperationException("Cancel wrote files or changed the original table");
            if(!cancelEditor.Cleared)throw new InvalidOperationException("The revision editor kept its copy after closing");

            // Save revised update regenerates all three deliverables in a fresh folder without overwriting.
            string first=UpdateFiles.Save(outDir,"launch",loaded);
            editor=CreateUpdateEditor("launch",loaded);
            editor.Window.ShowInTaskbar=false;
            editor.Window.ShowActivated=false;
            editor.Window.Show();
            editor.Window.UpdateLayout();
            int filled=FindAll<Button>(editor.Window).Count(b=>b.IsVisible && Ui.Filled(b));
            var progressBox=editor.InputAt(0,0);
            if(filled!=1 || progressBox==null || progressBox.Text!="85%")
                throw new InvalidOperationException("The revision editor did not show one filled button and the current value");
            progressBox.Text="92%";
            string second=await editor.SaveAsync();
            if(String.IsNullOrEmpty(second) || second==first || !Directory.Exists(first) || !Directory.Exists(second))
                throw new InvalidOperationException("The revision editor overwrote the first update folder");

            string book=Path.Combine(second,"Update.xlsx");
            string deck=Path.Combine(second,"Update.pptx");
            string draft=Path.Combine(second,"Draft.txt");
            string sheetXml=ReadPackageText(book,"/xl/worksheets/sheet1.xml");
            string slideXml=ReadPackageText(deck,"/ppt/slides/slide1.xml","/ppt/slides/slide2.xml","/ppt/slides/slide3.xml");
            string draftText=File.ReadAllText(draft);
            if(!sheetXml.Contains("Project") || !sheetXml.Contains("92%") || sheetXml.Contains("85%") ||
                !sheetXml.Contains("https://example.test/status") || !sheetXml.Contains("ready on Friday") ||
                !slideXml.Contains("From the selected file") || !slideXml.Contains("92%") || slideXml.Contains("85%") ||
                !slideXml.Contains("https://example.test/status") || !slideXml.Contains("ready on Friday") ||
                !draftText.Contains("92%") || draftText.Contains("85%") || !draftText.Contains("https://example.test/status"))
                throw new InvalidOperationException("The revised update did not regenerate all three files with the new figure");
            if(!sheetXml.Contains(DeskSheet.EditedByHand) || !ReadPackageText(book,"/xl/worksheets/sheet2.xml").Contains("1 row edited by hand"))
                throw new InvalidOperationException("The workbook does not say a row was edited by hand");
            // Research: only the changed row loses its outcome, and the draft says so beside the figure.
            var research=new DeskSheet.Table{Columns=new[]{"Price"}};
            research.Rows.Add(DeskSheet.RowFor("Alpha","Price: $14; Source: https://alpha.example",null,"Finished. Found on its page",true,research.Columns));
            research.Rows.Add(DeskSheet.RowFor("Beta","Price: $20; Source: https://beta.example",null,"Finished",true,research.Columns));
            research.Rows.Add(DeskSheet.RowFor("Gamma","","Closed","Problem",false,research.Columns));
            UpdateRevision.SetValue(research,0,0,"$15");
            UpdateRevision.SetValue(research,1,0,"$20");
            UpdateRevision.SetValue(research,2,0,"$9");
            string mail=File.ReadAllText(Path.Combine(UpdateFiles.Save(outDir,"research",research),"Draft.txt"));
            if(research.Rows[0].Outcome!=DeskSheet.EditedByHand || research.Rows[1].Outcome!="Finished" ||
                research.Rows[2].Outcome!="Problem. "+DeskSheet.EditedByHand || !mail.Contains("$15 (edited by hand)") || mail.Contains("$20 (edited"))
                throw new InvalidOperationException("A research figure changed by hand kept the research outcome");
            if(File.ReadAllText(file)!=data || loaded.Rows[0].Cells[0]!="85%")
                throw new InvalidOperationException("The revision editor changed the original file or source table");
            if(!editor.Cleared || recentUpdate==null || recentUpdate.Rows[0].Cells[0]!="92%" ||
                recentEdits==null || !recentEdits.Contains("85% → 92%") || !recentEdits.Contains("Website"))
                throw new InvalidOperationException("The last update did not reflect the saved correction");
        }finally{
            ClearRecentUpdate();
            if(cancelEditor!=null && !cancelEditor.Cleared)cancelEditor.Window.Close();
            if(editor!=null && !editor.Cleared)editor.Window.Close();
            deskOutFolder=savedOut;
            if(Directory.Exists(dir))Directory.Delete(dir,true);
        }
    }
}
