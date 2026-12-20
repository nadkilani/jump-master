using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using Microsoft.Win32;

// Watches one expected local .pdf or .zip export off the UI thread.
// Never creates, modifies or opens files, and never activates windows on completion.
partial class Desktop {
    const int ExportPollMs=300;
    long exportWatchSession;
    CancellationTokenSource exportWatchCancel;
    bool exportWatchOpen,exportWatchOwnsStatus;

    static bool HasExportExtension(string path){
        if(String.IsNullOrWhiteSpace(path))return false;
        try{
            string ext=Path.GetExtension(path.Trim());
            return String.Equals(ext,".pdf",StringComparison.OrdinalIgnoreCase) || String.Equals(ext,".zip",StringComparison.OrdinalIgnoreCase);
        }catch(ArgumentException){return false;}
    }
    static SaveFileDialog ExportPicker(){
        return new SaveFileDialog{Title="Choose expected export file",
            Filter="PDF or ZIP (*.pdf;*.zip)|*.pdf;*.zip|PDF (*.pdf)|*.pdf|ZIP (*.zip)|*.zip",
            DefaultExt=".pdf",AddExtension=true,CheckFileExists=false,CheckPathExists=true,
            CreatePrompt=false,OverwritePrompt=false,DereferenceLinks=false,ValidateNames=true};
    }
    static string SafeExportMessage(string text,string fallback){
        string clean=String.IsNullOrWhiteSpace(text)?"":text.Replace('\r',' ').Replace('\n',' ').Trim();
        return clean.Length>0?clean:fallback;
    }
    static void SetWatchButton(Button button,string text,string name){
        button.Content=text;button.ToolTip=name==text?null:name;AutomationProperties.SetName(button,name);
    }
    void SetExportStatus(string text){
        SetState("export_watch",text,StateAttention);
        if(!Busy && !paused && !liveOn && !closing){Status.Text=text;exportWatchOwnsStatus=true;}
    }
    void ClearExportStatus(){
        ClearState("export_watch");
        if(!exportWatchOwnsStatus)return;
        exportWatchOwnsStatus=false;
        if(!Busy && !paused && !liveOn && !closing)Status.Text=IdleStatus;
    }
    void CancelExportWatch(){
        exportWatchSession++;
        var cts=exportWatchCancel;exportWatchCancel=null;
        if(cts!=null){try{cts.Cancel();}catch(ObjectDisposedException){}}
        ClearExportStatus();
    }
    void CancelExportWatch(long session){if(exportWatchSession==session)CancelExportWatch();}
    bool ExportCurrent(long session,Window dialog,CancellationToken token){
        return !closing && !token.IsCancellationRequested && exportWatchSession==session && watchWindow==dialog;
    }

    Window OpenExportPanel(long session,out Button choose,out Button close,out TextBlock fileLine,out TextBlock status,Action onChoose){
        var dialog=MakeWatchWindow("Watch for an export",!testing);
        watchWindow=dialog;exportWatchOpen=true;
        var panel=new StackPanel{Margin=Theme.WindowPad};
        string appName=SharedName();
        if(!String.IsNullOrEmpty(appName))panel.Children.Add(Ui.FactLine(appName));
        fileLine=Ui.FactLine();fileLine.Margin=Theme.NoteGap;fileLine.Visibility=Visibility.Collapsed;panel.Children.Add(fileLine);
        status=Ui.Note("Choose the expected .pdf or .zip file before you export, then keep working in another app. Nothing is created, modified or opened.");
        panel.Children.Add(status);
        choose=Ui.Primary("Choose file","Choose expected export file",onChoose);choose.Margin=Theme.After;
        close=Ui.Plain("Close","Close",CloseWatch);
        var actions=new StackPanel{Orientation=Orientation.Horizontal,Margin=Theme.RowGap};
        actions.Children.Add(choose);actions.Children.Add(close);panel.Children.Add(actions);
        dialog.Content=panel;
        dialog.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape){e.Handled=true;CloseWatch();}};
        dialog.Closed+=delegate{CancelExportWatch(session);if(watchWindow==dialog){watchWindow=null;exportWatchOpen=false;}};
        dialog.Show();
        return dialog;
    }

    void OpenExportWatch(string id){
        if(!CanWatch(id))return;
        CloseWatch();
        long session=++exportWatchSession;
        Button choose=null,close=null;TextBlock fileLine=null,status=null;Window dialog=null;
        dialog=OpenExportPanel(session,out choose,out close,out fileLine,out status,async delegate{
            if(exportWatchSession!=session || watchWindow!=dialog || exportWatchCancel!=null)return;
            if(!CanWatch(id)){CloseWatch();return;}
            var picker=ExportPicker();
            if(picker.ShowDialog(dialog)!=true || exportWatchSession!=session || watchWindow!=dialog)return;
            if(!CanWatch(id)){CloseWatch();return;}
            string path=picker.FileName;
            if(!HasExportExtension(path)){status.Text="Choose a .pdf or .zip file.";return;}
            string fileName=Path.GetFileName(path);
            fileLine.Text=Ui.Facts(fileName,Path.GetDirectoryName(path));fileLine.ToolTip=path;fileLine.Visibility=Visibility.Visible;
            await RunExportWatch(session,dialog,fileName,choose,close,status,delegate{
                var proof=new ExportProof(path);
                return delegate(CancellationToken pollStop){return proof.Poll(pollStop);};
            },delegate{return CanWatch(id);},ExportPollMs);
        });
    }

    async Task RunExportWatch(long session,Window dialog,string fileName,Button choose,Button close,TextBlock status,
        Func<CancellationToken,Func<CancellationToken,string>> arm,Func<bool> canContinue,int pollMs){
        choose.IsEnabled=false;SetWatchButton(close,"Stop","Stop watching and close");status.Text="Preparing watch.";
        var cancel=new CancellationTokenSource();exportWatchCancel=cancel;var token=cancel.Token;
        try{
            Func<CancellationToken,string> poll=null;
            try{poll=await Task.Run(()=>arm(token),token);}catch(OperationCanceledException){return;}catch(Exception){poll=null;}
            if(!ExportCurrent(session,dialog,token))return;
            if(!canContinue()){CloseWatch();return;}
            if(poll==null){
                choose.IsEnabled=true;SetWatchButton(close,"Close","Close");
                status.Text="Could not watch that destination. Choose a local .pdf or .zip file in an existing folder.";return;
            }
            choose.Visibility=Visibility.Collapsed;
            status.Text="Waiting for "+fileName+". You can export now and keep working in another app.";
            SetExportStatus("Watching for "+fileName);
            while(ExportCurrent(session,dialog,token)){
                if(!canContinue()){CloseWatch();return;}
                string message;
                try{message=await Task.Run(()=>poll(token),token);}
                catch(OperationCanceledException){return;}
                catch(Exception){message="Could not continue watching that file. Watching stopped.";}
                if(!ExportCurrent(session,dialog,token))return;
                if(!canContinue()){CloseWatch();return;}
                if(message!=null){
                    string finalMessage=SafeExportMessage(message,"Export watch finished.");
                    status.Text=finalMessage;SetWatchButton(close,"Close","Close");
                    SetExportStatus(finalMessage);Add("Export",finalMessage);
                    if(!testing)System.Media.SystemSounds.Asterisk.Play();
                    return;
                }
                try{await Task.Delay(pollMs,token);}catch(OperationCanceledException){return;}
            }
        }finally{if(exportWatchCancel==cancel)exportWatchCancel=null;cancel.Dispose();}
    }

    async Task Check_ExportWatch(){
        if(!HasExportExtension("report.pdf") || !HasExportExtension("ARCHIVE.ZIP") ||
            HasExportExtension("notes.txt") || HasExportExtension("") || HasExportExtension("a.pdf.tmp"))
            throw new Exception("Export watch extension check failed");
        var picker=ExportPicker();
        if(picker.CheckFileExists || picker.CreatePrompt || picker.OverwritePrompt || picker.DereferenceLinks ||
            !picker.AddExtension || !picker.Filter.Contains("*.pdf") || !picker.Filter.Contains("*.zip"))
            throw new Exception("Export picker must not create or prompt to overwrite files");
        int priorVendor=cfg.Vendor;
        try{
            cfg.Vendor=0;var hidden=new ContextMenu();AddWatchChoice(hidden,"0-0");
            if(hidden.Items.Count!=0)throw new Exception("Export watch menu appeared outside Local commands");
            cfg.Vendor=7;var menu=new ContextMenu();AddWatchChoice(menu,"0-0");
            var item=menu.Items.OfType<MenuItem>().FirstOrDefault(m=>(string)m.Header=="Watch for an export");
            if(item==null || item.IsEnabled)throw new Exception("Export watch menu check failed");
            CloseWatch();Button c,b;TextBlock f,t;long s1=++exportWatchSession;
            var d1=OpenExportPanel(s1,out c,out b,out f,out t,null);
            await RunExportWatch(s1,d1,"bad.pdf",c,b,t,delegate{throw new ArgumentException("invalid");},delegate{return true;},10);
            if(!c.IsEnabled || t.Text.StartsWith("Waiting"))throw new Exception("Export watch showed waiting after a failed arm");
            int polls=0;bool armOffUi=false,pollOffUi=false;var armGate=new ManualResetEventSlim(false);
            var armed=RunExportWatch(s1,d1,"report.pdf",c,b,t,delegate{
                armOffUi=!win.Dispatcher.CheckAccess();armGate.Wait(2000);
                return delegate{pollOffUi=!win.Dispatcher.CheckAccess();return ++polls<2?null:"Export report.pdf arrived.";};
            },delegate{return true;},10);
            bool waitingBeforeArm=t.Text.StartsWith("Waiting") || states.ContainsKey("export_watch");
            armGate.Set();await armed;armGate.Dispose();
            if(waitingBeforeArm || !armOffUi || !pollOffUi || polls!=2 || d1.IsActive || t.Text!="Export report.pdf arrived." || (string)b.Content!="Close")
                throw new Exception("Export watch did not report terminal result");
            CloseWatch();long s2=++exportWatchSession;var d2=OpenExportPanel(s2,out c,out b,out f,out t,null);
            var started=new ManualResetEventSlim(false);var release=new ManualResetEventSlim(false);
            var lateRun=RunExportWatch(s2,d2,"late.zip",c,b,t,delegate{
                return delegate{started.Set();release.Wait(2000);return "Late result should be ignored.";};
            },delegate{return true;},10);
            for(int i=0;i<50 && !started.IsSet;i++)await Task.Delay(10);
            d2.Close();release.Set();await lateRun;started.Dispose();release.Dispose();
            if(Status.Text.Contains("Late result") || t.Text.Contains("Late result") || states.ContainsKey("export_watch"))
                throw new Exception("Export watch accepted a late result after cancellation");
        }finally{cfg.Vendor=priorVendor;CloseWatch();Back();}
    }
}
