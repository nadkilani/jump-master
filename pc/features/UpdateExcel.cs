using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

// Read-only Excel selection helper for the update paste dialog.
// Reads only after an explicit button press, keeps COM on one STA thread,
// releases every acquired COM reference, and never writes to or quits Excel.
static class UpdateExcel {
    public const int MaxRows=21;     // header + up to 20 items
    public const int MaxColumns=9;   // item + up to 6 facts + optional Source and Notes
    const int ReadTimeoutMs=12000;
    const int XlWorksheet=-4167;

    public const string FallbackMessage="Could not read the Excel selection. Copy the cells in Excel and press Ctrl+V here instead.";
    public const string OverwriteMessage="Clear the table cells box first so Excel does not overwrite your edits.";
    const string UnavailableMessage="Excel is not open with a worksheet. Open Excel and select cells, or copy them and press Ctrl+V here.";
    const string BusyMessage="Excel is busy or editing a cell. Finish in Excel and try again, or copy the cells and press Ctrl+V here.";
    const string TimeoutMessage="Excel did not respond in time. Close any open Excel dialogs and try again, or press Ctrl+V here.";
    const string AmbiguousAppMessage="More than 1 Excel window is open. Keep 1 Excel window open, or copy the cells and press Ctrl+V here.";
    const string NoSelectionMessage="Select a table with headings in Excel, or copy the cells and press Ctrl+V here.";
    const string AmbiguousSelectionMessage="Select 1 contiguous cell range on 1 worksheet in Excel, or copy the cells and press Ctrl+V here.";
    const string DisplayFormulasMessage="Turn off formula view in Excel so displayed values can be read, or copy the cells and press Ctrl+V here.";
    const string TooSmallMessage="Select a header row and at least 1 item across 2 or more columns in Excel.";
    const string TooLargeMessage="Select up to 21 rows including the header and up to 9 columns in Excel.";
    const string HiddenMessage="The Excel selection includes hidden or filtered cells. Show those cells or copy visible cells and press Ctrl+V here.";
    const string MergedMessage="The Excel selection includes merged cells. Unmerge them first, or copy the values and press Ctrl+V here.";
    const string OverflowMessage="Some selected Excel cells show ####. Widen those columns in Excel and try again.";
    const string UnavailableValueMessage="Some selected Excel cells contain errors or unavailable values. Fix them in Excel and try again.";
    const string UnsafeValueMessage="Some selected Excel cells contain unsafe text or formula prefixes. Review those values in Excel before using them.";
    const string TooLongMessage="Select up to 32,000 characters in Excel, or paste a smaller table here.";
    const string ChangedMessage="The Excel selection changed while reading it. Keep the cells selected and try again.";

    static readonly Regex AddressPattern=new Regex(@"^\$?[A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?$",RegexOptions.CultureInvariant);
    // A call, as in SUM(, or something outside the cell's sheet, as in Sheet2!A1 or cmd|'/C calc'!A0.
    static readonly Regex FormulaPart=new Regex(@"\p{L}[\w.]*\(|![\w$'#]",RegexOptions.CultureInvariant);
    static readonly HashSet<string> ErrorTokens=new HashSet<string>(StringComparer.OrdinalIgnoreCase){
        "#NULL!","#DIV/0!","#VALUE!","#REF!","#NAME?","#NUM!","#N/A",
        "#GETTING_DATA","#SPILL!","#CALC!","#FIELD!","#CONNECT!","#BLOCKED!","#UNKNOWN!","#BUSY!","#EXTERNAL!"
    };

    public sealed class SelectionSnapshot {
        public string Workbook;
        public string Sheet;
        public string Address;
        public string[,] DisplayTexts;
        public object[,] RawValues;
        public int AreaCount;
        public int SelectedSheetCount;
        public bool HasHiddenRows;
        public bool HasHiddenColumns;
        public bool HasMergedCells;
        public bool DisplayFormulas;
        public bool IsWorksheet;
        public bool HasActiveChart;
    }

    public sealed class SelectionResult {
        public string Workbook;
        public string Sheet;
        public string Range;
        public string Summary;
        public string Tsv;
        public int Rows;
        public int Columns;
    }

    public static bool CanFillInput(string currentText){
        return String.IsNullOrWhiteSpace(currentText);
    }

    public static async Task<SelectionResult> ReadActiveSelectionAsync(CancellationToken token){
        var done=new TaskCompletionSource<SelectionResult>();
        using(var linked=CancellationTokenSource.CreateLinkedTokenSource(token)){
            var inner=linked.Token;
            var thread=new Thread(delegate(){
                try{
                    var snapshot=ReadSnapshotOnSta(inner);
                    done.TrySetResult(ValidateAndFormat(snapshot));
                }catch(OperationCanceledException){
                    done.TrySetCanceled();
                }catch(InvalidDataException e){
                    done.TrySetException(e);
                }catch(COMException){
                    done.TrySetException(new InvalidDataException(FallbackMessage));
                }catch(Exception){
                    done.TrySetException(new InvalidDataException(FallbackMessage));
                }
            });
            thread.IsBackground=true;
            thread.SetApartmentState(ApartmentState.STA);
            thread.Start();

            var wait=Task.Delay(ReadTimeoutMs,linked.Token);
            if(await Task.WhenAny(done.Task,wait)!=done.Task){
                token.ThrowIfCancellationRequested();
                linked.Cancel();
                throw new InvalidDataException(TimeoutMessage);
            }
            linked.Cancel();
            token.ThrowIfCancellationRequested();
            return await done.Task;
        }
    }

    // Pure validation and TSV formatting used both by live COM reads and offline self-checks.
    public static SelectionResult ValidateAndFormat(SelectionSnapshot snapshot){
        if(snapshot==null)throw new InvalidDataException(NoSelectionMessage);
        if(snapshot.HasActiveChart || !snapshot.IsWorksheet || snapshot.SelectedSheetCount!=1 || snapshot.AreaCount!=1)
            throw new InvalidDataException(AmbiguousSelectionMessage);
        if(snapshot.DisplayFormulas)throw new InvalidDataException(DisplayFormulasMessage);
        if(snapshot.HasMergedCells)throw new InvalidDataException(MergedMessage);
        if(snapshot.HasHiddenRows || snapshot.HasHiddenColumns)throw new InvalidDataException(HiddenMessage);

        string range=CleanRange(snapshot.Address);
        if(range==null)throw new InvalidDataException(AmbiguousSelectionMessage);

        var texts=snapshot.DisplayTexts;
        var raw=snapshot.RawValues;
        if(texts==null || raw==null)throw new InvalidDataException(UnavailableValueMessage);
        int rows=texts.GetLength(0), cols=texts.GetLength(1);
        if(rows!=raw.GetLength(0) || cols!=raw.GetLength(1))throw new InvalidDataException(UnavailableValueMessage);
        if(rows<2 || cols<2)throw new InvalidDataException(TooSmallMessage);
        if(rows>MaxRows || cols>MaxColumns)throw new InvalidDataException(TooLargeMessage);

        int tr0=texts.GetLowerBound(0), tc0=texts.GetLowerBound(1);
        int rr0=raw.GetLowerBound(0), rc0=raw.GetLowerBound(1);
        var tsv=new StringBuilder();
        for(int r=0;r<rows;r++){
            if(r>0)tsv.Append("\r\n");
            for(int c=0;c<cols;c++){
                if(c>0)tsv.Append('\t');
                string cell=ValidateCell(texts[tr0+r,tc0+c],raw[rr0+r,rc0+c]);
                AppendTsvCell(tsv,cell);
                if(tsv.Length>UpdateInput.MaxChars)throw new InvalidDataException(TooLongMessage);
            }
        }
        string formatted=tsv.ToString();
        // Reuse the single table-shape and length validator from UpdateInput.
        UpdateInput.LoadPasted(formatted);

        string book=CleanLabel(snapshot.Workbook,80);
        string sheet=CleanLabel(snapshot.Sheet,60);
        if(sheet=="")sheet="Sheet";
        string location=sheet+"!"+range;
        string shape=rows+" rows, "+cols+" columns";
        string summary=book==""?(location+" ("+shape+")"):(book+" \u00b7 "+location+" ("+shape+")");
        return new SelectionResult{
            Workbook=book,
            Sheet=sheet,
            Range=range,
            Summary=summary,
            Tsv=formatted,
            Rows=rows,
            Columns=cols
        };
    }

    static string ValidateCell(string displayed,object raw){
        if(displayed==null)throw new InvalidDataException(UnavailableValueMessage);
        if(!IsAllowedRawValue(raw))throw new InvalidDataException(UnavailableValueMessage);
        if(HasUnsafeControls(displayed))throw new InvalidDataException(UnsafeValueMessage);

        string trimmed=displayed.Trim();
        if(IsOverflow(trimmed,raw))throw new InvalidDataException(OverflowMessage);
        if(trimmed!="" && ErrorTokens.Contains(trimmed))throw new InvalidDataException(UnavailableValueMessage);
        if(trimmed=="" && HasVisibleRawValue(raw))throw new InvalidDataException(UnavailableValueMessage);
        if(IsUnsafePrefix(trimmed))throw new InvalidDataException(UnsafeValueMessage);
        return trimmed;
    }

    static bool IsAllowedRawValue(object raw){
        if(raw==null || raw is DBNull || raw is string || raw is bool)return true;
        if(raw is double){
            double number=(double)raw;
            return !Double.IsNaN(number) && !Double.IsInfinity(number);
        }
        // Excel COM returns Int32 (CVErr) for cell errors and non-primitives for unavailable/rich types.
        return false;
    }

    static bool HasVisibleRawValue(object raw){
        if(raw==null || raw is DBNull)return false;
        string s=raw as string;
        if(s!=null)return !String.IsNullOrWhiteSpace(s);
        return true;
    }

    static bool IsOverflow(string trimmed,object raw){
        if(trimmed=="")return false;
        bool allHash=true;
        for(int i=0;i<trimmed.Length;i++){
            if(trimmed[i]!='#'){allHash=false;break;}
        }
        if(!allHash)return false;
        return trimmed.Length>=3 || raw is double;
    }

    static bool HasUnsafeControls(string text){
        if(DeskFiles.Clean(text)!=text)return true;
        for(int i=0;i<text.Length;i++){
            char c=text[i];
            if((c>=0x7F && c<=0x9F) || (c>=0x202A && c<=0x202E) || (c>=0x2066 && c<=0x2069) ||
               c==0x200E || c==0x200F || c==0x061C)return true;
        }
        return false;
    }

    // Every file of an update holds these cells as text, so "-5 days" and "- Ship Friday" are only words.
    // What would call or reach outside if someone typed it into a cell is still refused.
    static bool IsUnsafePrefix(string trimmed){
        if(trimmed=="")return false;
        return trimmed[0]=='=' || ("+-@".IndexOf(trimmed[0])>=0 && FormulaPart.IsMatch(trimmed));
    }

    static void AppendTsvCell(StringBuilder sb,string value){
        if(value.IndexOfAny(new[]{'\t','\r','\n','"'})<0){
            sb.Append(value);
            return;
        }
        sb.Append('"');
        for(int i=0;i<value.Length;i++){
            char c=value[i];
            if(c=='"')sb.Append("\"\"");
            else sb.Append(c);
        }
        sb.Append('"');
    }

    static string CleanRange(string address){
        if(String.IsNullOrWhiteSpace(address))return null;
        string s=address.Trim();
        if(!AddressPattern.IsMatch(s))return null;
        return s.Replace("$","");
    }

    static string CleanLabel(string text,int maxLength){
        if(String.IsNullOrWhiteSpace(text))return "";
        string cleaned=Regex.Replace(DeskFiles.Clean(text),@"[\s\p{Cc}\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]+"," ").Trim();
        if(cleaned.Length>maxLength)cleaned=cleaned.Substring(0,maxLength).TrimEnd();
        return cleaned;
    }

    static bool IsTrue(object value){
        return value is bool && (bool)value;
    }

    static int FindSingleExcelProcess(){
        Process[] processes=Process.GetProcessesByName("EXCEL");
        int visibleCount=0, visiblePid=0, totalCount=processes.Length, singlePid=0;
        try{
            foreach(var p in processes){
                try{
                    singlePid=p.Id;
                    if(p.MainWindowHandle!=IntPtr.Zero){
                        visibleCount++;
                        visiblePid=p.Id;
                    }
                }catch(Exception){}
            }
        }finally{
            foreach(var p in processes){
                try{p.Dispose();}catch(Exception){}
            }
        }
        if(totalCount==0)throw new InvalidDataException(UnavailableMessage);
        if(visibleCount>1)throw new InvalidDataException(AmbiguousAppMessage);
        if(visibleCount==1)return visiblePid;
        if(totalCount>1)throw new InvalidDataException(AmbiguousAppMessage);
        return singlePid;
    }

    static SelectionSnapshot ReadSnapshotOnSta(CancellationToken token){
        token.ThrowIfCancellationRequested();
        int expectedPid=FindSingleExcelProcess();
        using(var com=new ComScope()){
            object excelObj;
            try{
                excelObj=com.Track(Marshal.GetActiveObject("Excel.Application"));
            }catch(COMException){
                throw new InvalidDataException(UnavailableMessage);
            }
            if(excelObj==null)throw new InvalidDataException(UnavailableMessage);
            dynamic excel=excelObj;

            if(!IsTrue((object)excel.Visible))throw new InvalidDataException(UnavailableMessage);
            if(!IsTrue((object)excel.Ready))throw new InvalidDataException(BusyMessage);

            object windowObj=com.Track((object)excel.ActiveWindow);
            if(windowObj==null)throw new InvalidDataException(UnavailableMessage);
            dynamic window=windowObj;
            int hwnd=Convert.ToInt32((object)window.Hwnd);
            int pid=Overlay.ProcessOf(new IntPtr(hwnd));
            if(pid!=expectedPid)throw new InvalidDataException(AmbiguousAppMessage);

            object activeChartObj=com.Track((object)excel.ActiveChart);
            if(activeChartObj!=null)throw new InvalidDataException(AmbiguousSelectionMessage);

            object activeSheetObj=com.Track((object)excel.ActiveSheet);
            if(activeSheetObj==null)throw new InvalidDataException(NoSelectionMessage);
            dynamic activeSheet=activeSheetObj;
            if(Convert.ToInt32((object)activeSheet.Type)!=XlWorksheet)
                throw new InvalidDataException(AmbiguousSelectionMessage);
            string activeSheetName=activeSheet.Name as string;

            object selectedSheetsObj=com.Track((object)window.SelectedSheets);
            int selectedSheetCount=selectedSheetsObj==null?0:Convert.ToInt32((object)((dynamic)selectedSheetsObj).Count);
            if(selectedSheetCount!=1)throw new InvalidDataException(AmbiguousSelectionMessage);

            if(IsTrue((object)window.DisplayFormulas))throw new InvalidDataException(DisplayFormulasMessage);

            object selectionObj=com.Track((object)excel.Selection);
            if(selectionObj==null)throw new InvalidDataException(NoSelectionMessage);
            dynamic selection=selectionObj;

            object areasObj;
            try{
                areasObj=com.Track((object)selection.Areas);
            }catch(Exception){
                throw new InvalidDataException(NoSelectionMessage);
            }
            if(areasObj==null || Convert.ToInt32((object)((dynamic)areasObj).Count)!=1)
                throw new InvalidDataException(AmbiguousSelectionMessage);

            object rangeSheetObj=com.Track((object)selection.Worksheet);
            if(rangeSheetObj==null)throw new InvalidDataException(NoSelectionMessage);
            dynamic rangeSheet=rangeSheetObj;
            string sheetName=rangeSheet.Name as string;
            if(Convert.ToInt32((object)rangeSheet.Type)!=XlWorksheet ||
               !String.Equals(sheetName,activeSheetName,StringComparison.Ordinal))
                throw new InvalidDataException(AmbiguousSelectionMessage);

            object bookObj=com.Track((object)rangeSheet.Parent);
            string bookName=bookObj==null?"":(((dynamic)bookObj).Name as string ?? "");

            object rowsObj=com.Track((object)selection.Rows);
            object colsObj=com.Track((object)selection.Columns);
            int rowCount=Convert.ToInt32((object)((dynamic)rowsObj).Count);
            int colCount=Convert.ToInt32((object)((dynamic)colsObj).Count);
            if(rowCount<2 || colCount<2)throw new InvalidDataException(TooSmallMessage);
            if(rowCount>MaxRows || colCount>MaxColumns)throw new InvalidDataException(TooLargeMessage);

            if(!Object.Equals((object)selection.MergeCells,false))throw new InvalidDataException(MergedMessage);
            object entireRowObj=com.Track((object)selection.EntireRow);
            if(!Object.Equals((object)((dynamic)entireRowObj).Hidden,false))throw new InvalidDataException(HiddenMessage);
            object entireColObj=com.Track((object)selection.EntireColumn);
            if(!Object.Equals((object)((dynamic)entireColObj).Hidden,false))throw new InvalidDataException(HiddenMessage);

            string address=selection.Address as string;
            if(CleanRange(address)==null)throw new InvalidDataException(AmbiguousSelectionMessage);

            token.ThrowIfCancellationRequested();
            object rawObj=selection.Value2;
            if(rawObj!=null && Marshal.IsComObject(rawObj)){
                ComScope.Release(rawObj);
                throw new InvalidDataException(UnavailableValueMessage);
            }
            object[,] rawValues=rawObj as object[,];
            if(rawValues==null || rawValues.GetLength(0)!=rowCount || rawValues.GetLength(1)!=colCount)
                throw new InvalidDataException(UnavailableValueMessage);

            object cellsObj=com.Track((object)selection.Cells);
            dynamic cells=cellsObj;
            var displayTexts=new string[rowCount,colCount];
            for(int r=1;r<=rowCount;r++){
                for(int c=1;c<=colCount;c++){
                    token.ThrowIfCancellationRequested();
                    object cellObj=cells[r,c];
                    try{
                        if(cellObj==null)throw new InvalidDataException(UnavailableValueMessage);
                        object textObj=((dynamic)cellObj).Text;
                        if(textObj!=null && Marshal.IsComObject(textObj)){
                            ComScope.Release(textObj);
                            throw new InvalidDataException(UnavailableValueMessage);
                        }
                        string text=textObj as string;
                        if(text==null)throw new InvalidDataException(UnavailableValueMessage);
                        displayTexts[r-1,c-1]=text;
                    }finally{
                        ComScope.Release(cellObj);
                    }
                }
            }

            // Re-verify the selection stayed unchanged and visible while cells were read.
            token.ThrowIfCancellationRequested();
            if(!IsTrue((object)excel.Ready))throw new InvalidDataException(BusyMessage);
            object latestSelObj=com.Track((object)excel.Selection);
            if(latestSelObj==null)throw new InvalidDataException(ChangedMessage);
            dynamic latestSel=latestSelObj;
            object latestAreasObj=com.Track((object)latestSel.Areas);
            object latestSheetObj=com.Track((object)latestSel.Worksheet);
            object latestRowObj=com.Track((object)selection.EntireRow);
            object latestColObj=com.Track((object)selection.EntireColumn);
            if(latestAreasObj==null || Convert.ToInt32((object)((dynamic)latestAreasObj).Count)!=1 ||
               latestSheetObj==null || !String.Equals(((dynamic)latestSheetObj).Name as string,sheetName,StringComparison.Ordinal) ||
               !String.Equals(latestSel.Address as string,address,StringComparison.Ordinal) ||
               !Object.Equals((object)selection.MergeCells,false) ||
               !Object.Equals((object)((dynamic)latestRowObj).Hidden,false) ||
               !Object.Equals((object)((dynamic)latestColObj).Hidden,false))
                throw new InvalidDataException(ChangedMessage);

            return new SelectionSnapshot{
                Workbook=bookName,
                Sheet=sheetName,
                Address=address,
                DisplayTexts=displayTexts,
                RawValues=rawValues,
                AreaCount=1,
                SelectedSheetCount=1,
                HasHiddenRows=false,
                HasHiddenColumns=false,
                HasMergedCells=false,
                DisplayFormulas=false,
                IsWorksheet=true,
                HasActiveChart=false
            };
        }
    }

    sealed class ComScope : IDisposable {
        readonly List<object> refs=new List<object>();

        public object Track(object value){
            if(value!=null && Marshal.IsComObject(value))refs.Add(value);
            return value;
        }

        public static void Release(object value){
            if(value!=null && Marshal.IsComObject(value)){
                try{Marshal.ReleaseComObject(value);}
                catch(Exception){}
            }
        }

        public void Dispose(){
            for(int i=refs.Count-1;i>=0;i--)Release(refs[i]);
            refs.Clear();
        }
    }
}

partial class Desktop {
    Task Check_UpdateExcel(){
        var valid=new UpdateExcel.SelectionSnapshot{
            Workbook="Q4.xlsx",
            Sheet="Summary",
            Address="$A$1:$D$3",
            DisplayTexts=new[,]{
                {"Team","Progress","Budget","Notes"},
                {"Website","85%","$1,250.00","On track"},
                {"Mobile","100%","-$40.00","Saved"}
            },
            RawValues=new object[,]{
                {"Team","Progress","Budget","Notes"},
                {"Website",0.85d,1250d,"On track"},
                {"Mobile",1d,-40d,"Saved"}
            },
            AreaCount=1,
            SelectedSheetCount=1,
            IsWorksheet=true
        };
        var result=UpdateExcel.ValidateAndFormat(valid);
        var table=UpdateInput.LoadPasted(result.Tsv);
        if(result.Sheet!="Summary" || result.Range!="A1:D3" || !result.Summary.Contains("A1:D3") ||
           table.Rows.Count!=2 || table.Rows[0].Cells[0]!="85%" || table.Rows[0].Cells[1]!="$1,250.00" ||
           table.Rows[1].Cells[1]!="-$40.00" || table.Rows[0].Notes!="On track")
            throw new InvalidOperationException("Excel selection did not preserve formatted values");

        if(!UpdateExcel.CanFillInput("") || !UpdateExcel.CanFillInput("   ") || UpdateExcel.CanFillInput("Team"+"\t"+"Progress"))
            throw new InvalidOperationException("Excel selection fill guard failed");

        Action<UpdateExcel.SelectionSnapshot,string> expectReject=delegate(UpdateExcel.SelectionSnapshot bad,string name){
            bool rejected=false;
            try{UpdateExcel.ValidateAndFormat(bad);}
            catch(InvalidDataException){rejected=true;}
            if(!rejected)throw new InvalidOperationException("Excel selection did not reject "+name);
        };

        expectReject(new UpdateExcel.SelectionSnapshot{
            Sheet="Summary",Address="A1:B2",DisplayTexts=new[,]{{"Team","Progress"},{"Website","85%"}},
            RawValues=new object[,]{{"Team","Progress"},{"Website",0.85d}},
            AreaCount=1,SelectedSheetCount=1,IsWorksheet=true,HasHiddenRows=true
        },"hidden rows");
        expectReject(new UpdateExcel.SelectionSnapshot{
            Sheet="Summary",Address="A1:B2",DisplayTexts=new[,]{{"Team","Progress"},{"Website","85%"}},
            RawValues=new object[,]{{"Team","Progress"},{"Website",0.85d}},
            AreaCount=1,SelectedSheetCount=1,IsWorksheet=true,HasMergedCells=true
        },"merged cells");
        expectReject(new UpdateExcel.SelectionSnapshot{
            Sheet="Summary",Address="A1:B2",DisplayTexts=new[,]{{"Team","Progress"},{"Website","85%"}},
            RawValues=new object[,]{{"Team","Progress"},{"Website",0.85d}},
            AreaCount=2,SelectedSheetCount=1,IsWorksheet=true
        },"multi-area selection");
        expectReject(new UpdateExcel.SelectionSnapshot{
            Sheet="Summary",Address="A1:B2",DisplayTexts=new[,]{{"Team","Progress"},{"Website","####"}},
            RawValues=new object[,]{{"Team","Progress"},{"Website",12500d}},
            AreaCount=1,SelectedSheetCount=1,IsWorksheet=true
        },"overflow cells");
        expectReject(new UpdateExcel.SelectionSnapshot{
            Sheet="Summary",Address="A1:B2",DisplayTexts=new[,]{{"Team","Progress"},{"Website","#DIV/0!"}},
            RawValues=new object[,]{{"Team","Progress"},{"Website",-2146826281}},
            AreaCount=1,SelectedSheetCount=1,IsWorksheet=true
        },"error cells");
        expectReject(new UpdateExcel.SelectionSnapshot{
            Sheet="Summary",Address="A1:B2",DisplayTexts=new[,]{{"Team","Progress"},{"Website","=CMD|'/C calc'!A0"}},
            RawValues=new object[,]{{"Team","Progress"},{"Website","=CMD|'/C calc'!A0"}},
            AreaCount=1,SelectedSheetCount=1,IsWorksheet=true
        },"unsafe formula prefix");

        return Task.FromResult(true);
    }
}
