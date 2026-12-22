// Why an update cannot start or save now, in words, or null when it can. The first reason that holds
// is the one said, so the words name what the person can wait for or end.
static class UpdateWait {
    public const string Busy="Wait for the current task or review to finish, then try again.";

    public static string Words(bool live,bool paused,bool busy,bool desks,bool editing,bool handsFree){
        return live?"Live is on. Stop it, then try again.":
            paused?"A task is paused. Resume or stop it, then try again.":
            busy?Busy:
            desks?"Wait for every desk to finish, then try again.":
            editing?"An update is open. Save or close it, then try again.":
            handsFree?"Hands-free is on. End it in the companion, then try again.":null;
    }
}
