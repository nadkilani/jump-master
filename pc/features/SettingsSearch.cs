using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Threading.Tasks;

partial class Desktop {
    double searchOrigin;
    bool filteringSettings;
    // Use stable UI vocabulary only. Never index field values, credentials, notes or app names.
    static string SearchTerms(SettingsSection s){
        if(s.Title==null){
            switch(s.Order){
                case 400:return "Read replies aloud speak output sound windows speech voice answer approval listen";
                case 410:return "Show where Jump Master points pointer marks cursor guide primary screen";
                case 420:return "Start tray sign in startup login launch";
                // Provider-specific rows are shown together with the service selector.
                default:return "";
            }
        }
        switch(s.Title){
            case "Model":return "Service provider key api address server custom local commands offline demo gemini openai chatgpt codex sign in";
            case "Live voice":return "Voice microphone mic sound key api audio realtime gemini openai";
            case "Live voice timing":return "Pause silence barge interrupt headphones turn end of speech semantic";
            case "Speech to text":return "Microphone mic dictate dictation language offline parakeet transcription download";
            case "Shortcut to talk":return "Keyboard hotkey mic microphone";
            case "Shortcut to open the companion":return "Keyboard hotkey floating bar tray";
            case "Full access":return "Permissions administrator admin microphone awake prompts";
            case "Full access, one at a time":return "Permissions administrator admin elevated uac prompts sleep startup sign in tray";
            case "Apps and websites Jump Master never shares":return "Privacy hidden apps websites sites bank browser exclude block screen sharing";
            case "Request privacy":return "Private sensitive secrets redact";
            case "Usage limit":return "Cost budget spend tokens money";
            case "Time limit per task":return "Timeout duration seconds";
            case "Action pace":return "Speed delay wait clicks";
            case "Pinned answers":return "Cards pin reply replies";
            case "Check setup":return "Troubleshoot microphone screen keyboard permissions";
            case "Routines":return "Saved tasks shortcuts";
            case "Updates":return "Version install download";
            default:return "";
        }
    }
    static bool MatchesSetting(SettingsSection section,string[] terms){
        string words=section.Title+" "+section.SearchLabels+" "+SearchTerms(section);
        return terms.All(term=>words.IndexOf(term,StringComparison.OrdinalIgnoreCase)>=0);
    }
    void InitSettingsSearch(){
        Ui.Role(ClearSettingsQuery,Ui.RolePlain);
        SettingsQuery.TextChanged+=delegate{FilterSettings();};
        ClearSettingsQuery.Click+=delegate{ClearSettingsSearch();};
        Prefs.IsVisibleChanged+=delegate{
            if(!Prefs.IsVisible && SettingsQuery.Text.Length>0)SettingsQuery.Clear();
        };
        SettingsQuery.PreviewKeyDown+=(sender,e)=>{
            if((e.Key!=Key.Enter && e.Key!=Key.Down) || Keyboard.Modifiers!=ModifierKeys.None)return;
            e.Handled=true;
            if(e.IsRepeat || !sections.Any(s=>s.View.IsVisible))return;
            // Only move focus. An Enter in search must never press a result or save changes.
            Prefs.MoveFocus(new TraversalRequest(FocusNavigationDirection.First));
        };
    }
    bool ClearSettingsSearch(){
        if(SettingsQuery.Text.Length==0)return false;
        SettingsQuery.Clear();
        if(Prefs.IsVisible)SettingsQuery.Focus();
        return true;
    }
    void FilterSettings(){
        StopSettingsMotion();
        var terms=SettingsQuery.Text.Split((char[])null,StringSplitOptions.RemoveEmptyEntries);
        bool active=terms.Length>0;
        if(active && !filteringSettings)searchOrigin=Prefs.VerticalOffset;
        bool restore=filteringSettings && !active;
        filteringSettings=active;
        int count=0;
        bool model=sections.Any(s=>(s.Title=="Model" || (s.Title==null && s.Order<200)) && MatchesSetting(s,terms));
        foreach(var s in sections){
            bool continuation=s.Title==null && s.Order<200;
            // With no search, More settings decides (features/SettingsMore.cs).
            bool visible=!active?s.Essential || moreSettings:(continuation || s.Title=="Model"?model:MatchesSetting(s,terms));
            s.View.Visibility=Show(visible);
            if(visible && !continuation)count++;
        }
        SettingsPlaceholder.Visibility=Show(SettingsQuery.Text.Length==0);
        SearchSummary.Visibility=Show(active);
        SectionPicker.Visibility=Show(!active);
        if(moreToggle!=null)moreToggle.Visibility=Show(!active);
        NoSettings.Visibility=Show(active && count==0);
        SettingsMatches.Text=!active?"":count==0?"No matches":
            count==1?"1 match":count+" matches";
        if(active)Prefs.ScrollToTop();
        else if(restore && Prefs.IsVisible)Prefs.ScrollToVerticalOffset(searchOrigin);
    }
    async Task Check_SettingsSearch(){
        Edit();await Settle();
        try{
            ScrollSettings(Prefs.ScrollableHeight/2,0);await Settle();
            double start=Prefs.VerticalOffset;
            if(Vendor.SelectedIndex==0 && (Secret.IsVisible || Model.IsVisible))throw new Exception("Unused model fields");
            string original=Instructions.Text;
            Instructions.Text="unique private test string";
            SettingsQuery.Text="unique private test string";await Settle();
            if(sections.Any(s=>s.View.IsVisible) || !SettingsMatches.IsVisible || !Save.IsVisible)
                throw new Exception("Search exposed a field value or hid the footer");
            SettingsQuery.Text="pointer server";await Settle();
            if(!pointerServer.IsVisible)throw new Exception("Missing field caption");
            SettingsQuery.Text="model name";await Settle();
            if(!Vendor.IsVisible)throw new Exception("Missing model caption");
            SettingsQuery.Text="key service";await Settle();
            if(!Vendor.IsVisible)throw new Exception("Service search words");
            SettingsQuery.Text="MIC voice";await Settle();
            if(!sections.Any(s=>s.Title=="Live voice" && s.View.IsVisible) || Model.IsVisible)
                throw new Exception("Search by related words");
            SettingsQuery.Text="pointer marks";await Settle();
            if(!Marks.IsVisible)throw new Exception("Unnamed settings");
            SettingsQuery.Focus();PressEsc(win);
            if(SettingsQuery.Text!="" || !Prefs.IsVisible)throw new Exception("Escape in search");
            await Settle();
            if(Math.Abs(Prefs.VerticalOffset-start)>2 || Instructions.Text!="unique private test string")
                throw new Exception("Search lost position or edits");
            Instructions.Text=original;
            SettingsQuery.Text="nothing matches";
        }finally{ReturnHome();}
        if(filteringSettings || SettingsQuery.Text!="")throw new Exception("Search survived exit");
    }
}
