using System;
using System.Linq;

static partial class Program {
    static void CheckQuestions(){
        const string text="Day\tOrders\tReturns\nFriday\t1620\t0\nSaturday\t2460\t760";
        var t=new CountTable(text);
        Expect(ChartCommand.Words.Contains("make it shorter") && ChartCommand.Words.Contains("show details"));
        int row,percent;ChartCommand.Intent intent;
        Expect(t.Resolve("What if Saturday had no returns?",-1,out row,out percent,out intent)==null && row==1 && t.Scenario(row,percent)==1700);
        Expect(t.Resolve("keep half",1,out row,out percent,out intent)==null && t.Scenario(row,percent)==2080);
        Expect(t.Resolve("keep 25%",1,out row,out percent,out intent)==null && t.Scenario(row,percent)==1890);
        Expect(t.Resolve("Wait, keep the numbers. Just explain the spike.",1,out row,out percent,out intent)==null &&
            intent==ChartCommand.Intent.Explain && t.Caption(row).Contains("+840") && t.Caption(row).Contains("+760"));
        int? baseline;
        Expect(t.Resolve("Show me how to do that.",-1,out row,out percent,out intent,out baseline)==null &&
            intent==ChartCommand.Intent.Guide && row==-1 && ChartCommand.Words.Contains("show me how to do that"));
        Expect(t.Resolve("keep 25%",0,out row,out percent,out intent,out baseline)!=null);
        Expect(t.Resolve("keep 25%",0,out row,out percent,out intent,out baseline,true)==null &&
            row==0 && percent==25 && t.Scenario(row,percent)==1620 && t.Scenario(1,percent)==1890);
        Expect(t.Resolve("keep half",0,out row,out percent,out intent,out baseline,true)==null && percent==50);
        Expect(t.Resolve("keep 101%",0,out row,out percent,out intent,out baseline,true)!=null);
        Expect(t.Resolve("remove returns",0,out row,out percent,out intent,out baseline,true)!=null);
        // Two rows of a table are compared. They are not one thing that changed over time.
        var regions=new CountTable("Region\torders\treturns\nNorth\t460\t65\nwest\t650\t80\niOS\t540\t23");
        Expect(regions.Caption(1)=="West compared with North. Orders 650 vs 460 (+190). Returns 80 vs 65 (+15). Difference outside returns +175.");
        Expect(regions.Caption(1)==regions.Caption(1,0) && regions.Caption(2).StartsWith("iOS compared with west."));
        Expect(regions.Caption(0)==regions.Summary(0) && VisitWeek.Sample().Caption(5).StartsWith("Friday to Saturday. Visits went from "));
        var week=new CountTable(VisitWeek.Sample());
        Expect(week.Resolve("Compare Saturday with Thursday?",-1,out row,out percent,out intent,out baseline)==null &&
            intent==ChartCommand.Intent.Explain && row==5 && baseline==3);
        Expect(week.Caption(row,baseline,true)=="Saturday vs Thursday · Visits +970 · School visits +600");
        Expect(week.Caption(5,null,true)=="Saturday vs Friday · Visits +840 · School visits +760");
        Expect(week.Caption(0,null,true)==week.Summary(0));
        Expect(week.Caption(0,5,true)=="Monday vs Saturday · Visits -1,310 · School visits -660");
        Expect(week.Caption(4,3,true).Contains("School visits -160"));
        var privateTable=new CountTable("ID\tOrders\tReturns\nEast\t110\t13\nSecret\t720\t59\nWest\t170\t20");
        var pair=new ChartAudience(privateTable,2,0,true,false);
        Expect(pair.Names.SequenceEqual(new[]{"East","West"}) && pair.Totals.SequenceEqual(new[]{110,170}));
        Expect(pair.Caption==privateTable.Caption(2,0,true) && !pair.Caption.Contains("Secret") && !pair.Caption.Contains("720"));
        Expect(new ChartAudience(privateTable,0,null,false,false).Names.Length==1);
        Expect(new ChartAudience(privateTable,2,null,false,false).Names[0]=="Secret");
        Expect(new ChartAudience(privateTable,2,0,true,true).Names.Length==3);
        string caption=week.Caption(row,baseline);
        Expect(caption.StartsWith("Saturday compared with Thursday.") && caption.Contains("+970") &&
            caption.Contains("+600") && caption.EndsWith("+370."));
        Expect(week.Resolve("Compare it with Thursday?",5,out row,out percent,out intent,out baseline)==null && row==5 && baseline==3);
        Expect(week.Resolve("Compare that with Friday",-1,out row,out percent,out intent,out baseline)==CountTable.Pick);
        var literal=new CountTable("Name\tOrders\tReturns\nIt\t8\t2\nB\t9\t3\nC\t7\t3");
        Expect(literal.Resolve("compare it with C",1,out row,out percent,out intent,out baseline)==null && row==0 && baseline==2);
        Expect(week.Spoken().Contains("compare it with Thursday") && week.Spoken().Contains("keep the groups just explain the spike"));
        Expect(week.Resolve("Keep the groups. Just explain the spike.",5,out row,out percent,out intent)==null &&
            row==5 && intent==ChartCommand.Intent.Explain);
        Expect(week.Resolve("What would that look like at half?",5,out row,out percent,out intent)==null &&
            intent==ChartCommand.Intent.Share && percent==50);
        Expect(week.Resolve("compare with Sunday",0,out row,out percent,out intent,out baseline)==null &&
            row==0 && baseline==6 && week.Caption(row,baseline).Contains("-530"));
        Expect(week.Resolve("compare with Sunday",-1,out row,out percent,out intent,out baseline)==CountTable.Pick);
        foreach(string bad in new[]{"compare Saturday with Saturday","compare Saturday with Thu","compare Saturday with Thursday and save"})
            Expect(week.Resolve(bad,5,out row,out percent,out intent,out baseline)!=null);
        foreach(string end in new[]{".","?","!"}){
            Expect(week.Resolve("compare Saturday with Thursday"+end,-1,out row,out percent,out intent,out baseline)==null && row==5 && baseline==3);
            Expect(week.Resolve("what about Saturday"+end,3,out row,out percent,out intent)==null && row==5);
        }
        var places=new CountTable("Key\tAll\tPart\nA\t2\t1\nB\t5\t2\nB.\t8\t1");
        Expect(places.Resolve("compare A with B.",-1,out row,out percent,out intent,out baseline)==null && baseline==2);
        Expect(places.Resolve("compare A with B.?",-1,out row,out percent,out intent,out baseline)==null && baseline==2);
        Expect(places.Resolve("what about B.",0,out row,out percent,out intent)==null && row==2);
        var ambiguous=new CountTable("Key\tAll\tPart\na\t5\t1\na with b\t9\t5\nb with c\t7\t3\nc\t2\t0");
        Expect(ambiguous.Resolve("compare a with b with c",0,out row,out percent,out intent,out baseline)!=null);
        Expect(ambiguous.Resolve("compare with b with c",0,out row,out percent,out intent,out baseline)==null && baseline==2);
        // A second split matches only if we remove the period. Either row
        // order must give priority to the exact pair.
        foreach(string names in new[]{"a\t5\t1\na with b\t9\t5","a with b\t9\t5\na\t5\t1"}){
            var exact=new CountTable("Key\tAll\tPart\n"+names+"\nb with c.\t7\t3\nc\t2\t0");
            Expect(exact.Resolve("compare a with b with c.",-1,out row,out percent,out intent,out baseline)==null &&
                exact.Name(row)=="a" && baseline==2);
        }
        Expect(ambiguous.Resolve("compare a with b with c.",0,out row,out percent,out intent,out baseline)!=null);
        var cities=new CountTable(text.Replace("Saturday","Washington, D.C."));
        Expect(cities.Resolve("compare Friday with Washington, D.C.?",-1,out row,out percent,out intent,out baseline)==null && row==0 && baseline==1);
        Expect(cities.Resolve("explain Washington, D.C.",0,out row,out percent,out intent)==null && row==1);
        Expect(cities.Resolve("What about Washington, D.C.?",0,out row,out percent,out intent)==null && row==1);
        Expect(t.Resolve("what about friDAY?",1,out row,out percent,out intent)==null && row==0);
        Expect(t.Resolve("next row",0,out row,out percent,out intent)==null && row==1);
        Expect(t.Resolve("previous row",1,out row,out percent,out intent)==null && row==0);
        Expect(t.Resolve("previous row",0,out row,out percent,out intent)!=null);
        Expect(t.Resolve("next row",-1,out row,out percent,out intent)==CountTable.Pick);
        foreach(var s in new[]{"what about Fri","what about Friday and save","next row","previous row and save",
            "remove  school visits","remove school, visits","keep 101%","remove school visits","remove returns from Fri","explain Saturday and save","explain Sunday"})
            Expect(t.Resolve(s,1,out row,out percent,out intent)!=null);
        Expect(t.Resolve("keep half",-1,out row,out percent,out intent)==CountTable.Pick);
        Expect(t.SameAs(new CountTable(text)) && !t.SameAs(new CountTable(text.Replace("760","759"))));
        Expect(new CountTable(text.Replace("1620","2460")).Peak()==-1);
        foreach(var bad in new[]{text.Replace("Saturday","FRIDAY"),text.Replace("760","2461"),text.Replace("760","-1"),
            text.Replace("760","7.1"),text.Replace("Returns","Orders"),text.Replace("Friday","=A2"),text.Replace("760","1\t2")}){
            try{new CountTable(bad);Expect(false);}catch(FormatException){}
        }
    }
}
