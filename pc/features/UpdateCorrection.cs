using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;

// Natural-language update correction parser, table resolver and local review flow.
// Never writes files, touches the clipboard, runs a model or sends anything.
// Command routing, input gates and the last saved table are owned by the caller.
static class UpdateCorrection {
    public sealed class Proposal {
        public int RowIndex, ColumnIndex;
        public string RowName, ColumnName, OldValue, NewValue;
    }

    public sealed class Resolution {
        public Proposal Proposal;
        public string Error;
        public bool Ok {get{return Proposal!=null && String.IsNullOrEmpty(Error);}}
    }

    sealed class Slot { public int Index; public string Name, Key; }
    sealed class Extracted { public string Verb, Body; public bool Compound; }

    const int MaxRequestChars=500;
    // "the update" alone is ordinary words in any task. Only the last update is this table.
    const string UpdateNoun=@"(?:my|the|that|this)\s+(?:last|latest|recent|previous)\s+update\b(?!\s+(?:file|files|folder|folders|window|windows|app|apps|email|emails|draft|drafts|message|messages|settings|check|checks|service|dialog|page|schedule|policy|button|menu|panel|tab|screen)\b)";
    const string PrepAnchor=@"(?:in|on|for)\s+"+UpdateNoun;
    const string Verbs=@"change|set|update|correct|revise|fix|edit|replace";
    const RegexOptions Ci=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;

    static readonly Regex PoliteLead=new Regex(@"^(?:(?:please|just)\s+|(?<modal>can|could|would)\s+you\s+(?:please\s+)?)+",Ci);
    static readonly Regex PoliteTail=new Regex(@"(?:\s*,?\s*\bplease)+$",Ci);
    static readonly Regex PrefixAnchor=new Regex(@"^"+PrepAnchor+@"(?:\s*[,:-]\s*|\s+)(?<rest>.+)$",Ci);
    static readonly Regex ColonAnchor=new Regex(@"^(?<verb>correct|revise|fix|edit|update|change)\s+(?:my|the|that|this)\s+(?:last|latest|recent|previous)\s+update\s*:\s*(?<rest>.+)$",Ci);
    static readonly Regex PossessiveAnchor=new Regex(@"^(?<verb>"+Verbs+@")\s+(?:my|the|that|this)\s+(?:last|latest|recent|previous)\s+update's\s+(?<body>.+)$",Ci);
    static readonly Regex LeadVerb=new Regex(@"^(?<verb>"+Verbs+@")(?:\s+(?<body>.+)|\s*)$",Ci);
    static readonly Regex SuffixAnchor=new Regex(@"^(?<body>.+?)(?:\s*,\s*|\s+)"+PrepAnchor+@"$",Ci);
    static readonly Regex MidAnchor=new Regex(@"^(?<before>.+?)(?:\s*,\s*|\s+)"+PrepAnchor+@"(?:\s*,\s*|\s+)(?<after>(?:from|to|with)\b.*)$",Ci);
    static readonly Regex AnchorWithTail=new Regex(@"^(?<body>.+?)(?:\s*,\s*|\s+)"+PrepAnchor+@"(?:\s*,\s*|\s+)(?<tail>(?:and|then|also|after\s+that|followed\s+by)\b.*)$",Ci);
    static readonly Regex AnyAnchor=new Regex(@"\b"+PrepAnchor,Ci);

    static readonly Regex UnsafeBypass=new Regex(
        @"\b(?:without\s+(?:asking|confirming|review(?:ing)?)|skip\s+(?:the\s+)?(?:confirmation|review|editor)|auto[\s-]?save|automatically\s+save|save\s+(?:automatically|immediately|directly|now|all\s+3|the\s+update)|overwrite(?:\s+(?:the\s+)?(?:original|file|files|update))?|copy\s+(?:it\s+)?to\s+(?:the\s+)?clipboard|put\s+(?:it\s+)?on\s+(?:the\s+)?clipboard|send\s+(?:it|this|that|the\s+(?:email|draft|update|message))|email\s+(?:it|this|that|the\s+(?:draft|update)))\b",Ci);
    static readonly Regex CompoundSequence=new Regex(@"\b(?:and\s+then|then|also|after\s+that|followed\s+by)\b",Ci);
    static readonly Regex CompoundAction=new Regex(@"(?:\band\b|&|,)\s*(?:please\s+)?(?:change|set|update|correct|revise|fix|edit|replace|save|export|send|email|mail|forward|share|post|upload|publish|open|launch|run|click|type|press|copy|paste|delete|remove|overwrite|close|quit|print)\b",Ci);
    static readonly Regex CompoundSecondEdit=new Regex(@"(?:\band\b|&|,)\s+\S+(?:\s+\S+){0,5}\s+(?:to|with)\s+\S+",Ci);
    static readonly Regex TrailingConjunction=new Regex(@"(?:(?:\s+\b(?:and|then|also|plus)\b)|[,&])\s*$",Ci);
    static readonly Regex BulkWord=new Regex(@"\b(?:all|every|each|both)\b",Ci);

    static readonly Regex NumericPercent=new Regex(@"(?<![\p{L}\p{N}])(?<num>[+-]?\d+(?:\.\d+)?)\s*(?:%|(?:per\s+cent|percent)\b)",Ci);
    static readonly Regex SpokenPercentWord=new Regex(@"\s+(?:per\s+cent|percent)\b",Ci);
    static readonly Regex SplitTo=new Regex(@"\s+to\s+",Ci);
    static readonly Regex SplitWith=new Regex(@"\s+with\s+",Ci);
    static readonly Regex SplitFrom=new Regex(@"\s+from\s+",Ci);

    static readonly Dictionary<string,int> Units=new Dictionary<string,int>(StringComparer.OrdinalIgnoreCase){
        {"zero",0},{"oh",0},{"one",1},{"two",2},{"three",3},{"four",4},{"five",5},{"six",6},{"seven",7},{"eight",8},{"nine",9},
        {"ten",10},{"eleven",11},{"twelve",12},{"thirteen",13},{"fourteen",14},{"fifteen",15},{"sixteen",16},{"seventeen",17},{"eighteen",18},{"nineteen",19}
    };
    static readonly Dictionary<string,int> Tens=new Dictionary<string,int>(StringComparer.OrdinalIgnoreCase){
        {"twenty",20},{"thirty",30},{"forty",40},{"fifty",50},{"sixty",60},{"seventy",70},{"eighty",80},{"ninety",90}
    };

    // Shared interface: explicit anchored update-correction intent only.
    public static bool Matches(string text){
        if(String.IsNullOrWhiteSpace(text))return false;
        string firstLine=text;
        int nl=firstLine.IndexOfAny(new[]{'\r','\n'});
        if(nl>=0)firstLine=firstLine.Substring(0,nl);
        int semi=firstLine.IndexOf(';');
        if(semi>=0)firstLine=firstLine.Substring(0,semi);
        return Extract(firstLine)!=null;
    }

    // Pure resolution against a supplied table. Never mutates table.
    public static Resolution Resolve(string text,DeskSheet.Table table){
        if(String.IsNullOrWhiteSpace(text))return Fail("Say which row, column and new value to change in the update.");
        if(text.IndexOfAny(new[]{'\r','\n'})>=0)return Fail("Ask for 1 single-line update change at a time. Nothing changed.");
        if(HasUnsafeControls(text))return Fail("Remove control characters and ask for 1 plain-text update change. Nothing changed.");
        if(text.Length>MaxRequestChars)return Fail("Keep the update change request short and name 1 row, column and new value. Nothing changed.");
        if(text.IndexOf(';')>=0)return Fail("Ask for 1 update change at a time without chained steps. Nothing changed.");
        if(UnsafeBypass.IsMatch(text))return Fail("This only reviews 1 value change locally and never saves, overwrites, copies or sends on its own. Nothing changed.");

        var extracted=Extract(text);
        if(extracted==null)return Fail("Ask for a change in your last update with a row, column and new value. Nothing changed.");
        if(extracted.Compound)return Fail("Ask for 1 update change at a time without extra steps. Nothing changed.");
        if(AnyAnchor.IsMatch(extracted.Body))return Fail("Ask for 1 update change at a time. Nothing changed.");

        if(table==null)return Fail("There is no saved update to correct. Create or load an update first.");
        if(table.Rows==null || table.Rows.Count==0)return Fail("The saved update has no rows to correct.");
        if(String.IsNullOrWhiteSpace(extracted.Body))return Fail("Include the row, column and new value to change. Nothing changed.");

        var rows=BuildRows(table);
        var cols=BuildColumns(table);
        bool useWith=String.Equals(extracted.Verb,"replace",StringComparison.OrdinalIgnoreCase);
        var splits=(useWith?SplitWith:SplitTo).Matches(extracted.Body);
        if(splits.Count==0)return Fail("Include the row, column and new value to change. Nothing changed.");

        var proposals=new List<Proposal>();
        string mismatchError=null;
        bool sawAmbiguous=false, sawCompound=false, sawRowOnly=false, sawColOnly=false, sawBulk=false, sawMulti=false;

        for(int s=0;s<splits.Count;s++){
            var split=splits[s];
            string left=extracted.Body.Substring(0,split.Index).Trim();
            string right=extracted.Body.Substring(split.Index+split.Length).Trim();
            if(left=="" || right=="")continue;
            if(IsCompoundValue(right)){sawCompound=true;continue;}
            string normalizedNew=NormalizeValue(right);
            if(normalizedNew=="")continue;

            // Check both "<target> to <new>" and "<target> from <old> to <new>".
            var variants=new List<Tuple<string,string>>{Tuple.Create(left,(string)null)};
            if(!useWith){
                var froms=SplitFrom.Matches(left);
                for(int f=0;f<froms.Count;f++){
                    string tPart=left.Substring(0,froms[f].Index).Trim();
                    string oPart=left.Substring(froms[f].Index+froms[f].Length).Trim();
                    if(tPart!="" && oPart!="")variants.Add(Tuple.Create(tPart,oPart));
                }
            }

            foreach(var variant in variants){
                bool ambiguousTarget, rowOnly, colOnly;
                var matches=MatchTarget(variant.Item1,table.ItemHeading,rows,cols,out ambiguousTarget,out rowOnly,out colOnly);
                if(ambiguousTarget || matches.Count>1){sawAmbiguous=true;continue;}
                if(matches.Count==0){
                    if(rowOnly)sawRowOnly=true;
                    if(colOnly)sawColOnly=true;
                    if(BulkWord.IsMatch(variant.Item1))sawBulk=true;
                    if(LooksLikeMultipleTargets(variant.Item1,rows,cols))sawMulti=true;
                    continue;
                }

                var hit=matches[0];
                string current=ReadValue(table,hit.Item1,hit.Item2);
                string colName=FindColumnName(cols,hit.Item2);
                if(variant.Item2!=null){
                    string expected=NormalizeValue(variant.Item2);
                    if(!ValuesEqual(current,expected)){
                        mismatchError=rows[hit.Item1].Name+" "+colName+" is currently "+(String.IsNullOrEmpty(current)?"empty":current)+", not "+expected+". Nothing changed.";
                        continue;
                    }
                }
                AddUniqueProposal(proposals,new Proposal{
                    RowIndex=hit.Item1,ColumnIndex=hit.Item2,RowName=rows[hit.Item1].Name,
                    ColumnName=colName,OldValue=current,NewValue=normalizedNew
                });
            }
        }

        if(proposals.Count>1 || sawAmbiguous)
            return Fail("That request matches more than 1 place in the update. Name the exact row and column, or open the revision editor.");
        if(proposals.Count==0){
            if(sawCompound)return Fail("Ask for 1 update change at a time without extra steps. Nothing changed.");
            if(mismatchError!=null)return Fail(mismatchError);
            if(sawBulk)return Fail("Change 1 row and column at a time. Bulk changes are not supported here.");
            if(sawMulti)return Fail("Change 1 row and column at a time. Nothing changed.");
            if(sawRowOnly)return Fail("Name both the row and the column to change. Found 1 matching row, but no column matched.");
            if(sawColOnly)return Fail("Name both the row and the column to change. Found 1 matching column, but no row matched.");
            return Fail("Could not match a row and column in the update. Name both the row and the column as shown in the table.");
        }

        var chosen=proposals[0];
        int maxLen=table.FromFile?260:DeskSheet.CellChars;
        if(chosen.NewValue.Length>maxLen)
            return Fail("Shorten the new value to "+maxLen+" characters for the update. Nothing changed.");
        if(String.Equals(chosen.OldValue,chosen.NewValue,StringComparison.Ordinal))
            return Fail(chosen.RowName+" "+chosen.ColumnName+" is already "+chosen.NewValue+". Nothing changed.");
        return new Resolution{Proposal=chosen};
    }

    // Returns a fresh clone of table with the single proposed change applied. Never mutates source.
    public static DeskSheet.Table Apply(DeskSheet.Table table,Proposal proposal){
        if(table==null)throw new ArgumentNullException("table");
        if(proposal==null)throw new ArgumentNullException("proposal");
        var copy=UpdateRevision.Clone(table);
        if(proposal.RowIndex<0 || proposal.RowIndex>=copy.Rows.Count || proposal.ColumnIndex>=copy.Columns.Length)
            throw new ArgumentOutOfRangeException("proposal");
        UpdateRevision.SetValue(copy,proposal.RowIndex,proposal.ColumnIndex,proposal.NewValue);
        return copy;
    }

    // Normalizes spoken percent forms ("92 percent", "ninety two percent", "92.5 per cent", "92 %") to "92%".
    public static string NormalizeValue(string text){
        string value=CleanSpacing(text);
        if(value.Length>=2 && value[0]=='"' && value[value.Length-1]=='"')
            value=value.Substring(1,value.Length-2).Trim();
        if(value=="")return "";
        value=ReplaceSpokenPercents(value);
        value=NumericPercent.Replace(value,delegate(Match m){return m.Groups["num"].Value+"%";});
        return value.Trim();
    }

    static Resolution Fail(string error){return new Resolution{Error=error};}

    static bool HasUnsafeControls(string text){
        if(DeskFiles.Clean(text)!=text)return true;
        for(int i=0;i<text.Length;i++){
            char c=text[i];
            if((c<0x20 && c!=' ') || (c>=0x202A && c<=0x202E) || (c>=0x2066 && c<=0x2069))return true;
        }
        return false;
    }

    static string CleanSpacing(string text){
        if(String.IsNullOrEmpty(text))return "";
        string s=text.Replace('\u2019','\'').Replace('\u2018','\'').Replace('\u201C','"').Replace('\u201D','"');
        return Regex.Replace(s,@"[ \t]+"," ").Trim();
    }

    static Extracted Extract(string raw){
        string s=CleanSpacing(raw);
        if(s=="")return null;
        bool politeModal=false;
        var lead=PoliteLead.Match(s);
        if(lead.Success){politeModal=lead.Groups["modal"].Success;s=s.Substring(lead.Length).Trim();}
        if(s.EndsWith("?",StringComparison.Ordinal)){if(!politeModal)return null;s=s.Substring(0,s.Length-1).Trim();}
        if(s.EndsWith(".",StringComparison.Ordinal) && !s.EndsWith("..",StringComparison.Ordinal))s=s.Substring(0,s.Length-1).Trim();
        s=PoliteTail.Replace(s,"").Trim();
        if(s=="")return null;

        var m=PrefixAnchor.Match(s);
        if(m.Success){
            string rest=PoliteLead.Replace(m.Groups["rest"].Value.Trim(),"").Trim();
            var v=LeadVerb.Match(rest);
            return v.Success?new Extracted{Verb=v.Groups["verb"].Value,Body=v.Groups["body"].Value.Trim()}:null;
        }
        m=ColonAnchor.Match(s);
        if(m.Success){
            string rest=PoliteLead.Replace(m.Groups["rest"].Value.Trim(),"").Trim();
            var innerVerb=LeadVerb.Match(rest);
            return innerVerb.Success
                ?new Extracted{Verb=innerVerb.Groups["verb"].Value,Body=innerVerb.Groups["body"].Value.Trim()}
                :new Extracted{Verb=m.Groups["verb"].Value,Body=rest};
        }
        m=PossessiveAnchor.Match(s);
        if(m.Success)return new Extracted{Verb=m.Groups["verb"].Value,Body=m.Groups["body"].Value.Trim()};

        var lv=LeadVerb.Match(s);
        if(!lv.Success)return null;
        string inner=lv.Groups["body"].Value.Trim();
        if(inner=="")return null;

        m=AnchorWithTail.Match(inner);
        if(m.Success)return new Extracted{Verb=lv.Groups["verb"].Value,Body=m.Groups["body"].Value.Trim(),Compound=true};
        m=SuffixAnchor.Match(inner);
        if(m.Success)return new Extracted{Verb=lv.Groups["verb"].Value,Body=m.Groups["body"].Value.Trim()};
        m=MidAnchor.Match(inner);
        if(m.Success)return new Extracted{Verb=lv.Groups["verb"].Value,Body=(m.Groups["before"].Value.Trim()+" "+m.Groups["after"].Value.Trim()).Trim()};
        return null;
    }

    static bool IsCompoundValue(string value){
        return CompoundSequence.IsMatch(value) || CompoundAction.IsMatch(value) || CompoundSecondEdit.IsMatch(value) || TrailingConjunction.IsMatch(value);
    }

    static List<Slot> BuildRows(DeskSheet.Table table){
        var list=new List<Slot>();
        for(int i=0;i<table.Rows.Count;i++){
            string name=(table.Rows[i].Item??"").Trim();
            list.Add(new Slot{Index=i,Name=name,Key=NormKey(name)});
        }
        return list;
    }

    static List<Slot> BuildColumns(DeskSheet.Table table){
        var list=new List<Slot>();
        if(table.Columns!=null && table.Columns.Length>0){
            for(int i=0;i<table.Columns.Length;i++){
                string name=(table.Columns[i]??"").Trim();
                list.Add(new Slot{Index=i,Name=name,Key=NormKey(name)});
            }
        }else list.Add(new Slot{Index=-1,Name="Result",Key=NormKey("Result")});
        return list;
    }

    static string FindColumnName(List<Slot> cols,int columnIndex){
        var found=cols.FirstOrDefault(c=>c.Index==columnIndex);
        return found==null?"Result":found.Name;
    }

    static string ReadValue(DeskSheet.Table table,int rowIndex,int columnIndex){
        var row=table.Rows[rowIndex];
        if(columnIndex<0)return row.Notes??"";
        return row.Cells!=null && columnIndex<row.Cells.Length?(row.Cells[columnIndex]??""):"";
    }

    static bool ValuesEqual(string a,string b){
        return String.Equals(NormalizeValue(a),NormalizeValue(b),StringComparison.OrdinalIgnoreCase);
    }

    static void AddUniqueProposal(List<Proposal> list,Proposal p){
        if(!list.Any(x=>x.RowIndex==p.RowIndex && x.ColumnIndex==p.ColumnIndex && String.Equals(x.NewValue,p.NewValue,StringComparison.Ordinal)))
            list.Add(p);
    }

    // Normalize an item or column label for case- and separator-insensitive matching.
    static string NormKey(string text){
        if(String.IsNullOrWhiteSpace(text))return "";
        string s=CleanSpacing(text).ToLowerInvariant();
        var sb=new StringBuilder(s.Length);
        for(int i=0;i<s.Length;i++){
            char c=s[i];
            sb.Append(Char.IsLetterOrDigit(c) || c=='%' || c=='\''?c:' ');
        }
        return Regex.Replace(sb.ToString(),@"\s+"," ").Trim();
    }

    static HashSet<string> RowCandidates(string raw,string itemHeading){
        var seen=new HashSet<string>(StringComparer.Ordinal);
        string key=NormKey(raw);
        if(key=="")return seen;
        var baseForms=new List<string>{key};
        if(key.EndsWith("'s",StringComparison.Ordinal) && key.Length>2)baseForms.Add(key.Substring(0,key.Length-2).TrimEnd());
        else if(key.EndsWith("'",StringComparison.Ordinal) && key.Length>1)baseForms.Add(key.Substring(0,key.Length-1).TrimEnd());
        var prefixes=new[]{"the","row","item",NormKey(itemHeading)};
        foreach(string form in baseForms){
            seen.Add(form);
            string stripped=StripEdges(form,prefixes,null);
            if(stripped!="")seen.Add(stripped);
        }
        return seen;
    }

    static HashSet<string> ColumnCandidates(string raw){
        var seen=new HashSet<string>(StringComparer.Ordinal);
        string key=NormKey(raw);
        if(key=="")return seen;
        seen.Add(key);
        string[] prefixes={"the","column","field"}, suffixes={"column","field","value","figure"};
        string both=StripEdges(key,prefixes,suffixes);
        if(both!="")seen.Add(both);
        string tail=StripEdges(key,null,suffixes);
        if(tail!="")seen.Add(tail);
        return seen;
    }

    static string StripEdges(string key,string[] prefixes,string[] suffixes){
        string current=key;
        bool changed=true;
        while(changed){
            changed=false;
            if(prefixes!=null)for(int i=0;i<prefixes.Length;i++){
                string p=prefixes[i];
                if(!String.IsNullOrEmpty(p) && current.Length>p.Length+1 && current.StartsWith(p+" ",StringComparison.Ordinal)){
                    current=current.Substring(p.Length+1).Trim();changed=true;
                }
            }
            if(suffixes!=null)for(int i=0;i<suffixes.Length;i++){
                string s=suffixes[i];
                if(!String.IsNullOrEmpty(s) && current.Length>s.Length+1 && current.EndsWith(" "+s,StringComparison.Ordinal)){
                    current=current.Substring(0,current.Length-s.Length-1).Trim();changed=true;
                }
            }
        }
        return current;
    }

    static List<int> FindSlotIndices(HashSet<string> keys,List<Slot> slots){
        var found=new List<int>();
        foreach(var slot in slots)if(slot.Key!="" && keys.Contains(slot.Key))found.Add(slot.Index);
        return found;
    }

    static List<Tuple<int,int>> MatchTarget(
        string target,string itemHeading,List<Slot> rows,List<Slot> cols,
        out bool ambiguous,out bool rowOnly,out bool colOnly){
        ambiguous=rowOnly=colOnly=false;
        var hits=new List<Tuple<int,int>>();
        string normalized=NormKey(target);
        if(normalized=="")return hits;
        var words=normalized.Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);

        // 1. "<item> <column>" across all word-boundary splits (supports multi-word names).
        for(int cut=1;cut<words.Length;cut++)
            CollectPair(String.Join(" ",words,0,cut),String.Join(" ",words,cut,words.Length-cut),itemHeading,rows,cols,hits,ref ambiguous);

        // 2. "<column> of/for/on/in <item>" across prepositional splits.
        for(int p=1;p<words.Length-1;p++){
            string w=words[p];
            if(w!="of" && w!="for" && w!="on" && w!="in")continue;
            CollectPair(String.Join(" ",words,p+1,words.Length-p-1),String.Join(" ",words,0,p),itemHeading,rows,cols,hits,ref ambiguous);
        }

        if(hits.Count>1)ambiguous=true;
        if(hits.Count==0 && !ambiguous){
            if(FindSlotIndices(RowCandidates(normalized,itemHeading),rows).Count==1)rowOnly=true;
            else if(FindSlotIndices(ColumnCandidates(normalized),cols).Count==1)colOnly=true;
        }
        return hits;
    }

    static void CollectPair(string rowPart,string colPart,string itemHeading,List<Slot> rows,List<Slot> cols,List<Tuple<int,int>> hits,ref bool ambiguous){
        var matchedRows=FindSlotIndices(RowCandidates(rowPart,itemHeading),rows);
        if(matchedRows.Count==0)return;
        var matchedCols=FindSlotIndices(ColumnCandidates(colPart),cols);
        if(matchedCols.Count==0)return;
        if(matchedRows.Count>1 || matchedCols.Count>1){ambiguous=true;return;}
        var pair=Tuple.Create(matchedRows[0],matchedCols[0]);
        if(!hits.Any(h=>h.Item1==pair.Item1 && h.Item2==pair.Item2))hits.Add(pair);
    }

    static bool LooksLikeMultipleTargets(string target,List<Slot> rows,List<Slot> cols){
        if(target.IndexOf(',')>=0 || target.IndexOf('&')>=0 || Regex.IsMatch(target,@"\band\b",Ci))return true;
        string key=NormKey(target);
        int rowHits=rows.Count(r=>r.Key!="" && Regex.IsMatch(key,@"(?:^| )"+Regex.Escape(r.Key)+@"(?: |$)"));
        int colHits=cols.Count(c=>c.Key!="" && Regex.IsMatch(key,@"(?:^| )"+Regex.Escape(c.Key)+@"(?: |$)"));
        return rowHits>1 || colHits>1;
    }

    static string ReplaceSpokenPercents(string text){
        var matches=SpokenPercentWord.Matches(text);
        if(matches.Count==0)return text;
        var sb=new StringBuilder();
        int cursor=0;
        for(int i=0;i<matches.Count;i++){
            var m=matches[i];
            string prefix=text.Substring(cursor,m.Index-cursor);
            int replaceStart;
            string number;
            if(TryFindTrailingSpokenNumber(prefix,out replaceStart,out number)){
                sb.Append(prefix.Substring(0,replaceStart)).Append(number).Append('%');
            }else{
                sb.Append(prefix).Append(m.Value);
            }
            cursor=m.Index+m.Length;
        }
        return sb.Append(text.Substring(cursor)).ToString();
    }

    static bool TryFindTrailingSpokenNumber(string prefix,out int replaceStart,out string number){
        replaceStart=0;number=null;
        var tokenMatches=Regex.Matches(prefix,@"[+-]?\d+(?:\.\d+)?|[A-Za-z]+");
        if(tokenMatches.Count==0)return false;
        var last=tokenMatches[tokenMatches.Count-1];
        if(last.Index+last.Length<prefix.Length && prefix.Substring(last.Index+last.Length).Trim().Length>0)return false;

        int minStart=Math.Max(0,tokenMatches.Count-8);
        for(int start=minStart;start<tokenMatches.Count;start++){
            bool cleanSpan=true;
            for(int k=start;k<tokenMatches.Count-1 && cleanSpan;k++){
                int sepStart=tokenMatches[k].Index+tokenMatches[k].Length;
                string sep=prefix.Substring(sepStart,tokenMatches[k+1].Index-sepStart);
                for(int c=0;c<sep.Length;c++)if(sep[c]!=' ' && sep[c]!='-'){cleanSpan=false;break;}
            }
            if(!cleanSpan)continue;
            var words=new string[tokenMatches.Count-start];
            for(int k=start;k<tokenMatches.Count;k++)words[k-start]=tokenMatches[k].Value;
            string parsed;
            if(TryParseSpokenNumber(words,out parsed)){replaceStart=tokenMatches[start].Index;number=parsed;return true;}
        }
        return false;
    }

    static bool TryParseSpokenNumber(string[] tokens,out string formatted){
        formatted=null;
        if(tokens==null || tokens.Length==0)return false;
        int idx=0;
        bool negative=false;
        if(tokens[idx].Equals("minus",StringComparison.OrdinalIgnoreCase) || tokens[idx].Equals("negative",StringComparison.OrdinalIgnoreCase)){
            negative=true;idx++;
            if(idx>=tokens.Length)return false;
        }
        int pointIdx=-1;
        for(int i=idx;i<tokens.Length;i++)
            if(tokens[i].Equals("point",StringComparison.OrdinalIgnoreCase)){if(pointIdx>=0)return false;pointIdx=i;}

        string intText;
        if(pointIdx==idx)intText="0";
        else if(!TryParseSpokenInt(tokens,idx,(pointIdx<0?tokens.Length:pointIdx)-idx,pointIdx<0,out intText))return false;
        if(negative && (intText.StartsWith("-",StringComparison.Ordinal) || intText.StartsWith("+",StringComparison.Ordinal)))return false;

        string fracText=null;
        if(pointIdx>=0){
            int fracLen=tokens.Length-(pointIdx+1);
            if(fracLen<=0 || !TryParseSpokenFraction(tokens,pointIdx+1,fracLen,out fracText))return false;
        }
        formatted=(negative?"-":"")+intText+(fracText==null?"":"."+fracText);
        return true;
    }

    static bool TryParseSpokenInt(string[] tokens,int start,int length,bool allowDecimal,out string result){
        result=null;
        if(length==1){
            string single=tokens[start];
            if(Regex.IsMatch(single,allowDecimal?@"^[+-]?\d+(?:\.\d+)?$":@"^[+-]?\d+$")){result=single;return true;}
            int v;
            if((Units.TryGetValue(single,out v) && !single.Equals("oh",StringComparison.OrdinalIgnoreCase)) || Tens.TryGetValue(single,out v)){
                result=v.ToString(CultureInfo.InvariantCulture);return true;
            }
            return false;
        }
        int total=0, i=start, end=start+length;
        if(i+1<end && tokens[i+1].Equals("hundred",StringComparison.OrdinalIgnoreCase)){
            int h;
            if(tokens[i].Equals("a",StringComparison.OrdinalIgnoreCase))h=1;
            else if(!Units.TryGetValue(tokens[i],out h) || h<1 || h>9)return false;
            total+=h*100;i+=2;
            if(i<end && tokens[i].Equals("and",StringComparison.OrdinalIgnoreCase)){i++;if(i>=end)return false;}
        }
        if(i<end){
            int t, u;
            if(Tens.TryGetValue(tokens[i],out t)){
                total+=t;i++;
                if(i<end){
                    if(Units.TryGetValue(tokens[i],out u) && u>=1 && u<=9 && !tokens[i].Equals("oh",StringComparison.OrdinalIgnoreCase)){total+=u;i++;}
                    else return false;
                }
            }else if(Units.TryGetValue(tokens[i],out u) && !tokens[i].Equals("oh",StringComparison.OrdinalIgnoreCase)){
                if(total>0 && u==0)return false;
                total+=u;i++;
            }else return false;
        }
        if(i!=end)return false;
        result=total.ToString(CultureInfo.InvariantCulture);
        return true;
    }

    static bool TryParseSpokenFraction(string[] tokens,int start,int length,out string result){
        result=null;
        if(length==1 && Regex.IsMatch(tokens[start],@"^\d+$")){result=tokens[start];return true;}
        var digits=new StringBuilder();
        bool allSingle=true;
        for(int i=start;i<start+length;i++){
            int d;
            if(Regex.IsMatch(tokens[i],@"^\d$"))digits.Append(tokens[i]);
            else if(Units.TryGetValue(tokens[i],out d) && d>=0 && d<=9)digits.Append(d.ToString(CultureInfo.InvariantCulture));
            else{allSingle=false;break;}
        }
        if(allSingle && digits.Length>0){result=digits.ToString();return true;}
        string compound;
        if(length<=2 && TryParseSpokenInt(tokens,start,length,false,out compound) && Regex.IsMatch(compound,@"^\d+$")){
            result=compound;return true;
        }
        return false;
    }
}

partial class Desktop {
    // Shared interface: called by command routing with the request text, title and last saved table.
    internal void ReviewUpdateCorrection(string text,string title,DeskSheet.Table table){
        if(savingUpdate || !UpdateReviewAllowed())return;
        int version=updateReviewVersion;
        var resolved=UpdateCorrection.Resolve(text,table);
        if(!resolved.Ok){
            DeskSay(resolved.Error);
            return;
        }

        if(!ConfirmCorrection(title,table,resolved.Proposal,null) || version!=updateReviewVersion || !UpdateReviewAllowed() || recentUpdate!=table)return;

        var revised=UpdateCorrection.Apply(table,resolved.Proposal);
        OpenUpdateEditor(title,table,revised);
    }

    // The same review while the last update is open: the change goes into that table, beside the
    // edits already there. False when nothing changed; the reason is then under the table.
    bool CorrectOpenUpdate(string text){
        var editor=updateEditor;
        if(editor.Window.WindowState==WindowState.Minimized)editor.Window.WindowState=WindowState.Normal;
        editor.Window.Activate();
        if(!editor.Edits(recentUpdate)){
            editor.Say("Nothing changed, because your request is for the last saved update and this is another table. Save or close this one, then try again.");
            return false;
        }
        int version=updateReviewVersion;
        var table=editor.Current();
        var resolved=UpdateCorrection.Resolve(text,table);
        if(!resolved.Ok){editor.Say(resolved.Error);return false;}
        if(!ConfirmCorrection(recentUpdateTitle,table,resolved.Proposal,editor.Window))return false;
        if(updateEditor!=editor)return false;
        if(version!=updateReviewVersion || !UpdateReviewAllowed() || !editor.Edits(recentUpdate)){
            editor.Say("Nothing changed. Jump Master was interrupted during the review. Try again.");
            return false;
        }
        editor.Prefill(UpdateCorrection.Apply(table,resolved.Proposal));
        editor.Say("");
        editor.InputAt(resolved.Proposal.RowIndex,resolved.Proposal.ColumnIndex).Focus();
        return true;
    }

    // over: the open revision editor the change goes into, or null when accepting opens it.
    bool ConfirmCorrection(string title,DeskSheet.Table table,UpdateCorrection.Proposal proposal,Window over){
        Button accept, cancel;
        var dialog=CreateUpdateCorrectionDialog(title,table,proposal,out accept,out cancel,over);
        reviewing=true;
        consentWindow=dialog;
        try{
            return dialog.ShowDialog()==true;
        }finally{
            consentWindow=null;
            reviewing=false;
        }
    }

    Window CreateUpdateCorrectionDialog(string title,DeskSheet.Table table,UpdateCorrection.Proposal proposal,out Button accept,out Button cancel,Window over=null){
        Window ownerWindow=over!=null?over:Floating?bubble:(win!=null && win.IsVisible?win:(deskWindow!=null && deskWindow.IsVisible?deskWindow:null));
        var dialog=new Window{
            Title="Confirm update change",
            Owner=ownerWindow,
            ShowInTaskbar=false,
            WindowStartupLocation=ownerWindow!=null?WindowStartupLocation.CenterOwner:WindowStartupLocation.CenterScreen,
            Width=Theme.DialogWidth,
            SizeToContent=SizeToContent.Height,
            ResizeMode=ResizeMode.NoResize,
            UseLayoutRounding=true
        };
        DeskStyle(dialog);

        var stack=new StackPanel{Margin=Theme.WindowPad};
        var heading=Ui.Text("Confirm update change",Theme.SayLarge,Token.Ink);
        heading.TextWrapping=TextWrapping.Wrap;heading.TextTrimming=TextTrimming.None;
        stack.Children.Add(heading);

        var facts=Ui.FactLine(UpdateRevision.DisplayTitle(title,table),"Original files stay unchanged");
        facts.Margin=Theme.NoteGap;
        stack.Children.Add(facts);

        var details=new StackPanel();
        details.Children.Add(Ui.Row("Row",proposal.RowName));
        details.Children.Add(Ui.Row("Column",proposal.ColumnName));
        details.Children.Add(Ui.Row("Current value",String.IsNullOrEmpty(proposal.OldValue)?"Empty":proposal.OldValue));
        details.Children.Add(Ui.Row("New value",proposal.NewValue));
        stack.Children.Add(new ScrollViewer{Content=details,MaxHeight=Theme.ReviewMax,VerticalScrollBarVisibility=ScrollBarVisibility.Auto,Margin=Theme.Above});
        stack.Children.Add(Ui.Note(over!=null?"Puts this change in the open table. Nothing is saved or sent yet.":
            "Opens the revision editor with this change. Nothing is saved or sent yet."));

        var cancelButton=Ui.Secondary("Cancel","Cancel this change",delegate{dialog.DialogResult=false;});
        cancelButton.IsCancel=true;cancelButton.IsDefault=true;cancelButton.Margin=Theme.After;
        var acceptButton=Ui.Primary(over!=null?"Change value":"Open editor",
            over!=null?"Put this change in the open table":"Open the revision editor with this change",delegate{dialog.DialogResult=true;});
        cancel=cancelButton;accept=acceptButton;

        var buttons=new StackPanel{Orientation=Orientation.Horizontal,HorizontalAlignment=HorizontalAlignment.Right};
        buttons.Children.Add(cancelButton);buttons.Children.Add(acceptButton);
        var foot=new Border{Child=buttons,BorderThickness=Theme.RuleAbove,Padding=Theme.ApprovalFootPad,Margin=Theme.ActionsRow};
        Ui.Paint(foot,Border.BorderBrushProperty,Token.Line);
        stack.Children.Add(foot);

        dialog.Content=stack;
        dialog.Loaded+=delegate{cancelButton.Focus();};
        return dialog;
    }

    async Task Check_UpdateCorrection(){
        var table=new DeskSheet.Table{ItemHeading="Project",FromFile=true,Columns=new[]{"Progress","Launch date"}};
        table.Rows.Add(new DeskSheet.Row{Item="Website",Cells=new[]{"85%","June 12"},Source="https://example.test/status",Notes="ready on Friday",Outcome="Imported from a local file",Finished=true});
        table.Rows.Add(new DeskSheet.Row{Item="Mobile app",Cells=new[]{"60%","July 1"},Source="https://example.test/mobile",Notes="pending check",Outcome="Imported from a local file",Finished=true});

        if(!UpdateCorrection.Matches("In my last update change website progress to 92 percent") ||
            !UpdateCorrection.Matches("Change mobile app launch date to Friday in my last update") ||
            !UpdateCorrection.Matches("Change website progress in my last update to 92 percent") ||
            UpdateCorrection.Matches("Change website progress to 92 percent") ||
            UpdateCorrection.Matches("Set a reminder for the update") ||
            UpdateCorrection.Matches("Change the title in the update") ||
            UpdateCorrection.Matches("Edit the slide for this update") ||
            UpdateCorrection.Matches("In the update change the title to launch") ||
            UpdateCorrection.Matches("Change the update's title to launch") ||
            UpdateCorrection.Matches("Revise my last update") ||
            UpdateCorrection.Matches("What changed in my last update?"))
            throw new InvalidOperationException("Update correction anchor checks failed");

        var one=UpdateCorrection.Resolve("In my last update change website progress to 92 percent",table);
        if(!one.Ok || one.Proposal.RowIndex!=0 || one.Proposal.ColumnIndex!=0 || one.Proposal.OldValue!="85%" || one.Proposal.NewValue!="92%")
            throw new InvalidOperationException("Update correction did not resolve spoken percent change");

        var multi=UpdateCorrection.Resolve("Change launch date for mobile app to Friday in my last update",table);
        if(!multi.Ok || multi.Proposal.RowIndex!=1 || multi.Proposal.ColumnIndex!=1 || multi.Proposal.OldValue!="July 1" || multi.Proposal.NewValue!="Friday")
            throw new InvalidOperationException("Update correction did not resolve multi-word item and column");

        if(UpdateCorrection.NormalizeValue("ninety two percent")!="92%" || UpdateCorrection.NormalizeValue("92.5 per cent")!="92.5%")
            throw new InvalidOperationException("Update correction did not normalize spoken percent");

        var dupTable=UpdateRevision.Clone(table);
        dupTable.Rows.Add(new DeskSheet.Row{Item="Website",Cells=new[]{"40%","August 1"},Finished=true});
        if(UpdateCorrection.Resolve("In my last update change website progress to 92 percent",dupTable).Ok ||
            UpdateCorrection.Resolve("In my last update change website progress to 92 percent",null).Ok ||
            UpdateCorrection.Resolve("In my last update change website progress to 92 percent and send it",table).Ok ||
            UpdateCorrection.Resolve("In my last update change website progress to 92 percent and mobile app progress to 80 percent",table).Ok ||
            UpdateCorrection.Resolve("In my last update change website progress from 70 percent to 92 percent",table).Ok)
            throw new InvalidOperationException("Update correction accepted an unsafe or ambiguous request");

        Window confirm=null;
        UpdateEditorDialog editor=null;
        try{
            Button accept, cancel;
            confirm=CreateUpdateCorrectionDialog("launch",table,one.Proposal,out accept,out cancel);
            confirm.ShowInTaskbar=false;confirm.ShowActivated=false;confirm.Show();confirm.UpdateLayout();
            int filled=FindAll<Button>(confirm).Count(b=>b.IsVisible && Ui.Filled(b));
            var texts=FindAll<TextBlock>(confirm).Where(t=>t.IsVisible).Select(t=>t.Text??"").ToList();
            if(filled!=1 || !cancel.IsDefault || !cancel.IsCancel || cancel.Tag as string!=Ui.RoleSecondary ||
                !texts.Contains("Website") || !texts.Contains("Progress") || !texts.Contains("85%") || !texts.Contains("92%"))
                throw new InvalidOperationException("Update correction confirmation did not show expected details and default cancel");
            await LookBoth("update-correction",confirm,UpdateWords,true,null);

            var revised=UpdateCorrection.Apply(table,one.Proposal);
            if(table.Rows[0].Cells[0]!="85%" || revised.Rows[0].Cells[0]!="92%" ||
                revised.Rows[0].Source!="https://example.test/status" || revised.Rows[0].Notes!="ready on Friday")
                throw new InvalidOperationException("Update correction clone did not preserve the original table");

            editor=CreateUpdateEditor("launch",revised);
            editor.Window.ShowInTaskbar=false;editor.Window.ShowActivated=false;editor.Window.Show();editor.Window.UpdateLayout();
            if(editor.InputAt(0,0)==null || editor.InputAt(0,0).Text!="92%" || table.Rows[0].Cells[0]!="85%")
                throw new InvalidOperationException("Revision editor did not display the proposed change");
            await LookBoth("update-corrected",editor.Window,UpdateWords,true,null);
            editor.Discard();
        }finally{
            if(confirm!=null && confirm.IsVisible)confirm.Close();
            if(editor!=null && !editor.Cleared)editor.Window.Close();
        }
    }

    // With the last update open, a second correction goes through the same review into the open table.
    // One that cannot be applied says why under the table and leaves the words in the task field.
    async Task Check_UpdateCorrectionWhileOpen(){
        const string first="In my last update change mobile app progress to 70 percent";
        var table=new DeskSheet.Table{ItemHeading="Project",FromFile=true,Columns=new[]{"Progress"}};
        table.Rows.Add(new DeskSheet.Row{Item="Website",Cells=new[]{"85%"},Finished=true});
        table.Rows.Add(new DeskSheet.Row{Item="Mobile app",Cells=new[]{"60%"},Finished=true});
        Restore();Back();
        try{
            RememberUpdate("launch",table);
            OpenUpdateEditor("launch",table);
            var editor=updateEditor;
            if(editor==null)throw new InvalidOperationException("The last update did not open");
            editor.InputAt(0,0).Text="90%";
            editor.InputAt(1,0).Text="65%";

            // Presses a button of the review by its words, once the review is open. A review without that
            // button is closed, so that a fault fails the check and does not stop it.
            var seen=new List<string>();
            Func<string,System.Windows.Threading.DispatcherOperation> press=label=>win.Dispatcher.BeginInvoke(
                System.Windows.Threading.DispatcherPriority.ApplicationIdle,new Action(delegate{
                    var review=consentWindow;
                    if(review==null)return;
                    seen=FindAll<TextBlock>(review).Select(t=>t.Text??"").ToList();
                    var button=FindAll<Button>(review).FirstOrDefault(b=>b.Content as string==label);
                    if(button==null)review.Close();else button.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                }));

            Prompt.Text=first;
            var pressed=press("Cancel");
            bool taken=TryUpdateCommand(Prompt.Text,false);
            pressed.Abort();
            if(!taken || editor.InputAt(1,0).Text!="65%" || Prompt.Text!=first)
                throw new InvalidOperationException("A cancelled second correction changed the table or lost the words");

            pressed=press("Change value");
            taken=TryUpdateCommand(Prompt.Text,false);
            pressed.Abort();
            if(!taken || !seen.Contains("65%") || !seen.Contains("70%") || updateEditor!=editor)
                throw new InvalidOperationException("A second correction was not reviewed against the open table: "+String.Join(" / ",seen));
            if(editor.InputAt(1,0).Text!="70%" || editor.InputAt(0,0).Text!="90%" || Prompt.Text!="" || table.Rows[1].Cells[0]!="60%")
                throw new InvalidOperationException("A second correction did not reach the open table, or took another edit with it");

            Prompt.Text="In my last update change budget owner to next week";
            if(!TryUpdateCommand(Prompt.Text,false) || consentWindow!=null || editor.Status=="" || Prompt.Text=="")
                throw new InvalidOperationException("A correction that matches no cell said nothing or lost the words");

            // A newer update was saved meanwhile: the open table is not the last one, so it is left alone.
            RememberUpdate("other",UpdateRevision.Clone(table));
            Prompt.Text=first;
            if(!TryUpdateCommand(Prompt.Text,false) || !editor.Status.Contains("another table") || Prompt.Text!=first ||
                editor.InputAt(1,0).Text!="70%")
                throw new InvalidOperationException("A correction for the last update went to another table, or said nothing");
        }finally{
            ClearRecentUpdate();
            Prompt.Clear();
        }
        await Settle();
    }
}
