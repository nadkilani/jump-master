static partial class Program {
    // A button that cannot start an update now names the reason that is true.
    static void CheckWaiting(){
        Expect(UpdateWait.Words(false,false,false,false,false,false)==null);
        // While Live is on or a task is paused the app also counts as busy: the words name what to end.
        Expect(UpdateWait.Words(true,false,true,false,false,false).Contains("Live"));
        Expect(UpdateWait.Words(false,true,true,false,false,false).Contains("paused"));
        Expect(UpdateWait.Words(false,false,true,true,true,true)==UpdateWait.Busy);
        Expect(UpdateWait.Words(false,false,false,true,false,false).Contains("every desk"));
        Expect(UpdateWait.Words(false,false,false,false,true,false).Contains("Save or close"));
        string handsFree=UpdateWait.Words(false,false,false,false,false,true);
        Expect(handsFree.Contains("Hands-free") && !handsFree.Contains("task"));
    }
}
