using System;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

// Ordinary cells of an Excel selection are taken as shown, land as text in every file, and only what
// could run as a formula is refused (pc/features/UpdateExcel.cs).
static class ExcelCellChecks {
    static readonly string[] Ordinary={"-$1.2M","-3.2x","-5 days","- Ship Friday","-12 bps","-5%","-$40.00","(40.00)","-1 234,50 kr","-CHF 40","-1.2E+05","-$ (3)","-",
        "- Call Sam (Friday)!","+44 20 7946 0958","+3 vs plan","@sam","-0.5 | flat"};
    static readonly string[] Formulas={"=1+1","=CMD|'/C calc'!A0","-CMD|'/C calc'!A0","+cmd|'/C calc'!A0","-2+3+cmd|' /C calc'!A0","@SUM(1+1)*cmd|' /C calc'!A0",
        "-SUM(A1:A9)","+HYPERLINK(\"https://a.example\",\"x\")","-Sheet2!A1","+'Q4 plan'!$B$2","- [Book.xlsx]Sheet1!A1"};
    static UpdateExcel.SelectionResult Read(string cell){
        return UpdateExcel.ValidateAndFormat(new UpdateExcel.SelectionSnapshot{Workbook="b.xlsx",Sheet="s",Address="$A$1:$B$2",IsWorksheet=true,AreaCount=1,SelectedSheetCount=1,
            DisplayTexts=new[,]{{"Item","Value"},{"A",cell}},RawValues=new object[,]{{"Item","Value"},{"A",cell}}});
    }
    public static void Run(){
        foreach(string cell in Ordinary){
            try{
                var table=UpdateInput.LoadPasted(Read(cell).Tsv);
                Program.Expect(table.Rows[0].Cells[0]==cell,"a cell changed on its way in: "+cell+" became "+table.Rows[0].Cells[0]);
            }catch(InvalidDataException e){Program.Expect(false,"an ordinary cell was refused: "+cell+": "+e.Message);}
        }
        foreach(string cell in Formulas){
            bool refused=false;
            try{Read(cell);}catch(InvalidDataException){refused=true;}
            Program.Expect(refused,"a formula was taken: "+cell);
        }
        // Every file of an update holds text, whatever the cells start with: pasted cells and files are not refused.
        var all=Ordinary.Concat(Formulas).ToArray();
        var saved=new DeskSheet.Table{FromFile=true,Columns=new[]{"Value"}};
        foreach(string cell in all)saved.Rows.Add(new DeskSheet.Row{Item=cell,Cells=new[]{cell},Source=cell,Notes=cell,Finished=true});
        string folder=UpdateFiles.Save(Program.Folder,"-SUM(A1)",saved);
        Program.Expect(Directory.GetFiles(folder).Select(Path.GetFileName).OrderBy(n=>n).SequenceEqual(new[]{"Draft.txt","Update.pptx","Update.xlsx"}),
            "an update has a file whose cells are not checked here");
        foreach(string sheet in new[]{"sheet1","sheet2"}){
            string xml=Program.Part(Path.Combine(folder,"Update.xlsx"),"/xl/worksheets/"+sheet+".xml");
            Program.Expect(Regex.Matches(xml,"<c ").Count==Regex.Matches(xml,"<c r=\"[A-Z]+\\d+\" s=\"\\d\" t=\"inlineStr\"><is><t ").Count && !xml.Contains("<f"),
                "a cell of "+sheet+" is not text");
        }
        string cells=System.Net.WebUtility.HtmlDecode(Program.Part(Path.Combine(folder,"Update.xlsx"),"/xl/worksheets/sheet1.xml"));
        Program.Expect(all.All(cell=>cells.Contains(">"+cell+"</t>")),"the workbook does not hold every cell as shown");
        // The one table that leaves as cells to paste is the research, and it marks what a spreadsheet would run.
        Program.Expect(all.Where(c=>"=+-@".IndexOf(c[0])>=0).All(c=>DeskRules.Tabbed(new[]{new[]{c}})=="'"+c),"copied results hold a formula");
    }
}
