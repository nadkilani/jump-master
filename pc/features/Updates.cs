using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

// Check for updates (issue 35). The Python half is pc/freefall_pc/features/updates.py:
// it reads this repository's releases, checks the signed manifest against the keys
// pinned in the build, and downloads and hashes the installer. It runs when the person
// presses "Check for updates", and once a day on its own (there is no switch). Nothing
// is installed until they press "Install <version>"; then the file is hashed again
// here, held open so it cannot change, and handed to Windows Installer with its own UI.
partial class Desktop {
    const string AppVersion="0.5.36";                     // pc/VERSION and updates.VERSION say the same
    const string UpdateInstaller="JumpMaster-Setup-x64.msi";
    const string UpdateNotesPrefix="https://github.com/nadkilani/jump-master/releases/tag/v";   // the pinned feed
    static readonly Regex UpdateVersionPattern=new Regex(@"^(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})$");
    static readonly Regex UpdateHashPattern=new Regex(@"^[0-9a-f]{64}$");
    static readonly string UpdateFolder=Path.Combine(Folder,"updates");
    static readonly string UpdateStamp=Path.Combine(Folder,"update-check.txt");

    TextBlock updateFacts;
    Button updateCheck, updateInstall, updateNotes;
    string updateOffered;            // a newer version the last check found, or null
    string updateStatus="Not checked";
    bool updateWorking;
    DispatcherTimer updateTimer;

    void Init_Updates(){
        if(DesktopPreview)return;
        AddSettingsSection("Updates",930,delegate{
            updateFacts=Ui.FactLine();
            updateCheck=Ui.Secondary("Check for updates","Check for updates",delegate{var t=CheckForUpdates(false);});
            updateInstall=Ui.Secondary("Install","Install the update",delegate{var t=InstallUpdate();});
            updateNotes=Ui.Plain("Release notes","Open the release notes in your browser",OpenUpdateNotes);
            updateCheck.Margin=updateInstall.Margin=Theme.After;
            var buttons=new StackPanel{Orientation=Orientation.Horizontal};
            buttons.Children.Add(updateCheck);buttons.Children.Add(updateInstall);buttons.Children.Add(updateNotes);
            ShowUpdate();
            return Ui.Rows(updateFacts,buttons);
        },null,null,null);
        if(!testing){
            updateTimer=new DispatcherTimer{Interval=TimeSpan.FromMinutes(2)};
            updateTimer.Tick+=delegate{updateTimer.Interval=TimeSpan.FromHours(1);var t=DailyUpdateCheck();};
            updateTimer.Start();
        }
    }

    // One line of status: the version as a fact, then what the last check found.
    void ShowUpdate(){
        if(updateFacts==null)return;
        updateFacts.Text=Ui.Facts("Version "+AppVersion,updateStatus);
        bool offer=updateOffered!=null;
        updateInstall.Content="Install "+(offer?updateOffered:"");
        System.Windows.Automation.AutomationProperties.SetName(updateInstall,offer?"Install version "+updateOffered:"Install the update");
        updateInstall.Visibility=updateNotes.Visibility=Show(offer);
        updateCheck.IsEnabled=updateInstall.IsEnabled=!updateWorking;
    }

    // The daily check: at most once in 24 hours. A settings file with the old switch
    // (UpdateDaily) still loads: JavaScriptSerializer skips the field, and the check runs.
    async Task DailyUpdateCheck(){
        if(updateWorking || testing)return;
        DateTime last;
        try{
            if(File.Exists(UpdateStamp) && DateTime.TryParse(File.ReadAllText(UpdateStamp).Trim(),null,System.Globalization.DateTimeStyles.RoundtripKind,out last)
               && last<=DateTime.UtcNow && DateTime.UtcNow-last<TimeSpan.FromHours(24))return;
            Directory.CreateDirectory(Folder);
            File.WriteAllText(UpdateStamp,DateTime.UtcNow.ToString("o"));
        }catch(IOException){return;}
        catch(UnauthorizedAccessException){return;}
        await CheckForUpdates(true);
    }

    async Task CheckForUpdates(bool daily){
        if(updateWorking)return;
        updateWorking=true;updateOffered=null;updateStatus="Checking for updates";ShowUpdate();
        try{
            var r=await RunUpdates("check",TimeSpan.FromMinutes(2));
            string status=UpdateField(r,"status");
            string version=UpdateField(r,"version");
            if(status=="available" && UpdateNewer(version)){
                updateOffered=version;updateStatus=version+" is available";
                if(daily && !Busy)Add("Update","Version "+version+" is available. Install it from Settings.");
            }
            else if(status=="available")updateStatus="The release is not newer than this build, so it was refused";
            else if(status=="up_to_date")updateStatus="Up to date";
            else if(status=="not_set_up")updateStatus="Updates are not set up in this build";
            else if(status=="no_build")updateStatus=version+" has no Windows build";
            else updateStatus=UpdateField(r,"error")??"The update check failed";
        }catch(Exception e){updateStatus=e.Message;}
        finally{updateWorking=false;ShowUpdate();}
    }

    async Task InstallUpdate(){
        string version=updateOffered;
        if(updateWorking || version==null || !UpdateNewer(version))return;
        if(Busy){updateStatus="Stop the task before installing "+version;ShowUpdate();return;}
        updateWorking=true;updateStatus="Downloading "+version;ShowUpdate();
        bool handedOver=false;
        try{
            string dir=NewUpdateFolder();
            var r=await RunUpdates("download --to \""+dir+"\"",TimeSpan.FromMinutes(30));
            if(UpdateField(r,"status")!="downloaded")throw new Exception(UpdateField(r,"error")??"The download failed");
            if(UpdateField(r,"version")!=version)throw new Exception("The download is not version "+version+", so it was refused");
            long size;
            if(!Int64.TryParse(Convert.ToString(r.ContainsKey("size")?r["size"]:null,System.Globalization.CultureInfo.InvariantCulture),out size))
                throw new Exception("The download has no size, so it was refused");
            updateStatus="Checking "+version;ShowUpdate();
            var held=OpenVerifiedInstaller(UpdateField(r,"path"),dir,UpdateField(r,"sha256"),size);
            // Held open with read sharing only until Jump Master closes: the file cannot change
            // between this check and Windows Installer reading it.
            var start=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"msiexec.exe"),"/i \""+held.Name+"\""){UseShellExecute=false};
            Process.Start(start).Dispose();
            handedOver=true;
            updateStatus="The installer is open for "+version;ShowUpdate();
            // Close so the installer can replace this app's files; Finish on its last page opens the new one (pc/installer.py).
            win.Close();
        }catch(Exception e){updateStatus=e.Message;}
        finally{if(!handedOver){updateWorking=false;ShowUpdate();}}
    }

    void OpenUpdateNotes(){
        string url=UpdateNotesUrl(updateOffered);
        if(url!=null)Process.Start(new ProcessStartInfo(url){UseShellExecute=true}).Dispose();
    }
    static string UpdateNotesUrl(string version){
        return version!=null && UpdateVersionPattern.IsMatch(version)?UpdateNotesPrefix+version:null;
    }

    // ---- the Python half
    async Task<Dictionary<string,object>> RunUpdates(string args,TimeSpan limit){
        string runtime=Path.Combine(Root,"runtime");
        var start=new ProcessStartInfo(Path.Combine(runtime,"python.exe"),"-I -B -m freefall_pc.features.updates "+args){
            UseShellExecute=false,CreateNoWindow=true,WorkingDirectory=runtime,
            RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8};
        using(var p=Process.Start(start)){
            var output=p.StandardOutput.ReadToEndAsync();
            var errors=p.StandardError.ReadToEndAsync();
            if(await Task.WhenAny(output,Task.Delay(limit))!=output){
                try{p.Kill();}catch(InvalidOperationException){}
                throw new Exception("The update check took too long and was stopped");
            }
            await errors;p.WaitForExit();
            string[] lines=output.Result.Trim().Split('\n');
            var r=json.Deserialize<Dictionary<string,object>>(lines[lines.Length-1]);
            if(r==null || UpdateField(r,"status")==null)throw new Exception("The update check gave no answer");
            return r;
        }
    }
    static string UpdateField(Dictionary<string,object> r,string key){
        object v;
        return r!=null && r.TryGetValue(key,out v)?v as string:null;
    }

    // ---- versions
    static int[] UpdateVersionParts(string v){
        var m=v==null?null:UpdateVersionPattern.Match(v);
        if(m==null || !m.Success)return null;
        return new[]{Int32.Parse(m.Groups[1].Value),Int32.Parse(m.Groups[2].Value),Int32.Parse(m.Groups[3].Value)};
    }
    // Strictly newer than this build: never the same version, never a downgrade.
    static bool UpdateNewer(string version){
        int[] a=UpdateVersionParts(version), b=UpdateVersionParts(AppVersion);
        if(a==null || b==null)return false;
        for(int i=0;i<3;i++)if(a[i]!=b[i])return a[i]>b[i];
        return false;
    }

    // ---- the downloaded installer
    // A fresh folder for one download, in this account's local app data. Older downloads go.
    static string NewUpdateFolder(){
        Directory.CreateDirectory(UpdateFolder);
        if((File.GetAttributes(UpdateFolder)&FileAttributes.ReparsePoint)!=0)throw new Exception("The update folder is a link, so nothing was downloaded");
        foreach(var old in Directory.GetDirectories(UpdateFolder)){
            try{Directory.Delete(old,true);}catch(IOException){}catch(UnauthorizedAccessException){}
        }
        string dir=Path.Combine(UpdateFolder,Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        string other=WritableByOthers(dir,true)??WritableByOthers(UpdateFolder,true);
        if(other!=null)throw new Exception("Another account can change the update folder, so nothing was downloaded");
        return dir;
    }

    // Opens the installer for reading with read sharing only, then checks, on that open
    // file: it is the expected name in the folder made for this download, not a link,
    // writable by no other account, and has the size and SHA-256 of the signed manifest.
    // Returns the open file, or throws and leaves nothing open.
    static FileStream OpenVerifiedInstaller(string path,string dir,string sha256,long size){
        if(path==null || sha256==null || !UpdateHashPattern.IsMatch(sha256))throw new Exception("The download has no checksum, so it was refused");
        string full=Path.GetFullPath(path);
        if(!String.Equals(Path.GetDirectoryName(full),Path.GetFullPath(dir),StringComparison.OrdinalIgnoreCase) ||
           !String.Equals(Path.GetFileName(full),UpdateInstaller,StringComparison.Ordinal))
            throw new Exception("The download is not where Jump Master put it, so it was refused");
        var held=new FileStream(full,FileMode.Open,FileAccess.Read,FileShare.Read);
        try{
            if((File.GetAttributes(full)&FileAttributes.ReparsePoint)!=0)throw new Exception("The download is a link, so it was refused");
            if(WritableByOthers(full,false)!=null || WritableByOthers(dir,true)!=null)
                throw new Exception("Another account can change the download, so it was refused");
            if(held.Length!=size)throw new Exception("The download does not have the size of the signed release, so it was refused");
            string got;
            using(var h=SHA256.Create())got=BitConverter.ToString(h.ComputeHash(held)).Replace("-","").ToLowerInvariant();
            if(got!=sha256)throw new Exception("The download does not match the signed release, so it was refused");
            held.Position=0;
            return held;
        }catch{held.Dispose();throw;}
    }

    // The first account other than this one, SYSTEM and Administrators that may write,
    // delete or re-permission the file or folder, or null when there is none.
    static string WritableByOthers(string path,bool folder){
        var me=WindowsIdentity.GetCurrent().User;
        var trusted=new HashSet<SecurityIdentifier>{me,
            new SecurityIdentifier(WellKnownSidType.LocalSystemSid,null),
            new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid,null)};
        FileSystemSecurity acl=folder?(FileSystemSecurity)Directory.GetAccessControl(path):File.GetAccessControl(path);
        var owner=acl.GetOwner(typeof(SecurityIdentifier)) as SecurityIdentifier;
        if(owner==null || !trusted.Contains(owner))return owner==null?"unknown owner":owner.Value;
        const FileSystemRights write=FileSystemRights.WriteData|FileSystemRights.AppendData|FileSystemRights.WriteAttributes|
            FileSystemRights.WriteExtendedAttributes|FileSystemRights.Delete|FileSystemRights.DeleteSubdirectoriesAndFiles|
            FileSystemRights.ChangePermissions|FileSystemRights.TakeOwnership;
        foreach(FileSystemAccessRule rule in acl.GetAccessRules(true,true,typeof(SecurityIdentifier))){
            if(rule.AccessControlType!=AccessControlType.Allow || (rule.FileSystemRights&write)==0)continue;
            if((rule.PropagationFlags&PropagationFlags.InheritOnly)!=0)continue;   // applies to children, not here
            var sid=rule.IdentityReference as SecurityIdentifier;
            if(sid==null || !trusted.Contains(sid))return sid==null?"unknown":sid.Value;
        }
        return null;
    }

    async Task Check_Updates(){
        // The daily check is on for everyone, with no switch, and an old settings file that
        // had it off still loads.
        if(json.Deserialize<Profile>("{\"UpdateDaily\":false,\"Marks\":false}").Marks)throw new Exception("An old settings file with the daily update switch did not load");
        if(!DesktopPreview && Ui.SettingsCaptions(sections.First(s=>s.Title=="Updates").View).Any())
            throw new Exception("Updates still has a switch: "+String.Join(", ",Ui.SettingsCaptions(sections.First(s=>s.Title=="Updates").View)));
        // The versions around this build's own, so the check holds for every release.
        int[] own=UpdateVersionParts(AppVersion);
        string next=own[0]+"."+own[1]+"."+(own[2]+1), major=(own[0]+1)+".0.0", older=own[0]+"."+own[1]+"."+(own[2]-1);
        if(UpdateNewer(AppVersion) || UpdateNewer("0.2.9") || UpdateNewer(own[0]+"."+own[1]) || UpdateNewer("v9.0.0") || (own[2]>0 && UpdateNewer(older)) || !UpdateNewer(next) || !UpdateNewer(major))
            throw new Exception("Update version comparison failed");
        if(UpdateNotesUrl("0.4.0")!=UpdateNotesPrefix+"0.4.0" || UpdateNotesUrl("0.4.0/../x")!=null)throw new Exception("Release notes link failed");

        // The installer check, on a file in this account's temporary folder.
        string dir=Path.Combine(Path.GetTempPath(),"jump-master-update-check-"+Guid.NewGuid().ToString("N"));
        // Give the positive fixture a private ACL even on machines with a shared temp folder.
        // The later negative case still adds another writer and requires refusal.
        var security=new DirectorySecurity();
        security.SetAccessRuleProtection(true,false);
        using(var account=WindowsIdentity.GetCurrent()){
            security.AddAccessRule(new FileSystemAccessRule(account.User,FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
        }
        Directory.CreateDirectory(dir,security);
        try{
            string file=Path.Combine(dir,UpdateInstaller);
            var bytes=Encoding.ASCII.GetBytes("not really an installer");
            File.WriteAllBytes(file,bytes);
            string sha;
            using(var h=SHA256.Create())sha=BitConverter.ToString(h.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
            using(var held=OpenVerifiedInstaller(file,dir,sha,bytes.Length)){
                try{File.WriteAllText(file,"changed");throw new Exception("The verified installer could be changed while held");}
                catch(IOException){}
            }
            foreach(var bad in new[]{new[]{sha.Replace(sha[0],sha[0]=='0'?'1':'0'),bytes.Length.ToString()},new[]{sha,(bytes.Length+1).ToString()}}){
                bool refused=false;
                try{OpenVerifiedInstaller(file,dir,bad[0],Int64.Parse(bad[1])).Dispose();}catch(Exception){refused=true;}
                if(!refused)throw new Exception("A changed installer was accepted");
            }
            bool elsewhere=false;
            try{OpenVerifiedInstaller(file,Path.GetTempPath(),sha,bytes.Length).Dispose();}catch(Exception){elsewhere=true;}
            if(!elsewhere)throw new Exception("An installer outside its download folder was accepted");
            var acl=File.GetAccessControl(file);
            acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(WellKnownSidType.WorldSid,null),FileSystemRights.Write,AccessControlType.Allow));
            File.SetAccessControl(file,acl);
            bool shared=false;
            try{OpenVerifiedInstaller(file,dir,sha,bytes.Length).Dispose();}catch(Exception){shared=true;}
            if(!shared)throw new Exception("An installer others can change was accepted");
        }finally{try{Directory.Delete(dir,true);}catch(IOException){}catch(UnauthorizedAccessException){}}

        if(DesktopPreview){
            if(updateCheck!=null || updateInstall!=null || updateTimer!=null)
                throw new Exception("Preview exposed update controls");
            return;
        }
        // The real check, through the button's own path. Fail closed: with no pinned key it
        // says updates are not set up, offers nothing and asks nothing of the network.
        var keys=await RunUpdates("keys",TimeSpan.FromMinutes(1));
        object n;
        if(UpdateField(keys,"status")!="keys" || !keys.TryGetValue("keys",out n))throw new Exception("Update keys could not be read: "+UpdateField(keys,"error"));
        if(Convert.ToInt32(n)==0){
            await CheckForUpdates(false);
            if(updateFacts.Text!=Ui.Facts("Version "+AppVersion,"Updates are not set up in this build") || updateOffered!=null || updateInstall.Visibility==Visibility.Visible)
                throw new Exception("With no update key the check did not fail closed: "+updateFacts.Text);
        }
        CheckLog("updates "+updateFacts.Text);
        updateStatus="Not checked";updateOffered=null;ShowUpdate();
    }
}
