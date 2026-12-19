using System;
using System.Linq;

// A step as the person reads it: "Clicked in Notepad", not "click 640 360". The worker's
// `step` line (a command, src/freefall/commands.py) stays as it is in the test log, the
// task report and the worker's own log; only the activity rows and a desk's tile use these
// words. The worker sends no name for the control a step lands on, so a step names the app,
// as the pointer's label does (LiveRules.PointerLabel). No WPF here: pc/check/live runs the
// cases on any OS.
static class StepWords {
    const int TextMost=40;

    // line: the step. app: the app it lands in ("" for a screen, a desk's page or the demo).
    // planned: a dry run's step, said as what would be done ("Click in Notepad").
    public static string Plain(string line,string app,bool planned){
        line=(line??"").Trim();
        if(line.Length==0)return "";
        int space=line.IndexOf(' ');
        string verb=(space<0?line:line.Substring(0,space)).ToLowerInvariant(), rest=space<0?"":line.Substring(space+1).Trim();
        if(verb=="ink"){
            space=rest.IndexOf(' ');
            verb=(space<0?rest:rest.Substring(0,space)).ToLowerInvariant();rest="";
        }
        bool element=rest.StartsWith("#");
        string[] words=rest.Split((char[])null,StringSplitOptions.RemoveEmptyEntries);
        string done,todo;bool inApp=true;
        switch(verb){
            case "move": case "hover": case "mouse_move": done="Moved the pointer";todo="Move the pointer";break;
            case "click":
                bool right=words.Any(w=>w.Equals("right",StringComparison.OrdinalIgnoreCase));
                bool twice=words.Any(w=>w.Equals("x2",StringComparison.OrdinalIgnoreCase));
                done=twice?"Double-clicked":right?"Right-clicked":"Clicked";todo=twice?"Double-click":right?"Right-click":"Click";break;
            case "rightclick": case "right_click": done="Right-clicked";todo="Right-click";break;
            case "double": case "doubleclick": case "double_click": case "dblclick": done="Double-clicked";todo="Double-click";break;
            case "drag": done="Dragged";todo="Drag";break;
            case "scroll":
                double dy;
                string way=words.Length>=4 && Double.TryParse(words[3],System.Globalization.NumberStyles.Float,System.Globalization.CultureInfo.InvariantCulture,out dy) && dy!=0?(dy>0?" down":" up"):"";
                done="Scrolled"+way;todo="Scroll"+way;break;
            case "type": case "write": case "el_type":
                string text=Typed(element?(words.Length>0?rest.Substring(words[0].Length).Trim():""):rest);
                done="Typed"+text;todo="Type"+text;break;
            case "press": case "key": case "hotkey": case "keypress":
                if(element){done="Clicked";todo="Click";break;}
                done="Pressed "+Keys(rest);todo="Press "+Keys(rest);break;
            case "el_press": done="Clicked";todo="Click";break;
            case "hold":
                done="Held "+Held(rest);todo="Hold "+Held(rest);break;
            case "release":
                string what=rest.Equals("all",StringComparison.OrdinalIgnoreCase)?"every key":Held(rest);
                done="Let go of "+what;todo="Let go of "+what;break;
            case "focus": case "el_focus": done="Moved to a field";todo="Move to a field";break;
            case "open": done="Opened "+Cut(Unquote(rest));todo="Open "+Cut(Unquote(rest));inApp=false;break;
            case "copy": done="Copied part of the screen";todo="Copy part of the screen";inApp=false;break;
            case "inspect": done="Looked closer";todo="Look closer";inApp=false;break;
            case "point":
                int quote=rest.IndexOf('"');
                string label=quote<0?"":" at \u201C"+Cut(Unquote(rest.Substring(quote)))+"\u201D";
                done="Pointed"+label;todo="Point"+label;inApp=false;break;
            case "box": case "highlight": case "circle": case "ellipse": case "line": case "arrow": case "stroke": case "step":
            case "label": case "card": case "text": case "pen": case "marker": case "erase": case "clear":
            case "rect": case "rectangle": case "oval": case "polyline": case "highlighter": case "badge": case "eraser": case "callout":
                done="Marked the screen";todo="Mark the screen";inApp=false;break;
            case "note": done="Made a note";todo="Make a note";inApp=false;break;
            default: done="Took a step";todo="Take a step";break;
        }
        app=(app??"").Trim();
        string said=planned?todo:done;
        return inApp && app.Length>0?said+" in "+app:said;
    }
    // " “hello from Jump Master”", cut when long; "" when there is no text.
    static string Typed(string quoted){
        string text=Unquote(quoted);
        return text.Length==0?"":" \u201C"+Cut(text)+"\u201D";
    }
    static string Unquote(string s){
        s=(s??"").Trim();
        if(s.StartsWith(":"))s=s.Substring(1).Trim();
        if(s.Length>=2 && (s[0]=='"' || s[0]=='\'') && s[s.Length-1]==s[0])s=s.Substring(1,s.Length-2);
        return s.Replace("\\\"","\"").Replace("\\n"," ").Trim();
    }
    static string Cut(string s){
        s=String.Join(" ",(s??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries));
        return s.Length<=TextMost?s:s.Substring(0,TextMost).TrimEnd()+"\u2026";
    }
    // "ctrl+s" -> "Ctrl + S", as printed on the keyboard.
    static string Keys(string combo){
        var keys=(combo??"").Replace(" ","").Split(new[]{'+'},StringSplitOptions.RemoveEmptyEntries);
        return keys.Length==0?"a key":String.Join(" + ",keys.Select(k=>Key(k)));
    }
    static string Held(string rest){
        var words=(rest??"").Split((char[])null,StringSplitOptions.RemoveEmptyEntries);
        if(words.Length==0)return "a key";
        return words[0].Equals("mouse",StringComparison.OrdinalIgnoreCase)?"the mouse button":Key(words[0]);
    }
    static string Key(string k){
        switch(k.ToLowerInvariant()){
            case "ctrl": case "control": return "Ctrl";
            case "esc": case "escape": return "Esc";
            case "win": case "cmd": case "super": case "meta": return "Windows";
            case "pgup": case "pageup": return "Page up";
            case "pgdn": case "pagedown": return "Page down";
            case "backspace": return "Backspace";
            case "forwarddelete": case "del": case "delete": return "Delete";
        }
        return k.Length==0?k:Char.ToUpperInvariant(k[0])+k.Substring(1).ToLowerInvariant();
    }
}

// The cases, run by pc/check/live on any OS and by Check_StepRows in the app.
static class StepWordChecks {
    public static void Run(Action<bool,string> expect){
        Action<string,string,bool,string> want=(line,app,planned,words)=>{
            string got=StepWords.Plain(line,app,planned);
            expect(got==words,"the step \""+line+"\" reads \""+got+"\", want \""+words+"\"");
        };
        want("click 640 360","Notepad",false,"Clicked in Notepad");
        want("click 640 360","",false,"Clicked");
        want("click 640 360","",true,"Click");
        want("move 640 360","",true,"Move the pointer");
        want("type \"hello from Jump Master\"","",true,"Type \u201Chello from Jump Master\u201D");
        want("type #4 \"ann\"","Notepad",false,"Typed \u201Cann\u201D in Notepad");
        want("press #12","Notepad",false,"Clicked in Notepad");
        want("press ctrl+s","Notepad",false,"Pressed Ctrl + S in Notepad");
        want("click 10 20 right","",false,"Right-clicked");
        want("double 10 20","",false,"Double-clicked");
        want("scroll 400 300 0 5","",false,"Scrolled down");
        want("scroll 400 300 0 -5","",false,"Scrolled up");
        want("hold mouse left","",false,"Held the mouse button");
        want("release all","",false,"Let go of every key");
        want("open \"https://example.com/pricing\"","Edge",false,"Opened https://example.com/pricing");
        want("point #3 \"next\"","Notepad",false,"Pointed at \u201Cnext\u201D");
        want("ink box 10 10 50 50","",false,"Marked the screen");
        want("","Notepad",false,"");
        want("type \""+new string('a',60)+"\"","",false,"Typed \u201C"+new string('a',40)+"\u2026\u201D");
        // No step reads as coordinates.
        foreach(var line in new[]{"click 412 318","move 1 2","drag 1 2 3 4","scroll 1 2 3 4","inspect 1 2 3 4","copy 1 2 30 40","frobnicate 12 34"})
            expect(!StepWords.Plain(line,"",false).Any(Char.IsDigit),"the step \""+line+"\" still shows numbers");
    }
}
