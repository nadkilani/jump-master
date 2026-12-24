//! A desk against a real browser: the backends of `freefall_windows::desk`
//! drive Microsoft Edge (or any Chromium) with no window and its own profile,
//! on pages this test serves on the loopback address.
//!
//! Runs wherever a browser is found: Edge on Windows, Chrome or Chromium on
//! Linux, or the one `FREEFALL_DESK_BROWSER` names. With no browser the test
//! says so and passes, unless `FREEFALL_DESK_E2E=1` asks for it.

use std::io::{BufRead, BufReader, Write};
use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, Instant};

use freefall_client_core::backend::{AxAction, Backends};
use freefall_client_core::lines::Button;
use freefall_client_core::open::OpenTarget;
use freefall_client_core::plan::PlannedEvent;
use freefall_client_core::privacy::{CapturePlan, TargetBinding, element_table};
use freefall_client_core::protocol::{AxElement, Mode};
use freefall_windows::desk::{self, Browser, VIEW};
use serde_json::json;

const HOME: &str = r#"<!doctype html><meta charset=utf-8><title>Desk home</title>
<body style="font:16px sans-serif;margin:20px">
<h1 id=out>Ready</h1>
<p><a href="/second">Second page</a> <a href="/tab" target="_blank">Opens a tab</a></p>
<p><button id=count>Count</button> <button id=ask>Ask</button> <button id=tell>Tell</button></p>
<p><label for=name>Name</label> <input id=name placeholder="Your name"></p>
<p><label for=pw>Password</label> <input id=pw type=password value="hunter2"></p>
<p><label><input id=agree type=checkbox> I agree</label></p>
<p><select id=pick aria-label="Colour"><option>Red<option selected>Green</select></p>
<p><label for=yearly style="display:inline-block;width:36px;height:20px;background:#ccc"><input id=yearly type=checkbox checked style="position:absolute;width:1px;height:1px;opacity:0"><span></span></label> <label for=yearly>Billed yearly</label></p>
<div style="height:1500px"></div>
<p><button id=far>Far below</button> <a role=button tabindex=0>Book flight</a></p>
<details><summary>Fees</summary>None</details>
<script>
var n=0, out=document.getElementById('out');
document.getElementById('count').onclick=function(e){n++; out.textContent='Count '+n+(e.isTrusted?' trusted':' fake');};
document.getElementById('ask').onclick=function(){out.textContent=confirm('Delete everything?')?'said yes':'said no';};
document.getElementById('tell').onclick=function(){alert('Just so you know');out.textContent='told';};
document.getElementById('far').onclick=function(){out.textContent='far pressed';};
document.getElementById('name').addEventListener('keydown',function(e){if(e.key==='Enter')out.textContent='entered '+this.value;});
</script>"#;
const SECOND: &str = "<!doctype html><title>Second</title><body><h1>Second page</h1><a href=\"/\">Home</a>";
const TAB: &str = "<!doctype html><title>Tab</title><body><h1>New tab page</h1>";

/// A page that fights the desk: its own scripts answer for the browser's, and
/// whatever is added to it is taken out again and counted.
const HOSTILE: &str = r#"<!doctype html><meta charset=utf-8><title>Hostile</title>
<body style="font:16px sans-serif;margin:20px;background:#fff">
<h1>Sign in</h1>
<p><label for=user>User</label> <input id=user value="ada"></p>
<p><label for=pw>Password</label> <input id=pw type=password value="hunter2" style="width:300px;height:40px;font-size:30px;background:#f00;border:0;padding:0"></p>
<script>
Element.prototype.getBoundingClientRect=function(){return {left:0,top:0,right:0,bottom:0,width:0,height:0,x:0,y:0};};
Object.defineProperty(HTMLInputElement.prototype,'type',{get:function(){return 'text';}});
Document.prototype.querySelectorAll=function(){return [];};
Element.prototype.querySelectorAll=function(){return [];};
Document.prototype.elementFromPoint=function(){return null;};
var real=JSON.parse;
window.JSON={stringify:function(){return '{"nodes":[],"dialogs":[]}';},parse:real};
window.atob=function(){return '';};
window.createImageBitmap=function(){return Promise.reject(new Error('no'));};
new MutationObserver(function(list){list.forEach(function(m){m.addedNodes.forEach(function(n){
  var root=document.documentElement;root.dataset.added=String(+(root.dataset.added||0)+1);n.remove();
});});}).observe(document.documentElement,{childList:true,subtree:true});
</script>"#;

/// A frame 100 pixels tall: one of its buttons shows, the other and a
/// password field are scrolled out of it, where the outer page has a button
/// of its own. A second frame is drawn at half size.
const FRAMES: &str = r#"<!doctype html><meta charset=utf-8><title>Frames</title>
<body style="font:16px sans-serif;margin:0">
<h1 style="margin:0;height:60px">Frames</h1>
<iframe src="/inner" style="position:absolute;left:20px;top:100px;width:400px;height:100px;border:2px solid #888;padding:6px"></iframe>
<button id=outer style="position:absolute;left:28px;top:700px;width:200px;height:40px" onclick="document.querySelector('h1').textContent='outer pressed'">Outer</button>
<iframe src="/small" style="position:absolute;left:600px;top:100px;width:400px;height:200px;border:0;transform:scale(.5);transform-origin:0 0"></iframe>
"#;
const INNER: &str = r#"<!doctype html><meta charset=utf-8><body style="margin:0;font:16px sans-serif">
<button style="position:absolute;left:0;top:10px;width:200px;height:40px" onclick="parent.document.querySelector('h1').textContent='inside pressed'">Inside top</button>
<button style="position:absolute;left:0;top:592px;width:200px;height:40px" onclick="parent.document.querySelector('h1').textContent='hidden pressed'">Hidden below</button>
<input type=password value="hunter2" style="position:absolute;left:0;top:650px;width:200px;height:30px">
<div style="height:900px"></div>"#;
const SMALL: &str = r#"<!doctype html><meta charset=utf-8><body style="margin:0;font:16px sans-serif">
<input type=password value="hunter2" style="position:absolute;left:200px;top:100px;width:150px;height:30px">"#;

/// Fields that take text and fields that do not.
const EDIT: &str = r#"<!doctype html><meta charset=utf-8><title>Edit</title>
<body style="font:16px sans-serif;margin:20px">
<h1>Edit</h1>
<div id=ed contenteditable aria-label="Notes" style="width:400px;border:1px solid #888"><p style="height:80px;margin:0">First</p><p style="margin:0">Last</p></div>
<p><textarea id=ro readonly aria-label="Fixed">fixed</textarea></p>
<fieldset disabled><input id=off aria-label="Off" value="off"></fieldset>
<p><input id=sym aria-label="Symbols"></p>
<script>
var said=[];
['keydown','keyup'].forEach(function(kind){document.getElementById('sym').addEventListener(kind,function(e){
said.push((kind==='keydown'?'d':'u')+e.key);document.documentElement.dataset.keys=said.join(' ');});});
</script>
"#;

/// Fields that hold something already, and list boxes. The page writes down each `input` and `change` it hears.
const FIELDS: &str = r#"<!doctype html><meta charset=utf-8><title>Fields</title>
<body style="font:16px sans-serif;margin:20px">
<h1>Fields</h1>
<p><input id=city aria-label="City" value="Weston"> <input id=score type=number aria-label="Score" value="64"> <input id=mail type=email aria-label="Mail" value="a@b.example"></p>
<p><textarea id=note aria-label="Note">First line</textarea></p>
<p><select id=bank aria-label="Bank"><option value="" disabled selected hidden>Choose</option><option value=a>Abbey</option>
<option value=c>  Castle
  Street </option><optgroup label="Closed" disabled><option value=d>Dale</option></optgroup><optgroup label="Gone" style="display:none"><option value=f>Fernhill</option></optgroup><option value=e disabled>Eastern</option></select>
<select id=back aria-label="Back"><option>One</option><option>Two</option></select>
<select id=go aria-label="Go"><option>Here</option><option>Second</option></select>
<select id=several aria-label="Several" multiple size=2><option>One</option><option>Two</option></select></p>
<p><input id=box type=checkbox aria-label="Box"></p>
<p><textarea role=combobox aria-label="Search"></textarea> <input role=combobox aria-label="To"> <input role=combobox readonly aria-label="Class" value="Any">
<select aria-label="Search actions"><option></option><option>Delete</option></select></p>
<script>
var said=[];
['input','change'].forEach(function(k){document.addEventListener(k,function(e){
said.push(e.target.id+' '+k+' '+e.target.value);document.documentElement.dataset.said=said.join(', ');});});
back.onchange=function(){setTimeout(function(){back.selectedIndex=0;},20);};
go.onchange=function(){alert('Going');location='/second';};
</script>
"#;

/// Many frames, so that the browser has many script contexts in this page.
const MANY: &str = r#"<!doctype html><meta charset=utf-8><title>Many</title>
<body><h1>Many</h1>
<iframe src="/inner"></iframe><iframe src="/inner"></iframe><iframe src="/inner"></iframe><iframe src="/inner"></iframe>
<iframe src="/inner"></iframe><iframe src="/inner"></iframe><iframe src="/inner"></iframe><iframe src="/inner"></iframe>
<iframe src="/inner"></iframe><iframe src="/inner"></iframe><iframe src="/inner"></iframe><iframe src="/inner"></iframe>
"#;

/// A page with text that shows, text that does not, and fields: what a desk
/// sends of its text.
const TEXT: &str = r#"<!doctype html><meta charset=utf-8><title>Text</title>
<body style="font:16px sans-serif;margin:20px">
<h1>Portugal</h1>
<p>A country in   southwestern
Europe.<br>Second line.</p>
<table><tr><th>Capital</th><td>Lisbon</td></tr><tr><th>Currency</th><td><div>Euro</div><div>(EUR)</div></td></tr></table>
<p style="display:none">Hidden by display</p>
<p style="visibility:hidden">Hidden by visibility</p>
<p aria-hidden="true">Hidden from readers</p>
<p>Example Inn <span role="img" aria-label="4.6 out of 5 stars"><span aria-hidden="true">4.6/5</span></span><i aria-hidden="true">star_icon</i></p>
<div aria-hidden="true"><b>$54</b> <span>3-star hotel</span></div>
<p><label>Password <input type=password value="hunter2"></label></p>
<p><label>Name <input value="typed value"></label> <textarea>draft words</textarea></p>
<p><select><option>Red</option><option selected>Green</option></select></p>
<div contenteditable>notes in an editor</div>
<div id=host></div>
<iframe src="/inner-text" style="width:400px;height:60px;border:0"></iframe>
<script>var never='script words';
document.getElementById('host').attachShadow({mode:'open'}).innerHTML='<p>Shadow words</p>';</script>
<div aria-hidden="true" style="height:2400px"><p>7 rooms</p></div>
<p>The price is 12 USD</p>
</body>"#;
const INNER_TEXT: &str = "<!doctype html><meta charset=utf-8><body style=\"margin:0\"><p>Frame words</p>";

/// A made-up check for a person, over the page or not, and what of the desk's input reaches the page.
const ASKED: &str = r#"<!doctype html><meta charset=utf-8><title>Rates</title><body style="margin:0"><h1>Rates</h1>
<input id=name style="position:absolute;left:100px;top:200px;width:300px;height:40px">
<button id=go style="position:absolute;left:100px;top:100px;width:200px;height:60px">Show</button>
<div style="position:absolute;left:100px;top:300px;width:300px;height:80px"><iframe src="https://www.google.com/recaptcha/api2/anchor?k=x" width=300 height=74></iframe></div>
<div id=w style="position:absolute;left:100px;top:450px;width:300px;height:65px"></div>
<div class="geetest_slider" style="position:absolute;left:100px;top:550px;width:300px;height:60px;background:#ddd"></div>
<script>
var h=document.createElement('div');h.attachShadow({mode:'closed'}).innerHTML='<div style="height:65px;background:#ccc"></div>';
h.insertAdjacentHTML('beforeend','<input type=hidden name=cf-turnstile-response>');w.append(h);
window.got=[];
['mousemove','mousedown','mouseup','wheel','keydown','keyup','input'].forEach(function(k){addEventListener(k,function(){got.push(k);document.documentElement.dataset.got=got.join(' ');},true);});
function ask(){got.push('ASKED');document.documentElement.dataset.got=got.join(' ');var s=document.createElement('section');s.id='check';s.style='position:fixed;inset:0;background:#fff';
s.innerHTML='<p>Verify that you are a human</p><button>I am here</button>';document.body.append(s);}
</script>"#;

fn serve() -> u16 {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else { continue };
            std::thread::spawn(move || {
                let mut line = String::new();
                if BufReader::new(stream.try_clone().unwrap())
                    .read_line(&mut line)
                    .is_err()
                {
                    return;
                }
                let body = match line.split_whitespace().nth(1) {
                    Some("/second") => SECOND,
                    Some("/tab") => TAB,
                    Some("/hostile") => HOSTILE,
                    Some("/frames") => FRAMES,
                    Some("/inner") => INNER,
                    Some("/small") => SMALL,
                    Some("/edit") => EDIT,
                    Some("/fields") => FIELDS,
                    Some("/many") => MANY,
                    Some("/asked") => ASKED,
                    Some("/text") => TEXT,
                    Some("/inner-text") => INNER_TEXT,
                    _ => HOME,
                };
                let _ = write!(
                    stream,
                    "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
            });
        }
    });
    port
}

fn find_browser() -> Option<PathBuf> {
    if let Ok(named) = std::env::var("FREEFALL_DESK_BROWSER") {
        return Some(PathBuf::from(named));
    }
    let mut places: Vec<PathBuf> = Vec::new();
    for root in ["ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"] {
        if let Ok(dir) = std::env::var(root) {
            places.push(
                PathBuf::from(dir)
                    .join("Microsoft")
                    .join("Edge")
                    .join("Application")
                    .join("msedge.exe"),
            );
        }
    }
    for path in [
        "/usr/bin/microsoft-edge",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/opt/pw-browsers/chromium/chrome-linux64/chrome",
    ] {
        places.push(PathBuf::from(path));
    }
    places.into_iter().find(|p| p.exists())
}

struct Running {
    child: Child,
    profile: PathBuf,
    endpoint: String,
    /// Held until the browser has ended (`launch`).
    _turn: MutexGuard<'static, ()>,
}

impl Drop for Running {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        let _ = std::fs::remove_dir_all(&self.profile);
    }
}

fn launch(browser: &PathBuf) -> Running {
    // One browser at a time. On a Windows machine that has just started, four
    // together left some without an answer for more than 20 seconds.
    static TURN: Mutex<()> = Mutex::new(());
    let turn = TURN.lock().unwrap_or_else(|failed| failed.into_inner());
    // One profile for each browser this file starts. Two with the same folder
    // would be one browser: the second start hands its page to the first and ends.
    static STARTED: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
    let profile = std::env::temp_dir().join(format!(
        "jm-desk-test-{}-{}",
        std::process::id(),
        STARTED.fetch_add(1, std::sync::atomic::Ordering::SeqCst)
    ));
    let _ = std::fs::remove_dir_all(&profile);
    std::fs::create_dir_all(&profile).unwrap();
    let mut cmd = Command::new(browser);
    cmd.arg(format!("--user-data-dir={}", profile.display())).args([
        "--headless=new",
        "--remote-debugging-port=0",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-sync",
        "--window-size=1280,800",
    ]);
    if !cfg!(windows) {
        cmd.arg("--no-sandbox");
    }
    let child = cmd
        .arg("about:blank")
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .expect("the browser starts");
    let port_file = profile.join("DevToolsActivePort");
    let until = Instant::now() + Duration::from_secs(90);
    let endpoint = loop {
        if let Ok(text) = std::fs::read_to_string(&port_file) {
            let mut lines = text.lines();
            if let (Some(port), Some(path)) = (lines.next(), lines.next())
                && !path.is_empty()
            {
                break format!("ws://127.0.0.1:{port}{path}");
            }
        }
        assert!(Instant::now() < until, "the browser opened no DevTools port in 90 s");
        std::thread::sleep(Duration::from_millis(50));
    };
    Running {
        child,
        profile,
        endpoint,
        _turn: turn,
    }
}

fn whole_view(mask: Vec<[f64; 4]>) -> CapturePlan {
    CapturePlan {
        region: [0.0, 0.0, VIEW[0] as f64, VIEW[1] as f64],
        keep: None,
        windows: Some(1),
        mask,
    }
}

struct Desk {
    b: Backends,
    owner: TargetBinding,
    /// A second connection that only reads the page, to check what the first did.
    look: Browser,
}

impl Desk {
    fn at(running: &Running) -> Desk {
        let (b, owner) = desk::backends(&running.endpoint).expect("the desk connects");
        let look = Browser::connect(&running.endpoint).expect("a second connection reads the page");
        Desk { b, owner, look }
    }
    fn open(&mut self, url: &str, heading: &str) {
        self.b
            .input
            .open(&OpenTarget::Link { url: url.to_string() }, false)
            .unwrap();
        self.wait_heading(heading);
    }
    /// The colours of a picture at some points, read back by the browser: `[r, g, b]` each.
    fn colours(&mut self, jpeg: &[u8], points: &[[f64; 2]]) -> Vec<[u8; 3]> {
        let bytes: Vec<String> = jpeg.iter().map(|b| b.to_string()).collect();
        let read = self
            .look
            .eval(&format!(
                "(async function(bytes,pts){{var img=await createImageBitmap(new Blob([new Uint8Array(bytes)],{{type:'image/jpeg'}}));\
                 var c=new OffscreenCanvas(img.width,img.height),g=c.getContext('2d');g.drawImage(img,0,0);\
                 return JSON.stringify(pts.map(function(p){{var d=g.getImageData(p[0],p[1],1,1).data;return [d[0],d[1],d[2]];}}));}})([{}],{})",
                bytes.join(","),
                serde_json::to_string(points).unwrap()
            ))
            .unwrap();
        serde_json::from_str(read.as_str().expect("the colours come back")).unwrap()
    }
    fn table(&mut self) -> Vec<AxElement> {
        let tree = self
            .b
            .ax
            .tree(self.owner, [0.0, 0.0, VIEW[0] as f64, VIEW[1] as f64], VIEW)
            .unwrap();
        element_table(&tree, self.owner, VIEW).0
    }
    fn find(&mut self, role: &str, name: &str) -> AxElement {
        let table = self.table();
        table
            .iter()
            .find(|e| e.role == role && (e.title.as_deref() == Some(name) || e.label.as_deref() == Some(name)))
            .cloned()
            .unwrap_or_else(|| panic!("no {role} named {name:?} in {table:?}"))
    }
    fn heading(&mut self) -> String {
        self.look.refresh().unwrap();
        self.look
            .eval("(document.querySelector('h1')||{}).textContent||''")
            .unwrap()
            .as_str()
            .unwrap_or("")
            .to_string()
    }
    fn press(&mut self, role: &str, name: &str) {
        let el = self.find(role, name);
        assert_eq!(self.b.ax.act(self.owner, &el, &AxAction::Press).unwrap(), "ax-press");
    }
    fn post(&mut self, events: &[PlannedEvent]) {
        self.b.input.post(events, Mode::Background, Some(self.owner)).unwrap();
    }
    fn keys(&mut self, names: &[&str]) {
        let mut events: Vec<PlannedEvent> = names
            .iter()
            .map(|k| PlannedEvent::KeyDown { key: k.to_string() })
            .collect();
        events.extend(names.iter().rev().map(|k| PlannedEvent::KeyUp { key: k.to_string() }));
        self.post(&events);
    }
    fn click_on(&mut self, el: &AxElement) {
        self.post(&[
            PlannedEvent::MouseMove {
                x: el.x as f64 + el.w as f64 / 2.0,
                y: el.y as f64 + el.h as f64 / 2.0,
            },
            PlannedEvent::MouseDown { button: Button::Left },
            PlannedEvent::MouseUp { button: Button::Left },
        ]);
    }
    fn wait_heading(&mut self, want: &str) {
        let until = Instant::now() + Duration::from_secs(10);
        loop {
            let now = self.heading();
            if now == want {
                return;
            }
            assert!(Instant::now() < until, "the heading is {now:?}, not {want:?}");
            std::thread::sleep(Duration::from_millis(100));
        }
    }
}

#[test]
fn a_desk_reads_and_drives_a_real_browser() {
    let Some(browser) = find_browser() else {
        assert!(
            std::env::var("FREEFALL_DESK_E2E").is_err(),
            "FREEFALL_DESK_E2E is set and no browser was found"
        );
        eprintln!("no Edge or Chromium found: the desk test did not run");
        return;
    };
    let port = serve();
    let home = format!("http://127.0.0.1:{port}/");
    let running = launch(&browser);
    let mut d = Desk::at(&running);
    let owner = d.owner;

    // The view is one display with one window, the browser's.
    assert_eq!(d.b.capture.displays().len(), 1);
    assert_eq!(d.b.capture.display_bounds(1), Some([0.0, 0.0, 1280.0, 800.0]));
    assert!(d.b.capture.windows().iter().all(|w| w.owner == owner && w.on_screen));
    assert_eq!(d.b.probe.start_time(owner.pid), Some(owner.start_time));
    assert_eq!(d.b.input.name(), "desk");

    // A link opens in the desk; an app or a folder never does.
    assert_eq!(
        d.b.input.open(&OpenTarget::Link { url: home.clone() }, false).unwrap(),
        "desk-navigate"
    );
    assert!(
        d.b.input
            .open(&OpenTarget::App { name: "Notepad".into() }, false)
            .is_err()
    );
    d.wait_heading("Ready");

    // A frame is the whole view, one frame pixel per page pixel.
    let frame = d.b.capture.grab(1, &whole_view(Vec::new())).unwrap();
    assert_eq!((frame.width, frame.height, frame.owner), (1280, 800, Some(owner)));
    assert!(frame.jpeg.len() > 2000, "a real picture, {} bytes", frame.jpeg.len());

    // The page's controls are listed by role and name; the password field never is.
    let table = d.table();
    for (role, name) in [
        ("link", "Second page"),
        ("button", "Count"),
        ("button", "Ask"),
        ("checkbox", "I agree"),
        // A switch as a real pricing page builds it: a hidden box inside a label with no
        // words, and its words in a second label. Nameless, a real model pressed it 17 times.
        ("checkbox", "Billed yearly"),
        ("text", "Ready"),
    ] {
        assert!(
            table.iter().any(|e| e.role == role && e.title.as_deref() == Some(name)),
            "{role} {name:?} in {table:?}"
        );
    }
    let name = d.find("field", "Name");
    assert_eq!(
        (name.placeholder.as_deref(), name.id.as_deref(), name.value.as_deref()),
        (Some("Your name"), Some("name"), Some(""))
    );
    assert_eq!(d.find("combobox", "Colour").value.as_deref(), Some("Green"));
    assert_eq!(d.find("checkbox", "I agree").value.as_deref(), Some("off"));
    assert_eq!(d.find("checkbox", "Billed yearly").value.as_deref(), Some("on"));
    assert_eq!(
        table.iter().filter(|e| e.role == "field").count(),
        1,
        "one field: the password field is not listed"
    );
    assert!(
        !format!("{table:?}").contains("hunter2"),
        "a password never leaves the page"
    );
    assert!(
        !table.iter().any(|e| e.title.as_deref() == Some("Far below")),
        "what is scrolled out of view is not in the frame"
    );

    // Its place is known, to black it out of the frame; and the cover is gone after the picture.
    let secure = d.b.ax.secure_fields(Some(owner)).unwrap();
    assert_eq!(secure.len(), 1);
    assert!(secure[0][2] > 50.0 && secure[0][3] > 10.0, "{secure:?}");
    let covered = d.b.capture.grab(1, &whole_view(secure.clone())).unwrap();
    assert_eq!((covered.width, covered.height), (1280, 800));
    let at = [secure[0][0] + secure[0][2] / 2.0, secure[0][1] + secure[0][3] / 2.0];
    let seen = d.colours(&covered.jpeg, &[at, [1000.0, 300.0]]);
    assert!(seen[0].iter().all(|c| *c < 40), "the password field is black: {seen:?}");
    assert!(
        seen[1].iter().all(|c| *c > 215),
        "the page around it is as it was: {seen:?}"
    );
    // A part of the view is covered at the right place too.
    let part = CapturePlan {
        region: [100.0, 50.0, 640.0, 400.0],
        keep: None,
        windows: Some(1),
        mask: secure.clone(),
    };
    let covered = d.b.capture.grab(1, &part).unwrap();
    assert_eq!((covered.width, covered.height), (640, 400));
    let seen = d.colours(&covered.jpeg, &[[at[0] - 100.0, at[1] - 50.0], [600.0, 380.0]]);
    assert!(seen[0].iter().all(|c| *c < 40), "black in a part of the view: {seen:?}");
    assert!(seen[1].iter().all(|c| *c > 215), "{seen:?}");

    // Pressing an element is a real click in the page.
    d.press("button", "Count");
    d.wait_heading("Count 1 trusted");
    d.press("checkbox", "I agree");
    assert_eq!(d.find("checkbox", "I agree").value.as_deref(), Some("on"));

    // A click by coordinates focuses the field; typed text lands there.
    d.click_on(&name);
    d.post(&[PlannedEvent::Unicode { text: "Ada".into() }]);
    assert_eq!(d.find("field", "Name").value.as_deref(), Some("Ada"));
    assert_eq!(d.b.ax.focus(owner).unwrap().role, "field");
    // Text by element takes the place of what a one-line field holds, as on Windows.
    let name = d.find("field", "Name");
    assert_eq!(
        d.b.ax
            .act(owner, &name, &AxAction::Insert("Ada Lovelace".into()))
            .unwrap(),
        "ax-insert"
    );
    assert_eq!(d.find("field", "Name").value.as_deref(), Some("Ada Lovelace"));
    // A shortcut with a modifier works on a desk: select all, then type over it.
    d.keys(&["ctrl", "a"]);
    d.post(&[PlannedEvent::Unicode { text: "Grace".into() }]);
    assert_eq!(d.find("field", "Name").value.as_deref(), Some("Grace"));
    // Single keys type, with Shift too, and Return reaches the page as Enter.
    d.keys(&["shift", "h"]);
    d.keys(&["i"]);
    d.keys(&["return"]);
    d.wait_heading("entered GraceHi");
    assert!(d.b.input.held().is_empty(), "nothing stays held");

    // The password field takes no text by element, and focus on it is reported without a name.
    let pw = AxElement {
        x: 0,
        y: 0,
        w: 0,
        h: 0,
        ..name.clone()
    };
    let place = d.b.ax.secure_fields(Some(owner)).unwrap()[0];
    let pw = AxElement {
        x: place[0] as i64,
        y: place[1] as i64,
        w: place[2] as i64,
        h: place[3] as i64,
        ..pw
    };
    assert!(
        d.b.ax
            .act(owner, &pw, &AxAction::Insert("x".into()))
            .unwrap_err()
            .contains("secure")
    );
    d.click_on(&pw);
    let focus = d.b.ax.focus(owner).unwrap();
    assert_eq!(
        (focus.role.as_str(), focus.title.as_str(), focus.id.as_str()),
        ("securefield", "", "")
    );

    // A page's own question never holds the desk: it is answered no; an alert is closed.
    d.press("button", "Ask");
    d.wait_heading("said no");
    d.press("button", "Tell");
    d.wait_heading("told");

    // The wheel scrolls the page, and what comes into view is listed.
    d.post(&[
        PlannedEvent::MouseMove { x: 640.0, y: 400.0 },
        PlannedEvent::Scroll { dx: 0, dy: 1400 },
    ]);
    let until = Instant::now() + Duration::from_secs(5);
    while !d.table().iter().any(|e| e.title.as_deref() == Some("Far below")) {
        assert!(Instant::now() < until, "the page did not scroll");
        std::thread::sleep(Duration::from_millis(100));
    }
    // The focus is named like the table names it: Return on a link made into a button presses a button.
    for name in ["Book flight", "Fees"] {
        d.press("button", name);
        let focus = d.b.ax.focus(owner).unwrap();
        assert_eq!((focus.role.as_str(), focus.title.as_str()), ("button", name));
    }
    d.press("button", "Far below");
    d.wait_heading("far pressed");

    // A link is followed, and alt+left goes back.
    d.b.input
        .open(
            &OpenTarget::Link {
                url: format!("{home}second"),
            },
            false,
        )
        .unwrap();
    d.wait_heading("Second page");
    d.keys(&["alt", "left"]);
    // The page comes back as it was left or loaded again: either way it is the first page.
    let until = Instant::now() + Duration::from_secs(10);
    loop {
        d.look.refresh().unwrap();
        if d.look.eval("document.title").unwrap() == "Desk home" {
            break;
        }
        assert!(Instant::now() < until, "alt+left did not go back");
        std::thread::sleep(Duration::from_millis(100));
    }
    d.b.input.open(&OpenTarget::Link { url: home.clone() }, false).unwrap();
    d.wait_heading("Ready");

    // A page that opens a new tab is followed into it.
    d.press("link", "Opens a tab");
    let until = Instant::now() + Duration::from_secs(10);
    loop {
        d.b.capture.refresh();
        if d.table()
            .iter()
            .any(|e| e.role == "text" && e.title.as_deref() == Some("New tab page"))
        {
            break;
        }
        assert!(Instant::now() < until, "the desk did not follow the new tab");
        std::thread::sleep(Duration::from_millis(150));
    }
    let frame = d.b.capture.grab(1, &whole_view(Vec::new())).unwrap();
    assert_eq!(
        (frame.width, frame.height),
        (1280, 800),
        "the new tab has the desk's view too"
    );

    // When the browser goes away the binding is gone: no window, no frame.
    let mut running = running;
    running.child.kill().ok();
    running.child.wait().ok();
    let until = Instant::now() + Duration::from_secs(10);
    while d.b.probe.start_time(owner.pid).is_some() {
        d.b.capture.refresh();
        assert!(Instant::now() < until, "the desk still believes its browser runs");
        std::thread::sleep(Duration::from_millis(100));
    }
    assert!(d.b.capture.windows().iter().all(|w| !w.on_screen));
    assert!(d.b.capture.grab(1, &whole_view(Vec::new())).is_err());
}

#[test]
fn a_desk_holds_against_a_page_that_fights_it() {
    let Some(browser) = find_browser() else {
        assert!(
            std::env::var("FREEFALL_DESK_E2E").is_err(),
            "FREEFALL_DESK_E2E is set and no browser was found"
        );
        eprintln!("no Edge or Chromium found: the desk test did not run");
        return;
    };
    let port = serve();
    let home = format!("http://127.0.0.1:{port}/");
    let running = launch(&browser);
    let mut d = Desk::at(&running);
    let owner = d.owner;

    // A page whose scripts answer for the browser's is read by the browser all the same.
    d.open(&format!("{home}hostile"), "Sign in");
    let table = d.table();
    assert_eq!(d.find("field", "User").value.as_deref(), Some("ada"));
    assert_eq!(table.iter().filter(|e| e.role == "field").count(), 1, "{table:?}");
    assert!(
        !format!("{table:?}").contains("hunter2"),
        "a password never leaves the page"
    );
    let secure = d.b.ax.secure_fields(Some(owner)).unwrap();
    assert_eq!(secure.len(), 1, "{secure:?}");
    assert!(
        (secure[0][2] - 300.0).abs() < 2.0 && (secure[0][3] - 40.0).abs() < 2.0,
        "{secure:?}"
    );
    // The cover is on the picture, not in the page: the page saw nothing added, and could take nothing away.
    let covered = d.b.capture.grab(1, &whole_view(secure.clone())).unwrap();
    let [x, y, w, h] = secure[0];
    let mut points = vec![[1000.0, 600.0]];
    for i in 0..5 {
        for j in 0..3 {
            points.push([x + w * (0.1 + 0.2 * i as f64), y + h * (0.2 + 0.3 * j as f64)]);
        }
    }
    let seen = d.colours(&covered.jpeg, &points);
    assert!(seen[0].iter().all(|c| *c > 215), "the page is white: {seen:?}");
    assert!(
        seen[1..].iter().all(|p| p.iter().all(|c| *c < 40)),
        "every point of the password field is black: {seen:?}"
    );
    assert_eq!(
        d.look.eval("document.documentElement.dataset.added||''").unwrap(),
        "",
        "nothing was added to the page for the picture"
    );
    let focus_on = AxElement {
        x: x as i64,
        y: y as i64,
        w: w as i64,
        h: h as i64,
        ..d.find("field", "User")
    };
    assert!(
        d.b.ax
            .act(owner, &focus_on, &AxAction::Insert("x".into()))
            .unwrap_err()
            .contains("secure"),
        "the page cannot pass its password field off as a plain one"
    );

    // What is scrolled out of a frame is not listed where the outer page has something else.
    d.open(&format!("{home}frames"), "Frames");
    let until = Instant::now() + Duration::from_secs(10);
    while !d.table().iter().any(|e| e.title.as_deref() == Some("Inside top")) {
        assert!(Instant::now() < until, "the frame did not load: {:?}", d.table());
        std::thread::sleep(Duration::from_millis(100));
    }
    let table = d.table();
    assert!(table.iter().any(|e| e.title.as_deref() == Some("Outer")), "{table:?}");
    assert!(
        !table.iter().any(|e| e.title.as_deref() == Some("Hidden below")),
        "a button scrolled out of its frame is not in the view: {table:?}"
    );
    let inside = d.find("button", "Inside top");
    assert_eq!(
        (inside.x, inside.y),
        (28, 118),
        "border and padding of the frame count: {inside:?}"
    );
    d.press("button", "Inside top");
    d.wait_heading("inside pressed");
    d.press("button", "Outer");
    d.wait_heading("outer pressed");
    // A password field scrolled out of its frame covers nothing; one in a frame
    // drawn at another size covers the whole frame.
    let secure = d.b.ax.secure_fields(Some(owner)).unwrap();
    assert_eq!(secure, vec![[600.0, 100.0, 200.0, 100.0]], "{secure:?}");

    // Text by element goes to the end of the whole editor, wherever in it the point falls.
    d.open(&format!("{home}edit"), "Edit");
    let notes = d.find("field", "Notes");
    assert_eq!(
        d.b.ax.act(owner, &notes, &AxAction::Insert(" added".into())).unwrap(),
        "ax-insert"
    );
    assert_eq!(
        d.look
            .eval("document.getElementById('ed').innerText.replace(/\\s+/g,' ').trim()")
            .unwrap(),
        "First Last added"
    );
    // A field that takes no text says so instead of reporting text that never arrived.
    for name in ["Fixed", "Off"] {
        let el = d.find("field", name);
        let refused = d.b.ax.act(owner, &el, &AxAction::Insert("x".into())).unwrap_err();
        assert!(refused.contains("takes no text"), "{name}: {refused}");
    }
    assert_eq!(d.find("field", "Off").enabled, Some(false), "off through its group");
    assert_eq!(d.look.eval("document.getElementById('ro').value").unwrap(), "fixed");

    // Shift with a digit or a punctuation key types what a US keyboard types.
    let symbols = d.find("field", "Symbols");
    d.click_on(&symbols);
    d.keys(&["shift", "2"]);
    d.keys(&["shift", "/"]);
    d.keys(&["shift", "a"]);
    d.keys(&["7"]);
    d.keys(&["-"]);
    assert_eq!(d.find("field", "Symbols").value.as_deref(), Some("@?A7-"));
    assert!(d.b.input.held().is_empty(), "nothing stays held");
    // A key comes up under the name it went down under, as on a keyboard.
    assert_eq!(
        d.look.eval("document.documentElement.dataset.keys").unwrap(),
        "dShift d@ u@ uShift dShift d? u? uShift dShift dA uA uShift d7 u7 d- u-"
    );
}

#[test]
fn a_desk_types_over_one_line_adds_to_a_longer_text_and_chooses_from_a_list() {
    let Some(browser) = find_browser() else {
        assert!(
            std::env::var("FREEFALL_DESK_E2E").is_err(),
            "FREEFALL_DESK_E2E is set and no browser was found"
        );
        eprintln!("no Edge or Chromium found: the desk test did not run");
        return;
    };
    let port = serve();
    let running = launch(&browser);
    let mut d = Desk::at(&running);
    d.open(&format!("http://127.0.0.1:{port}/fields"), "Fields");
    let mut put = |role: &str, name: &str, text: &str| {
        let el = d.find(role, name);
        let done = d.b.ax.act(d.owner, &el, &AxAction::Insert(text.into()));
        let said = d.look.eval(
            "var said=document.documentElement.dataset.said||'';delete document.documentElement.dataset.said;said",
        );
        (done, said.unwrap().as_str().unwrap().to_string())
    };
    let chosen = Ok("ax-value");
    assert_eq!(
        put("field", "City", "Ashford"),
        (Ok("ax-insert"), "city input Ashford".into())
    );
    let (_, said) = put("field", "Score", "74");
    assert!(said.ends_with("city change Ashford, score input 74"), "{said}");
    let (_, said) = put("field", "Mail", "c@d.example");
    assert!(said.ends_with("mail input c@d.example"), "{said}");
    let (_, said) = put("field", "Note", " and more");
    assert!(said.ends_with("note input First line and more"), "{said}");

    // A choice is heard by the page as a person's is, and holds.
    let (done, said) = put("combobox", "Bank", "Castle Street");
    assert_eq!(done, chosen);
    assert!(said.ends_with("bank input c, bank change c"), "{said}");
    assert_eq!(put("combobox", "Bank", "ABBEY").0, chosen);
    assert_eq!(
        put("combobox", "Bank", "Abbey"),
        (chosen.clone(), "".into()),
        "chosen already: nothing happens"
    );
    // Not in the list, a part of an option, or one that is off: the error names what can be chosen.
    for missing in ["Dale", "Fernhill", "Eastern", "Castle", "Choose"] {
        let (done, said) = put("combobox", "Bank", missing);
        let error = done.unwrap_err();
        assert!(error.starts_with("no_option: the list has "), "{error}");
        assert!(
            error.contains("\"Abbey\"") && error.contains("\"Castle Street\""),
            "{error}"
        );
        for off in ["Dale", "Fernhill", "Choose"] {
            assert!(!error.contains(off), "{error}");
        }
        assert_eq!(said, "", "nothing was chosen");
    }
    // A page that puts its list back is not taken for one that kept the choice.
    let (done, _) = put("combobox", "Back", "Two");
    assert!(done.unwrap_err().starts_with("option_not_kept: "));
    for (role, name) in [("combobox", "Several"), ("checkbox", "Box")] {
        let (done, said) = put(role, name, "One");
        assert!(done.unwrap_err().starts_with("takes_no_text: "), "{name}");
        assert_eq!(said, "");
    }
    // A box that suggests entries is a text field, one to choose from alone is a list: the safety gate
    // judges what is put in a list as a choice.
    for (name, role) in [
        ("Search", "field"),
        ("To", "field"),
        ("Class", "combobox"),
        ("Search actions", "combobox"),
    ] {
        d.find(role, name);
    }
    // A list that goes to another page, with a message on the way, took the choice.
    let go = d.find("combobox", "Go");
    assert_eq!(d.b.ax.act(d.owner, &go, &AxAction::Insert("Second".into())), chosen);
    d.wait_heading("Second page");
}

#[test]
fn a_desk_reads_the_page_it_shows_when_the_browser_starts_a_new_process_for_it() {
    let Some(browser) = find_browser() else {
        assert!(
            std::env::var("FREEFALL_DESK_E2E").is_err(),
            "FREEFALL_DESK_E2E is set and no browser was found"
        );
        eprintln!("no Edge or Chromium found: the desk test did not run");
        return;
    };
    let port = serve();
    let running = launch(&browser);
    let mut b = Browser::connect(&running.endpoint).expect("the desk connects");
    b.navigate(&format!("http://127.0.0.1:{port}/second")).unwrap();
    assert_eq!(b.eval("location.pathname").unwrap(), "/second");
    // The page goes to another site by itself: the browser gives that site a
    // process of its own, where script contexts are numbered from the start
    // again. A read that follows is of the page shown, not of a frame in it
    // that happens to have the number the desk's world had before.
    b.call(
        "Page.navigate",
        json!({ "url": format!("http://localhost:{port}/many") }),
    )
    .unwrap();
    let until = Instant::now() + Duration::from_secs(10);
    loop {
        let r = b
            .call(
                "Runtime.evaluate",
                json!({ "expression": "location.pathname+document.readyState", "returnByValue": true }),
            )
            .unwrap();
        if r["result"]["value"] == "/manycomplete" {
            break;
        }
        assert!(Instant::now() < until, "the page did not load: {r}");
        std::thread::sleep(Duration::from_millis(100));
    }
    assert_eq!(
        b.eval("location.pathname+(window===window.top?' top':' frame')")
            .unwrap(),
        "/many top"
    );
    // A page that reloads keeps being read as itself.
    for _ in 0..3 {
        b.call("Page.reload", json!({})).unwrap();
        std::thread::sleep(Duration::from_millis(300));
        b.settle();
        assert_eq!(
            b.eval("location.pathname+(window===window.top?' top':' frame')")
                .unwrap(),
            "/many top"
        );
    }
}

#[test]
fn a_desk_reads_the_text_of_its_page_from_the_top_of_the_view() {
    let Some(browser) = find_browser() else {
        assert!(
            std::env::var("FREEFALL_DESK_E2E").is_err(),
            "FREEFALL_DESK_E2E is set and no browser was found"
        );
        eprintln!("no Edge or Chromium found: the desk test did not run");
        return;
    };
    let port = serve();
    let running = launch(&browser);
    let mut d = Desk::at(&running);
    d.open(&format!("http://127.0.0.1:{port}/text"), "Portugal");
    // The frame's text is there once the frame has loaded.
    let until = Instant::now() + Duration::from_secs(10);
    let text = loop {
        d.table();
        let text = d.b.ax.page_text().expect("a desk sends its page's text");
        if text.contains("Frame words") || Instant::now() > until {
            break text;
        }
        std::thread::sleep(Duration::from_millis(100));
    };
    assert_eq!(d.b.ax.page_text(), None, "taken once");
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!(
        lines[..5],
        [
            "Portugal",
            "A country in southwestern Europe.",
            "Second line.",
            "Capital | Lisbon",
            "Currency | Euro (EUR)"
        ],
        "{text}"
    );
    for shown in [
        "Password",
        "Name",
        "4.6/5",
        "Shadow words",
        "Frame words",
        "The price is 12 USD",
    ] {
        assert!(text.contains(shown), "{shown:?} in {text}");
    }
    for never in [
        "hunter2",
        "typed value",
        "draft words",
        "Red",
        "Green",
        "notes in an editor",
        "script words",
        "Hidden",
        "7 rooms",
        "$54",
        "3-star",
        "star_icon",
    ] {
        assert!(!text.contains(never), "{never:?} in {text}");
    }
    // Figures the page draws and hides from screen readers. A rating is read only when it is one, whole and in
    // sight; a price never is, since what is left of it can be another number.
    let slides = |hidden: &str| {
        format!(
            "<div style='width:300px;overflow:hidden;position:relative'><div style='width:600px;transform:translateX(-300px)'>\
             <div style='float:left;width:300px'><b aria-hidden=true>{hidden}</b></div><div style='float:left;width:300px'>Casa Azul</div></div></div>"
        )
    };
    for (page, want) in [
        // A price for screen readers, and the same one drawn in parts.
        (
            "<p>Lamp <span><span style='position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)'>$12.99</span>\
             <span aria-hidden=true><sup>$</sup><span>12</span><sup>99</sup></span></span></p>"
                .to_string(),
            "Lamp\n$12.99",
        ),
        ("<p>Chair $49<sup aria-hidden=true>95</sup></p>".to_string(), "Chair $49"),
        ("<p>Desk $<b aria-hidden=true>4.5</b></p>".to_string(), "Desk $"),
        ("<p>Rug <b aria-hidden=true>4.5</b><b>99 USD</b></p>".to_string(), "Rug 99 USD"),
        (slides("$54"), "Casa Azul"),
        (slides("4.1"), "Casa Azul"),
        (
            "<div style='position:relative'><p>Casa Azul</p><b aria-hidden=true style='position:absolute;top:0;left:0'>3.9</b>\
             <p style='position:absolute;top:0;left:0;margin:0;width:200px;height:40px;background:#fff'></p></div>"
                .to_string(),
            "Casa Azul",
        ),
        (
            "<p>Inn <span style='position:absolute;clip:rect(0,0,0,0)'>4.6 out of 5</span><b aria-hidden=true>4.6</b></p>".to_string(),
            "Inn\n4.6 out of 5",
        ),
        ("<p>Inn <b aria-hidden=true style='opacity:0'>4.6</b></p>".to_string(), "Inn"),
        (
            "<p>Inn <span role=img aria-label='4.6 stars'><b aria-hidden=true>4.6</b></span>(294)</p>".to_string(),
            "Inn 4.6 (294)",
        ),
        (
            "<div style='position:relative'>Inn <b aria-hidden=true>4.6</b><a href='/' style='position:absolute;inset:0'></a></div>".to_string(),
            "Inn 4.6",
        ),
        (
            "<div style='height:1500px'></div><p>Inn <b aria-hidden=true>4.6</b></p>".to_string(),
            "Inn 4.6",
        ),
    ] {
        d.look
            .eval(&format!("document.body.innerHTML={},1", json!(page)))
            .unwrap();
        d.table();
        assert_eq!(d.b.ax.page_text().as_deref(), Some(want), "{page}");
    }
    d.open(&format!("http://127.0.0.1:{port}/text"), "Portugal");
    // Typed into a field: still not in the text.
    d.look
        .eval("document.querySelector('input:not([type])').value='Ada typed'")
        .unwrap();
    d.table();
    assert!(!d.b.ax.page_text().unwrap().contains("Ada typed"));
    // Scrolled down: the text starts at what shows now.
    d.look.eval("window.scrollTo(0, document.body.scrollHeight)").unwrap();
    d.table();
    let below = d.b.ax.page_text().unwrap();
    assert_eq!(below, "The price is 12 USD");
    // A failed read has no text.
    drop(running);
    assert!(
        d.b.ax
            .tree(d.owner, [0.0, 0.0, VIEW[0] as f64, VIEW[1] as f64], VIEW)
            .is_err()
    );
    assert_eq!(d.b.ax.page_text(), None);
}

#[test]
fn no_input_of_a_desk_reaches_a_check_for_a_person() {
    let Some(browser) = find_browser() else {
        assert!(
            std::env::var("FREEFALL_DESK_E2E").is_err(),
            "FREEFALL_DESK_E2E is set and no browser was found"
        );
        eprintln!("no Edge or Chromium found: the desk test did not run");
        return;
    };
    let port = serve();
    let running = launch(&browser);
    let url = format!("http://127.0.0.1:{port}/asked");
    let mut d = Desk::at(&running);
    d.open(&url, "Rates");
    // The desk's own world has the page's elements and not its functions, so the page is worked through them.
    let got = |d: &mut Desk| -> String {
        std::thread::sleep(Duration::from_millis(150));
        let read = d.look.eval("document.documentElement.dataset.got||''").unwrap();
        read.as_str().unwrap().to_string()
    };
    let held = |r: Result<&'static str, String>, what: &str| {
        let why = r.expect_err(what);
        assert_eq!(
            why, "person_check: 127.0.0.1 asks for a check that you are a person",
            "{what}"
        );
    };
    let at = |x: f64, y: f64| PlannedEvent::MouseMove { x, y };
    let down = || PlannedEvent::MouseDown { button: Button::Left };
    let up = || PlannedEvent::MouseUp { button: Button::Left };
    let typed = || PlannedEvent::Unicode { text: "Ada".into() };

    // The form works. The boxes on it are a check's own, one known by its frame, one, closed to
    // scripts, by the field for its answer and one by its class: a pointer may pass, a press may not.
    let owner = d.owner;
    d.b.input
        .post(
            &[at(200.0, 220.0), down(), up(), typed()],
            Mode::Background,
            Some(owner),
        )
        .unwrap();
    for y in [340.0, 480.0, 580.0] {
        d.b.input.post(&[at(200.0, y)], Mode::Background, Some(owner)).unwrap();
        held(
            d.b.input.post(&[down(), up()], Mode::Background, Some(owner)),
            "a press on a check's box",
        );
        d.b.input.release_all().unwrap();
    }
    let before = got(&mut d);
    assert!(before.ends_with("input") || before.ends_with("mousemove"), "{before}");
    assert_eq!(before.matches("mousedown").count(), 1, "{before}");

    // One that comes up between two events of a line, and every kind of input after it.
    d.look
        .eval("var s=document.createElement('script');s.textContent=\"go.addEventListener('mousedown',ask)\";document.body.append(s),1")
        .unwrap();
    held(
        d.b.input.post(
            &[at(200.0, 130.0), down(), at(240.0, 130.0), up()],
            Mode::Background,
            Some(owner),
        ),
        "a drag that a check came up in",
    );
    for (what, events) in [
        ("a move", vec![at(300.0, 300.0)]),
        ("a press", vec![down()]),
        ("a scroll", vec![PlannedEvent::Scroll { dx: 0, dy: 700 }]),
        ("text", vec![typed()]),
        ("a key", vec![PlannedEvent::KeyDown { key: "down".into() }]),
        ("Tab", vec![PlannedEvent::KeyDown { key: "tab".into() }]),
    ] {
        held(d.b.input.post(&events, Mode::Background, Some(owner)), what);
        d.b.input.release_all().unwrap();
    }
    let button = d.find("button", "I am here");
    held(d.b.ax.act(owner, &button, &AxAction::Press), "a press by its number");
    held(d.b.ax.act(owner, &button, &AxAction::Focus), "a focus by its number");
    let after = got(&mut d);
    assert!(after.ends_with("ASKED"), "something reached the check: {after}");

    // Leaving a check for another page is getting past it, by its address or through the history.
    let link = OpenTarget::Link {
        url: format!("http://127.0.0.1:{port}/"),
    };
    held(d.b.input.open(&link, false), "an address opened at a check");
    for arrow in ["left", "right"] {
        let keys = ["alt", arrow].map(|key| PlannedEvent::KeyDown { key: key.into() });
        held(d.b.input.post(&keys, Mode::Background, Some(owner)), arrow);
        d.b.input.release_all().unwrap();
    }
    assert_eq!(d.look.eval("document.title").unwrap(), "Rates");

    // The check is held however long it stands. The person's own way on is a page that is none.
    std::thread::sleep(Duration::from_millis(2600));
    held(
        d.b.input.post(&[at(220.0, 700.0)], Mode::Background, Some(owner)),
        "a check that stands",
    );
    d.look.eval("document.getElementById('check').remove(),1").unwrap();
    d.b.input
        .post(&[at(210.0, 700.0)], Mode::Background, Some(owner))
        .unwrap();

    // Alt goes down on the open page, and the check is up when the arrow follows.
    let key = |key: &str| PlannedEvent::KeyDown { key: key.into() };
    d.b.input.post(&[key("alt")], Mode::Background, Some(owner)).unwrap();
    d.look
        .eval("var s=document.createElement('script');s.textContent='ask()';document.body.append(s),1")
        .unwrap();
    held(
        d.b.input.post(&[key("left")], Mode::Background, Some(owner)),
        "back in the history from a check",
    );
    d.b.input.release_all().unwrap();
    d.look.eval("document.getElementById('check').remove(),1").unwrap();

    // A page that says it and gets the check's frame a moment later.
    d.open(&url, "Rates");
    d.look
        .eval(
            "document.title='One moment';document.body.innerHTML='<h1>Rates</h1><p>Press and hold</p>';\
             setTimeout(function(){document.body.insertAdjacentHTML('beforeend','<div id=px-captcha style=\"width:300px;height:60px\">Hold</div>')},700),1",
        )
        .unwrap();
    held(
        d.b.input
            .post(&[at(100.0, 100.0), down(), up()], Mode::Background, Some(owner)),
        "a press before the check's frame was there",
    );
}
