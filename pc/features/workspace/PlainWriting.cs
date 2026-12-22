using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

// Each suggestion keeps its original offsets. Never treat the selected words
// as commands or infer names, dates, or facts from the paragraph.
sealed class PlainWriting {
    public const int Limit=8000;
    public readonly string Source;
    public sealed class Edit {
        public int Start;
        public string Before,After;
        public bool Keep=true;
    }
    public readonly Edit[] Edits;
    public static bool Accepts(string question){
        return Regex.IsMatch(question??"",@"\A(?:please )?(?:make this less formal|simplify this|make this more direct)[.?!]?\z",
            RegexOptions.CultureInvariant|RegexOptions.IgnoreCase);
    }
    static readonly Dictionary<string,string> Phrases=new Dictionary<string,string>{
        {"in order to","to"},{"due to the fact that","because"},{"at this point in time","now"},
        {"with regard to","about"},{"in the event that","if"},{"as a result of","because of"},
        {"at your earliest convenience","when you can"},{"please do not hesitate to","please"},
        {"in the near future","soon"},{"a large number of","many"},
        {"on a daily basis","daily"},{"prior to","before"},{"subsequent to","after"},
        {"in accordance with","under"},{"for the purpose of","for"},{"please be advised that","please note that"}
    };
    // Where a replacement would break the sentence: "many the guests", "many us", "such many", and
    // results that are "under expectations".
    const string Breaks=@"(?<!\ba large number of(?=\s+(?:(?:the|these|those|this|that|my|our|your|his|her|its|their|us|them|you|it|which|whom|whose|what|all|both)\b|\w+['’])))"+
        @"(?<!\b(?:such|quite|rather|what)\s+a large number of)(?<!\b(?:is|are|was|were|be|been|being|not|always|also|still|\w+ly)\s+in accordance with)";
    static readonly Regex Candidates=new Regex(
        @"[“""][^”""\r\n]*[”""]|(?<!\w)[‘'](?:[^’'\r\n]|(?<=\w)[’'](?=\w))*[’'](?!\w)|\x60[^\x60\r\n]*\x60|(?:https?://|www\.)\S*|"+
        @"(?<![\w/_.@-])(?<phrase>"+String.Join("|",Phrases.Keys.Select(Regex.Escape))+@")(?![\w/@-])"+Breaks,
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    public PlainWriting(string text){
        if(String.IsNullOrWhiteSpace(text) || text.Length>Limit ||
           text.Any(c=>Char.IsControl(c) && c!='\n' && c!='\t' && c!='\r'))
            throw new FormatException("Select up to 8,000 characters of plain text.");
        Source=text;
        var edits=new List<Edit>();
        foreach(Match found in Candidates.Matches(text)){
            if(!found.Groups["phrase"].Success)continue;
            string key=found.Value.ToLowerInvariant();
            string after;
            if(!Phrases.TryGetValue(key,out after))continue;
            if(found.Value!=key){
                if(found.Value!=Char.ToUpperInvariant(key[0])+key.Substring(1))continue;
                after=Char.ToUpperInvariant(after[0])+after.Substring(1);
            }
            edits.Add(new Edit{Start=found.Index,Before=found.Value,After=after});
        }
        Edits=edits.ToArray();
    }
    public string Result(){
        var output=new System.Text.StringBuilder();
        int start=0;
        foreach(var edit in Edits){
            if(!edit.Keep)continue;
            output.Append(Source,start,edit.Start-start).Append(edit.After);
            start=edit.Start+edit.Before.Length;
        }
        return output.Append(Source,start,Source.Length-start).ToString();
    }
}
