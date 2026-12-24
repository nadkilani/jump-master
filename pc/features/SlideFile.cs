using System;
using System.Collections.Generic;
using System.IO.Packaging;
using System.Linq;
using System.Text;

// The presentation of Slides.cs. Unlike the slides of a desk (DeskSheet.cs), whose places are fixed, each title and text
// is a placeholder of a layout, so that PowerPoint's own themes, outline and layouts work on it. What the speaker can say
// is in the notes. No UI: pc/check/desk writes one on any OS and reads it back.
static partial class DeskFiles {
    const long Left=838200, Wide=SlideWide-2*Left;
    const string Theme2="application/vnd.openxmlformats-officedocument.theme+xml";
    const string Map="<p:clrMap bg1=\"lt1\" tx1=\"dk1\" bg2=\"lt2\" tx2=\"dk2\" accent1=\"accent1\" accent2=\"accent2\" accent3=\"accent3\" accent4=\"accent4\" accent5=\"accent5\" accent6=\"accent6\" hlink=\"hlink\" folHlink=\"folHlink\"/>";
    const string Same="<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>";
    static string Fill(string token){return "<a:solidFill><a:schemeClr val=\""+token+"\"/></a:solidFill>";}
    static string Ground(string token){return "<p:bg><p:bgPr>"+Fill(token)+"<a:effectLst/></p:bgPr></p:bg>";}
    static string Place(long x,long y,long wide,long high){
        return "<a:xfrm><a:off x=\""+x+"\" y=\""+y+"\"/><a:ext cx=\""+wide+"\" cy=\""+high+"\"/></a:xfrm><a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom>";
    }
    // A placeholder. kind: its `p:ph` attributes; place: "" takes the one of the layout.
    static string Holder(int id,string name,string kind,string place,string body,string list,string paragraphs){
        return "<p:sp><p:nvSpPr><p:cNvPr id=\""+id+"\" name=\""+name+"\"/><p:cNvSpPr><a:spLocks noGrp=\"1\"/></p:cNvSpPr><p:nvPr><p:ph "+kind+"/></p:nvPr></p:nvSpPr>"+
            "<p:spPr>"+place+"</p:spPr><p:txBody>"+(body==""?"<a:bodyPr/>":body)+(list==""?"<a:lstStyle/>":"<a:lstStyle>"+list+"</a:lstStyle>")+paragraphs+"</p:txBody></p:sp>";
    }
    // Hebrew and Arabic letters before any Latin one: the line runs from right to left.
    static string Way(string text){return System.Text.RegularExpressions.Regex.IsMatch(text??"",@"\A[^A-Za-z\u00c0-\u024f]*[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")?"<a:pPr algn=\"r\" rtl=\"1\"/>":"";}
    static string Run(string text){return "<a:p>"+Way(text)+"<a:r><a:rPr dirty=\"0\"/><a:t>"+Esc(text)+"</a:t></a:r></a:p>";}
    static string Size(int size,bool bold,string token){
        return "<a:defRPr sz=\""+size*100+"\" b=\""+(bold?1:0)+"\" kern=\"1200\">"+Fill(token);
    }
    static string Faces(string kind){return "<a:latin typeface=\"+"+kind+"-lt\"/><a:ea typeface=\"+"+kind+"-ea\"/><a:cs typeface=\"+"+kind+"-cs\"/></a:defRPr>";}
    static string Body(string anchor){return "<a:bodyPr vert=\"horz\" lIns=\"0\" tIns=\"0\" rIns=\"0\" bIns=\"0\" rtlCol=\"0\" anchor=\""+anchor+"\"><a:normAutofit/></a:bodyPr>";}
    const string PageKind="type=\"sldNum\" sz=\"quarter\" idx=\"12\"";
    static string PageNumber(int id,bool placed){
        return Holder(id,"Slide number",PageKind,placed?Place(SlideWide-Left-1200000,6240000,1200000,300000):"",placed?Body("ctr"):"",placed?"<a:lvl1pPr algn=\"r\">"+Size(12,false,"tx2")+Faces("mn")+"</a:lvl1pPr>":"",
            "<a:p><a:fld id=\"{5B0C6B1E-2F4D-4C1A-9D43-6D1B7A1E9C01}\" type=\"slidenum\"><a:rPr/><a:t>\u2039#\u203a</a:t></a:fld><a:endParaRPr/></a:p>");
    }
    static readonly long[] TitleAt={Left,520000,Wide,1000000}, TextAt={Left,1800000,Wide,4200000};
    static string Place(long[] at){return Place(at[0],at[1],at[2],at[3]);}

    static string OutlineMaster(){
        var levels=new StringBuilder();
        for(int n=0;n<5;n++)
            levels.Append("<a:lvl"+(n+1)+"pPr marL=\""+(285750+n*342900)+"\" indent=\"-285750\" algn=\"l\" defTabSz=\"914400\" rtl=\"0\" eaLnBrk=\"1\" latinLnBrk=\"0\" hangingPunct=\"1\"><a:lnSpc><a:spcPct val=\"100000\"/></a:lnSpc><a:spcBef><a:spcPts val=\""+(n==0?1400:600)+"\"/></a:spcBef>"+
                "<a:buClr><a:schemeClr val=\"accent1\"/></a:buClr><a:buFont typeface=\"Arial\"/><a:buChar char=\"\u2022\"/>"+Size(n==0?24:n==1?20:18,false,"tx1")+Faces("mn")+"</a:lvl"+(n+1)+"pPr>");
        return Head+"<p:sldMaster"+Spaces+"><p:cSld>"+Ground("bg1")+"<p:spTree>"+Tree+
            Holder(2,"Title","type=\"title\"",Place(TitleAt),Body("b"),"",Run("Title"))+
            Holder(3,"Text","type=\"body\" idx=\"1\"",Place(TextAt),Body("t"),"",Run("Text"))+
            PageNumber(4,true)+"</p:spTree></p:cSld>"+Map+
            "<p:sldLayoutIdLst><p:sldLayoutId id=\"2147483649\" r:id=\"rId1\"/><p:sldLayoutId id=\"2147483650\" r:id=\"rId2\"/></p:sldLayoutIdLst>"+
            "<p:txStyles><p:titleStyle><a:lvl1pPr algn=\"l\" defTabSz=\"914400\" rtl=\"0\" eaLnBrk=\"1\" latinLnBrk=\"0\" hangingPunct=\"1\"><a:lnSpc><a:spcPct val=\"95000\"/></a:lnSpc><a:spcBef><a:spcPct val=\"0\"/></a:spcBef><a:buNone/>"+
            Size(34,true,"tx1")+Faces("mj")+"</a:lvl1pPr></p:titleStyle><p:bodyStyle>"+levels+"</p:bodyStyle><p:otherStyle><a:lvl1pPr>"+Size(18,false,"tx1")+Faces("mn")+"</a:lvl1pPr></p:otherStyle></p:txStyles></p:sldMaster>";
    }
    // The first slide is dark, with its words low on the left.
    static string FirstLayout(){
        return Head+"<p:sldLayout"+Spaces+" type=\"title\" preserve=\"1\"><p:cSld name=\"Title Slide\">"+Ground("tx1")+"<p:spTree>"+Tree+
            Holder(2,"Title","type=\"ctrTitle\"",Place(Left,1500000,Wide,2500000),Body("b"),"<a:lvl1pPr algn=\"l\">"+Size(54,true,"bg1")+Faces("mj")+"</a:lvl1pPr>",Run("Title"))+
            Holder(3,"Subtitle","type=\"subTitle\" idx=\"1\"",Place(Left,4300000,Wide,900000),Body("t"),"<a:lvl1pPr marL=\"0\" indent=\"0\" algn=\"l\"><a:spcBef><a:spcPts val=\"0\"/></a:spcBef><a:buNone/>"+Size(24,false,"bg2")+Faces("mn")+"</a:lvl1pPr>",Run("Subtitle"))+
            "</p:spTree></p:cSld>"+Same+"</p:sldLayout>";
    }
    static string TextLayout(){
        return Head+"<p:sldLayout"+Spaces+" type=\"obj\" preserve=\"1\"><p:cSld name=\"Title and Content\"><p:spTree>"+Tree+
            Holder(2,"Title","type=\"title\"","","","",Run("Title"))+Holder(3,"Content","idx=\"1\"","","","",Run("Text"))+PageNumber(4,false)+
            "</p:spTree></p:cSld>"+Same+"</p:sldLayout>";
    }
    // PowerPoint works out how small long text must be only once it is edited, so the file says it from the start.
    static string Fit(SlideItem slide){
        int lines=slide.Lines().Sum(l=>1+l.Length/62);
        int size=lines<=6?0:lines<=8?85000:lines<=11?70000:lines<=16?55000:40000;
        return size==0?"":"<a:bodyPr><a:normAutofit fontScale=\""+size+"\" lnSpcReduction=\"10000\"/></a:bodyPr>";
    }
    static string FitTitle(string title,int most){return (title??"").Length<=most?"":"<a:bodyPr><a:normAutofit fontScale=\"75000\"/></a:bodyPr>";}
    static string OutlineSlide(SlideItem slide){
        string text=String.Concat(slide.Lines().Select(Run));
        return Slide(Holder(2,"Title","type=\"title\"","",FitTitle(slide.Title,85),"",Run(slide.Title))+Holder(3,"Content","idx=\"1\"","",Fit(slide),"",text==""?"<a:p><a:endParaRPr/></a:p>":text)+PageNumber(4,false));
    }
    const string Picture="<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Slide Image\"/><p:cNvSpPr><a:spLocks noGrp=\"1\" noRot=\"1\" noChangeAspect=\"1\"/></p:cNvSpPr><p:nvPr><p:ph type=\"sldImg\"";
    static string NotesMaster(){
        return Head+"<p:notesMaster"+Spaces+"><p:cSld>"+Ground("bg1")+"<p:spTree>"+Tree+
            Picture+" idx=\"2\"/></p:nvPr></p:nvSpPr><p:spPr>"+Place(685800,1143000,5486400,3086100)+"<a:noFill/><a:ln w=\"12700\"><a:solidFill><a:prstClr val=\"black\"/></a:solidFill></a:ln></p:spPr></p:sp>"+
            Holder(3,"Notes","type=\"body\" sz=\"quarter\" idx=\"3\"",Place(685800,4400550,5486400,3600450),"<a:bodyPr vert=\"horz\" lIns=\"91440\" tIns=\"45720\" rIns=\"91440\" bIns=\"45720\" rtlCol=\"0\"/>","",Run("Notes"))+
            "</p:spTree></p:cSld>"+Map+"<p:notesStyle><a:lvl1pPr marL=\"0\" algn=\"l\" defTabSz=\"914400\" rtl=\"0\" eaLnBrk=\"1\" latinLnBrk=\"0\" hangingPunct=\"1\">"+Size(12,false,"tx1")+Faces("mn")+"</a:lvl1pPr></p:notesStyle></p:notesMaster>";
    }
    static string NotesPage(string say){
        return Head+"<p:notes"+Spaces+"><p:cSld><p:spTree>"+Tree+Picture+"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>"+
            Holder(3,"Notes","type=\"body\" idx=\"1\"","","","",Run(say))+"</p:spTree></p:cSld>"+Same+"</p:notes>";
    }

    public static void SaveOutline(string path,string title,string under,IEnumerable<SlideItem> items){
        var slides=items.ToList();
        string look=ThemeXml.Replace("\"Desks\"","\"Jump Master\"");
        Write(path,delegate(Package file){
            var ids=new StringBuilder();
            for(int i=0;i<=slides.Count;i++)ids.Append("<p:sldId id=\""+(256+i)+"\" r:id=\"rId"+(i+4)+"\"/>");
            var show=Add(file,"/ppt/presentation.xml",SlideType+"presentation.main+xml",Head+"<p:presentation"+Spaces+">"+
                "<p:sldMasterIdLst><p:sldMasterId id=\"2147483648\" r:id=\"rId1\"/></p:sldMasterIdLst><p:notesMasterIdLst><p:notesMasterId r:id=\"rId3\"/></p:notesMasterIdLst><p:sldIdLst>"+ids+"</p:sldIdLst>"+
                "<p:sldSz cx=\""+SlideWide+"\" cy=\""+SlideHigh+"\"/><p:notesSz cx=\""+SlideHigh+"\" cy=\"9144000\"/></p:presentation>");
            file.CreateRelationship(show,TargetMode.Internal,Rel+"/officeDocument","rId1");
            file.PackageProperties.Title=Clean(title);
            var theme=Add(file,"/ppt/theme/theme1.xml",Theme2,look);
            var master=Add(file,"/ppt/slideMasters/slideMaster1.xml",SlideType+"slideMaster+xml",OutlineMaster());
            var first=Add(file,"/ppt/slideLayouts/slideLayout1.xml",SlideType+"slideLayout+xml",FirstLayout());
            var other=Add(file,"/ppt/slideLayouts/slideLayout2.xml",SlideType+"slideLayout+xml",TextLayout());
            var notes=Add(file,"/ppt/notesMasters/notesMaster1.xml",SlideType+"notesMaster+xml",NotesMaster());
            var notesTheme=Add(file,"/ppt/theme/theme2.xml",Theme2,look);   // each master has one of its own
            Link(file,show,master,"slideMaster","rId1");Link(file,show,theme,"theme","rId2");Link(file,show,notes,"notesMaster","rId3");
            Link(file,master,first,"slideLayout","rId1");Link(file,master,other,"slideLayout","rId2");Link(file,master,theme,"theme","rId3");
            Link(file,first,master,"slideMaster","rId1");Link(file,other,master,"slideMaster","rId1");
            Link(file,notes,notesTheme,"theme","rId1");
            for(int i=0;i<=slides.Count;i++){
                string xml=i==0?Slide(Holder(2,"Title","type=\"ctrTitle\"","",FitTitle(title,80),"",Run(title))+(String.IsNullOrWhiteSpace(under)?"":Holder(3,"Subtitle","type=\"subTitle\" idx=\"1\"","","","",Run(under)))):OutlineSlide(slides[i-1]);
                var slide=Add(file,"/ppt/slides/slide"+(i+1)+".xml",SlideType+"slide+xml",xml);
                Link(file,show,slide,"slide","rId"+(i+4));
                Link(file,slide,i==0?first:other,"slideLayout","rId1");
                if(i==0 || String.IsNullOrWhiteSpace(slides[i-1].Say))continue;
                var page=Add(file,"/ppt/notesSlides/notesSlide"+i+".xml",SlideType+"notesSlide+xml",NotesPage(slides[i-1].Say));
                Link(file,slide,page,"notesSlide","rId2");Link(file,page,notes,"notesMaster","rId1");Link(file,page,slide,"slide","rId2");
            }
        });
    }
}
