using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;

partial class Desktop {
    async Task<string> ProposeNotesAsync(string notes,CancellationToken token){
        token.ThrowIfCancellationRequested();
        var pipe=new TextWorker();
        try{
            using(token.Register(pipe.Stop)){
                string result=await pipe.RunNotes(Path.Combine(Root,"runtime"),notes);
                token.ThrowIfCancellationRequested();
                return result;
            }
        }catch(Exception){
            token.ThrowIfCancellationRequested();
            throw new InvalidOperationException("Couldn’t draft this update. Check your ChatGPT sign-in or try shorter notes.");
        }
    }
}
