using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

// "Make a spreadsheet from the receipts in my Downloads" (Receipts.cs): which words ask for it, which files are likely
// receipts, and the row made from what the model said. The model gives a day, who was paid, what for, an amount and a
// currency; anything not in the form asked for is left empty, never put right. The app adds up.
// Checked on any OS by pc/check/websearch.
static class ReceiptRules {
    public class Row {public string Date="",From="",For="",Currency="",File="";public decimal? Amount;}

    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    const string Asked=@"\A(?:(?:please|can you|could you|would you) ){0,2}";
    const string Bills=@"(?:all )?(?:of )?(?:(?<my>my) |the )?(?:travel |business |work |expense |hotel |flight |train |taxi |uber |restaurant |meal |scanned )?(?:receipts|invoices|bills)(?: and (?:receipts|invoices|bills))?";
    const string Where=@"(?: (?:in|on|from)(?: my| the)? (?<place>downloads?|desktop|documents|pictures|photos|screenshots)(?: folder)?)?";
    const string Sheet=@"(?:an? )?(?:new |simple |excel )?(?:expenses? )?(?:spreadsheet|table|sheet|excel(?: file| sheet)?|expense (?:report|sheet|list)|list of expenses)";
    const string End=@"(?:,? please)?[.!?]?\z";
    static readonly Regex[] Words={
        new Regex(Asked+"(?:make|create|build|do|prepare|give)(?: me)? (?:"+Sheet+"|my expenses|my expense report) (?:from|of|with|out of|using|(?<for>for)) "+Bills+Where+End,Plain),
        new Regex(Asked+"(?:put|turn|collect|list|get|copy|enter|make) "+Bills+Where+" (?:in|into|to|as|on) "+Sheet+End,Plain),
        new Regex(Asked+"(?:add up|total|sum up) "+Bills+Where+End,Plain)};

    // The folder the words name, or null: then they are a task like any other.
    public static TidyAsk Match(string text){
        if(text==null || text.Length>200)return null;
        string line=String.Join(" ",text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        var m=Words.Select(w=>w.Match(line)).FirstOrDefault(x=>x.Success);
        if(m==null)return null;
        string place=m.Groups["place"].Value.ToLowerInvariant();
        if(place=="photos")place="pictures";
        if(place=="download")place="downloads";
        // "A spreadsheet for my bills" can be an empty one to keep them in.
        if(place=="" && m.Groups["for"].Success)return null;
        // "The receipts" can be on the screen; "my receipts" are looked for where a browser and most mail apps put them.
        if(place=="" && m.Groups["my"].Success)place="downloads";
        return place==""?null:new TidyAsk{Kind="",Place=Char.ToUpperInvariant(place[0])+place.Substring(1)};
    }

    static readonly Regex Bill=new Regex(@"(?<!\p{L})(?:e?receipts?|invoices?|(?<bill>bills?)|folio|facturas?|factures?|recibos?|re[cç]us?|\p{L}*rechnung(?:en)?|quittung(?:en)?|belege?|ricevut[ae]|fattur[ae]|faturas?)(?!\p{L})|发票|收据",Plain);
    static readonly Regex Picture=new Regex(@"\.(?:jpe?g|png|heic|webp|gif|bmp|tiff?)\z",Plain);
    // Does the name say it is one? Only then it is chosen for the person: a photo with no such name can be anything.
    // In the name of a picture or a letter "Bill" may be a person.
    public static bool Likely(string name){return Bill.Matches(name).Cast<Match>().Any(m=>!m.Groups["bill"].Success || !(Picture.IsMatch(name) || CheckRules.Word(name)));}

    public static readonly string[] Kinds={"hotel","flight","train","taxi","car","fuel","parking","meal","groceries","office","software","phone","event","other"};
    static readonly string[] Thousandths={"BHD","IQD","JOD","KWD","LYD","OMR","TND"};
    // Null when the picture is no receipt.
    public static Row Read(string date,string from,string what,string total,string currency,string file,DateTime now){
        what=(what??"").Trim().ToLowerInvariant();
        if(what=="")return null;
        var row=new Row{Date=NameRules.Day(date,now),From=NameRules.Clean(from,60),For=Array.IndexOf(Kinds,what)>=0?what:"other",File=file};
        if(row.Date.Length!=10 || String.CompareOrdinal(row.Date,now.AddYears(1).ToString("yyyy-MM-dd",CultureInfo.InvariantCulture))>0)row.Date="";
        currency=(currency??"").Trim().ToUpperInvariant();
        if(Regex.IsMatch(currency,@"\A[A-Z]{3}\z"))row.Currency=currency;
        // On many receipts "1.234" is one thousand and more: three decimals are taken only where money has them.
        total=(total??"").Trim();
        string decimals=Array.IndexOf(Thousandths,row.Currency)>=0?"{1,3}":"{1,2}";
        if(Regex.IsMatch(total,@"\A-?[0-9]{1,9}(?:\.[0-9]"+decimals+@")?\z",RegexOptions.CultureInvariant))
            row.Amount=Decimal.Parse(total,NumberStyles.AllowLeadingSign|NumberStyles.AllowDecimalPoint,CultureInfo.InvariantCulture);
        return row;
    }
    static string Digits(decimal amount){return amount.ToString(amount==Math.Round(amount,2)?"0.00":"0.000",CultureInfo.InvariantCulture);}
    static string Money(Row r){return r.Amount==null?"":Digits(r.Amount.Value)+(r.Currency==""?"":" "+r.Currency);}

    public static string Line(Row r){
        return String.Join(" \u00b7 ",new[]{r.Date==""?"no day":r.Date,r.From==""?"no name":r.From,r.For,r.Amount==null?"no amount":Money(r)+(r.Currency==""?" (no currency)":"")});
    }
    // What they come to, one sum for each currency, and what to look at again.
    public static string Sums(IList<Row> rows){
        var sums=Totals(rows).Select(t=>Digits(t.Value)+" "+(t.Key==""?"with no currency":t.Key)).ToList();
        int none=rows.Count(r=>r.Amount==null),twice=Twice(rows);
        if(rows.Count>0 && sums.Count==0)return "No amount was read.";
        return (sums.Count==0?"":"Total "+String.Join(", ",sums)+".")+(none==0?"":" "+(none==1?"1 has":none+" have")+" no amount and "+(none==1?"is":"are")+" not in it.")+
            (twice==0?"":" "+(twice==1?"1 has":twice+" have")+" the same day and amount as another. See that no receipt is there twice.");
    }
    static List<KeyValuePair<string,decimal>> Totals(IList<Row> rows){
        return rows.Where(r=>r.Amount!=null).GroupBy(r=>r.Currency).OrderBy(g=>g.Key==""?1:0).ThenBy(g=>g.Key,StringComparer.Ordinal)
            .Select(g=>new KeyValuePair<string,decimal>(g.Key,g.Sum(r=>r.Amount.Value))).ToList();
    }
    static int Twice(IList<Row> rows){
        return rows.Where(r=>r.Amount!=null && r.Date!="").GroupBy(r=>r.Date+" "+Money(r)).Sum(g=>g.Count()-1);
    }

    // The workbook takes 1.234 for text, since it can be read two ways (DeskSheet.cs, Number). 1.2340 is a number.
    static string Cell(decimal amount){string s=Digits(amount);return s.Length-s.IndexOf('.')==4?s+"0":s;}
    public const string NoCurrency="not shown";
    // The table, oldest first, header on top; and the currencies to sum below it,
    // those with no amount yet too: the person may fill it in.
    public static List<string[]> Table(IList<Row> rows){
        var table=new List<string[]>{new[]{"Date","Paid to","For","Amount","Currency","File"}};
        table.AddRange(rows.OrderBy(r=>r.Date==""?1:0).ThenBy(r=>r.Date,StringComparer.Ordinal)
            .Select(r=>new[]{r.Date,r.From,r.For,r.Amount==null?"":Cell(r.Amount.Value),r.Currency==""?NoCurrency:r.Currency,r.File}));
        return table;
    }
    public static string[] Currencies(IList<Row> rows){return rows.Select(r=>r.Currency).Distinct().OrderBy(c=>c==""?1:0).ThenBy(c=>c,StringComparer.Ordinal).Select(c=>c==""?NoCurrency:c).ToArray();}
    // `ended`: why the reading stopped early, or "". `left`: chosen files that gave no row. `more`: not all files of the folder were offered.
    public static List<string> Notes(IList<Row> rows,string ended,int left,bool more){
        var notes=new List<string>{"A model read these from the receipts. Compare each amount with its receipt before you hand this in."};
        string sums=Sums(rows);
        if(sums!="")notes.Add("When this was made: "+sums);
        if(!String.IsNullOrEmpty(ended))notes.Add("Not all chosen files were read. "+ended);
        if(left>0)notes.Add((left==1?"1 chosen file is":left+" chosen files are")+" not in the table: not read, or no receipt.");
        if(more)notes.Add("The folder has more files than the "+NameRules.Most+" that were offered.");
        return notes;
    }
}
