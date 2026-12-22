using System;

// Figures are compared as written and case is ignored, except where the case of a unit is part of the figure.
static class UnitCaseChecks {
    static bool Agree(string mine,string found){
        var file=UpdateInput.LoadPasted("Item\tFigure\r\nA\t"+mine+"\r\n");
        var table=UpdateCombine.Combine(file,"File",CombineChecks.Research(new[]{"FIGURE"},"a","Figure: "+found));
        return table.Review.Count==0;
    }
    public static void Run(){
        foreach(var pair in new[]{
            "10 Mbps|10 MBps","10Gb/s|10GB/s","512 KB|512 Kb","4 GiB|4 Gib","8 MBs|8 Mbs","5 mW|5 MW","5 MW|5 mw*","5-mW|5-MW","1,200 MWh|1,200 mWh","$40/MWh|$40/mWh",
            "$40 per MWh|$40 per mWh","3 MHz|3 mHz","10 mbps|10 MBps","16 kb|16 KB","16 gb|16 Gb","20 MPa|20 mPa","2 MV|2 mV","5 mL|5 ML","5 Mg|5 mg","5 Mt|5 mt","100+ Mbps|100+ MBps","100 (Mbps)|100 (MBps)","1 million MWh|1 million mWh","5 M\u03a9|5 m\u03a9","5 MSv|5 mSv","up to 10 MBps down|up to 10 Mbps down"}){
            var two=pair.Split('|');
            Program.Expect(!Agree(two[0],two[1]) && !Agree(two[1],two[0]),"two different units were called equal: "+pair);
        }
        // A unit in a heading counts too: these are two facts, side by side, and nothing is compared.
        var speeds=UpdateInput.LoadPasted("Item\tSpeed (MBps)\tPrice\r\nA\t100\t5\r\n");
        var both=UpdateCombine.Combine(speeds,"File",CombineChecks.Research(new[]{"Speed (Mbps)","PRICE"},"a","Speed (Mbps): 100; PRICE: 5"));
        Program.Expect(both.Columns.Length==3 && both.Compared==1,"headings with two different units were called one fact: "+String.Join(", ",both.Columns));
        foreach(var pair in new[]{
            "Yes|yes","12 USD|12 usd","$5M|$5m","5m users|5M Users","10 Mbps|10 mbps","10 KBps|10 kBps","16GB|16gb","800 MHz|800 mhz","5000 MAH|5000 mAh","12 KG|12 kg","500 MG|500 mg","10 MM|10 mm","200 MS|200 ms",
            "10 PM|10 pm","3 Mar 2026|3 MAR 2026","5 Members|5 members","5 Min|5 min","2 MONTHS|2 months","5G|5g","10 Megabits|10 megabits","Boston, MA|Boston, ma",
            "Free|FREE","10  MBps|10 MBps","5 kW|5 KW"}){
            var two=pair.Split('|');
            Program.Expect(Agree(two[0],two[1]) && Agree(two[1],two[0]),"a difference in wording was called a conflict: "+pair);
        }
    }
}
