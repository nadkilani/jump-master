// Whether what a desk reported is on the page it named as its source (pc/DESKS.md).
// No model has a say in it: the page's text is read by the desk's own browser before it
// closes, and each reported value is looked for in that text as it was written. It says
// what is on the page, not what is true, and it cannot judge a bare yes or no.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

static class DeskProof {
    public const int PageChars=600000;   // the most of a page's text that is read
    public const int WaitMs=6000;        // the longest a page gets to come back
    // The script that reads a page's text: the page's own, then what the page shows from inside
    // its open shadow roots and its frames of the same site, as the text a desk's model is
    // given has all three. A frame of another site cannot be read from the page and is left out.
    public static readonly string ReadText="(function(){var most="+PageChars+",text=document.body?document.body.innerText+'\\n':'';"+
        "function read(root,deep){if(deep>8)return;var all=root.querySelectorAll('*');"+
        "for(var i=0;i<all.length&&text.length<most;i++){var el=all[i],shadow=el.shadowRoot,inner=null;"+
        "if(shadow){for(var k=0;k<shadow.children.length;k++){var c=shadow.children[k];if(c.tagName!=='STYLE'&&c.tagName!=='SCRIPT'&&c.tagName!=='TEMPLATE')text+=(c.innerText||'')+'\\n';}read(shadow,deep+1);}"+
        "else if(el.tagName==='IFRAME'||el.tagName==='FRAME'){try{inner=el.contentDocument;}catch(e){}if(inner&&inner.body){text+=inner.body.innerText+'\\n';read(inner,deep+1);}}}}"+
        "read(document,0);return text.slice(0,most);})()";
    public const string NotOpenedWords="Its source is not a page this desk had open";
    public static string FoundWords(int values){return values==1?"1 value found on its source page":values+" values found on its source page";}
    public static string MissingWords(IEnumerable<string> names){return "Not on its source page as written: "+String.Join(", ",names);}
    public static string DoubtfulWords(IEnumerable<string> names){return "Its source page may say otherwise: "+String.Join(", ",names);}

    // Words that say nothing a page could confirm.
    static readonly string[] Small={"the","and","for","with","from","per","each","about","around","over","under","than","that","this","its","are","was",
        "yes","not","none","true","false","found","unknown"};

    static bool Groups(string text,int at){
        // Exactly three digits follow, as after the comma of 10,639,726.
        int n=0;
        while(at+n<text.Length && Char.IsDigit(text[at+n]))n++;
        return n==3;
    }
    // A comma that is a decimal mark, as in 12,50: one or two digits follow, and it is not one
    // of a list's ("8,10,12"). Two numbers listed with a comma and no space read as one
    // amount, which names a value as missing sooner than it finds one that is not there.
    static bool DecimalMark(string text,int at){
        int n=0;
        while(at+1+n<text.Length && Char.IsDigit(text[at+1+n]))n++;
        if(n<1 || n>2)return false;
        int after=at+1+n, before=at-1;
        if(after+1<text.Length && text[after]==',' && Char.IsDigit(text[after+1]))return false;
        while(before>=0 && Char.IsDigit(text[before]))before--;
        return !(before>0 && text[before]==',' && Char.IsDigit(text[before-1]));
    }
    // Signs that stay with their number.
    const string Money="$\u20AC\u00A3\u00A5\u20B9";
    static bool Sign(char c){return c=='%' || Money.IndexOf(c)>=0;}
    // A dash that stands between two things, as in "Premium - $12" and "$10 - $20": a space after
    // it, and text before it on its line. One that begins a line or a table's cell, or follows
    // a colon, an opening bracket, a bar or a currency sign, may be a loss and keeps its sign.
    // So does a true minus.
    static bool Between(string text,int at){
        if(text[at]!='-' || at+1>=text.Length || (text[at+1]!=' ' && text[at+1]!='\u00A0'))return false;
        int before=at-1;
        while(before>=0 && (text[before]==' ' || text[before]=='\u00A0'))before--;
        if(before<0 || "\t\r\n:(=,;|".IndexOf(text[before])>=0)return false;
        if(Money.IndexOf(text[before])<0)return true;
        // "12 \u20AC - 20 \u20AC" is a range. "Net $ - 80" is a loss.
        do before--;while(before>=0 && (text[before]==' ' || text[before]=='\u00A0'));
        return before>=0 && Char.IsDigit(text[before]);
    }
    // Text as it is compared: lower case, every mark a space, and a number's digits together:
    // "10,639,726" is 10639726, "10.6" stays 10.6 and "12,50" is 12.50. A currency or per cent
    // sign stays with its number however the two are spaced ("$12", "$ 12", "12 %"), and a word
    // written against a number is a word of its own ("$5USD" is $5 usd).
    public static string Flat(string text){
        text=text??"";
        var b=new StringBuilder(text.Length);
        for(int i=0;i<text.Length;i++){
            char c=text[i];
            char last=b.Length>0?b[b.Length-1]:' ';
            // Keep a loss distinct from a gain. The dash in 10-12 is a range.
            if((c=='-' || c=='\u2212' || c=='+') && (i==0 || !Char.IsLetterOrDigit(text[i-1])) && !Between(text,i)){
                int n=i+1;
                while(n<text.Length && (text[n]==' ' || text[n]=='\u00A0'))n++;
                char currency=n<text.Length && Money.IndexOf(text[n])>=0?text[n]:'\0';
                if(currency!='\0')n++;
                while(n<text.Length && (text[n]==' ' || text[n]=='\u00A0'))n++;
                if(n<text.Length && Char.IsDigit(text[n])){
                    if(last!=' ')b.Append(' ');
                    if(c!='+')b.Append('-');
                    if(currency!='\0')b.Append(currency);
                    i=n-1;continue;
                }
            }
            if(Char.IsLetterOrDigit(c)){
                if(last!=' ' && ((Char.IsLetter(c) && !Char.IsLetter(last)) || (Char.IsDigit(c) && last=='%')))b.Append(' ');
                b.Append(Char.ToLowerInvariant(c));continue;
            }
            bool between=i>0 && i+1<text.Length && Char.IsDigit(text[i-1]) && Char.IsDigit(text[i+1]);
            if(between && (c=='.' || (c==',' && DecimalMark(text,i)))){b.Append('.');continue;}
            // A time stays whole, so the 7 and the 15 of "7:15" are never found in 7:45 and 4:15.
            if(between && c==':' && (i+3==text.Length || (i+3<text.Length && !Char.IsDigit(text[i+3]))) && Char.IsDigit(text[i+2])){b.Append(':');continue;}
            if(between && (c==',' || c=='\u00A0' || c=='\u202F' || c=='\u2009') && Groups(text,i+1))continue;
            if(Money.IndexOf(c)>=0){
                // Before its number: "$12", or "$" and "12" on two lines of a price tag.
                int next=i+1;
                while(next<text.Length && Char.IsWhiteSpace(text[next]))next++;
                if(next+1<text.Length && (text[next]=='-' || text[next]=='\u2212') && Char.IsDigit(text[next+1])){
                    if(last!=' ')b.Append(' ');
                    b.Append('-').Append(c);i=next;continue;
                }
                if(next<text.Length && Char.IsDigit(text[next])){
                    if(last!=' ')b.Append(' ');
                    b.Append(c);i=next-1;continue;
                }
                // A price level: "$$" is a word of its own, and not "$" or "$$$".
                int run=1;
                while(i+run<text.Length && text[i+run]==c)run++;
                if(run>1 && run<=4){
                    if(last!=' ')b.Append(' ');
                    b.Append(c,run).Append(' ');i+=run-1;continue;
                }
            }
            if(Sign(c)){
                // After its number: "20%", "12 %".
                if(last==' ' && b.Length>1 && Char.IsDigit(b[b.Length-2])){b.Length--;last=b[b.Length-1];}
                if(Char.IsDigit(last)){b.Append(c);continue;}
            }
            if(last!=' ')b.Append(' ');
        }
        return HalfDay.Replace(b.ToString().Trim(),m=>m.Groups[1].Value+(m.Groups[2].Success?m.Groups[2].Value:":00")+m.Groups[3].Value+"m");
    }
    // The half of the day stays with its time: "7:15 AM" is never found in a page's 7:15 PM, nor
    // "11 PM" in its 11 AM. "9 AM", "9:00 AM" and "09:00 AM" are one time.
    static readonly Regex HalfDay=new Regex(@"(?<![\w:.%$\u20AC\u00A3\u00A5\u20B9-])0?([1-9]|1[0-2])(:[0-9]{2})? ([ap])(?:m| m)(?![\w])",RegexOptions.CultureInvariant),
        Time=new Regex(@"\A[0-9]{1,2}:[0-9]{2}\z",RegexOptions.CultureInvariant), Hour=new Regex(@"\A[0-9]{1,2}\z",RegexOptions.CultureInvariant);
    // Flat text with the signs taken off its numbers.
    static string Bare(string flat){
        if(flat.IndexOf('%')<0 && flat.IndexOfAny(Money.ToCharArray())<0)return flat;
        var b=new StringBuilder(flat.Length);
        foreach(char c in flat)if(!Sign(c))b.Append(c);
        return b.ToString();
    }
    // Digits a model grouped with ordinary spaces: "10 639 726". And the places in a number where
    // such spaces stand.
    static readonly Regex Spaced=new Regex(@"(?<![\w.,]|[0-9] )[1-9][0-9]{0,2}(?: [0-9]{3})+(?! ?[0-9])",RegexOptions.CultureInvariant),
        Thousands=new Regex(@"(?<=[0-9])(?<!\.[0-9]*)(?=(?:[0-9]{3})+(?![0-9]))",RegexOptions.CultureInvariant);
    // A name's number and an amount with its unit, which read as one: "iPhone 15 256 GB".
    static readonly Regex Named=new Regex(@"(\p{L}{3,} [0-9]{1,3}) ([0-9]{3} ?\p{L}+)",RegexOptions.CultureInvariant);
    // Words that may deny what stands with them. "No free plan" and "Free plan" are opposites, and
    // so is a page's "Free plan" with "No" in the next cell. Which words a no reaches cannot be
    // told for sure, so a value that stands only beside one is neither found nor missing.
    const string Denies=@"(?:\b(?:no|not|none|nor|neither|never|without|cannot|unavailable|non(?![-\s]?stop\b))\b|n['\u2019]t\b)";
    // Where one thing said ends and the next begins. Not inside a number.
    const string Break=@"(?:(?<![0-9])[,.:;]|[,.:;](?![0-9])|[!?()\[\]|\t\r\n\u2014]|(?<=\S[ \u00A0])[-\u2013](?=\s))";
    const string Charges="cards?|contracts?|commitments?|obligations?|fees?";
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    static readonly Regex Denial=new Regex(Denies,Plain), Breaks=new Regex(Break,Plain),
        // A stop before a small letter is an abbreviation's more often than a sentence's.
        Sentence=new Regex(@"(?<=[.!?;])\s+(?![\p{Ll}\s])|[\r\n]+",RegexOptions.CultureInvariant),
        // "Free plan available, no credit card required": a price page's closing aside says nothing of
        // what is before it, unless the value is about the card, the contract or the fee.
        About=new Regex(@"\b(?:"+Charges+@")\b",Plain),
        Aside=new Regex(@"(?:[,(]|\s[-\u2013]|\u2014|\swith\b)\s*no\s+(?:(?:credit|payment|long-term|annual|hidden|set-?up|sign-?up|extra)\s+)*(?:"+Charges+
            @")(?:\s+(?:is\s+|are\s+)?(?:required|needed|necessary))?[\s).!]*\z",Plain),
        // A line that answers the one above it with a no.
        BareDenial=new Regex(@"\A\W*(?:(?:no|none|never|not\s+\w+)\W*\z|(?:no\s+longer|unavailable|not\s+(?:yet|currently|available|included|offered|supported|provided|possible))\b)",Plain),
        Affirms=new Regex(@"\A\W*yes\b",Plain);
    // Text as Flat compares it, with its breaks kept, so that "SSO: No" and the "Free plan"
    // under it never read as "no free plan".
    static string Said(string text){return " "+String.Join(" | ",Breaks.Split(text).Select(Flat).Where(s=>s!=""))+" ";}
    // A page's text without the sentences and table rows that hold a no, and without a line or a
    // question that the next one answers with a no.
    static string Clear(string text,bool asides){
        var said=Sentence.Split(text).Where(s=>s.Trim()!="").ToArray();
        return String.Join("\n",said.Where((s,i)=>!Denial.IsMatch(asides?Aside.Replace(s,""):s) &&
            (i+1==said.Length || !(BareDenial.IsMatch(said[i+1]) || (s.TrimEnd().EndsWith("?",StringComparison.Ordinal) && Denial.IsMatch(said[i+1]) && !Affirms.IsMatch(said[i+1]))))));
    }
    // A page as values are looked for in it: whole, without what stands beside a no, and as said.
    // Each is made once, when the first value needs it.
    public sealed class Page {
        public readonly string Whole;
        readonly Lazy<string> clear, aside, said;
        public Page(string text){
            Whole=Wide(text);
            clear=new Lazy<string>(()=>Wide(Clear(text,false)));aside=new Lazy<string>(()=>Wide(Clear(text,true)));said=new Lazy<string>(()=>Said(text));
        }
        static string Wide(string text){return " "+Flat(text)+" ";}
        public string Undenied(string value){return About.IsMatch(value)?clear.Value:aside.Value;}
        public bool Says(string value){return said.Value.IndexOf(Said(value),StringComparison.Ordinal)>=0;}
    }
    public enum Mark {Nothing,Missing,Doubtful,Found}
    // What a page says of a reported value. Doubtful: it is there, but beside a no, or the value holds a
    // no that the page does not say in the same words. The person looks. Nothing: nothing to look for.
    public static Mark Look(string value,Page page){
        bool? on=OnPage(value,page.Whole);
        bool denies=on!=null && Denial.IsMatch(value);
        if(denies && page.Says(value))return Mark.Found;
        if(on!=true)return on==null?Mark.Nothing:Mark.Missing;
        if(denies)return Mark.Doubtful;
        // Said as a whole only beside a no: then its words here and there on the page do not make up for it.
        string rest=page.Undenied(value), whole=" "+Flat(value)+" ";
        bool only=page.Whole.IndexOf(whole,StringComparison.Ordinal)>=0 && rest.IndexOf(whole,StringComparison.Ordinal)<0;
        return !only && OnPage(value,rest)==true?Mark.Found:Mark.Doubtful;
    }
    static bool Level(string word){return word.Length>1 && word.All(c=>Money.IndexOf(c)>=0);}
    // Whether a reported value is in a page's text (given as Flat, with a space at each end):
    // the value as a whole; or, when it holds numbers, every one of them (the words around a
    // number are the model's own: "$12 per user per month" for a page's "$12 user / mo"); or,
    // when it holds none, every word of it that says something. An amount given with a sign
    // ("$15", "20%") is found only with that sign; a number given bare is found with or
    // without one, and digits grouped with spaces are one number. null when there is nothing to
    // look for: an empty value, "not found", a bare yes or no.
    public static bool? OnPage(string value,string page){
        string joined=Spaced.Replace(value??"",m=>m.Value.Replace(' ','\u00A0')), v=Flat(joined);
        var words=v.Split(' ').Where(w=>w.Any(Char.IsDigit) || Level(w) || (w.Length>=3 && !Small.Contains(w))).Distinct().ToArray();
        if(words.Length==0)return null;
        string bare=Bare(page);
        Func<string,bool> stands=w=>(w.Any(Sign)?page:bare).IndexOf(" "+w+" ",StringComparison.Ordinal)>=0;
        // A time given without its half of the day is found with either.
        // So is the hour that shares one: the 5 of "5-11 PM" on a page's "5 PM-11 PM".
        bool shared=words.Any(w=>Char.IsDigit(w[0]) && w.EndsWith("m",StringComparison.Ordinal) && w.Contains(":"));
        Func<string,bool> has=w=>{
            string time=Time.IsMatch(w)?w:shared && Hour.IsMatch(w)?w+":00":null;
            return stands(w) || (time!=null && (stands(time+"am") || stands(time+"pm")));
        };
        // A page's own spaces are not joined, so digits grouped with them are looked for as written too.
        Func<string,bool> on=w=>has(w) || (joined!=value && has(Thousands.Replace(w," ")));
        if(on(v))return true;
        var numbers=words.Where(w=>w.Any(Char.IsDigit) || Level(w)).ToArray();
        if((numbers.Length>0?numbers:words).All(on))return true;
        // That digits joined by a space are one number is a guess. They are two where the page has the
        // first with the name before it and the second with the unit after it, each as written.
        var named=joined==value?Match.Empty:Named.Match(value);
        return named.Success && !Small.Contains(named.Value.Split(' ')[0].ToLowerInvariant()) && has(Flat(named.Groups[1].Value)) && has(Flat(named.Groups[2].Value)) &&
            Flat(value).Split(' ').Where(w=>w.Any(Char.IsDigit)).All(has);
    }
    // What to say of a row whose source page was read. null when no value could be looked for.
    public static string Words(string[] names,string[] cells,string pageText){
        var page=new Page(pageText??"");
        List<string> missing=new List<string>(), doubtful=new List<string>();
        int found=0;
        for(int i=0;i<names.Length && i<cells.Length;i++){
            var mark=Look(cells[i],page);
            if(mark==Mark.Found)found++;
            else if(mark==Mark.Missing)missing.Add(names[i]);
            else if(mark==Mark.Doubtful)doubtful.Add(names[i]);
        }
        string words=String.Join(". ",new[]{missing.Count>0?MissingWords(missing):"",doubtful.Count>0?DoubtfulWords(doubtful):""}.Where(s=>s!=""));
        return words!=""?words:found>0?FoundWords(found):null;
    }
    // The web address in a Source cell, as written. "" when there is none.
    public static string Link(string source){
        foreach(var part in (source??"").Split(new[]{' ','\t','\n','\r'},StringSplitOptions.RemoveEmptyEntries)){
            string word=part.TrimStart('<','(','[','"','\'').TrimEnd('>',']','"','\'','.',',',';');
            // A closing bracket belongs to the sentence unless the address opened one: .../Mercury_(planet)
            while(word.EndsWith(")",StringComparison.Ordinal) && word.Count(c=>c==')')>word.Count(c=>c=='('))word=word.Substring(0,word.Length-1).TrimEnd('.',',',';');
            Uri u;
            if(Uri.TryCreate(word,UriKind.Absolute,out u) && (u.Scheme=="http" || u.Scheme=="https"))return word;
        }
        return "";
    }
    // The address a Source cell opens, or null when there is none to open. A model wrote the cell after reading
    // strange pages: a site in look-alike letters is written as xn--..., and an address with a name before an @,
    // which makes one site look like another, opens nothing.
    public static string Opens(string source){
        Uri u;
        if(!Uri.TryCreate(Link(source),UriKind.Absolute,out u) || u.Host=="" || u.UserInfo!="")return null;
        try{
            string at=u.Scheme+"://"+(u.HostNameType==UriHostNameType.Dns?u.IdnHost:u.Host)+(u.IsDefaultPort?"":":"+u.Port)+
                u.GetComponents(UriComponents.PathAndQuery|UriComponents.Fragment,UriFormat.UriEscaped);
            return at.Length<=2000 && at.All(c=>c>' ' && c<='~')?at:null;
        }catch(UriFormatException){return null;}
    }
    // That address in the words of a link: the whole site first, however long it is, and only the rest is cut.
    public static string Shown(string address){
        string at=address.Substring(address.IndexOf("://",StringComparison.Ordinal)+3);
        int site=at.IndexOf('/');
        if(at.Length==site+1)return at.Substring(0,site);
        return at.Length-site<=120?at:at.Substring(0,site+119)+"\u2026";
    }
    // An address as two are compared: the same page whether written with http or https, with
    // or without www, a closing slash or a place on the page. "" when it is not a web address.
    public static string Address(string url){
        Uri u;
        if(!Uri.TryCreate(Link(url),UriKind.Absolute,out u))return "";
        string host=u.Host.ToLowerInvariant();
        if(host.StartsWith("www.",StringComparison.Ordinal))host=host.Substring(4);
        return host+(u.IsDefaultPort?"":":"+u.Port)+Spelled(u.AbsolutePath).TrimEnd('/')+Spelled(u.Query.Replace("+","%20"));
    }
    // Whether a page opened at the first address and now at the second is still that page: a results
    // page adds to its own address as it opens. The new path is the old one or lies under it, and
    // nothing the old address asked for is gone. A site that sends a page that is no more to its
    // front page, or to another page, has not renamed it.
    public static bool Renamed(string asked,string now){
        string a=Address(asked), b=Address(now);
        if(a=="" || b=="")return false;
        string[] one=a.Split(new[]{'?'},2), two=b.Split(new[]{'?'},2);
        if(two[0]!=one[0] && (one[0].IndexOf('/')<0 || !two[0].StartsWith(one[0]+"/",StringComparison.Ordinal)))return false;
        var has=two.Length>1?two[1].Split('&'):new string[0];
        return one.Length<2 || two[0]!=one[0] || one[1].Split('&').All(has.Contains);
    }
    // Whether two addresses are of one site.
    public static bool SameSite(string one,string other){
        string a=Address(one), b=Address(other);
        return a!="" && b!="" && a.Split('/','?')[0]==b.Split('/','?')[0];
    }
    // A path or a query in its one spelling: a letter, a digit or one of - . _ ~ is written
    // plain, a space in a query is %20, a letter beyond ASCII is escaped, and every other escaped byte stays escaped, so
    // "%26" in one address is never the "&" of another.
    static string Spelled(string part){
        var b=new StringBuilder(part.Length);
        for(int i=0;i<part.Length;i++){
            char c=part[i];
            if(c=='%' && i+2<part.Length && Uri.IsHexDigit(part[i+1]) && Uri.IsHexDigit(part[i+2])){
                int v=Uri.FromHex(part[i+1])*16+Uri.FromHex(part[i+2]);
                bool plain=v<128 && (Char.IsLetterOrDigit((char)v) || "-._~".IndexOf((char)v)>=0);
                b.Append(plain?((char)v).ToString():"%"+v.ToString("X2"));
                i+=2;
            }
            else if(c<128)b.Append(c);
            else{
                int n=Char.IsHighSurrogate(c) && i+1<part.Length?2:1;
                foreach(byte x in Encoding.UTF8.GetBytes(part.Substring(i,n)))b.Append('%').Append(x.ToString("X2"));
                i+=n-1;
            }
        }
        return b.ToString();
    }
}
