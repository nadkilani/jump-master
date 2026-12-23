using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;

// The pictures of the app on the website (docs/site-writing.md), taken by the self-test on Windows at twice the size:
// real windows, filled with made-up people, files and hotels. No model is asked and nothing outside a temporary folder is touched.
partial class Desktop {
    // Snapshots the other self-tests take that the site shows too.
    static readonly string[] SitePictures={"A-light-home-live","A-light-companion-live"};

    async Task Check_SitePictures(){
        if(Theme.Look!="A")return;   // the look the app ships with
        int vendor=cfg.Vendor,scope=Scope.SelectedIndex,items=Scope.Items.Count,ids=identities.Count;
        string identity=cfg.ScopeIdentity,from=tableFrom,file=tableFile,asked=tableTask,app=tableApp,formed=formApp,palette=Theme.Current.Name;
        var place=tidyPlace;
        string root=Path.Combine(Path.GetTempPath(),"jm-site-"+Guid.NewGuid().ToString("N"));
        try{
            Restore();Back();cfg.Vendor=VendorGemini;Theme.Use("light");
            Scope.Items.Add("chrome   \u00b7   4324");identities.Add("4324-1");Scope.SelectedIndex=Scope.Items.Count-1;
            tableFrom="Chrome";tableApp="4324-1";tableFile=@"C:\x\Maya Chen CV.pdf";
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"form_fields\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"pages\":2,\"more\":false,\"missing\":[\"Password\"],\"items\":["+
                "{\"field\":\"Full name\",\"value\":\"Maya Chen\",\"where\":\"1\",\"check\":[]},{\"field\":\"Email\",\"value\":\"maya@example.com\",\"where\":\"1\",\"check\":[]},"+
                "{\"field\":\"City\",\"value\":\"Lisbon\",\"where\":\"1\",\"check\":[]},{\"field\":\"Current role\",\"value\":\"Product designer\",\"where\":\"2\",\"check\":[]}]}"));
            await Settle();
            if(formWindow==null)throw new Exception("Site pictures: no form");
            SaveSnapshot("site-form",formWindow,2);formWindow.Close();
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"screen_dates\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"left\":0,\"items\":["+
                "{\"what\":\"Flight to Lisbon\",\"place\":\"Gate B22\",\"start\":\"2027-03-12 18:05\",\"end\":\"2027-03-13 06:20\",\"zone\":\"America/New_York\",\"end_zone\":\"Europe/Lisbon\",\"check\":[]},"+
                "{\"what\":\"Hotel in Alfama\",\"place\":\"\",\"start\":\"2027-03-13\",\"end\":\"2027-03-17\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]}]}"));
            await Settle();
            if(dateWindow==null)throw new Exception("Site pictures: no dates");
            SaveSnapshot("site-dates",dateWindow,2);dateWindow.Close();
            tableTask="Put these hotels in a spreadsheet";tableFile=null;
            Dispatch(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"screen_table\",\"text\":\"\",\"problem\":\"\",\"aimed\":false,\"columns\":[\"Hotel\",\"Price\",\"Rating\"],"+
                "\"rows\":[[\"Casa Azul\",\"$142\",\"9.1\"],[\"Miradouro\",\"$168\",\"8.8\"],[\"Rua Nova\",\"$119\",\"8.6\"],[\"Tejo House\",\"$187\",\"9.3\"],[\"Alma Rooms\",\"$131\",\"8.9\"],[\"Largo Inn\",\"$154\",\"9.0\"],[\"Sol Nascente\",\"$176\",\"9.2\"]],\"check\":[]}"));
            await Settle();
            if(tableWindow==null)throw new Exception("Site pictures: no table");
            SaveSnapshot("site-table",tableWindow,2);tableWindow.Close();
            Directory.CreateDirectory(root);
            foreach(var name in new[]{"Boarding pass.pdf","Lease 2027.pdf","Syllabus.pdf","Budget.xlsx","Trip costs.xlsx","IMG_4021.jpg","IMG_4022.jpg","IMG_4023.jpg","Setup.exe"})File.WriteAllText(Path.Combine(root,name),name);
            tidyPlace=delegate{return root;};
            await TidyOpen(TidyRules.Match(NoKeyTask));await Settle();
            if(tidyWindow==null)throw new Exception("Site pictures: no files to sort");
            SaveSnapshot("site-sort",tidyWindow,2);tidyWindow.Close();
            SlidesShow(@"C:\x\Bees.pdf");
            SlidesEvent(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"slides_ready\",\"title\":\"How bees find flowers\",\"under\":\"Biology, week 3\",\"pages\":4,\"more\":false,\"aimed\":false,\"slides\":["+
                "{\"title\":\"Bees see colours we cannot\",\"points\":[\"Ultraviolet marks lead to the nectar\",\"Red looks black to a bee\"],\"say\":\"Start with the photo of the poppy.\",\"page\":2,\"check\":[]},"+
                "{\"title\":\"Scent guides them from afar\",\"points\":[\"Each flower has a smell of its own\",\"They remember the best ones\"],\"say\":\"\",\"page\":3,\"check\":[]}]}"));
            await Settle();
            SaveSnapshot("site-slides",slideWindow,2);slideWindow.Close();
            FileDatesShow(@"C:\x\Biology syllabus.pdf");
            FileDatesEvent(json.Deserialize<Dictionary<string,object>>("{\"kind\":\"file_dates\",\"pages\":6,\"more\":false,\"full\":false,\"left\":0,\"aimed\":false,\"items\":["+
                "{\"what\":\"Essay 1 due\",\"place\":\"\",\"start\":\"2027-02-12\",\"end\":\"\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]},"+
                "{\"what\":\"Midterm\",\"place\":\"Room 120\",\"start\":\"2027-03-04\",\"end\":\"\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]},"+
                "{\"what\":\"Final paper due\",\"place\":\"\",\"start\":\"2027-05-07\",\"end\":\"\",\"zone\":\"\",\"end_zone\":\"\",\"check\":[]}]}"));
            await Settle();
            SaveSnapshot("site-deadlines",dateWindow,2);DatesClose();
            Theme.Use("dark");
            ReviewAction("Outlook","Send email\n\nTo: ribeiro@example.edu\nSubject: Essay draft","site",new ArrayList{110.0,120.0,440.0,200.0},seconds:600);
            await Settle();
            if(actionReview==null)throw new Exception("Site pictures: no review");
            SaveSnapshot("site-review",actionReview,2);Decide(false);
        }finally{
            if(actionReview!=null)Decide(false);
            tidyPlace=place;
            foreach(var w in new[]{formWindow,dateWindow,tableWindow,tidyWindow,slideWindow})if(w!=null)w.Close();
            tableFrom=from;tableFile=file;tableTask=asked;tableApp=app;formApp=formed;cfg.Vendor=vendor;Theme.Use(palette);
            while(Scope.Items.Count>items)Scope.Items.RemoveAt(Scope.Items.Count-1);
            while(identities.Count>ids)identities.RemoveAt(identities.Count-1);
            Scope.SelectedIndex=scope;cfg.ScopeIdentity=identity;Back();
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }
}
