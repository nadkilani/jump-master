// What the companion shortcut, the talk shortcut and the tray's "Open companion" do, as a pure
// function of what is open (Native.cs, Summoned). pc/check/voice checks it on any OS.
enum Summon { Nothing, Settings, Start }

static class SummonRules {
    // A review waits for its own answer. Settings can hold unsaved changes, so nothing starts
    // over it: it comes back to the front as it is, wherever its window went.
    public static Summon For(bool settingsOpen,bool reviewing,bool locked){
        if(reviewing)return Summon.Nothing;
        if(!settingsOpen)return Summon.Start;
        return locked?Summon.Nothing:Summon.Settings;
    }
}
