using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

partial class Desktop {
    sealed class PaperPreview : StackPanel {
        readonly string text;
        readonly Slider spacing=new Slider{Minimum=100,Maximum=180,Value=120,SmallChange=5,
            LargeChange=10,TickFrequency=5,IsSnapToTickEnabled=true};
        readonly TextBlock summary=Ui.Note(""),status=Ui.Note("");
        readonly Image image=new Image{Stretch=Stretch.Uniform,Height=Theme.PageWidth};
        readonly Button save;
        byte[] frame;

        public PaperPreview(string source,string origin,Window page,Func<Task<bool>> check){
            text=new PlainWriting(source).Source;
            Margin=Theme.WindowPad;
            Children.Add(Ui.Text("Fit on one page",Theme.SayLarge,Token.Ink));
            Children.Add(Ui.Note(origin+" · Plain text on letter paper at 12 points. Saving creates a new unencrypted image PDF without selectable text."));
            var lineSpacing=Ui.Field("Line spacing",spacing);lineSpacing.Margin=Theme.RowGap;
            Children.Add(lineSpacing);
            Children.Add(summary);
            save=Ui.Primary("Save one page","Save a new PDF",async delegate{
                byte[] approved=frame;
                if(approved==null)return;
                var picker=new SaveFileDialog{Title="Save one page",Filter="PDF (*.pdf)|*.pdf",DefaultExt=".pdf",
                    FileName="Page.pdf",AddExtension=true,OverwritePrompt=false};
                if(picker.ShowDialog(page)!=true || !page.IsVisible || approved!=frame)return;
                IsEnabled=false;
                try{
                    if(!await check() || approved!=frame)return;
                    PaperCopy.Save(picker.FileName,approved);
                    status.Text="Saved and checked the one-page copy.";
                }catch(Exception){status.Text="Could not verify a new copy. Check the destination before trying again.";}
                finally{IsEnabled=true;}
            });
            save.Margin=Theme.RowGap;
            Children.Add(save);Children.Add(status);Children.Add(image);
            spacing.ValueChanged+=delegate{Refresh();};
            Refresh();
        }
        void Refresh(){
            status.Text="";frame=null;save.IsEnabled=false;image.Source=null;
            try{
                var page=new FlowDocument{
                    PagePadding=Theme.PaperPadding,ColumnWidth=PaperCopy.Width,FontFamily=Theme.Sans,
                    FontSize=Theme.PaperText,LineHeight=Theme.PaperText*Theme.Sans.LineSpacing*spacing.Value/100,
                    LineStackingStrategy=LineStackingStrategy.BlockLineHeight,
                    Foreground=Theme.PaperInk,Background=Theme.PaperBackground};
                var paragraph=new Paragraph{Margin=new Thickness()};
                foreach(var line in text.Replace("\r\n","\n").Replace('\r','\n').Split('\n')){
                    if(paragraph.Inlines.Count>0)paragraph.Inlines.Add(new LineBreak());
                    paragraph.Inlines.Add(new Run(line));
                }
                page.Blocks.Add(paragraph);
                var pages=(DynamicDocumentPaginator)((IDocumentPaginatorSource)page).DocumentPaginator;
                pages.IsBackgroundPaginationEnabled=false;
                pages.PageSize=new Size(PaperCopy.Width,PaperCopy.Height);
                pages.ComputePageCount();
                if(!pages.IsPageCountValid || pages.PageCount<1)throw new InvalidDataException();
                using(var first=pages.GetPage(0)){
                    var pixels=new RenderTargetBitmap(PaperCopy.Width*PaperCopy.Scale,PaperCopy.Height*PaperCopy.Scale,
                        96*PaperCopy.Scale,96*PaperCopy.Scale,PixelFormats.Pbgra32);
                    var paper=new DrawingVisual();
                    using(var dc=paper.RenderOpen())
                        dc.DrawRectangle(Theme.PaperBackground,null,new Rect(pages.PageSize));
                    pixels.Render(paper);pixels.Render(first.Visual);
                    var encoder=new JpegBitmapEncoder{QualityLevel=96};
                    encoder.Frames.Add(BitmapFrame.Create(new FormatConvertedBitmap(pixels,PixelFormats.Bgr24,null,0)));
                    using(var stream=new MemoryStream()){
                        encoder.Save(stream);stream.Position=0;
                        var preview=BitmapFrame.Create(stream,BitmapCreateOptions.None,BitmapCacheOption.OnLoad);
                        if(preview.PixelWidth!=pixels.PixelWidth || preview.PixelHeight!=pixels.PixelHeight)throw new InvalidDataException();
                        image.Source=preview;
                        if(pages.PageCount==1)frame=stream.ToArray();
                    }
                }
                summary.Text=spacing.Value+"% · "+(pages.PageCount==1?"All text fits on one page.":pages.PageCount+" pages. Showing the first."+
                    // More than two pages do not fit at any spacing.
                    (pages.PageCount==2 && spacing.Value>spacing.Minimum?" Less line spacing may fit it on one page.":""));
                if(pages.PageCount>1){
                    using(var second=pages.GetPage(1)){
                        var at=pages.GetPagePosition(second) as TextPointer;
                        if(at!=null){
                            // Its first line only: the next line's start would wrap as a stray fragment.
                            string rest=new TextRange(at,page.ContentEnd).Text.TrimStart().Split('\r','\n')[0].TrimEnd();
                            if(rest.Length>60)rest=rest.Substring(0,60).TrimEnd()+"\u2026";
                            if(rest.Length>0)summary.Text+=" Page 2 starts with “"+rest+"”.";
                        }
                    }
                }
                save.IsEnabled=frame!=null;
            }catch(Exception){
                frame=null;image.Source=null;
                summary.Text="Could not check the page layout. Try a shorter selection.";
            }
        }
        public static void Check(Window page){
            var view=new PaperPreview("Check the booking at 14:00.","Sample",page,()=>Task.FromResult(false));
            if(!view.save.IsEnabled || view.frame==null)throw new Exception("No single page");
            var bitmap=(BitmapSource)view.image.Source;
            int stride=(bitmap.PixelWidth*bitmap.Format.BitsPerPixel+7)/8;
            var samples=new byte[stride*bitmap.PixelHeight];
            bitmap.CopyPixels(samples,stride,0);
            if(samples.All(n=>n>240))throw new Exception("Blank page");
            var lines=new PaperPreview("First line\nSecond line\nThird line","Sample",page,()=>Task.FromResult(false));
            lines.spacing.Value=100;
            var compact=lines.frame;
            lines.spacing.Value=105;
            if(compact==null || lines.frame==null || compact.SequenceEqual(lines.frame))throw new Exception("No spacing change");
            var overflow=new PaperPreview(String.Join("\n",Enumerable.Repeat("Line",105)),"Sample",page,()=>Task.FromResult(false));
            overflow.spacing.Value=100;
            if(overflow.save.IsEnabled || overflow.image.Source==null || overflow.frame!=null)throw new Exception("Lost overflow");
            if(overflow.summary.Text.Contains("Less line spacing"))throw new Exception("The page asks for less line spacing than there is: "+overflow.summary.Text);
        }
    }
    Task Check_PaperPreview(){
        var page=new Window{Width=Theme.PageWidth,Height=Theme.PageWidth,ShowInTaskbar=false,ShowActivated=false};
        try{
            PaperPreview.Check(page);
            page.Content=new ScrollViewer{Content=new PaperPreview(PaperSample,"Sample",page,()=>Task.FromResult(false))};
            page.Show();page.UpdateLayout();
            // Line spacing and Save one page sit 12 below the text above them; page 2's first line is quoted alone.
            var summary=TextIn(page,t=>t.Contains("Page 2 starts with"));
            ExpectRowGap(TextIn(page,t=>t.StartsWith("Sample · ")),(FrameworkElement)TextIn(page,t=>t=="Line spacing").Parent,"Line spacing");
            ExpectRowGap(summary,ButtonIn(page,"Save one page"),"Save one page");
            if(summary.Text.IndexOfAny(new[]{'\r','\n'})>=0)throw new Exception("The page summary holds a second line: "+summary.Text);
            if(!summary.Text.Contains("Less line spacing may fit it on one page"))throw new Exception("Two pages do not say how to get one: "+summary.Text);
            // Save cannot be pressed yet, so it has the quiet fill and not the main button's.
            var off=(Button)ButtonIn(page,"Save one page");
            var fill=((Border)off.Template.FindName("bg",off)).Background as SolidColorBrush;
            var label=TextIn(off,t=>t=="Save one page").Foreground as SolidColorBrush;
            if(off.IsEnabled || fill==null || label==null || fill.Color!=Theme.Current.Line.Color || label.Color!=Theme.Current.InkSoft.Color)
                throw new Exception("A disabled main button keeps its bright fill");
            Snapshot("question-page",page);
        }finally{page.Close();}
        return Task.FromResult(0);
    }
    static string PaperSample {get{return String.Join("\n",Enumerable.Range(1,38).Select(i=>"Gallery "+i+" · Check the visitor count before opening."));}}
}
