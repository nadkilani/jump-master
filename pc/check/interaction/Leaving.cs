static partial class Program {
    // Leaving an open update table: Esc in a cell, and what is asked before the window closes.
    static void CheckLeaving(){
        Expect(UpdateLeaving.EscEndsCell("85%","9") && UpdateLeaving.EscEndsCell("85%","") && UpdateLeaving.EscEndsCell("","9"));
        Expect(!UpdateLeaving.EscEndsCell("85%","85%") && !UpdateLeaving.EscEndsCell("",""));
        foreach(bool draft in new[]{false,true})foreach(bool edited in new[]{false,true}){
            Expect(UpdateLeaving.On(false,false,draft,edited)==(draft || edited?UpdateLeaving.Way.Ask:UpdateLeaving.Way.Close));
            Expect(UpdateLeaving.On(false,true,draft,edited)==UpdateLeaving.Way.Stay);
            // The app's exit and a finished save never wait for an answer.
            foreach(bool saving in new[]{false,true})Expect(UpdateLeaving.On(true,saving,draft,edited)==UpdateLeaving.Way.Close);
        }
        Expect(UpdateLeaving.Question(true).Contains("draft") && UpdateLeaving.Lost(true).Contains("not saved") && UpdateLeaving.Lost(false).Contains("not saved"));
    }
}
