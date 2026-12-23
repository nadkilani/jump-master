using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Controls;

// "Make a spreadsheet from the receipts in my Downloads": the window, the reading and its limits are those of naming
// files (FileNames.cs, `nameBills`); the words, the rows and the sums are in ReceiptRules.cs. The person ticks the files
// a model may see, sees each amount beside its file, and gets a new workbook. No file is changed.
partial class Desktop {
    bool nameBills;   // the open window reads receipts; false: it names files

    // From Run (App.cs): true when the words were taken.
    bool TryReceipts(string task){return TryNames(task,ReceiptRules.Match(task),true);}

    ReceiptRules.Row ReceiptRow(Dictionary<string,object> data,string file){
        return ReceiptRules.Read(DeskWord(data,"date"),DeskWord(data,"from"),DeskWord(data,"what"),DeskWord(data,"total"),DeskWord(data,"currency"),file,DateTime.Now);
    }
    List<ReceiptRules.Row> ReceiptRows(){return nameRows.Where(r=>r.Bill!=null && r.Box.IsChecked==true).Select(r=>r.Bill).ToList();}
    void ReceiptsSay(string why=""){
        string sums=ReceiptRules.Sums(ReceiptRows());
        nameSaid.Text=(why==""?"":why+" ")+(nameRows.All(r=>r.Bill==null)?(why==""?"No receipt was found.":""):sums+" Compare each amount with its receipt.").Trim();
    }
    // The new workbook's path, or null when it was not saved.
    string ReceiptsSave(string folder=null){
        var rows=ReceiptRows();
        string path;
        try{
            folder=folder??JumpMasterDocuments();Directory.CreateDirectory(folder);
            var when=DateTime.Now;
            path=DeskFiles.NewPath(folder,"Receipts "+when.ToString("yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture)+".xlsx");
            DeskFiles.SaveTable(path,"Receipts from your "+Path.GetFileName(namePlan.Root)+" folder","",ReceiptRules.Table(rows),ReceiptRules.Notes(rows,nameEnd,nameAsked.Count(r=>r.Bill==null),namePlan.More),when,ReceiptRules.Currencies(rows));
        }catch(IOException e){nameSaid.Text="The spreadsheet was not saved. "+e.Message;return null;}
        catch(UnauthorizedAccessException e){nameSaid.Text="The spreadsheet was not saved. "+e.Message;return null;}
        nameSaid.Text="Saved: "+path;
        if(testing)return path;   // the self-test opens no app
        try{using(var shown=Process.Start(new ProcessStartInfo(path){UseShellExecute=true})){}}
        catch(System.ComponentModel.Win32Exception){nameSaid.Text+="\nNo app on this PC opened it.";}
        return path;
    }

    // ---- self-test: a folder of its own, and the worker's words as they come
    async Task Check_Receipts(){
        var place=tidyPlace;string palette=Theme.Current.Name;int vendor=cfg.Vendor;string key=cfg.Keys[1];
        string root=Path.Combine(Path.GetTempPath(),"jm-receipts-"+Guid.NewGuid().ToString("N"));
        Action<int,string,string,string,string,string> say=(n,date,from,what,total,currency)=>
            NamesEvent(new Dictionary<string,object>{{"kind","view_file"},{"text",""},{"n",n},{"date",date},{"from",from},{"what",what},{"total",total},{"currency",currency}});
        try{
            Directory.CreateDirectory(root);
            foreach(var name in new[]{"hotel invoice.pdf","receipt_81.pdf","Receipt 82.jpg","IMG_0001.jpg","notes.txt"})File.WriteAllText(Path.Combine(root,name),name);
            tidyPlace=delegate{return root;};
            Restore();Back();
            cfg.Vendor=1;cfg.Keys[1]="sk-test";
            if(TryReceipts("rename the files in my downloads") || !TryReceipts("make a spreadsheet from my receipts"))throw new Exception("Other words are taken, or these are not");
            for(int i=0;i<250 && nameWindow==null;i++)await Task.Delay(20);
            await Settle();
            if(nameWindow==null || !Equals(nameGo.Content,"Read 3 files") || nameRows.Count!=4 || nameRows.Any(r=>r.File.Name=="IMG_0001.jpg" && r.Box.IsChecked==true))
                throw new Exception("The files to read are not as expected: "+(nameGo==null?"no window":nameGo.Content));
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-receipts",nameWindow);}
            nameAsked=nameRows.Where(r=>r.Box.IsChecked==true).OrderBy(r=>r.File.Name,StringComparer.Ordinal).ToList();
            if((string)NamesRequest()["view_for"]!="receipts")throw new Exception("The worker is not asked for receipts");
            nameBusy=true;NamesProgress();
            say(0,"2026-12-02","Taxi one","taxi","18.40","EUR");say(1,"2026-12-03","=1+1","meal","1,20","EUR");say(2,"2026-12-01","Hotel one","hotel","312.00","EUR");
            nameBusy=false;NamesReady("");await Settle();
            if(!Equals(nameGo.Content,"Make a spreadsheet of 3 files") || !nameSaid.Text.StartsWith("Total 330.40 EUR. 1 has no amount"))throw new Exception("The sum is not as expected: "+nameSaid.Text);
            Snapshot(Theme.Look+"-receipts-ready",nameWindow);
            nameRows.First(r=>r.Bill!=null && r.Bill.For=="taxi").Box.IsChecked=false;NamesClick();
            if(!nameSaid.Text.StartsWith("Total 312.00 EUR."))throw new Exception("A receipt that is cleared is still added: "+nameSaid.Text);
            string made=Path.Combine(root,"made"),path=ReceiptsSave(made);
            if(path==null || !File.Exists(path) || !nameSaid.Text.Contains(path) || Directory.GetFiles(root).Length!=5)throw new Exception("The spreadsheet was not made: "+nameSaid.Text);
            Snapshot(Theme.Look+"-receipts-done",nameWindow);
        }finally{
            nameBusy=false;tidyPlace=place;cfg.Vendor=vendor;cfg.Keys[1]=key;Theme.Use(palette);if(nameWindow!=null)nameWindow.Close();Prompt.Clear();Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
