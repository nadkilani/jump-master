using System;

static partial class Program {
    static void CheckWriting(){
        const string original="Please do not hesitate to call Sam at 15:30.\r\nIn order to join, use https://example.org/abc?x=5 at your earliest convenience.";
        var plan=new PlainWriting(original);
        Expect(PlainWriting.Accepts("Make this less formal.") && !PlainWriting.Accepts("make this less formal and send"));
        Expect(plan.Edits.Length==3 && plan.Result()=="Please call Sam at 15:30.\r\nTo join, use https://example.org/abc?x=5 when you can.");
        plan.Edits[1].Keep=false;
        Expect(plan.Result().Contains("In order to join"));
        foreach(var edit in plan.Edits)edit.Keep=false;
        Expect(plan.Result()==original);
        const string quoted="It's called 'in order to'. Please do not hesitate to call if it's late.";
        Expect(new PlainWriting(quoted).Result()=="It's called 'in order to'. Please call if it's late.");
        const string protectedText="“in order to” \u0060prior to\u0060 In Order To 57 John.Doe@example.com";
        Expect(new PlainWriting(protectedText).Result()==protectedText);
        // A replacement that would break the sentence is not offered.
        foreach(string kept in new[]{"A large number of the guests cancelled.","a large number of\nthese seats","A large number of us left, a large number of whom paid.","A large number of Sam's guests cancelled.",
            "Such a large number of guests came.","The results are in accordance with expectations.","This is not in accordance with the policy.",
            "Run it strictly in accordance with expectations.","They are always in accordance with expectations."})
            Expect(new PlainWriting(kept).Result()==kept);
        Expect(new PlainWriting("A large number of guests cancelled. We saw a large number of theatres.").Result()=="Many guests cancelled. We saw many theatres.");
        Expect(new PlainWriting("In accordance with the policy, leave. He paid in accordance with it.").Result()=="Under the policy, leave. He paid under it.");
    }
}
