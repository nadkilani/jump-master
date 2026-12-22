using System;
using System.IO;
using System.Linq;

// A person's table and finished research as one update (pc/features/UpdateCombine.cs).
static class CombineChecks {
    // The research as the desks give it: item, then its answer.
    public static DeskSheet.Table Research(string[] columns,params string[] pairs){
        var table=new DeskSheet.Table{Columns=columns};
        for(int i=0;i<pairs.Length;i+=2)table.Rows.Add(DeskSheet.RowFor(pairs[i],pairs[i+1],null,"Finished",true,columns));
        return table;
    }
    public static void Run(){
        var file=UpdateInput.LoadPasted("Vendor\tPrice\r\nAlpha\t$12\r\nBeta\t$20\r\n");
        var table=UpdateCombine.Combine(file,"Tracker",Research(new[]{"Price"},"ALPHA","Price: $14; Source: https://a.example","Beta","Price: $20"));
        Program.Expect(table.Rows.Count==2 && table.Rows[0].Cells[0]=="Differs \u2013 Tracker: $12 | browser research: $14" && table.Review.Count==1 &&
            table.Rows[1].Cells[0]=="$20" && table.Rows[1].Outcome=="In both; 1 figure agrees","a figure given differently keeps both values: "+table.Rows[0].Cells[0]);
        string folder=UpdateFiles.Save(Program.Folder,"Differs",table), draft=File.ReadAllText(Path.Combine(folder,"Draft.txt"));
        Program.Expect(draft.Contains("1 figure differs") && draft.Contains("$14 (https://a.example)"),"the email says what differs: "+draft);
    }
}
