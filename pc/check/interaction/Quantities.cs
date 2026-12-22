using System;

static partial class Program {
    static void CheckQuantities(){
        const string text="2026-09-02 at 08:00. Sold 120 tickets at 18.50 each. Reserved 120.";
        var tool=new QuantityTool(text);
        Expect(tool.Names.Length==3 && tool.Names[0]!=tool.Names[2]);
        Expect(tool.Parse("calculate #1 * #2 with #1 = 150"));
        Expect(tool.Equation(false)=="120 × 18.5 = 2220" && tool.Equation(true)=="150 × 18.5 = 2775");
        Expect(tool.Parse("calculate #3 / #2 with #2 = 0") && tool.Equation(true).Contains("undefined"));
        Expect(tool.Parse("calculate #3 - #1") && tool.Equation(true)=="120 − 120 = 0");
        Func<string,bool> valid=q=>QuestionWords.StartingPreview(q,text);
        foreach(string q in new[]{"calculate #0 * #2","calculate #1 + #4","calculate #1 * #1",
            "calculate #1 / #2 with #3 = 5","calculate #1 - #2 then save","calculate #1 / #2 with #2 = 1e3"})
            Expect(QuestionWords.Preview("TRY "+q,valid)==null);
        Expect(QuestionWords.Preview("TRY calculate #2 + #1",valid)!=null);
        Expect(new QuantityTool("v2.4 2/7 -3 12% 1,250 1.5.7 1234567890 2x").Names.Length==0);
        Expect(new QuantityTool("3 4").Parse("Explore numbers"));
        Expect(QuestionWords.StartingPreview("calculate #1 * #2 with #1 = 150",""));
        Expect(!QuestionWords.StartingPreview("calculate #1 * #3",""));
        // Digits grouped with spaces may be one number or two. Neither is guessed.
        foreach(string unsure in new[]{"Expect 1 200 guests at 18 per ticket.","10 000 visitors, 25 euros","5 100 g packs at 3 each","5 100g packs at 3 each","Pay $1 200 for 3 of 4","Sold 1\u00A0234\u202F567 of 9 or 8"}){
            string reason="";
            try{new QuantityTool(unsure);}catch(FormatException problem){reason=problem.Message;}
            Expect(reason.Contains("without spaces") && QuantityTool.Material(unsure)==unsure);
        }
        foreach(string apart in new[]{"3 40 and 5 6000","2026-09-12 120 guests at 18","Q1 200 users and 7","At 12:30 200 guests, 18 each","1.5 200 7","12\t200","2026 100 and 7"})
            Expect(new QuantityTool(apart).Names.Length>=2);
        var free=new QuantityTool("0 tickets at 18 each");
        Expect(free.Parse("Explore numbers") && free.Set("5","18.025") && free.Equation(true)=="5 × 18.025 = 90.125");
        foreach(var invalid in new[]{"-1","five","1,000","1000000000","0.00001","9\n"})
            Expect(!free.Set("0",invalid) && free.A==5 && free.B==18.025m);
    }
}
