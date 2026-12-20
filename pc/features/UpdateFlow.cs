using System;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

partial class Desktop {
    Button deskUpdate,deskImport;
    bool savingUpdate;
    Func<Window,string> updateFilePicker;
    Task updateSaveTask;

    void PickUpdateFile(){PickUpdateFile(deskWindow);}

    void PickUpdateFile(Window owner){
        if(savingUpdate || reviewing || closing || sessionLocked)return;
        string picked=null;
        reviewing=true;
        try{
            if(updateFilePicker!=null)picked=updateFilePicker(owner);
            else{
                var picker=new Microsoft.Win32.OpenFileDialog{
                    Title="Create a workbook, slides and email draft from a table",
                    Filter="Tables (*.csv, *.tsv)|*.csv;*.tsv",
                    CheckFileExists=true,Multiselect=false
                };
                if(picker.ShowDialog(owner)==true)picked=picker.FileName;
            }
        }finally{reviewing=false;}
        if(!String.IsNullOrEmpty(picked))CreateDeskUpdate(picked);
        else if(deskWindow==null && Status!=null && !Busy && !liveOn)Status.Text=IdleStatus;
    }

    void SetUpdateButtons(bool enabled){
        if(deskImport!=null)deskImport.IsEnabled=enabled;
        if(deskUpdate!=null)deskUpdate.IsEnabled=enabled;
    }

    void ReportUpdate(Window view,string label,string text,bool error){
        if(view!=null){
            if(view==deskWindow)DeskSay(label,text);
            return;
        }
        if(closing)return;
        if(error){
            if(Status!=null && !Busy && !liveOn)Status.Text=Ui.Facts("Problem","Nothing shared");
            Add("Issue",text);
        }else if(label=="Saving"){
            if(Status!=null && !Busy && !liveOn)Status.Text="Creating your workbook, slides and email draft";
        }else{
            if(Status!=null && !Busy && !liveOn)Status.Text=Ui.Facts(label,"Nothing shared");
            Add("Jump Master",label+" in "+text);
        }
    }

    async void CreateDeskUpdate(string path){
        if(savingUpdate)return;
        var work=SaveDeskUpdate(path);
        updateSaveTask=work;
        try{await work;}
        finally{if(updateSaveTask==work)updateSaveTask=null;}
    }

    async Task SaveDeskUpdate(string path){
        if(savingUpdate)return;
        var view=deskWindow;
        var source=path==null?DeskResults():null;
        string title=path==null?deskTopic:Path.GetFileNameWithoutExtension(path);
        savingUpdate=true;
        SetUpdateButtons(false);
        ReportUpdate(view,"Saving","Creating your workbook, slides and email draft…",false);
        try{
            string parent=deskOutFolder??JumpMasterDocuments();
            string folder=await Task.Run(delegate{
                return UpdateFiles.Save(parent,title,source??UpdateInput.Load(path));
            });
            if((view!=null && view!=deskWindow) || closing)return;
            ReportUpdate(view,"Update saved",folder+"\nThe email is a text draft. Nothing was sent.",false);
            if(!testing){
                try{using(Process.Start(new ProcessStartInfo(folder){UseShellExecute=true})){}}
                catch(System.ComponentModel.Win32Exception){}
                catch(InvalidOperationException){}
            }
        }catch(InvalidDataException e){
            ReportUpdate(view,"Problem",e.Message,true);
        }catch(Exception){
            ReportUpdate(view,"Problem","Couldn’t save the update. Check the source file and your Documents folder.",true);
        }finally{
            savingUpdate=false;
            SetUpdateButtons(true);
        }
    }

    Task Check_UpdateFromTable(){
        string dir=Path.Combine(Path.GetTempPath(),"jm-update-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try{
            string file=Path.Combine(dir,"Weekly update.csv");
            const string data="Team,Progress,Notes\r\n\"Design, London\",75%,Review on Friday\r\n";
            File.WriteAllText(file,data);
            var table=UpdateInput.Load(file);
            string folder=UpdateFiles.Save(dir,"Weekly update",table);
            if(!table.FromFile || table.ItemHeading!="Team" || table.Rows[0].Item!="Design, London" ||
                !File.Exists(Path.Combine(folder,"Update.xlsx")) || !File.Exists(Path.Combine(folder,"Update.pptx")) ||
                !File.ReadAllText(Path.Combine(folder,"Draft.txt")).Contains("75%") || File.ReadAllText(file)!=data)
                throw new InvalidOperationException("Incomplete update from a local table");
        }finally{Directory.Delete(dir,true);}
        return Task.FromResult(true);
    }
}
