using System;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Create a workbook, slides and email draft from spreadsheet cells pasted by the user.
partial class Desktop {
    Window updatePasteWindow;

    void Init_UpdatePaste(){
        AddTrayItem("Make an update from pasted cells",delegate{OpenUpdatePaste();});
        AppClosing+=delegate{if(updatePasteWindow!=null)updatePasteWindow.Close();};
    }

    void OpenUpdatePaste(){
        if(closing)return;
        if(updatePasteWindow!=null){
            if(updatePasteWindow.WindowState==WindowState.Minimized)updatePasteWindow.WindowState=WindowState.Normal;
            updatePasteWindow.Activate();
            return;
        }
        Window owner=deskWindow!=null && deskWindow.IsVisible && deskWindow.WindowState!=WindowState.Minimized?deskWindow
            :(win!=null && win.IsVisible && win.WindowState!=WindowState.Minimized?win:null);
        var dialog=new Window{
            Title="Make an update from pasted cells",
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
            Ui.Note("Copy cells with headers in Excel, then press Ctrl+V here. Nothing is sent or saved until you create the update."));
        pasteField.Margin=Theme.Above;
        stack.Children.Add(pasteField);

        var problem=Ui.Note("");
        problem.Visibility=Visibility.Collapsed;
        stack.Children.Add(problem);

        bool saving=false;
        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right,Margin=Theme.ActionsRow};
        var cancel=Ui.Secondary("Cancel","Cancel without creating files",delegate{
            if(!saving)dialog.DialogResult=false;
        });
        cancel.IsCancel=true;
        cancel.Margin=Theme.After;

        Button create=null;
        create=Ui.Primary("Create update","Create workbook, slides and email draft",async delegate{
            if(saving)return;
            DeskSheet.Table table;
            try{
                table=UpdateInput.LoadPasted(paste.Text);
            }catch(InvalidDataException e){
                problem.Text=e.Message;
                problem.Visibility=Visibility.Visible;
                return;
            }
            string topic=title.Text.Trim();
            if(topic=="")topic="Pasted table";
            string parent=deskOutFolder??JumpMasterDocuments();
            saving=true;
            create.IsEnabled=cancel.IsEnabled=title.IsEnabled=paste.IsEnabled=false;
            problem.Text="Saving the workbook, slides and email draft.";
            problem.Visibility=Visibility.Visible;
            try{
                string folder=await Task.Run(delegate{return UpdateFiles.Save(parent,topic,table);});
                saving=false;
                if(closing || updatePasteWindow!=dialog)return;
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
                create.IsEnabled=cancel.IsEnabled=title.IsEnabled=paste.IsEnabled=true;
            }catch(Exception){
                saving=false;
                if(closing || updatePasteWindow!=dialog)return;
                problem.Text="Could not save the update. Check your documents folder and try again.";
                problem.Visibility=Visibility.Visible;
                create.IsEnabled=cancel.IsEnabled=title.IsEnabled=paste.IsEnabled=true;
            }
        });

        paste.TextChanged+=delegate{
            if(!saving && problem.Visibility==Visibility.Visible){
                problem.Text="";
                problem.Visibility=Visibility.Collapsed;
            }
        };

        buttons.Children.Add(cancel);
        buttons.Children.Add(create);
        stack.Children.Add(buttons);
        dialog.Content=stack;
        dialog.Loaded+=delegate{dialog.Activate();paste.Focus();};
        dialog.Closing+=(s,e)=>{if(saving && !closing)e.Cancel=true;};
        updatePasteWindow=dialog;
        try{dialog.ShowDialog();}
        finally{if(updatePasteWindow==dialog)updatePasteWindow=null;}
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
