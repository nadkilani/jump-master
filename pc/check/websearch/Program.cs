using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;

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
    // ---- "sort my Downloads into folders" (TidyRules.cs)
    static void Tidy(){
        foreach(var row in new[]{
            "Sort my Downloads into folders|Downloads||Type","organize my downloads folder|Downloads||Type","Please tidy up my desktop.|Desktop||Type","clean up my Desktop|Desktop||Type",
            "sort my downloads by file type|Downloads||Type","organise everything on my desktop into folders|Desktop||Type","sort the PDFs in my Downloads folder into folders|Downloads|PDFs|Type",
            "sort my photos by year|Pictures|Pictures|Year","Organize my pictures by month into folders|Pictures|Pictures|Month","sort my photos into folders|Pictures|Pictures|Year","sort my pictures folder|Pictures||Year",
            "sort my screenshots into folders|Screenshots|Screenshots|Month","sort my videos by year|Videos|Videos|Year","tidy my documents folder by kind|Documents||Type","sort my documents into folders|Documents||Type",
            "sort my downloads into folders by date|Downloads||Month"}){
            var want=row.Split('|');var got=TidyRules.Match(want[0]);
            Expect(got!=null && got.Place==want[1] && got.Kind==want[2] && got.By.ToString()==want[3],"\""+want[0]+"\" is "+(got==null?"nothing":got.Place+" "+got.Kind+" "+got.By));
        }
        foreach(var s in new[]{"sort my files","sort my photos","sort downloads by type","group my downloads by type","sort the desktop by type","sort the photos by year","group photos by month","sort the files in Downloads by type","sort my PDFs into folders","sort my downloads by date","sort by price","sort the table by year","sort my inbox into folders","clean up this document","organize my notes",
            "sort my downloads and delete the old ones","open the Downloads folder","delete my downloads","organize my documents","sort my Downloads into folders, then email them to Sam","group the rows by month",""})
            Expect(TidyRules.Match(s)==null,"taken as sorting files: \""+s+"\"");
        var now=new DateTime(2026,12,23,12,0,0);
        foreach(var row in new[]{"IMG_20240512_101500.jpg|2024-05-12","Screenshot 2023-01-31 at 9.png|2023-01-31","PXL_20240229101500123.jpg|","20240512101500.mp4|2024-05-12","Invoice 20271301.pdf|","20230230.jpg|","IMG_20270512.jpg|","1202405129.jpg|","2024-05_12.jpg|","photo.jpg|"}){
            var day=TidyRules.DateIn(row.Split('|')[0],now);
            Expect((day==null?"":day.Value.ToString("yyyy-MM-dd"))==row.Split('|')[1],"the date in "+row+" is "+day);
        }

        string root=Path.Combine(Path.GetTempPath(),"jm-tidy-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(root,"PDFs"));
        try{
            Func<string,string> at=n=>Path.Combine(root,n);
            foreach(var n in new[]{"a.pdf","b.PDF","c.docx","gone.docx","grown.docx","taken.docx","photo.jpg","IMG_20240512.jpg","notes.xyz","half.zip.crdownload","~$c.docx",".hidden","app.lnk"})File.WriteAllText(at(n),"me: "+n);
            File.WriteAllText(at("PDFs/a.pdf"),"the other one");
            File.SetLastWriteTime(at("photo.jpg"),new DateTime(2019,3,4));
            var plan=TidyRules.Plan(TidyRules.Match("sort my downloads into folders"),root,now,p=>null);
            Expect(plan.Files.Count==8 && plan.Left==4 && Directory.GetFiles(root).Length==13,"the plan has "+plan.Files.Count+" files and leaves "+plan.Left);
            Expect(plan.Files.Single(f=>f.Name=="a.pdf").As=="a (2).pdf" && plan.Files.Single(f=>f.Name=="b.PDF").Folder=="PDFs","a name that is taken there");
            File.Delete(at("gone.docx"));File.AppendAllText(at("grown.docx"),"more");
            Directory.CreateDirectory(at("Word and text"));File.WriteAllText(at("Word and text/taken.docx"),"newer");
            TidyRules.Move(plan,new[]{"PDFs","Word and text"});
            Expect(File.ReadAllText(at("PDFs/a.pdf"))=="the other one" && File.ReadAllText(at("PDFs/a (2).pdf"))=="me: a.pdf" && File.Exists(at("PDFs/b.PDF")) && File.Exists(at("Word and text/c.docx")),"what was chosen did not move, or over another file");
            Expect(File.Exists(at("grown.docx")) && File.ReadAllText(at("Word and text/taken.docx"))=="newer" && File.Exists(at("taken.docx")) && File.Exists(at("photo.jpg")) && !Directory.Exists(at("Pictures")),"something moved that should stay");
            string said=TidyRules.Done(plan,3,false);
            Expect(said.StartsWith("Moved 3 files. gone.docx is not there any more. grown.docx has changed since. taken.docx "),said);
            File.WriteAllText(at("b.PDF"),"new here");
            TidyRules.Undo(plan);
            Expect(!TidyRules.Done(plan,2,true).Contains("docx"),"undo speaks of files that never moved: "+TidyRules.Done(plan,2,true));
            Expect(File.ReadAllText(at("a.pdf"))=="me: a.pdf" && File.Exists(at("c.docx")) && File.ReadAllText(at("b.PDF"))=="new here" && File.ReadAllText(at("PDFs/b.PDF"))=="me: b.PDF","undo lost a file or wrote over one");
            Expect(Directory.Exists(at("PDFs")) && File.ReadAllText(at("PDFs/a.pdf"))=="the other one","undo took a folder it had not made");

            // Files that belong together, and types that are not known, stay in every order.
            string kit=at("kit");Directory.CreateDirectory(kit);
            Func<string,string[],string> goes=(words,names)=>{
                foreach(var old in Directory.GetFiles(kit))File.Delete(old);
                foreach(var n in names)File.WriteAllText(Path.Combine(kit,n),n);
                var p=TidyRules.Plan(TidyRules.Match(words),kit,now,x=>null);
                Expect(p.Files.Count+p.Left==names.Length,"files are missing from the count: "+words);
                return String.Join(",",p.Files.Select(f=>f.Name));
            };
            foreach(var words in new[]{"sort my downloads into folders","sort my downloads by year","sort my downloads into folders by date"}){
                string got=goes(words,new[]{"app.exe","app.dll","setup.exe","arch.zip","arch.z01","IMG_1.HEIC","IMG_1.AAE","p.jpg","p.jpg.xmp","v1.2 plan.pdf","v1.3 plan.docx","clip.mp4","clip.srt","CMakeLists.txt","server.key","data.json","ok.pdf"});
                Expect(got=="ok.pdf,v1.2 plan.pdf,v1.3 plan.docx",words+" takes apart what belongs together: "+got);
                got=goes(words,new[]{"paper.tex","fig1.png","notes.docx"});
                Expect(got=="notes.docx",words+" takes the pictures of a paper: "+got);
            }
            Expect(goes("sort my downloads by year",new[]{"a.pdf","a.docx"})=="a.docx,a.pdf" && goes("sort my downloads into folders",new[]{"a.pdf","a.docx","b.exe"})=="b.exe","one name, two types");
            var linked=TidyRules.Linked;
            foreach(var old in Directory.GetFiles(kit))File.Delete(old);
            File.WriteAllText(Path.Combine(kit,"a.pdf"),"a");
            var later=TidyRules.Plan(TidyRules.Match("sort my downloads into folders"),kit,now,x=>null);
            Directory.CreateDirectory(Path.Combine(kit,"PDFs"));
            try{
                TidyRules.Linked=x=>x.EndsWith("PDFs");
                Expect(TidyRules.Plan(TidyRules.Match("sort my downloads into folders"),kit,now,x=>null).Files.Count==0,"a folder that is a link is a target");
                TidyRules.Move(later,new[]{"PDFs"});
                Expect(File.Exists(Path.Combine(kit,"a.pdf")) && TidyRules.Done(later,0,false).Contains("leads somewhere else"),"a file went through a link");
            }finally{TidyRules.Linked=linked;}
            Directory.Delete(kit,true);

            var years=TidyRules.Plan(TidyRules.Match("sort my photos by year"),root,now,p=>p.EndsWith("photo.jpg")?new DateTime(2018,7,1):(DateTime?)null);
            Expect(String.Join(",",years.Files.Select(f=>f.Name+">"+f.Folder))=="IMG_20240512.jpg>2024,photo.jpg>2018","photos by year: "+String.Join(",",years.Files.Select(f=>f.Name+">"+f.Folder)));
            TidyRules.Move(years,new[]{"2018","2024"});
            Expect(File.Exists(at("2024/IMG_20240512.jpg")) && File.Exists(at("2018/photo.jpg")),"photos did not move");
            TidyRules.Undo(years);
            Expect(File.Exists(at("photo.jpg")) && !Directory.Exists(at("2018")) && !Directory.Exists(at("2024")),"undo left empty folders");
            Expect(!TidyRules.Project(root),"a plain folder is taken for a project");
            File.WriteAllText(at("package.json"),"{}");
            Expect(TidyRules.Project(root),"a project is not seen");
        }finally{Directory.Delete(root,true);}
    }
    // ---- "rename the scans in my Downloads by what they are" (NameRules.cs)
    static void Names(){
        foreach(var row in new[]{
            "Rename the PDFs in my Downloads by what they are|Downloads|PDFs","rename the files in downloads|Downloads|","Name the scans on my desktop based on what's in them.|Desktop|","rename my screenshots by what they show|Screenshots|Screenshots",
            "give my screenshots better names|Screenshots|Screenshots","can you give the files in my Downloads folder proper names?|Downloads|","rename my photos by content|Pictures|Pictures","rename all of the images in my documents folder please|Documents|Pictures","rename my scans by what they are|Downloads|",
            "rename my pdfs by what is in them|Downloads|PDFs","rename my downloads by what they are|Downloads|","could you please rename the files in my downloads|Downloads|"}){
            var want=row.Split('|');var got=NameRules.Match(want[0]);
            Expect(got!=null && got.Place==want[1] && got.Kind==want[2],"\""+want[0]+"\" is "+(got==null?"nothing":got.Place+" "+got.Kind));
            Expect(TidyRules.Match(want[0])==null,"\""+want[0]+"\" sorts files too");
        }
        foreach(var s in new[]{"rename my Downloads folder","rename the file","rename the files","rename my screenshots","rename the photos","rename these photos by content","rename the scans by what they are","give the pictures clear names","rename my downloads","rename the PDFs in my Downloads to Invoice 1, 2 and 3","rename the scans in Downloads and email them","rename this sheet","give my dog a better name","rename column A by content",""})
            Expect(NameRules.Match(s)==null,"taken as naming files: \""+s+"\"");
        foreach(var s in new[]{"scan_0001.pdf","IMG_20240512_101500.jpg","Screenshot 2024-05-12 at 10.11.12.png","3f2504e0-4f89-11d3-9a0c-0305e82c3301.pdf","document (3).pdf","PXL_20240229.jpg","Untitled.pdf","20240301093015.pdf","Adobe Scan 3, 2024.pdf"})
            Expect(NameRules.Vague(s),s+" says something");
        foreach(var s in new[]{"Lease agreement.pdf","Resume 2024.pdf","invoice_8391.pdf","Rechnung März.pdf","请款单.pdf","CV.pdf","ID.pdf","合同.pdf","W-2 2025.pdf","Cafe.pdf","Dad.jpg"})Expect(!NameRules.Vague(s),s+" says nothing");

        var now=new DateTime(2026,12,23);
        foreach(var row in new[]{
            "2026-03-14|PG&E|Electricity bill|scan_0001.PDF|2026-03-14 PG&E Electricity bill.PDF","||Dog on a beach|IMG_20240512_101500.jpg|2024-05-12 Dog on a beach.jpg","2026-03||Statement|a.pdf|2026-03 Statement.pdf",
            "yesterday|City of X|City of X parking fine|a.pdf|City of X parking fine.pdf","2026-13-41|A|B|a.pdf|A B.pdf","9999-01-01||Letter|a.pdf|Letter.pdf","|Bank|Statement account 1234 5678 9012|a.pdf|Bank Statement account.pdf",
            "||..\\..\\Windows/evil: name?*|a.pdf|Windows-evil- name.pdf","||con|a.pdf|File con.pdf","||report\u202efdp.exe|a.pdf|report fdp.exe.pdf","||   |a.pdf|","|Bank||a.pdf|","||.hidden|a.pdf|hidden.pdf",
            "||SSN 123-45-6789 card|a.pdf|SSN card.pdf","||SSN 123\u201345\u20116789 card|a.pdf|SSN card.pdf","||Card 4111_1111_1111_1111|a.pdf|Card.pdf","||Dog \ud83d and \ud83d\udc36 ball|a.pdf|Dog and ball.pdf"}){
            var p=row.Split('|');
            string got=NameRules.Name(p[0],p[1],p[2],p[3],now)??"";
            Expect(got==p[4],"\""+row+"\" is named \""+got+"\"");
        }
        Expect(NameRules.Name("",new string('a',500),String.Join(" ",Enumerable.Repeat("word",90)),"a.pdf",now).Length<=110,"a name is too long");

        string root=Path.Combine(Path.GetTempPath(),"jm-names-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try{
            Func<string,string> at=n=>Path.Combine(root,n);
            foreach(var n in new[]{"scan1.pdf","scan2.pdf","scan3.pdf","Lease.pdf","IMG_1.heic","IMG_1.aae","pic.png","notes.txt","Bill.pdf","Document (3).docx","old.doc"})File.WriteAllText(at(n),"me: "+n);
            File.WriteAllText(at("empty.pdf"),"");
            var plan=NameRules.Find(NameRules.Match("rename the files in my downloads"),root);
            Expect(String.Join(",",plan.Files.Select(f=>f.Name).OrderBy(n=>n,StringComparer.Ordinal))=="Bill.pdf,Document (3).docx,Lease.pdf,pic.png,scan1.pdf,scan2.pdf,scan3.pdf" && plan.Left==2,"the files to read: "+String.Join(",",plan.Files.Select(f=>f.Name))+" and "+plan.Left);
            Expect(NameRules.Find(new TidyAsk{Kind="PDFs",Place="Downloads"},root).Files.Count==5,"only the PDFs");
            var want=new Dictionary<TidyFile,string>();
            foreach(var f in plan.Files.Where(f=>f.Name.StartsWith("scan")))want[f]="Bill.pdf";
            NameRules.Give(plan,want);
            File.AppendAllText(at("scan3.pdf"),"more");
            TidyRules.Move(plan,new[]{""});
            string all=String.Join(",",Directory.GetFiles(root).Select(Path.GetFileName).OrderBy(n=>n,StringComparer.Ordinal));
            Expect(plan.Files.Count(f=>f.Moved!=null)==2 && all.EndsWith("Bill.pdf,Document (3).docx,IMG_1.aae,IMG_1.heic,Lease.pdf,empty.pdf,notes.txt,old.doc,pic.png,scan3.pdf") && File.ReadAllText(at("Bill.pdf"))=="me: Bill.pdf","after renaming: "+all);
            Expect(NameRules.Done(plan,2,false)=="Renamed 2 files. scan3.pdf has changed since.",NameRules.Done(plan,2,false));
            TidyRules.Undo(plan);
            Expect(File.ReadAllText(at("scan1.pdf"))=="me: scan1.pdf" && File.ReadAllText(at("scan2.pdf"))=="me: scan2.pdf" && NameRules.Done(plan,2,true)=="2 files have their old names again.","undo of the names: "+NameRules.Done(plan,2,true));
            // More than one go: what was renamed does not come first again.
            string many=Path.Combine(root,"many");Directory.CreateDirectory(many);
            for(int i=0;i<60;i++)File.WriteAllText(Path.Combine(many,"scan_"+i.ToString("00")+".pdf"),"x");
            var first=NameRules.Find(new TidyAsk{Kind="",Place="Downloads"},many);
            NameRules.Give(first,first.Files.ToDictionary(f=>f,f=>"Gas bill.pdf"));TidyRules.Move(first,new[]{""});
            var second=NameRules.Find(new TidyAsk{Kind="",Place="Downloads"},many);
            Expect(first.More && first.Files.Count==40 && second.Files.Count(f=>f.Name.StartsWith("scan_"))==20 && second.Files.Take(20).All(f=>f.Name.StartsWith("scan_")),"the second go starts with the files that were left");
            File.WriteAllText(at("paper.tex"),"x");
            plan=NameRules.Find(NameRules.Match("rename the files in my downloads"),root);
            Expect(plan.Used=="paper.tex" && !plan.Files.Any(f=>f.Name=="pic.png"),"a picture a paper uses is renamed");
        }finally{Directory.Delete(root,true);}
    }
    // ---- "make a spreadsheet from the receipts in my Downloads" (ReceiptRules.cs)
    static void Receipts(){
        foreach(var row in new[]{"Make a spreadsheet from the receipts in my Downloads|Downloads","make an expense report from my receipts|Downloads","put my receipts in a spreadsheet|Downloads","can you please turn the invoices and receipts on my desktop into an Excel file?|Desktop",
            "Do my expenses from the receipts in my Pictures folder.|Pictures","add up my taxi receipts|Downloads","put all of the bills in Documents into a table|Documents","make a spreadsheet from my receipts, please|Downloads","give me an expense spreadsheet of my restaurant receipts|Downloads","make a table for the invoices in my download folder|Downloads"}){
            var want=row.Split('|');var got=ReceiptRules.Match(want[0]);
            Expect(got!=null && got.Place==want[1],"\""+want[0]+"\" is "+(got==null?"nothing":got.Place));
            Expect(NameRules.Match(want[0])==null && TidyRules.Match(want[0])==null && TableRules.Fit(want[0],"chrome")==TableFit.No,"\""+want[0]+"\" is something else too");
        }
        foreach(var s in new[]{"put these receipts in a spreadsheet","make a spreadsheet of the receipts on this page","add up the receipts","send my receipts to Ana","make a spreadsheet from my receipts and email it","find my receipts","make a spreadsheet","create a spreadsheet for my bills","make a Google sheet from my receipts",""})
            Expect(ReceiptRules.Match(s)==null,"taken as receipts: \""+s+"\"");
        foreach(var s in new[]{"receipt.pdf","Uber eReceipt 12.pdf","invoice_8391.pdf","INVOICE-1.PDF","Hotel folio.pdf","电子发票.pdf","Hotelrechnung.pdf","Quittungen.pdf","facturas.pdf","PG&E bill.pdf","receipt from Bill.jpg","Invoice 12.docx"})Expect(ReceiptRules.Likely(s),s+" is not chosen");
        foreach(var s in new[]{"IMG_0001.jpg","Billboard.png","scan1.pdf","passport.pdf","billing plan.pdf","Bill and me at the beach.jpg","Letter to Bill.docx"})Expect(!ReceiptRules.Likely(s),s+" is chosen");

        var now=new DateTime(2026,12,23);
        Func<string,ReceiptRules.Row> read=line=>{var p=line.Split('|');return ReceiptRules.Read(p[0],p[1],p[2],p[3],p[4],"a.pdf",now);};
        foreach(var row in new[]{"2026-12-01|Hotel do Mar|hotel|312.4|eur=2026-12-01 \u00b7 Hotel do Mar \u00b7 hotel \u00b7 312.40 EUR","2026-12|X|Meal|1,204.50|USD=no day \u00b7 X \u00b7 meal \u00b7 no amount",
            "||spa|-20|$=no day \u00b7 no name \u00b7 other \u00b7 -20.00 (no currency)","||fuel|1.234|KWD=no day \u00b7 no name \u00b7 fuel \u00b7 1.234 KWD","||fuel|1.234|EUR=no day \u00b7 no name \u00b7 fuel \u00b7 no amount","2031-05-01||meal|150.000|VND=no day \u00b7 no name \u00b7 meal \u00b7 no amount","||meal|\u0661\u0662|EGP=no day \u00b7 no name \u00b7 meal \u00b7 no amount","|a\u202eb|taxi|12.00 EUR|EURO=no day \u00b7 a b \u00b7 taxi \u00b7 no amount"}){
            int at=row.IndexOf('=');var got=read(row.Substring(0,at));
            Expect(got!=null && ReceiptRules.Line(got)==row.Substring(at+1),row+" reads "+(got==null?"nothing":ReceiptRules.Line(got)));
        }
        Expect(read("2026-12-01|Dog|||")==null,"a photo is a receipt");
        var rows=new[]{"2026-12-03|B|meal|10.10|USD","2026-12-01|A|hotel|0.20|USD","|C|taxi|5|","2026-12-03|D|meal|10.10|USD","2026-12-02|E|train||EUR","2026-12-02|F|train|7|EUR"}.Select(read).ToList();
        Expect(ReceiptRules.Sums(rows)=="Total 7.00 EUR, 20.40 USD, 5.00 with no currency. 1 has no amount and is not in it. 1 has the same day and amount as another. See that no receipt is there twice.",ReceiptRules.Sums(rows));
        Expect(ReceiptRules.Sums(new List<ReceiptRules.Row>())=="","nothing adds up to \""+ReceiptRules.Sums(new List<ReceiptRules.Row>())+"\"");
        Expect(ReceiptRules.Sums(new[]{read("||taxi||GBP")})=="No amount was read.",ReceiptRules.Sums(new[]{read("||taxi||GBP")}));
        Expect(String.Join(",",ReceiptRules.Currencies(new[]{read("||taxi||GBP"),read("||taxi|5|USD")}))=="GBP,USD","a currency without an amount has no sum to fill");
        Expect(ReceiptRules.Notes(rows,"You stopped the reading.",2,true).Count==5 && ReceiptRules.Notes(rows,"",0,false).Count==2,"the notes: "+String.Join(" / ",ReceiptRules.Notes(rows,"You stopped the reading.",2,true)));
        var table=ReceiptRules.Table(rows);
        Expect(ReceiptRules.Table(new[]{read("||fuel|1.234|KWD")})[1][3]=="1.2340","three decimals would be text in the workbook");
        Expect(table.Count==7 && String.Join("|",table[1])=="2026-12-01|A|hotel|0.20|USD|a.pdf" && table[6][0]=="" && table[6][4]=="not shown" && String.Join(",",ReceiptRules.Currencies(rows))=="EUR,USD,not shown","the table: "+String.Join(" / ",table.Select(r=>String.Join("|",r))));
        string root=Path.Combine(Path.GetTempPath(),"jm-receipts-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try{
            foreach(var n in new[]{"receipt.pdf","receipt.jpg","IMG_1.jpg","paper.tex"})File.WriteAllText(Path.Combine(root,n),n);
            var plan=NameRules.Find(new TidyAsk{Kind="",Place="Downloads"},root,ReceiptRules.Likely);
            Expect(plan.Files.Count==3 && plan.Files[2].Name=="IMG_1.jpg","the receipts to read: "+String.Join(",",plan.Files.Select(f=>f.Name)));
        }finally{Directory.Delete(root,true);}
    }
    // ---- what "Read replies aloud" says (AloudRules.cs)
    static void Aloud(){
        foreach(var row in new[]{
            "It costs $4.50.|It costs $4.50.","|"," \n |",
            "See https://www.booking.com/hotel/pt/a.html?aid=1&x=2, or [the menu](https://a.example/m).|See booking.com, or the menu.",
            "Read more at http://a.example/b.|Read more at a.example.","(https://a.example/x) is it|(a.example) is it",
            "# Hotels\n\n- **One**, 8.9\n- Two\n\nPick `One`?|Hotels. One, 8.9. Two. Pick One?","2 * 3 = 6 and a_b|2 * 3 = 6 and a_b","2**10 = 1024 and __init__|2**10 = 1024 and __init__","rm -rf **/*.py|rm -rf **/*.py","__Two words__ and **bold**|Two words and bold","**8.9** of 10|8.9 of 10",
            "Is it https://a.example/x? Yes.|Is it a.example? Yes.","Open https://paypal.com:x@evil.example/pay.|Open a web address.","http://[2001:db8::1]/x|a web address","https://bank.example\\@evil.example/|a web address","https://a.example:8080/x!|a.example!",
            "See [a](https://en.wikipedia.org/wiki/Foo_(bar)).|See a.","Done!\nNext.|Done! Next."}){
            int at=row.LastIndexOf('|');string want=row.Substring(at+1),got=AloudRules.Spoken(row.Substring(0,at));
            Expect(got==want,"read aloud \""+row.Substring(0,at)+"\": "+got);
        }
        Expect(AloudRules.Spoken(null)=="","nothing is read as something");
        string line="A room costs 104.50 euros. ",many=String.Concat(System.Linq.Enumerable.Repeat(line,60)),cut=AloudRules.Spoken(many);
        Expect(cut.Length<=AloudRules.Most+AloudRules.Rest.Length && cut.EndsWith("euros."+AloudRules.Rest),"a long answer ends with: "+cut.Substring(cut.Length-60));
        cut=AloudRules.Spoken(String.Concat(System.Linq.Enumerable.Repeat("\u4e00\u4e8c\u4e09\u3002",300)));
        Expect(cut.EndsWith("\u4e09\u3002"+AloudRules.Rest),"a long Chinese answer is cut in a sentence");
        foreach(var s in new[]{new string('a',3000),String.Concat(System.Linq.Enumerable.Repeat("word ",500)),String.Concat(System.Linq.Enumerable.Repeat("\U0001F600",900))}){
            cut=AloudRules.Spoken(s);
            Expect(cut.Length<=AloudRules.Most+AloudRules.Rest.Length+1 && cut.EndsWith(AloudRules.Rest) && !Char.IsHighSurrogate(cut[cut.Length-AloudRules.Rest.Length-1]),"a text without sentences: "+cut.Length);
        }
    }
    // ---- "check this email against the price list" (CheckRules.cs)
    static void CheckFiles(){
        foreach(var s in new[]{"check this email against the price list","Check my essay against the rubric.","compare this draft with Prices 2026.pdf","please compare this with the contract in my downloads","does this essay meet the assignment requirements?",
            "Does my draft follow the instructions","check if this matches my booking confirmation","can you check whether this essay covers the rubric?","check this page against a file","compare my itinerary to the hotel booking","proofread this against the brief, please","what is missing compared to the assignment brief?","what am I missing from the rubric","what\u2019s missing from my essay compared to the rubric","check my essay against the assignment sheet","check this invoice against the purchase order","compare this to \"Prices 2026.pdf\"","compare this email to the price list","check my essay against Assignment 2.docx"}){
            Expect(CheckRules.Fit(s,"winword")==TableFit.Yes && CheckRules.Fit(s,"")==TableFit.Share,"\""+s+"\" is no check against a file");
            Expect(TableRules.Fit(s,"chrome")==TableFit.No && MailRules.Fit(s,"olk","")==MailFit.No && TidyRules.Match(s)==null && NameRules.Match(s)==null && ReceiptRules.Match(s)==null,"\""+s+"\" is something else too");
        }
        foreach(var s in new[]{null,"","check my email","check this","compare hotel prices in Lisbon","compare these two hotels","check this email for mistakes","check this against the price list and fix it","check in for my flight","compare the flights with the train","send this with the invoice","check my email for the booking confirmation","does this match","check the weather",
            "compare this with that","check if my flight is on time","does this hotel have a pool","check the box to accept the policy","check the box to agree to the contract","check this box to add a photo","check the option to print the ticket","check my email to find the booking confirmation","check my inbox to see the ticket","check the calendar to confirm the booking",
            "check the site to see ticket prices","proofread this to finish the assignment","compare the sites to find ticket prices","match the colours to finish the picture","check the box with the ticket","match this transaction to the receipt","match the payments to the invoice","match the font to the picture","what's missing from my order","what am I missing from the checklist","does the insurance cover my booking","compare this photo with the other photo"})
            Expect(CheckRules.Fit(s,"winword")==TableFit.No,"taken as a check against a file: \""+s+"\"");
        Func<string,string> name=s=>CheckRules.Name(s,n=>n=="Prices 2026.pdf" || n=="brief.PDF");
        Expect(name("compare this draft with Prices 2026.pdf")=="Prices 2026.pdf" && name("check this against brief.PDF, please")=="brief.PDF" && name("check this against other.pdf")=="" && name("check my essay against the rubric")=="","the file that is named");
        Expect(CheckRules.Notes(0,false,1,false).Count==1 && CheckRules.Notes(1,true,8,true).Count==3 && CheckRules.Notes(1,false,8,true)[0].Contains("the first 8 pages") && CheckRules.Notes(0,false,0,true)[0].Contains("the words of the first part of the file") &&
            CheckRules.Shares("Brief.DOCX").StartsWith("The words of ") && CheckRules.Shares("a.pdf").StartsWith("The first pages of "),"the notes on a check");
    }
    // ---- "add this flight to my calendar" (DateRules.cs)
    static void Dates(){
        foreach(var s in new[]{"add this to my calendar","Add this flight to my calendar.","put these deadlines in my google calendar","please add all the due dates to my calendar","save the dates from this syllabus to my calendar","create calendar events for these deadlines","make a calendar event from this email",
            "add my flights to calendar","add it to my calendar, please","create events for these in my calendar","copy the dates on this page into my outlook calendar","can you add this flight to my calendar?","add both flights to my calendar","add these 2 flights to my work calendar","add my flight to my calendar","create calendar entries for these deadlines","create an entry for this in my calendar","add the dates in this email to my calendar","add the deadlines in this syllabus to my calendar","add the deadlines for this class to my calendar","add the flights from this booking to my calendar","add the flight details to my calendar","add the webinar to my calendar","add our flight to my calendar, thanks","add these workshops to my calendar"}){
            Expect(DateRules.Fit(s,"chrome")==TableFit.Yes && DateRules.Fit(s,"")==TableFit.Share,"\""+s+"\" is no wish for dates");
            Expect(CheckRules.Fit(s,"chrome")==TableFit.No && TableRules.Fit(s,"chrome")==TableFit.No && MailRules.Fit(s,"olk","")==MailFit.No && TidyRules.Match(s)==null && NameRules.Match(s)==null && ReceiptRules.Match(s)==null,"\""+s+"\" is something else too");
        }
        foreach(var s in new[]{null,"","open my calendar","add a meeting tomorrow at 3 to my calendar","add the meeting with Ann to my calendar","add the meeting at noon to my calendar","add my 3pm meeting to my calendar","add my meeting in the morning to my calendar","add the appointment for my mom to my calendar","create an event for my 3pm call","add this meeting march 5 to my calendar","add this 14:30 call to my calendar","what is on my calendar","add this to my cart","add this to my calendar and email Ann","put this file in my documents","add this to the calendar slide","create an event for my birthday next week","move this event to friday","add my dentist appointment friday to my calendar","add my mom's birthday to my calendar","create an event for my team standup","add an entry for this invoice","create an entry for this","save my changes to the calendar","add the new column to the calendar","add this friday to my calendar"})
            Expect(DateRules.Fit(s,"chrome")==TableFit.No,"taken as a wish for dates: \""+s+"\"");

        foreach(var s in new[]{"Add the deadlines in this PDF to my calendar","add all the due dates from my syllabus.pdf to my google calendar","put the exam dates from a PDF in my calendar","add the dates in the Word file to my calendar, please","create calendar events from this pdf","make events for the deadlines in Biology 101 Syllabus.docx","add this pdf to my calendar","import schedule.pdf into my outlook calendar","can you add the flights from itinerary.pdf in my downloads to my calendar?","add every assignment in this file to my calendar","Add the dates in a PDF to my calendar","add the shifts from \"May rota.png\" to my work calendar","add the deadlines and exams in this PDF to my calendar","add everything in this PDF to my calendar","add the tests from this pdf to my calendar","add the deadlines to my calendar from this PDF","add the dates from Syllabus v1.2.pdf to my calendar","add the due dates from ENGL 101, Fall 2026.pdf to my calendar","add the dates in this photo to my calendar"})
            Expect(DateRules.FromFile(s) && CheckRules.Fit(s,"chrome")==TableFit.No && TableRules.Fit(s,"chrome")==TableFit.No && MailRules.Fit(s,"olk","")==MailFit.No && SlideRules.Match(s,null)==SlideAsk.No && TidyRules.Match(s)==null && NameRules.Match(s)==null && ReceiptRules.Match(s)==null,"no wish for the dates in a file, or something else too: "+s);
        foreach(var s in new[]{null,"","add this flight to my calendar","save the dates from this syllabus to my calendar","add the dates on this page to my calendar","open the pdf calendar","put this file in my documents","add the pdf to the calendar event","attach this pdf to my meeting in my calendar","print my calendar as a pdf","save my calendar as calendar.pdf","add the deadlines in this pdf to my calendar and email Ann","add a meeting about this file to my calendar","make a list of the deadlines in this pdf","find the pdf in my calendar","create an event for my birthday","add the deadlines in this pdf to a spreadsheet","add a reminder to sign lease.pdf to my calendar","add a meeting tomorrow at 3 about budget.pdf to my calendar","create an event for my call about report.pdf","add a meeting on the project files to my calendar","add a note about report.pdf to my calendar","add time to read thesis.pdf to my calendar"})
            Expect(!DateRules.FromFile(s),"taken as a wish for the dates in a file: "+s);

        var way=System.Globalization.CultureInfo.InvariantCulture;
        Func<string,TimeZoneInfo> zone=id=>{try{return TimeZoneInfo.FindSystemTimeZoneById(id);}catch(Exception){return null;}};
        var pc=zone("America/Los_Angeles");
        var none=new string[0];
        var flight=DateRules.Item("Flight TP 201; to New York, one way","Lisbon","2026-02-12 10:05","2026-02-12 13:20","Europe/Lisbon","America/New_York",none);
        string said=DateRules.Say(flight,zone,pc,way);
        Expect(said=="Thu 12 Feb 2026, 10:05 (Lisbon time) to 13:20 (New York time). On this PC\u2019s clock it starts at 02:05",said);
        Expect(DateRules.Notes(flight,zone,pc).Count==0,"notes on a flight");
        string google=DateRules.Google(flight,zone,pc,way);
        Expect(google.StartsWith("https://calendar.google.com/calendar/render?action=TEMPLATE&text=Flight%20TP%20201%3B%20to%20New%20York%2C%20one%20way&dates=20260212T100500Z/20260212T182000Z&location=Lisbon&details="),google);
        var night=DateRules.Item("Night train","","2026-06-30 22:00","2026-07-01 07:15","Europe/Paris","Europe/Paris",none);
        said=DateRules.Say(night,zone,zone("Europe/Paris"),way);
        Expect(said=="Tue 30 Jun 2026, 22:00 to Wed 1 Jul, 07:15 (Paris time)",said);
        // Whole days: both formats want the day after the last one.
        var stay=DateRules.Item("Hotel \u4e00\ud83d\ude00","","2026-02-12","2026-02-15","Europe/Lisbon","Europe/Lisbon",none);
        Expect(DateRules.Say(stay,zone,pc,way)=="Thu 12 Feb 2026 to Sun 15 Feb 2026, all day" && DateRules.Google(stay,zone,pc,way).Contains("&dates=20260212/20260216&"),"a stay");
        var quiz=DateRules.Item("Quiz","","2026-02-12 09:00","","","",none);
        Expect(DateRules.Notes(quiz,zone,pc).Count==1 && DateRules.Notes(quiz,zone,pc,true).Count==0 && DateRules.NoPlace(quiz) && !DateRules.NoPlace(flight) && !DateRules.NoPlace(stay),"the place of a time in a file");
        Expect(DateRules.Notes(DateRules.Item("Half","","2026-02-12 09:00","2026-02-12 10:00","","Europe/Lisbon",none),zone,pc,true)[0].StartsWith("The file does not say where it starts"),"a note on a file");
        Expect(DateRules.Over(quiz,new DateTime(2026,2,13)) && !DateRules.Over(quiz,new DateTime(2026,2,12,23,0,0)) && !DateRules.Over(stay,new DateTime(2026,2,15)) && DateRules.Over(stay,new DateTime(2026,2,16)),"what is over");
        // No zone, an unknown one, an end before the start, an hour that the clocks skip, no answer.
        var due=DateRules.Item("Essay","","2026-02-12 23:59","","","",new[]{"Look."});
        Expect(DateRules.Notes(due,zone,pc).Count==2 && DateRules.Google(due,zone,pc,way).Contains("&dates=20260213T075900Z/20260213T075900Z&"),"a deadline in the time of this PC");
        var odd=DateRules.Item("Odd","","2026-02-12 10:00","2026-02-12 09:00","Mars/Base","Mars/Base",none);
        Expect(String.Join("|",DateRules.Notes(odd,zone,pc))=="This PC does not know the time zone Mars/Base, so that time counts as this PC\u2019s time.|It ends before it starts, so the end is left out." && DateRules.Google(odd,zone,pc,way).Contains("&dates=20260212T180000Z/20260212T180000Z&"),"an end before the start");
        Expect(DateRules.Google(DateRules.Item("Gap","","2026-03-29 01:30","","Europe/Lisbon","",none),zone,pc,way).Contains("20260329T013000Z"),"an hour that does not exist");
        Expect(DateRules.Notes(DateRules.Item("Gap","","2026-03-29 01:30","","Europe/Lisbon","",none),zone,pc)[0].StartsWith("The clocks go forward") && DateRules.Notes(DateRules.Item("Twice","","2026-10-25 01:30","","Europe/Lisbon","Europe/Lisbon",none),zone,pc)[0].StartsWith("The clocks go back"),"the hour when the clocks change");
        var half=DateRules.Item("Half","","2026-02-12 10:00","2026-02-12 13:00","Europe/Lisbon","mars/base",none);
        Expect(DateRules.Notes(half,zone,pc).Count==1 && DateRules.Google(half,zone,pc,way).Contains("&dates=20260212T100000Z/20260212T210000Z&"),"an end in a zone nobody knows");
        said=DateRules.Say(DateRules.Item("Late","","2026-02-12 23:00","","America/New_York","",none),zone,zone("Europe/Lisbon"),way);
        Expect(said.EndsWith("(New York time). On this PC\u2019s clock it starts Fri 13 Feb, 04:00"),said);
        var much=DateRules.Item(new string('\u0416',300)+"\\n","C:\\a;b","2026-02-12","","","",none);
        Expect(DateRules.Google(much,zone,pc,way).Length<1000 && DateRules.File(new[]{much},zone,pc,way,DateTime.UtcNow,()=>"id-3").Replace("\r\n ","").Contains("\\\\n\r\nLOCATION:C:\\\\a\\;b\r\n"),"a long name, or a backslash");
        foreach(string bad in new[]{"9999-12-31","1899-12-31","","2026-13-01","12 Feb","2026-02-12T10:05","2026-02-12 25:00"})Expect(DateRules.Item("a","",bad,"","","",none)==null,"a date: "+bad);
        Expect(DateRules.Item("","","2026-02-12","","","",none)==null,"a date without a name");

        string file=DateRules.File(new[]{flight,stay,due},zone,pc,way,new DateTime(2026,1,2,3,4,5,DateTimeKind.Utc),()=>"id-1");
        foreach(string line in new[]{"BEGIN:VCALENDAR\r\n","UID:id-1\r\nDTSTAMP:20260102T030405Z\r\nDTSTART:20260212T100500Z\r\nDTEND:20260212T182000Z\r\nSUMMARY:Flight TP 201\\; to New York\\, one way\r\nLOCATION:Lisbon\r\n","DTSTART;VALUE=DATE:20260212\r\nDTEND;VALUE=DATE:20260216\r\n","DTSTART:20260213T075900Z\r\nSUMMARY:Essay\r\n","END:VCALENDAR\r\n"})
            Expect(file.Contains(line),"the calendar file has no "+line+": "+file);
        var wide=DateRules.Item(new string('\u4e00',60)+"\r\nEND:VEVENT\ud83d\ude00","","2026-02-12","","","",none);
        file=DateRules.File(new[]{wide},zone,pc,way,DateTime.UtcNow,()=>"id-2");
        foreach(string line in file.Split(new[]{"\r\n"},StringSplitOptions.None))Expect(System.Text.Encoding.UTF8.GetByteCount(line)<=75 && !line.Contains("\ufffd"),"a line that is too long: "+line);
        Expect(file.Replace("\r\n ","").Split(new[]{"\r\nEND:VEVENT"},StringSplitOptions.None).Length==2,"words on the screen end an entry");
    }

    // ---- "walk me through turning on dark mode" (WalkRules.cs)
    static void Walks(){
        foreach(var s in new[]{"Walk me through turning on dark mode.=turning on dark mode","please walk me through how to merge cells=merge cells","guide me through the steps to add a signature=add a signature","show me step by step how to submit my essay=submit my essay",
            "teach me one step at a time, how to make a pivot table=make a pivot table","show me how to share this folder step by step=share this folder","help me book a table step by step, please=book a table","walk me step by step through making a chart=making a chart","show me how to crop a picture step-by-step=crop a picture","walk me through sharing a file=sharing a file","walk me through how I turn on captions=turn on captions","guide me through setting up two factor=setting up two factor","can you talk me through this page setup dialog=this page setup dialog"}){
            var want=s.Split('=');
            Expect(WalkRules.Goal(want[0])==want[1],"\""+want[0]+"\" gives \""+WalkRules.Goal(want[0])+"\"");
            Expect(WebSearchRules.Match("Step 1: "+want[1],new string[0])!=WebSearchFit.Yes,"the first step is a search too: "+want[1]);
        }
        Expect(WebSearchRules.Match("Step 1: find hotels in Lisbon for 12 to 15 February",new string[0])!=WebSearchFit.Yes,"a step is taken as a search");
        foreach(var s in new[]{null,"","turn on dark mode","show me the bold button","walk me through","walk me through this","walk me through this paper","walk me through the numbers in this table","walk me through my slides","where is the save button","find hotels in Lisbon","help me write an email","write a step by step guide to baking","walk me through question 4","walk me through this assignment","walk me through chapter 3","walk me through the second paragraph","walk me through why the answer is 5","walk me through what this does","tell me step by step what this code does","walk me through the difference between them","walk me through everything","walk me through your reasoning"})
            Expect(WalkRules.Goal(s)==null,"taken as a walkthrough: \""+s+"\"");
        foreach(var s in new[]{"next","Next step","ok, next","done","I did that.","what's next?","what\u2019s next","I'm done","all done","I\u2019ve done it","I clicked it","next please","ready","finished"})Expect(WalkRules.IsNext(s),"no next step: "+s);
        foreach(var s in new[]{"","next to the button","done with this, email Ann","what is next week","stop","I don't see it"})Expect(!WalkRules.IsNext(s),"a next step: "+s);
        Expect(WalkRules.IsEnd("Stop.") && WalkRules.IsEnd("end the walkthrough") && !WalkRules.IsEnd("stop the video"),"the end of a walkthrough");
        var told=new System.Collections.Generic.List<string>();
        string ask=WalkRules.Ask("merge cells",told,null,true);
        Expect(ask.Contains("What I want: merge cells\nThis is step 1.\nRules") && ask.Contains("step 1 on it"),ask);
        for(int i=1;i<=WalkRules.MostSteps;i++)told.Add("said "+i+"\n"+new string('x',5000));
        ask=WalkRules.Ask("merge cells",told,"I don't\n see it",false);
        Expect(ask.Contains("\nI say now: I don't see it\n") && !ask.Contains(" mark") && !ask.Contains("answer line"),"a step without marks: "+ask);
        ask=WalkRules.Ask("merge cells",told,null,true);
        Expect(ask.Contains("This is step 31.") && ask.Contains("\n- step 19: said 19 xxx") && !ask.Contains("said 18") && ask.Length<5000,"the earlier steps: "+ask.Length);
        foreach(var s in new[]{"Done: dark mode is on.","done. It is on","**Done:** it is on","Done! It is on.","Done - it is on","All done: it is on.","You\u2019re done: it is on","done\uFF1A\u5b8c\u6210"})Expect(WalkRules.Finished(s,false) && !WalkRules.Finished(s,true),"not finished: "+s);
        foreach(var s in new[]{null,"","Click Done.","Done is the button at the top right. Click it.","Click Save. Then you are done.","\"Done\": click that button.","Done. Now click Save."})Expect(!WalkRules.Finished(s,false),"finished: "+s);
        Expect(WalkRules.After("done","Click Save.",true,false)==WalkTurn.Wait && WalkRules.After("done",null,false,false)==WalkTurn.Wait && WalkRules.After("done","Done: it is on.",false,false)==WalkTurn.Over &&
            WalkRules.After("failed",null,false,false)==WalkTurn.Again && WalkRules.After("stopped",null,false,false)==WalkTurn.Over && WalkRules.After("stopped","Click Save.",true,true)==WalkTurn.Again,"what follows a step");
        var button=new Box(10,10,40,20);
        Expect(WalkRules.On(button,50,30,24) && !WalkRules.On(button,51,30,24) && WalkRules.On(new Box(10,10,0,0),30,10,24) && !WalkRules.On(new Box(10,10,0,0),35,10,24) && !WalkRules.On(null,0,0,24),"a click on the mark");
    }
    // ---- "find the PDF I downloaded yesterday" (FindRules.cs)
    static void Finds(){
        var now=new DateTime(2026,12,23,15,0,0);   // a Wednesday
        // sentence | kind | place | first day | the day after the last | made, changed or either | words
        foreach(var row in new[]{
            "Find the PDF I downloaded yesterday|PDFs|Downloads|12-22|12-23|made|","find the pdf that I downloaded last week about the lease|PDFs|Downloads|12-14|12-21|made|lease",
            "where did I save my lease pdf?|PDFs|||||lease","show me the documents I worked on this week|Documents||12-21|12-24|changed|","find my CV|Documents|||||cv",
            "what did I download today?||Downloads|12-23|12-24|made|","find my photos from last month|Pictures||11-01|12-01||","Find the spreadsheet called Budget 2026 please|Spreadsheets|||||budget 2026",
            "find my essay on Hume|Documents|||||hume","find the letter I wrote to Anna|Documents||||changed|anna","where is my latest screenshot|Screenshots|||||","find the word doc I edited on Monday|Word and text||12-21|12-22|changed|",
            "find the slides I made in November|Presentations||11-01|12-01|made|","find all my PDFs in Downloads|PDFs|Downloads||||","find the file I got last Friday|||12-18|12-19|made|","show me the photos I took since Monday|Pictures||12-21|12-24||","find the photos I took on 5 May|Pictures||05-05|05-06||","find my photos from December 3rd|Pictures||12-03|12-04||","find my PDF from 3 days ago|PDFs||12-20|12-21||","find the files I changed in the last week|||12-16|12-24|changed|",
            "where did I put the budget||||||budget","find my tax documents from 2025|Documents||01-01|01-01||tax","can you find my r\u00e9sum\u00e9|Documents|||||cv","find the videos I took in the last 3 days|Videos||12-20|12-24||","find the receipts PDF I saved yesterday|PDFs||12-22|12-23||receipts","find the invoice I downloaded yesterday||Downloads|12-22|12-23|made|invoice","find the boarding pass in my downloads||Downloads||||boarding","find all of my PDFs|PDFs|||||","find files from yesterday|||12-22|12-23||",
            "find the PDF document I downloaded today|PDFs|Downloads|12-23|12-24|made|","find my Excel spreadsheet from last night|Spreadsheets||12-22|12-23||","show me the PowerPoint presentation I made this month|Presentations||12-01|12-24|made|","find my essay on the election of 2020|Documents|||||election 2020"}){
            var want=row.Split('|');
            var got=FindRules.Match(want[0],now);
            Expect(got!=null,"not taken as finding a file: \""+want[0]+"\"");
            if(got==null)continue;
            string is1=got.Kind+"|"+got.Place+"|"+(got.Since==null?"|":got.Since.Value.ToString("MM-dd")+"|"+got.Until.Value.ToString("MM-dd"))+"|"+(got.Made?"made":got.Changed?"changed":"")+"|"+String.Join(" ",got.Words.Select(g=>g[0]));
            Expect(is1==String.Join("|",want.Skip(1)),"\""+want[0]+"\" is "+is1);
        }
        foreach(var s in new[]{null,"","find a pdf about whales","find hotels in Lisbon","find papers on climate change","find the file menu","find the PDF on this page","find the invoice in my mail","find my files on Google Drive","where is the download button","find the document and send it to Anna",
            "find the photo in this chat","show me a picture of a cat","find an image of Lisbon","show me the file size","find the cheapest flight","find the settings file icon","where are the slides tabs","find my keys","find the documents in Excel","find the PDF I downloaded yesterday and summarize it","open the PDF I downloaded yesterday","find the video on YouTube","show me how to save a file","find a letter template","find my name in the document","find my typos in the essay","find my total in the spreadsheet","get my resume to one page","get my essay to 500 words","find my videos on YouTube","find my files on OneDrive","get the Zoom download","find the document called Budget and update the total","find my largest files","find duplicate files in Downloads",
            "find the PDF I opened yesterday","find my invoice","find the budget","find my notes about tea","find the word document in the list","find the total of the report I made","show me how many files I saved today","find the photo I took on 31 February"})
            Expect(FindRules.Match(s,now)==null,"taken as finding a file: \""+s+"\"");
        string root=Path.Combine(Path.GetTempPath(),"jm-find-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(root,"Flat"));Directory.CreateDirectory(Path.Combine(root,".git"));
        try{
            Func<string,string> at=n=>Path.Combine(root,n);
            foreach(var n in new[]{"Lease.pdf","Notes.pdf","Flat/scan.pdf","Release.pdf","MCV2.pdf","cv final.pdf",".git/lease.pdf","~$lease.docx","lease.exe"}){File.WriteAllText(at(n),n);File.SetLastWriteTime(at(n),now.AddDays(-1));}
            File.SetLastWriteTime(at("Notes.pdf"),now.AddDays(-20));
            int left=100;
            Func<string,string> found=s=>{left=100;return String.Join(",",FindRules.Order(FindRules.Match(s,now),FindRules.Walk(FindRules.Match(s,now),root,ref left,()=>false)).Select(h=>Path.GetFileName(h.Path)).OrderBy(n=>n,StringComparer.Ordinal));};
            Expect(found("find my flat pdf")=="scan.pdf","a folder's name: "+found("find my flat pdf"));
            Expect(found("find my cv")=="cv final.pdf","the CV: "+found("find my cv"));
            Expect(found("find the pdfs I edited yesterday")=="Lease.pdf,MCV2.pdf,Release.pdf,cv final.pdf,scan.pdf","by day: "+found("find the pdfs I edited yesterday"));
            left=2;FindRules.Walk(FindRules.Match("find my pdfs",now),root,ref left,()=>false);Expect(left<0,"a folder with very many files is not cut off");
            Expect(FindRules.Read(at("Lease.pdf"),new[]{at("Flat"),root}).Inside && FindRules.Read(at("no.pdf"),new[]{root})==null && FindRules.Read(at("Lease.pdf"),new[]{at("Flat")})==null,"a file the index names");
        }finally{Directory.Delete(root,true);}
        var ask=FindRules.Match("find my pdf called o'brien \" OR lease",now);
        string query=FindRules.Query(ask,new[]{"C:\\Users\\O'Neil","D:\\x"});
        Expect(query.Contains("SCOPE='file:C:/Users/O''Neil'") && query.Contains("(\"brien*\")") && query.Contains("OR SCOPE='file:D:/x') AND") && query.Count(c=>c=='\'')==8,"the question for the index: "+query);
        Expect(FindRules.Query(FindRules.Match("find my invoices PDF from March",now),new[]{"C:\\x"}).Contains("\"invoice*\"") && FindRules.Query(FindRules.Match("find my lease pdf from March",now),new[]{"C:\\x"}).Contains("DateModified >= '2026-02-28'"),"the words and the days for the index");
        Expect(FindRules.PathOf("file:C:/Users/ann/a b.pdf")=="C:\\Users\\ann\\a b.pdf" && FindRules.PathOf("file:///C:/a.pdf")=="C:\\a.pdf" && FindRules.PathOf("mapi:x")==null && FindRules.PathOf(null)==null,"a path from the index");
        Expect(FindRules.Bare("\ud83dcut")==" cut","a name with half a character: "+FindRules.Bare("\ud83dcut"));
        Expect(FindRules.Opens("a.pdf") && !FindRules.Opens("a.exe") && !FindRules.Opens("a.zip") && !FindRules.Opens("a.js") && !FindRules.Opens("a"),"what is opened from the list");
        Expect(String.Join("|",FindRules.Said(FindRules.Match("Find the PDF I downloaded yesterday",now)))=="PDFs|downloaded yesterday|","what was looked for");
    }
    static void Backs(){
        foreach(var s in new[]{"Put my files back","undo the sorting of my files","undo sorting my downloads","give my files their old names back","unsort my downloads","move the files back where they were","undo the file moves","undo renaming the files."})Expect(TidyRules.Back(s),"not an undo of the files: "+s);
        foreach(var s in new[]{null,"","undo","undo that","undo the sort","undo the last move","undo the rename","put them back","undo the last window move","undo the last change in Word","put the title back","undo my edits"})Expect(!TidyRules.Back(s),"taken as an undo of files: "+s);
    }
    // ---- "fill in this form from my CV" (FormRules.cs)
    // "Make slides from this PDF" (pc/features/SlideRules.cs): from a file, about a subject, or neither.
    static void Slides(){
        foreach(var s in new[]{"Make slides from this PDF","make a presentation from my essay","Turn this document into slides","create a 10 slide powerpoint from my notes for class","can you make me a short slideshow out of the lecture notes in my downloads?",
            "summarize this report as a presentation in Spanish","make 8 slides from lease agreement.pdf with speaker notes","turn my report into a deck for the board","please create a pptx based on my thesis chapter","make a slide deck using the case study for a 10 minute talk",
            "convert bees.docx to PowerPoint","make a presentation for my biology class from the textbook","build a slide deck of this paper","make a class presentation from this handout","prepare slides for tomorrow from my lesson plan","make a presentation on my thesis","make slides about the attached report","make slides about this PDF","make slides for this pdf","make a presentation using my notes for the board","I need a presentation from my essay","make a presentation with report.pdf","make slides about the report","make slides using the lecture notes"})
            Expect(SlideRules.Match(s,"chrome")==SlideAsk.File && SlideRules.Match(s,null)==SlideAsk.File && SlideRules.Match(s,"POWERPNT")==SlideAsk.File && ReceiptRules.Match(s)==null && NameRules.Match(s)==null && FindRules.Match(s,DateTime.Now)==null &&
                CheckRules.Fit(s,"chrome")==TableFit.No && FormRules.Fit(s,"chrome")==TableFit.No && TableRules.Fit(s,"chrome")==TableFit.No,"not slides from a file, or something else too: "+s);
        foreach(var s in new[]{"Make slides about photosynthesis","create a presentation on the French Revolution for 9th grade","make me a 5 slide powerpoint about bees","write a short slideshow about my trip to Lisbon","make a presentation in PowerPoint about renewable energy","prepare a deck about our Q3 results?",
            "make slides for my class about the water cycle","create a professional presentation about solar power","I need a presentation about bees","I'd like a detailed pitch deck about our startup","make slides about gamma rays","make a presentation about Berlin past and present","make a presentation about a case study on Tesla","make slides on the paper industry","make a presentation about the Domesday Book","make slides about the Mueller Report","Create a presentation for a case study on Tesla"})
            Expect(SlideRules.Match(s,"chrome")==SlideAsk.Subject && SlideRules.Match(s,"POWERPNT")==SlideAsk.No && FindRules.Match(s,DateTime.Now)==null,"not slides about a subject: "+s);
        foreach(var s in new[]{null,"","make slides","make a slide about bees","make slides about this","make a presentation on my desktop","make a presentation about this page","make slides from this website","make slides from this PDF and email it to Ann","make slides from my notes in Google Slides",
            "make a deck about bees in Canva","add a slide about bees to my presentation","find my presentation about bees","open the presentation about bees","make the presentation from this file shorter","turn this presentation into a PDF","make slides from what is on the screen","play the slideshow",
            "make a presentation about bees and then send it to Ann","make a document from my slides","turn this spreadsheet into slides","make a presentation about what I have open","write an essay about presentations","turn off the presentation mode","make my presentation about bees longer","fix this presentation from the file notes.pdf","make a presentation with a photo of my dog","make slides with a summary of the French Revolution","make a presentation about electric cars and search the web for recent figures","make slides about bees and copy it to my USB","make slides about bees in Gamma","I need the presentation about bees","I want to give a presentation"})
            Expect(SlideRules.Match(s,"chrome")==SlideAsk.No,"taken as a wish for slides: "+s);
        foreach(var s in new[]{"Make a study guide from this PDF","write a summary of report.pdf","write a one page summary of this file","summarize lease.pdf in a Word document","make a quiz from Chapter 3.pdf","create flashcards from a PDF","make a word document from this pdf","write a memo based on meeting.docx for the team","turn this PDF into a study guide","can you make a cheat sheet out of the pdf in my downloads?","make a lesson plan for 6th grade from this PDF","write a letter from offer.pdf","make a 10 question quiz from this PDF","make a multiple choice quiz from this PDF","make a quiz with 20 questions from this PDF","make a study guide on chapter 3.pdf","make notes from this PDF","write a summary of the file","make a quiz in Spanish from this PDF"})
            foreach(string app in new[]{null,"","chrome","WINWORD","POWERPNT"})Expect(SlideRules.Match(s,app)==SlideAsk.Paper && ReceiptRules.Match(s)==null && NameRules.Match(s)==null && FindRules.Match(s,DateTime.Now)==null && TidyRules.Match(s)==null && !DateRules.FromFile(s) &&
                CheckRules.Fit(s,"chrome")==TableFit.No && FormRules.Fit(s,"chrome")==TableFit.No && TableRules.Fit(s,"chrome")==TableFit.No,"no document from a file, or something else too: "+s);
        foreach(var s in new[]{"write a cover letter from my CV","make a study guide from my notes","turn my lecture notes into a study guide","write a report from my notes for the board","make a handout based on my lesson plan","write a cover letter for the analyst job at Acme based on my resume"})
            Expect(SlideRules.Match(s,"chrome")==SlideAsk.Paper && SlideRules.Match(s,null)==SlideAsk.Paper && SlideRules.Match(s,"WINWORD")==SlideAsk.No && FormRules.Fit(s,"chrome")==TableFit.No,"no document from the person's own file: "+s);
        foreach(var s in new[]{"write a summary of this page","summarize this PDF","summarize this document","make a summary of this email","write a summary of my essay","make an outline for my essay","write a report about bees","turn this PDF into a Word document","convert lease.pdf to Word","write a letter to my landlord","make a study guide from this PDF and email it to Ann","make an expense report from my receipts",
            "write a summary of report.pdf in this document","make a summary of report.pdf in Google Docs","make a spreadsheet from this PDF","write a summary","create a document","make a report from this website","write a cover letter for this job","make a quiz about bees","find the summary of report.pdf","open the report from my downloads","make a list of questions for my interview","give me a summary of the files in this folder","give me a summary of the changes in this file","give me a report of the largest files on my PC","write a letter about the missing file","give me a summary of the PDF in this tab",
            "make a quiz from this pdf in Google Forms","make flashcards from this PDF in Quizlet","write a summary of report.pdf in Notepad","make a summary from the document","turn the document into a summary","make a report from the notes on this page","make a summary from the reports in this folder","make a study guide from my notes in OneNote",
            "make an outline from my essay","take notes","make a test","write notes about my day","write a report on my files","make a letter with a scan of my hand"})
            Expect(SlideRules.Match(s,"chrome")!=SlideAsk.Paper,"taken as a wish for a document: "+s);
        Expect(SlideRules.Match("make an outline from my essay",null)==SlideAsk.Paper && SlideRules.Match("make a study guide from my notes","ONENOTE")==SlideAsk.No,"what is open in the chosen app");
        var item=new SlideItem{Points=" a \n\n\u2022 b\r\n- c"};
        Expect(String.Join("|",item.Paragraphs())=="a|\u2022 b|- c" && SlideItem.Bullet("- c") && SlideItem.Bullet("\u2022 b") && !SlideItem.Bullet("-5 degrees") && !SlideItem.Bullet("a"),"the lines of a document: "+String.Join("|",item.Paragraphs()));
        Expect(SlideRules.Total(1,true)=="1 part" && SlideRules.Total(2,true)=="2 parts" && SlideRules.FileName("",new DateTime(2026,12,23),true)=="Document 2026-12-23.docx" && SlideRules.Notes(true,0,false,false,true)[0].StartsWith("Compare the document"),"the words about a document");
        Expect(String.Join("|",item.Lines())=="a|b|- c","the lines of a slide: "+String.Join("|",item.Lines()));
        Expect(SlideRules.Odd(new List<string>())=="" && SlideRules.Odd(new List<string>{"42"})=="Check: 42 is not in the file." && SlideRules.Odd(new List<string>{"1","2","3"})=="Check: 1, 2 and 3 are not in the file.","the figures that are not in the file");
        var day=new DateTime(2026,12,23);
        Expect(SlideRules.FileName("Bees: how/why?",day)=="Bees how why 2026-12-23.pptx" && SlideRules.FileName("..",day)=="Slides 2026-12-23.pptx" && SlideRules.FileName(new String('a',30)+" "+new String('b',90),day)==new String('a',30)+" 2026-12-23.pptx","a name for the slides");
        Expect(SlideRules.Notes(true,20,true,true).Count==2 && SlideRules.Notes(true,20,true,false)[0].StartsWith("Only the first 20 pages") && SlideRules.Notes(true,0,true,false)[0].StartsWith("Only the first part") && SlideRules.Notes(false,0,false,false)[0].Contains("without a source") && SlideRules.Total(1)=="1 slide","the notes on the slides");
    }
    static void Forms(){
        foreach(var s in new[]{"Fill in this form from my CV","fill out this application form with my resume.pdf","complete the form using my r\u00e9sum\u00e9","please fill in this visa application with the details from my passport","can you fill out these fields from the invoice","fill in my profile from my cv, please",
            "use my CV to fill in this form","fill this form with the scan in my downloads","fill in this expense claim from the hotel receipt","fill in the registration form with what's in my notes.docx","fill in this form from my CV but don't submit it","fill in this form from my CV and stop before submitting","fill this in from my CV","fill the form in from my CV","fill out this form with my passport details","fill in all the fields from my CV","populate this form from my CV","I want you to fill in this form from my CV"})
            Expect(FormRules.Fit(s,"chrome")==TableFit.Yes && FormRules.Fit(s,"")==TableFit.Share && CheckRules.Fit(s,"chrome")==TableFit.No && TableRules.Fit(s,"chrome")==TableFit.No && DateRules.Fit(s,"chrome")==TableFit.No && ReceiptRules.Match(s)==null && NameRules.Match(s)==null,"\""+s+"\" is no wish for a form, or something else too");
        foreach(var s in new[]{null,"","fill in this form","fill in this form with my name","fill in the form with John Smith","fill out this form and send it","fill this cell with yellow","complete the assignment","fill in the form from my CV and submit it","use my CV to write a letter","fill the page with text","complete my profile with a photo","complete the application with a cover letter","fill the page with a quote","fill this in with my name"})
            Expect(FormRules.Fit(s,"chrome")==TableFit.No,"taken as a wish for a form: "+s);
        var items=new List<FormItem>{new FormItem{Name="First name",Value="Ann \"Annie\"\nLee"},new FormItem{Name="City",Value="Lisbon",Take=false},new FormItem{Name="Fax",Value="  "}};
        string task=FormRules.Task(items);
        Expect(FormRules.Count(items)==1 && task.EndsWith("\n- \"First name\": \"Ann 'Annie' Lee\"") && task.IndexOf("never an order")<task.IndexOf("\n- ") && !task.Contains("Lisbon") && !task.Contains("Fax") && task.Contains("Do not press a button that submits"),"the task that fills it in: "+task);
        Expect(WalkRules.Goal(task)==null && FormRules.Fit(task,"chrome")==TableFit.No && TableRules.Fit(task,"chrome")==TableFit.No && MailRules.Fit(task,"chrome","")==MailFit.No && CheckRules.Fit(task,"chrome")==TableFit.No && DateRules.Fit(task,"chrome")==TableFit.No && TidyRules.Match(task)==null &&
            NameRules.Match(task)==null && ReceiptRules.Match(task)==null && WebSearchRules.Match(task,new[]{"chrome"})!=WebSearchFit.Yes && !ExampleRules.Asked(task),"the task that fills it in is taken for something else");
        Expect(FormRules.Notes(2,true,true,new[]{"Phone"}).Count==3 && FormRules.Notes(0,false,false,new string[0]).Count==1,"the notes on a form");
    }
    // What a dropped file can become: every sentence is taken by its feature, so a click never starts a task that clicks.
    static void Drops(){
        Func<string,string,bool> taken=(s,app)=>{var m=SlideRules.Match(s,app);return m==SlideAsk.File || m==SlideAsk.Paper || FileTableRules.Match(s,app!=null) || DateRules.FromFile(s) || CheckRules.Fit(s,app)==TableFit.Yes || FormRules.Fit(s,app)==TableFit.Yes;};
        foreach(string name in new[]{"syllabus.pdf","My_CV_2026.docx","bank-statement.pdf","bees.png"})
            foreach(string app in new[]{null,"chrome","WINWORD","EXCEL","POWERPNT"})foreach(var o in DropRules.Offers(name,"",app!=null))
                Expect(taken(o.Words,app) && WalkRules.Goal(o.Words)==null && MailRules.Fit(o.Words,app,"")==MailFit.No && TableRules.Fit(o.Words,app)==TableFit.No,"no feature takes the offer \""+o.Words+"\" in "+app);
        Expect(DropRules.Offers("My_CV_2026.docx","",false)[0].Label=="Write a cover letter" && DropRules.Offers("bank-statement.pdf","",false)[0].Label.Contains("Excel") && DropRules.Offers("syllabus.pdf","",false)[0].Label.Contains("calendar") &&
            DropRules.Offers("recipe cvetok.pdf","",false)[0].Label=="Make slides" && DropRules.Offers("a.pdf","make a quiz from this PDF",false)[0].Words=="make a quiz from this PDF","the likely offer first");
        Expect(DropRules.Offers("statement.pdf","",true).Count==7 && DropRules.Offers("statement.pdf","",false).Count==5,"each offer once");
        Expect(DropRules.Problem(new[]{"C:\\a.PDF"})==null && DropRules.Problem(new[]{"C:\\a.xlsx"})!=null && DropRules.Problem(new string[0])!=null && DropRules.Problem(new[]{"a.pdf","b.pdf"}).Contains("one file"),"which files can be dropped");
    }
    static void FileTables(){
        var now=new DateTime(2026,12,23);
        foreach(var s in new[]{"Put the table in this PDF into Excel","turn this PDF into a spreadsheet","convert this pdf to excel","make a spreadsheet from bank-statement.pdf","put the prices from price list.pdf into a spreadsheet","extract the tables from this PDF","get the transactions from statement.pdf into Excel",
            "Can you make an Excel sheet from the PDF in my downloads?","copy the table in timetable.png to a Google Sheet","convert Invoice 2026-03.pdf to csv, please","create a table of all the transactions in this file with date, amount and shop","put this scan in a spreadsheet","make me a spreadsheet out of a PDF","export the line items from order.docx to Excel","put the table in this file into Excel","convert PDF to Excel","I want this PDF in Excel","convert this PDF to Excel format","put the table in this picture into Excel"})
            foreach(bool app in new[]{true,false})Expect(FileTableRules.Match(s,app) && ReceiptRules.Match(s)==null && DateRules.FromFile(s)==false && FindRules.Match(s,now)==null && TidyRules.Match(s)==null && NameRules.Match(s)==null,"no table from a file, or something else too: "+s);
        foreach(var s in new[]{"put my bank statement into Excel","turn the price list into a spreadsheet","make a spreadsheet from this invoice","turn my file into a table","export this file to Excel","get the transactions from my credit card statement"})
            Expect(FileTableRules.Match(s,false) && !FileTableRules.Match(s,true),"a kind of file, only without an app: "+s);
        foreach(var s in new[]{"put these hotels in a spreadsheet","put this list in a spreadsheet","make a spreadsheet of these prices","turn this page into a table","put my receipts into Excel","make a spreadsheet","make a table with three columns","convert this Word document to PDF","turn this PDF into a Word document","make a spreadsheet of the files in this folder","put the table in this PDF into my budget spreadsheet",
            "put the table in this PDF into this sheet","turn this PDF into a spreadsheet and email it to Ann","open the PDF in Excel","make a table from this email","attach this PDF to the sheet","make slides from this PDF","make a table of contents for this file","sort the table in this file","make a spreadsheet from the receipts in my Downloads","add a table to this file","list the files in my downloads in a table","insert this file as a table","convert this Excel file to CSV","convert this csv file to excel","turn this text file into a spreadsheet","convert this JSON file to Excel","put this picture in Excel","enter the invoice number from this PDF in Excel"})
            foreach(bool app in new[]{true,false})Expect(!FileTableRules.Match(s,app),"taken as a wish for a table from a file: "+s);
        var sums=new List<FileTableRules.Sum>{new FileTableRules.Sum{Column="Amount",Added="11.40",Said="11.40",Agrees=true},new FileTableRules.Sum{Column="Fee",Added="1.00",Said="2.00"}};
        Expect(FileTableRules.Odd(sums).Count==1 && FileTableRules.Odd(sums)[0].Contains("1.00, but the file says 2.00"),"a sum that is not the file's");
        var notes=FileTableRules.Notes(sums,250,FileTableRules.Seen(4),1,0,true,"03/05",1,0,true,true);
        Expect(notes.Count==8 && notes[0].StartsWith("\u201cAmount\u201d adds up to 11.40") && notes[1].Contains("\u201c03/05\u201d") && notes[2].StartsWith("Only the first part") && notes[6].Contains("all 250"),"what is said about a table: "+String.Join(" | ",notes));
        Expect(FileTableRules.Notes(new List<FileTableRules.Sum>(),3,200,0,0,false,"",0,2,false,false).Count==1 && FileTableRules.Seen(4)==200 && FileTableRules.Seen(24)==100 && FileTableRules.Seen(900)==20,"a plain table has one note");
    }
    // What the home screen offers (ExampleRules.cs): each sentence is taken by the feature it belongs to, and by none that
    // Run (App.cs) asks before it.
    static void Examples(){
        Func<string,string,string> taker=(s,app)=>WalkRules.Goal(s)!=null?"walk":FileTableRules.Match(s,app!=null)?"filetable":TableRules.Fit(s,app)==TableFit.Yes?"table":MailRules.Fit(s,app,"")==MailFit.Yes?"mail":CheckRules.Fit(s,app)==TableFit.Yes?"check":
            DateRules.FromFile(s)?"filedates":DateRules.Fit(s,app)==TableFit.Yes?"dates":FormRules.Fit(s,app)==TableFit.Yes?"form":TidyRules.Match(s)!=null?"tidy":NameRules.Match(s)!=null?"names":ReceiptRules.Match(s)!=null?"receipts":SlideRules.Match(s,app)==SlideAsk.File?"slides":SlideRules.Match(s,app)==SlideAsk.Paper?"paper":FindRules.Match(s,new DateTime(2026,12,23))!=null?"find":WebSearchRules.Match(s,new[]{app})==WebSearchFit.Yes?"web":"task";
        var want=new Dictionary<string,string>{{"Sort my Downloads into folders","tidy"},{"Find the PDF I downloaded yesterday","find"},{"Make a spreadsheet from the receipts in my Downloads","receipts"},{"Rename the scans in my Downloads by what they are","names"},{"Make slides from a PDF","slides"},{"Add the dates in a PDF to my calendar","filedates"},{"Make a study guide from a PDF","paper"},{"Put the table in a PDF into Excel","filetable"},
            {"Put this list in a spreadsheet","table"},{"Add these dates to my calendar","dates"},{"What needs an answer in my mail?","mail"},{"Check this page against a file","check"},{"Does this essay follow the rubric?","check"},{"Fill in this form from my CV","form"},
            {"Walk me through turning on dark mode","walk"},{"Walk me through adding page numbers","walk"},{"Walk me through making a chart","walk"},{"Where do I change the settings?","task"},
            {"Find hotels in Lisbon under $200 a night","web"},{"What does this window show?","task"},{"Open Notepad and write a shopping list","task"}};
        Expect(want.Count==ExampleRules.All.Length,"an example without a check, or the other way round");
        foreach(var a in ExampleRules.All)foreach(string app in new[]{"olk","chrome","WINWORD"}){
            string by=want.ContainsKey(a.Words)?want[a.Words]:"unknown";
            if(by=="mail" && app=="WINWORD")continue;   // it asks for the inbox there
            Expect(taker(a.Words,app)==by,"\""+a.Words+"\" in "+app+" goes to "+taker(a.Words,app)+", not "+by);
        }
        Expect(ExampleRules.Site(null,"",false)==AskSite.Desktop && ExampleRules.Site("winword","a.docx",false)==AskSite.Writing && ExampleRules.Site("EXCEL","",false)==AskSite.Sheet && ExampleRules.Site("notepad","",false)==AskSite.Other &&
            ExampleRules.Site("chrome","Essay - Google Docs - Google Chrome",false)==AskSite.Writing && ExampleRules.Site("msedge","Budget - Google Sheets - Microsoft Edge",false)==AskSite.Sheet &&
            ExampleRules.Site("chrome","Hotels",false)==AskSite.Page && ExampleRules.Site("chrome","Inbox - Gmail",true)==AskSite.Mail,"where a request belongs");
        foreach(AskSite site in Enum.GetValues(typeof(AskSite)))for(int day=0;day<30;day++)foreach(bool acts in new[]{false,true}){
            var two=ExampleRules.Two(site,acts,new DateTime(2026,12,23).AddDays(day));
            Expect(two[0]!=two[1] && two.All(w=>want.ContainsKey(w)) && ExampleRules.All.Any(a=>a.Words==two[0] && a.Sites.Contains(site)) && (acts || two.All(w=>!w.StartsWith("Open Notepad"))),site+" offers "+String.Join(", ",two));
        }
        foreach(var s in new[]{"help","What can you do?","what can you do for me","What can I ask you?","what can i do with this app","show me what you can do","what do you do","show me some examples"})Expect(ExampleRules.Asked(s),"no wish for the list: "+s);
        foreach(var s in new[]{null,"","help me with this form","what can you do about this error","what can I do here","what does this do","show me examples of recursion"})Expect(!ExampleRules.Asked(s),"taken for the list: "+s);
    }
    static int Main(){
        Searches();Tasks();Words();Plans();Mail();Tables();Tidy();Backs();Names();Finds();Receipts();Aloud();CheckFiles();Dates();Walks();Forms();Slides();Examples();FileTables();Drops();
        if(failures==0)Console.WriteLine("web search: "+checks+" checks passed");
        return failures==0?0:1;
    }
}
