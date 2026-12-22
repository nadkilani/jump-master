using System;
using System.Linq;

// What is decided about a calendar link before it is saved or read. No window, no network and
// no file, so it also runs on Linux (pc/check/due). The link is a secret: whoever has it can
// read the calendar, so no message here repeats it.
static class DueLinkRules {
    public const int Longest=2048;
    public const string About="In Canvas, open Calendar, choose Calendar Feed and copy the link. The private https link of another calendar works too. "+
        "Anyone with the link can read the calendar, so it is kept encrypted on this PC, and nothing from it goes to a model.";
    // What was pasted, without the quotes and spaces around it. Calendar programs write
    // webcal for the same address.
    public static string Clean(string pasted){
        string link=KeyRules.Clean(pasted);
        return link.StartsWith("webcal://",StringComparison.OrdinalIgnoreCase)?"https://"+link.Substring(9):link;
    }
    // Why this cannot be a calendar link, or null. Nothing at all is fine: no link.
    public static string Problem(string link){
        if(String.IsNullOrEmpty(link))return null;
        Uri at;
        bool address=link.Length<=Longest && link.All(c=>c>' ' && c<='~') && Uri.TryCreate(link,UriKind.Absolute,out at) && at.Host!="" && at.UserInfo=="" &&
            (at.Scheme=="https" || at.Scheme=="http");
        if(!address)return "This is not a calendar link. Copy the whole link. It starts with https.";
        return link.StartsWith("https:",StringComparison.OrdinalIgnoreCase)?null:"This link is not secure, so it is not used. Copy the one that starts with https.";
    }
    // The site alone says which calendar it is: the rest of the address is the secret.
    public static string Site(string link){
        Uri at;
        return Uri.TryCreate(link??"",UriKind.Absolute,out at)?at.Host:"";
    }
}
