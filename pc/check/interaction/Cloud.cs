using System;
using System.IO;

static partial class Program {
    // Files kept in OneDrive: every one is a reparse point, and only a link or a file whose contents
    // are not on this PC is refused. Updates, Watch a report and Compare files share these rules.
    static void CheckCloud(){
        foreach(uint tag in new uint[]{0x9000001A,0x9000601A,0x9000F01A})Expect(!ParallelReviewFileStamp.IsLinkTag(tag));
        foreach(uint tag in new uint[]{0xA000000C,0xA0000003,0})Expect(ParallelReviewFileStamp.IsLinkTag(tag));
        foreach(uint there in new uint[]{0x20,0x420,0x80420})Expect(!ParallelReviewFileStamp.IsOnlineOnly(there));   // plain, synced, always kept
        foreach(uint away in new uint[]{0x1000,0x400000,0x501620})Expect(ParallelReviewFileStamp.IsOnlineOnly(away));
        string file=Path.GetTempFileName(), link=file+".link";
        try{
            Expect(!ParallelReviewFileStamp.IsLink(file) && !ParallelReviewFileStamp.IsOnlineOnly(file));
            if(Path.DirectorySeparatorChar=='/'){
                File.CreateSymbolicLink(link,file);
                Expect(ParallelReviewFileStamp.IsLink(link));
            }
        }finally{File.Delete(link);File.Delete(file);}
    }
}
