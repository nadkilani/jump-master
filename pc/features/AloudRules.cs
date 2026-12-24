using System;
using System.Text.RegularExpressions;

// What "Read replies aloud" says (Settings; Native.cs ReadAloud): the words without what only makes sense to the eye.
// Pure, checked on any OS by pc/check/websearch.
static class AloudRules {
    // About a minute of speech. The whole answer is on the screen.
    public const int Most=700;
    public const string Rest=" The rest is on the screen.";
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;

    public static string Spoken(string text){
        text=(text??"").Replace("\r","");
        if(text.Length>20000)text=text.Substring(0,20000);
        text=Regex.Replace(text,@"\[([^\[\]\n]+)\]\((?:[^()\s]|\([^()\s]*\))+\)","$1");                       // [words](address): the words
        text=Regex.Replace(text,@"\bhttps?://[^\s<>""]+",delegate(Match m){return Site(m.Value);},Plain);
        text=Regex.Replace(text,@"^[ \t]*(?:#{1,6}|[-*\u2022]|>)[ \t]+","",RegexOptions.Multiline);   // headings, bullets, quotes
        // Signs around words only: 2**10 and __init__ keep theirs.
        text=Regex.Replace(text,@"(?<![\w*])(\*\*|__)(?=\S)([^*_\n]{1,200}?)(?<=\S)\1(?![\w*(])",delegate(Match m){return m.Groups[1].Value=="__" && Regex.IsMatch(m.Groups[2].Value,@"\A\w+\z")?m.Value:m.Groups[2].Value;});
        text=text.Replace("`","");
        // Each line is a sentence of its own, or a list runs together.
        text=Regex.Replace(text,@"(?<=[\p{L}\p{N})%])[ \t]*\n\s*",". ");
        text=Regex.Replace(text,@"\s+"," ").Trim();
        if(text.Length<=Most)return text;
        // The last sentence that ends in time. A dot inside 4.50 ends none.
        int end=Most-1;
        while(end>0 && !("\u3002\uff01\uff1f".IndexOf(text[end])>=0 || (".?!".IndexOf(text[end])>=0 && text[end+1]==' ')))end--;
        if(end<Most/2)end=Math.Max(text.LastIndexOf(' ',Most-1),Most/2)-1;
        text=text.Substring(0,end+1).TrimEnd();
        if(Char.IsHighSurrogate(text[text.Length-1]))text=text.Substring(0,text.Length-1);
        return text+(Char.IsLetterOrDigit(text[text.Length-1])?".":"")+Rest;
    }
    // "https://www.booking.com/a?b=c" is read as "booking.com". One with a name before the site, as in
    // https://bank.example@other.example/, or with no name at all is "a web address": half of it would name the wrong site.
    static string Site(string address){
        int end=address.Length;
        while(end>0 && ".,;:!?'\u2019\u201d]*_`".IndexOf(address[end-1])>=0 || end>0 && address[end-1]==')' && address.Substring(0,end).IndexOf('(')<0)end--;
        var m=Regex.Match(address.Substring(0,end),@"\Ahttps?://(?:www\.)?([^/?#\\@:\[\]]+)(?::[0-9]+)?(?=[/?#]|\z)",Plain);
        return (m.Success?m.Groups[1].Value.TrimEnd('.'):"a web address")+address.Substring(end);
    }
    // Never what the step is: it can hold a whole message, or a word that a hands-free session would take for an order.
    public const string Waiting="A step needs your answer. Look at its window.";
}
