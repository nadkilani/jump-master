using System;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

partial class Desktop {
    Task Check_ParallelReviewWhitespace() {
        var json = new JavaScriptSerializer();
        foreach (string suffix in new[] { "  ", "\t", "\n  " }) {
            string review = "1 changed section\n\nBefore · line 1\nHeading\n\nAfter · line 1\nHeading" + suffix;
            string reply = json.Serialize(new { version = 1, ok = true, parallel = true, verified = true, review });
            var result = ParallelReviewRunner.ParseResponse(Encoding.UTF8.GetBytes(reply + "\n"), false, 0);
            if (!result.Ok || result.Review != review)
                throw new Exception("Comparison lost whitespace at the end of the review");
        }
        return Task.FromResult(true);
    }
}
