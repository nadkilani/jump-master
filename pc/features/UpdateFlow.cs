using System;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Controls;

partial class Desktop {
    Button deskUpdate,deskImport;
    bool savingUpdate;

    void PickUpdateFile(){
        var picker=new Microsoft.Win32.OpenFileDialog{
            Title="Create a workbook, slides and email draft from a table",
            Filter="Tables (*.csv, *.tsv)|*.csv;*.tsv",
            CheckFileExists=true,Multiselect=false
        };
        if(picker.ShowDialog(deskWindow)==true)CreateDeskUpdate(picker.FileName);
    }

    async void CreateDeskUpdate(string path){
        if(savingUpdate)return;
        var view=deskWindow;
        var source=path==null?DeskResults():null;
        string title=path==null?deskTopic:Path.GetFileNameWithoutExtension(path);
        savingUpdate=true;
        deskImport.IsEnabled=deskUpdate.IsEnabled=false;
        DeskSay("Saving","Creating your workbook, slides and email draft…");
        try{
            string parent=deskOutFolder??JumpMasterDocuments();
            string folder=await Task.Run(delegate{
                return UpdateFiles.Save(parent,title,source??UpdateInput.Load(path));
            });
            if(view!=deskWindow || closing)return;
            DeskSay("Update saved",folder+"\nThe email is a text draft. Nothing was sent.");
            if(!testing){
                try{using(Process.Start(new ProcessStartInfo(folder){UseShellExecute=true})){}}
                catch(System.ComponentModel.Win32Exception){}
                catch(InvalidOperationException){}
            }
        }catch(InvalidDataException e){
            if(view==deskWindow)DeskSay(e.Message);
        }catch(Exception){
            if(view==deskWindow)DeskSay("Couldn’t save the update. Check the source file and your Documents folder.");
        }finally{
            savingUpdate=false;
            deskImport.IsEnabled=deskUpdate.IsEnabled=true;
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
