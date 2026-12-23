using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

partial class Desktop {
    sealed partial class Workspace {
        void InitCoachPanel(CheckBox enabled){
            var clock=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(450)};
            var panel=new StackPanel{Visibility=Visibility.Collapsed};
            var reason=Ui.FactLine();
            panel.Children.Add(reason);
            var row=new WrapPanel();panel.Children.Add(row);
            extras.Children.Add(panel);
            EditorHint hint=null;
            Action reset=delegate{
                clock.Stop();hint=null;reason.Text="";panel.Visibility=Visibility.Collapsed;
                if(enabled.IsChecked==true)clock.Start();
            };
            var fix=Ui.Plain("Review fix","Review fix",delegate{
                if(hint==null || hint.Replacement==null)return;
                string before=editor.Text;
                var captured=hint;
                string after=before.Remove(captured.Start,captured.Length).Insert(captured.Start,captured.Replacement);
                if(after.Length>editor.MaxLength){Tell("This correction would exceed the note length.");return;}
                if(Compare("Check this edit",title.Text,before,title.Text,after,"Apply to draft") && hint==captured && before==editor.Text){
                    editor.Select(captured.Start,captured.Length);
                    editor.SelectedText=captured.Replacement;editSource="Reviewed suggestion";
                }
            });
            Action<int> update=skip=>{
                try{hint=EditorHint.Check(editor.Text,skip);}
                catch(System.Text.RegularExpressions.RegexMatchTimeoutException){hint=null;}
                panel.Visibility=Desktop.Show(hint!=null);
                reason.Text=hint==null?"":hint.Reason;
                fix.Visibility=Desktop.Show(hint!=null && hint.Replacement!=null);
            };
            row.Children.Add(Ui.Plain("Locate","Locate this line",delegate{
                if(hint==null)return;
                editor.Focus();editor.Select(hint.Start,hint.Length);
                editor.ScrollToLine(editor.GetLineIndexFromCharacterIndex(hint.Start));
            }));
            row.Children.Add(fix);
            row.Children.Add(Ui.Plain("Dismiss","Dismiss this hint",delegate{
                if(hint!=null)update(hint.Start+hint.Length);
            }));
            clock.Tick+=delegate{clock.Stop();if(enabled.IsChecked==true)update(0);};
            enabled.Checked+=delegate{reset();Tell("Checking this draft locally for repeats, missing values, sums, table totals and dates.");};
            enabled.Unchecked+=delegate{reset();Tell("Draft checks are off.");};
            editor.TextChanged+=delegate{reset();};
            Closed+=delegate{clock.Stop();};
        }
        partial void InitCoach(){
            var check=Ui.Toggle("Check draft");
            check.Margin=Theme.After;
            check.ToolTip="Check this note on this PC until the workspace closes";
            check.VerticalAlignment=VerticalAlignment.Center;
            moreActions.Children.Add(check);
            InitCoachPanel(check);
        }
    }
}
