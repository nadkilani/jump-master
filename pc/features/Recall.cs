using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;

// The Up key in an empty task box brings back what was asked before, and Down goes the other way, as in a chat. In
// memory only: "Clear activity" and closing the app forget it, and text with a password or a key is never kept.
partial class Desktop {
    const int RecallMost=20;
    readonly List<string> recalled=new List<string>();   // the oldest first
    int recallAt;                                        // Count: nothing is brought back

    void Init_Recall(){
        Prompt.PreviewKeyDown+=RecallKey;   // and the companion's field, where it is made (Companion.cs)
        ConversationCleared+=delegate{recalled.Clear();recallAt=0;};
    }
    // From the ways a person sends what is in the box (App.cs, Companion.cs). Never from Run: features put words of their
    // own in the box and run them, such as the values for a form.
    void Remember(string text){
        string task=text.Trim();
        if(task=="" || task.Length>2000 || SensitiveText(task))return;
        recalled.Remove(task);recalled.Add(task);
        if(recalled.Count>RecallMost)recalled.RemoveAt(0);
        recallAt=recalled.Count;
    }
    void RecallKey(object sender,KeyEventArgs e){
        if((e.Key!=Key.Up && e.Key!=Key.Down) || Keyboard.Modifiers!=ModifierKeys.None)return;
        // In text of several lines the keys first go to its first or last line.
        var box=(TextBox)sender;
        int line=box.GetLineIndexFromCharacterIndex(box.CaretIndex);
        if(box.LineCount>1 && line!=(e.Key==Key.Up?0:box.LineCount-1))return;
        if(Recall(box,e.Key==Key.Up))e.Handled=true;
    }
    // Words that were typed or changed stay, and Up and Down move the caret in them as ever.
    bool Recall(TextBox box,bool back){
        if(box.Text=="")recallAt=recalled.Count;
        else if(recallAt>=recalled.Count || box.Text!=recalled[recallAt])return false;
        int to=recallAt+(back?-1:1);
        if(to<0 || to>recalled.Count)return box.Text!="";
        recallAt=to;
        box.Text=to==recalled.Count?"":recalled[to];
        box.CaretIndex=box.Text.Length;
        return true;
    }
    async Task Check_Recall(){
        var kept=recalled.ToArray();var place=tidyPlace;
        const string asks="Sort my downloads into folders";   // there is no such folder here, so it only says so
        Func<Task> said=async delegate{for(int i=0;i<250 && Feed.Children.Count==0;i++)await Task.Delay(20);await Settle();};
        try{
            recalled.Clear();recallAt=0;Prompt.Clear();
            if(Recall(Prompt,true) || Prompt.Text!="")throw new Exception("Up with nothing asked yet did something");
            Remember("first");Remember("second");Remember("third");Remember("first");Remember("my password: hunter2222");
            Func<bool,string> press=back=>{Recall(Prompt,back);return Prompt.Text;};
            string went=press(true)+","+press(true)+","+press(true)+","+press(true)+","+press(false)+","+press(false)+","+press(false);
            if(went!="first,third,second,second,third,first,")throw new Exception("The arrow keys brought back: "+went);
            Recall(Prompt,true);await Settle();
            if(draft!=null && draft.Text!="first")throw new Exception("The companion's field does not follow");
            Prompt.Text="first, but changed";
            if(Recall(Prompt,true) || Prompt.Text!="first, but changed")throw new Exception("Up replaced words that were changed");
            // Through the app: what a person sends comes back, what a feature runs does not, and clearing forgets it.
            Restore();Back();recalled.Clear();recallAt=0;tidyPlace=delegate{return "";};
            Prompt.Text=asks;await Run();await said();
            if(recalled.Count!=0)throw new Exception("Words the app ran by itself are kept");
            Back();Prompt.Text=asks;SendTask.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));await said();
            Prompt.Clear();Recall(Prompt,true);
            if(Prompt.Text!=asks)throw new Exception("A request that was sent did not come back: "+Prompt.Text);
            Prompt.Clear();NewChat();
            if(recalled.Count!=0)throw new Exception("Clearing the activity keeps what was asked");
        }finally{tidyPlace=place;recalled.Clear();recalled.AddRange(kept);recallAt=recalled.Count;Prompt.Clear();Back();}
    }
}
