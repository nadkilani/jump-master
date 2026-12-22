using System;
using System.Text.RegularExpressions;

// "What is due this week?" as typed on the home screen with a link saved: only these words, so any other task
// stays a task.
static class DueCommand {
    static readonly Regex Words=new Regex(
        @"\A(?:please )?(?:(?:(?:show|tell) me )?what(?:['\u2019]?s| is| do I have| homework is| assignments are) due(?: today| tomorrow| this week| next)?|due (?:today|tomorrow|this week))(?: please)?[.!?]?\z",
        RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
    public static bool Matches(string text){
        if(text==null || text.Length>200)return false;
        string clean=String.Join(" ",text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        return clean.Length<=80 && Words.IsMatch(clean);
    }
}
