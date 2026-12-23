using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Packaging;
using System.Linq;
using System.Security;
using System.Text;
using System.Text.RegularExpressions;

// What the desks make together: one comparison table, saved as a workbook and as a
// presentation. No interface here, so pc/check/desk runs these cases on any OS.
//
// Each desk is asked for the same named facts and answers "Price: ...; Free plan: ...;
// Source: ...". The table is read from those answers by name, so nothing is sent to a
// model a second time to combine them. A planning desk answers the same way with a task,
// the facts and the items, and the person reads the plan before any desk starts.
static class DeskSheet {
    public const int MostColumns=8, ColumnChars=40, CellChars=2000;
    public const string SourceName="Source", TaskName="Task", ColumnsName="Columns", ItemsName="Items";
    public const string EditedByHand="Edited by hand";
    static readonly string[] Kept={"Item",SourceName,"Notes","Result","Outcome"};

    public sealed class Row {
        public string Item="", Source="", Notes="", Outcome="";
        public string[] Cells=new string[0];
        public bool Finished;
        public bool Edited {get{return Outcome.EndsWith(EditedByHand,StringComparison.Ordinal);}}
    }
    public sealed class Table {
        public string[] Columns=new string[0];
        public string ItemHeading="Item";
        public bool FromFile=false;
        public string LocalOrigin="From the selected file";
        // A local table and finished research combined (pc/features/UpdateCombine.cs). Review holds
        // every figure the two give differently, in full: both are kept and nothing picks a winner.
        public string CombinedFrom;
        // How many figures both gave. With none there is nothing to agree or differ, and every file says so.
        public int Compared;
        public const string NothingCompared="No figures were compared: no item has the same fact from both sources.";
        public readonly List<string> Review=new List<string>();
        public readonly List<Row> Rows=new List<Row>();
        // The table as rows of text, header first: what a spreadsheet gets.
        public List<string[]> Flat(){
            var rows=new List<string[]>();
            bool named=Columns.Length>0;
            var head=new List<string>{ItemHeading};
            if(named){head.AddRange(Columns);head.Add(SourceName);head.Add("Notes");}else head.Add("Result");
            head.Add("Outcome");
            rows.Add(head.ToArray());
            foreach(var r in Rows){
                var line=new List<string>{r.Item};
                if(named){for(int i=0;i<Columns.Length;i++)line.Add(i<r.Cells.Length?r.Cells[i]:"");line.Add(r.Source);}
                line.Add(r.Notes);line.Add(r.Outcome);
                rows.Add(line.ToArray());
            }
            return rows;
        }
    }

    // A first task nobody has to write: three lines, pages anyone can read, a couple of minutes.
    // Trips are a month ahead of today, so an example never asks for a day that has passed.
    public sealed class Example {public string Name, Task, Columns; public string[] Lines;}
    public const int ExampleMinutes=5;
    static string Day(DateTime day){return day.ToString("dddd d MMMM yyyy",CultureInfo.InvariantCulture);}
    public static Example[] Examples(DateTime today){
        var friday=today.Date.AddDays(28);
        while(friday.DayOfWeek!=DayOfWeek.Friday)friday=friday.AddDays(1);
        return new[]{
            new Example{Name="Hotels",Task="Find the cheapest hotel rated 4 or higher in this part of Lisbon for 2 adults, from "+Day(friday)+" to "+Day(friday.AddDays(3))+".",
                Lines=new[]{"Baixa","Chiado","Alfama"},Columns="hotel, price a night, rating, stars"},
            new Example{Name="Restaurants",Task="Find the best rated restaurant in this part of Lisbon that is open for dinner on a "+friday.DayOfWeek+".",
                Lines=new[]{"Baixa","Chiado","Alfama"},Columns="restaurant, cuisine, price level, rating, "+friday.DayOfWeek+" hours"},
            new Example{Name="Flights",Task="Find the cheapest flight from Seattle (SEA) to Boston (BOS) on this day, one way, 1 adult, with 1 stop at most.",
                Lines=new[]{Day(friday),Day(friday.AddDays(1)),Day(friday.AddDays(2))},Columns="airline, price, leaves, arrives, stops"},
            new Example{Name="Countries",Task="Find the capital city, the population and the currency of this country on en.wikipedia.org.",
                Lines=new[]{"Portugal","Japan","Kenya"},Columns="capital, population, currency"},
            new Example{Name="Project tools",Task="Find the cheapest paid plan and whether there is a free plan, on this product's own pricing page.",
                Lines=new[]{"Trello","Asana","Notion"},Columns="cheapest paid plan, free plan"}};
    }

    // "Price, free plan; founded" or one per line: the facts every desk reports.
    public static string[] Columns(string text){
        var found=new List<string>();
        foreach(var piece in (text??"").Split(new[]{',',';','\n','\r'},StringSplitOptions.RemoveEmptyEntries)){
            string name=Regex.Replace(piece.Replace(":"," "),@"\s+"," ").Trim();
            if(name.Length>ColumnChars)name=name.Substring(0,ColumnChars).Trim();
            if(name=="" || Kept.Any(k=>String.Equals(k,name,StringComparison.OrdinalIgnoreCase)))continue;
            name=Char.ToUpperInvariant(name[0])+name.Substring(1);   // a column's heading starts with a capital
            if(!found.Any(f=>String.Equals(f,name,StringComparison.OrdinalIgnoreCase)))found.Add(name);
        }
        return found.ToArray();
    }
    public static string Problem(string[] columns){
        return columns.Length>MostColumns?"Ask for at most "+MostColumns+" things for each line.":null;
    }
    // One desk's task: the task, its line, and the form its answer takes.
    public static string TaskFor(string task,string line,string[] columns){
        string all=DeskRules.TaskFor(task,line);
        if(columns==null || columns.Length==0)return all;
        return all+"\n\nWhen you have the answer, finish with done and give it in exactly this form, on one line: "+
            String.Join("; ",columns.Select(c=>c+": ..."))+"; "+SourceName+": the address of the page the answer came from"+
            "\nWrite \"not found\" for anything the pages did not say. Do not guess.";
    }
    // Where a name starts in an answer, as "Name:" at the start of a word. -1 when it is not there.
    // asked: only where the form that was asked for puts a name, at the start or after a separator.
    static int Find(string text,int which,string[] names,List<int[]> taken,bool asked,out int after){
        string name=names[which];
        int spare=-1, spareAfter=0;   // a place at the end of a longer name's heading: taken only when the name has no place of its own
        for(int from=0;from<text.Length;){
            int at=text.IndexOf(name,from,StringComparison.OrdinalIgnoreCase);
            if(at<0)break;
            int end=at+name.Length;
            while(end<text.Length && text[end]==' ')end++;
            bool starts=at==0 || !Char.IsLetterOrDigit(text[at-1]);
            if(starts && asked){
                int before=at-1;
                while(before>=0 && (text[before]==' ' || text[before]=='\t'))before--;
                starts=before<0 || text[before]==';' || text[before]=='\n' || text[before]=='\r' || text[before]=='|';
            }
            if(starts && end<text.Length && text[end]==':' && !taken.Any(t=>at<t[1] && end+1>t[0])){
                int within=Within(text,at,name,names,taken);
                if(within==0){after=end+1;return at;}
                if(within==1 && spare<0){spare=at;spareAfter=end+1;}
            }
            from=at+1;
        }
        after=spareAfter;
        return spare;
    }
    // Whether the name found here is the end of a longer name's heading, the "Price:" of "US | Price:".
    // 0: it is not. 2: it is, and the longer name has no place in the answer yet, so this is its heading.
    // 1: it is, but the longer name has its place elsewhere. Then this may be the shorter name's heading
    // ("Currency: US | Price: 12; US | Price: 10") or the longer one's words inside a value
    // ("Summary: it is labelled US | Price: 8; Price: 12; US | Price: 10"): the shorter name takes it
    // only when it has no heading of its own.
    static int Within(string text,int at,string name,string[] names,List<int[]> taken){
        int found=0;
        for(int n=0;n<names.Length;n++){
            string longer=names[n];
            if(longer.Length<=name.Length)continue;
            for(int from=Math.Max(0,at-longer.Length);from<=at;){
                int start=text.IndexOf(longer,from,StringComparison.OrdinalIgnoreCase);
                if(start<0 || start>at)break;
                int end=start+longer.Length;
                while(end<text.Length && text[end]==' ')end++;
                if(start+longer.Length>=at+name.Length && (start==0 || !Char.IsLetterOrDigit(text[start-1])) && end<text.Length && text[end]==':'){
                    if(!taken.Any(t=>t[2]==n))return 2;
                    found=1;
                }
                from=start+1;
            }
        }
        return found;
    }
    static string Tidy(string value){
        value=Regex.Replace(value??"",@"[ \t]*[\r\n]+[ \t]*","\n").Trim().TrimEnd(';','|',',').Trim();
        return value.Length>CellChars?value.Substring(0,CellChars):value;
    }
    // An answer read by name: one cell for each name ("" when the answer did not give it)
    // and whatever came before the first name.
    public static string[] Cells(string answer,string[] names,out string rest){
        answer=answer??"";
        var cells=names.Select(n=>"").ToArray();
        var marks=new List<int[]>();   // start, end of the name and its colon, which name
        // Longer names first, so "Plan" is never found inside "Free plan:". A name is taken where the
        // form that was asked for puts it, at the start or after a separator. Only a name the answer
        // has nowhere like that is looked for anywhere else, so the words "free plan:" inside one
        // value never stand for the Free plan that follows it. A name is never taken out of a longer
        // name's heading either, and no two names share any of the answer.
        var order=Enumerable.Range(0,names.Length).OrderByDescending(n=>names[n].Length).ToArray();
        foreach(bool asked in new[]{true,false})
            foreach(int i in order){
                if(marks.Any(m=>m[2]==i))continue;
                int after, at=Find(answer,i,names,marks,asked,out after);
                if(at>=0)marks.Add(new[]{at,after,i});
            }
        marks.Sort((a,b)=>a[0].CompareTo(b[0]));
        rest=Tidy(marks.Count==0?answer:answer.Substring(0,marks[0][0]));
        for(int k=0;k<marks.Count;k++){
            int end=k+1<marks.Count?marks[k+1][0]:answer.Length;
            cells[marks[k][2]]=Tidy(answer.Substring(marks[k][1],Math.Max(0,end-marks[k][1])));
        }
        return cells;
    }
    // One ended desk as a row of the table.
    public static Row RowFor(string item,string answer,string problem,string outcome,bool finished,string[] columns){
        var row=new Row{Item=item??"",Outcome=outcome??"",Finished=finished};
        if(columns.Length==0){row.Notes=finished || String.IsNullOrEmpty(problem)?answer??"":(problem+" "+answer).Trim();return row;}
        string rest;
        var cells=Cells(answer,columns.Concat(new[]{SourceName}).ToArray(),out rest);
        row.Cells=cells.Take(columns.Length).ToArray();
        row.Source=cells[columns.Length];
        row.Notes=finished || String.IsNullOrEmpty(problem)?rest:(problem+" "+rest).Trim();
        return row;
    }

    // ---- the plan
    public sealed class Plan {public string Task; public string[] Columns, Lines;}
    public static string PlanTask(string goal,bool pages=true){
        return "Plan a piece of research that several assistants will do at the same time, one item each. Do not do the research itself. "+
            (pages?"If the goal does not name the items, search the web for them.":
                "Do not open any page and do not search: answer at once, from the goal alone.")+
            "\n\nThe goal: "+(goal??"").Trim()+
            "\n\nFinish with done and give the plan in exactly this form, on one line: "+
            TaskName+": what to find out for one item, as one instruction; "+
            ColumnsName+": up to 6 short facts to report for each item, separated by commas; "+
            ItemsName+": the items, separated by semicolons";
    }
    public static Plan ReadPlan(string answer){
        string rest;
        var cells=Cells(answer,new[]{TaskName,ColumnsName,ItemsName},out rest);
        var pieces=cells[2].Split(new[]{';','\n','|'},StringSplitOptions.RemoveEmptyEntries);
        if(pieces.Length==1 && pieces[0].Contains(","))pieces=pieces[0].Split(',');
        var lines=new List<string>();
        foreach(var piece in pieces){
            // The list's own mark or number goes. "2.4 GHz" and "8.8.8.8" begin with a number of the item's.
            string item=Regex.Replace(piece,@"^\s*(?:[-*\u2022]|\d+(?:\)|\.(?!\d)))\s*","").Trim();
            if(item.Length>DeskRules.LineChars)item=item.Substring(0,DeskRules.LineChars);
            if(item!="" && !lines.Contains(item) && lines.Count<DeskRules.MostLines)lines.Add(item);
        }
        string task=cells[0].Replace("\n"," ").Trim();
        if(task=="" || lines.Count==0)return null;
        return new Plan{Task=task.Length>DeskRules.TaskChars?task.Substring(0,DeskRules.TaskChars):task,
            Columns=Columns(cells[1]).Take(MostColumns).ToArray(),Lines=lines.ToArray()};
    }
}

// The table as files: an .xlsx workbook and a .pptx presentation, written here with no
// Office on the PC. No macros or pictures enter either file, no formula but the sums below
// receipts (Grid, `sums`), and one kind of link: a source's web address in the workbook.
static partial class DeskFiles {   // also SlideFile.cs
    const string Rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    const string SheetMain="http://schemas.openxmlformats.org/spreadsheetml/2006/main";
    const string SheetType="application/vnd.openxmlformats-officedocument.spreadsheetml.";
    const string A="http://schemas.openxmlformats.org/drawingml/2006/main";
    const string P="http://schemas.openxmlformats.org/presentationml/2006/main";
    const string SlideType="application/vnd.openxmlformats-officedocument.presentationml.";
    const string Head="<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>";
    public const string Caution="These are the model's reports. Check them against the sources before you rely on them.";
    const string Ink="1A1A1A", Soft="5F5F5A", Band="F2F2F0", Rule="D9D9D6", Face="Segoe UI";
    // A 16 to 9 slide, in the format's own units (914400 to the inch).
    const long SlideWide=12192000, SlideHigh=6858000, Edge=640080;
    public const int TableRows=7, TableColumns=5;

    // Text that is safe inside XML: characters the format refuses are dropped.
    public static string Clean(string text){
        var s=new StringBuilder();
        text=text??"";
        for(int i=0;i<text.Length;i++){
            char c=text[i];
            if(Char.IsHighSurrogate(c) && i+1<text.Length && Char.IsLowSurrogate(text[i+1])){s.Append(c).Append(text[++i]);continue;}
            if(Char.IsSurrogate(c) || c==0xFFFE || c==0xFFFF || (c<0x20 && c!='\t' && c!='\n' && c!='\r'))continue;
            s.Append(c);
        }
        return s.ToString();
    }
    static string Esc(string text){return SecurityElement.Escape(Clean(text));}
    static string Short(string text,int most){
        text=Regex.Replace(text??"",@"\s+"," ").Trim();
        return text.Length>most?text.Substring(0,most-1).TrimEnd()+"\u2026":text;
    }
    static Uri Add(Package file,string path,string type,string xml){
        var uri=new Uri(path,UriKind.Relative);
        var part=file.CreatePart(uri,type,CompressionOption.Normal);
        using(var w=new StreamWriter(part.GetStream(FileMode.Create,FileAccess.Write),new UTF8Encoding(false)))w.Write(xml);
        return uri;
    }
    static void Link(Package file,Uri from,Uri to,string kind,string id){
        file.GetPart(from).CreateRelationship(PackUriHelper.GetRelativeUri(from,to),TargetMode.Internal,Rel+"/"+kind,id);
    }
    static void Write(string path,Action<Package> fill){
        byte[] bytes;
        using(var memory=new MemoryStream()){
            using(var file=Package.Open(memory,FileMode.Create,FileAccess.ReadWrite))fill(file);
            bytes=memory.ToArray();
        }
        File.WriteAllBytes(path,bytes);
    }

    // A name for a saved table that says when it was made and what it is about.
    public static string FileName(string task,DateTime when,string extension){
        string words=Regex.Replace(Regex.Replace(Clean(task),@"[^\p{L}\p{N} \-]"," "),@"\s+"," ").Trim();
        if(words.Length>48){
            words=words.Substring(0,48);
            if(words.LastIndexOf(' ')>20)words=words.Substring(0,words.LastIndexOf(' '));
        }
        return ("Desks "+when.ToString("yyyy-MM-dd")+" "+when.ToString("HHmm")+" "+words).Trim()+extension;
    }
    // That name in a folder, with a number when the name is taken. Nothing is ever overwritten.
    public static string NewPath(string folder,string name){
        string path=Path.Combine(folder,name);
        for(int n=2;File.Exists(path) && n<1000;n++)
            path=Path.Combine(folder,Path.GetFileNameWithoutExtension(name)+" ("+n+")"+Path.GetExtension(name));
        return path;
    }

    // ---- the workbook
    static string Column(int index){
        string name="";
        for(index++;index>0;index=(index-1)/26)name=(char)('A'+(index-1)%26)+name;
        return name;
    }
    // Only what can be read one way: 1234, 1,234.50, $189, -3. Not a date, a phone number, 007, 1.234 or 4,5.
    static readonly Regex Number=new Regex(@"\A(-?)([$\u00a3\u20ac]?)((?:0|[1-9]\d{0,14}|[1-9]\d{0,2}(?:,\d{3}){1,4})(?:\.(?:\d{1,2}|\d{4,6}))?)\z",RegexOptions.CultureInvariant);
    // The number a cell holds and its currency sign ("" with none), or null when it stays text.
    public static double? Value(string cell,out string sign){
        var m=Number.Match((cell??"").Trim());
        sign=m.Success?m.Groups[2].Value:"";
        double value;
        if(!m.Success || !Double.TryParse(m.Groups[1].Value+m.Groups[3].Value.Replace(",",""),NumberStyles.AllowLeadingSign|NumberStyles.AllowDecimalPoint,CultureInfo.InvariantCulture,out value))return null;
        return value;
    }
    // The same of a number that was read already: no groups, and any decimals.
    public static double? Given(string plain,out string sign){
        var m=Regex.Match(plain??"",@"\A(-?)([$\u00a3\u20ac]?)(\d{1,15}(?:\.\d{1,6})?)\z",RegexOptions.CultureInvariant);
        sign=m.Groups[2].Value;
        return m.Success?Double.Parse(m.Groups[1].Value+m.Groups[3].Value,NumberStyles.AllowLeadingSign|NumberStyles.AllowDecimalPoint,CultureInfo.InvariantCulture):(double?)null;
    }
    // A number the person can sum: plain, or with the currency sign it had on the screen (styles 4 to 7 below).
    // One with two decimals keeps both (style 8): 10.10 can be a date.
    static string NumberCell(int column,int row,double value,string sign,string text){
        int style=sign=="" && Regex.IsMatch(text,@"\.\d\d\s*\z")?8:4+Array.IndexOf(Signs,sign);
        return "<c r=\""+Column(column)+row+"\" s=\""+style+"\"><v>"+value.ToString("R",CultureInfo.InvariantCulture)+"</v></c>";
    }
    static readonly string[] Signs={"","$","\u00a3","\u20ac"};
    static string Cell(int column,int row,string text,int style){
        // Excel reads a literal _xNNNN_ as an escape, even in inline text.
        string safe=Regex.Replace(Clean(text),@"_(?=[xX][0-9a-fA-F]{4}_)","_x005F_");
        if(safe.Length>32000)safe=safe.Substring(0,32000);
        return "<c r=\""+Column(column)+row+"\" s=\""+style+"\" t=\"inlineStr\"><is><t xml:space=\"preserve\">"+SecurityElement.Escape(safe)+"</t></is></c>";
    }
    static readonly string Styles=Head+"<styleSheet xmlns=\""+SheetMain+"\">"+
        "<numFmts count=\"3\">"+String.Concat(Signs.Skip(1).Select((s,i)=>"<numFmt numFmtId=\""+(164+i)+"\" formatCode=\"&quot;"+s+"&quot;#,##0.00\"/>"))+"</numFmts>"+
        "<fonts count=\"3\"><font><sz val=\"11\"/><name val=\"Calibri\"/></font><font><b/><sz val=\"11\"/><name val=\"Calibri\"/></font>"+
        "<font><u/><sz val=\"11\"/><color rgb=\"FF0563C1\"/><name val=\"Calibri\"/></font></fonts>"+
        "<fills count=\"3\"><fill><patternFill patternType=\"none\"/></fill><fill><patternFill patternType=\"gray125\"/></fill>"+
        "<fill><patternFill patternType=\"solid\"><fgColor rgb=\"FF"+Band+"\"/><bgColor indexed=\"64\"/></patternFill></fill></fills>"+
        "<borders count=\"2\"><border><left/><right/><top/><bottom/><diagonal/></border>"+
        "<border><left/><right/><top/><bottom style=\"thin\"><color rgb=\"FF"+Rule+"\"/></bottom><diagonal/></border></borders>"+
        "<cellStyleXfs count=\"1\"><xf numFmtId=\"0\" fontId=\"0\" fillId=\"0\" borderId=\"0\"/></cellStyleXfs>"+
        "<cellXfs count=\"9\"><xf numFmtId=\"0\" fontId=\"0\" fillId=\"0\" borderId=\"0\" xfId=\"0\"/>"+
        "<xf numFmtId=\"0\" fontId=\"1\" fillId=\"2\" borderId=\"1\" xfId=\"0\" applyFont=\"1\" applyFill=\"1\" applyBorder=\"1\" applyAlignment=\"1\"><alignment vertical=\"top\" wrapText=\"1\"/></xf>"+
        "<xf numFmtId=\"0\" fontId=\"0\" fillId=\"0\" borderId=\"1\" xfId=\"0\" applyBorder=\"1\" applyAlignment=\"1\"><alignment vertical=\"top\" wrapText=\"1\"/></xf>"+
        "<xf numFmtId=\"0\" fontId=\"2\" fillId=\"0\" borderId=\"1\" xfId=\"0\" applyFont=\"1\" applyBorder=\"1\" applyAlignment=\"1\"><alignment vertical=\"top\" wrapText=\"1\"/></xf>"+
        String.Concat(new[]{0,164,165,166,4}.Select(f=>"<xf numFmtId=\""+f+"\" fontId=\"0\" fillId=\"0\" borderId=\"1\" xfId=\"0\" applyNumberFormat=\"1\" applyBorder=\"1\" applyAlignment=\"1\"><alignment vertical=\"top\"/></xf>"))+"</cellXfs>"+
        "<cellStyles count=\"1\"><cellStyle name=\"Normal\" xfId=\"0\" builtinId=\"0\"/></cellStyles></styleSheet>";
    // What a source's cell in the workbook opens, or null. Only a cell that reads as the very address that opens is
    // a link, apart from capitals in its site and the slash after it: a file has no place to show where any other goes.
    static string CellLink(string source){
        string to=DeskProof.Opens(source), text=source.Trim();
        if(to==null)return null;
        int path=text.IndexOf('/',text.IndexOf(':')+3);
        text=path<0?text.ToLowerInvariant()+"/":text.Substring(0,path).ToLowerInvariant()+text.Substring(path);
        return text==to?to:null;
    }
    // links: the address each row opens, in the column linked.
    static string Grid(IList<string[]> rows,bool table,int linked=-1,IList<string> links=null,bool numbers=false,string[] sums=null,IList<string[]> values=null){
        int wide=rows.Max(r=>r.Length);
        var xml=new StringBuilder(Head+"<worksheet xmlns=\""+SheetMain+"\" xmlns:r=\""+Rel+"\">");
        if(table)xml.Append("<sheetViews><sheetView workbookViewId=\"0\"><pane ySplit=\"1\" topLeftCell=\"A2\" activePane=\"bottomLeft\" state=\"frozen\"/></sheetView></sheetViews>");
        xml.Append("<cols>");
        for(int c=0;c<wide;c++){
            int longest=rows.Max(r=>c<r.Length?(r[c]??"").Split('\n').Max(l=>l.Length):0);
            xml.Append("<col min=\""+(c+1)+"\" max=\""+(c+1)+"\" width=\""+Math.Min(table?60:110,Math.Max(14,longest+3))+"\" customWidth=\"1\"/>");
        }
        xml.Append("</cols><sheetData>");
        for(int r=0;r<rows.Count;r++){
            xml.Append("<row r=\""+(r+1)+"\">");
            for(int c=0;c<rows[r].Length;c++){
                string sign="";
                double? value=!numbers || r==0?null:values==null?Value(rows[r][c],out sign):Given(values[r-1][c],out sign);
                xml.Append(value!=null?NumberCell(c,r+1,value.Value,sign,values==null?rows[r][c]:values[r-1][c]):Cell(c,r+1,rows[r][c],c==linked && links[r]!=null?3:table?(r==0?1:2):(c==0?1:2)));
            }
            xml.Append("</row>");
        }
        // Below the table, one line apart: what the amounts of each currency come to, as a formula, so that it stays
        // right when the person puts an amount right. The amounts are in column D and the currencies in E (Receipts.cs).
        for(int s=0;sums!=null && s<sums.Length;s++){
            int at=rows.Count+2+s;string sign,range="$2:$",last=rows.Count.ToString();
            var amounts=rows.Skip(1).Where(r=>r[4]==sums[s]).Select(r=>Value(r[3],out sign)??0).ToArray();
            double sum=amounts.Sum();
            string style=amounts.All(v=>Math.Abs(v-Math.Round(v,2))<1e-9)?"8":"4";   // 4: with as many decimals as it has
            xml.Append("<row r=\""+at+"\">"+Cell(2,at,"Total",2)+"<c r=\"D"+at+"\" s=\""+style+"\"><f>SUMIF($E"+range+"E$"+last+",E"+at+",$D"+range+"D$"+last+")</f><v>"+
                Math.Round(sum,4).ToString("R",CultureInfo.InvariantCulture)+"</v></c>"+Cell(4,at,sums[s],2)+"</row>");
        }
        xml.Append("</sheetData>");
        if(table && rows.Count>1)xml.Append("<autoFilter ref=\"A1:"+Column(wide-1)+rows.Count+"\"/>");
        if(links!=null && links.Any(l=>l!=null)){
            xml.Append("<hyperlinks>");
            for(int r=0;r<links.Count;r++)if(links[r]!=null)xml.Append("<hyperlink ref=\""+Column(linked)+(r+1)+"\" r:id=\"rId"+(r+1)+"\"/>");
            xml.Append("</hyperlinks>");
        }
        return xml.Append("</worksheet>").ToString();
    }
    // The comparison on its first sheet (header frozen, filters on) and where it came from on its second.
    public static void SaveWorkbook(string path,string task,DeskSheet.Table table,DateTime when){
        var rows=table.Flat();
        var about=new List<string[]>{
            new[]{"Task",task??""},new[]{"Made",when.ToString("yyyy-MM-dd HH:mm")},new[]{"By",table.FromFile?"Jump Master":"Jump Master desks"},
            new[]{"Rows",table.FromFile?table.Rows.Count.ToString():table.Rows.Count+" ("+table.Rows.Count(r=>r.Finished)+" finished)"},
            new[]{"Note",table.FromFile?table.LocalOrigin+". Values are stored as text.":Caution}};
        if(table.CombinedFrom!=null){
            about[2][1]="Jump Master: "+table.CombinedFrom+" and browser research";
            about[3][1]=table.Rows.Count.ToString();
            about[4][1]="Values are stored as text and compared as written. "+Caution;
            about.Add(new[]{"Review",table.Compared==0?DeskSheet.Table.NothingCompared:table.Review.Count==0?"No compared figures differ.":table.Review.Count+(table.Review.Count==1?" figure differs":" figures differ")+". Both are kept."});
            foreach(var line in table.Review)about.Add(new[]{"",line});
        }
        int source=table.Columns.Length>0?table.Columns.Length+1:-1;
        var links=rows.Select((row,n)=>n==0 || source<0?null:CellLink(row[source])).ToList();
        int edited=table.Rows.Count(r=>r.Edited);
        if(edited>0)about[2][1]+=", "+edited+(edited==1?" row":" rows")+" edited by hand";
        SaveBook(path,"Comparison",rows,about,false,source,links);
    }
    // A table read from one screen, header first (pc/features/ScreenTable.cs). Its numbers are numbers.
    // values: for each cell under the header the number it is, as "-$1204.50", or "" (freefall_pc/features/view_table.py).
    public static void SaveTable(string path,string task,string from,IList<string[]> rows,IEnumerable<string> notes,DateTime when,string[] sums=null,IList<string[]> values=null){
        var about=new List<string[]>{new[]{"Task",task??""},new[]{"Made",when.ToString("yyyy-MM-dd HH:mm")},new[]{"From",from??""},new[]{"By","Jump Master"}};
        about.AddRange(notes.Select((line,i)=>new[]{i==0?"Note":"",line}));
        SaveBook(path,"Table",rows,about,true,-1,null,sums,values);
    }
    static void SaveBook(string path,string name,IList<string[]> rows,IList<string[]> about,bool numbers,int source=-1,IList<string> links=null,string[] sums=null,IList<string[]> values=null){
        Write(path,delegate(Package file){
            var book=Add(file,"/xl/workbook.xml",SheetType+"sheet.main+xml",Head+"<workbook xmlns=\""+SheetMain+"\" xmlns:r=\""+Rel+"\">"+
                "<bookViews><workbookView/></bookViews><sheets><sheet name=\""+name+"\" sheetId=\"1\" r:id=\"rId1\"/><sheet name=\"About\" sheetId=\"2\" r:id=\"rId2\"/></sheets></workbook>");
            file.CreateRelationship(book,TargetMode.Internal,Rel+"/officeDocument","rId1");
            var sheet=Add(file,"/xl/worksheets/sheet1.xml",SheetType+"worksheet+xml",Grid(rows,true,source,links,numbers,sums,values));
            Link(file,book,sheet,"worksheet","rId1");
            if(links!=null)for(int r=0;r<links.Count;r++)if(links[r]!=null)file.GetPart(sheet).CreateRelationship(new Uri(links[r]),TargetMode.External,Rel+"/hyperlink","rId"+(r+1));
            Link(file,book,Add(file,"/xl/worksheets/sheet2.xml",SheetType+"worksheet+xml",Grid(about,false)),"worksheet","rId2");
            Link(file,book,Add(file,"/xl/styles.xml",SheetType+"styles+xml",Styles),"styles","rId3");
        });
    }

    // ---- the presentation
    const string Spaces=" xmlns:a=\""+A+"\" xmlns:r=\""+Rel+"\" xmlns:p=\""+P+"\"";
    const string Tree="<p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"+
        "<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"0\" cy=\"0\"/><a:chOff x=\"0\" y=\"0\"/><a:chExt cx=\"0\" cy=\"0\"/></a:xfrm></p:grpSpPr>";
    static string Colour(string name,string rgb){return "<a:"+name+"><a:srgbClr val=\""+rgb+"\"/></a:"+name+">";}
    static string Three(string one){return one+one+one;}
    static readonly string ThemeXml=Head+"<a:theme xmlns:a=\""+A+"\" name=\"Desks\"><a:themeElements><a:clrScheme name=\"Desks\">"+
        Colour("dk1",Ink)+Colour("lt1","FFFFFF")+Colour("dk2",Soft)+Colour("lt2",Band)+Colour("accent1","166758")+Colour("accent2","3B6EA5")+
        Colour("accent3","8A6D3B")+Colour("accent4","7A4E7A")+Colour("accent5","4E7A5A")+Colour("accent6","A5503B")+Colour("hlink","0563C1")+Colour("folHlink","954F72")+
        "</a:clrScheme><a:fontScheme name=\"Desks\">"+
        "<a:majorFont><a:latin typeface=\""+Face+"\"/><a:ea typeface=\"\"/><a:cs typeface=\"\"/></a:majorFont>"+
        "<a:minorFont><a:latin typeface=\""+Face+"\"/><a:ea typeface=\"\"/><a:cs typeface=\"\"/></a:minorFont></a:fontScheme>"+
        "<a:fmtScheme name=\"Desks\"><a:fillStyleLst>"+Three("<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>")+"</a:fillStyleLst>"+
        "<a:lnStyleLst>"+Three("<a:ln w=\"9525\"><a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill></a:ln>")+"</a:lnStyleLst>"+
        "<a:effectStyleLst>"+Three("<a:effectStyle><a:effectLst/></a:effectStyle>")+"</a:effectStyleLst>"+
        "<a:bgFillStyleLst>"+Three("<a:solidFill><a:schemeClr val=\"phClr\"/></a:solidFill>")+"</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>";
    const string MasterXml=Head+"<p:sldMaster"+Spaces+"><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val=\"FFFFFF\"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>"+
        "<p:spTree>"+Tree+"</p:spTree></p:cSld>"+
        "<p:clrMap bg1=\"lt1\" tx1=\"dk1\" bg2=\"lt2\" tx2=\"dk2\" accent1=\"accent1\" accent2=\"accent2\" accent3=\"accent3\" accent4=\"accent4\" accent5=\"accent5\" accent6=\"accent6\" hlink=\"hlink\" folHlink=\"folHlink\"/>"+
        "<p:sldLayoutIdLst><p:sldLayoutId id=\"2147483649\" r:id=\"rId1\"/></p:sldLayoutIdLst>"+
        "<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz=\"2800\"/></a:lvl1pPr></p:titleStyle><p:bodyStyle><a:lvl1pPr><a:defRPr sz=\"1800\"/></a:lvl1pPr></p:bodyStyle>"+
        "<p:otherStyle><a:lvl1pPr><a:defRPr sz=\"1800\"/></a:lvl1pPr></p:otherStyle></p:txStyles></p:sldMaster>";
    const string LayoutXml=Head+"<p:sldLayout"+Spaces+" type=\"blank\" preserve=\"1\"><p:cSld name=\"Blank\"><p:spTree>"+Tree+"</p:spTree></p:cSld>"+
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>";

    // One paragraph of one run. size is in points.
    static string Para(string text,double size,bool bold,string rgb,int spaceBefore=0){
        return "<a:p><a:pPr>"+(spaceBefore>0?"<a:spcBef><a:spcPts val=\""+spaceBefore*100+"\"/></a:spcBef>":"")+"</a:pPr>"+
            "<a:r><a:rPr lang=\"en-US\" sz=\""+(int)(size*100)+"\""+(bold?" b=\"1\"":"")+" dirty=\"0\"><a:solidFill><a:srgbClr val=\""+rgb+"\"/></a:solidFill>"+
            "<a:latin typeface=\""+Face+"\"/></a:rPr><a:t>"+Esc(text)+"</a:t></a:r></a:p>";
    }
    static string Box(int id,string name,long x,long y,long wide,long high,string paragraphs){
        return "<p:sp><p:nvSpPr><p:cNvPr id=\""+id+"\" name=\""+name+"\"/><p:cNvSpPr txBox=\"1\"/><p:nvPr/></p:nvSpPr>"+
            "<p:spPr><a:xfrm><a:off x=\""+x+"\" y=\""+y+"\"/><a:ext cx=\""+wide+"\" cy=\""+high+"\"/></a:xfrm><a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>"+
            "<p:txBody><a:bodyPr wrap=\"square\" lIns=\"0\" tIns=\"0\" rIns=\"0\" bIns=\"0\" rtlCol=\"0\" anchor=\"t\"><a:normAutofit/></a:bodyPr><a:lstStyle/>"+paragraphs+"</p:txBody></p:sp>";
    }
    static string TableCell(string text,bool head){
        return "<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>"+Para(text,12,head,Ink)+"</a:txBody>"+
            "<a:tcPr marL=\"91440\" marR=\"91440\" marT=\"64008\" marB=\"64008\" anchor=\"t\">"+
            "<a:lnL w=\"0\"><a:noFill/></a:lnL><a:lnR w=\"0\"><a:noFill/></a:lnR><a:lnT w=\"0\"><a:noFill/></a:lnT>"+
            "<a:lnB w=\"9525\"><a:solidFill><a:srgbClr val=\""+Rule+"\"/></a:solidFill></a:lnB>"+
            (head?"<a:solidFill><a:srgbClr val=\""+Band+"\"/></a:solidFill>":"<a:noFill/>")+"</a:tcPr></a:tc>";
    }
    static string Grid(int id,long y,long high,IList<string[]> rows){
        int wide=rows[0].Length;
        long all=SlideWide-2*Edge, first=wide==1?all:Math.Max(all/(wide+1),all*22/100), other=wide==1?0:(all-first)/(wide-1);
        var xml=new StringBuilder("<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id=\""+id+"\" name=\"Comparison\"/>"+
            "<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp=\"1\"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>"+
            "<p:xfrm><a:off x=\""+Edge+"\" y=\""+y+"\"/><a:ext cx=\""+(first+other*(wide-1))+"\" cy=\""+high+"\"/></p:xfrm>"+
            "<a:graphic><a:graphicData uri=\"http://schemas.openxmlformats.org/drawingml/2006/table\"><a:tbl><a:tblPr firstRow=\"1\"/><a:tblGrid>");
        for(int c=0;c<wide;c++)xml.Append("<a:gridCol w=\""+(c==0?first:other)+"\"/>");
        xml.Append("</a:tblGrid>");
        for(int r=0;r<rows.Count;r++){
            xml.Append("<a:tr h=\""+high/rows.Count+"\">");
            for(int c=0;c<wide;c++)xml.Append(TableCell(c<rows[r].Length?rows[r][c]:"",r==0));
            xml.Append("</a:tr>");
        }
        return xml.Append("</a:tbl></a:graphicData></a:graphic></p:graphicFrame>").ToString();
    }
    static string Slide(string shapes){
        return Head+"<p:sld"+Spaces+"><p:cSld><p:spTree>"+Tree+shapes+"</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>";
    }
    // The slides: a title, the comparison as tables, then one slide for each row.
    public static List<string> Slides(string task,DeskSheet.Table table,DateTime when){
        long wide=SlideWide-2*Edge;
        var slides=new List<string>();
        int finished=table.Rows.Count(r=>r.Finished);
        string count=table.Rows.Count==1?"1 item":table.Rows.Count+" items";
        slides.Add(Slide(
            Box(2,"Title",Edge,1700000,wide,2300000,Para(Short(task,180),task!=null && task.Length>90?30:40,true,Ink))+
            Box(3,"Facts",Edge,4150000,wide,700000,Para(count+(finished<table.Rows.Count?", "+finished+" finished":"")+
                (table.Columns.Length>0?". Compared: "+Short(String.Join(", ",table.Columns),140):""),18,false,Soft))+
            Box(4,"Note",Edge,5650000,wide,700000,Para(table.CombinedFrom!=null?"Combined from "+Short(table.CombinedFrom,60)+" and browser research on "+when.ToString("yyyy-MM-dd")+". "+
                (table.Compared==0?DeskSheet.Table.NothingCompared:table.Review.Count==0?"No compared figures differ.":table.Review.Count+(table.Review.Count==1?" figure differs":" figures differ")+" and both are shown for review."):
                table.FromFile?table.LocalOrigin+" · "+when.ToString("yyyy-MM-dd"):
                "Researched by Jump Master desks on "+when.ToString("yyyy-MM-dd")+". "+Caution,12,false,Soft))));
        // The comparison: the item and up to TableColumns facts on a slide, TableRows rows on a slide.
        var groups=new List<int[]>();
        if(table.Columns.Length==0)groups.Add(new int[0]);
        for(int c=0;c<table.Columns.Length;c+=TableColumns)groups.Add(Enumerable.Range(c,Math.Min(TableColumns,table.Columns.Length-c)).ToArray());
        int pages=groups.Count*((table.Rows.Count+TableRows-1)/TableRows), page=0;
        foreach(var group in groups)
            for(int start=0;start<table.Rows.Count;start+=TableRows){
                var rows=new List<string[]>();
                rows.Add(new[]{table.ItemHeading}.Concat(group.Length==0?new[]{"Result"}:group.Select(c=>table.Columns[c])).ToArray());
                foreach(var r in table.Rows.Skip(start).Take(TableRows))
                    rows.Add(new[]{Short(r.Item,60)}.Concat(group.Length==0?new[]{Short(r.Finished?r.Notes:(r.Outcome+". "+r.Notes).Trim(),300)}:
                        group.Select((c,n)=>Short(c<r.Cells.Length && r.Cells[c]!=""?r.Cells[c]:(r.Finished || n>0?"":r.Outcome),group.Length>3?90:140))).ToArray());
                page++;
                slides.Add(Slide(Box(2,"Title",Edge,480000,wide,640000,Para("Comparison"+(pages>1?" ("+page+" of "+pages+")":""),28,true,Ink))+
                    Grid(3,1300000,Math.Min(4900000,640000L*rows.Count),rows)));
            }
        // One slide for each row: every fact in full, and where it came from.
        foreach(var r in table.Rows){
            var body=new StringBuilder();
            for(int c=0;c<table.Columns.Length;c++){
                body.Append(Para(table.Columns[c],12,false,Soft,c==0?0:10));
                body.Append(Para(Short(c<r.Cells.Length && r.Cells[c]!=""?r.Cells[c]:"Not reported",260),table.Columns.Length>5?14:18,false,Ink,2));
            }
            if(r.Notes!="")body.Append(Para(Short(r.Notes,table.Columns.Length==0?1100:320),table.Columns.Length==0?16:12,false,table.Columns.Length==0?Ink:Soft,body.Length==0?0:12));
            if(body.Length==0)body.Append(Para("Nothing was reported.",16,false,Soft));
            // The facts end a clear gap above the source, which starts higher the longer its address is.
            long sourceTop=SourceTop(r.Source);
            slides.Add(Slide(Box(2,"Title",Edge,480000,wide,640000,Para(Short(r.Item==""?"Result":r.Item,90),28,true,Ink))+
                Box(3,"Facts",Edge,FactsTop,wide,sourceTop-FactsTop-FactsGap,body.ToString())+
                Box(4,"Source",Edge,sourceTop,wide,SlideHigh-sourceTop-Edge/4,SourceParas(r))));
        }
        return slides;
    }
    // Where an answer came from, whole: an address cut short opens another page, or none.
    // A long one is set smaller on lines of its own, and its box starts higher to hold them.
    const long FactsTop=1300000, FactsGap=200000;
    const int SourceLine=150;   // characters of an address on one line of the box, at the small size
    static int SourceLines(string source){return source.Length<=SourceLine?1:(source.Length+SourceLine-1)/SourceLine;}
    static long SourceTop(string source){return 6000000-Math.Min(8,SourceLines(source??"")-1)*140000L;}
    static string SourceParas(DeskSheet.Row r){
        if(r.Source=="")return Para(Short(r.Outcome,230),11,false,Soft);
        if(SourceLines(r.Source)==1 && r.Source.Length+r.Outcome.Length<=200)return Para(DeskSheet.SourceName+": "+r.Source+". "+r.Outcome,11,false,Soft);
        return Para(Short(r.Outcome,230),11,false,Soft)+Para(DeskSheet.SourceName+": "+r.Source,8,false,Soft,2);
    }
    public static void SavePresentation(string path,string task,DeskSheet.Table table,DateTime when){
        var slides=Slides(task,table,when);
        Write(path,delegate(Package file){
            var ids=new StringBuilder();
            for(int i=0;i<slides.Count;i++)ids.Append("<p:sldId id=\""+(256+i)+"\" r:id=\"rId"+(i+3)+"\"/>");
            var show=Add(file,"/ppt/presentation.xml",SlideType+"presentation.main+xml",Head+"<p:presentation"+Spaces+">"+
                "<p:sldMasterIdLst><p:sldMasterId id=\"2147483648\" r:id=\"rId1\"/></p:sldMasterIdLst><p:sldIdLst>"+ids+"</p:sldIdLst>"+
                "<p:sldSz cx=\""+SlideWide+"\" cy=\""+SlideHigh+"\"/><p:notesSz cx=\""+SlideHigh+"\" cy=\"9144000\"/></p:presentation>");
            file.CreateRelationship(show,TargetMode.Internal,Rel+"/officeDocument","rId1");
            var theme=Add(file,"/ppt/theme/theme1.xml","application/vnd.openxmlformats-officedocument.theme+xml",ThemeXml);
            var master=Add(file,"/ppt/slideMasters/slideMaster1.xml",SlideType+"slideMaster+xml",MasterXml);
            var layout=Add(file,"/ppt/slideLayouts/slideLayout1.xml",SlideType+"slideLayout+xml",LayoutXml);
            Link(file,show,master,"slideMaster","rId1");
            Link(file,show,theme,"theme","rId2");
            Link(file,master,layout,"slideLayout","rId1");
            Link(file,master,theme,"theme","rId2");
            Link(file,layout,master,"slideMaster","rId1");
            for(int i=0;i<slides.Count;i++){
                var slide=Add(file,"/ppt/slides/slide"+(i+1)+".xml",SlideType+"slide+xml",slides[i]);
                Link(file,show,slide,"slide","rId"+(i+3));
                Link(file,slide,layout,"slideLayout","rId1");
            }
        });
    }
}
