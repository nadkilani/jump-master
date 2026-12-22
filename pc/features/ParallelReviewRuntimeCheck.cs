using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Compare files against the packaged worker, with no stand-in for it. The self-test always
// runs from a build that has the runtime, so a missing one is a failure and not a skip.
partial class Desktop {
    async Task Check_ParallelReviewRuntime() {
        if (!File.Exists(Path.Combine(Root, "runtime", "python.exe")))
            throw new Exception("The runtime is missing, so comparing files cannot be checked");
        string folder = Path.GetFullPath(Path.Combine(Path.GetTempPath(), "jm-prr-" + Guid.NewGuid().ToString("N")));
        Directory.CreateDirectory(folder);
        string link = Path.Combine(folder, "linked");
        string real = Path.Combine(folder, "real");
        Directory.CreateDirectory(real);
        Func<string, string, string> write = (name, text) => {
            string path = Path.Combine(real, name);
            File.WriteAllText(path, text, new UTF8Encoding(false));
            return path;
        };
        string before = write("before.txt", "Budget: 1200\nOwner: Sam\n");
        string after = write("after.txt", "Budget: 1450\nOwner: Sam\n");
        string ledger = write("ledger.csv", "account,entry,amount_cents\nrent,june,1250\nTOTAL,,1250\n");
        string summary = write("summary.csv", "account,amount_cents\nrent,1250\nTOTAL,1250\n");
        string other = write("other.csv", "account,amount_cents\nrent,1100\nTOTAL,1100\n");
        string badHeader = write("header.csv", "category,amount\nrent,1250\nTOTAL,1250\n");

        var savedSeam = parallelReviewExecutor;
        try {
            var result = await Task.Run(() => ParallelReviewRunner.RunReal(Root, "revisions", before, after, 30000));
            if (!result.Ok || !result.Parallel || !result.Verified || result.ExitCode != 0 ||
                !result.Review.Contains("Budget: 1200") || !result.Review.Contains("Budget: 1450"))
                throw new Exception("The packaged worker did not compare two files: " + result.Error);

            parallelReviewExecutor = null;
            OpenParallelReview();
            await Settle();
            var panel = parallelReviewPanel;
            Func<string, string, string, Task> compare = async (kind, left, right) => {
                panel.SelectWorkflow(kind);
                panel.SetFilesForCheck(left, right);
                panel.ActionButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                await panel.ActiveTask;
                await Settle();
            };
            await compare("revisions", before, after);
            if (!panel.HasVerifiedResult || !panel.ReviewText.Contains("Budget: 1450") || panel.FormatText != "")
                throw new Exception("The window did not show the packaged worker's review: " + panel.ProblemText);
            await compare("exports", ledger, summary);
            if (!panel.HasVerifiedResult || !panel.ReviewText.Contains("Totals match") ||
                !panel.FormatText.Contains("account,entry,amount_cents"))
                throw new Exception("The window did not check two exports, or does not say their format: " + panel.ProblemText);
            await compare("exports", ledger, other);
            if (!panel.ProblemText.Contains("do not match") || !panel.NoticeText.Contains("Fix the mismatch"))
                throw new Exception("Amounts that differ did not get advice about the mismatch: " + panel.ProblemText);
            await compare("exports", ledger, badHeader);
            if (!panel.ProblemText.Contains("CSV headers") || panel.NoticeText.Contains("mismatch"))
                throw new Exception("A wrong header got advice about a mismatch: " + panel.NoticeText);

            // Links are refused. The tags OneDrive puts on its files and folders are not links.
            if (!ParallelReviewFileStamp.IsLinkTag(0xA000000C) || !ParallelReviewFileStamp.IsLinkTag(0xA0000003) ||
                !ParallelReviewFileStamp.IsLinkTag(0) || ParallelReviewFileStamp.IsLinkTag(0x9000001A) ||
                ParallelReviewFileStamp.IsLinkTag(0x9000601A) || ParallelReviewFileStamp.IsLinkTag(0x9000F01A))
                throw new Exception("Links and cloud files are told apart wrongly");
            string cmd = Path.Combine(Environment.SystemDirectory, "cmd.exe");
            using (var made = Process.Start(new ProcessStartInfo(cmd, "/d /c mklink /J \"" + link + "\" \"" + real + "\"") {
                UseShellExecute = false, CreateNoWindow = true
            })) made.WaitForExit(10000);
            string linked = ParallelReviewRunner.ValidateLocalFile("revisions", Path.Combine(link, "before.txt"), "");
            if (!Directory.Exists(link) || linked == null || !linked.Contains("not a link"))
                throw new Exception("A file behind a junction was not refused: " + linked);

            // Updates and Watch a report use the same rules.
            Func<string, string> update = path => {
                try { return UpdateInput.Load(path).Rows.Count + " rows"; } catch (InvalidDataException e) { return e.Message; }
            };
            Func<string, string> watched = path => new ReportWatch(path).Poll(System.Threading.CancellationToken.None);
            string behind = Path.Combine(link, "summary.csv");
            if (update(summary) != "2 rows" || !watched(summary).StartsWith("Waiting for a second"))
                throw new Exception("A plain file was refused: " + update(summary) + " / " + watched(summary));
            if (!update(behind).Contains("outside linked folders") || !watched(behind).Contains("Linked files"))
                throw new Exception("A table behind a junction was not refused: " + update(behind) + " / " + watched(behind));
            File.SetAttributes(summary, File.GetAttributes(summary) | FileAttributes.Offline);
            if (!update(summary).Contains("Always keep on this device") || !watched(summary).Contains("Always keep on this device"))
                throw new Exception("An online-only table was not refused with what to do: " + update(summary) + " / " + watched(summary));

            File.SetAttributes(after, File.GetAttributes(after) | FileAttributes.Offline);
            string online = ParallelReviewRunner.ValidatePair("revisions", before, after);
            if (online == null || !online.Contains("Always keep on this device"))
                throw new Exception("An online-only file was not refused with what to do: " + online);
        } finally {
            parallelReviewExecutor = savedSeam;
            CloseParallelReview();
            // The junction goes first, so deleting the folder cannot reach through it.
            try { if (Directory.Exists(link)) Directory.Delete(link); } catch (Exception) { }
            try { Directory.Delete(folder, true); } catch (Exception) { }
        }
    }
}
