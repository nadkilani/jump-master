using System;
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
        var told=new System.Collections.Generic.HashSet<string>();
        Action<MailFit,string,string,string[]> all=(want,app,title,sentences)=>{
            foreach(var s in sentences){
                var got=MailRules.Fit(s,app,title);
                if(got!=want && !told.Add(s+want))continue;   // once for each sentence is enough
                Expect(got==want,"\""+s+"\" in "+(app??"no app")+" ("+title+") is "+got+", want "+want);
            }
        };
        var named=new[]{
            "Which emails are still open for me to answer?","What do I have to do about my emails today?","Does any email need my attention?","Any mail waiting?","Is anyone in my inbox expecting an answer?",
            "Which of the emails on screen need an answer?","What needs a reply in this inbox?","Please go through my mail and tell me who is waiting for an answer","Can you see which emails I still need to answer?",
            "Pull up the emails that need a reply","What in my mail is urgent","Who am I keeping waiting in my inbox?","I need the list of emails that need answers","Could you check whether any emails need a reply?",
            "What should I answer first in my inbox?","Which emails have questions for me?","Emails needing my answer","Are there any unanswered mails left?","Help me see which emails need answering","Find the emails I still need to answer",
            "Which mail needs an answer the soonest?","Who's waiting on me in Outlook?","What did I miss by email since yesterday?","Show me what needs a reply in my Outlook inbox",
            "Which of my emails should I respond to first?","Is there any mail I still have to reply to?","Who emailed me and is still waiting?","Do I need to answer anything in my inbox?","What emails did I forget to answer?",
            "Look through my mail and find what I need to reply to","Any mail that needs a response today?","Did I forget to reply to someone in Outlook?","Which mails are waiting on my answer","Tell me what's important in my inbox right now",
            "Are there any emails that need me to do something?","What's urgent in Gmail?","Who wants something from me in my inbox?","I've been away, what did I miss in my email?","Emails to answer","What did I miss in Outlook while I was out?",
            "show emails needing a response","What do I need to follow up on in my inbox?","which people in my inbox need an answer","Give me a list of emails I need to reply to","Has anyone emailed me a question I haven't answered?",
            "What mail should I deal with first?","Is there an email I need to answer today?","who should I write back to in my inbox","What replies do I owe in Gmail?","inbox: what needs an answer?","What do I need to reply to in my email today?",
            "Are there emails I haven't responded to?","Which emails are asking me for something?","Anything in Outlook I should take care of?","Who have I not written back to in my mail?","Can you tell me which emails require a reply?",
            "Which of these emails need an answer?","Did anybody email me something urgent?","Is there anything waiting for my reply in Gmail?","I just got back from vacation, what's important in my inbox?","what's the most urgent email I have",
            "Which unread emails need a response?","who needs to hear back from me in Outlook","what mail needs me","any emails that I need to act on?","What did I miss in my Gmail?","Does anything in my inbox need an answer?",
            "Which messages in Outlook need a reply?","Please check Outlook for emails I have to answer","What emails are people waiting for me to answer","Give me the emails that need my reply","Any important mail?",
            "do I have to reply to anyone in my inbox","Show which mails still need an answer","I need to know what emails I have to answer today",
            "which emails need a reply","Which emails need an answer?","which mails need answering","What mails need a response?","what e-mails need to be answered today",
            "which emails do I need to answer","what mails should I reply to","What did I miss in my mail?","what did I miss in my inbox","please which emails need a reply","who needs an answer in my mail","what needs a reply in Gmail now?",
            "Do I have any emails to answer?","any emails I should reply to?","did I miss any important emails?","is there anything urgent in my inbox","anything in my inbox that needs my attention?","who is waiting for a reply in my mailbox",
            "show me the emails I haven't answered","can you check my inbox for anything I need to answer","check my email and tell me what needs a response","go through my inbox and tell me who needs a reply","list unanswered emails",
            "what emails am I supposed to respond to","which emails are still waiting for an answer from me","are there emails waiting for my reply?","tell me which mails want an answer from me","who do I need to get back to in my inbox?",
            "what's new in my inbox","catch me up on my email","anyone in Outlook waiting to hear from me?","which emails haven't I replied to yet","unanswered emails please","do any emails need a reply today","Hey, what in my inbox needs a reply?",
            "I want to know which emails need an answer","what emails require action","have I missed anything in Outlook today","who still needs an answer by email from me","Could you look through my inbox for emails that need a reply?","what's waiting on me in my inbox","who's expecting a reply from me by email?","what should I respond to in my email","any emails I'm behind on?","which mails can't wait","is anything pending in my mailbox",
            "do I owe anyone an email?","what do people want from me in my mail","anything time sensitive in my inbox?","messages in my inbox that need a reply","take a look at my inbox and tell me what's urgent","which emails need a reply by Friday","what have I not answered in my mail",
            "what in Gmail needs my attention","are any emails overdue for a response","emails that need answering","see if any mails need a reply","is anyone waiting for an email back from me"};
        var open=new[]{"what needs an answer","What needs an answer?","  what  needs a reply today ","who needs an answer","what needs answering please","Who is waiting for a reply from me?","who is waiting for an answer"};
        var others=new[]{
            "Which email client is the best for urgent work","What do I need to do to add a mailbox in Outlook","Show me how to see unanswered emails","Is there a way to answer mails faster in Gmail","Do I need to restart Outlook",
            "Can you respond to the urgent mails for me","Check the attachment in the important mail","Go to Gmail and reply to the pending ones","What does Omar want in his email","Who is waiting for the elevator","Tell Jane I missed her email",
            "Please find Omar's email and answer it","Reschedule the meeting in Outlook with Jane","Is my mail important to them","What are the urgent care hours in my email","Star the emails that need a reply",
            "Move the emails that need a reply to a folder","Put the unanswered emails in a list in Word","Remind me to check my inbox for urgent mail at 5","Which emails need a reply, and answer them for me",
            "Look at my inbox and tell Omar what is urgent","Let me know in Teams which emails need an answer","What is new in the latest version of Outlook","Do my important emails sync to my phone",
            "Reply to the important email from my boss","Open the email that needs a reply","Which emails need a reply? Draft them","Get back to Jane by email","Find the missing attachment in my email",
            "Tell Omar by email that the meeting is important","Show me the inbox","List my emails","Add an important flag to my last email","Check my email settings","Do I have Outlook installed","What is my email signature",
            "Give me the email address of someone who can answer","Write down which emails need an answer in Notepad","Who invented email","What does an important email look like","Is there an answer key in the document",
            "Look in my inbox for the invoice from Acme","Please answer the mail and send it","Copy the urgent emails into a spreadsheet","Tell me how many emails I have","Show the email I need to answer in a new window",
            "What time does the mail need to be picked up","Did the mail arrive","Is email down","Which emails need a reply and which need a file attached? Put them in Excel","Go through my inbox and unsubscribe me from newsletters",
            "Check my mail and accept the invitation","Go to my inbox and answer every urgent email","Go through my emails and reply to the urgent ones","Can you get back to the client by email","Look at my inbox and clear the pending ones",
            "Answer the emails I missed","Accept the meeting in Outlook","Which button do I press to reply in Outlook","Show me where the reply button is in Gmail","What is the most important setting in Outlook",
            "Look up the important dates in Outlook calendar","Check that my email to Jane went out","What is the email from Omar about","Is the urgent mail from the bank real","Read the urgent email aloud","Give Jane access to my inbox",
            "Look at the first email and tell me what it needs","Show me my sent emails","Email me what I missed in the meeting","Which mail did Jane reply to","Can you email everyone who still needs to answer the survey",
            "Go through my inbox and archive everything I missed","What emails did I get from Acme today","Did my email get a reply","Tell me when I get an important email","List the attachments in my important emails",
            "What are the most important rules for a polite email","Is there a reply to my mail about the budget","Take me to my inbox","Show me important emails in a new tab",
            "","what","answer","what needs an answer in question 4","write an answer to the newest mail","reply to Jane","draft a reply to the first email","send the mail","open my mail","delete the emails that need a reply",
            "which messages need a reply","what messages do I need to answer","what needs a reply and then send it","which emails need a reply? answer them","what is due this week","what did I miss","what did I miss in class","show me the reply button","point to Reply","list controls","mark all as read","find the mail from Jane",
            "who is Jane","what is the answer","which emails need a reply from Jane","summarize this email","reply to all my emails","answer my important emails","how do I reply to all in Outlook","turn off reply notifications in Gmail","what does this email want from me","write a reply to the last email","find important emails about the budget",
            "open Outlook and answer the urgent email","set up an out of office reply in Outlook","mark urgent emails as read","does this email need an answer","is my email address correct","what is my Gmail password","who emailed me","any emails from Omar that need a reply",
            "show me how to answer emails in Gmail","move important emails to a folder","delete emails I missed","check my inbox then reply to Jane","what's in my inbox","is Outlook open","create a rule for important mail in Outlook","email Jane that I missed the meeting","what's new in Outlook 2024","did Jane reply to my email","check whether Omar answered my mail","is my Outlook app missing an update","what is a mail merge","who is the owner of the mail server","please email me the urgent file","check for updates in Outlook","mail Omar the important plan","can you answer the urgent emails","change the important label in Gmail",
            "check the spelling of my email","sort my inbox by important first","sign in to Outlook","what do I need to install Outlook","forward everything that needs an answer to Sam"};
        string[] mail={"Inbox (3) - sam@example.com - Gmail - Google Chrome","Mail - Sam Lee - Outlook - Profile 1 - Microsoft\u200b Edge","Inbox - sam@example.com - Gmail and 3 more pages - Personal - Microsoft Edge","(2) Inbox | sam@example.com | Proton Mail \u2014 Mozilla Firefox"};
        string[] pages={"","World Economic Outlook - Google Chrome","IMF - World Economic Outlook - Google Chrome","Calendar - Sam Lee - Outlook - Google Chrome","Sent Mail - sam@example.com - Gmail - Google Chrome","Quiz 4 - Canvas - Google Chrome","Inbox zero: a guide to mail - Google Chrome","Outlook for 2027 - Daily Mail - Google Chrome"};
        foreach(string app in new[]{"olk","OUTLOOK","thunderbird","HxOutlook"}){all(MailFit.Yes,app,"",named);all(MailFit.Yes,app,"",open);all(MailFit.No,app,"",others);}
        foreach(string app in new[]{"chrome","msedge","firefox"}){
            foreach(string title in mail){all(MailFit.Yes,app,title,named);all(MailFit.Yes,app,title,open);all(MailFit.No,app,title,others);}
            foreach(string title in pages){all(MailFit.Yes,app,title,named);all(MailFit.No,app,title,open);all(MailFit.No,app,title,others);}
        }
        foreach(string app in new[]{null,"","notepad","slack","ms-teams","WhatsApp"}){all(MailFit.Share,app,mail[0],named);all(MailFit.No,app,mail[0],open);all(MailFit.No,app,mail[0],others);}
        All(WebSearchFit.No,named);All(WebSearchFit.No,open);
        Expect(MailRules.Fit(new string('a',5000),"olk","")==MailFit.No && MailRules.Fit(null,"olk","")==MailFit.No,"a long text or none is taken");
        Expect(MailRules.Read(14)=="Read 14 messages that were on the screen. Older ones were not read, and no mail was opened." && MailRules.Read(1).StartsWith("Read 1 message that was "),"the count is said wrongly");
        Expect(MailRules.Gaps(false,0,false,false).Count==0 && MailRules.Gaps(true,2,true,true).Count==4,"a gap is not said, or said without one");
        Expect(MailRules.None(3,true).StartsWith("None of these 3") && !MailRules.None(3,false).Contains("None"),"a partial reading sounds complete");
    }
    static int Main(){
        Searches();Tasks();Words();Plans();Mail();
        if(failures==0)Console.WriteLine("web search: "+checks+" checks passed");
        return failures==0?0:1;
    }
}
