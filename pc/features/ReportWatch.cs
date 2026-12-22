using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;

// One selected path, including an export that does not exist yet. Only the worker
// touches file contents. A stable snapshot is evidence of bytes, never of authorship.
sealed class ReportWatch {
    const int Limit=8*1024*1024;
    readonly string path;
    byte[] candidate,previous;
    Dictionary<string,string> last;
    string report;
    public string Headline{get;private set;}
    public string Summary{get;private set;}
    public readonly List<KeyValuePair<string,string>> Changes=new List<KeyValuePair<string,string>>();
    public bool Current{get;private set;}
    public int Reviews{get;private set;}
    public ReportWatch(string path){this.path=path;}

    byte[] Read(){
        LocalText.ValidateReport(path);
        if((File.GetAttributes(path)&(FileAttributes.Offline|FileAttributes.Directory|FileAttributes.System))!=0)
            throw new InvalidDataException();
        using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
            LocalText.Identity(stream,path);
            if(stream.Length>Limit)throw new InvalidDataException();
            return LocalText.Bytes(stream,Limit);
        }
    }

    static string Short(string s,int start=0){
        if(start>0)s="…"+s.Substring(start);
        if(s.Length>140)s=s.Substring(0,Char.IsHighSurrogate(s[139])?139:140)+"…";
        return Visible(s);
    }
    static string Visible(string s){
        return new string(s.Select(c=>Char.IsControl(c) || Char.GetUnicodeCategory(c)==
            System.Globalization.UnicodeCategory.Format?' ':c).ToArray());
    }
    static string Words(string s){return String.Join(" ",Visible(s).Split((char[])null,StringSplitOptions.RemoveEmptyEntries));}
    // Both versions from a little before the first place they look different, so the edit itself is on screen.
    static string Edit(string old,string value){
        if(Words(old)==Words(value))return "Only spaces or hidden characters changed: "+Short(value);
        string a=Visible(old),b=Visible(value);
        int at=0,most=Math.Min(a.Length,b.Length);
        while(at<most && a[at]==b[at])at++;
        int start=Math.Max(a.Length,b.Length)<=140 || at<=100?0:at-60;
        if(start>0 && Char.IsLowSurrogate(a[start]))start--;
        return Short(old,start)+"  →  "+Short(value,start);
    }
    void Difference(Dictionary<string,string> before,Dictionary<string,string> after,CancellationToken stop){
        Changes.Clear();
        if(before==null){Headline="First version reviewed";return;}
        int added=0,removed=0,edited=0;
        foreach(string key in before.Keys.Union(after.Keys)){
            stop.ThrowIfCancellationRequested();
            string old,value;
            if(!before.TryGetValue(key,out old))added++;
            else if(!after.ContainsKey(key))removed++;
            else if(before[key]!=after[key])edited++;
            else continue;
            after.TryGetValue(key,out value);
            if(Changes.Count<25)Changes.Add(new KeyValuePair<string,string>(Short(key),
                old==null?"Added    "+Short(value):value==null?"Removed    "+Short(old):Edit(old,value)));
        }
        Headline=Ui.Facts(edited==0?"":edited+" changed",added==0?"":added+" added",removed==0?"":removed+" removed");
        if(Headline=="")Headline="No visible text changes";
        if(added+removed+edited>Changes.Count)Summary="Showing the first 25 changes.\r\n"+Summary;
    }
    string Review(byte[] bytes,CancellationToken stop,out Dictionary<string,string> rows){
        rows=new Dictionary<string,string>();
        string summary;
        if(path.EndsWith(".csv",StringComparison.OrdinalIgnoreCase)){
            string text=new UTF8Encoding(false,true).GetString(bytes).TrimStart('\uFEFF');
            if(String.IsNullOrWhiteSpace(text) || text.Contains('\0'))throw new InvalidDataException();
            using(var input=new StringReader(text)){
                string line;
                while((line=input.ReadLine())!=null){
                    stop.ThrowIfCancellationRequested();
                    if(rows.Count>=50000)throw new InvalidDataException();
                    rows.Add("Line "+(rows.Count+1),line);
                }
            }
            summary=rows.Count+" lines in the CSV file. Comparisons use line numbers, including the header.";
        }else{
            var version=new ProjectVault.Version();
            version.Files.Add(Path.GetFileName(path),bytes);
            var book=ProjectEvidence.Read(version,stop);
            if(book.Sheets.Count==0 || book.Skipped.Count!=0 || book.Partial.Count!=0)
                throw new InvalidDataException();
            int room=48000000;
            foreach(var sheet in book.Sheets)foreach(var cell in sheet.Cells){
                stop.ThrowIfCancellationRequested();
                if(cell.Hidden)continue;
                string key=sheet.Name+" / "+cell.Address;
                if(rows.ContainsKey(key) || rows.Count>=50000)throw new InvalidDataException();
                string value=cell.FullValue;
                if(cell.Formula!=null){
                    // A shared formula is written once: the cells that follow it carry a copy in Formula.
                    value="="+(cell.FullFormula==""?cell.Formula:cell.FullFormula)+"   "+value;
                    if((room-=value.Length)<0)throw new InvalidDataException();
                }
                rows.Add(key,value);
            }
            if(rows.Count==0)throw new InvalidDataException();
            var issues=WorkbookAudit.Review(book,stop);
            summary=issues.Count==0?"No issues found by these checks. This does not verify the workbook.":
                String.Join("\r\n\r\n",issues.Take(12).Select(i=>i.Title+"   ·   "+
                    Short(i.Source.Substring(Path.GetFileName(path).Length).TrimStart(' ','/'))+" / "+
                    Short(i.Address)+"\r\n"+Short(i.Why)));
            if(issues.Count>12)summary+="\r\nShowing the first 12 findings.";
            summary+="\r\n\r\nChecks use stored values and formula patterns. Hidden rows and sheets are skipped.";
        }
        return summary;
    }

    // Called serially at the poll interval. Interruptions discard the candidate.
    public string Poll(CancellationToken stop){
        stop.ThrowIfCancellationRequested();
        Current=false;
        try{
            var bytes=Read();
            if(bytes.Length==0){candidate=null;return "The file is empty. Waiting for data.";}
            if(previous!=null && previous.SequenceEqual(bytes)){candidate=null;Current=true;return report;}
            if(candidate==null || !candidate.SequenceEqual(bytes)){
                candidate=bytes;
                return "Waiting for a second matching read.";
            }
            Dictionary<string,string> next;
            string review=Review(bytes,stop,out next);
            stop.ThrowIfCancellationRequested();
            if(!bytes.SequenceEqual(Read())){candidate=null;return "The file changed during review. Checking again.";}
            stop.ThrowIfCancellationRequested();
            Summary=review;
            Difference(last,next,stop);
            previous=bytes;last=next;candidate=null;Reviews++;Current=true;
            report=Headline+"\r\n"+String.Join("\r\n",Changes.Select(c=>c.Key+"    "+c.Value))+"\r\n"+Summary;
            return report;
        }catch(FileNotFoundException){
            candidate=null;return "Waiting for the selected file to appear.";
        }catch(OnlineOnlyException e){
            candidate=null;return e.Message;
        }catch(InvalidDataException){
            candidate=null;return "Check the file format and size. The limit is 8 MB and 50,000 lines or visible cells.";
        }catch(DecoderFallbackException){
            candidate=null;return "Waiting for a UTF-8 CSV file.";
        }catch(IOException){
            candidate=null;return "Waiting for a readable local file. Linked files and folders are excluded.";
        }
    }
}

partial class Desktop {
    bool CanWatchReport(){
        return watchWindow==null && !sessionLocked && !closing && !liveOn && CanFindApp();
    }
    void OpenReportWatch(){
        if(!CanWatchReport())return;
        var owner=Floating?bubble:win;
        var picker=new Microsoft.Win32.OpenFileDialog{Title="Choose a report or enter its expected file name",
            Filter="Local reports (*.xlsx, *.csv)|*.xlsx;*.csv",DereferenceLinks=false,CheckFileExists=false,
            AddExtension=false};
        if(picker.ShowDialog(owner)!=true || !CanWatchReport())return;
        ShowReportWatch(owner,picker.FileName);
    }
    void ShowReportWatch(Window owner,string path){
        var dialog=new Window{Owner=owner,Title="Watch a report",Width=Theme.DialogWidth,
            WindowStartupLocation=WindowStartupLocation.CenterOwner,SizeToContent=SizeToContent.Height};
        watchWindow=dialog;
        Ui.Paint(dialog,Window.BackgroundProperty,Token.Ground);
        Ui.Paint(dialog,Window.ForegroundProperty,Token.Ink);
        dialog.SourceInitialized+=delegate{Chrome(dialog);};
        var panel=new StackPanel{Margin=Theme.WindowPad};
        var status=Ui.Note("Reading locally. Keep working in your other windows.");
        var title=Ui.Text(Path.GetFileName(path),Theme.BodyStrong,Token.Ink);
        title.ToolTip=path;
        panel.Children.Add(title);
        var head=Ui.Text("Checking the file",Theme.SayLarge,Token.Ink);
        head.Margin=Theme.RowPad;
        head.TextWrapping=TextWrapping.Wrap;
        panel.Children.Add(head);
        var rows=new StackPanel();
        var scroller=new ScrollViewer{Content=rows,MaxHeight=Theme.MenuMax,
            HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        panel.Children.Add(scroller);
        panel.Children.Add(status);
        panel.Children.Add(Ui.Note("Only this file, for 15 minutes. No uploads or edits."));
        var close=Ui.Plain("Stop watching","Stop watching this report",CloseWatch);
        panel.Children.Add(close);
        dialog.Content=panel;
        var watch=new ReportWatch(path);
        var cancel=new CancellationTokenSource();
        var token=cancel.Token;
        var clock=Stopwatch.StartNew();
        var timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(2)};
        bool reading=false;
        string shown=null,reviewed="";
        Action<string> finish=message=>{
            timer.Stop();cancel.Cancel();status.Text=message;
            close.Content="Close";
            System.Windows.Automation.AutomationProperties.SetName(close,"Close");
        };
        Func<bool> ended=delegate{
            if(token.IsCancellationRequested)return true;
            if(sessionLocked || closing || watchWindow!=dialog){dialog.Close();return true;}
            if(clock.Elapsed.TotalMinutes<15)return false;
            finish("Watching ended after 15 minutes.");
            return true;
        };
        timer.Tick+=async delegate{
            if(ended() || reading)return;
            reading=true;
            int before=watch.Reviews;
            string result;
            try{result=await Task.Run(()=>watch.Poll(token));}
            catch(OperationCanceledException){return;}
            catch(Exception){
                if(ended())return;
                rows.Children.Clear();head.Text="Choose a readable local report without links.";
                finish("Watching stopped.");return;
            }finally{reading=false;}
            if(ended())return;
            if(watch.Reviews>before){
                reviewed="Version "+watch.Reviews+" reviewed at "+DateTime.Now.ToShortTimeString()+". Watching for changes.";
                if(!testing)System.Media.SystemSounds.Asterisk.Play();
            }
            if(shown!=result || watch.Reviews>before){
                shown=result;
                rows.Children.Clear();
                head.Text=watch.Current?watch.Headline:"Waiting for a report";
                if(watch.Current){
                    foreach(var change in watch.Changes)rows.Children.Add(Ui.Row(change.Key,change.Value));
                    rows.Children.Add(Ui.Note(watch.Summary));
                }
                status.Text=watch.Current?reviewed:result;
                scroller.ScrollToTop();
            }
        };
        dialog.PreviewKeyDown+=(s,e)=>{if(e.Key==Key.Escape){e.Handled=true;dialog.Close();}};
        dialog.Closed+=delegate{timer.Stop();cancel.Cancel();cancel.Dispose();watchWindow=null;};
        dialog.Show();timer.Start();
    }

    Task Check_ReportWatch(){
        var root=Directory.CreateDirectory(Path.Combine(Path.GetTempPath(),"JumpWatch-"+Guid.NewGuid().ToString("N")));
        string csv=Path.Combine(root.FullName,"quote.csv"),book=Path.Combine(root.FullName,"export.xlsx");
        var token=CancellationToken.None;
        try{
            var watch=new ReportWatch(csv);
            watch.Poll(token);
            File.WriteAllText(csv,"");
            watch.Poll(token);
            File.WriteAllText(csv,"Price\n12");
            watch.Poll(token);
            File.WriteAllText(csv,"Price\n13");
            watch.Poll(token);
            if(watch.Reviews!=0)throw new Exception("Reviewed an unfinished report");
            watch.Poll(token);watch.Poll(token);
            if(watch.Reviews!=1)throw new Exception("Missed or repeated the first review");
            using(File.Open(csv,FileMode.Open,FileAccess.ReadWrite,FileShare.None))watch.Poll(token);
            File.WriteAllText(csv,"Price\n18\n20");
            watch.Poll(token);
            var review=watch.Poll(token);
            if(watch.Reviews!=2 || !review.Contains("13  →  18") || !review.Contains("1 added"))
                throw new Exception("Missed a changed or added line");
            try{watch.Poll(new CancellationToken(true));throw new Exception("Ignored stop");}
            catch(OperationCanceledException){}
            var excel=new ReportWatch(book);
            File.WriteAllText(book,"unfinished");
            excel.Poll(token);excel.Poll(token);
            if(excel.Reviews!=0)throw new Exception("Accepted an unreadable workbook");
            File.Delete(book);
            var table=new DeskSheet.Table{Columns=new[]{"Price"}};
            table.Rows.Add(new DeskSheet.Row{Item="Keyboard",Cells=new[]{"23"}});
            var now=DateTime.Now;
            DeskFiles.SaveWorkbook(book,"Quotes",table,now);
            excel.Poll(token);
            if(!excel.Poll(token).Contains("Checks use stored values"))throw new Exception("Missing workbook audit");
            File.Delete(book);
            table.Rows[0].Cells[0]="24";
            DeskFiles.SaveWorkbook(book,"Quotes",table,now);
            excel.Poll(token);
            review=excel.Poll(token);
            if(!review.Contains("Comparison / B2") || !review.Contains("23  →  24"))
                throw new Exception("Missing workbook change");
        }finally{
            File.Delete(csv);File.Delete(book);root.Delete();
        }
        return Task.FromResult(true);
    }
}
