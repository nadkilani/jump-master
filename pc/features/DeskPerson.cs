// Whether a desk's page is a site's check that a person is there (pc/DESKS.md). Read from the page
// by code, not asked of the model: how the site answered, the words on a short page, and the frames
// that the known check services put on it. Jump Master never answers such a check, never sends it
// anywhere and never makes the browser look like another. It stops the desk and calls the person.
using System;
using System.Diagnostics;
using System.Globalization;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

static class DeskPerson {
    public enum Kind {None,Check,Refused}
    public sealed class Page {
        public Kind Kind;
        public string Doc="";           // which page it is: another load of the same address is another page
        public bool Ready;              // it has loaded
        public int Length, Fields;      // characters of its own text; boxes a person can type in
        public bool Maybe;              // it may still become a check
        public bool Secret;             // it shows a field for a code or a password: the person is in the middle of something
        // Nothing on it is the person's to do before a desk goes on.
        public bool Past {get{return Kind==Kind.None && !Maybe && Ready && Length>0 && !Secret;}}
    }
    public const int WaitSeconds=300;   // how long a desk waits for the person
    // What a page is, and with x and y (or the focus) whether input would land on a check's own box.
    // The desk's client asks the same of a page before each input it sends there: the same script stands
    // in clients/windows/src/desk.rs, and pc/tests/test_desk.py holds the two together. It gives the kind
    // (0 none, 1 a check, 2 refused, 3 may still become one), which page, how far it has loaded, its
    // text's length, its fields, whether the place is a check's box, the site, and whether a field for a
    // code or a password shows. A page that speaks of robots is long or has fields of its own, and a box
    // on a contact form is that form's. A frame of another site cannot be read: over most of a page with
    // next to no words of its own it is taken for a check, unless its address is a known viewer's.
    const string Script=@"function(x,y){
var d=document,W=innerWidth,H=innerHeight,n=performance.getEntriesByType('navigation')[0],status=n&&n.responseStatus||0;
var SERVICE=/(^|\.)(captcha-delivery\.com|hcaptcha\.com|arkoselabs\.com|funcaptcha\.com|geetest\.com|awswaf\.com|challenges\.cloudflare\.com)$/;
// What such a page says. PLAINLY is said by nothing else on so short a page.
var PLAINLY=/\b(?:verif(?:y|ying)|confirm|make sure|prove|show us|check(?:ing)? (?:if|that|whether))\b[^.\n?]{0,40}\byou(?:\W?re| are)\b[^.\n?]{0,30}\b(?:human|real user|real person|robot|bot)\b(?!\s*\?)|\bchecking your browser\b|\b(?:complete|solve|pass) (?:the|this|a) captcha\b|\bi\W?m not a robot\b|\bunusual (?:traffic|activity) (?:coming )?from (?:your|this) (?:computer|network|device|connection|ip|browser)\b/i;
var TYPE=/\b(?:type|enter|retype) (?:the|all the|these) (?:characters|letters|words|numbers|digits|text|code)\b[^.\n]{0,40}\b(?:you see|shown|image|picture)\b/i;
var ASKS=/\bare you (?:an? )?(?:human|robot|bot|real person)\b|\bhuman or (?:a )?(?:ro)?bot\b|\bbot or not\b|\bnot a (?:ro)?bot\b|\bdetected (?:some )?unusual (?:traffic|activity)\b|\bpress (?:and|&) hold\b|^\s*just a moment\b|\b(?:complete|solve|pass) (?:the|this|a) (?:security check|challenge)\b|\benable javascript and cookies to continue\b/i;
function up(e){
  if(e.parentElement)return e.parentElement;
  var r=e.getRootNode();
  if(r.host)return r.host;
  try{return r.defaultView&&r.defaultView.frameElement;}catch(z){return null;}
}
// The element at a point of the view, through open shadow roots and frames of the same site.
function at(px,py){
  var e=d.elementFromPoint(px,py);
  for(var i=0;i<20&&e;i++){
    var s=e.shadowRoot&&e.shadowRoot.elementFromPoint(px,py),f=null;
    if(s&&s!==e&&s.getRootNode()===e.shadowRoot){e=s;continue;}
    try{f=e.tagName==='IFRAME'?e.contentDocument:null;}catch(z){}
    if(!f)break;
    var b=e.getBoundingClientRect();px-=b.left+e.clientLeft;py-=b.top+e.clientTop;
    s=f.elementFromPoint(px,py);
    if(!s)break;
    e=s;
  }
  return e;
}
// A frame of another site, which cannot be read from here. One that only shows something is known by its address:
// a PDF, a map, a video, a document in a viewer.
var SHOWS=/\.pdf$|^[^\/]*\.google\.[a-z.]+\/maps\b|^(?:maps|docs|drive)\.google\.com\/|^(?:www\.)?openstreetmap\.org\/export\/|^(?:www\.)?bing\.com\/maps\/|^view\.officeapps\.live\.com\/|^(?:www\.)?youtube(?:-nocookie)?\.com\/embed\/|^player\.vimeo\.com\//i;
function source(e){try{return new URL(e.src||e.data||'',d.baseURI);}catch(z){return null;}}
function foreign(e){
  var u=source(e),f=null;
  if(!/^(IFRAME|FRAME|OBJECT|EMBED)$/.test(e.tagName)||/^(image|video|audio)\//.test(e.type||''))return false;
  try{f=e.contentDocument;}catch(z){}
  return !f?/^I?FRAME$/.test(e.tagName)||!!(e.data||e.src):f.URL==='about:blank'&&!!u&&/^http/.test(u.protocol)&&u.origin!==location.origin;
}
function shows(e){var u=source(e);return e.type==='application/pdf'||!!u&&SHOWS.test(u.hostname+u.pathname);}
// The box of a check service that is known by the field it puts its answer in, whatever holds it is called.
function holder(e){
  if(e.closest('.grecaptcha-badge'))return null;
  function box(p){
    var b=p.getBoundingClientRect();
    return b.width>=40&&b.height>=16?b.height<=200&&(p.innerText||'').trim().length<100&&
      ![].some.call(p.querySelectorAll('input,textarea,select,button'),function(o){return o!==e&&o.type!=='hidden'&&!ANSWER.test(o.name);}):null;
  }
  for(var p=up(e),i=0;p&&i<4&&!/^(FORM|BODY|HTML)$/.test(p.tagName);p=up(p),i++){
    var is=box(p);
    if(is)return p;
    if(is===false)break;
  }
  for(var s=e.previousElementSibling;s;s=s.previousElementSibling)if(box(s)!==null)return box(s)&&!s.firstElementChild&&!(s.innerText||'').trim()?s:null;
  return null;
}
var ANSWER=/^(cf-turnstile|g-recaptcha|h-captcha)-response$/,boxes=[];
function service(e){
  if(boxes.indexOf(e)>=0)return true;
  if(e.tagName!=='IFRAME')return e.id==='px-captcha'||e.id==='challenge-form'||e.id==='challenge-stage'||/(^|\s)geetest_/.test(e.getAttribute('class')||'');
  var u;try{u=new URL(e.src);}catch(z){return false;}
  return (SERVICE.test(u.hostname)||(/(^|\.)(google\.com|recaptcha\.net)$/.test(u.hostname)&&u.pathname.indexOf('/recaptcha/')===0))&&!e.closest('.grecaptcha-badge');
}
// 0 not seen by the person, 1 a box on the page, 2 what the page is about: over most of it, or a puzzle that is open.
function seen(e,ox,oy){
  var b=e.getBoundingClientRect(),over=false;
  if(b.width<40||b.height<16||getComputedStyle(e).visibility!=='visible')return 0;
  for(var p=e;p;p=up(p))if(parseFloat(getComputedStyle(p).opacity)<0.1)return 0;
  var l=Math.max(0,b.left+ox),t=Math.max(0,b.top+oy),w=Math.min(W,b.right+ox)-l,h=Math.min(H,b.bottom+oy)-t;
  if(w<=0||h<=0)return 1;
  [[0.5,0.5],[0.25,0.25],[0.75,0.75],[0.25,0.75],[0.75,0.25]].forEach(function(q){
    for(var g=at(l+w*q[0],t+h*q[1]);g&&!over;g=up(g))over=g===e;
  });
  return !over?0:e.id==='px-captcha'||w*h>=W*H/2||(/^(IFRAME|FRAME|OBJECT|EMBED)$/.test(e.tagName)&&w>=250&&h>=300)?2:1;
}
// A field for a code or a password: its own names say so. A postcode or a promo code is none.
function secret(e){
  if(e.type==='password'||e.autocomplete==='one-time-code'||(e.maxLength===1&&/^(text|tel|number)$/.test(e.type)))return true;
  var said=[e.name,e.id,e.placeholder,e.getAttribute('aria-label'),e.labels&&e.labels[0]&&e.labels[0].innerText].join(' ').replace(/([a-z])([A-Z])/g,'$1 $2').replace(/[_-]+/g,' ');
  return /\b(?:code|otp|pin|passcode|password|verification)\b/i.test(said)&&!/\b(?:post|postal|zip|promo|promotional|promotion|discount|coupon|voucher|gift|area|country|airport|iata|dial|group|corporate|rate)\b/i.test(said);
}
function text1(e){return e.tagName==='INPUT'&&/^(text|tel|number|search)$/.test(e.type);}
// other: the largest frame that cannot be read, 1 one that shows something, 2 a small one, 3 one that is most of the page.
var frame=0,other=0,fields=0,plain=0,code=0,count=0,parts=[];
function walk(root,ox,oy){
  parts.push(root);
  var all=root.querySelectorAll('*');
  for(var i=0;i<all.length&&count<40000;i++){
    var e=all[i],b=null,f=null;count++;
    if(e.shadowRoot)walk(e.shadowRoot,ox,oy);
    if(service(e)){frame=Math.max(frame,seen(e,ox,oy));continue;}
    if(ANSWER.test(e.name||'')){
      f=holder(e);
      if(f&&boxes.indexOf(f)<0){boxes.push(f);frame=Math.max(frame,seen(f,ox,oy));}
      continue;
    }
    if(foreign(e)){f=seen(e,ox,oy);other=Math.max(other,f&&shows(e)?1:f&&f+1);continue;}
    if(e.tagName==='IFRAME'){
      try{f=e.contentDocument;}catch(z){}
      b=e.getBoundingClientRect();
      if(f&&f.body&&b.width>=40&&b.height>=16)walk(f,ox+b.left+e.clientLeft,oy+b.top+e.clientTop);
      continue;
    }
    if(/^(INPUT|TEXTAREA|SELECT)$/.test(e.tagName)&&!/^(hidden|submit|button|image|reset|checkbox|radio)$/.test(e.type)){
      b=e.getBoundingClientRect();
      if(b.width<10||b.height<10||getComputedStyle(e).visibility!=='visible')continue;
      if(secret(e))code=1;
      if(b.width>=40&&b.height>=16){fields++;if(text1(e))plain++;}
    }
  }
}
walk(d,0,0);
var blocked=status===403||status===429||status===503,odd=(status===202||status===405)&&!fields,text='',length=1000000;
if(count<=3000||frame||other===3||blocked){
  parts.forEach(function(r){
    if(r.body)text+=(r.body.innerText||'')+'\n';
    else if(r.children)[].forEach.call(r.children,function(c){if(!/^(STYLE|SCRIPT|TEMPLATE)$/.test(c.tagName))text+=(c.innerText||'')+'\n';});
  });
  text=text.trim();length=text.length;
}
// A check laid over a page that was open already.
function laid(){
  for(var p=at(W/2,H/2),i=0;p&&i<60;p=up(p),i++){
    if(p.tagName==='BODY'||p.tagName==='HTML')continue;
    var b=p.getBoundingClientRect(),s=getComputedStyle(p).position;
    if(s!=='fixed'&&p.tagName!=='DIALOG'&&!/^(alert)?dialog$/.test(p.getAttribute('role')||'')&&!(s==='absolute'&&b.width*b.height>=W*H/2))continue;
    var said=p.innerText||'';
    if(said.length>=600||!(PLAINLY.test(said)||TYPE.test(said)))continue;
    var own=p.querySelectorAll('input:not([type=checkbox]):not([type=hidden]):not([type=button]):not([type=submit]),textarea:not([name$=-response]),select');
    if(!own.length||(own.length===1&&text1(own[0])))return true;
  }
  return false;
}
// One text field is the check's own where the page says so. A page needs a moment before it is known to be all there is.
var first=d.title+'\n'+text.slice(0,1500),kind=0,bare=!fields||(fields===1&&plain===1),settled=performance.now()>=2000;
if(frame===2||laid())kind=1;
else if(length<200&&fields<2&&other===3&&!blocked&&!odd)kind=settled?1:3;
else if(length<1500&&(bare||blocked||(fields<3&&TYPE.test(first)))){
  var asks=PLAINLY.test(first)||ASKS.test(d.title)||ASKS.test(text.slice(0,1500));
  if((asks&&(frame||blocked||odd))||((frame||other)&&(blocked||odd)))kind=1;
  else if(length<600&&(TYPE.test(first)||PLAINLY.test(first)))kind=1;
  else if(!fields&&length<600&&status===405)kind=1;
  else if(!fields&&length<600&&(status===403||status===429))kind=2;
  else if(!fields&&length<200&&frame)kind=settled?1:3;
  else if(!fields&&(asks||(odd&&length<600)))kind=3;
}
if(kind!==1&&(d.readyState==='loading'||(blocked&&d.readyState!=='complete')))kind=3;
var e=null,hit=0;
if(x!==undefined)e=at(x,y);
else for(e=d.activeElement;e;){
  var inner=null;
  try{inner=e.shadowRoot?e.shadowRoot.activeElement:e.tagName==='IFRAME'&&e.contentDocument?e.contentDocument.activeElement:null;}catch(z){}
  if(!inner)break;
  e=inner;
}
for(;e;e=up(e))if(service(e)||(!/^(BUTTON|INPUT)$/.test(e.tagName)&&e.matches('.cf-turnstile,.g-recaptcha,.h-captcha')))hit=1;
return [kind,performance.timeOrigin,d.readyState,length,fields,hit,location.hostname||'-',code].join(' ');
}";
    public const string Look="("+Script+")()";
    public static Page Read(string look){
        var p=(look??"").Split(' ');
        if(p.Length<8)return new Page();
        return new Page{Kind=p[0]=="1"?Kind.Check:p[0]=="2"?Kind.Refused:Kind.None,Doc=p[1],Ready=p[2]=="complete",Length=Number(p[3]),Fields=Number(p[4]),Maybe=p[0]=="3",Secret=p[7]=="1"};
    }
    // A look that can be relied on: taken again while the page changes under it, is loading or may still
    // become a check. null when nothing could be read, or the desk is no longer this one (`mine`).
    // `settle`: how long an unsure page is looked at again. `each`: how long one look may take, and how
    // long a page that cannot be read is tried. -1: as long as the browser's own limit, and `settle`.
    public static async Task<Page> Sure(Func<Task<string>> look,Func<bool> mine,int settle,int each){
        for(var clock=Stopwatch.StartNew();;await Task.Delay(100)){
            Page page=null;
            try{
                var one=look();
                var ignored=one.ContinueWith(t=>t.Exception,TaskContinuationOptions.OnlyOnFaulted);
                if(await Task.WhenAny(one,Task.Delay(each))==one)page=Read(await one);
            }catch(InvalidOperationException){}   // the page changed under the look
            catch(TimeoutException){}
            if(!mine())return null;
            if(page!=null && page.Doc=="")page=null;
            if((page!=null && !page.Maybe) || clock.ElapsedMilliseconds>=(page==null?Math.Max(settle,each):settle))return page;
        }
    }
    static int Number(string text){int n;return Int32.TryParse(text,NumberStyles.None,CultureInfo.InvariantCulture,out n)?n:0;}
    const RegexOptions Plain=RegexOptions.IgnoreCase|RegexOptions.CultureInvariant;
    // The model met one that code did not know and said so (freefall_pc/features/desk.py), or the desk's
    // client held back an input that would have reached one (clients/windows/src/desk.rs).
    public static bool Said(string text){return Regex.IsMatch(text??"",@"\basks for a check that you are a person\b",Plain);}

    // ---- the words
    public const string Unread="The desk could not read its page at the end, so its answer was not taken. Run this desk again.";
    public static string Site(string address){
        Uri u;
        if(!Uri.TryCreate(address,UriKind.Absolute,out u) || (u.Scheme!="http" && u.Scheme!="https"))return "This page";
        return u.Host.StartsWith("www.",StringComparison.OrdinalIgnoreCase)?u.Host.Substring(4):u.Host;
    }
    // The two ways on have the same weight, and the person picks.
    public static string Choices(bool refused){
        return "Open it in your own browser, or take over"+(refused?"":", do the check and let the desk go on")+". Some sites do not allow automated tools and may block them.";
    }
    public static string Wants(string site,bool refused){return site+(refused?" still refuses this desk's browser.":" wants to check that you are a person.");}
    public static string NobodyCame(string site,bool refused){
        return (refused?Wants(site,true):site+" asked for a check that you are a person, and nobody did it in "+WaitSeconds/60+" minutes.")+" Nothing was read there.";
    }
    // Handed back, and it looks like one all the same. No input of the model goes there, so the page is the person's.
    public static string Stays(string site,bool refused){return site+(refused?" still refuses this desk's browser":" still looks like a check that you are a person")+", so the desk cannot go on there. Finish here yourself, or open it in your own browser.";}
    public static string Left(string site){return site+" looked like a check that you are a person, so its page was left to you. Nothing was read there.";}
    public static string Gone(string site){return site+" no longer asks. Hand the desk back to go on.";}
    public static string NobodyBack(string site){return site+" asked for a check that you are a person, and nobody handed the desk back in "+WaitSeconds/60+" minutes. Nothing was read there.";}
    public static string TimeUp(string site){return site+" asked for a check that you are a person as this desk's time ran out. Nothing was read there.";}
    public static string Opened(string site){return site+" is open in your own browser. This desk stopped and reports nothing from it.";}
    // The step that brought the page up, for Own. A step is announced before it runs, and the app may see
    // the check before the client says that it held the step back. So an address announced on a page that
    // has not moved since is not where the check came from: that is the last one that did open.
    public static string Brought(string step,string opened,string from,string address,bool held){
        return held || (Opens(step) && from==address)?opened:step;
    }
    public static bool Opens(string step){return (step??"").StartsWith("open ",StringComparison.OrdinalIgnoreCase);}
    // The page to open in the person's own browser: the one the desk had just asked for, while the check
    // stands in its place on the same site, else the page as it stands. null when it is not a web address.
    public static string Own(string step,string address){
        var open=Regex.Match(step??"","\\Aopen \"(https?://[^\"\\s]+)\"",Plain);
        string asked=open.Success && DeskProof.SameSite(open.Groups[1].Value,address)?open.Groups[1].Value:address;
        Uri u;
        return Uri.TryCreate(asked,UriKind.Absolute,out u) && (u.Scheme=="http" || u.Scheme=="https")?u.AbsoluteUri:null;
    }
}
