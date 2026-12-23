using System;
using System.Collections.Generic;
using System.IO.Packaging;
using System.Linq;
using System.Text;

// The Word file of Slides.cs ("make a study guide from this PDF"). Title, headings and lists are Word's own styles, so its
// navigation, table of contents and themes work on it. No UI: pc/check/desk writes one on any OS and reads it back.
static partial class DeskFiles {
    const string WordType="application/vnd.openxmlformats-officedocument.wordprocessingml.";
    const string WordSpaces=" xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\"";
    static string Style(string id,string name,string more,string paragraph,string letters){
        return "<w:style w:type=\"paragraph\""+(id=="Normal"?" w:default=\"1\"":"")+" w:styleId=\""+id+"\"><w:name w:val=\""+name+"\"/>"+more+"<w:qFormat/><w:pPr>"+paragraph+"</w:pPr><w:rPr>"+letters+"</w:rPr></w:style>";
    }
    static string WordStyles(){
        const string after="<w:basedOn w:val=\"Normal\"/><w:next w:val=\"Normal\"/>";
        return Head+"<w:styles"+WordSpaces+"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii=\"Calibri\" w:hAnsi=\"Calibri\" w:eastAsia=\"Calibri\" w:cs=\"Calibri\"/><w:sz w:val=\"22\"/><w:szCs w:val=\"22\"/></w:rPr></w:rPrDefault><w:pPrDefault/></w:docDefaults>"+
            Style("Normal","Normal","","<w:spacing w:after=\"140\" w:line=\"276\" w:lineRule=\"auto\"/>","")+
            Style("Title","Title",after,"<w:keepNext/><w:spacing w:after=\"60\" w:line=\"240\" w:lineRule=\"auto\"/>","<w:b/><w:bCs/><w:sz w:val=\"48\"/><w:szCs w:val=\"48\"/>")+
            Style("Subtitle","Subtitle",after,"<w:spacing w:after=\"280\"/>","<w:color w:val=\"595959\"/><w:sz w:val=\"26\"/><w:szCs w:val=\"26\"/>")+
            Style("Heading1","heading 1",after,"<w:keepNext/><w:spacing w:before=\"320\" w:after=\"100\" w:line=\"240\" w:lineRule=\"auto\"/><w:outlineLvl w:val=\"0\"/>","<w:b/><w:bCs/><w:sz w:val=\"30\"/><w:szCs w:val=\"30\"/>")+
            Style("ListBullet","List "+"Bullet","<w:basedOn w:val=\"Normal\"/>","<w:numPr><w:numId w:val=\"1\"/></w:numPr><w:spacing w:after=\"80\"/><w:contextualSpacing w:val=\"0\"/>","")+
            Style("Footer","footer","<w:basedOn w:val=\"Normal\"/>","<w:spacing w:after=\"0\"/><w:jc w:val=\"right\"/>","<w:color w:val=\"595959\"/><w:sz w:val=\"18\"/><w:szCs w:val=\"18\"/>")+"</w:styles>";
    }
    static string WordLine(string style,string text){
        bool right=Way(text)!="";
        return "<w:p>"+(style=="" && !right?"":"<w:pPr>"+(style==""?"":"<w:pStyle w:val=\""+style+"\"/>")+(right?"<w:bidi/>":"")+"</w:pPr>")+"<w:r>"+(right?"<w:rPr><w:rtl/></w:rPr>":"")+"<w:t xml:space=\"preserve\">"+Esc(text)+"</w:t></w:r></w:p>";
    }
    // Where Letter is the usual paper; elsewhere it is A4.
    static readonly HashSet<string> Letter=new HashSet<string>{"US","CA","MX","PR","PH","CO","CL","VE","GT","CR","PA","NI","SV","DO"};
    public static bool OnLetter(string region){return Letter.Contains((region??"").ToUpperInvariant());}
    public static void SavePaper(string path,string title,string under,IEnumerable<SlideItem> parts,bool letter){
        var all=parts.ToList();
        // A letter is one part without a heading, and has no page number.
        bool numbered=all.Count!=1 || !String.IsNullOrWhiteSpace(all[0].Title) || !String.IsNullOrWhiteSpace(title);
        var body=new StringBuilder();
        if(!String.IsNullOrWhiteSpace(title))body.Append(WordLine("Title",title));
        if(!String.IsNullOrWhiteSpace(under))body.Append(WordLine("Subtitle",under));
        foreach(var part in all){
            if(!String.IsNullOrWhiteSpace(part.Title))body.Append(WordLine("Heading1",part.Title.Trim()));
            foreach(string line in part.Paragraphs())body.Append(SlideItem.Bullet(line)?WordLine("ListBullet",line.Substring(1).Trim()):WordLine("",line));
        }
        Write(path,delegate(Package file){
            var main=Add(file,"/word/document.xml",WordType+"document.main+xml",Head+"<w:document"+WordSpaces+"><w:body>"+body+
                "<w:sectPr>"+(numbered?"<w:footerReference w:type=\"default\" r:id=\"rId3\"/>":"")+"<w:pgSz w:w=\""+(letter?12240:11906)+"\" w:h=\""+(letter?15840:16838)+"\"/>"+
                "<w:pgMar w:top=\"1440\" w:right=\"1440\" w:bottom=\"1440\" w:left=\"1440\" w:header=\"720\" w:footer=\"720\" w:gutter=\"0\"/></w:sectPr></w:body></w:document>");
            file.CreateRelationship(main,TargetMode.Internal,Rel+"/officeDocument","rId1");
            file.PackageProperties.Title=Clean(title??"");
            Link(file,main,Add(file,"/word/styles.xml",WordType+"styles+xml",WordStyles()),"styles","rId1");
            Link(file,main,Add(file,"/word/numbering.xml",WordType+"numbering+xml",Head+"<w:numbering"+WordSpaces+"><w:abstractNum w:abstractNumId=\"0\"><w:multiLevelType w:val=\"hybridMultilevel\"/>"+
                "<w:lvl w:ilvl=\"0\"><w:start w:val=\"1\"/><w:numFmt w:val=\"bullet\"/><w:pStyle w:val=\"ListBullet\"/><w:lvlText w:val=\"\u2022\"/><w:lvlJc w:val=\"left\"/><w:pPr><w:ind w:left=\"426\" w:hanging=\"284\"/></w:pPr></w:lvl></w:abstractNum>"+
                "<w:num w:numId=\"1\"><w:abstractNumId w:val=\"0\"/></w:num></w:numbering>"),"numbering","rId2");
            // Without it Word opens the file in its compatibility mode.
            Link(file,main,Add(file,"/word/settings.xml",WordType+"settings+xml",Head+"<w:settings"+WordSpaces+"><w:compat><w:compatSetting w:name=\"compatibilityMode\" w:uri=\"http://schemas.microsoft.com/office/word\" w:val=\"15\"/></w:compat></w:settings>"),"settings","rId4");
            if(numbered)Link(file,main,Add(file,"/word/footer1.xml",WordType+"footer+xml",Head+"<w:ftr"+WordSpaces+"><w:p><w:pPr><w:pStyle w:val=\"Footer\"/></w:pPr><w:fldSimple w:instr=\" PAGE \"><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>"),"footer","rId3");
        });
    }
}
