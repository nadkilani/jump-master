//! A desk: an agent's own browser instead of the person's screen.
//!
//! `--desk ws://127.0.0.1:PORT/devtools/browser/ID` binds the session to a
//! browser the Jump Master app started for it: Microsoft Edge with its own
//! profile folder and no window, reached over the DevTools protocol on the
//! loopback address. The session runs as a Background session bound to that
//! one browser, so the rules of a bound app hold: frames show only its page,
//! element tables hold only its elements, password fields are blacked out and
//! never read. Nothing here touches the person's pointer, keyboard or
//! windows, so several desks can work at once while the person keeps working.
//!
//! - capture: `Page.captureScreenshot` of a fixed 1280 x 800 view, one frame
//!   pixel per page pixel.
//! - accessibility: the page's controls read by a script of the desk's own:
//!   links, buttons, fields, boxes and headings of the top document, of open
//!   shadow roots and of same-site frames. A frame of another site is not
//!   read (its controls are still clicked by coordinates). The script runs in
//!   a script world of its own (`Page.createIsolatedWorld`): it sees the
//!   page's elements, and the page's scripts cannot change what it calls.
//! - password fields are covered on the picture after it is taken, never by
//!   something put in the page, which the page could take out again.
//! - input: protocol mouse, wheel and key events and inserted text. The view
//!   has no address bar and no tabs: `open "https://..."` goes to a page,
//!   alt+left and alt+right go back and forward, and a page that opens a new
//!   tab is followed into it.
//! - a page that asks for a check that a person is there gets no input: each
//!   event asks the page first ([`Browser::input`]). The check is the person's.
//! - a page's own prompts never hold the desk: an alert is closed, a
//!   question is answered no, and a download is refused.
//!
//! Everything but the socket is OS-neutral and runs against any Chromium:
//! `tests/desk_browser.rs` drives a real one.

use std::cell::RefCell;
use std::collections::HashMap;
use std::net::{SocketAddr, TcpStream};
use std::rc::Rc;
use std::time::{Duration, Instant};

use freefall_client_core::backend::{Accessibility, AxAction, Backends, Capture, Focus, Frame, Input};
use freefall_client_core::lines::Button;
use freefall_client_core::open::OpenTarget;
use freefall_client_core::plan::PlannedEvent;
use freefall_client_core::privacy::{AxNode, CapturePlan, ProcessProbe, TargetBinding, WindowInfo};
use freefall_client_core::protocol::{AxElement, DisplayInfo, Mode, Point};
use serde_json::{Value, json};
use tungstenite::{Message, WebSocket};

use crate::keys::{self, Vk};
use crate::uia;

/// The view every desk has, in page pixels (and frame pixels).
pub const VIEW: [u32; 2] = [1280, 800];
/// The name the session knows a desk by (`--private` of a bound app).
pub const APP_NAME: &str = "desk";

const CALL_WAIT: Duration = Duration::from_secs(20);
// How long a browser that has just started may take to answer at all. Several start at once.
const HANDSHAKE_WAIT: Duration = Duration::from_secs(60);
// One read of the browser's socket while nothing is being waited for.
const READ_WAIT: Duration = Duration::from_millis(200);
const LOAD_WAIT: Duration = Duration::from_secs(12);
// How long a page that may be about to ask for a person is waited for before it gets input.
const PERSON_WAIT: Duration = Duration::from_millis(2500);
// How long after a choice in a list box the page is asked whether the box still shows it.
const CHOICE_HOLDS: Duration = Duration::from_millis(150);
const MASK_PAD: f64 = 4.0;
const WORLD_NAME: &str = "jump-master-desk";

/// `ws://127.0.0.1:PORT/devtools/browser/ID`, and nothing else: a desk is a
/// browser on this computer. Returns the socket address.
pub fn check_endpoint(url: &str) -> Result<SocketAddr, String> {
    let bad = || "a desk is reached at ws://127.0.0.1:PORT/devtools/browser/ID".to_string();
    let rest = url.strip_prefix("ws://127.0.0.1:").ok_or_else(bad)?;
    let (port, path) = rest.split_once('/').ok_or_else(bad)?;
    let port: u16 = port.parse().map_err(|_| bad())?;
    let id = path.strip_prefix("devtools/browser/").ok_or_else(bad)?;
    if port == 0 || id.is_empty() || id.len() > 64 || !id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-') {
        return Err(bad());
    }
    Ok(SocketAddr::from(([127, 0, 0, 1], port)))
}

/// The DevTools connection and the page the desk shows.
pub struct Browser {
    ws: WebSocket<TcpStream>,
    next: u64,
    /// Page targets, oldest first; the desk shows the newest.
    pages: Vec<String>,
    sessions: HashMap<String, String>,
    shown: Option<String>,
    session: String,
    closed: bool,
    /// The desk's own script world in the page shown, made when first needed.
    /// A page that goes elsewhere takes it away, and the next read makes one.
    /// Kept by the name the browser gives it across all its processes: a
    /// context's number starts again in each process, so after a page moved
    /// to another site the old number can be some other frame's.
    world: Option<String>,
    /// The desk's worlds the browser listed while one was being made:
    /// number, name across processes, frame.
    listed: Vec<(i64, String, String)>,
    /// The page that was given the time to become a check and did not.
    waited: Option<String>,
    /// What happened that the run's log should say: a prompt closed, a tab followed.
    pub notes: Vec<String>,
}

impl Browser {
    pub fn connect(endpoint: &str) -> Result<Browser, String> {
        let addr = check_endpoint(endpoint)?;
        let tcp = TcpStream::connect_timeout(&addr, Duration::from_secs(5))
            .map_err(|e| format!("cannot reach the desk's browser: {e}"))?;
        tcp.set_nodelay(true).ok();
        // The browser may take longer to answer the handshake than one read of
        // an event may wait (seen with Edge on Windows): the short wait is set
        // once the connection is up.
        tcp.set_read_timeout(Some(HANDSHAKE_WAIT)).ok();
        tcp.set_write_timeout(Some(CALL_WAIT)).ok();
        let (ws, _) = tungstenite::client::client(endpoint, tcp)
            .map_err(|e| format!("the desk's browser refused the connection: {e}"))?;
        ws.get_ref().set_read_timeout(Some(READ_WAIT)).ok();
        let mut b = Browser {
            ws,
            next: 0,
            pages: Vec::new(),
            sessions: HashMap::new(),
            shown: None,
            session: String::new(),
            closed: false,
            world: None,
            listed: Vec::new(),
            waited: None,
            notes: Vec::new(),
        };
        b.browser_call("Target.setDiscoverTargets", json!({ "discover": true }))?;
        // A download would write a file the person never asked for.
        b.browser_call("Browser.setDownloadBehavior", json!({ "behavior": "deny" }))
            .ok();
        b.show_newest()?;
        Ok(b)
    }

    /// The browser's process id, for the session's binding; 1 when the browser will not say.
    pub fn pid(&mut self) -> u32 {
        let info = self
            .browser_call("SystemInfo.getProcessInfo", json!({}))
            .unwrap_or(Value::Null);
        info["processInfo"]
            .as_array()
            .into_iter()
            .flatten()
            .find(|p| p["type"] == "browser")
            .and_then(|p| p["id"].as_u64())
            .map_or(1, |id| id as u32)
    }

    pub fn alive(&self) -> bool {
        !self.closed
    }

    fn send(&mut self, method: &str, params: Value, session: Option<&str>) -> Result<u64, String> {
        if self.closed {
            return Err("the desk's browser is closed".into());
        }
        self.next += 1;
        let mut msg = json!({ "id": self.next, "method": method, "params": params });
        if let Some(s) = session {
            msg["sessionId"] = json!(s);
        }
        if let Err(e) = self.ws.send(Message::Text(msg.to_string().into())) {
            self.closed = true;
            return Err(format!("the desk's browser is closed: {e}"));
        }
        Ok(self.next)
    }

    /// One message from the browser, or None when none came in the socket's read timeout.
    fn read(&mut self) -> Result<Option<Value>, String> {
        match self.ws.read() {
            Ok(Message::Text(text)) => Ok(serde_json::from_str(&text).ok()),
            Ok(Message::Close(_)) | Err(tungstenite::Error::ConnectionClosed | tungstenite::Error::AlreadyClosed) => {
                self.closed = true;
                Err("the desk's browser is closed".into())
            }
            Ok(_) => Ok(None),
            Err(tungstenite::Error::Io(e))
                if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut) =>
            {
                Ok(None)
            }
            Err(e) => {
                self.closed = true;
                Err(format!("the desk's browser is closed: {e}"))
            }
        }
    }

    fn wait(&mut self, id: u64, method: &str) -> Result<Value, String> {
        let until = Instant::now() + CALL_WAIT;
        loop {
            if Instant::now() > until {
                return Err(format!("the desk's browser did not answer {method}"));
            }
            let Some(msg) = self.read()? else { continue };
            if msg["id"].as_u64() == Some(id) {
                if let Some(e) = msg.get("error") {
                    return Err(format!("{method}: {}", e["message"].as_str().unwrap_or("refused")));
                }
                return Ok(msg["result"].clone());
            }
            self.event(&msg);
        }
    }

    fn browser_call(&mut self, method: &str, params: Value) -> Result<Value, String> {
        let id = self.send(method, params, None)?;
        self.wait(id, method)
    }

    /// A command to the page the desk shows.
    pub fn call(&mut self, method: &str, params: Value) -> Result<Value, String> {
        let session = self.session.clone();
        let id = self.send(method, params, Some(&session))?;
        self.wait(id, method)
    }

    /// What arrives between answers: tabs coming and going, and a page's own prompts.
    fn event(&mut self, msg: &Value) {
        let p = &msg["params"];
        match msg["method"].as_str() {
            Some("Target.targetCreated") if p["targetInfo"]["type"] == "page" => {
                if let Some(id) = p["targetInfo"]["targetId"].as_str()
                    && !self.pages.iter().any(|t| t == id)
                {
                    self.pages.push(id.to_string());
                }
            }
            Some("Target.targetDestroyed") => {
                if let Some(id) = p["targetId"].as_str() {
                    self.pages.retain(|t| t != id);
                    self.sessions.remove(id);
                }
            }
            Some("Runtime.executionContextCreated")
                if p["context"]["name"] == WORLD_NAME && msg["sessionId"].as_str() == Some(self.session.as_str()) =>
            {
                let c = &p["context"];
                if let (Some(id), Some(unique), Some(frame)) = (
                    c["id"].as_i64(),
                    c["uniqueId"].as_str(),
                    c["auxData"]["frameId"].as_str(),
                ) {
                    self.listed.push((id, unique.to_string(), frame.to_string()));
                }
            }
            Some("Page.javascriptDialogOpening") => {
                // An alert is closed and a leave-this-page prompt is let through; a
                // question is answered no. Sent without waiting: the page is held
                // until the browser has this, and the call in flight is waiting on it.
                let kind = p["type"].as_str().unwrap_or("alert");
                let accept = matches!(kind, "alert" | "beforeunload");
                let session = msg["sessionId"].as_str().map(str::to_string);
                self.send(
                    "Page.handleJavaScriptDialog",
                    json!({ "accept": accept }),
                    session.as_deref(),
                )
                .ok();
                let said: String = p["message"].as_str().unwrap_or("").chars().take(120).collect();
                self.notes.push(format!(
                    "the page asked ({kind}): {said:?}; {}",
                    if accept { "closed" } else { "answered no" }
                ));
            }
            _ => {}
        }
    }

    /// Show the newest tab: attach to it and give it the desk's view. A page
    /// that opened a new tab is followed; a closed tab falls back to the one before.
    pub fn show_newest(&mut self) -> Result<(), String> {
        if self.pages.is_empty() {
            let found = self.browser_call("Target.getTargets", json!({}))?;
            for t in found["targetInfos"].as_array().into_iter().flatten() {
                if t["type"] == "page"
                    && let Some(id) = t["targetId"].as_str()
                    && !self.pages.iter().any(|p| p == id)
                {
                    self.pages.push(id.to_string());
                }
            }
        }
        if self.pages.is_empty() {
            let made = self.browser_call("Target.createTarget", json!({ "url": "about:blank" }))?;
            let id = made["targetId"]
                .as_str()
                .ok_or("the desk's browser opened no page")?
                .to_string();
            if !self.pages.contains(&id) {
                self.pages.push(id);
            }
        }
        let newest = self.pages.last().cloned().ok_or("the desk's browser has no page")?;
        if self.shown.as_ref() == Some(&newest) {
            return Ok(());
        }
        let session = match self.sessions.get(&newest) {
            Some(s) => s.clone(),
            None => {
                let attached =
                    self.browser_call("Target.attachToTarget", json!({ "targetId": newest, "flatten": true }))?;
                let s = attached["sessionId"]
                    .as_str()
                    .ok_or("the desk's browser gave no page session")?
                    .to_string();
                self.sessions.insert(newest.clone(), s.clone());
                s
            }
        };
        if self.shown.is_some() {
            self.notes.push("the desk moved to the newest tab".into());
        }
        self.session = session;
        self.world = None;
        self.shown = Some(newest.clone());
        self.call("Page.enable", json!({}))?;
        self.call(
            "Emulation.setDeviceMetricsOverride",
            json!({ "width": VIEW[0], "height": VIEW[1], "deviceScaleFactor": 1, "mobile": false }),
        )?;
        // The page behaves as the one in front, with a caret and focus events.
        self.call("Emulation.setFocusEmulationEnabled", json!({ "enabled": true }))
            .ok();
        self.browser_call("Target.activateTarget", json!({ "targetId": newest }))
            .ok();
        Ok(())
    }

    /// Take in what the browser sent since the last call, then follow tabs.
    pub fn refresh(&mut self) -> Result<(), String> {
        // One cheap round trip drains the pending events through `wait`.
        self.browser_call("Browser.getVersion", json!({}))?;
        if self.pages.last() != self.shown.as_ref() {
            self.shown = self.shown.take().filter(|s| self.pages.contains(s));
            self.show_newest()?;
        }
        Ok(())
    }

    /// The desk's script world in the page shown: the page's elements, and
    /// none of what the page's scripts did to the browser's own functions.
    fn world(&mut self) -> Result<String, String> {
        if let Some(id) = &self.world {
            return Ok(id.clone());
        }
        let tree = self.call("Page.getFrameTree", json!({}))?;
        let frame = tree["frameTree"]["frame"]["id"]
            .as_str()
            .ok_or("the desk's page has no frame")?
            .to_string();
        let made = self.call(
            "Page.createIsolatedWorld",
            json!({ "frameId": frame, "worldName": WORLD_NAME }),
        )?;
        let id = made["executionContextId"]
            .as_i64()
            .ok_or("the desk's browser gave no script world")?;
        // The browser lists its contexts, each with its name across processes,
        // when asked to report them; it is asked only for as long as that takes,
        // so a page's console is never copied to the desk.
        self.listed.clear();
        let asked = self.call("Runtime.enable", json!({}));
        self.call("Runtime.disable", json!({})).ok();
        asked?;
        let unique = std::mem::take(&mut self.listed)
            .into_iter()
            .find(|w| w.0 == id && w.2 == frame)
            .map(|w| w.1)
            .ok_or("Cannot find the desk's script world: the page went elsewhere")?;
        self.world = Some(unique.clone());
        Ok(unique)
    }

    /// Run a script over the page and return its value, waited for when it is
    /// a promise. The script runs in the desk's own world, never the page's:
    /// a page that replaced `querySelectorAll` or a field's `type` changes
    /// nothing of what a read finds.
    pub fn eval(&mut self, script: &str) -> Result<Value, String> {
        for again in [true, false] {
            let answer = self.world().and_then(|world| {
                self.call(
                    "Runtime.evaluate",
                    json!({ "expression": script, "uniqueContextId": world, "returnByValue": true, "awaitPromise": true }),
                )
            });
            let r = match answer {
                Ok(r) => r,
                Err(e) => {
                    self.world = None;
                    // The page went elsewhere since the world was made and the
                    // script never started: once more, in the new page's world.
                    if again && !self.closed && (e.contains("Cannot find") || e.contains("uniqueContextId not found")) {
                        continue;
                    }
                    return Err(e);
                }
            };
            if let Some(e) = r.get("exceptionDetails") {
                return Err(format!(
                    "the page refused a read: {}",
                    e["text"].as_str().unwrap_or("script error")
                ));
            }
            return Ok(r["result"]["value"].clone());
        }
        Err("the page refused a read".into())
    }

    /// Input for the page, sent only when the page is no check for a person. The page is asked right
    /// before each event, so a check that came up inside an open page, or between two events of one
    /// line, gets none. Nothing is sent while that cannot be told.
    fn input(&mut self, method: &str, params: Value) -> Result<(), String> {
        let place = params["x"].as_f64().zip(params["y"].as_f64());
        // Passing over a check's own box on a form, scrolling there or tabbing on answers nothing.
        let passes = matches!(params["type"].as_str(), Some("mouseMoved" | "mouseWheel")) || params["code"] == "Tab";
        self.for_the_desk(place, !passes)?;
        self.call(method, params).map(|_| ())
    }

    /// Err when input at this place, or at the focus, belongs to the person at a check.
    fn for_the_desk(&mut self, place: Option<(f64, f64)>, answers: bool) -> Result<(), String> {
        let script = match place {
            Some((x, y)) => format!("({PERSON})({x},{y})"),
            None => format!("({PERSON})()"),
        };
        let until = Instant::now() + PERSON_WAIT;
        loop {
            let read = self.eval(&script);
            let said = read.as_ref().ok().and_then(Value::as_str).unwrap_or("");
            let parts: Vec<&str> = said.split(' ').collect();
            if let [kind, page, _, _, _, hit, site, _] = parts[..] {
                let asks = || {
                    Err(format!(
                        "person_check: {} asks for a check that you are a person",
                        if site == "-" { "this page" } else { site }
                    ))
                };
                if hit == "1" && answers {
                    return asks();
                }
                match kind {
                    "0" => return Ok(()),
                    "1" => return asks(),
                    // Still loading, or it says what such a page says: a check's frame may be on its way.
                    _ if self.waited.as_deref() == Some(page) => return Ok(()),
                    _ if Instant::now() > until => {
                        self.waited = Some(page.to_string());
                        return Ok(());
                    }
                    _ => {}
                }
            } else if self.closed || Instant::now() > until {
                return Err(read.err().unwrap_or_else(|| "the desk's page could not be read".into()));
            }
            std::thread::sleep(Duration::from_millis(60));
        }
    }

    /// Go to a link and wait, for a bounded time, until the page has its content. Not from a check for
    /// a person: leaving it for another page would be the model getting past it.
    pub fn navigate(&mut self, url: &str) -> Result<(), String> {
        self.for_the_desk(None, false)?;
        // `page_not_opened` leaves the task running: the model reads why and tries again or goes elsewhere.
        let r = match self.call("Page.navigate", json!({ "url": url })) {
            Ok(r) => r,
            Err(e) if self.closed => return Err(e),
            Err(e) => {
                // Not waited for: a browser too busy to open a page is slow to answer this too.
                let session = self.session.clone();
                self.send("Page.stopLoading", json!({}), Some(&session)).ok();
                return Err(format!("page_not_opened: {e}"));
            }
        };
        if let Some(e) = r["errorText"].as_str().filter(|e| !e.is_empty()) {
            return Err(format!("page_not_opened: the page did not open ({e})"));
        }
        self.settle();
        Ok(())
    }

    /// Wait until the page says it has loaded, at most LOAD_WAIT.
    pub fn settle(&mut self) {
        let until = Instant::now() + LOAD_WAIT;
        while Instant::now() < until {
            match self.eval("document.readyState") {
                Ok(Value::String(s)) if s == "complete" => return,
                Err(_) if self.closed => return,
                _ => std::thread::sleep(Duration::from_millis(120)),
            }
        }
    }
}

type Shared = Rc<RefCell<Browser>>;

/// What the desk's scripts share. `frameBox`: where a same-site frame shows
/// its page, `[left, top, width, height]` in the pixels of the document that
/// holds the frame, or null when the frame is drawn at another size (a
/// transform), where places inside it cannot be told from here. `deepAt`: the
/// element under a point of the view, through open shadow roots and same-site
/// frames. `editor`: the whole editable area an element is part of.
macro_rules! page_helpers {
    () => {
        r#"
function frameBox(el){
  var f=el.getBoundingClientRect();
  if(Math.abs(f.width-el.offsetWidth)>1||Math.abs(f.height-el.offsetHeight)>1)return null;
  var s=el.ownerDocument.defaultView.getComputedStyle(el);
  var pl=parseFloat(s.paddingLeft)||0,pt=parseFloat(s.paddingTop)||0,pr=parseFloat(s.paddingRight)||0,pb=parseFloat(s.paddingBottom)||0;
  return [f.left+el.clientLeft+pl,f.top+el.clientTop+pt,el.clientWidth-pl-pr,el.clientHeight-pt-pb];
}
function innerOf(el){
  if(el.tagName!=='IFRAME'&&el.tagName!=='FRAME')return null;
  var inner=null;try{inner=el.contentDocument;}catch(e){}
  return inner&&inner.documentElement?inner:null;
}
function meet(a,b){return [Math.max(a[0],b[0]),Math.max(a[1],b[1]),Math.min(a[2],b[2]),Math.min(a[3],b[3])];}
function deepAt(x,y){
  var el=document.elementFromPoint(x,y);
  for(var i=0;i<20&&el;i++){
    var sr=el.shadowRoot;
    if(sr){var s=sr.elementFromPoint(x,y);if(s&&s!==el&&s.getRootNode()===sr){el=s;continue;}}
    var inner=innerOf(el),box=inner?frameBox(el):null;
    if(!box)break;
    x-=box[0];y-=box[1];
    var n=inner.elementFromPoint(x,y);if(!n)break;
    el=n;
  }
  return el;
}
function editor(el){
  while(el&&el.isContentEditable&&el.parentElement&&el.parentElement.isContentEditable)el=el.parentElement;
  return el;
}
// A list box's options a person could choose: [where it is, what it reads, is it chosen].
function options(el){
  function gone(e){return el.ownerDocument.defaultView.getComputedStyle(e).display==='none';}
  return [].map.call(el.options,function(o,i){
    var g=o.parentElement,off=o.disabled||(g.tagName==='OPTGROUP'&&(g.disabled||gone(g)));
    return off||gone(o)?null:[i,o.label,i===el.selectedIndex];
  }).filter(Boolean);
}
"#
    };
}

/// The script that reads a page's controls and its text. Returns JSON:
/// `nodes`, each with role, names, the rectangle of what shows of it in page
/// pixels and the dialog it sits in, `dialogs` with their title and text, and
/// `text`. A control is listed when the middle of what shows of it is in the
/// view and is the control itself (or its label): never one scrolled out of
/// its frame, never one under something else. A password field is reported
/// by its rectangle alone: never its name, never its value.
///
/// `text` is the page's readable text in document order, through open shadow
/// roots and same-site frames, from the first text whose box ends below the
/// top of the view and on below it, at most 8000 characters: whitespace
/// collapsed, a line for each block and table row, ` | ` between cells.
/// Only text nodes are read, so a field's value never is (a password field's
/// included), and never what is in a field, a script, a style, a template or
/// a list of options, nor anything not drawn (display none, visibility
/// hidden, no size). Of what is drawn and hidden from screen readers
/// (aria-hidden) only a rating is read ("4.6", "4.6/5", "4.6 (294)"): results pages draw one
/// that way and name it in a label, which this text does not hold. The part is
/// judged whole: it must be the rating and nothing else, be what the eye sees
/// at its place, stand apart from other figures and not be in the words beside
/// it already. Everything else there stays out, a price above all: it is often
/// a copy, a part of a number ("$49" and a small "95") or on a card out of sight.
const READ_PAGE: &str = concat!(
    "(function(){",
    page_helpers!(),
    r#"
var nodes=[],dialogs=[],dialogEls=[],LIMIT=400,W=window.innerWidth,H=window.innerHeight;
function clean(s,n){return (s||'').replace(/\s+/g,' ').trim().slice(0,n);}
function words(el,n){return clean(el.innerText||el.textContent,n);}
function labelled(el,n){
  // The first of a control's labels that has words: a switch is often a hidden box inside
  // a label that holds only its drawing, with the words in a second label.
  for(var i=0;el.labels&&i<el.labels.length;i++){var w=words(el.labels[i],n);if(w)return w;}
  return '';
}
function role(el){
  var t=el.tagName,r=(el.getAttribute('role')||'').toLowerCase();
  // A box that suggests entries while it is typed in is a text field, not a list to choose from.
  if(r==='combobox'&&(t==='INPUT'||t==='TEXTAREA'||el.isContentEditable)&&!el.readOnly)r='';
  if(r==='button'||r==='link'||r==='tab'||r==='menuitem'||r==='checkbox'||r==='radio'||r==='combobox'||r==='slider')return r;
  if(r==='textbox'||r==='searchbox')return 'field';
  if(r==='switch')return 'checkbox';
  if(r==='option'||r==='menuitemcheckbox'||r==='menuitemradio')return 'menuitem';
  if(t==='A')return el.hasAttribute('href')?'link':null;
  if(t==='BUTTON'||t==='SUMMARY')return 'button';
  if(t==='TEXTAREA')return 'field';
  if(t==='SELECT')return 'combobox';
  if(t==='INPUT'){
    var k=(el.type||'text').toLowerCase();
    if(k==='hidden')return null;
    if(k==='button'||k==='submit'||k==='reset'||k==='image'||k==='file')return 'button';
    if(k==='checkbox')return 'checkbox';
    if(k==='radio')return 'radio';
    if(k==='range')return 'slider';
    return 'field';
  }
  if(el.isContentEditable&&!(el.parentElement&&el.parentElement.isContentEditable))return 'field';
  if(/^H[1-6]$/.test(t))return 'text';
  if(t==='IMG'&&el.alt)return 'image';
  return null;
}
function named(el,r){
  var a=el.getAttribute('aria-label');
  if(a)return clean(a,120);
  var by=el.getAttribute('aria-labelledby');
  if(by){var parts=by.split(/\s+/).map(function(id){var e=el.ownerDocument.getElementById(id);return e?words(e,120):'';});var j=clean(parts.join(' '),120);if(j)return j;}
  if(el.tagName==='INPUT'&&r==='button')return clean(el.value||el.alt||el.title,120);
  if(el.tagName==='IMG')return clean(el.alt,120);
  if(r==='field'||r==='combobox'||r==='slider')return clean(el.title,120);
  return words(el,120)||clean(el.title,120);
}
function dialogOf(el){
  var d=el.closest?el.closest('dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true]'):null;
  if(!d)return -1;
  var i=dialogEls.indexOf(d);
  if(i<0){
    dialogEls.push(d);i=dialogEls.length-1;
    var h=d.querySelector('h1,h2,h3,[role=heading]');
    dialogs.push({t:clean(d.getAttribute('aria-label'),120)||(h?words(h,120):''),x:words(d,400)});
  }
  return i;
}
function inside(hit,el){
  for(var n=hit,i=0;n&&i<500;i++){
    if(n===el)return true;
    if(n.parentNode)n=n.parentNode;
    else if(n.host)n=n.host;
    else if(n.nodeType===9){var f=null;try{f=n.defaultView&&n.defaultView.frameElement;}catch(e){}n=f;}
    else n=null;
  }
  return false;
}
function walk(root,ox,oy,doc,clip){
  var all=root.querySelectorAll('*');
  for(var i=0;i<all.length&&nodes.length<LIMIT;i++){
    var el=all[i];
    if(el.shadowRoot)walk(el.shadowRoot,ox,oy,doc,clip);
    if(el.tagName==='IFRAME'||el.tagName==='FRAME'){
      var inner=innerOf(el),box=inner?frameBox(el):null;
      if(box){
        var fx=ox+box[0],fy=oy+box[1],shows=meet(clip,[fx,fy,fx+box[2],fy+box[3]]);
        if(shows[2]>shows[0]&&shows[3]>shows[1])walk(inner,fx,fy,inner,shows);
      }
      continue;
    }
    var r=role(el);
    if(!r)continue;
    var b=el.getBoundingClientRect();
    if(b.width<=0||b.height<=0)continue;
    var s=doc.defaultView.getComputedStyle(el);
    if(s.visibility==='hidden'||s.display==='none')continue;
    var v=meet(clip,[b.left+ox,b.top+oy,b.right+ox,b.bottom+oy]);
    if(v[2]<=v[0]||v[3]<=v[1])continue;
    var cx=(v[0]+v[2])/2,cy=(v[1]+v[3])/2;
    if(cx<0||cy<0||cx>=W||cy>=H)continue;
    var hit=deepAt(cx,cy);
    if(hit&&hit!==el&&!inside(hit,el)&&!(hit.shadowRoot&&hit.shadowRoot.contains(el))){
      var lab=hit.closest?hit.closest('label'):null;
      if(!(lab&&(lab.control===el||lab.contains(el))))continue;
    }
    var n={r:r,x:v[0],y:v[1],w:v[2]-v[0],h:v[3]-v[1],d:dialogOf(el)};
    if(el.tagName==='INPUT'&&(el.type||'').toLowerCase()==='password'){n.s=true;nodes.push(n);continue;}
    n.t=named(el,r);
    n.e=!(el.matches(':disabled')||el.getAttribute('aria-disabled')==='true');
    if(el.id)n.i=clean(el.id,80);
    if(r==='field'||r==='combobox'||r==='slider'){
      var l=labelled(el,120);if(l)n.l=l;
      if(el.placeholder)n.p=clean(el.placeholder,120);
      if(el.tagName==='SELECT'){var o=el.options[el.selectedIndex];n.v=o?clean(o.text,200):'';}
      else n.v=clean(el.value!==undefined&&el.tagName!=='DIV'?String(el.value):el.innerText,200);
    }
    if(r==='checkbox'||r==='radio'){
      var c=el.getAttribute('aria-checked');
      n.v=el.indeterminate||c==='mixed'?'mixed':(el.checked||c==='true'?'on':'off');
      if(!n.t)n.t=labelled(el,120);
    }
    nodes.push(n);
  }
}
walk(document,0,0,document,[-1e9,-1e9,1e9,1e9]);
var text='',pend='',TEXT_LIMIT=8000,seen=0,GAPS={'':0,' ':1,' | ':2,'\n':3};
var SKIP={SCRIPT:1,STYLE:1,NOSCRIPT:1,TEMPLATE:1,INPUT:1,TEXTAREA:1,SELECT:1,OPTION:1,DATALIST:1};
function gap(g){if(GAPS[g]>GAPS[pend])pend=g;}
var RATING=/^(?:\d[.,]\d|(?:10|\d)(?:[.,]\d)?\s?\/\s?(?:5|10))(?:\s?\([\d.,]+ ?[KM]?\))?$/i,drawn=-1,before='';
// The rating an aria-hidden part shows, or ''. When in doubt it is left out.
function rating(el,oy){
  if((el.textContent||'').length>400)return '';
  var said=(el.innerText||'').replace(/\s+/g,' ').trim(),figure=(/^[\d.,]+/.exec(said)||[''])[0];
  if(!RATING.test(said))return '';
  var b=el.getBoundingClientRect(),view=el.ownerDocument.defaultView,doc=el.ownerDocument;
  if(b.width<4||b.height<4||b.bottom+oy<=0||b.left<0||b.right>W)return '';
  var shows=[b.left,b.top,b.right,b.bottom],inView=b.top+oy>=0&&b.bottom+oy<=H;
  for(var p=el,i=0;p&&p.nodeType===1&&i<200;i++,p=p.parentElement){
    var s=view.getComputedStyle(p),q=p.getBoundingClientRect();
    if(s.visibility!=='visible'&&p===el||parseFloat(s.opacity)<0.2||s.clipPath!=='none'||(s.clip!=='auto'&&s.position==='absolute'))return '';
    if(p!==el&&p!==doc.body&&p!==doc.documentElement&&(s.overflowX!=='visible'||s.overflowY!=='visible'))shows=meet(shows,[q.left,inView?q.top:-1e9,q.right,inView?q.bottom:1e9]);
    // Out of the view nothing can say what lies on top, so nothing may lie there.
    if(!inView&&q.height<H/2&&(s.position==='absolute'||s.position==='fixed'))return '';
  }
  if(shows[2]-shows[0]<b.width-1||shows[3]-shows[1]<b.height-1)return '';
  if(inView){
    // On top of it only what is seen through: a card's link often lies over the whole card.
    var on=doc.elementsFromPoint((b.left+b.right)/2,(b.top+b.bottom)/2),at=0;
    while(at<on.length&&!el.contains(on[at])&&!on[at].contains(el)){
      var o=view.getComputedStyle(on[at]);
      var words=doc.createRange();words.selectNodeContents(on[at]);
      var lies=[].some.call(words.getClientRects(),function(w){return w.width>1&&w.height>1&&w.left<b.right&&w.right>b.left&&w.top<b.bottom&&w.bottom>b.top;});
      if(!/^(transparent|rgba\(.*, 0\))$/.test(o.backgroundColor)||o.backgroundImage!=='none'||lies||
        /^(IMG|SVG|VIDEO|CANVAS|IFRAME|OBJECT|EMBED)$/i.test(on[at].tagName))return '';
      at++;
    }
    if(at>=on.length)return '';
  }
  // One piece of text, not two drawn side by side.
  var texts=doc.createTreeWalker(el,4),whole=false,t;
  while((t=texts.nextNode()))if(t.data.trim().indexOf(figure)===0)whole=true;
  if(!whole)return '';
  // Said already in the words beside it, drawn or for screen readers only.
  for(var a=el.parentElement,j=0;a&&j<3;j++,a=a.parentElement){
    var all=a.textContent||'';
    if(all.length>200)break;
    if(all.split(figure).length>2)return '';
  }
  return said;
}
function read(node,oy,shown,cell){
  if(text.length>=TEXT_LIMIT||++seen>200000)return;
  if(node.nodeType===3){
    var raw=node.data;
    if(!shown||!raw)return;
    if(!/\S/.test(raw)){gap(' ');return;}
    var range=node.ownerDocument.createRange();range.selectNodeContents(node);
    var b=range.getBoundingClientRect();
    if(b.width<=0||b.height<=0||b.bottom<=0||b.bottom+oy<=0)return;
    if(/^\s/.test(raw))gap(' ');
    // A figure right after a rating may be the rest of one number.
    if(drawn>=0&&GAPS[pend]<2&&/^\s*[\d.,%$\u20ac\u00a3\u00a5\u20b9]/.test(raw)){text=text.slice(0,drawn);gap(before);}
    drawn=-1;
    if(text&&pend)text+=pend;
    text+=raw.replace(/\s+/g,' ').trim();pend='';
    if(/\s$/.test(raw))gap(' ');
    return;
  }
  if(node.nodeType!==1)return;
  var el=node,t=el.tagName,r=(el.getAttribute('role')||'').toLowerCase();
  if(SKIP[t]||el.isContentEditable||r==='textbox'||r==='searchbox')return;
  var s=el.ownerDocument.defaultView.getComputedStyle(el);
  if(!s||s.display==='none')return;
  if(el.getAttribute('aria-hidden')==='true'){
    var fig=rating(el,oy);
    if(!fig||(GAPS[pend]<2&&/[\d.,%$\u20ac\u00a3\u00a5\u20b9]$/.test(text)))return;
    gap(' ');
    drawn=text.length;before=pend;
    if(text)text+=pend;
    text+=fig;pend='';gap(' ');
    return;
  }
  if(t==='BR'){gap(cell?' ':'\n');return;}
  var d=s.display,isCell=d==='table-cell',block=!isCell&&d.indexOf('inline')!==0&&d!=='contents';
  var edge=cell?' ':'\n';
  if(isCell)gap(' | ');else if(block)gap(edge);
  var inner=innerOf(el);
  if(inner){
    var box=frameBox(el);
    if(box&&inner.body)read(inner.body,oy+box[1],true,cell);
  }else{
    var kids=el.shadowRoot?el.shadowRoot.childNodes:el.childNodes;
    if(t==='SLOT'&&el.assignedNodes){var given=el.assignedNodes();if(given.length)kids=given;}
    var vis=s.visibility==='visible';
    for(var i=0;i<kids.length;i++)read(kids[i],oy,vis,cell||isCell);
  }
  if(block)gap(edge);
}
read(document.body||document.documentElement,0,true,false);
return JSON.stringify({nodes:nodes,dialogs:dialogs,text:text.slice(0,TEXT_LIMIT)});
})()"#
);

const PAGE_HELPERS: &str = page_helpers!();

/// Whether the page is a site's check that a person is there, and whether a
/// place on it (or the focus) is such a check's own box. The app looks at the
/// page with the same script and says what it returns
/// (pc/features/DeskPerson.cs); pc/tests/test_desk.py holds the two together.
const PERSON: &str = r#"function(x,y){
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
}"#;

/// Password fields that show on the page now, `[x, y, w, h]` in page pixels:
/// what a frame cuts off is left out, and a frame drawn at another size is
/// covered whole when a password field is anywhere in it.
const SECURE_RECTS: &str = concat!(
    "(function(){",
    page_helpers!(),
    r#"
var out=[];
function secure(el){return el.tagName==='INPUT'&&(el.type||'').toLowerCase()==='password';}
function any(root){
  var all=root.querySelectorAll('*');
  for(var i=0;i<all.length;i++){
    var el=all[i],inner=innerOf(el);
    if(secure(el)||(el.shadowRoot&&any(el.shadowRoot))||(inner&&any(inner)))return true;
  }
  return false;
}
function put(r,clip){var v=meet(clip,r);if(v[2]>v[0]&&v[3]>v[1])out.push([v[0],v[1],v[2]-v[0],v[3]-v[1]]);}
function walk(root,ox,oy,clip){
  var all=root.querySelectorAll('*');
  for(var i=0;i<all.length;i++){
    var el=all[i];
    if(el.shadowRoot)walk(el.shadowRoot,ox,oy,clip);
    var inner=innerOf(el);
    if(inner){
      var box=frameBox(el),f=el.getBoundingClientRect();
      if(box){
        var fx=ox+box[0],fy=oy+box[1],shows=meet(clip,[fx,fy,fx+box[2],fy+box[3]]);
        if(shows[2]>shows[0]&&shows[3]>shows[1])walk(inner,fx,fy,shows);
      }else if(any(inner))put([f.left+ox,f.top+oy,f.right+ox,f.bottom+oy],clip);
      continue;
    }
    if(secure(el)){
      var b=el.getBoundingClientRect();
      if(b.width>0&&b.height>0)put([b.left+ox,b.top+oy,b.right+ox,b.bottom+oy],clip);
    }
  }
}
walk(document,0,0,[-1e9,-1e9,1e9,1e9]);
return JSON.stringify(out);
})()"#
);

/// Black boxes painted on a picture: `(data, boxes, width, height)` with the
/// picture as base64, boxes `[x, y, w, h]` in the pixels of the region the
/// picture shows, and that region's size. Returns the covered picture as
/// base64. The browser does the work in the desk's own script world: nothing
/// is put in the page, so the page has nothing to take away.
const COVER: &str = r#"(async function(data,boxes,rw,rh){
var raw=atob(data),bytes=new Uint8Array(raw.length);
for(var i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
var img=await createImageBitmap(new Blob([bytes],{type:'image/jpeg'}));
var c=new OffscreenCanvas(img.width,img.height),g=c.getContext('2d');
g.drawImage(img,0,0);
var sx=img.width/rw,sy=img.height/rh;
g.fillStyle='#000';
boxes.forEach(function(r){g.fillRect(Math.floor(r[0]*sx),Math.floor(r[1]*sy),Math.ceil(r[2]*sx)+1,Math.ceil(r[3]*sy)+1);});
var blob=await c.convertToBlob({type:'image/jpeg',quality:0.72});
var out=new Uint8Array(await blob.arrayBuffer()),s='';
for(var j=0;j<out.length;j+=32768)s+=String.fromCharCode.apply(null,out.subarray(j,j+32768));
return btoa(s);
})"#;

/// The page's text from a read of [`READ_PAGE`]; None when it holds none.
pub fn page_text_from(read: &str) -> Option<String> {
    let v: Value = serde_json::from_str(read).ok()?;
    v["text"]
        .as_str()
        .map(str::trim)
        .filter(|t| !t.is_empty())
        .map(str::to_string)
}

/// The page read into nodes, rects in pixels of the frame that shows `region` at `frame`.
pub fn nodes_from(read: &str, owner: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String> {
    let v: Value = serde_json::from_str(read).map_err(|_| "the page's controls could not be read")?;
    let (sx, sy) = (frame[0] as f64 / region[2], frame[1] as f64 / region[3]);
    let text = |n: &Value, key: &str| n[key].as_str().filter(|s| !s.is_empty()).map(str::to_string);
    let mut dialogs: Vec<AxNode> = v["dialogs"]
        .as_array()
        .into_iter()
        .flatten()
        .map(|d| AxNode {
            role: "group".into(),
            title: text(d, "t"),
            enabled: true,
            owner: Some(owner),
            layer: Some("dialog".into()),
            dialog: true,
            children: text(d, "x")
                .into_iter()
                .map(|words| AxNode {
                    role: "text".into(),
                    title: Some(words),
                    enabled: true,
                    owner: Some(owner),
                    ..Default::default()
                })
                .collect(),
            ..Default::default()
        })
        .collect();
    let mut roots = Vec::new();
    for n in v["nodes"].as_array().into_iter().flatten() {
        let px =
            |key: &str, origin: f64, scale: f64| ((n[key].as_f64().unwrap_or(0.0) - origin) * scale).round() as i64;
        let size = |key: &str, scale: f64| (n[key].as_f64().unwrap_or(0.0) * scale).round() as i64;
        let node = AxNode {
            role: n["r"].as_str().unwrap_or("group").to_string(),
            title: text(n, "t"),
            label: text(n, "l"),
            placeholder: text(n, "p"),
            id: text(n, "i"),
            value: n["v"].as_str().map(str::to_string),
            enabled: n["e"].as_bool().unwrap_or(true),
            secure: n["s"].as_bool().unwrap_or(false),
            owner: Some(owner),
            rect: [
                px("x", region[0], sx),
                px("y", region[1], sy),
                size("w", sx),
                size("h", sy),
            ],
            ..Default::default()
        };
        match n["d"]
            .as_i64()
            .filter(|d| *d >= 0)
            .and_then(|d| dialogs.get_mut(d as usize))
        {
            Some(dialog) => dialog.children.push(node),
            None => roots.push(node),
        }
    }
    dialogs.extend(roots);
    Ok(dialogs)
}

struct DeskCapture {
    b: Shared,
    owner: TargetBinding,
}

fn view_bounds() -> [f64; 4] {
    [0.0, 0.0, VIEW[0] as f64, VIEW[1] as f64]
}

impl Capture for DeskCapture {
    fn refresh(&mut self) {
        // A browser that went away shows as no window: the session stops capturing.
        self.b.borrow_mut().refresh().ok();
    }
    fn displays(&self) -> Vec<DisplayInfo> {
        vec![DisplayInfo {
            id: 1,
            width_pt: VIEW[0] as f64,
            height_pt: VIEW[1] as f64,
            scale: 1.0,
            origin: [0.0, 0.0],
        }]
    }
    fn display_bounds(&self, display: u32) -> Option<[f64; 4]> {
        (display == 1).then(view_bounds)
    }
    fn windows(&self) -> Vec<WindowInfo> {
        vec![WindowInfo {
            owner: self.owner,
            rect: view_bounds(),
            on_screen: self.b.borrow().alive(),
        }]
    }
    fn grab(&mut self, _display: u32, plan: &CapturePlan) -> Result<Frame, String> {
        let mut b = self.b.borrow_mut();
        let masked = !plan.mask.is_empty();
        // A picture that gets covered is encoded twice: the first time finer.
        let quality = if masked { 92 } else { 72 };
        let mut params = json!({ "format": "jpeg", "quality": quality, "optimizeForSpeed": true });
        let r = plan.region;
        if r != view_bounds() {
            params["clip"] = json!({ "x": r[0], "y": r[1], "width": r[2], "height": r[3], "scale": 1 });
        }
        let shot = b.call("Page.captureScreenshot", params)?;
        let mut data = shot["data"]
            .as_str()
            .ok_or("the desk's browser sent no picture")?
            .to_string();
        if masked {
            // Black boxes over the password fields, on the picture. Without
            // them there is no frame: an uncovered picture is never sent.
            let boxes: Vec<[f64; 4]> = plan
                .mask
                .iter()
                .map(|m| {
                    [
                        m[0] - r[0] - MASK_PAD,
                        m[1] - r[1] - MASK_PAD,
                        m[2] + 2.0 * MASK_PAD,
                        m[3] + 2.0 * MASK_PAD,
                    ]
                })
                .collect();
            let covered = b
                .eval(&format!("{COVER}({},{},{},{})", json!(data), json!(boxes), r[2], r[3]))
                .map_err(|e| format!("password fields could not be covered: {e}"))?;
            data = covered
                .as_str()
                .filter(|d| !d.is_empty())
                .ok_or("password fields could not be covered")?
                .to_string();
        }
        let jpeg = base64_decode(&data)?;
        let (width, height) = jpeg_size(&jpeg).ok_or("the desk's browser sent a picture that could not be read")?;
        Ok(Frame {
            jpeg,
            width,
            height,
            owner: Some(self.owner),
        })
    }
}

struct DeskAx {
    b: Shared,
    /// The text the last read of the page found, until the session takes it.
    text: Option<String>,
}

/// Chooses the option that reads as `want` in the list box at a place of the
/// page, as a person's choice does: the page hears `input` and `change`.
/// `options` are what the page helper of that name returned for it.
fn choose(b: &mut Browser, at: (f64, f64), options: &Value, want: &str) -> Result<&'static str, String> {
    let options = options.as_array().map_or(&[][..], Vec::as_slice);
    let names: Vec<String> = options
        .iter()
        .map(|o| o[1].as_str().unwrap_or("").to_string())
        .collect();
    let option = &options[uia::pick_option(&names, want)?];
    if option[2] == true {
        return Ok("ax-value");
    }
    b.for_the_desk(Some(at), true)?;
    let (x, y) = at;
    let (i, name) = (&option[0], &option[1]);
    let done = b.eval(&format!(
        "(function(){{{PAGE_HELPERS} var el=deepAt({x},{y}),o=el&&el.tagName==='SELECT'&&el.options[{i}];\
         if(!o||o.label!=={name})return false;\
         el.focus();el.selectedIndex={i};window.jmChosen=[el,o.label];\
         el.dispatchEvent(new Event('input',{{bubbles:true,composed:true}}));el.dispatchEvent(new Event('change',{{bubbles:true}}));\
         return true;}})()"
    ))?;
    if done != Value::Bool(true) {
        return Err("stale_target".into());
    }
    // A page may put its list back a moment later. One that went elsewhere, or
    // made a new list, took the choice.
    std::thread::sleep(CHOICE_HOLDS);
    let kept = b.eval(
        "(function(){var c=window.jmChosen,o=c&&c[0].isConnected&&c[0].options[c[0].selectedIndex];window.jmChosen=null;\
         return !c||!c[0].isConnected||!!o&&o.label===c[1];})()",
    );
    if kept == Ok(Value::Bool(false)) {
        return Err(uia::OPTION_NOT_KEPT.into());
    }
    Ok("ax-value")
}

impl Accessibility for DeskAx {
    fn tree(&mut self, target: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String> {
        self.text = None;
        let read = self.b.borrow_mut().eval(READ_PAGE)?;
        let read = read.as_str().ok_or("the page's controls could not be read")?;
        let nodes = nodes_from(read, target, region, frame)?;
        self.text = page_text_from(read);
        Ok(nodes)
    }

    fn page_text(&mut self) -> Option<String> {
        self.text.take()
    }

    fn act(&mut self, _target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String> {
        let mut b = self.b.borrow_mut();
        let (x, y) = (
            element.x as f64 + element.w as f64 / 2.0,
            element.y as f64 + element.h as f64 / 2.0,
        );
        match action {
            AxAction::Press => {
                click(&mut b, x, y, Button::Left, 1, 0)?;
                Ok("ax-press")
            }
            AxAction::Focus => {
                b.for_the_desk(Some((x, y)), true)?;
                let done = b.eval(&format!(
                    "(function(){{{PAGE_HELPERS} var el=editor(deepAt({x},{y}));if(!el||!el.focus)return false;el.focus();return true;}})()"
                ))?;
                if done != Value::Bool(true) {
                    return Err("stale_target".into());
                }
                Ok("ax-focus")
            }
            AxAction::Insert(text) => {
                // As on Windows: the text takes the place of what a one-line
                // box holds, and goes after what a longer one does. In
                // formatted text the point falls on a paragraph or a bold word:
                // the text goes to the end of the whole editor, not of that part.
                b.for_the_desk(Some((x, y)), true)?;
                let ready = b.eval(&format!(
                    "(function(){{{PAGE_HELPERS} var el=editor(deepAt({x},{y}));if(!el)return 'gone';\
                     var kind=el.tagName==='INPUT'?(el.type||'text').toLowerCase():'';\
                     if(kind==='password')return 'secure';\
                     if(el.tagName==='SELECT'&&!el.multiple&&!el.matches(':disabled'))return options(el);\
                     var typed=el.tagName==='TEXTAREA'||(el.tagName==='INPUT'&&!/^(button|submit|reset|image|file|checkbox|radio|range|color|hidden)$/.test(kind));\
                     var edits=el.isContentEditable||(typed&&!el.readOnly&&!el.matches(':disabled'));\
                     if(!edits)return 'no';el.focus();\
                     try{{if(kind)el.select();else if(el.setSelectionRange){{var n=el.value.length;el.setSelectionRange(n,n);}}else{{var s=el.ownerDocument.getSelection();s.selectAllChildren(el);s.collapseToEnd();}}}}catch(e){{}}\
                     return 'ok';}})()"
                ))?;
                if ready.is_array() {
                    return choose(&mut b, (x, y), &ready, text);
                }
                match ready.as_str() {
                    Some("ok") => {}
                    Some("secure") => {
                        return Err("bad_command: secure text fields are never read or typed by element".into());
                    }
                    Some("gone") => return Err("stale_target".into()),
                    _ => return Err(uia::TAKES_NO_TEXT.into()),
                }
                b.input("Input.insertText", json!({ "text": text }))?;
                Ok("ax-insert")
            }
        }
    }

    fn focus(&mut self, _target: TargetBinding) -> Option<Focus> {
        let read = self
            .b
            .borrow_mut()
            .eval(
                "(function(){var el=document.activeElement;for(var i=0;i<10&&el&&el.shadowRoot&&el.shadowRoot.activeElement;i++)el=el.shadowRoot.activeElement;\
                 if(!el||el===document.body||el===document.documentElement)return '';\
                 var t=el.tagName,k=(el.type||'').toLowerCase();\
                 if(t==='INPUT'&&k==='password')return JSON.stringify({r:'securefield'});\
                 var o=(el.getAttribute('role')||'').toLowerCase();\
                 var r=/^(button|link|tab|menuitem)$/.test(o)?o:t==='A'?'link':t==='BUTTON'||t==='SUMMARY'||(t==='INPUT'&&/^(button|submit|reset|image|file)$/.test(k))?'button':t==='SELECT'?'combobox':\
                   t==='INPUT'&&k==='checkbox'?'checkbox':t==='INPUT'&&k==='radio'?'radio':t==='TEXTAREA'||t==='INPUT'||el.isContentEditable?'field':(el.getAttribute('role')||'group');\
                 var name=el.getAttribute('aria-label')||(r==='field'||r==='combobox'?(el.labels&&el.labels.length?el.labels[0].innerText:el.placeholder||''):(el.innerText||el.value||''));\
                 var d=el.closest('dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true]');\
                 return JSON.stringify({r:r,t:(name||'').replace(/\\s+/g,' ').trim().slice(0,120),c:d?(d.innerText||'').replace(/\\s+/g,' ').trim().slice(0,200):'',i:el.id||'',m:t==='TEXTAREA'||el.isContentEditable});})()",
            )
            .ok()?;
        let v: Value = serde_json::from_str(read.as_str().filter(|s| !s.is_empty())?).ok()?;
        let role = v["r"].as_str()?.to_string();
        if role == "securefield" {
            return Some(Focus {
                role,
                ..Default::default()
            });
        }
        Some(Focus {
            role,
            title: v["t"].as_str().unwrap_or("").to_string(),
            context: v["c"].as_str().unwrap_or("").to_string(),
            id: v["i"].as_str().unwrap_or("").to_string(),
            multiline: v["m"].as_bool(),
        })
    }

    fn secure_fields(&mut self, _target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        let read = self.b.borrow_mut().eval(SECURE_RECTS)?;
        let rects: Vec<[f64; 4]> = serde_json::from_str(read.as_str().ok_or("password fields could not be checked")?)
            .map_err(|_| "password fields could not be checked")?;
        Ok(rects)
    }
}

/// A key as the DevTools protocol names it.
#[derive(Debug, Clone, PartialEq)]
pub struct KeyDef {
    pub key: String,
    pub code: String,
    pub vk: u16,
    /// What the key types with no Ctrl, Alt or Windows key held.
    pub text: Option<String>,
    /// Its modifier bit (Alt 1, Ctrl 2, Meta 4, Shift 8), 0 for any other key.
    pub modifier: u8,
}

/// A planned key name as a protocol key. The names are the Windows client's
/// (`keys::virtual_key`), so a line means the same key on a desk as in Drive.
pub fn key_def(name: &str) -> Result<KeyDef, String> {
    let plain = |key: &str, code: &str, vk: u16| KeyDef {
        key: key.into(),
        code: code.into(),
        vk,
        text: None,
        modifier: 0,
    };
    let held = |key: &str, code: &str, vk: u16, bit: u8| KeyDef {
        modifier: bit,
        ..plain(key, code, vk)
    };
    Ok(match keys::virtual_key(name)? {
        Vk::NeedsLayout(c) => {
            let (code, vk) = US_KEYS.iter().find(|k| k.0 == c).map_or(("", 0), |k| (k.2, k.3));
            KeyDef {
                text: Some(c.to_string()),
                ..plain(&c.to_string(), code, vk)
            }
        }
        Vk::Code(vk) => match vk {
            0x08 => plain("Backspace", "Backspace", 8),
            0x09 => plain("Tab", "Tab", 9),
            0x0D => KeyDef {
                text: Some("\r".into()),
                ..plain("Enter", "Enter", 13)
            },
            0x14 => plain("CapsLock", "CapsLock", 20),
            0x1B => plain("Escape", "Escape", 27),
            0x20 => KeyDef {
                text: Some(" ".into()),
                ..plain(" ", "Space", 32)
            },
            0x21 => plain("PageUp", "PageUp", 33),
            0x22 => plain("PageDown", "PageDown", 34),
            0x23 => plain("End", "End", 35),
            0x24 => plain("Home", "Home", 36),
            0x25 => plain("ArrowLeft", "ArrowLeft", 37),
            0x26 => plain("ArrowUp", "ArrowUp", 38),
            0x27 => plain("ArrowRight", "ArrowRight", 39),
            0x28 => plain("ArrowDown", "ArrowDown", 40),
            0x2E => plain("Delete", "Delete", 46),
            0x5B => held("Meta", "MetaLeft", 91, 4),
            0x5C => held("Meta", "MetaRight", 92, 4),
            0xA0 => held("Shift", "ShiftLeft", 16, 8),
            0xA1 => held("Shift", "ShiftRight", 16, 8),
            0xA2 => held("Control", "ControlLeft", 17, 2),
            0xA3 => held("Control", "ControlRight", 17, 2),
            0xA4 => held("Alt", "AltLeft", 18, 1),
            0xA5 => held("Alt", "AltRight", 18, 1),
            0x70..=0x7B => {
                let name = format!("F{}", vk - 0x6F);
                plain(&name, &name, vk)
            }
            0x30..=0x39 => {
                let c = (vk as u8 as char).to_string();
                KeyDef {
                    text: Some(c.clone()),
                    ..plain(&c, &format!("Digit{c}"), vk)
                }
            }
            0x41..=0x5A => {
                let upper = vk as u8 as char;
                let lower = upper.to_ascii_lowercase().to_string();
                KeyDef {
                    text: Some(lower.clone()),
                    ..plain(&lower, &format!("Key{upper}"), vk)
                }
            }
            _ => return Err(format!("unsupported key on a desk: {name}")),
        },
    })
}

/// The punctuation keys of a US keyboard: what the key types, what it types
/// with Shift, its protocol code and its virtual key.
const US_KEYS: [(char, char, &str, u16); 11] = [
    ('`', '~', "Backquote", 192),
    ('-', '_', "Minus", 189),
    ('=', '+', "Equal", 187),
    ('[', '{', "BracketLeft", 219),
    (']', '}', "BracketRight", 221),
    ('\\', '|', "Backslash", 220),
    (';', ':', "Semicolon", 186),
    ('\'', '"', "Quote", 222),
    (',', '<', "Comma", 188),
    ('.', '>', "Period", 190),
    ('/', '?', "Slash", 191),
];

/// What a key types while Shift is held. A desk has no keyboard layout of
/// its own: digits and punctuation give what a US keyboard gives (Shift and 2
/// is `@`), and a letter is its capital.
pub fn shifted(text: &str) -> String {
    let mut chars = text.chars();
    if let (Some(c), None) = (chars.next(), chars.next()) {
        if let Some(d) = c.to_digit(10) {
            return ")!@#$%^&*(".chars().nth(d as usize).unwrap_or(c).to_string();
        }
        if let Some(k) = US_KEYS.iter().find(|k| k.0 == c) {
            return k.1.to_string();
        }
    }
    text.to_uppercase()
}

fn button_name(b: Button) -> (&'static str, u8) {
    match b {
        Button::Left => ("left", 1),
        Button::Right => ("right", 2),
        Button::Middle => ("middle", 4),
    }
}

fn mouse(
    b: &mut Browser,
    kind: &str,
    at: (f64, f64),
    button: &str,
    buttons: u8,
    count: u32,
    modifiers: u8,
) -> Result<(), String> {
    let (x, y) = at;
    b.input(
        "Input.dispatchMouseEvent",
        json!({ "type": kind, "x": x, "y": y, "button": button, "buttons": buttons, "clickCount": count, "modifiers": modifiers }),
    )
}

fn click(b: &mut Browser, x: f64, y: f64, button: Button, count: u32, modifiers: u8) -> Result<(), String> {
    let (name, bit) = button_name(button);
    mouse(b, "mouseMoved", (x, y), "none", 0, 0, modifiers)?;
    for n in 1..=count {
        mouse(b, "mousePressed", (x, y), name, bit, n, modifiers)?;
        mouse(b, "mouseReleased", (x, y), name, 0, n, modifiers)?;
    }
    Ok(())
}

struct DeskInput {
    b: Shared,
    at: (f64, f64),
    buttons: u8,
    modifiers: u8,
    keys: Vec<String>,
    held_buttons: Vec<Button>,
    /// The button of the last press and how many presses ran together, for a double click.
    run: Option<(Button, u32)>,
}

impl DeskInput {
    fn key(&mut self, b: &mut Browser, name: &str, down: bool) -> Result<(), String> {
        let def = key_def(name)?;
        if def.modifier != 0 {
            if down {
                self.modifiers |= def.modifier;
            } else {
                self.modifiers &= !def.modifier;
            }
        }
        // The view has no browser buttons: back and forward are the page's history.
        if down && self.modifiers == 1 && matches!(def.vk, 37 | 39) {
            b.for_the_desk(None, false)?;
            b.eval(if def.vk == 37 {
                "history.back(),1"
            } else {
                "history.forward(),1"
            })?;
            std::thread::sleep(Duration::from_millis(150));
            b.settle();
            return Ok(());
        }
        // What the key is called follows Shift, going down and coming up alike:
        // a page that pairs the two by name sees `@` released, not `2`.
        let typed = def
            .text
            .as_ref()
            .map(|t| if self.modifiers & 8 != 0 { shifted(t) } else { t.clone() });
        let key = match &typed {
            Some(t) if def.vk != 13 => t.clone(),
            _ => def.key.clone(),
        };
        // Only a key going down with nothing but Shift held types anything.
        let text = typed.filter(|_| down && self.modifiers & !8 == 0);
        let kind = match (down, &text) {
            (true, Some(_)) => "keyDown",
            (true, None) => "rawKeyDown",
            (false, _) => "keyUp",
        };
        let mut params = json!({ "type": kind, "key": key, "code": def.code, "windowsVirtualKeyCode": def.vk, "modifiers": self.modifiers });
        if let Some(t) = text {
            params["text"] = json!(t);
        }
        b.input("Input.dispatchKeyEvent", params)?;
        let name = name.to_ascii_lowercase();
        if down {
            if !self.keys.contains(&name) {
                self.keys.push(name);
            }
        } else {
            self.keys.retain(|k| *k != name);
        }
        Ok(())
    }
}

impl Input for DeskInput {
    fn name(&self) -> &'static str {
        "desk"
    }

    fn post(
        &mut self,
        events: &[PlannedEvent],
        _mode: Mode,
        _target: Option<TargetBinding>,
    ) -> Result<&'static str, String> {
        let shared = self.b.clone();
        let mut b = shared.borrow_mut();
        // Every key name is checked before anything goes out.
        for e in events {
            if let PlannedEvent::KeyDown { key } | PlannedEvent::KeyUp { key } = e {
                key_def(key)?;
            }
        }
        for e in events {
            match e {
                PlannedEvent::MouseMove { x, y } => {
                    self.at = (*x, *y);
                    self.run = None;
                    let name = self.held_buttons.first().map_or("none", |b| button_name(*b).0);
                    mouse(&mut b, "mouseMoved", (*x, *y), name, self.buttons, 0, self.modifiers)?;
                }
                PlannedEvent::MouseDown { button } => {
                    let (name, bit) = button_name(*button);
                    let count = match self.run {
                        Some((last, n)) if last == *button => n + 1,
                        _ => 1,
                    };
                    self.run = Some((*button, count));
                    self.buttons |= bit;
                    if !self.held_buttons.contains(button) {
                        self.held_buttons.push(*button);
                    }
                    mouse(
                        &mut b,
                        "mousePressed",
                        self.at,
                        name,
                        self.buttons,
                        count,
                        self.modifiers,
                    )?;
                }
                PlannedEvent::MouseUp { button } => {
                    let (name, bit) = button_name(*button);
                    self.buttons &= !bit;
                    self.held_buttons.retain(|h| h != button);
                    let count = self.run.map_or(1, |(_, n)| n);
                    mouse(
                        &mut b,
                        "mouseReleased",
                        self.at,
                        name,
                        self.buttons,
                        count,
                        self.modifiers,
                    )?;
                }
                PlannedEvent::Scroll { dx, dy } => {
                    // The same sign as everywhere: dy > 0 moves down the page, in page pixels.
                    let clamp = |v: i64| v.clamp(-20_000, 20_000);
                    b.input(
                        "Input.dispatchMouseEvent",
                        json!({ "type": "mouseWheel", "x": self.at.0, "y": self.at.1, "deltaX": clamp(*dx), "deltaY": clamp(*dy), "modifiers": self.modifiers }),
                    )?;
                }
                PlannedEvent::KeyDown { key } => self.key(&mut b, key, true)?,
                PlannedEvent::KeyUp { key } => self.key(&mut b, key, false)?,
                PlannedEvent::Unicode { text } => {
                    // Line breaks and tabs as their keys, the rest as inserted text.
                    let mut run = String::new();
                    for ch in text.replace("\r\n", "\n").chars() {
                        if matches!(ch, '\n' | '\r' | '\t') {
                            if !run.is_empty() {
                                b.input("Input.insertText", json!({ "text": std::mem::take(&mut run) }))?;
                            }
                            let name = if ch == '\t' { "tab" } else { "return" };
                            self.key(&mut b, name, true)?;
                            self.key(&mut b, name, false)?;
                        } else {
                            run.push(ch);
                        }
                    }
                    if !run.is_empty() {
                        b.input("Input.insertText", json!({ "text": run }))?;
                    }
                }
                PlannedEvent::Sleep { ms } => std::thread::sleep(Duration::from_millis(*ms)),
            }
        }
        Ok("desk-events")
    }

    fn held(&self) -> Vec<String> {
        let mut out = self.keys.clone();
        out.extend(self.held_buttons.iter().map(|b| format!("mouse_{}", button_name(*b).0)));
        out
    }

    fn pointer(&self) -> Option<Point> {
        Some(Point {
            x: self.at.0,
            y: self.at.1,
        })
    }

    fn release_all(&mut self) -> Result<Vec<String>, String> {
        let released = self.held();
        let shared = self.b.clone();
        let mut b = shared.borrow_mut();
        for button in std::mem::take(&mut self.held_buttons) {
            let (name, bit) = button_name(button);
            self.buttons &= !bit;
            mouse(&mut b, "mouseReleased", self.at, name, self.buttons, 1, self.modifiers).ok();
        }
        for key in self.keys.clone().into_iter().rev() {
            self.key(&mut b, &key, false).ok();
        }
        self.keys.clear();
        self.modifiers = 0;
        Ok(released)
    }

    fn open(&mut self, target: &OpenTarget, _front: bool) -> Result<&'static str, String> {
        match target {
            OpenTarget::Link { url } => {
                self.b.borrow_mut().navigate(url)?;
                Ok("desk-navigate")
            }
            _ => Err("open_unavailable: a desk opens links only".into()),
        }
    }
}

struct DeskProbe {
    b: Shared,
    owner: TargetBinding,
}

impl ProcessProbe for DeskProbe {
    fn start_time(&self, pid: u32) -> Option<u64> {
        (pid == self.owner.pid && self.b.borrow().alive()).then_some(self.owner.start_time)
    }
    fn frontmost(&self) -> Option<TargetBinding> {
        Some(self.owner)
    }
}

/// The backends of a desk and the browser they are bound to.
pub fn backends(endpoint: &str) -> Result<(Backends, TargetBinding), String> {
    let mut browser = Browser::connect(endpoint)?;
    let owner = TargetBinding {
        pid: browser.pid(),
        // The connection is the instance: when it closes, the binding is gone.
        start_time: 1,
    };
    let b: Shared = Rc::new(RefCell::new(browser));
    Ok((
        Backends {
            capture: Box::new(DeskCapture { b: b.clone(), owner }),
            ax: Box::new(DeskAx {
                b: b.clone(),
                text: None,
            }),
            input: Box::new(DeskInput {
                b: b.clone(),
                at: (VIEW[0] as f64 / 2.0, VIEW[1] as f64 / 2.0),
                buttons: 0,
                modifiers: 0,
                keys: Vec::new(),
                held_buttons: Vec::new(),
                run: None,
            }),
            probe: Box::new(DeskProbe { b, owner }),
        },
        owner,
    ))
}

/// Standard base64, as the browser sends a picture.
pub fn base64_decode(text: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(text.len() * 3 / 4);
    let (mut acc, mut bits) = (0u32, 0u8);
    for c in text.bytes() {
        let v = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            b'=' | b'\n' | b'\r' => continue,
            _ => return Err("the desk's browser sent a picture that could not be read".into()),
        };
        acc = (acc << 6) | v as u32;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((acc >> bits) as u8);
            acc &= (1 << bits) - 1;
        }
    }
    Ok(out)
}

/// Width and height of a JPEG, from its frame header.
pub fn jpeg_size(jpeg: &[u8]) -> Option<(u32, u32)> {
    if jpeg.len() < 4 || jpeg[0] != 0xFF || jpeg[1] != 0xD8 {
        return None;
    }
    let mut i = 2;
    while i + 9 < jpeg.len() {
        if jpeg[i] != 0xFF {
            i += 1;
            continue;
        }
        let marker = jpeg[i + 1];
        if marker == 0xFF {
            i += 1;
            continue;
        }
        // Start-of-frame markers, but not DHT (C4), JPG (C8) or DAC (CC).
        if (0xC0..=0xCF).contains(&marker) && !matches!(marker, 0xC4 | 0xC8 | 0xCC) {
            let h = u32::from(jpeg[i + 5]) << 8 | u32::from(jpeg[i + 6]);
            let w = u32::from(jpeg[i + 7]) << 8 | u32::from(jpeg[i + 8]);
            return (w > 0 && h > 0).then_some((w, h));
        }
        if matches!(marker, 0xD0..=0xD9 | 0x01) {
            i += 2;
            continue;
        }
        let len = usize::from(jpeg[i + 2]) << 8 | usize::from(jpeg[i + 3]);
        i += 2 + len.max(2);
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    const OWNER: TargetBinding = TargetBinding { pid: 7, start_time: 1 };

    #[test]
    fn a_desk_is_a_browser_on_this_computer_only() {
        assert_eq!(
            check_endpoint("ws://127.0.0.1:9222/devtools/browser/0a1b-2c3d").unwrap(),
            SocketAddr::from(([127, 0, 0, 1], 9222))
        );
        for bad in [
            "ws://localhost:9222/devtools/browser/a",
            "ws://10.0.0.5:9222/devtools/browser/a",
            "wss://127.0.0.1:9222/devtools/browser/a",
            "ws://127.0.0.1:9222/devtools/page/a",
            "ws://127.0.0.1:0/devtools/browser/a",
            "ws://127.0.0.1:9222/devtools/browser/",
            "ws://127.0.0.1:9222/devtools/browser/a/../b",
            "ws://127.0.0.1:9222@evil.example/devtools/browser/a",
            "ws://127.0.0.1:99999/devtools/browser/a",
            "",
        ] {
            assert!(check_endpoint(bad).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn a_page_read_becomes_nodes_with_dialogs_on_top_and_passwords_marked() {
        let read = r#"{"nodes":[
            {"r":"button","t":"Search","e":true,"i":"go","x":100,"y":50,"w":80,"h":30,"d":-1},
            {"r":"field","t":"","l":"Name","p":"Your name","v":"Ada","e":true,"x":10,"y":10,"w":200,"h":24,"d":-1},
            {"r":"field","s":true,"x":10,"y":40,"w":200,"h":24,"d":-1},
            {"r":"button","t":"OK","e":true,"x":300,"y":300,"w":60,"h":30,"d":0}],
            "dialogs":[{"t":"Delete report?","x":"Delete report? This cannot be undone. OK"}]}"#;
        let nodes = nodes_from(read, OWNER, [0.0, 0.0, 1280.0, 800.0], [640, 400]).unwrap();
        assert!(
            nodes[0].dialog && nodes[0].layer.as_deref() == Some("dialog"),
            "the dialog comes first"
        );
        assert_eq!(nodes[0].title.as_deref(), Some("Delete report?"));
        assert_eq!(nodes[0].children.last().unwrap().title.as_deref(), Some("OK"));
        let search = nodes.iter().find(|n| n.title.as_deref() == Some("Search")).unwrap();
        assert_eq!(search.rect, [50, 25, 40, 15], "page pixels scale to frame pixels");
        assert_eq!(search.id.as_deref(), Some("go"));
        let name = nodes.iter().find(|n| n.label.as_deref() == Some("Name")).unwrap();
        assert_eq!(
            (name.placeholder.as_deref(), name.value.as_deref()),
            (Some("Your name"), Some("Ada"))
        );
        let secret = nodes.iter().find(|n| n.secure).unwrap();
        assert_eq!(
            (secret.title.as_ref(), secret.value.as_ref()),
            (None, None),
            "a password field carries nothing but its place"
        );
        assert!(nodes.iter().all(|n| n.owner == Some(OWNER)));
        let (table, _) = freefall_client_core::privacy::element_table(&nodes, OWNER, [640, 400]);
        assert!(table.iter().all(|e| e.title.as_deref() != Some("")), "no empty names");
        assert_eq!(
            table.iter().filter(|e| e.role == "field").count(),
            1,
            "the password field is never listed"
        );
        let ok = table.iter().find(|e| e.title.as_deref() == Some("OK")).unwrap();
        assert!(
            ok.dialog.as_deref().unwrap().contains("cannot be undone"),
            "the gate reads OK under its question"
        );
        assert!(nodes_from("not json", OWNER, [0.0, 0.0, 1.0, 1.0], [1, 1]).is_err());
    }

    #[test]
    fn a_page_read_gives_its_text_beside_its_controls() {
        let read = r#"{"nodes":[{"r":"link","t":"Lisbon","e":true,"x":10,"y":10,"w":50,"h":20,"d":-1}],
            "dialogs":[],"text":"  Portugal\nCapital | Lisbon\nCurrency | Euro (EUR)\n"}"#;
        assert_eq!(
            page_text_from(read).as_deref(),
            Some("Portugal\nCapital | Lisbon\nCurrency | Euro (EUR)")
        );
        assert_eq!(
            nodes_from(read, OWNER, [0.0, 0.0, 1280.0, 800.0], VIEW).unwrap().len(),
            1
        );
        for none in [
            r#"{"nodes":[],"dialogs":[]}"#,
            r#"{"nodes":[],"dialogs":[],"text":" \n "}"#,
            "not json",
        ] {
            assert_eq!(page_text_from(none), None, "{none}");
        }
    }

    #[test]
    fn key_names_mean_the_same_keys_as_in_drive() {
        let enter = key_def("return").unwrap();
        assert_eq!(
            (enter.key.as_str(), enter.vk, enter.text.as_deref()),
            ("Enter", 13, Some("\r"))
        );
        assert_eq!(key_def("ctrl").unwrap().modifier, 2);
        assert_eq!(key_def("shift").unwrap().modifier, 8);
        assert_eq!(key_def("alt").unwrap().modifier, 1);
        assert_eq!(key_def("cmd").unwrap().modifier, 4);
        let a = key_def("A").unwrap();
        assert_eq!(
            (a.key.as_str(), a.code.as_str(), a.vk, a.text.as_deref()),
            ("a", "KeyA", 65, Some("a"))
        );
        assert_eq!(key_def("7").unwrap().code, "Digit7");
        assert_eq!(key_def("f5").unwrap().key, "F5");
        assert_eq!(key_def("pagedown").unwrap().vk, 34);
        let slash = key_def("/").unwrap();
        assert_eq!(
            (slash.text.as_deref(), slash.code.as_str(), slash.vk),
            (Some("/"), "Slash", 191)
        );
        assert_eq!(
            key_def("!").unwrap().code,
            "",
            "a symbol that is no key of its own has no code"
        );
        // With Shift a desk types what a US keyboard types.
        let pairs = [
            ("2", "@"),
            ("0", ")"),
            ("9", "("),
            ("/", "?"),
            ("'", "\""),
            ("\\", "|"),
            ("a", "A"),
            ("é", "É"),
            ("!", "!"),
        ];
        for (plain, with_shift) in pairs {
            assert_eq!(shifted(plain), with_shift, "{plain}");
        }
        assert!(key_def("delete").is_err(), "the ambiguous key is refused as everywhere");
        assert!(key_def("volumeup").is_err());
        assert!(key_def("nosuchkey").is_err());
    }

    #[test]
    fn pictures_decode_and_give_their_size() {
        assert_eq!(base64_decode("aGVsbG8gZGVzaw==").unwrap(), b"hello desk");
        assert_eq!(base64_decode("aGk=").unwrap(), b"hi");
        assert!(base64_decode("a*b").is_err());
        // SOI, an APP0 segment, then SOF0 for 1280 x 800.
        let mut jpeg = vec![0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x04, 0x00, 0x00];
        jpeg.extend([
            0xFF, 0xC0, 0x00, 0x11, 0x08, 0x03, 0x20, 0x05, 0x00, 0x03, 0x01, 0x22, 0x00,
        ]);
        assert_eq!(jpeg_size(&jpeg), Some((1280, 800)));
        assert_eq!(jpeg_size(b"not a jpeg"), None);
        assert_eq!(jpeg_size(&[0xFF, 0xD8, 0xFF, 0xD9]), None);
    }
}
