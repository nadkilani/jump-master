using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using Forms = System.Windows.Forms;

// The settings page: a list of sections (AddSettingsSection in Extensions.cs).
// The core settings register here exactly as a feature would.
partial class Desktop {
    ComboBox Vendor, Shortcut;
    TextBox Model, Instructions;
    PasswordBox Secret;
    TextBlock Privacy;
    FrameworkElement modelField,keyField;
    CheckBox Speak, Marks, Startup;

    bool syncingVendor;
    UnsavedServices unsaved;   // null while Settings is closed: no typed key stays in memory

    void CoreSettings(){
        AddSettingsSection("Model",100,delegate{
            Vendor=Ui.Choice("Model service",Names);
            Vendor.SelectionChanged+=delegate{if(unsaved!=null)unsaved.Selected(Vendor.SelectedIndex);SelectVendor();};
            Model=Ui.TextField("Model name",160);
            Model.TextChanged+=delegate{if(!syncingVendor && unsaved!=null)unsaved.Models[Vendor.SelectedIndex]=Model.Text;};
            Secret=Ui.SecretField("Key",1024);
            Secret.PasswordChanged+=delegate{
                if(syncingVendor)return;
                int v=Vendor.SelectedIndex;
                string pasted=Secret.Password;
                // Custom server may legitimately use any provider key
                int detected=v==10?-1:KeyRules.Vendor(pasted);
                if(detected<=0 || detected==v){
                    if(unsaved!=null)unsaved.Keys[v]=pasted;
                }else{
                    if(unsaved!=null)unsaved.Move(v,detected,pasted);
                    syncingVendor=true;
                    try{
                        Vendor.SelectedIndex=detected;
                        SelectVendor();
                        Secret.Password=pasted;
                        Privacy.Text="Recognized a "+Names[detected]+" key and selected "+Names[detected]+". "+VendorNote(detected);
                    }finally{syncingVendor=false;}
                }
            };
            Privacy=Ui.Note("");
            modelField=Ui.Field("Model name",Model);
            keyField=Ui.Field("Key",Secret);
            // Save, Cancel and Esc all close Settings. Not IsVisibleChanged: that also fires when
            // the window is minimized to the tray, with Settings still open.
            System.ComponentModel.DependencyPropertyDescriptor.FromProperty(UIElement.VisibilityProperty,typeof(UIElement))
                .AddValueChanged(Prefs,delegate{if(Prefs.Visibility!=Visibility.Visible){unsaved=null;liveKeyBox.Clear();}});
            return Ui.Rows(Ui.Field("Model service",Vendor),modelField,keyField,Privacy);
        },delegate(Profile p){
            unsaved=new UnsavedServices(p.Vendor,p.Models,p.Keys,p.Addresses);
            Vendor.SelectedIndex=p.Vendor; SelectVendor();
        },delegate(Profile p){
            p.Vendor=unsaved.Chosen;
            foreach(int v in unsaved.ToSave()){
                p.Models[v]=(unsaved.Models[v]??"").Trim(); p.Keys[v]=KeyRules.Clean(unsaved.Keys[v]);
            }
        },delegate{
            if(unsaved==null)return null;   // Settings is closed: nothing was typed
            foreach(int v in unsaved.ToSave()){
                if(v!=0 && String.IsNullOrWhiteSpace(unsaved.Models[v]))return ServiceProblem(v,Model,"Enter the model name.");
                if(!KeyRules.Plain(KeyRules.Clean(unsaved.Keys[v])))return ServiceProblem(v,Secret,KeyRules.NotPlain);
            }
            // A key that looks like another service's is still saved: the paste above already
            // offered the switch, and a server that takes such a key must stay usable.
            return null;
        });
        if(!DesktopPreview)AddSettingsSection("Shortcut to talk",200,delegate{
            return Shortcut=Ui.Choice("Shortcut to talk",new[]{"Ctrl + Alt + Space","Ctrl + Alt + V","Ctrl + Alt + F","Microphone button only"});
        },delegate(Profile p){Shortcut.SelectedIndex=p.Shortcut;},delegate(Profile p){p.Shortcut=Shortcut.SelectedIndex;},null);
        AddSettingsSection("Custom instructions",300,delegate{
            Instructions=Ui.TextArea("Custom instructions",500);
            var s=new StackPanel();s.Children.Add(Instructions);
            s.Children.Add(Ui.Note("Sent to the model with every task. Leave out passwords and keys."));
            return s;
        },delegate(Profile p){Instructions.Text=p.Instructions;},delegate(Profile p){p.Instructions=Instructions.Text.Trim();},null);
        AddSettingsSection(null,400,delegate{return Speak=Ui.Toggle("Read replies aloud with Windows speech");},
            delegate(Profile p){Speak.IsChecked=p.Speak;},delegate(Profile p){p.Speak=Speak.IsChecked==true;},null);
        AddSettingsSection(null,410,delegate{return Marks=Ui.Toggle("Show where Jump Master points, on the primary screen");},
            delegate(Profile p){Marks.IsChecked=p.Marks;},delegate(Profile p){p.Marks=Marks.IsChecked==true;},null);
        // Not part of the profile: a Startup folder shortcut, written after the settings (Store).
        if(!DesktopPreview)AddSettingsSection(null,420,delegate{return Startup=Ui.Toggle("Start in the system tray when I sign in");},
            delegate(Profile p){Startup.IsChecked=!testing && File.Exists(LoginLink);},null,null);
    }
    // Write the profile as it is now: the remembered mode and scope, and what was already
    // shown about sharing. Not in the self-test, which never touches settings.dat.
    bool SaveProfile(){
        if(testing)return true;
        string temp=FileName+"."+Guid.NewGuid().ToString("N");
        string backup=temp+".previous";
        try{
            Directory.CreateDirectory(Folder);
            File.WriteAllBytes(temp,ProtectedData.Protect(Encoding.UTF8.GetBytes(json.Serialize(cfg)),null,DataProtectionScope.CurrentUser));
            if(File.Exists(FileName)){
                File.Replace(temp,FileName,backup);
                try{File.Delete(backup);}catch(IOException){}catch(UnauthorizedAccessException){}
            }else File.Move(temp,FileName);
            return true;
        }catch(Exception e){
            try{if(!File.Exists(FileName) && File.Exists(backup))File.Move(backup,FileName);}catch(Exception){}
            Add("Issue","Could not save settings. "+e.Message);return false;
        }
        finally{try{if(File.Exists(temp))File.Delete(temp);}catch(Exception){}}
    }
    void Edit(){
        if(Busy || paused)return;
        EndVoice(); Silence();
        Home.Visibility=Visibility.Collapsed; Prefs.Visibility=Visibility.Visible;
        LoadSettings(cfg);
        ShowMoreSettings(false);
        StopSettingsMotion();
        Prefs.ScrollToTop();
        RefreshSection();
        Provider.IsEnabled=false;
    }
    // A problem at one service: its fields are shown for it, and the service for tasks stays.
    string ServiceProblem(int v,Control field,string message){
        unsaved.Shown=v;
        Vendor.SelectedIndex=v;
        return SettingProblem(field,unsaved.Problem(v,message,Names));
    }
    void SelectVendor(){
        int v=Vendor.SelectedIndex; if(v<0)return;
        bool wasSyncing=syncingVendor;
        syncingVendor=true;
        try{
            Model.Text=unsaved==null?cfg.Models[v]:unsaved.Models[v]; Secret.Password=(unsaved==null?cfg.Keys[v]:unsaved.Keys[v])??"";
            Model.IsEnabled=v!=0 && v!=7; Secret.IsEnabled=TakesKey(v);
            modelField.Visibility=Show(Model.IsEnabled);keyField.Visibility=Show(Secret.IsEnabled);
            Privacy.Text=VendorNote(v);
        }finally{syncingVendor=wasSyncing;}
    }
    void Store(){
        try{
            if(!ReadyToStore())return;
            var next=json.Deserialize<Profile>(json.Serialize(cfg));
            SaveSettings(next);
            Directory.CreateDirectory(Folder);
            File.WriteAllBytes(FileName,ProtectedData.Protect(Encoding.UTF8.GetBytes(json.Serialize(next)),null,DataProtectionScope.CurrentUser));
            if(!DesktopPreview)SaveStartup();
            cfg=next; ReturnHome(); RegisterTalk();
            Raise(SettingsSaved);
        }catch(Exception e){ MessageBox.Show(win,e.Message,"Settings"); }
    }
    void SaveStartup(){
        if(Startup.IsChecked==true){
            dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic link=shell.CreateShortcut(LoginLink);
            link.TargetPath=Forms.Application.ExecutablePath;
            link.Arguments="--tray";link.WorkingDirectory=Root;link.Save();
        }else if(File.Exists(LoginLink))File.Delete(LoginLink);
    }
}
