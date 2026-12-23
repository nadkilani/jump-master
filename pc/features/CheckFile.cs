using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Controls;

// "Check this email against the price list": the person picks a PDF, a Word file or a picture, and what the chosen app shows is
// compared with its pages by the model, once. The answer is a table in the window of ScreenTable.cs: what does not agree,
// on the screen and in the file. Nothing is pressed or changed. The words are in CheckRules.cs, the question in
// freefall_pc/features/screen_table.py (`check_file`).
partial class Desktop {
    string tableFile;             // the file of the last such task, or null for a table of the screen
    string tableChecked;          // the open window: the file's name, or null
    int tablePages,tableLeft;bool tablePagesMore;
    Func<string,string> checkPick;   // the self-test picks without a dialog

    // From Run (App.cs): true when the words were taken.
    bool TryCheckFile(string task){
        if(tableRun || Demo || live || mcpTaskId>0 || (handoffRunIdentity!=null && task==(handoffRunTask??"").Trim()))return false;
        int index=Scope.SelectedIndex;
        var fit=CheckRules.Fit(task,index<0?null:ScreenAt(index)?"":VideoApp());
        if(fit==TableFit.No || RoutineRules.Match(task,routineList.Select(r=>SavedOf(r.Name,PlanOf(r))))!=null)return false;
        if(fit==TableFit.Share)Add("Issue","Choose the app that shows what to check, not the whole screen, then ask again.");
        else if(cfg.Vendor==0 || cfg.Vendor==7)Add("Issue","Checking against a file needs a model. Choose one in Settings, then ask again.");
        else{
            string file=ChosenFile(index,task,"Choose the file to check against","nothing was compared");
            if(file!=null){var t=TableRun(index,task,false,false,file);}
        }
        return true;
    }
    // The file the person picks for these words and this app (-1: none), or null: then it is said why.
    string ChosenFile(int index,string task,string title,string nothing){
        string app=index<0?"":identities[index],file;
        reviewing=true;   // as other dialogs: nothing starts behind it
        string given=givenFile;givenFile=null;   // dropped on the window (FileDrop.cs), for this one wish
        try{file=given??(checkPick!=null?checkPick(task):CheckPick(task,title));}
        finally{reviewing=false;}
        string problem=file==null?null:CheckProblem(file);
        if(file==null)Add("Jump Master","No file was chosen, so "+nothing+". If you meant something else, ask in other words.");
        else if(problem!=null)Add("Issue",problem);
        else if(Busy || Scope.SelectedIndex!=index || index>=identities.Count || (index<0?"":identities[index])!=app || Prompt.Text.Trim()!=task)Add("Issue","The chosen app or your words changed meanwhile. Ask again.");
        else return file;
        return null;
    }
    static string CheckProblem(string file){
        try{
            if(!File.Exists(file))return "That file is not there any more. Save it in a folder first, then ask again.";
            var info=new FileInfo(file);
            if(((int)info.Attributes&(0x400000|0x40000|0x1000))!=0)return "That file is only in the cloud. Open it once so that it is on this PC, then ask again.";
            if(info.Length>100L*1024*1024)return "That file is larger than 100 MB. Choose a smaller one, or save the pages you need as a new PDF.";
            return null;
        }catch(IOException){return "That file could not be read. Choose another one.";}
        catch(UnauthorizedAccessException){return "Windows does not let Jump Master read that file. Choose another one.";}
    }
    // Choosing the file is what allows it to be sent, so the person always does it, also when the words name one.
    string CheckPick(string task,string title){
        string downloads=tidyPlace("Downloads"),found=null;
        string name=CheckRules.Name(task,n=>{
            found=new[]{downloads,tidyPlace("Desktop"),tidyPlace("Documents")}.FirstOrDefault(f=>!String.IsNullOrEmpty(f) && File.Exists(Path.Combine(f,n)));
            return found!=null;
        });
        var picker=new Microsoft.Win32.OpenFileDialog{Title=title+". "+Names[cfg.Vendor]+" gets its first pages or its words",
            Filter="PDF, Word file or picture|*.pdf;*.docx;*.jpg;*.jpeg;*.png;*.heic;*.webp;*.bmp",FileName=name,InitialDirectory=found??downloads??""};
        return picker.ShowDialog(Floating?bubble:win)==true?picker.FileName:null;
    }

    // ---- self-test: a made-up answer of the worker. No model, no dialog, no other app.
    async Task Check_CheckFile(){
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count;
        string identity=cfg.ScopeIdentity,from=tableFrom,asked=tableTask,palette=Theme.Current.Name;int picked=0;
        checkPick=delegate{if(!reviewing)throw new Exception("A task can start behind the choice of the file");picked++;return null;};
        try{
            Restore();Back();
            Scope.Items.Add("winword   \u00b7   4322");identities.Add("4322-1");
            Scope.SelectedIndex=Scope.Items.Count-1;
            cfg.Vendor=7;
            if(!TryCheckFile("Check this essay against the rubric") || picked>0)throw new Exception("A file is asked for without a model");
            cfg.Vendor=1;
            if(!TryCheckFile("Check this essay against the rubric") || TryCheckFile("Check my email") || picked!=1 || reviewing || Busy || tableWindow!=null)
                throw new Exception("Words that ask for a check are not taken, others are, or a task began with no file");
            // The person's words changed behind the choice: nothing is sent.
            string some=Path.GetTempFileName();
            try{
                checkPick=delegate{picked++;Prompt.Text="other words";return some;};
                Prompt.Text="Check this essay against the rubric";
                if(!TryCheckFile(Prompt.Text) || picked!=2 || Busy || tableRun)throw new Exception("A file goes out with other words than those it was chosen for");
            }finally{File.Delete(some);Prompt.Clear();}
            tableFrom="Word";tableTask="Check this essay against the rubric";tableFile=@"C:\x\rubric.pdf";
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"screen_table\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"pages\":8,\"more\":true,\"left\":2,\"columns\":[\"What\",\"On the screen\",\"In the file\",\"Page\"],"+
                "\"rows\":[[\"Length\",\"900 words\",\"1,200 to 1,500 words\",\"1\"],[\"Sources\",\"\",\"At least 5\",\"2\"]],\"check\":[[0,1]]}"));
            await Settle();
            string all=String.Join(" | ",FindAll<TextBlock>(tableWindow).Where(t=>t.IsVisible).Select(t=>t.Text).Reverse());   // it finds the last first
            foreach(string part in new[]{"Checked against a file","Word and rubric.pdf \u00b7 2 to look at","with the first 8 pages of the file. The file has more.","The model found 2 more.","Length | 900 words (check) | 1,200 to 1,500 words | 1"})
                if(!all.Contains(part))throw new Exception("The check does not say \""+part+"\": "+all);
            if(tableAdd.IsVisible)throw new Exception("A check offers more rows");
            foreach(string p in new[]{"dark","light"}){Theme.Use(p);await Settle();Snapshot(Theme.Look+"-"+p+"-check-file",tableWindow);}
        }finally{
            checkPick=null;TableClose();tableFile=tableChecked=null;tableFrom=from;tableTask=asked;Theme.Use(palette);cfg.Vendor=vendor;Scope.SelectedIndex=scope;
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            cfg.ScopeIdentity=identity;Back();
        }
    }
}
