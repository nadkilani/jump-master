using System;

// "Not found" is no figure in research, where the desks are told to write it. In the person's own table it is their word.
static class OwnWordsChecks {
    public static void Run(){
        var file=UpdateInput.LoadPasted("Asset\tStatus\tSpeed\r\nLaptop 4\tNot found\t10\r\n");
        var table=UpdateCombine.Combine(file,"Assets",CombineChecks.Research(new[]{"Speed"},"Laptop 4","Speed: 10"));
        Program.Expect(table.Rows[0].Cells[0]=="Not found","the person's own cell was blanked: ["+table.Rows[0].Cells[0]+"]");
        table=UpdateCombine.Combine(file,"Assets",CombineChecks.Research(new[]{"Status"},"Laptop 4","Status: In use"));
        Program.Expect(table.Review.Count==1 && table.Rows[0].Cells[0].Contains("Assets: Not found | ") && table.Rows[0].Cells[0].EndsWith(": In use"),
            "the person's own word was not compared: "+table.Rows[0].Cells[0]);
        table=UpdateCombine.Combine(file,"Assets",CombineChecks.Research(new[]{"Speed"},"Laptop 4","Speed: Not found"));
        Program.Expect(table.Rows[0].Cells[1]=="10 (Assets)" && table.Rows[0].Outcome.StartsWith("In both; no figure"),"research that found nothing counts as a figure: "+table.Rows[0].Cells[1]);
    }
}
