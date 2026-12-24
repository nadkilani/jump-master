using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using Path = System.IO.Path;

// #38: more model services, a custom server address with its own key, and a
// model list to choose from. Python side: pc/freefall_pc/features/endpoints.py.
//
// Vendor indexes (App.cs Vendors): 0 demo, 1 OpenAI, 2 Anthropic, 3 Gemini,
// 4 OpenRouter, 5 Ollama, 6 LM Studio, 7 local commands, 8 DeepSeek, 9 Vercel
// AI Gateway, 10 custom server, 11 ChatGPT plan.
partial class Desktop {
    public partial class Profile {
        // The address per service ("" = its default), and the address each saved key belongs to.
        public string[] Addresses=new string[Vendors.Length], KeyAddresses=new string[Vendors.Length];
    }
    const int VendorOllama=5, VendorLmStudio=6, VendorCustom=10, VendorChatGpt=11;
    // Services whose key is required: it goes to the service's own host only.
    static bool NeedsKey(int v){return (v>=1 && v<=4) || v==8 || v==9;}
    // Services that take a key: the custom server's is optional.
    static bool TakesKey(int v){return NeedsKey(v) || v==VendorCustom;}
    static bool TakesAddress(int v){return v==VendorOllama || v==VendorLmStudio || v==VendorCustom;}
    static readonly string[] VendorHosts={"","api.openai.com","api.anthropic.com","generativelanguage.googleapis.com",
        "openrouter.ai","","","","api.deepseek.com","ai-gateway.vercel.sh","",""};

    // Suggestions are not a guarantee of access. Review against the service list at release. Each has a price in
    // freefall_pc/prices.py (test_usage.py).
    static readonly Dictionary<int,string[]> Suggestions=new Dictionary<int,string[]>{
        {1,new[]{"gpt-4.1-mini"}},
        {2,new[]{"claude-sonnet-5-5","claude-opus-5-5","claude-haiku-5-5","claude-fable-5-2"}},
        {3,new[]{GeminiDefault,"gemini-3.5-flash-lite"}},
        {8,new[]{"deepseek-flash"}},
    };
    static readonly string[] CatalogVendors={"","","","","openrouter","","","","","vercel","",""};

    string VendorNote(int v){return (unsaved==null?"":unsaved.TasksNote(Names))+ServiceNote(v);}
    string ServiceNote(int v){
        if(v==0)return "Offline demo runs a fixed example on a simulated screen, with no key or network.";
        if(v==7)return "Local commands read the app you choose on this PC, with no model or network.";
        if(v==VendorOllama || v==VendorLmStudio)return "Start your model on this PC, then enter its exact name above.";
        if(v==VendorCustom)return "Your server receives your task and what you share. The key is saved for this address only.";
        if(v==VendorChatGpt)return "Uses the Codex CLI you installed and signed in to. Jump Master never installs it or reads its sign-in.";
        string note=Names[v]+" receives your task and what you share. Use may cost money. Windows encrypts the saved key for your account.";
        if(v==3 && (Model.Text.Trim()=="gemini-2.5-flash" || Model.Text.Trim()=="models/gemini-2.5-flash"))
            note+=" If this model is unavailable, try "+GeminiDefault+" from the model list.";
        return note;
    }
    static string Normal(string url){return (url??"").Trim().TrimEnd('/');}
    static string HostOf(string url){
        Uri u;
        return Uri.TryCreate(Normal(url),UriKind.Absolute,out u)?(u.IsDefaultPort?u.Host:u.Host+":"+u.Port):"";
    }
    // The address the task will use, or "" for the service's default.
    string AddressFor(int v){return TakesAddress(v)?Normal(cfg.Addresses[v]):"";}

    TextBox address;
    Button pick;
    FrameworkElement addressRow, pickRow;
    bool loadingAddress;

    void Init_Models(){
        // Settings saved before these services existed: give the new ones their defaults.
        if(cfg.Models.Length<Vendors.Length)Array.Resize(ref cfg.Models,Vendors.Length);
        if(cfg.Keys.Length<Vendors.Length)Array.Resize(ref cfg.Keys,Vendors.Length);
        if(cfg.Addresses==null || cfg.Addresses.Length<Vendors.Length)Array.Resize(ref cfg.Addresses,Vendors.Length);
        if(cfg.KeyAddresses==null || cfg.KeyAddresses.Length<Vendors.Length)Array.Resize(ref cfg.KeyAddresses,Vendors.Length);
        for(int i=0;i<Vendors.Length;i++){
            if(cfg.Models[i]==null)cfg.Models[i]=Models[i];
            if(cfg.Addresses[i]==null)cfg.Addresses[i]="";
            if(cfg.KeyAddresses[i]==null)cfg.KeyAddresses[i]="";
        }
        AddSettingsSection(null,110,delegate{
            address=Ui.TextField("Server address",300);
            address.TextChanged+=delegate{
                // A key belongs to the address it was typed or saved for: another address starts with no key.
                int v=Vendor.SelectedIndex;
                if(!loadingAddress && unsaved!=null && unsaved.Readdressed(v,address.Text,Normal) && v==VendorCustom)Secret.Clear();
            };
            addressRow=Ui.Field("Server address",address);
            pick=Ui.Secondary("Choose a model","Choose a model from a list",delegate{ChooseModel();});
            pick.HorizontalAlignment=HorizontalAlignment.Left;
            pickRow=pick;
            Model.TextChanged+=delegate{if(Vendor.SelectedIndex==3)Privacy.Text=VendorNote(3);};
            Vendor.SelectionChanged+=delegate{ShowModelRows();};
            var s=new StackPanel();s.Children.Add(addressRow);s.Children.Add(pickRow);
            return s;
        },delegate(Profile p){ShowModelRows();},
        delegate(Profile p){
            foreach(int v in unsaved.ToSave()){
                string url=TakesAddress(v)?Normal(unsaved.Addresses[v]):"";
                p.Addresses[v]=url;
                // The key typed now is for the address typed now; no key, no address.
                p.KeyAddresses[v]=TakesKey(v) && !String.IsNullOrEmpty(p.Keys[v])?url:"";
            }
        },delegate{
            if(unsaved==null)return null;   // Settings is closed: nothing was typed
            foreach(int v in unsaved.ToSave()){
                string problem=AddressProblem(v,Normal(unsaved.Addresses[v]));
                if(problem!=null)return ServiceProblem(v,address,problem);
            }
            return null;
        });
        AddRequestFields(delegate(RunPlan plan,Dictionary<string,object> request){
            int v=plan.Vendor;
            string url=AddressFor(v);
            if(url!="")request["base_url"]=url;
            if(v==VendorCustom && !String.IsNullOrEmpty(cfg.Keys[v]))request["key_for"]=Normal(cfg.KeyAddresses[v]);
        });
        AddRunCheck(delegate(RunPlan plan){
            int v=plan.Vendor;
            if(v==VendorCustom && AddressFor(v)=="")return "Enter the server address in Settings.";
            if(v==VendorCustom && !String.IsNullOrEmpty(cfg.Keys[v]) && Normal(cfg.KeyAddresses[v])!=AddressFor(v))
                return "The key was saved for another address. Enter the key for this address in Settings.";
            return null;
        });
        AddApprovalLine(delegate(RunPlan plan){
            Uri u;
            if(!Uri.TryCreate(AddressFor(plan.Vendor),UriKind.Absolute,out u))return null;
            string host=HostOf(u.ToString());
            return u.IsLoopback?"The model runs on this PC at "+host+".":"The model runs at "+host+".";
        });
    }
    static string AddressProblem(int v,string url){
        if(!TakesAddress(v))return null;
        if(url=="")return v==VendorCustom?"Enter the server address.":null;
        Uri u;
        if(!Uri.TryCreate(url,UriKind.Absolute,out u) || (u.Scheme!="https" && u.Scheme!="http") || u.UserInfo!="" || u.Query!="" || u.Fragment!="")
            return "Enter the server address as https://host/v1, or http://127.0.0.1:port/v1 on this PC.";
        if(u.Scheme=="http" && !u.IsLoopback)return "Use https:// for a server on another computer.";
        return null;
    }
    void ShowModelRows(){
        int v=Vendor.SelectedIndex;
        if(v<0 || address==null)return;
        loadingAddress=true;
        try{address.Text=(unsaved==null?cfg.Addresses[v]:unsaved.Addresses[v])??"";}finally{loadingAddress=false;}
        addressRow.Visibility=Show(TakesAddress(v));
        pickRow.Visibility=Show(Suggestions.ContainsKey(v) || CatalogVendors[v]!="");
    }

    // ---- choosing a model
    static string CatalogFolder{get{return Path.Combine(Folder,"catalog");}}
    void ChooseModel(){
        int v=Vendor.SelectedIndex;
        var menu=new ContextMenu{PlacementTarget=pick};
        string[] names;
        if(Suggestions.TryGetValue(v,out names)){
            foreach(var n in names)menu.Items.Add(ModelItem(n,"not checked, cost estimated"));
        }
        if(CatalogVendors[v]!=""){
            var load=new MenuItem{Header="Load the list from "+VendorHosts[v]};
            load.Click+=async delegate{await LoadCatalog(v,true);};
            menu.Items.Add(load);
            var saved=new MenuItem{Header="Show the saved list"};
            saved.Click+=async delegate{await LoadCatalog(v,false);};
            menu.Items.Add(saved);
        }
        menu.IsOpen=true;
    }
    MenuItem ModelItem(string id,string mark){
        var item=new MenuItem{Header=Ui.Facts(id,mark)};
        item.Click+=delegate{Model.Text=id;};
        return item;
    }
    // The list is fetched only here, when asked: a plain GET of the service's public
    // list, with no key, task or screen (endpoints.py). Only models that take images.
    async Task LoadCatalog(int v,bool refresh){
        pick.IsEnabled=false;
        try{
            var args=new List<string>{"catalog",CatalogVendors[v],CatalogFolder};
            if(refresh)args.Add("refresh");
            var answer=await Query(args.ToArray());
            if(!(answer.ContainsKey("ok") && answer["ok"] is bool && (bool)answer["ok"])){
                object why;answer.TryGetValue("error",out why);
                MessageBox.Show(win,(why as string)??"Could not load the model list.","Settings");return;
            }
            var menu=new ContextMenu{PlacementTarget=pick};
            bool savedCopy=answer.ContainsKey("saved_copy") && answer["saved_copy"] is bool && (bool)answer["saved_copy"];
            menu.Items.Add(new MenuItem{Header=(savedCopy?"Saved list from ":"List from ")+answer["fetched"],IsEnabled=false});
            var models=answer["models"] as System.Collections.ArrayList;
            int shown=0;
            if(models!=null)foreach(var row in models){
                var m=row as Dictionary<string,object>;
                if(m==null || !(m["id"] is string))continue;
                bool tested=m.ContainsKey("tested") && m["tested"] is bool && (bool)m["tested"];
                menu.Items.Add(ModelItem((string)m["id"],tested?"tested with Jump Master":"not tested"));
                if(++shown>=300)break;
            }
            menu.IsOpen=true;
        }finally{pick.IsEnabled=true;}
    }
    // One settings question to the worker runtime: bridge.py --query, one JSON line back.
    // No task and no key is passed; the worker scrubs its environment first.
    async Task<Dictionary<string,object>> Query(params string[] args){
        var start=new ProcessStartInfo(Path.Combine(Root,"runtime","python.exe"),
            "-I -B bridge.py --query "+String.Join(" ",args.Select(a=>"\""+a.Replace("\"","")+"\""))){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=Path.Combine(Root,"runtime"),
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
        try{
            return await Task.Run(delegate{
                using(var p=Process.Start(start)){
                    p.StandardInput.Close();
                    var err=p.StandardError.ReadToEndAsync();
                    string line=p.StandardOutput.ReadLine();
                    if(!p.WaitForExit(60000)){try{p.Kill();}catch(InvalidOperationException){}}
                    err.Wait();
                    return String.IsNullOrEmpty(line)?new Dictionary<string,object>():json.Deserialize<Dictionary<string,object>>(line);
                }
            });
        }catch(Exception e){
            return new Dictionary<string,object>{{"ok",false},{"error","Jump Master could not answer this ("+e.GetType().Name+")."}};
        }
    }

    async Task Check_Models(){
        // Every service has a name, a default model slot and a host rule.
        if(Names.Length!=Vendors.Length || Models.Length!=Vendors.Length || VendorHosts.Length!=Vendors.Length || CatalogVendors.Length!=Vendors.Length)
            throw new Exception("Model service tables differ in length");
        Edit();
        Vendor.SelectedIndex=3;
        if(new Profile().Models[3]!=GeminiDefault || Suggestions[3][0]!=GeminiDefault)
            throw new Exception("Gemini defaults disagree");
        Model.Text="gemini-2.5-flash";
        if(Model.Text!="gemini-2.5-flash" || !Privacy.Text.Contains(GeminiDefault))
            throw new Exception("Cannot recover from an unavailable Gemini model");
        Model.Text="my-model";
        if(Privacy.Text.Contains(GeminiDefault))throw new Exception("Stale Gemini model hint");
        Vendor.SelectedIndex=VendorCustom;
        if(addressRow.Visibility!=Visibility.Visible || !Secret.IsEnabled)throw new Exception("Custom server settings failed");
        address.Text="http://192.168.1.9:8000/v1";
        if(ValidateSettings()==null)throw new Exception("Cleartext address to another computer accepted");
        address.Text="https://gw.example.com/v1";Model.Text="m";
        if(ValidateSettings()!=null)throw new Exception("https address refused: "+ValidateSettings());
        // A new address never keeps the old key.
        cfg.KeyAddresses[VendorCustom]="https://old.example.com/v1";
        Secret.Password="sk-old";
        address.Text="https://new.example.com/v1";
        if(Secret.Password!="")throw new Exception("Old key kept for a new address");
        Secret.Password="made-up";
        address.Text="https://old.example.com/v1";
        if(Secret.Password!="")throw new Exception("A key typed for one address kept for the saved one");
        Vendor.SelectedIndex=2;
        if(addressRow.Visibility==Visibility.Visible || pickRow.Visibility!=Visibility.Visible)throw new Exception("Anthropic rows failed");
        Vendor.SelectedIndex=cfg.Vendor;
        Back();
        // Two keys in one visit: both are saved, each at its service, and none is kept after Settings closes.
        Edit();
        string first="sk-"+"proj-"+new string('x',40), second="AI"+"za"+new string('x',35);
        Vendor.SelectedIndex=VendorCustom;Model.Text="m";address.Text="https://gw.example.com/v1";Secret.Password="made-up";
        Vendor.SelectedIndex=1;Secret.Password=first;
        Vendor.SelectedIndex=3;Secret.Password=second;
        if(ValidateSettings()!=null)throw new Exception("Two keys in one visit refused: "+ValidateSettings());
        var next=json.Deserialize<Profile>(json.Serialize(cfg));
        SaveSettings(next);
        if(next.Vendor!=3 || next.Keys[1]!=first || next.Keys[3]!=second)throw new Exception("Two keys in one visit: one was lost");
        if(next.Keys[VendorCustom]!="made-up" || next.Addresses[VendorCustom]!="https://gw.example.com/v1" || next.KeyAddresses[VendorCustom]!="https://gw.example.com/v1")
            throw new Exception("The custom server's key was saved without its address");
        // Save stops at a service with no model name. Its fields are shown; tasks keep the chosen service.
        Vendor.SelectedIndex=9;Model.Text="";Secret.Password="vck"+"_"+new string('x',40);
        Vendor.SelectedIndex=3;
        string why=ValidateSettings();
        if(why==null || Vendor.SelectedIndex!=9 || !why.Contains(Names[9]))throw new Exception("Save did not show the service with no model name: "+why);
        Model.Text="m";
        if(ValidateSettings()!=null)throw new Exception("Two services refused: "+ValidateSettings());
        SaveSettings(next);
        if(next.Vendor!=3 || next.Models[9]!="m")throw new Exception("Save changed the service for tasks to "+Names[next.Vendor]);
        // It is not a dead end: the note says which service tasks will use, and the button takes the shown one.
        if(!Privacy.Text.StartsWith("Your tasks will use "+Names[3]) || useShown.Visibility!=Visibility.Visible)throw new Exception("Nothing says which service tasks will use: "+Privacy.Text);
        useShown.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        SaveSettings(next);
        if(next.Vendor!=9 || Privacy.Text.StartsWith("Your tasks") || useShown.Visibility==Visibility.Visible || Model.Text!="m")throw new Exception("The shown service could not be used for tasks");
        liveKeyBox.Password="made-up";
        Vendor.SelectedIndex=1;
        if(unsaved.Chosen!=1)throw new Exception("A service picked after that was not used");
        if(Secret.Password!=first)throw new Exception("An unsaved key was gone after switching the service");
        ReturnHome();
        if(unsaved!=null || Secret.Password!="" || liveKeyBox.Password!="")throw new Exception("An unsaved key stayed in memory after a cancel");
        Edit();
        Vendor.SelectedIndex=1;
        if(Secret.Password!=(cfg.Keys[1]??""))throw new Exception("Cancel kept a key");
        ReturnHome();
        await Task.Yield();
    }
}
