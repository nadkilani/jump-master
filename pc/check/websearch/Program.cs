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
    static int Main(){
        Searches();Tasks();Words();Plans();Walks();
        if(failures==0)Console.WriteLine("web search: "+checks+" checks passed");
        return failures==0?0:1;
    }
}
