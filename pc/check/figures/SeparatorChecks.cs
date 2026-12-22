using System;
using System.IO;
using System.Linq;

// A file's columns are read by the mark its headings plainly use, and refused when that is not plain.
static class SeparatorChecks {
    static string Read(string text,bool tsv=false){
        try{
            var table=UpdateInput.FromFile(text,tsv);
            return table.ItemHeading+"|"+String.Join("|",table.Columns)+String.Concat(table.Rows.Select(r=>" / "+r.Item+"|"+String.Join("|",r.Cells)));
        }catch(InvalidDataException e){return "refused: "+e.Message;}
    }
    static void Is(string text,string want,bool tsv=false){
        string got=Read(text,tsv);
        Program.Expect(want.EndsWith("...")?got.StartsWith(want.Substring(0,want.Length-3)):got==want,"the table "+text.Replace("\r\n"," / ").Replace("\t","\\t")+" was read as "+got);
    }
    public static void Run(){
        Is("Region;Revenue, EUR;Cost, EUR\r\nNorth;1,5;2,5\r\nSouth;12,40;3,10\r\n","Region|Revenue, EUR|Cost, EUR / North|1,5|2,5 / South|12,40|3,10");
        Is("Region;Revenue;Cost\r\nNorth;1.234,50;2,5\r\n","Region|Revenue|Cost / North|1.234,50|2,5");
        Is("Region;\"Revenue,EUR\"\r\n\"North; East\";1,5\r\n","Region|Revenue,EUR / North; East|1,5");
        Is("Region\tRevenue, EUR\r\nNorth\t1,5\r\n","Region|Revenue, EUR / North|1,5");
        Is("Region\tRevenue,EUR;net\r\nNorth\t1,5\r\n","Region|Revenue,EUR;net / North|1,5",true);
        Is("Region;Revenue\r\nNorth;1,5\r\n","Region|Revenue / North|1,5",true);
        // Comma files read as before, a semicolon in a heading included.
        Is("Region,Revenue; net\r\nNorth,\"1,5\"\r\n","Region|Revenue; net / North|1,5");
        Is("Region, Revenue\r\nNorth; East, 7\r\n","Region| Revenue / North; East| 7");
        // Not plain: refused with the reason, never guessed.
        foreach(var headings in new[]{"Region;Revenue,EUR;Cost,EUR","Region; Revenue, EUR; Cost, EUR","Region;Revenue, EUR;Cost,EUR","Region\tRevenue;Cost","Project, Progress, Owner;Team"})
            Is(headings+"\r\nNorth;1,5;2,5\r\n","refused: The headings mix commas, semicolons or tabs...");
        Is("Region;Revenue\r\nNorth,5\r\n","refused: Row 2 needs 2 columns to match the header. The headings use semicolons between columns.");
        Is("Region,Revenue\r\nNorth,1,5\r\n","refused: Row 2 needs 2 columns to match the header.");
    }
}
