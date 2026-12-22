using System;
using System.Globalization;

static partial class Program {
    static void Expect(bool ok){if(!ok)throw new Exception("Interaction check failed");}
    static void Main(){
        CultureInfo.CurrentCulture=CultureInfo.InvariantCulture;
        CheckReport();
        CheckArrivals();
        CheckWaiting();
        CheckBudget();
        CheckSelection();
        CheckCloud();
        CheckQuestions();
        CheckConversation();
        CheckQuantities();
        CheckLeaving();
        CheckTrial();
        CheckWriting();
        CheckTime();
        CheckChartSource();
        Expect(ChartCommand.Parse("Wait. Keep them, just explain the spike.")==ChartCommand.Intent.Explain);
        Expect(ChartCommand.Parse("KEEP half")==ChartCommand.Intent.Share);
        Expect(ChartCommand.Parse("stop")==ChartCommand.Intent.Discard);
        foreach(string s in new[]{"add caption","send","keep half and save","show for one minute","do not stop",""})
            Expect(ChartCommand.Parse(s)==ChartCommand.Intent.Unknown);
        var week=VisitWeek.Sample();
        Expect(week.Scenario(5,0)==1700 && week.Scenario(5,50)==2080 && week.Scenario(5,100)==2460);
        Expect(week.Caption(5).Contains("+840") && week.Caption(5).Contains("+760"));
        Expect(week.Caption(0)==week.Summary(0));
        for(int i=0;i<VisitWeek.Days;i++){
            int last=0;
            for(int p=0;p<=100;p++){
                int n=week.Scenario(i,p);
                Expect(n>=last && n<=week.Total(i));last=n;
            }
            Expect(last==week.Total(i));
        }
        int[] rows={1,0,0,0,0,0,Int32.MaxValue};
        var edge=new VisitWeek(rows,rows);
        rows[0]=0;
        Expect(edge.Scenario(0,50)==1 && edge.Scenario(6,100)==Int32.MaxValue);
        try{week.Scenario(4,-1);Expect(false);}catch(ArgumentOutOfRangeException){}
        try{new VisitWeek(new int[7],rows);Expect(false);}catch(ArgumentException){}
    }
}
