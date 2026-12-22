// What Esc, Cancel and the close button do to an open update table, as pure functions of what
// it holds. UpdateEditor.cs calls them and pc/check/interaction runs them on any OS.
static class UpdateLeaving {
    public enum Way {Close, Stay, Ask}

    // Esc in a cell the person has changed since entering it puts the cell back and goes no further.
    public static bool EscEndsCell(string entered,string now){return entered!=now;}

    // decided: the person discarded, the files are saved or the app exits, so nothing is asked.
    // A draft nobody saved is lost with the window even when no cell was touched.
    public static Way On(bool decided,bool saving,bool unsavedDraft,bool edited){
        return decided?Way.Close:saving?Way.Stay:unsavedDraft || edited?Way.Ask:Way.Close;
    }

    public static string Question(bool draft){return draft?"Discard this draft?":"Discard your changes?";}
    public static string Lost(bool draft){return draft?"This draft is not saved. Discarding it removes the table and any edits.":
        "The changes in this table are not saved. The files you saved before stay as they are.";}
}
