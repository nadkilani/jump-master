using System;
using System.IO;

// With no figure given by both sources, no file may say that the figures agree.
static class NothingComparedChecks {
    static void Saved(DeskSheet.Table table,string name,bool compared){
        string folder=UpdateFiles.Save(Program.Folder,name,table);
        string draft=File.ReadAllText(Path.Combine(folder,"Draft.txt"));
        string about=Program.Part(Path.Combine(folder,"Update.xlsx"),"/xl/worksheets/sheet2.xml");
        string slide=Program.Part(Path.Combine(folder,"Update.pptx"),"/ppt/slides/slide1.xml");
        Program.Expect(draft.Contains("No figures were compared")!=compared && draft.Contains("No differences found")==compared,name+", the email: "+draft);
        Program.Expect(about.Contains("No figures were compared")!=compared && about.Contains("No compared figures differ")==compared,name+", the workbook: "+about);
        Program.Expect(slide.Contains("No figures were compared")!=compared && slide.Contains("No compared figures differ")==compared,name+", the first slide: "+slide);
    }
    public static void Run(){
        var file=UpdateInput.LoadPasted("Vendor\tPrice\r\nAcme Inc\t$12\r\n");
        Saved(UpdateCombine.Combine(file,"Vendors",CombineChecks.Research(new[]{"Price"},"Acme","Price: $14; Source: https://a.example")),"No name matches",false);
        // The names match, but the research has no figure for the one shared fact.
        Saved(UpdateCombine.Combine(file,"Vendors",CombineChecks.Research(new[]{"Price"},"Acme Inc","Price: not found")),"No figure from both",false);
        Saved(UpdateCombine.Combine(file,"Vendors",CombineChecks.Research(new[]{"Price"},"Acme Inc","Price: $12")),"The figures agree",true);
    }
}
