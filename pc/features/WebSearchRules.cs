using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

// No: nothing is offered. Maybe: a quiet button, and Enter does what it always did.
// Yes: Enter asks to search the web, and a button beside it does the task on screen instead.
enum WebSearchFit { No, Maybe, Yes }

// Which sentences in the task box are a search of the web, decided on this PC with no model and
// no network, and the words and numbers of that search. No interface here, so pc/check/websearch
// runs the cases on any OS. The window side is WebSearch.cs.
//
// The rule is narrow on purpose: a missed search costs one press, a task about the open app that is
// taken for a search costs trust. The sentence must start with the thing looked for (or a plain
// "find"), name a place, a route or a rank, and say one thing more (a date, a price, "good"). One
// word about a file, an email, a page, a control or a step anywhere in it, and it is not a search.
static class WebSearchRules {
    const RegexOptions Options=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    static Regex Rule(string pattern){return new Regex(pattern,Options);}

    // ---- what is never a search
    static readonly Regex NotASearch=Rule(@"\b(?:"+
        // Steps, and things done to something that is already there.
        @"click|press|tap|type|fill|paste|copy|send|reply|respond|forward|share|submit|book|booked|booking(?!\.com)|reserved?|reservations?|"+
        @"buy|purchase|order|pay|checkout|cancel|delete|remove|save|print|upload|download|sign ?(?:in|up)|log ?in|scroll|select(?:ed)?|"+
        @"highlight(?:ed)?|confirm(?:ed|ation)?|put|add|insert|move|schedule|remind|write|draft|summari[sz]e|translate|text|call|open (?:the|an?|its?|up|each|my)|"+
        @"then|tell|invite|make|create|rename|close(?! to\b| by\b)|(?:coffee|drinks?|brunch|breakfast|lunch|dinner) (?:at \d|with\b)|"+
        // Files, mail, and what is on a screen.
        @"files?|folders?|documents?|docs?|pdfs?|spreadsheets?|worksheets?|sheets?|workbooks?|cells?|columns?|rows?|slides?|decks?|presentations?|"+
        @"paragraphs?|sentences?|clipboard|screenshots?|e-?mails?|mails?|inbox|messages?|attachments?|calendars?|meetings?|notes|"+
        @"tabs?|pages?|webpage|button|menu|field|checkbox|dialog|popup|screen|windows?(?! seat\b)|cursor|ribbon|toolbar|sidebar|desktop|taskbar|browser|app|"+
        @"(?:the|this|that|an?) (?:list|table|chart|graph|map|form|report)|by (?:name|date|count|amount|score|sales|revenue|profit)|"+
        // Apps and sites by the names people say, open or not.
        @"word|excel|powerpoint|outlook|gmail|teams|slack|notion|canvas|onenote|onedrive|(?<!\b(?:minutes?|min|mins|hours?|short) )drive|notepad|spotify|discord|"+
        @"whatsapp|chrome|firefox|google maps|"+
        // Something the person has or sees already.
        @"(?:my|our)(?! (?:wife|husband|partner|family|kids|son|daughter|parents|mom|dad|friends?|birthday|anniversary)\b)|mine|your|his|her|their|"+
        @"it|them|these|those|here|current|same|yesterday|ago|status|delayed|itinerary|receipts?|invoices?|expenses?|refund|boarding|gate|"+
        @"this\b(?! (?:week(?:end|day)?|month|year|spring|summer|autumn|fall|winter|morning|afternoon|evening|"+Days+"|"+Months+@")\b)|"+
        @"that(?! (?:has|have|is|are|allows?|offers?|serves?|includes?|takes?|accepts?)\b)|"+
        @"the (?:(?:first|second|last|next|other) )?(?:hotels?|flights?|trains?|restaurants?|rooms?|places?|trips?|ones?|links?|options?|results?)|"+
        @"flight (?:number|no\b|(?!(?:on|by|in|at) )[a-z]{2} ?\d{2,4}\b|\d{2,4}\b)"+
        @")\b");
    // What nobody should send off by pressing Enter: an address for mail, a password, a card or a long number.
    static readonly Regex Personal=Rule(@"@|\d(?:[ \-\u2010-\u2015]*\d){6}|\b(?:passwords?|passcodes?|passports?|cards?)\b");
    const string Days="(?:mon|tues|wednes|thurs|fri|satur|sun)days?|(?:mon|tue|wed|thu|fri|sat|sun)",
        Months="january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec";

    // ---- the sentence's parts
    const string Number=@"(?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)";
    const string Rank=@"(?:best(?: rated)?|cheapest|top(?:[- ]rated)?|highest[- ]rated|most (?:popular|affordable|reliable|comfortable|used)|least expensive|"+
        @"lowest[- ]priced|fastest|shortest|quietest|lightest|nicest|newest|closest|nearest)";
    const string Kitchen=@"(?:italian|french|spanish|portuguese|greek|turkish|lebanese|mediterranean|mexican|peruvian|brazilian|japanese|korean|chinese|"+
        @"cantonese|sichuan|thai|vietnamese|indian|ethiopian|american|vegan|vegetarian|halal|kosher|gluten[- ]free)";
    const string Quality=@"(?:good|great|nice|decent|cheap|affordable|inexpensive|budget|luxury|boutique|quiet|romantic|co[sz]y|central|fancy|casual|authentic|"+
        @"(?:family|pet|dog|kid)[- ]friendly|(?:\d|three|four|five)[- ]stars?|late[- ]night|last[- ]minute|beachfront|non[- ]?stop|direct|one[- ]way|round[- ]trip|"+
        @"return|overnight|(?:business|first)[- ]class|economy|"+Kitchen+")";
    const string Before=@"(?:(?:an?|some|any|and|"+Number+"|(?:the )?(?:"+Number+" )?"+Rank+"(?: "+Number+")?|"+Quality+@"),? )*";
    const string Asked=@"(?:(?:hey|please|can you|could you),? )*(?<lead>(?:help (?:me|us) )?(?:find|look for|look into|research|compare)(?: (?:me|us))? |"+
        @"(?:i|we)(?:'m| am| are|'re)? (?:need|want|looking for) |looking for |(?<weak>show me |search (?:for )?|look up |what(?:'s| is| are) |which (?:is|are) |"+
        @"where can (?:i|we) (?:get|find|eat) |how much (?:is|are) ))?";
    const string Stay=@"(?:hotels?(?: rooms?)?|hostels?|motels?|resorts?|airbnbs?|b&bs?|guest ?houses?|apartments?|villas?|(?:vacation|holiday) rentals?|places? to stay|accommodation)";
    const string Meal=@"(?:brunch|breakfast|lunch|dinner)";
    const string Eat=@"(?:(?:ramen|sushi|pizza|tacos?|burgers?|barbecue|bbq|dim sum|pho|curry|noodles?|steak|seafood|ice cream|coffee|cocktails?|"+Kitchen+"|"+Meal+
        @") ?)?(?:restaurants?|places?(?: to eat)?|spots?|food|caf[e\u00E9]s?|coffee shops?|bars?|bakery|bakeries|bistros?|pubs?|somewhere to eat|"+
        @"ramen|sushi|pizza|tacos?|burgers?|barbecue|bbq|dim sum|pho|curry|noodles?|steak|seafood|ice cream|coffee|cocktails?)";
    const string See="(?:things to do|museums?|concerts?|(?:car|bike) (?:rentals?|hire)|rental cars?)";
    // A place by its name. "in general", "in order" and "near me" name none. "the" comes before a place
    // ("the Louvre") and before a part of what is open ("the sidebar"): only a capital tells, or a word for a place.
    const string Place=@"(?:in|near|around|at|by|close to|next to|outside(?: of)?|within .{1,24} of) (?<the>the (?!(?-i:\p{Lu})|(?:city|cent(?:er|re)|airport|station|beach|river|coast|area|old town)\b))?(?:the )?"+
        @"(?!(?:general|case|front|between|advance|bulk|stock|total|mind|us|me|there|town|with|any|all|an?|"+Days+"|"+Months+@")\b)(?:\p{L}|\d+(?:st|nd|rd|th)\b)";
    static readonly Regex Somewhere=Rule(@"\A"+Asked+Before+"(?:"+Stay+"|"+Eat+"|"+See+@")\b(?: .{1,60})? "+Place);
    static readonly Regex PlainMeal=Rule(@"\A"+Asked+Before+Meal+"(?: .{1,60})? "+Place);
    static readonly Regex Nearby=Rule(@"\A"+Asked+Before+"(?:"+Stay+"|"+Eat+"|"+See+@")\b(?: .{1,60})? (?:near ?by|near me|near us|around me)\b");
    static readonly Regex Route=Rule(@"\A"+Asked+Before+@"(?:(?:flights?|plane tickets?|trains|train tickets?|bus tickets?|ferries)(?: .{1,80})? to|"+
        @"(?:fly|trains?|bus|ferry) from .{2,60} to) (?!(?:the|an?|use|get|see|be|do)\b)[\p{L}\d]");
    // Words for a place to go that are just as much words for a person's own things: "find a good spot in chapter 3".
    static readonly Regex Bare=Rule(@"\A"+Asked+Before+"(?:things to do|places?(?! to eat)|spots?|food|coffee(?! shops?)|bars?)\\b");
    // "in Slack", "from Friday": where and when a thing was kept, not where to go. A month, a time of day or a cabin is no such place.
    static readonly Regex Within=Rule(@"\bin (?!(?:the )?(?:"+Months+@"|spring|summer|autumn|fall|winter|morning|afternoon|evening|economy|business|first|\d)\b)");
    static readonly Regex FromDay=Rule(@"\bfrom (?:"+Days+"|today|last|this|next|(?:"+Months+@")\b(?! \d))\b");
    // As people type it into a search box: "hotel lisbon 12-15 feb". A day or a price must follow.
    static readonly Regex Loose=Rule(@"\A"+Asked+Before+"(?:"+Stay+"|"+Eat+@") [\p{L}]{3,}\b.*(?:\b(?:"+Days+"|"+Months+@"|tonight|tomorrow|weekend)\b|[$\u20AC\u00A3] ?\d)");
    // A rank and what is ranked: "compare the three cheapest standing desks", "best headphones under $200".
    const string Ranked="(?:the )?(?:"+Number+" )?"+Rank+" (?:"+Number+@" )?(?:rated )?(?!in\b|at\b|of\b)(?<thing>\p{L}.{2,})";
    static readonly Regex CompareRanked=Rule(@"\A(?:(?:please|can you|could you),? )*compare "+Ranked+@"\z");
    static readonly Regex FindRanked=Rule(@"\A"+Asked+Ranked+@"\z");
    // Ranked things people keep in their own files: these are not on the web.
    static readonly Regex TheirOwn=Rule(@"\A(?:[\w-]+ ){0,2}(?:answers?|candidates?|applicants?|bids?|quotes?|offers?|proposals?|submissions?|results?|options?|versions?|"+
        @"photos?|pictures?|images?|students?|numbers?|figures?|values?|items?|entries|sales|sellers?|products?|months?|quarters?|years?|weeks?|days?|teams?|scores?|"+
        @"essays?|ideas?|reps?|regions?|customers?|clients?|accounts?|deals?|leads?|projects?|regards|wishes|way|practices?|performing|selling|left|right|corner|bar)\b");
    static readonly Regex Limit=Rule(@"\b(?:under|below|less than|up to|for under|max(?:imum)?) (?:[$\u20AC\u00A3] ?\d|\d[\d,.]* ?(?:dollars|usd|euros?|eur|pounds|gbp)\b)");
    static readonly Regex Prices=Rule(@"\A(?:(?:please|can you|could you),? )*compare .{3,}\b(?:prices?|pricing|plans|reviews|specs)\b");
    static readonly Regex Online=Rule(@"\A(?:(?:please|can you|could you),? )*(?:search (?:the web|the internet|online|on the web) for|look online for) \S+ \S+");
    // The one thing more: a day, a number, a price, a quality.
    static readonly Regex Detail=Rule(@"\d|\b(?:today|tonight|tomorrow|week(?:end|day)?|"+Days+"|"+Months+@"|next|under|below|less than|open|"+Rank+"|"+Quality+@")\b");

    // apps: the names of the apps in the app list. A sentence that names one is about that app.
    public static WebSearchFit Match(string text,IEnumerable<string> apps){
        string s=Tidy(text);
        if(s.Length<10 || s.Length>200 || s.IndexOf(' ')<0 || NotASearch.IsMatch(s) || Personal.IsMatch(s))return WebSearchFit.No;
        if(apps!=null && apps.Any(a=>a!=null && a.Trim().Length>2 && Regex.IsMatch(s,@"(?<![\p{L}\d])"+Regex.Escape(a.Trim())+@"(?![\p{L}\d])",Options)))return WebSearchFit.No;
        if(Online.IsMatch(s))return WebSearchFit.Yes;
        if(Own(CompareRanked.Match(s)))return WebSearchFit.Maybe;
        int within=1;
        var found=Somewhere.Match(s);
        if(!found.Success){found=Route.Match(s);within=0;}
        if(found.Success){
            string lead=found.Groups["lead"].Value;
            bool more=Detail.IsMatch(s) || (lead!="" && !found.Groups["weak"].Success);
            bool unsure=found.Groups["the"].Success || lead.StartsWith("show",StringComparison.OrdinalIgnoreCase) || lead.StartsWith("compare",StringComparison.OrdinalIgnoreCase) ||
                Bare.IsMatch(s) || Within.Matches(s).Count>within || FromDay.IsMatch(s);
            return more && !unsure?WebSearchFit.Yes:WebSearchFit.Maybe;
        }
        var ranked=FindRanked.Match(s);
        if(Own(ranked))return Limit.IsMatch(s)?WebSearchFit.Yes:ranked.Groups["lead"].Success?WebSearchFit.Maybe:WebSearchFit.No;
        return Nearby.IsMatch(s) || PlainMeal.IsMatch(s) || Loose.IsMatch(s) || Prices.IsMatch(s)?WebSearchFit.Maybe:WebSearchFit.No;
    }
    static bool Own(Match ranked){return ranked.Success && !TheirOwn.IsMatch(ranked.Groups["thing"].Value);}
    static string Tidy(string text){
        return String.Join(" ",(text??"").Replace('\u2019','\'').Split((char[])null,StringSplitOptions.RemoveEmptyEntries)).TrimEnd('.','?','!',' ');
    }

    // ---- the search itself: numbers and words
    public const int MostSearches=5, PlanMinutes=5;
    // How long it can take: the plan, then rounds of searches at once, each up to its minutes.
    public static int MostMinutes(int searches,int atOnce,int minutes){
        int together=Math.Max(1,Math.Min(atOnce,searches));
        return PlanMinutes+(searches+together-1)/together*minutes;
    }
    // What the planner is asked. It plans from the sentence alone, so no page has a say in what the
    // searches do (DeskSheet.PlanTask). A search knows only its own task, so dates are written out there.
    public static string Goal(string sentence,DateTime today){
        return sentence.Trim()+"\n\nToday is "+today.ToString("dddd d MMMM yyyy",CultureInfo.InvariantCulture)+". Give at most "+MostSearches+" items. "+
            "The task must repeat every limit in the goal, such as place, price and number of people, and write each date with its day, month and year. "+
            "When the items cannot be known without looking, they are well-known shops, travel sites or review sites to look on. Give names, never web addresses. "+
            "The task is only to look: never to book, order, pay or sign in.";
    }
    // Added to every search's own task.
    public const string OnlyLook="\n\nOnly look. Do not book, reserve, order, pay, sign in or send anything.";
    public static string Agreement(int atOnce,int minutes,string about){
        return "First it plans up to "+MostSearches+" searches, in up to "+PlanMinutes+" minutes. Then it runs them without asking again, "+
            Math.Min(atOnce,MostSearches)+" at once and up to "+minutes+" minutes of work each. "+
            "A site may ask for a person. The search then waits for you or tries another way, and time it waits there is not counted. "+
            "It only looks: every search is told never to book, order, pay or sign in. The sites it opens see what it searches for. "+
            "In all it makes about "+(MostSearches+1)+" times the model requests of 1 search.\n\n"+Plain(about);
    }
    // The words about desks (Desks.cs, DeskDisclosure) for a person who never opened that window.
    public static string Plain(string words){
        words=Regex.Replace(words??"",@"\bdesks\b","searches");
        words=Regex.Replace(words,@"\bDesks\b","Searches");
        return Regex.Replace(words,@"\bdesk\b","search");
    }
    // ---- addresses in a plan
    // Nobody reads the plan before it runs, so it sends no search to an address the person did not type.
    static readonly Regex Address=Rule(@"\b[a-z][a-z0-9+.\-]*://\S*|\b(?:data|javascript|file|blob|view-source|about):\S+|\blocalhost\b\S*|"+
        @"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])\S*|\[[0-9a-f:]*:[0-9a-f:]*\]\S*|"+
        @"(?<![\p{L}\d.\-])(?:[\p{L}\d](?:[\p{L}\d\-]*[\p{L}\d])?\.)+(?:xn--[a-z0-9\-]+|\p{L}{2,24})(?![\p{L}\d])(?:[:/?#]\S*)?|"+
        // Written so that it does not look like one: "site [.] com", "site dot com", "site . com".
        @"\S+\s*[\[({]\s*(?:\.|dot)\s*[\])}]\s*\S+|\S+\s+dot\s+\p{L}{2,24}\b|\S+\s*\.\s*(?:com|net|org|info|biz|xyz)\b");
    static readonly Regex SiteName=Rule(@"\A(?<name>[\p{L}\d](?:[\p{L}\d\-]*[\p{L}\d])?)\.(?:com|net|org|io|co\.uk|co)\z");
    static string[] Addresses(string text){
        // One written form for every kind of full stop and letter width, without the characters nobody sees.
        text=Regex.Replace(Regex.Replace((text??"").Normalize(System.Text.NormalizationForm.FormKC),@"\p{Cf}",""),@"[\u3002\uFF0E\uFF61\u2024]",".");
        return Address.Matches(text).Cast<Match>().Select(m=>Regex.Replace(m.Value.ToLowerInvariant().TrimEnd('.',',',';',':','!','?',')','/'),@"\A(?:https?://)?(?:www\.)?","")).ToArray();
    }
    // The planned lines as they may be searched, or null when the plan holds an address the person's
    // sentence did not. A line that is only a site's name ("Booking.com") stays as a name ("Booking").
    public static string[] Safe(string sentence,string task,string[] columns,string[] lines){
        var typed=Addresses(sentence);
        Func<string,bool> clean=s=>Addresses(s).All(a=>typed.Contains(a));
        var kept=lines.Select(l=>clean(l)?l:SiteName.IsMatch(l.Trim())?SiteName.Match(l.Trim()).Groups["name"].Value:l).ToArray();
        return clean(task) && columns.All(clean) && kept.All(clean)?kept:null;
    }
    // The approved number is a ceiling: what the plan holds beyond it is named and left out.
    public static string LeftOut(string[] lines){
        var over=lines.Skip(MostSearches).ToArray();
        return over.Length==0?null:"The plan had "+lines.Length+" searches and you agreed to "+MostSearches+". Not searched: "+String.Join(", ",over)+".";
    }
}
