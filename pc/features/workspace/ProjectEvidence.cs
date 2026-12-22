using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Packaging;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Xml;

// One in-memory index per operation. Read only known parts. Never fetch
// external relationships, execute a macro, or refresh a formula.
sealed class ProjectEvidence {
    public sealed class Passage {
        public string File,Place,Text,FullText;
        public string Citation{get{return File+"  /  "+Place;}}
    }
    public sealed class Cell {
        public string Address,Value,Formula,Kind;
        // Uncut, for telling one version from the next: Value and Formula stop after a few hundred characters.
        public string FullValue,FullFormula;
        public int Row;
        public bool Hidden;
    }
    public sealed class Sheet {
        public string File,Name;
        public List<Cell> Cells=new List<Cell>();
    }
    public List<Passage> Lines=new List<Passage>();
    public List<Sheet> Sheets=new List<Sheet>();
    public List<string> Skipped=new List<string>();
    public HashSet<string> Partial=new HashSet<string>();
    readonly CancellationToken stop;
    long budget=24000000,readLimit=72000000;
    int remaining=50000;
    int characters=24000000;
    int reservedRows,reservedChars;
    ProjectEvidence(CancellationToken token){stop=token;}
    public static ProjectEvidence Read(ProjectVault.Version v,CancellationToken token){
        var result=new ProjectEvidence(token);
        if(v.Files.Keys.Any(k=>!k.EndsWith(".xlsx",StringComparison.OrdinalIgnoreCase))){
            result.reservedRows=12500;
            result.reservedChars=6000000;
        }
        foreach(var file in v.Files.OrderByDescending(f=>f.Key.EndsWith(".xlsx",StringComparison.OrdinalIgnoreCase)).ThenBy(f=>f.Key)){
            token.ThrowIfCancellationRequested();
            int n=result.Lines.Count, count=result.Sheets.Count;
            int saved=result.remaining, chars=result.characters;
            long xml=result.budget;
            try{result.Import(file.Key,file.Value);}
            catch(OperationCanceledException){throw;}
            catch(Exception){
                result.Lines.RemoveRange(n,result.Lines.Count-n);
                result.Sheets.RemoveRange(count,result.Sheets.Count-count);
                result.remaining=saved;result.characters=chars;
                result.budget=xml; // Discarded XML still counts toward the hard read limit.
                result.Skipped.Add(file.Key);
                result.Partial.Remove(file.Key);
            }
        }
        return result;
    }
    static string Clip(string text,int max){
        if(text.Length<=max)return text;
        return text.Substring(0,Char.IsHighSurrogate(text[max-1])?max-1:max)+"…";
    }
    void Add(string file,string place,string body){
        stop.ThrowIfCancellationRequested();
        if(String.IsNullOrWhiteSpace(body))return;
        if((characters-=body.Length)<0)throw new InvalidDataException();
        string text=Regex.Replace(body.Trim(),@"\s+"," ");
        if(--remaining<0)throw new InvalidDataException();
        Lines.Add(new Passage{File=file,Place=place,Text=Clip(text,850),FullText=text});
    }
    internal static Passage Excerpt(Passage p,int position){
        if(position<0 || p.FullText.Length<=850)return p;
        int start=Math.Max(0,Math.Min(position-180,p.FullText.Length-850));
        if(start==0)return p;
        if(Char.IsLowSurrogate(p.FullText[start]))start--;
        int n=Math.Min(851,p.FullText.Length-start);
        return new Passage{File=p.File,Place=p.Place,Text="…"+Clip(p.FullText.Substring(start,n),850)};
    }
    static Uri Part(string name){return new Uri("/"+name,UriKind.Relative);}
    XmlDocument Xml(Package pkg,Uri part){
        stop.ThrowIfCancellationRequested();
        if(budget<=0)throw new InvalidDataException();
        var doc=new XmlDocument{XmlResolver=null};
        using(var input=pkg.GetPart(part).GetStream(FileMode.Open,FileAccess.Read))
        using(var data=new MemoryStream()){
            byte[] buf=new byte[16384];int read;
            while((read=input.Read(buf,0,buf.Length))>0){
                stop.ThrowIfCancellationRequested();
                if((readLimit-=read)<0 || (budget-=read)<0 || data.Length+read>8000000)throw new InvalidDataException();
                data.Write(buf,0,read);
            }
            data.Position=0;
            using(var reader=XmlReader.Create(data,new XmlReaderSettings{DtdProcessing=DtdProcessing.Prohibit,
                XmlResolver=null,MaxCharactersInDocument=8000000})){doc.Load(reader);}
        }
        return doc;
    }
    static IEnumerable<XmlElement> Nodes(XmlNode n,string tag){
        return n.SelectNodes(".//*[local-name()='"+tag+"']").Cast<XmlElement>();
    }
    static string Words(XmlNode n){
        return String.Concat(n.SelectNodes(".//*[local-name()='t' or local-name()='br' or local-name()='tab']")
            .Cast<XmlNode>().Select(t=>t.LocalName=="t"?t.InnerText:" "));
    }
    static Uri Related(Package pkg,Uri root,XmlElement element){
        var id=element.Attributes.Cast<XmlAttribute>().Single(a=>a.LocalName=="id" && a.NamespaceURI!="").Value;
        var rel=pkg.GetPart(root).GetRelationship(id);
        if(rel.TargetMode!=TargetMode.Internal)throw new InvalidDataException();
        return PackUriHelper.ResolvePartUri(root,rel.TargetUri);
    }
    internal static string ColumnName(int index){
        if(index<1 || index>16384)throw new InvalidDataException();
        string name="";
        while(index>0){index--;name=(char)('A'+index%26)+name;index/=26;}
        return name;
    }
    internal static int ColumnIndex(string name){
        int value=0;
        foreach(char c in name)value=value*26+(c-'A'+1);
        return value;
    }
    void Import(string file,byte[] content){
        string ext=Path.GetExtension(file).ToLowerInvariant();
        int i=0;
        if(ext==".txt" || ext==".md" || ext==".csv"){
            using(var reader=new StreamReader(new MemoryStream(content),new UTF8Encoding(false,true),true)){
                string line;
                while((line=reader.ReadLine())!=null)Add(file,"Line "+(++i),line);
            }
            return;
        }
        using(var pkg=Package.Open(new MemoryStream(content,false),FileMode.Open,FileAccess.Read)){
            if(ext==".docx"){
                foreach(var p in Nodes(Xml(pkg,Part("word/document.xml")),"p"))
                    Add(file,"Paragraph "+(++i),Words(p));
            }else if(ext==".pptx"){
                var root=Part("ppt/presentation.xml");
                var presentation=Xml(pkg,root);
                foreach(XmlElement slide in presentation.SelectNodes("/*/*[local-name()='sldIdLst']/*[local-name()='sldId']")){
                    var page=Xml(pkg,Related(pkg,root,slide));
                    int n=++i;
                    foreach(var p in Nodes(page,"p"))Add(file,"Slide "+n,Words(p));
                }
            }else if(ext==".xlsx"){
                var strings=Part("xl/sharedStrings.xml");
                var labels=pkg.PartExists(strings)?Nodes(Xml(pkg,strings),"si").Select(Words).ToArray():new string[0];
                var root=Part("xl/workbook.xml");
                foreach(var tab in Nodes(Xml(pkg,root),"sheet")){
                    stop.ThrowIfCancellationRequested();
                    if(tab.GetAttribute("state").EndsWith("hidden",StringComparison.OrdinalIgnoreCase))continue;
                    var sheet=new Sheet{File=file,Name=tab.GetAttribute("name")};
                    var page=Xml(pkg,Related(pkg,root,tab));
                    int number=0;
                    var addresses=new HashSet<string>();
                    var masters=new Dictionary<string,Cell>();
                    foreach(var row in Nodes(page,"row")){
                        int column=0;
                        number=row.HasAttribute("r")?Int32.Parse(row.GetAttribute("r")):number+1;
                        if(number<1 || number>1048576)throw new InvalidDataException();
                        bool hidden=row.GetAttribute("hidden")=="1" || row.GetAttribute("hidden")=="true";
                        var words=new StringBuilder();
                        bool include=!hidden && remaining>reservedRows;
                        foreach(var c in Nodes(row,"c")){
                            if(sheet.Cells.Count>=50000)throw new InvalidDataException();
                            string kind=c.GetAttribute("t"),address=c.GetAttribute("r");
                            if(address=="")address=ColumnName(++column)+number;
                            else{
                                var a=Regex.Match(address,@"^([A-Z]{1,3})([1-9][0-9]{0,6})$");
                                if(!a.Success || Int32.Parse(a.Groups[2].Value)!=number)throw new InvalidDataException();
                                column=ColumnIndex(a.Groups[1].Value);
                                if(column>16384)throw new InvalidDataException();
                            }
                            if(!addresses.Add(address))throw new InvalidDataException();
                            var value=Nodes(c,"v").FirstOrDefault();
                            var formula=Nodes(c,"f").FirstOrDefault();
                            string raw=value==null?"":value.InnerText;
                            if(kind=="s")raw=labels[Int32.Parse(raw)];
                            if(kind=="inlineStr")raw=Words(c);
                            if(raw=="" && formula==null)continue;
                            var cell=new Cell{Row=number,Hidden=hidden,Address=address,Kind=kind,
                                Value=Clip(raw,300),Formula=formula==null?null:Clip(formula.InnerText,500),
                                FullValue=raw,FullFormula=formula==null?null:formula.InnerText};
                            if(formula!=null && formula.GetAttribute("t")=="shared" && formula.HasAttribute("si")){
                                string group=formula.GetAttribute("si");
                                Cell master;
                                if(cell.Formula!="")masters[group]=cell;
                                else if(masters.TryGetValue(group,out master))
                                    cell.Formula=WorkbookAudit.Translate(master,column,number);
                            }
                            sheet.Cells.Add(cell);
                            if(include){
                                string display=raw==""?"[uncalculated]":raw;
                                if(words.Length+address.Length+display.Length+4>characters-reservedChars)include=false;
                                else words.Append(address).Append(' ').Append(display).Append("   ");
                            }
                        }
                        if(include)Add(file,sheet.Name+" · row "+number,words.ToString());
                        else if(!hidden)Partial.Add(file);
                    }
                    Sheets.Add(sheet);
                }
            }
        }
    }

    static IEnumerable<string> Terms(string text){
        return Regex.Matches(text.ToLowerInvariant(),@"[\p{L}\p{N}]+").Cast<Match>().Select(m=>m.Value);
    }
    public Passage[] Search(string query){
        var terms=Terms(query).Distinct().Take(16).ToArray();
        if(terms.Length==0)return new Passage[0];
        var candidates=new List<Tuple<Passage,int[],bool>>();
        var keys=terms.Select((term,i)=>new{term,i}).ToDictionary(x=>x.term,x=>x.i);
        var counts=new int[terms.Length];
        foreach(var p in Lines){
            stop.ThrowIfCancellationRequested();
            var hits=new int[terms.Length];int found=0,first=-1;
            string source=(p.FullText+" "+p.File+" "+p.Place).ToLowerInvariant();
            for(var word=Regex.Match(source,@"[\p{L}\p{N}]+");word.Success;word=word.NextMatch()){
                int i;
                if(!keys.TryGetValue(word.Value,out i))continue;
                if(first<0 && word.Index<p.FullText.Length)first=word.Index;
                if(hits[i]++==0){counts[i]++;found++;}
            }
            if(found>0){
                int phrase=p.FullText.IndexOf(query,StringComparison.OrdinalIgnoreCase);
                candidates.Add(Tuple.Create(Excerpt(p,phrase<0?first:phrase),hits,phrase>=0));
            }
        }
        return candidates.OrderByDescending(pair=>{
            double score=pair.Item3?3:0;
            for(int j=0;j<terms.Length;j++)if(pair.Item2[j]>0)
                score+=(1+Math.Log((Lines.Count+1d)/(counts[j]+1d)))*pair.Item2[j]/(pair.Item2[j]+1d);
            return score;
        }).Select(pair=>pair.Item1).Take(30).ToArray();
    }
    public string Coverage(){
        return Lines.Count+" passages"+(Partial.Count==0?"":"   ·   Partial search: "+String.Join(", ",Partial.Take(4)))+
            (Skipped.Count==0?"":"   ·   Unreadable or over limit: "+String.Join(", ",Skipped.Take(4)));
    }
}
