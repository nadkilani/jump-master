using System;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

sealed class QuantityTool {
    public const string Sample="Expect 120 guests at 18 per ticket.";
    public const string Syntax="calculate #1 * #2 with #1 = 150 (use two different source IDs, + - * / and optionally replace one input)";
    public static readonly string[] Signs={"+","−","×","÷"};
    const string Number=@"[0-9]{1,9}(?:\.[0-9]{1,4})?";
    static readonly Regex Plain=new Regex(@"(?<!\S)("+Number+@")(?=[.,;]?(?:\s|\z))");
    // "1 200 guests" is one number and "5 100 g packs" two. Nothing here can tell which.
    static readonly Regex Grouped=new Regex(@"(?<![\w.,:/]|[0-9]-)[1-9][0-9]{0,2}(?:[ \u00A0\u202F\u2009][0-9]{3})+(?![0-9])");
    static readonly Regex Formula=new Regex(@"\Acalculate #([1-9][0-9]?) ([-+*/]) #([1-9][0-9]?)(?: with #([1-9][0-9]?) = ("+Number+@"))?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    public readonly string[] Names;
    public readonly decimal[] Values;
    public int Left,Right=1,Op=2;
    public decimal A,B;

    public QuantityTool(string text){
        var grouped=Grouped.Match(text);
        if(grouped.Success)throw new FormatException("\""+grouped.Value+"\" could be one number or more. Write thousands without spaces, for example 1200, or put a word between two numbers.");
        var found=Plain.Matches(text).Cast<Match>().Take(33).ToArray();
        if(found.Length>32)throw new FormatException("Select a smaller passage with up to 32 numbers.");
        Values=found.Select(m=>Decimal.Parse(m.Value,CultureInfo.InvariantCulture)).ToArray();
        Names=found.Select((m,i)=>{
            int start=Math.Max(0,m.Index-15),end=Math.Min(text.Length,m.Index+m.Length+15);
            return "#"+(i+1)+" · "+Regex.Replace(text.Substring(start,m.Index-start)+"["+m.Value+"]"+
                text.Substring(m.Index+m.Length,end-m.Index-m.Length),@"\s+"," ");
        }).ToArray();
    }
    public static string Material(string text){
        try{
            var tool=new QuantityTool(text);
            if(tool.Names.Length>=2)return text+"\n\nNumber references\n"+String.Join("\n",tool.Names);
        }catch(FormatException){}
        return text;
    }
    public static bool Accepts(string q){
        return q.Equals("Explore numbers",StringComparison.OrdinalIgnoreCase) || Formula.IsMatch(q);
    }
    public bool Parse(string q){
        if(Values.Length<2)return false;
        if(q.Equals("Explore numbers",StringComparison.OrdinalIgnoreCase)){
            Left=0;Right=1;Op=2;Reset();return true;
        }
        var match=Formula.Match(q);
        if(!match.Success)return false;
        var g=match.Groups;
        int l=Int32.Parse(g[1].Value)-1,r=Int32.Parse(g[3].Value)-1;
        int change=g[4].Success?Int32.Parse(g[4].Value)-1:-1;
        if(l==r || Math.Max(l,r)>=Values.Length || (change>=0 && change!=l && change!=r))return false;
        Left=l;Right=r;Op="+-*/".IndexOf(g[2].Value);Reset();
        if(change>=0){
            decimal n=Decimal.Parse(g[5].Value,CultureInfo.InvariantCulture);
            if(change==l)A=n;else B=n;
        }
        return true;
    }
    public bool Set(string left,string right){
        const string valid=@"\A"+Number+@"\z";
        if(!Regex.IsMatch(left,valid) || !Regex.IsMatch(right,valid))return false;
        A=Decimal.Parse(left,CultureInfo.InvariantCulture);
        B=Decimal.Parse(right,CultureInfo.InvariantCulture);
        return true;
    }
    public void Reset(){A=Values[Left];B=Values[Right];}
    public static string Format(decimal value){return value.ToString("0.############################",CultureInfo.InvariantCulture);}
    public string Equation(bool preview){
        decimal a=preview?A:Values[Left],b=preview?B:Values[Right];
        string expression=Format(a)+" "+Signs[Op]+" "+Format(b);
        if(Op==3 && b==0)return expression+" · undefined";
        decimal result=Op==0?a+b:Op==1?a-b:Op==2?a*b:a/b;
        decimal rounded=Decimal.Round(result,8);
        return expression+(result==rounded?" = ":" ≈ ")+Format(rounded);
    }
}
