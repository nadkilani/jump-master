using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

// Only the selected table is read. Source values are text, never locations to open.
static class UpdateInput {
    const int MaxRows=20, MaxFacts=6;
    public const int MaxChars=32000;
    const string LocalFile="Choose a CSV or TSV file saved on this PC outside linked folders.";

    public static DeskSheet.Table Load(string path){
        string text;
        try{
            text=ReadLocal(path);
        }catch(InvalidDataException){throw;}
        catch(DecoderFallbackException){throw new InvalidDataException("Save the table as UTF-8 and try again.");}
        catch(ArgumentException){throw new InvalidDataException(LocalFile);}
        catch(NotSupportedException){throw new InvalidDataException(LocalFile);}
        catch(UnauthorizedAccessException){throw new InvalidDataException("Choose a file you can read on this PC.");}
        catch(IOException){throw new InvalidDataException("Close the file and choose a local copy you can read.");}

        if(DeskFiles.Clean(text)!=text)throw new InvalidDataException("Remove control characters and save as UTF-8.");
        return FromFile(text,path.EndsWith(".tsv",StringComparison.OrdinalIgnoreCase));
    }

    public static DeskSheet.Table FromFile(string text,bool tsv){
        return Build(text,Separator(text,tsv),"Imported from a local file");
    }

    // Excel writes CSV with semicolons where a comma is the decimal mark. The headings say which mark parts
    // the columns: the only one they use, or the only one with no space after it while every other has one
    // ("Region;Revenue, EUR"), at most once in each heading it parts. A wrong guess would move figures between columns, so anything else is refused.
    static char Separator(string text,bool tsv){
        const string marks=",;\t";
        int[] tight=new int[marks.Length], spaced=new int[marks.Length];
        bool quoted=false;
        for(int i=0;i<text.Length;i++){
            if(text[i]=='"')quoted=!quoted;
            if(quoted)continue;
            if(text[i]=='\r' || text[i]=='\n')break;
            int mark=marks.IndexOf(text[i]);
            if(mark<0)continue;
            if(i+1<text.Length && Char.IsSeparator(text[i+1]))spaced[mark]++;
            else tight[mark]++;
        }
        var used=Enumerable.Range(0,marks.Length).Where(m=>tight[m]+spaced[m]>0).ToList();
        if(used.Count==0 || (tsv && used.Contains(2)))return tsv?'\t':',';
        if(used.Count==1)return marks[used[0]];
        var plain=used.Where(m=>spaced[m]==0).ToList();
        if(plain.Count==1 && used.All(m=>m==plain[0] || (tight[m]==0 && spaced[m]<=tight[plain[0]])))return marks[plain[0]];
        throw new InvalidDataException("The headings mix commas, semicolons or tabs, so the columns are not clear. "+
            "Put quotation marks around each heading and cell that contains one, or save the table as TSV.");
    }

    public static DeskSheet.Table LoadPasted(string text){
        if(String.IsNullOrWhiteSpace(text))throw new InvalidDataException("Paste a table with a header and at least 1 item.");
        if(text.Length>MaxChars)throw new InvalidDataException("Paste up to 32,000 characters.");
        if(DeskFiles.Clean(text)!=text)throw new InvalidDataException("Remove control characters from the pasted cells and try again.");
        return Build(text,'\t',"Pasted from a table");
    }

    static DeskSheet.Table Build(string text,char separator,string outcome){
        var rows=Parse(text,separator);
        if(rows.Count<2)throw new InvalidDataException("Include a header and at least 1 item.");
        var header=rows[0];
        var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var facts=new List<int>();
        int source=-1, notes=-1;
        for(int i=0;i<header.Length;i++){
            string name=header[i].Trim();
            if(name=="" || !names.Add(name))throw new InvalidDataException("Give every column a different name.");
            if(header[i].Length>DeskSheet.ColumnChars || header[i].IndexOfAny(new[]{'\r','\n','\t'})>=0)
                throw new InvalidDataException("Keep each heading on 1 line with up to "+DeskSheet.ColumnChars+" characters.");
            if(name.Equals("Outcome",StringComparison.OrdinalIgnoreCase) || (i==0 &&
                (name.Equals(DeskSheet.SourceName,StringComparison.OrdinalIgnoreCase) || name.Equals("Notes",StringComparison.OrdinalIgnoreCase))))
                throw new InvalidDataException("Rename column "+(i+1)+". The output already includes source, notes and outcome.");
            if(i==0)continue;
            if(name.Equals(DeskSheet.SourceName,StringComparison.OrdinalIgnoreCase))source=i;
            else if(name.Equals("Notes",StringComparison.OrdinalIgnoreCase))notes=i;
            else facts.Add(i);
        }
        if(facts.Count<1 || facts.Count>MaxFacts)
            throw new InvalidDataException("After the item column, include 1 to "+MaxFacts+" facts. Source and notes are optional.");

        var table=new DeskSheet.Table{ItemHeading=header[0], FromFile=true, Columns=facts.Select(i=>header[i]).ToArray()};
        for(int r=1;r<rows.Count;r++){
            var fields=rows[r];
            if(fields.Length!=header.Length)
                throw new InvalidDataException("Row "+(r+1)+" needs "+header.Length+" columns to match the header."+
                    (separator==';'?" The headings use semicolons between columns.":""));
            if(String.IsNullOrWhiteSpace(fields[0]))
                throw new InvalidDataException("Add an item in the first column of row "+(r+1)+".");
            // Keep each value whole on the item's detail slide.
            for(int i=0;i<fields.Length;i++){
                int limit=i==0?90:i==source?1200:i==notes?320:260;
                if(fields[i].Length>limit)
                    throw new InvalidDataException("Shorten row "+(r+1)+", column "+(i+1)+" to "+limit+" characters for the slide.");
            }
            table.Rows.Add(new DeskSheet.Row{
                Item=fields[0], Cells=facts.Select(i=>fields[i]).ToArray(),
                Source=source<0?"":fields[source], Notes=notes<0?"":fields[notes],
                Outcome=outcome, Finished=true
            });
        }
        return table;
    }

    static string ReadLocal(string path){
        if(String.IsNullOrEmpty(path) || path.Length<4 || path[1]!=':' || path[2]!='\\' ||
            path.IndexOf(':',2)>=0 || Path.GetFullPath(path)!=path ||
            !(path.EndsWith(".csv",StringComparison.OrdinalIgnoreCase) || path.EndsWith(".tsv",StringComparison.OrdinalIgnoreCase)) ||
            new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed)
            throw new InvalidDataException(LocalFile);
        // Check ancestors first, before touching a child through a possible junction.
        string current=Path.GetPathRoot(path);
        foreach(string part in path.Substring(current.Length).Split('\\')){
            current=Path.Combine(current,part);
            var flags=File.GetAttributes(current);
            if(ParallelReviewFileStamp.IsLink(current) || (flags&FileAttributes.Device)!=0 ||
                (current==path && (flags&FileAttributes.Directory)!=0))throw new InvalidDataException(LocalFile);
        }
        if(ParallelReviewFileStamp.IsOnlineOnly(path))throw new InvalidDataException(OnlineOnlyException.Words);
        using(var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
            LocalText.Identity(file,path);
            try{return LocalText.Decode(LocalText.Bytes(file));}
            catch(IOException){throw new InvalidDataException("Use a UTF-8 table of up to 32,000 characters without null characters.");}
        }
    }

    static List<string[]> Parse(string text,char separator){
        var rows=new List<string[]>();
        var row=new List<string>();
        var field=new StringBuilder();
        bool quoted=false, closed=false;
        for(int i=0;i<=text.Length;i++){
            bool end=i==text.Length;
            char c=end?'\n':text[i];
            if(quoted){
                if(end)throw new InvalidDataException("Close the quotation marks in row "+(rows.Count+1)+".");
                if(c!='"')field.Append(c);
                else if(i+1<text.Length && text[i+1]=='"'){field.Append('"');i++;}
                else{quoted=false;closed=true;}
            }else if(c==separator || c=='\r' || c=='\n'){
                if(end && row.Count==0 && field.Length==0 && !closed)break;
                row.Add(field.ToString());
                field.Clear();
                closed=false;
                if(row.Count>MaxFacts+3)throw new InvalidDataException("Use 1 item column, up to "+MaxFacts+" facts and optional source and notes.");
                if(c==separator)continue;
                if(c=='\r' && i+1<text.Length && text[i+1]=='\n')i++;
                if(rows.Count>MaxRows)throw new InvalidDataException("Choose up to "+MaxRows+" items for the slides.");
                rows.Add(row.ToArray());
                row.Clear();
            }else if(closed || (c=='"' && field.Length!=0)){
                throw new InvalidDataException("Check quotation marks in row "+(rows.Count+1)+". Double any quote inside a quoted cell.");
            }else if(c=='"')quoted=true;
            else field.Append(c);
        }
        return rows;
    }
}
