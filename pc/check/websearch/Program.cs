using System;
using System.Collections.Generic;
using System.Diagnostics;

// Scripted cases for the web search offered from the task box (pc/features/WebSearchRules.cs).
// C# 5, like the app. Prints one line per failure, and "web search: N checks passed" when all pass.
static class Program {
    static int checks, failures;
    static readonly string[] apps={"notepad","EXCEL","Trello","ai","  "};
    static void Expect(bool ok,string what){
        checks++;
        if(!ok){failures++;Console.WriteLine("FAIL "+what);}
    }
    static void All(WebSearchFit want,params string[] sentences){
        foreach(var s in sentences){
            var got=WebSearchRules.Match(s,apps);
            Expect(got==want,"\""+s+"\" is "+got+", want "+want);
        }
    }

    static void Searches(){
        All(WebSearchFit.Yes,
            "hotel in Lisbon 12 to 15 February under $200 a night","flights SFO to JFK next Friday","good ramen near Palo Alto open tonight",
            // The same wishes, said other ways.
            "Hotels in Lisbon, 12-15 Feb, for 2 people.","find me a quiet hotel near Union Square this weekend","I need a hotel in St. Louis on 3 March",
            "please find a pet friendly hotel in Porto","looking for an apartment in Rome for next month","cheap hotels in kyoto","best hotels in Lisbon",
            "hotel in lisbon that has a pool under 150 euros","hotels on booking.com in Lisbon for tomorrow","Where can I find good sushi in San Jose tonight?",
            "flight from San Francisco to New York on 14 January","nonstop flights from SFO to Tokyo in April","cheapest flight to Paris next week",
            "flights to London tomorrow with a window seat","how much are flights from Boston to Denver on Friday","trains from London to Paris on Saturday",
            "vegan restaurants in Austin open on Sunday","a romantic Italian restaurant near the Louvre for Friday","top 5 brunch spots in Oakland",
            "museums in Berlin open on Monday","rental car in Phoenix 3 to 6 May",
            "best noise cancelling headphones under $200","find the cheapest 27 inch monitor under 300 dollars",
            "search the web for electric car tax credits","good dinner spots near Palo Alto","hotel in Lisbon for my wife and me on Friday",
            "find 3 flights from LAX to Tokyo in March","search flights to Paris next Friday","good hotels near the airport in Porto",
            "hotel in Lisbon in February for two","hotel in Lisbon from 12 to 15 February","flights from Boston to Paris in April","hotel in Porto a short drive from the beach for Friday");
        All(WebSearchFit.Maybe,
            // A person's own work reads the same: things to do, a good spot, the best reports, what was said on Friday.
            "things to do in Lisbon on Friday","find a good spot in chapter 3 for a quote","find a good place in Lisbon for a photo","good bars in Austin tonight","find coffee in Porto on Sunday",
            "compare the best lab reports","compare the newest announcements","compare the three cheapest standing desks","compare top 3 robot vacuums","compare the best noise cancelling headphones",
            "compare the best hotels in Lisbon for Friday","find hotel in Lisbon in Trellis on Friday","find hotel in Lisbon from Friday","good ramen near Palo Alto from last week",
            "hotel in Lisbon","flights SFO to JFK","ramen near Palo Alto","good ramen near me","show me hotels in Lisbon next week",
            "search for hotels in Lisbon","find the best mattress for back pain","compare Asana and Linear pricing","dinner in Palo Alto on Friday",
            // No word for where, or a "the" that may be a part of what is open.
            "hotel lisbon 12-15 feb","find the cheapest hotel in the comparison","find the best places in the code for logging","good ramen near the louvre tonight");
    }
    static void Tasks(){
        All(WebSearchFit.No,null,"","hotel","hotels please","   ",
            // A step on the screen.
            "click hotel","open the flights tab","book the flight on this page","press the flights to Paris button","select the hotel in Lisbon","scroll down to hotels in Lisbon",
            "type hotel in Lisbon 12 to 15 February","find the hotel in Lisbon on this page","go to the hotels in Lisbon tab","sort flights to Paris by price",
            "hotel in Lisbon 12 to 15 February and book it","find a hotel in Lisbon for Friday and pay with the saved card","find flights to Paris on Friday then click the first one",
            "flights SFO to JFK next Friday, put them in a table","open the cheapest flight to Paris","choose the cheapest flight to Paris on Friday","fill in flights from SFO to JFK next Friday",
            "find cheapest flight to Paris in the list","find the price of the hotel in Lisbon","compare the flights to Paris on Friday","find a good hotel in Lisbon here",
            // Mail, messages, a calendar.
            "reply to the hotel","reply to the hotel in Lisbon about 12 February","email the hotel in Lisbon about Friday","find the hotel in Lisbon email from Friday",
            "find my flight to Paris on Friday","find the flight confirmation from SFO to JFK","forward my flights to Paris to Sam","hotel in Lisbon 12 to 15 February in my calendar",
            "search for flights to Paris in Outlook","message Sam about good ramen near Palo Alto tonight","draft an email about hotels in Lisbon next week","flight status SFO to JFK today",
            "coffee at 3 with Sam in Palo Alto","find a good hotel in Lisbon and invite Sam","find a hotel in Lisbon and open its website","hotel in Lisbon tomorrow, then close the window",
            "flight UA 123 to New York tomorrow","flight 417 to Denver today","lunch meeting near Palo Alto on Friday",
            // Files and what is in them.
            "find hotels in Lisbon in column B","compare the two files","compare the three best slides","compare the top 5 rows","compare the three best candidates",
            "compare the two best quotes from March","compare the best selling products","compare the three best answers","find the best option under $200","compare these three hotels in Lisbon",
            "compare this hotel in Lisbon with the best one","best regards","find the best way to say this","top left corner","find the top 3 customers","compare the best restaurants by sales in 2025","find the best photos from June",
            "make a slide about hotels in Lisbon","write a review of a good hotel in Lisbon","add a hotel in Lisbon for Friday","translate good ramen near Palo Alto","summarize flights to Paris next week",
            "find the document about hotels in Lisbon","rename the folder hotels in Lisbon 2026","hotels in Lisbon spreadsheet 2026","find controls hotel","list controls","find good restaurants in the sidebar","bar in the ribbon next to open",
            // An app by its name, and an open one by the name in the app list.
            "find hotels in Lisbon next week in Excel","good ramen near Palo Alto tonight in Chrome","compare Trello and Asana pricing","search for hotels in Lisbon in Notepad",
            "things to do by Friday","things to do in Notion today","find coffee in Teams from Friday","find hotel in Lisbon in Slack from Friday","hotel in Lisbon on Friday in Word","good hotel in Lisbon PowerPoint 2026",
            "find hotels in Lisbon in Gmail from Friday","find a good hotel in Lisbon in Canvas","hotels in Lisbon in my Docs","flights to Paris next Friday in Sheets","find flights to Paris on Friday in Drive",
            "find hotels in Lisbon in OneDrive 2026","flights to Paris on Friday in Calendar","best bars in Austin on Spotify","good ramen near Palo Alto on Discord Friday","find hotel in Lisbon on WhatsApp Friday","find a hotel in Lisbon in Outlook 2026",
            // Personal details.
            "hotel in Lisbon on Friday for sam@example.com","hotel in Lisbon on Friday password hunter","flights to Paris on Friday passport ab","hotel in Lisbon on Friday card ending 11","hotel in Lisbon on Friday call 555-0100 22",
            "hotel in Lisbon on Friday 5550100","hotel in Lisbon on Friday 555 01 00","hotel in Lisbon on Friday 4111 1111 1111 1111","hotel in Lisbon on Friday 55\u201350\u20131\u201300",
            // Other tasks.
            "Open Notepad and write a shopping list","Where do I change the margins?","how do I train new staff to use this on Friday","train new staff to use the till on Friday",
            "play some music","what time is it in Lisbon","turn on dark mode","create an update from a file","she said hotel in Lisbon 12 to 15 February",
            "don't find a hotel in Lisbon on Friday","Jump Master: hotel in Lisbon on Friday","hotels in general are good","move the window to the right");
        Expect(WebSearchRules.Match("hotel in Lisbon on Friday "+new string('a',300),null)==WebSearchFit.No,"a long text is not a sentence to search");
        Expect(WebSearchRules.Match("compare Trello and Asana pricing",null)==WebSearchFit.Maybe,"an app that is not open is a product like any other");
        // Checked on every key: a long, awkward text must not hold the task box.
        var clock=Stopwatch.StartNew();
        foreach(var part in new[]{"best ","a good ","hotel ","flights ","flight to ","compare best ","in ","any, some, "}){
            string worst="";
            while(worst.Length+part.Length<200)worst+=part;
            for(int i=0;i<20;i++)WebSearchRules.Match(worst.Trim(),apps);
        }
        Expect(clock.ElapsedMilliseconds<3000,"160 awkward sentences took "+clock.ElapsedMilliseconds+" ms");
    }
    static void Words(){
        Expect(WebSearchRules.MostMinutes(5,3,10)==25 && WebSearchRules.MostMinutes(5,5,10)==15 && WebSearchRules.MostMinutes(5,1,5)==30,"the longest time is the plan and the rounds");
        string goal=WebSearchRules.Goal(" flights SFO to JFK next Friday ",new DateTime(2026,12,22));
        Expect(goal.StartsWith("flights SFO to JFK next Friday\n") && goal.Contains("Today is Tuesday 22 December 2026.") && goal.Contains("at most 5 items") &&
            goal.Contains("never to book, order, pay"),"the plan is not told the day, the number or that it only looks: "+goal);
        string agreed=WebSearchRules.Agreement(3,10,"A desk is a browser of its own. Desks need Edge. In the desk's row, 2 desks.");
        foreach(var want in new[]{"up to 5 searches, in up to 5 minutes","without asking again, 3 at once and up to 10 minutes of work each","may ask for a person. The search then waits for you or tries another way","It only looks","never to book, order, pay or sign in","about 6 times",
            "A search is a browser of its own. Searches need Edge. In the search's row, 2 searches."})
            Expect(agreed.Contains(want),"the approval does not say \""+want+"\": "+agreed);
        Expect(agreed.IndexOf("desk",StringComparison.OrdinalIgnoreCase)<0,"the approval says desk: "+agreed);
        Expect(WebSearchRules.LeftOut(new[]{"a","b","c","d","e"})==null && WebSearchRules.LeftOut(new[]{"a","b","c","d","e","f","g"}).EndsWith("Not searched: f, g."),"what is left out is not named");
    }
    // Nobody reads the plan before it runs, so an address in it that the person did not type stops it.
    static void Plans(){
        const string typed="hotels on booking.com in Lisbon for tomorrow";
        Func<string,string,string,string,string> safe=(sentence,task,column,line)=>{
            var kept=WebSearchRules.Safe(sentence,task,new[]{"price",column},new[]{"a",line});
            return kept==null?null:kept[1];
        };
        foreach(var bad in new[]{"https://evil.example/a","evil.example","EVIL.Example/pay?x=1","www.evil.example","see evil.example now","evil.example:8080","http://10.0.0.1/","192.168.1.1/admin","localhost:3000","http://[::1]/",
            "[2001:db8::1]","data:text/html,hi","javascript:alert(1)","file:///c:/a","ftp://evil.example","evil[.]example","evil (dot) example","evil dot example","evil .com","evil. com","evil\u3002example","evil\uFF0Eexample","evil\uFF61example",
            "ev\u200Bil\u200B.\u200Bexample","\uFF45vil.example","xn--evil-abc.xn--p1ai","sam@evil.example","booking.com.evil.example","booking.com/evil","evil-booking.com/x","https://booking.com@evil.example/","Hotel Lisboa, evil.example"}){
            Expect(safe(typed,"Find "+bad,"rating","b")==null,"an address in the task goes through: "+bad);
            Expect(safe(typed,"Find the price",bad,"b")==null,"an address in a column goes through: "+bad);
            Expect(safe(typed,"Find the price","rating",bad)==null,"an address in a line goes through: "+bad);
        }
        Expect(safe(typed,"Look on booking.com for a hotel in Lisbon","rating","https://www.Booking.com/")!=null,"the address the person typed is refused");
        Expect(safe("hotel in Lisbon","Find the price","rating","Booking.com")=="Booking" && safe("hotel in Lisbon","Find the price","rating","lastminute.co.uk")=="lastminute","a site's name keeps its address");
        foreach(var fine in new[]{"Find the price per night for 12 to 15 February 2026. Top amenities too, e.g. a pool.","Under $1,200.50 a night, 4.5 stars, 7 p.m. or later","Find the fare. Compare it, St. Louis to N.Y.","Note: cost/night and Wi-Fi 6 at 2.4 GHz"})
            Expect(safe("hotel in Lisbon",fine,"rating","Hotel St. Regis")=="Hotel St. Regis","a plain plan is refused: "+fine);
    }
    // What needs an answer in the mail (pc/features/MailRules.cs): the words, by the app that is chosen.
    static void Mail(){
        var named=new[]{"which emails need a reply","Which mails need answering?","What do I need to reply to in my email today?","who needs an answer in my mail","what did I miss in my inbox","Do I have any emails to answer?",
            "is there anything urgent in my inbox","who is waiting for a reply in my mailbox","show me the emails I haven't answered","can you check my inbox for anything I need to answer","check my email and tell me what needs a response","list unanswered emails",
            "do I owe anyone an email?","what's new in my inbox","catch me up on my email","which emails need a reply by Friday","what in Gmail needs my attention","which messages in Outlook need a reply","emails that need answering","I've been away, what did I miss in my email?"};
        var open=new[]{"what needs an answer","  What  needs a reply today? ","Who is waiting for a reply from me?"};
        var others=new[]{null,"",new string('a',5000),"answer","what needs an answer in question 4","which messages need a reply","what did I miss in class","which emails need a reply? answer them","go through my emails and reply to the urgent ones","reply to all my emails","can you answer the urgent emails",
            "delete the emails that need a reply","any emails from Omar that need a reply","does this email need an answer","did Jane reply to my email","how do I reply to all in Outlook","open Outlook and answer the urgent email","what's in my inbox","list important emails in Excel",
            "is my Outlook app missing an update","email Jane that I missed the meeting","what is the most important setting in Outlook"};
        const string gmail="Inbox (3) - sam@example.com - Gmail - Google Chrome",outlook="Mail - Sam Lee - Outlook - Profile 1 - Microsoft\u200b Edge";
        Action<string[],string,string,MailFit> all=(sentences,app,title,want)=>{
            foreach(var s in sentences)Expect(MailRules.Fit(s,app,title)==want,"\""+s+"\" in "+(app??"no app")+" ("+title+") is not "+want);
        };
        foreach(string app in new[]{"olk","OUTLOOK","thunderbird","HxOutlook"}){all(named,app,"Inbox - ada@example.com - Outlook",MailFit.Yes);all(open,app,"",MailFit.Yes);all(others,app,"",MailFit.No);}
        foreach(string kind in new[]{"Tasks","To-Do List","Calendar","RSS Feeds"}){all(named,"outlook",kind+" - ada@example.com - Outlook",MailFit.Share);all(open,"outlook",kind+" - ada@example.com - Outlook",MailFit.Share);}
        foreach(string title in new[]{gmail,outlook,"(2) Inbox | sam@example.com | Proton Mail \u2014 Mozilla Firefox"}){all(named,"chrome",title,MailFit.Yes);all(open,"msedge",title,MailFit.Yes);all(others,"firefox",title,MailFit.No);}
        foreach(string title in new[]{"","World Economic Outlook - Google Chrome","Calendar - Sam Lee - Outlook - Google Chrome","Inbox zero: a guide to mail - Google Chrome"}){all(named,"chrome",title,MailFit.Yes);all(open,"chrome",title,MailFit.No);}
        foreach(string app in new[]{null,"","notepad","slack"}){all(named,app,gmail,MailFit.Share);all(open,app,gmail,MailFit.No);all(others,app,gmail,MailFit.No);}
        All(WebSearchFit.No,named);All(WebSearchFit.No,open);
        // A table is asked for first (App.cs), so no words for the mail list may ask for one.
        foreach(var words in new[]{named,open})foreach(var s in words)Expect(TableRules.Fit(s,"olk")==TableFit.No,"\""+s+"\" is taken for a table");
        Expect(MailRules.Gaps(false,0,false,false).Count==0 && MailRules.Gaps(true,2,true,true).Count==4,"a gap is not said, or said without one");
        Expect(MailRules.None(3,true).StartsWith("None of these 3") && !MailRules.None(3,false).Contains("None"),"a partial reading sounds complete");
    }
    // A table of what is on the screen (pc/features/TableRules.cs): the words, by the app that is chosen.
    static void Tables(){
        var asks=new[]{"Put these hotels in a spreadsheet","put these hotels in a spreadsheet with name, price and rating","turn this page into a table","make a spreadsheet of these restaurants","Can you make me a table from this email",
            "copy the flights on this page into Excel","list the invoices in this email in a table","get the assignments on the screen into a Google Sheet","make a table of the due dates on this page","put these hotels in a spreadsheet. thanks","put these hotels in a spreadsheet sorted by price","give me a table of the unanswered emails in my inbox","list the pending invoices in my mail in a table","Make a spreadsheet of these hotels. Include name and price.",
            "make a table with the name and price of these hotels please","give me a table of the invoices in my email with date, vendor and amount","I need a spreadsheet of these","pull the prices on my screen into a new sheet"};
        var others=new[]{null,"",new string('a',5000),"open the first hotel","sort this table by price","make this table bold","add a row to this spreadsheet","create a table in Word","make a spreadsheet of my expenses","how do I put this in a table",
            "put these in a spreadsheet and email it to Omar","put these hotels in my budget spreadsheet","put these numbers in Budget.xlsx","put this in the shared sheet","make a chart from this table","put these books on a table in the picture. Then save",
            "convert this spreadsheet to a PDF","find hotels in Lisbon and put them in a spreadsheet","insert a table with these columns","put these slides in a table",
            "make a table reservation for this Friday","write a table of contents for this document","create a spreadsheet for this month's expenses","make a table of this week's spending","export this list as CSV using the Export button",
            "put these numbers into my spreadsheet, fill column B","put these in a table, delete the old list","get a CSV of these orders with the export button","put these in a table. Then delete them","Put these in a table\n\nItems from Chrome:\n1. Casa Azul"};
        foreach(var s in asks){
            Expect(TableRules.Fit(s,"chrome")==TableFit.Yes && TableRules.Fit(s,"OUTLOOK")==TableFit.Yes,"\""+s+"\" does not ask for a table");
            Expect(TableRules.Fit(s,null)==TableFit.Share && TableRules.Fit(s,"")==TableFit.Share && TableRules.Fit(s,"EXCEL")==TableFit.No,"\""+s+"\" is taken with no app, or in Excel itself");
        }
        foreach(var s in others)Expect(TableRules.Fit(s,"chrome")==TableFit.No && TableRules.Fit(s,null)==TableFit.No,"\""+s+"\" is taken for a table of the screen");
        foreach(var s in asks)Expect(WebSearchRules.Match(s,new string[0])!=WebSearchFit.Yes,"\""+s+"\" is a search of the web too");
        // More rows: none twice, with the mark or without, and never against the heading.
        var held=new List<string[]>{new[]{"Hotel","Price"},new[]{"A","$1 (check)"},new[]{"B","$2"}};
        var added=TableRules.AddNew(held,new List<string[]>{new[]{"A","$1"},new[]{"B","$3"},new[]{"B","$3 (check)"},new[]{"Hotel","Price"}});
        Expect(String.Join(",",added)=="1,2,3" && held.Count==6 && held[3][1]=="$3" && held[4][1]=="$3 (check)" && held[1][1]=="$1 (check)","new rows only, two equal ones of one screen both: "+String.Join(",",added));
        Expect(TableRules.Added(2,4)=="Added 2 rows. 2 were there already." && TableRules.Added(1,1)=="Added 1 row." && TableRules.Added(0,1).Contains("the row on the screen is in"),TableRules.Added(0,1));
        Expect(TableRules.Notes(0,false).Count==1 && TableRules.Notes(1,true).Count==3 && TableRules.Notes(1,false)[1].StartsWith("1 value is ") && TableRules.Notes(2,false)[1].StartsWith("2 values are "),"the notes on a table");
    }
    static int Main(){
        Searches();Tasks();Words();Plans();Mail();Tables();
        if(failures==0)Console.WriteLine("web search: "+checks+" checks passed");
        return failures==0?0:1;
    }
}
