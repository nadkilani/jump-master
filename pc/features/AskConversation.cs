using System;
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using Microsoft.Win32;

partial class Desktop {
    // The dialog has no connection to the desktop worker. A suggestion returns
    // only after the person chooses a preview. The caller parses it again.
    string Converse(Window owner,string initial,string syntax,string material,Func<string,bool> valid){
        var page=PreviewPage(owner,"Ask a local model");
        var body=new StackPanel{Margin=Theme.WindowPad};
        var targets=new[]{VendorOllama,VendorLmStudio}.Where(v=>
            QuestionWords.Port(v,AddressFor(v))!=0 && !String.IsNullOrWhiteSpace(cfg.Models[v])).ToArray();
        if(targets.Length==0){
            MessageBox.Show(owner,"Choose Ollama or LM Studio with a model on this PC in Settings first.");
            return null;
        }
        var choice=Ui.Choice("Local model",targets.Select(v=>Ui.Facts(Names[v],cfg.Models[v],"127.0.0.1:"+QuestionWords.Port(v,AddressFor(v)))));
        choice.SelectedIndex=Math.Max(0,Array.IndexOf(targets,cfg.Vendor));
        var conversation=new QuestionWords(syntax,material);
        var context=Ui.TextArea("Material for the model",32000);
        context.IsReadOnly=true;context.Text=conversation.Context;
        var input=Ui.TextField("Question or correction",500);
        input.Text=initial;
        var answer=Ui.TextArea("Model reply",8000);
        answer.IsReadOnly=true;answer.Visibility=Visibility.Collapsed;
        var state=Ui.Note("");
        var send=Ui.Primary("Ask model","Ask the chosen local model once",null);
        var stop=Ui.Secondary("Stop","Stop this model request",null);
        var open=Ui.Secondary("Preview","Open the proposed preview",null);
        stop.Visibility=open.Visibility=Visibility.Collapsed;
        body.Children.Add(Ui.Text("Ask a local model",Theme.SayLarge,Token.Ink));
        body.Children.Add(choice);
        body.Children.Add(Ui.Note("Ask model sends your question, this source and up to four recent turns to the selected service. It may keep or forward them. Replies can be wrong."));
        body.Children.Add(new Expander{Header="Review what goes to the model",Content=context,Margin=Theme.Above});
        body.Children.Add(answer);
        body.Children.Add(Ui.Field("Question or correction",input));
        var actions=new WrapPanel{Margin=Theme.Above,Children={send,stop,open}};
        body.Children.Add(actions);
        body.Children.Add(state);
        page.Content=new ScrollViewer{Content=body,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
        string suggestion=null,result=null;
        TextWorker pending=null;
        Action clear=delegate{suggestion=null;open.Visibility=Visibility.Collapsed;};
        Action finish=delegate{
            pending=null;send.Visibility=Visibility.Visible;stop.Visibility=Visibility.Collapsed;
            input.IsEnabled=choice.IsEnabled=true;
        };
        Action cancel=delegate{
            if(pending==null)return;
            pending.Stop();finish();state.Text="Stopped.";
        };
        var voice=new QuestionVoice(page,input,send,state,delegate{
            if(sessionLocked || closing)return false;
            // Keep the last suggestion until the draft actually changes.
            cancel();return true;
        },open);
        actions.Children.Add(voice.Button);
        stop.Click+=delegate{cancel();};
        open.Click+=delegate{
            if(voice.Running || suggestion==null || pending!=null || sessionLocked || closing)return;
            result=suggestion;page.Close();
        };
        input.TextChanged+=delegate{clear();};
        choice.SelectionChanged+=delegate{clear();};
        input.KeyDown+=(s,e)=>{
            if(e.Key==Key.Enter && !e.IsRepeat){e.Handled=true;send.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));}
        };
        send.Click+=async delegate{
            string question=input.Text.Trim();
            if(voice.Running || question.Length==0 || pending!=null || sessionLocked || closing)return;
            clear();UsageMeasure();
            if(usage.Check()!=null || usageInterrupted!=null){state.Text="Check your session limits before asking again.";return;}
            int limit=usage.MinuteLimit>0?(int)Math.Min(95000,usage.SecondsLeft*1000):95000;
            if(limit<=0){state.Text="The session time is up.";return;}
            int vendor=targets[choice.SelectedIndex];
            int port=QuestionWords.Port(vendor,AddressFor(vendor));
            var call="ask "+Guid.NewGuid().ToString("N");
            var worker=pending=new TextWorker();
            send.Visibility=Visibility.Collapsed;stop.Visibility=Visibility.Visible;
            input.IsEnabled=choice.IsEnabled=false;
            state.Text="Waiting for the local model";stop.Focus();
            string payload=conversation.Context+"\n\nQuestion\n"+question;
            workspaceCalls++;usage.Start(call,0);UsageMeasure();
            try{
                var reply=await worker.Run(Path.Combine(Root,"runtime"),new{
                    approved=true,vendor=Vendors[vendor],model=cfg.Models[vendor],port=port,
                    task=QuestionWords.Instructions,source=payload},limit);
                if(worker!=pending || worker.Stopped || closing || sessionLocked || !page.IsVisible)return;
                if(reply.Length>8000)throw new FormatException();
                conversation.Remember(question,reply);context.Text=conversation.Context;
                input.Clear();
                suggestion=QuestionWords.Preview(reply,valid);
                answer.Text=reply;answer.Visibility=Visibility.Visible;
                if(suggestion!=null)open.Visibility=Visibility.Visible;
                state.Text=suggestion==null?"Model reply only. Nothing changed.":"Check the proposed question before opening it.";
            }catch(Exception){
                if(pending==worker)state.Text="Could not get a reply. Check the local model or try a shorter question.";
            }finally{
                workspaceCalls--;usage.End(call,null,null);UsageMeasure();UsageShow();
                if(pending==worker){finish();input.Focus();}
            }
        };
        SessionSwitchEventHandler switched=delegate{page.Dispatcher.BeginInvoke(new Action(delegate{
            if(page.IsVisible){result=null;page.Close();}
        }));};
        SystemEvents.SessionSwitch+=switched;
        page.Loaded+=delegate{input.Focus();input.SelectAll();};
        page.Closing+=delegate{cancel();};
        try{page.ShowDialog();}
        finally{SystemEvents.SessionSwitch-=switched;cancel();}
        return sessionLocked || closing?null:result;
    }
}

delegate string AskInWords(Window page,string input,string syntax,string snapshot,Func<string,bool> valid);

sealed partial class VisitPreview {
    public void AddConversation(Window page,AskInWords ask){
        requests.Children.Add(Ui.Plain("Ask a local model","Review a question for a local model",delegate{
            EndListening();
            int expected=revision;
            var snapshot=data.Rows()+"\nSelected row: "+(Selected<0?"none":data.Name(Selected))+
                "\nCurrent view: "+report.Text+" "+caption.Text;
            string syntax=QuestionWords.Chart+" | keep N% | what about ROW? | compare with ROW | make it shorter | show details";
            string next=ask(page,phrase.Text,syntax,snapshot,
                q=>QuestionWords.ChartPreview(data,q,Selected,stage==Stage.Compare,CanShorten,baseline));
            if(next!=null && expected==revision && page.IsVisible){
                phrase.Text=next;Interpret(next);
            }
        }));
    }
}
