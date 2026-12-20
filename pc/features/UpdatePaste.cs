using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Create a workbook, slides and email draft from spreadsheet cells pasted by the user
// or loaded on demand from an open Excel selection.
partial class Desktop {
    Window updatePasteWindow;

    void Init_UpdatePaste(){
        AppClosing+=delegate{if(updatePasteWindow!=null)updatePasteWindow.Close();};
    }

    void OpenUpdatePaste(){
        if(closing || sessionLocked || reviewing || savingUpdate)return;
        int startedIn=epoch;
        if(updatePasteWindow!=null){
            if(updatePasteWindow.WindowState==WindowState.Minimized)updatePasteWindow.WindowState=WindowState.Normal;
            updatePasteWindow.Activate();
            return;
        }
        Window owner=deskWindow!=null && deskWindow.IsVisible && deskWindow.WindowState!=WindowState.Minimized?deskWindow
            :(win!=null && win.IsVisible && win.WindowState!=WindowState.Minimized?win:null);
        var dialog=new Window{
            Title="Create an update from Excel",
            Owner=owner,
            ShowInTaskbar=owner==null,
            WindowStartupLocation=owner!=null?WindowStartupLocation.CenterOwner:WindowStartupLocation.CenterScreen,
            Width=Theme.PageWidth,
            SizeToContent=SizeToContent.Height,
            ResizeMode=ResizeMode.NoResize,
            UseLayoutRounding=true
        };
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);
        Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SetResourceReference(Window.FontFamilyProperty,"FontSans");
        dialog.FontSize=Theme.SizeBody;
        dialog.SourceInitialized+=delegate{Chrome(dialog);};

        var stack=new StackPanel{Margin=Theme.WindowPad};
        stack.Children.Add(Ui.FactLine("Workbook, slides and email draft","Saved locally only"));

        var title=Ui.TextField("Update title",120);
        var titleField=Ui.Field("Title",title);
        titleField.Margin=Theme.Above;
        stack.Children.Add(titleField);

        var paste=Ui.TextArea("Table cells",UpdateInput.MaxChars+1);
        paste.TextWrapping=TextWrapping.NoWrap;
        paste.HorizontalScrollBarVisibility=ScrollBarVisibility.Auto;
        paste.Height=Theme.FeedMinHeight;
        var pasteField=Ui.Field("Table cells",paste,
            Ui.Note("Copy cells with headers in Excel and press Ctrl+V here, or load your Excel selection. Nothing is sent or saved until you create the update."));
        pasteField.Margin=Theme.Above;
        stack.Children.Add(pasteField);

        var sourceInfo=Ui.Note("");
        sourceInfo.Visibility=Visibility.Collapsed;
        stack.Children.Add(sourceInfo);

        var problem=Ui.Note("");
        problem.Visibility=Visibility.Collapsed;
        stack.Children.Add(problem);

        bool saving=false, readingExcel=false, loadingExcel=false, sourceEdited=false;
        string loadedFromExcel=null;
        CancellationTokenSource excelReadCancel=null;

        Button useExcel=null, cancel=null, create=null;
        Action syncControls=delegate{
            bool busy=saving || readingExcel;
            create.IsEnabled=title.IsEnabled=paste.IsEnabled=useExcel.IsEnabled=!busy;
            cancel.IsEnabled=!saving;
        };

        useExcel=Ui.Secondary("Use Excel selection","Read the active selection from Excel into the blank box",async delegate{
            if(saving || readingExcel || sessionLocked || startedIn!=epoch)return;
            if(!UpdateExcel.CanFillInput(paste.Text)){
                problem.Text=UpdateExcel.OverwriteMessage;
                problem.Visibility=Visibility.Visible;
                return;
            }
            readingExcel=true;
            sourceInfo.Text="";
            sourceInfo.Visibility=Visibility.Collapsed;
            loadedFromExcel=null;
            sourceEdited=false;
            problem.Text="Reading the Excel selection.";
            problem.Visibility=Visibility.Visible;
            syncControls();
            var cancelSource=excelReadCancel=new CancellationTokenSource();
            bool loaded=false;
            try{
                var selected=await UpdateExcel.ReadActiveSelectionAsync(cancelSource.Token);
                if(closing || updatePasteWindow!=dialog || sessionLocked || startedIn!=epoch)return;
                if(saving || !UpdateExcel.CanFillInput(paste.Text)){
                    problem.Text=UpdateExcel.OverwriteMessage;
                    problem.Visibility=Visibility.Visible;
                    return;
                }
                loadingExcel=true;
                try{
                    paste.Text=selected.Tsv;
                }finally{
                    loadingExcel=false;
                }
                loadedFromExcel=selected.Summary;
                sourceEdited=false;
                sourceInfo.Text="Excel selection \u00b7 "+selected.Summary+"\nReview the values above before creating the update.";
                sourceInfo.Visibility=Visibility.Visible;
                problem.Text="";
                problem.Visibility=Visibility.Collapsed;
                loaded=true;
            }catch(OperationCanceledException){
                if(closing || updatePasteWindow!=dialog)return;
                problem.Text="";
                problem.Visibility=Visibility.Collapsed;
            }catch(InvalidDataException e){
                if(closing || updatePasteWindow!=dialog)return;
                problem.Text=e.Message;
                problem.Visibility=Visibility.Visible;
            }catch(Exception){
                if(closing || updatePasteWindow!=dialog)return;
                problem.Text=UpdateExcel.FallbackMessage;
                problem.Visibility=Visibility.Visible;
            }finally{
                readingExcel=false;
                if(excelReadCancel==cancelSource)excelReadCancel=null;
                cancelSource.Dispose();
                if(!closing && updatePasteWindow==dialog){
                    syncControls();
                    if(loaded)paste.Focus();
                }
            }
        });
        useExcel.HorizontalAlignment=HorizontalAlignment.Left;

        cancel=Ui.Secondary("Cancel","Cancel without creating files",delegate{
            if(saving)return;
            if(excelReadCancel!=null)excelReadCancel.Cancel();
            dialog.DialogResult=false;
        });
        cancel.IsCancel=true;
        cancel.Margin=Theme.After;

        create=Ui.Primary("Create update","Create workbook, slides and email draft",async delegate{
            if(saving || readingExcel || sessionLocked || startedIn!=epoch)return;
            DeskSheet.Table table;
            try{
                table=UpdateInput.LoadPasted(paste.Text);
                table.LocalOrigin=loadedFromExcel==null?"From pasted cells":sourceEdited?"Edited after import from Excel":"From selected Excel cells";
                if(loadedFromExcel!=null)
                    foreach(var row in table.Rows)row.Outcome=sourceEdited?"Edited after import from Excel":"From selected Excel cells";
            }catch(InvalidDataException e){
                problem.Text=e.Message;
                problem.Visibility=Visibility.Visible;
                return;
            }
            string topic=title.Text.Trim();
            if(topic=="")topic=loadedFromExcel!=null?"Excel update":"Pasted table";
            string parent=deskOutFolder??JumpMasterDocuments();
            saving=true;
            syncControls();
            problem.Text="Saving the workbook, slides and email draft.";
            problem.Visibility=Visibility.Visible;
            try{
                string folder=await Task.Run(delegate{return UpdateFiles.Save(parent,topic,table);});
                saving=false;
                if(closing || updatePasteWindow!=dialog)return;
                if(startedIn!=epoch || sessionLocked){dialog.Close();return;}
                RememberUpdate(topic,table);
                if(deskWindow!=null)DeskSay("Update saved",folder+"\nThe email is a text draft. Nothing was sent.");
                bool opened=testing;
                if(!testing){
                    try{
                        using(Process.Start(new ProcessStartInfo(folder){UseShellExecute=true})){}
                        opened=true;
                    }catch(System.ComponentModel.Win32Exception){}
                    catch(InvalidOperationException){}
                }
                if(opened){
                    dialog.DialogResult=true;
                    return;
                }
                problem.Text="Update saved to "+folder+"\nThe email is a text draft. Nothing was sent.";
                problem.Visibility=Visibility.Visible;
                syncControls();
            }catch(Exception){
                saving=false;
                if(closing || updatePasteWindow!=dialog)return;
                problem.Text="Could not save the update. Check your documents folder and try again.";
                problem.Visibility=Visibility.Visible;
                syncControls();
            }
        });

        paste.TextChanged+=delegate{
            if(loadingExcel)return;
            if(!saving && !readingExcel && problem.Visibility==Visibility.Visible){
                problem.Text="";
                problem.Visibility=Visibility.Collapsed;
            }
            if(!saving && !readingExcel && loadedFromExcel!=null){
                if(String.IsNullOrWhiteSpace(paste.Text)){
                    loadedFromExcel=null;
                    sourceEdited=false;
                    sourceInfo.Text="";
                    sourceInfo.Visibility=Visibility.Collapsed;
                }else if(!sourceEdited){
                    sourceEdited=true;
                    sourceInfo.Text="Edited after loading from Excel \u00b7 "+loadedFromExcel;
                    sourceInfo.Visibility=Visibility.Visible;
                }
            }
        };

        var actionBar=new Grid{Margin=Theme.ActionsRow};
        actionBar.ColumnDefinitions.Add(new ColumnDefinition());
        actionBar.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right};
        buttons.Children.Add(cancel);
        buttons.Children.Add(create);
        Grid.SetColumn(buttons,1);
        actionBar.Children.Add(useExcel);
        actionBar.Children.Add(buttons);
        stack.Children.Add(actionBar);

        dialog.Content=stack;
        dialog.Loaded+=delegate{dialog.Activate();paste.Focus();};
        dialog.Closing+=(s,e)=>{
            if(saving && !closing){e.Cancel=true;return;}
            if(excelReadCancel!=null)excelReadCancel.Cancel();
        };
        updatePasteWindow=dialog;
        reviewing=true;
        try{dialog.ShowDialog();}
        finally{reviewing=false;if(updatePasteWindow==dialog)updatePasteWindow=null;}
    }

    Task Check_UpdatePaste(){
        string dir=Path.Combine(Path.GetTempPath(),"jm-update-paste-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try{
            bool rejected=false;
            try{UpdateInput.LoadPasted("");}
            catch(InvalidDataException){rejected=true;}
            if(!rejected || Directory.GetFileSystemEntries(dir).Length!=0)
                throw new InvalidOperationException("Empty paste should be rejected without writing files");

            string sample="Team"+"\t"+"Progress"+"\r\n"+"Website"+"\t"+"92%"+"\r\n";
            var table=UpdateInput.LoadPasted(sample);
            string folder=UpdateFiles.Save(dir,"Weekly update",table);
            string draft=File.ReadAllText(Path.Combine(folder,"Draft.txt"));
            if(!table.FromFile || table.ItemHeading!="Team" || table.Columns.Length!=1 || table.Columns[0]!="Progress" ||
                table.Rows.Count!=1 || table.Rows[0].Item!="Website" || table.Rows[0].Cells[0]!="92%" ||
                table.Rows[0].Outcome!="Pasted from a table" ||
                !File.Exists(Path.Combine(folder,"Update.xlsx")) || !File.Exists(Path.Combine(folder,"Update.pptx")) ||
                !draft.Contains("Website") || !draft.Contains("92%") || draft.Contains("Jump Master finished"))
                throw new InvalidOperationException("Incomplete update from pasted cells");

            string withNotes="Team"+"\t"+"Progress"+"\t"+"Source"+"\t"+"Notes"+"\r\n"+
                "Website"+"\t"+"92%"+"\t"+"Q4 sheet"+"\t"+"Launch Friday"+"\r\n";
            var noted=UpdateInput.LoadPasted(withNotes);
            if(!noted.FromFile || noted.Columns.Length!=1 || noted.Rows[0].Source!="Q4 sheet" || noted.Rows[0].Notes!="Launch Friday")
                throw new InvalidOperationException("Source and notes were not preserved for pasted cells");
        }finally{Directory.Delete(dir,true);}
        return Task.FromResult(true);
    }
}
