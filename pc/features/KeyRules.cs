using System;
using System.Collections.Generic;

// What is decided about a service key before anything is sent or saved. Pure: no window,
// no network and no file, so it also runs on Linux (pc/check/keys, pc/tests/test_key_rules.py).
// The first screen (FirstKey.cs) and Settings (Settings.cs) ask here. Numbers are the
// services' places in App.cs Names. No text made here holds any part of a key.
static class KeyRules {
    const int Gemini=3;
    public const string NotPlain="This key holds a character that no key has, such as a curly quote. Copy the key again and paste it here.";

    // A key as the service gave it: without the quotes, spaces and line breaks that a mail,
    // a chat or a settings file puts around it. What is inside the key stays as it is.
    public static string Clean(string raw){
        string k=raw??"";
        int from=0,to=k.Length;
        while(from<to && Around(k[from]))from++;
        while(to>from && Around(k[to-1]))to--;
        return k.Substring(from,to-from);
    }
    // Straight and curly quotes, a backtick, and what shows as a space or as nothing.
    static bool Around(char c){
        return Char.IsWhiteSpace(c) || "\"'`\u201C\u201D\u201E\u2018\u2019\u201A\u00AB\u00BB\u200B\uFEFF".IndexOf(c)>=0;
    }
    // Only plain ASCII can go in a request's key header: anything else fails there with a coding error.
    public static bool Plain(string key){
        foreach(char c in key??"")if(c<' ' || c>'~')return false;
        return true;
    }

    // Unambiguous API key prefixes: pasting a key for another service switches to it
    // automatically instead of failing with a 401 on the user's first task.
    // Bare "sk-" is intentionally not matched (shared by DeepSeek and custom servers).
    public static int Vendor(string raw){
        string k=Clean(raw);
        if(k.Length<20)return -1;
        if(k.StartsWith("AIza",StringComparison.Ordinal) && k.Length>=30)return 3;        // Google Gemini
        if(k.StartsWith("AQ.",StringComparison.Ordinal))return 3;                         // Google Gemini, keys made since 28 May 2026
        if(k.StartsWith("sk-ant-",StringComparison.Ordinal))return 2;                     // Anthropic
        if(k.StartsWith("sk-or-v1-",StringComparison.Ordinal))return 4;                   // OpenRouter
        if(k.StartsWith("sk-proj-",StringComparison.Ordinal) || k.StartsWith("sk-svcacct-",StringComparison.Ordinal))return 1; // OpenAI
        if(k.StartsWith("vck_",StringComparison.Ordinal))return 9;                        // Vercel AI Gateway
        return -1;
    }
    // The key names a service, and it is not Gemini: the first screen must not send it to Google.
    public static bool ForAnother(string key){
        int v=Vendor(key);
        return v>0 && v!=Gemini;
    }
    // Why the first screen does not send this key to Google, or null when it may. A shape
    // nobody knows may: only Google can say whether it is a Gemini key. Keys that start "sk-"
    // (OpenAI's older ones, DeepSeek) or "gsk_" (Groq) are never Gemini's, but not one service's
    // either, so the person chooses the service.
    public static string NotForGoogle(string key,string[] names){
        if(!Plain(Clean(key)))return NotPlain;
        string k=Clean(key);
        if(!ForAnother(k) && (k.StartsWith("sk-",StringComparison.Ordinal) || k.StartsWith("gsk_",StringComparison.Ordinal)))
            return "This is not a Google Gemini key. It was not sent. To add it, press the link below, choose its service and paste the key there.";
        return ForAnother(key)?"This key is for "+names[Vendor(key)]+", not Google Gemini. It was not sent. To add it, press the link below: Use another service.":null;
    }
    // After Google accepted the key: the status line, and the row that stays on the home screen
    // when the key could not be saved (null when it was). It works until the app closes.
    public static string SavedStatus(bool saved){return saved?"Key saved on this PC":"Key not saved";}
    public static string NotSaved(bool saved){
        return saved?null:"Your key works, but it was not saved. It is gone when you close Jump Master. The disk may be full, or the settings file read-only. Fix that, then save in Settings.";
    }
}

// Where the short text of Test model connection goes, said before it is pressed (SetupCheck.cs).
static class ModelTestRules {
    // Ollama and LM Studio only. A custom server may be on this PC or not, so nothing is claimed.
    public static bool OnThisPc(int v){return v==5 || v==6;}
    public static string Note(int v,string[] names){
        if(v<0)return "";
        if(v==0)return "Test model connection runs the offline demo. Nothing leaves this PC.";
        if(v==7)return "Local commands use no model.";
        string sends="Test model connection sends one short text message to "+(v==10?"your custom server":names[v]);
        return OnThisPc(v)?sends+" on this PC, with no screenshot.":sends+", with no screenshot. It may use a few tokens.";
    }
}

// What Settings holds for every model service from opening to Save or Cancel. Its fields show
// one service at a time, so what was typed for another waits here, each service with its own
// model name, key and address. Settings.cs drops this when Settings closes.
class UnsavedServices {
    public readonly string[] Models, Keys, Addresses;
    readonly string[] savedModels, savedKeys, savedAddresses;
    // The service for tasks, as the person chose it, and the one whose fields are shown. They
    // differ only after Save showed another service that has a problem.
    public int Chosen, Shown;
    public UnsavedServices(int chosen,string[] models,string[] keys,string[] addresses){
        Chosen=Shown=chosen;
        savedModels=models;savedKeys=keys;savedAddresses=addresses;
        Models=(string[])models.Clone();Keys=(string[])keys.Clone();Addresses=(string[])addresses.Clone();
    }
    public bool Changed(int v){
        return (Models[v]??"")!=(savedModels[v]??"") || (Keys[v]??"")!=(savedKeys[v]??"") || (Addresses[v]??"")!=(savedAddresses[v]??"");
    }
    // The services a save writes: the chosen one first, then every other that was changed.
    public List<int> ToSave(){
        var list=new List<int>{Chosen};
        for(int v=0;v<Keys.Length;v++)if(v!=Chosen && Changed(v))list.Add(v);
        return list;
    }
    // The service list moved to v. Save says so first (Shown=v), so what is left is a choice.
    public void Selected(int v){
        if(v!=Shown)Chosen=v;
        Shown=v;
    }
    // While they differ: which service tasks will use, and how to use the shown one. "" otherwise.
    public string TasksNote(string[] names){
        return Chosen==Shown?"":"Your tasks will use "+names[Chosen]+". To use "+names[Shown]+" for them, press the button below. ";
    }
    // The person takes the shown service for tasks: it is in the list already, so the list cannot say it.
    public void UseShown(){Chosen=Shown;}
    // A problem at a service that is not the chosen one names it, and says which one tasks will use.
    public string Problem(int v,string message,string[] names){
        return v==Chosen?message:message+" This is for "+names[v]+". Your tasks will use "+names[Chosen]+".";
    }
    // The address typed for service v. True when it is another one: a key in the field was for the one before,
    // also when the saved address is put back. normal: how two spellings of one address are made the same.
    public bool Readdressed(int v,string address,Func<string,string> normal){
        string was=normal(Addresses[v]);
        Addresses[v]=address;
        return normal(address)!=was;
    }
    // A key typed or pasted at one service turned out to be another's: it moves there. When it
    // was typed letter by letter its beginning was held for the first service, which gets its
    // saved key back. A whole key that was typed there before stays.
    public void Move(int from,int to,string key){
        if(key.StartsWith(Keys[from]??"",StringComparison.Ordinal))Keys[from]=savedKeys[from];
        Keys[to]=key;
    }
}
