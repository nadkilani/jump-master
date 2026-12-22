using System;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

// A row is a named whole and one subset. Neither headers nor values are
// instructions. Requests can only propose a view of one of these rows.
sealed class CountTable {
    public const int Limit=31;
    readonly string[] keys;
    readonly int[] totals,parts;
    readonly VisitWeek week;
    public readonly string Key,Whole,Part;
    public int Count {get{return keys.Length;}}
    public string Name(int i){return keys[i];}
    public int Total(int i){return totals[i];}
    public int PartOf(int i){return parts[i];}
    public static CountTable SampleCounts(){
        var week=VisitWeek.Sample();
        return new CountTable("Day\tvisits\tschool visits\n"+String.Join("\n",Enumerable.Range(0,VisitWeek.Days)
            .Select(i=>((DayOfWeek)((i+1)%7)).ToString()+"\t"+week.Total(i)+"\t"+week.School(i))));
    }
    public CountTable(VisitWeek visits){
        week=visits;
        Key="Day";Whole="Visits";Part="School visits";
        var rows=Enumerable.Range(0,VisitWeek.Days);
        keys=rows.Select(VisitWeek.Day).ToArray();
        totals=rows.Select(visits.Total).ToArray();parts=rows.Select(visits.School).ToArray();
    }
    static readonly StringComparer Match=StringComparer.OrdinalIgnoreCase;
    static string Label(string value){
        string s=value.Trim();
        if(s.Length==0 || s.Length>48 || "=+-@".Contains(s[0]) ||
           s.Any(c=>Char.IsControl(c) || Char.IsSurrogate(c) || Char.GetUnicodeCategory(c)==UnicodeCategory.Format ||
                    c=='\u2028' || c=='\u2029' || !System.Xml.XmlConvert.IsXmlChar(c)))
            throw new FormatException("Use short, plain text headings and row labels.");
        return s;
    }
    public CountTable(string text){
        const string shape="Use three columns with headings and 2 to 31 rows. Put labels first, totals second and the included counts last.";
        if(text.Length>12000)throw new FormatException(shape);
        string[] lines=text.Replace("\r\n","\n").TrimEnd('\n').Split('\n');
        if(lines.Length<3 || lines.Length>Limit+1)throw new FormatException(shape);
        var header=lines[0].Split('\t').Select(Label).ToArray();
        if(header.Length!=3 || header.Distinct(Match).Count()!=3)throw new FormatException(shape);
        Key=header[0];Whole=header[1];Part=header[2];
        keys=new string[lines.Length-1];parts=new int[Count];totals=new int[Count];
        for(int i=0;i<Count;i++){
            var cells=lines[i+1].Split('\t');
            if(cells.Length!=3)throw new FormatException(shape);
            keys[i]=Label(cells[0]);
            if(!Int32.TryParse(cells[1],NumberStyles.None,CultureInfo.InvariantCulture,out totals[i]) ||
               !Int32.TryParse(cells[2],NumberStyles.None,CultureInfo.InvariantCulture,out parts[i]) ||
               parts[i]>totals[i])throw new FormatException("Check row "+(i+2)+". Use whole counts with the included count at most the total.");
        }
        if(keys.Distinct(Match).Count()!=Count)throw new FormatException("Give each row a unique label. Include dates for repeated days.");
    }
    public string Rows(){
        return Key+"\t"+Whole+"\t"+Part+"\n"+String.Join("\n",Enumerable.Range(0,Count)
            .Select(i=>Name(i)+"\t"+Total(i)+"\t"+PartOf(i)));
    }
    public string Summary(int i){
        return week!=null?week.Summary(i):String.Format("{0} · {1} {2:N0} · {3} {4:N0}",Name(i),Whole,Total(i),Part,PartOf(i));
    }
    public int Scenario(int i,int percent){
        if(percent<0 || percent>100)throw new ArgumentOutOfRangeException();
        return Total(i)-PartOf(i)+(int)((PartOf(i)*(long)percent+50)/100);
    }
    // A lower-case word that opens a sentence gets a capital. "iPhone" stays as the person wrote it.
    static string Opening(string label){
        return label.Split(' ')[0].Any(Char.IsUpper)?label:Char.ToUpperInvariant(label[0])+label.Substring(1);
    }
    public string Caption(int i,int? baseline=null,bool brief=false){
        if(baseline==i)throw new ArgumentException("Choose two different rows.");
        if(brief && (baseline.HasValue || i>0)){
            int reference=baseline??(i-1);
            return String.Format("{0} vs {1} · {2} {3:+#,0;-#,0;0} · {4} {5:+#,0;-#,0;0}",
                Name(i),Name(reference),Whole,Total(i)-Total(reference),Part,PartOf(i)-PartOf(reference));
        }
        if(!baseline.HasValue){
            if(week!=null)return week.Caption(i);
            if(i==0)return Summary(i);
        }
        // Any two rows, the one above when none was named. Only a week's days follow each other in
        // time, so nothing here says that one thing changed into the other.
        int b=baseline??(i-1);
        int difference=Total(i)-Total(b),included=PartOf(i)-PartOf(b);
        return String.Format("{0} compared with {1}. {2} {3:N0} vs {4:N0} ({5:+#,0;-#,0;0}). {6} {7:N0} vs {8:N0} ({9:+#,0;-#,0;0}). Difference outside {10} {11:+#,0;-#,0;0}.",
            Opening(Name(i)),Name(b),Opening(Whole),Total(i),Total(b),difference,Opening(Part),PartOf(i),PartOf(b),included,Part,difference-included);
    }
    public bool SameAs(CountTable other){
        return other!=null && Key==other.Key && Whole==other.Whole && Part==other.Part &&
            keys.SequenceEqual(other.keys) && totals.SequenceEqual(other.totals) && parts.SequenceEqual(other.parts);
    }
    public int InitialRow(string request,int selected){
        return ChartCommand.Parse(request)==ChartCommand.Intent.Explain &&
                ChartCommand.Normalize(request).EndsWith("explain the spike",StringComparison.OrdinalIgnoreCase)?Peak():selected;
    }
    public int Peak(){
        int max=totals.Max();
        return totals.Count(n=>n==max)==1?Array.IndexOf(totals,max):-1;
    }
    public const string Pick="Choose a row on the chart or name it in your question.";
    public string Resolve(string words,int current,out int target,out int percent,out ChartCommand.Intent intent){
        int? baseline;
        return Resolve(words,current,out target,out percent,out intent,out baseline);
    }
    // Exhaust every exact match before trying sentence punctuation.
    static string[] Readings(string text){
        return text.Length>0 && "?.!".IndexOf(text[text.Length-1])>=0
            ?new[]{text,text.Substring(0,text.Length-1)}:new[]{text};
    }
    int FindRow(string label){
        return Array.FindIndex(keys,key=>Match.Equals(key,label));
    }
    public string[] Spoken(){
        // Use only plain English words in the constrained speech grammar.
        var names=keys.Where(key=>Regex.IsMatch(key,@"\A[A-Za-z]+(?: [A-Za-z]+)*\z"));
        var comparisons=from name in names
            from start in new[]{"compare with ","compare it with ","compare that with ","what about "}
            select start+name;
        return ChartCommand.Words.Concat(comparisons).Distinct(Match).ToArray();
    }
    // Match whole questions against this small table. Splitting at "with"
    // can silently pick the wrong pair when those words occur inside labels.
    string Comparison(string q,int current,out int target,out int? baseline){
        target=current;baseline=null;
        foreach(string question in Readings(q)){
            for(int i=-1;i<Count;i++){
                string prefix=i<0?"compare with ":"compare "+Name(i)+" with ";
                if(!question.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))continue;
                int row=FindRow(question.Substring(prefix.Length));
                if(row<0)continue;
                if(baseline.HasValue)return "More than one pair matches. Select a row and type only the comparison starting with “compare with”.";
                target=i<0?current:i;
                baseline=row;
            }
            if(baseline.HasValue)break;
        }
        // A literal pair, including a row named "It", always wins.
        if(!baseline.HasValue){
            foreach(string prefix in new[]{"compare it with ","compare that with "}){
                if(!q.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))continue;
                foreach(string name in Readings(q.Substring(prefix.Length))){
                    int row=FindRow(name);
                    if(row>=0){baseline=row;break;}
                }
            }
        }
        if(!baseline.HasValue)return "Use the exact row names on either side of “with”.";
        if(target<0 || target>=Count)return Pick;
        return target==baseline?"Choose two different rows.":null;
    }
    public string Resolve(string words,int current,out int target,out int percent,out ChartCommand.Intent intent,out int? baseline,bool adjusting=false){
        baseline=null;target=current;percent=0;
        string q=words.Trim();
        if(q.StartsWith("compare ",StringComparison.OrdinalIgnoreCase)){
            intent=ChartCommand.Intent.Explain;
            return Comparison(q,current,out target,out baseline);
        }
        const string follow="what about ";
        if(q.StartsWith(follow,StringComparison.OrdinalIgnoreCase)){
            intent=ChartCommand.Intent.Move;
            int row=-1;
            foreach(string label in Readings(q.Substring(follow.Length))){
                row=FindRow(label);
                if(row>=0)break;
            }
            if(row<0)return Pick;
            target=row;
            return null;
        }
        // Preserve a terminal period that belongs to an exact label.
        if(q.Length>0 && "?.!".IndexOf(q[q.Length-1])>=0 &&
           !keys.Concat(new[]{Part}).Any(label=>q.EndsWith(" "+label,StringComparison.OrdinalIgnoreCase)))
            q=q.Substring(0,q.Length-1);
        intent=ChartCommand.Parse(q);
        if(intent==ChartCommand.Intent.Move){
            if(current<0 || current>=Count)return Pick;
            bool forward=Match.Equals(ChartCommand.Normalize(q),"next row");
            int row=current+(forward?1:-1);
            if(row<0 || row>=Count)return forward?"Already at the last row.":"Already at the first row.";
            target=row;
            return null;
        }
        if(intent==ChartCommand.Intent.Remove && !Match.Equals(q,"remove the included count"))intent=ChartCommand.Intent.Unknown;
        if(intent==ChartCommand.Intent.Share)percent=50;
        if(intent==ChartCommand.Intent.Unknown){
            var keep=Regex.Match(q,@"\Akeep ([0-9]{1,3})%\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
            if(keep.Success && Int32.Parse(keep.Groups[1].Value,CultureInfo.InvariantCulture)<=100){
                percent=Int32.Parse(keep.Groups[1].Value,CultureInfo.InvariantCulture);
                intent=ChartCommand.Intent.Share;
            }else if(Match.Equals(q,"remove "+Part) || Match.Equals(q,"remove the included count"))
                intent=ChartCommand.Intent.Remove;
            else if(Match.Equals(q,"explain this"))intent=ChartCommand.Intent.Explain;
            else if(Match.Equals(q,"what if this had no "+Part))intent=ChartCommand.Intent.Remove;
            else{
                for(int i=0;i<Count;i++){
                    string key=Name(i);
                    if(Match.Equals(q,"explain "+key) || Match.Equals(q,"why did "+key+" jump")){
                        intent=ChartCommand.Intent.Explain;target=i;break;
                    }
                    if(Match.Equals(q,"what if "+key+" had no "+Part) ||
                       Match.Equals(q,"what would "+key+" look like without "+Part) ||
                       Match.Equals(q,"remove "+Part+" from "+key)){
                        intent=ChartCommand.Intent.Remove;target=i;break;
                    }
                }
            }
        }
        if(intent==ChartCommand.Intent.Unknown)return "Use the exact row and column names in this table.";
        if(intent==ChartCommand.Intent.Discard || intent==ChartCommand.Intent.Guide)return null;
        if(target<0 || target>=Count)return Pick;
        // A slider carried to an empty subset still controls the next row.
        if(adjusting && intent==ChartCommand.Intent.Share)return null;
        bool scenario=intent==ChartCommand.Intent.Remove || intent==ChartCommand.Intent.Share;
        return scenario && PartOf(target)==0?"This row already has none of that group.":null;
    }
}
