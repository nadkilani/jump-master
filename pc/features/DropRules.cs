using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

// What a file dropped on the window can become (FileDrop.cs): each offer is a sentence the person could have typed, so
// that a click does the same as the words. No window and no state, so pc/check/websearch runs it on any OS.
static class DropRules {
    public class Offer {public string Label="",Words="";}
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    static readonly string[] Kinds={".pdf",".docx",".jpg",".jpeg",".png",".heic",".webp",".bmp"};   // those the picker shows (CheckFile.cs)
    static readonly Offer Slides=new Offer{Label="Make slides",Words="Make slides from this file"},
        Guide=new Offer{Label="Make a study guide",Words="Make a study guide from this file"},
        Summary=new Offer{Label="Write a one page summary",Words="Write a one page summary of this file"},
        Letter=new Offer{Label="Write a cover letter",Words="Write a cover letter from this file"},
        Table=new Offer{Label="Put its table into Excel",Words="Put the table in this file into Excel"},
        Dates=new Offer{Label="Add its dates to my calendar",Words="Add the dates in this file to my calendar"};
    // Names are written with _ and - between the words.
    static bool Named(string name,string words){return Regex.IsMatch(name,@"(?<![\p{L}])(?:"+words+@")(?![\p{L}])",Plain);}

    // What is wrong with what was dropped, or null.
    public static string Problem(IList<string> files){
        if(files==null || files.Count==0)return "That is no file on this PC. Save it first, then drop the file.";
        if(files.Count>1)return "Drop one file at a time.";
        return Kinds.Any(k=>files[0].EndsWith(k,StringComparison.OrdinalIgnoreCase))?null:"Drop a PDF, a Word file or a picture.";
    }
    // The likely ones for this name first. draft: words in the task field that ask for something of a file.
    // page: the chosen app shows something to compare with or to fill in.
    public static List<Offer> Offers(string name,string draft,bool page){
        var first=Named(name,"cv|c\\.v|resume|r\u00e9sum\u00e9|lebenslauf")?new[]{Letter}:
            Named(name,"syllabus|schedule|itinerary|agenda|calendar|timetable|booking|ticket|e-?ticket|flight|reservation")?new[]{Dates,Table}:
            Named(name,"statement|invoice|price ?list|prices|bill|receipt|transactions|expenses|budget|inventory|order")?new[]{Table}:new Offer[0];
        var all=first.Concat(new[]{Slides,Guide,Summary,Table,Dates}).Distinct().ToList();
        if(page){
            all.Add(new Offer{Label="Fill in the form on the screen from it",Words="Fill in this form from this file"});
            all.Add(new Offer{Label="Check the screen against it",Words="Check this page against this file"});
        }
        if(!String.IsNullOrWhiteSpace(draft))all.Insert(0,new Offer{Label="\u201c"+draft.Trim()+"\u201d",Words=draft.Trim()});
        return all;
    }
}
