//! End to end on a real Windows desktop (the windows-latest runner): the real
//! backends against the Win32 fixture app and the real brain with a scripted
//! fake model. Private mode, background mode: the client reads the fixture's
//! UI Automation tree, the scripted planner types into the Name field and
//! presses the button by element number, and the fixture reports the press.
//! Also: a full-screen frame, and the hooks seeing Esc twice.
//!
//! These inject input and capture the screen, so they only run when
//! FREEFALL_WINDOWS_E2E=1 (CI sets it); elsewhere they return at once. With
//! it set, the Private-mode test needs FREEFALL_PYTHON pointing at a Python
//! with the brain installed, and fails without it rather than skipping.
#![cfg(windows)]

use std::cell::RefCell;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::rc::Rc;
use std::sync::mpsc::{Receiver, channel};
use std::time::{Duration, Instant};

use freefall_client_core::backend::{Accessibility, AxAction, Capture, Focus, Frame};
use freefall_client_core::privacy::{self, AxNode, CapturePlan, CaptureScope, TargetBinding, WindowInfo};
use freefall_client_core::protocol::{AxElement, BrainEvent, DisplayInfo, Mode};
use freefall_client_core::safety::{Decision, InputArbiter};
use freefall_client_core::transport::{Incoming, MemTransport, Transport, WsTransport, mem_pair};
use freefall_client_core::{Client, ClientConfig};
use freefall_windows::{CLIENT_NAME, win};

const SECRET: &str = "fixture-secret-7f3a";

fn enabled() -> bool {
    if std::env::var("FREEFALL_WINDOWS_E2E").as_deref() != Ok("1") {
        eprintln!("skipped: set FREEFALL_WINDOWS_E2E=1 on a Windows desktop you can give to the test");
        return false;
    }
    true
}

fn repo() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..")
}

struct Proc(Child);

impl Drop for Proc {
    fn drop(&mut self) {
        drop(self.0.stdin.take());
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn lines(child: &mut Child) -> Receiver<String> {
    let (tx, rx) = channel();
    let out = child.stdout.take().unwrap();
    std::thread::spawn(move || {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            if tx.send(line).is_err() {
                break;
            }
        }
    });
    rx
}

/// The real brain with the scripted fake model, reading its replies from `script`.
/// Only called once `enabled()`: with FREEFALL_WINDOWS_E2E=1 a missing
/// FREEFALL_PYTHON fails the test, so a CI step without it cannot pass by
/// skipping.
fn brain(script: &PathBuf) -> (Proc, String) {
    let python = std::env::var("FREEFALL_PYTHON")
        .expect("FREEFALL_WINDOWS_E2E=1 needs FREEFALL_PYTHON: a Python with the brain installed");
    let root = repo();
    let data = root.join(".scratch").join("fake-brain-windows");
    std::fs::create_dir_all(&data).unwrap();
    let mut child = Command::new(python)
        .arg(root.join("clients").join("scripts").join("fake_brain.py"))
        .args(["--provider", "fake:scripted", "--data-dir"])
        .arg(&data)
        .current_dir(&root)
        .env("FREEFALL_FAKE_SCRIPT_FILE", script)
        .env_remove("OPENAI_API_KEY")
        .env_remove("ANTHROPIC_API_KEY")
        .env_remove("GEMINI_API_KEY")
        .env_remove("OPENROUTER_API_KEY")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .expect("start the fake brain");
    let rx = lines(&mut child);
    let line = rx
        .recv_timeout(Duration::from_secs(30))
        .expect("fake brain printed no port");
    let port = line
        .trim()
        .strip_prefix("PORT ")
        .unwrap_or_else(|| panic!("fake brain said {line:?}"))
        .to_string();
    (Proc(child), format!("ws://127.0.0.1:{port}/v1/session"))
}

struct Fixture {
    _proc: Proc,
    pid: u32,
    out: Receiver<String>,
}

fn fixture() -> Fixture {
    let mut child = Command::new(env!("CARGO_BIN_EXE_freefall-fixture"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("start the fixture");
    let out = lines(&mut child);
    let ready = out.recv_timeout(Duration::from_secs(10)).expect("fixture not ready");
    let pid = ready
        .strip_prefix("ready pid=")
        .and_then(|p| p.parse().ok())
        .unwrap_or_else(|| panic!("{ready:?}"));
    Fixture {
        _proc: Proc(child),
        pid,
        out,
    }
}

/// Records every tree the real backend returns.
struct RecordingAx {
    inner: Box<dyn Accessibility>,
    trees: Rc<RefCell<Vec<Vec<AxNode>>>>,
    reads: Rc<RefCell<Vec<TargetBinding>>>,
}

impl Accessibility for RecordingAx {
    fn tree(&mut self, target: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String> {
        self.reads.borrow_mut().push(target);
        let t = self.inner.tree(target, region, frame)?;
        self.trees.borrow_mut().push(t.clone());
        Ok(t)
    }
    fn act(&mut self, target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String> {
        self.inner.act(target, element, action)
    }
    // The trait's defaults report no focus and no password field: a wrapper
    // that left them out hid the real backend's answers from the session.
    fn focus(&mut self, target: TargetBinding) -> Option<Focus> {
        self.inner.focus(target)
    }
    fn secure_fields(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        self.inner.secure_fields(target)
    }
    fn secure_fields_fresh(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        self.inner.secure_fields_fresh(target)
    }
    fn private_site(&mut self, target: Option<TargetBinding>, region: [f64; 4]) -> Option<String> {
        self.inner.private_site(target, region)
    }
    fn private_front(&mut self) -> Option<String> {
        self.inner.private_front()
    }
}

/// Owner, width and height of one captured frame.
type FrameRecord = (Option<TargetBinding>, u32, u32);

/// Records the owner and size of every frame.
struct RecordingCapture {
    inner: Box<dyn Capture>,
    frames: Rc<RefCell<Vec<FrameRecord>>>,
}

impl Capture for RecordingCapture {
    fn refresh(&mut self) {
        self.inner.refresh()
    }
    fn displays(&self) -> Vec<DisplayInfo> {
        self.inner.displays()
    }
    fn display_bounds(&self, display: u32) -> Option<[f64; 4]> {
        self.inner.display_bounds(display)
    }
    fn windows(&self) -> Vec<WindowInfo> {
        self.inner.windows()
    }
    fn grab(&mut self, display: u32, plan: &CapturePlan) -> Result<Frame, String> {
        let f = self.inner.grab(display, plan)?;
        assert_eq!(&f.jpeg[..2], &[0xFF, 0xD8], "a JPEG");
        self.frames.borrow_mut().push((f.owner, f.width, f.height));
        Ok(f)
    }
}

fn values(nodes: &[AxNode], out: &mut Vec<String>) {
    for n in nodes {
        out.extend(n.value.clone());
        out.extend(n.title.clone());
        out.extend(n.label.clone());
        values(&n.children, out);
    }
}

#[test]
fn private_background_session_types_and_presses_through_ui_automation() {
    if !enabled() {
        return;
    }
    let script = repo().join(".scratch").join("windows-e2e-script.txt");
    std::fs::create_dir_all(script.parent().unwrap()).unwrap();
    std::fs::write(&script, "done \"nothing yet\"\n").unwrap();
    let (_brain, url) = brain(&script);
    win::init().unwrap();
    let fx = fixture();

    let deadline = Instant::now() + Duration::from_secs(10);
    let target = loop {
        match win::find_target("freefall-fixture") {
            Ok(t) => break t,
            Err(e) if Instant::now() > deadline => panic!("{e}"),
            Err(_) => std::thread::sleep(Duration::from_millis(100)),
        }
    };
    assert_eq!(target.pid, fx.pid);
    // The same instance by pid: two instances of one app, or an executable
    // the name does not match.
    assert_eq!(win::find_target(&format!("pid:{}", fx.pid)).unwrap(), target);

    // A Background session: focus-stealing UIA actions are refused (#747);
    // typing (SetValue) and pressing (Invoke) still run.
    let mut b = win::backends(Some(target), true).unwrap();
    let trees = Rc::new(RefCell::new(Vec::new()));
    let reads = Rc::new(RefCell::new(Vec::new()));
    let frames = Rc::new(RefCell::new(Vec::new()));
    b.ax = Box::new(RecordingAx {
        inner: b.ax,
        trees: trees.clone(),
        reads: reads.clone(),
    });
    b.capture = Box::new(RecordingCapture {
        inner: b.capture,
        frames: frames.clone(),
    });

    let mut cfg = ClientConfig::new(CLIENT_NAME);
    cfg.mode = Mode::Background;
    cfg.scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "freefall-fixture".into(),
    };
    assert_eq!(cfg.platform.as_deref(), Some("windows"));
    let t = WsTransport::connect(&url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(cfg, t, b);
    c.start(Duration::from_secs(10)).unwrap();
    assert!(c.capture_once().unwrap(), "first Private-mode frame: {:?}", c.log);

    // Number the elements exactly as the client did, then script the planner.
    let (owner, w, h) = *frames.borrow().last().unwrap();
    assert_eq!(owner, Some(target), "Private-mode frames come from the target only");
    let tree = trees.borrow().last().unwrap().clone();
    let (table, _) = privacy::element_table(&tree, target, [w, h]);
    let field = table
        .iter()
        .find(|e| e.role == "field")
        .unwrap_or_else(|| panic!("no field in {table:?}"));
    let button = table
        .iter()
        .find(|e| e.title.as_deref() == Some("Press me"))
        .unwrap_or_else(|| panic!("no button in {table:?}"));
    assert_eq!(
        table.iter().filter(|e| e.role == "field").count(),
        1,
        "the password field is never listed: {table:?}"
    );
    std::fs::write(
        &script,
        format!(
            "type #{} \"hello from freefall\"\npress #{}\ndone \"typed and pressed\"\n",
            field.n.unwrap(),
            button.n.unwrap()
        ),
    )
    .unwrap();

    c.send_text("fill in the name and press the button").unwrap();
    let deadline = Instant::now() + Duration::from_secs(40);
    let mut last = Instant::now();
    loop {
        assert!(
            Instant::now() < deadline,
            "task did not finish: {:?} {:?}",
            c.results,
            c.log
        );
        if let Some(BrainEvent::TaskUpdated(t)) = c.pump(Duration::from_millis(100)).unwrap()
            && t.state == "done"
        {
            break;
        }
        if last.elapsed() > Duration::from_millis(500) {
            c.capture_once().unwrap();
            last = Instant::now();
        }
    }
    let via: Vec<String> = c
        .results
        .iter()
        .map(|r| r.observed.as_ref().map(|o| o["via"].to_string()).unwrap_or_default())
        .collect();
    assert!(c.results.iter().all(|r| r.ok), "{:?}", c.results);
    // The Name field is a classic Edit: in Background mode its text goes in
    // as messages to the field's own window (ax-insert), not SetValue.
    assert!(via.iter().any(|v| v.contains("ax-insert")), "{via:?}");
    assert!(via.iter().any(|v| v.contains("ax-press")), "{via:?}");
    let pressed = fx
        .out
        .recv_timeout(Duration::from_secs(5))
        .expect("the fixture saw no press");
    assert_eq!(pressed, "pressed name=hello from freefall");

    // Privacy: the secret never left the client, nothing else was read.
    let mut seen = Vec::new();
    for t in trees.borrow().iter() {
        values(t, &mut seen);
    }
    assert!(
        !seen.iter().any(|v| v.contains(SECRET)),
        "the password field was read: {seen:?}"
    );
    assert!(reads.borrow().iter().all(|r| *r == target));
    assert!(frames.borrow().iter().all(|(o, _, _)| *o == Some(target)));
}

/// `client.state` `ax_focus` end to end: with the fixture's Name field
/// focused, a Private Background session reports that focus, so a raw
/// `type "hello world"` (a Space reaches whatever has focus) runs without a
/// confirmation and arrives in the field. Before the client reported focus,
/// the gate asked ("the focused element is unknown") and the task waited.
#[test]
fn background_typing_with_a_space_runs_once_the_focused_field_is_reported() {
    if !enabled() {
        return;
    }
    let script = repo().join(".scratch").join("windows-e2e-focus-script.txt");
    std::fs::create_dir_all(script.parent().unwrap()).unwrap();
    std::fs::write(&script, "done \"nothing yet\"\n").unwrap();
    let (_brain, url) = brain(&script);
    win::init().unwrap();
    let fx = fixture();
    let target = TargetBinding {
        pid: fx.pid,
        start_time: win::probe::start_time(fx.pid).expect("fixture start time"),
    };
    // Put the focus in the Name field as drive mode would (SetFocus), and
    // wait until UI Automation reports it there.
    {
        let mut d = win::backends(Some(target), false).unwrap();
        let bounds = d.capture.display_bounds(1).unwrap();
        let frame = [bounds[2] as u32, bounds[3] as u32];
        let deadline = Instant::now() + Duration::from_secs(10);
        let field = loop {
            let tree = d.ax.tree(target, bounds, frame).unwrap();
            let (table, _) = privacy::element_table(&tree, target, frame);
            if let Some(f) = table.into_iter().find(|e| e.role == "field") {
                break f;
            }
            assert!(Instant::now() < deadline, "the fixture's text field never showed");
            std::thread::sleep(Duration::from_millis(100));
        };
        d.ax.act(target, &field, &AxAction::Focus).unwrap();
        while !d.ax.focus(target).is_some_and(|f| f.role == "field") {
            assert!(Instant::now() < deadline, "focus never reached the field");
            std::thread::sleep(Duration::from_millis(100));
        }
    }

    let mut b = win::backends(Some(target), true).unwrap();
    let trees = Rc::new(RefCell::new(Vec::new()));
    let frames = Rc::new(RefCell::new(Vec::new()));
    b.ax = Box::new(RecordingAx {
        inner: b.ax,
        trees: trees.clone(),
        reads: Rc::new(RefCell::new(Vec::new())),
    });
    b.capture = Box::new(RecordingCapture {
        inner: b.capture,
        frames: frames.clone(),
    });
    let mut cfg = ClientConfig::new(CLIENT_NAME);
    cfg.mode = Mode::Background;
    cfg.scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "freefall-fixture".into(),
    };
    let t = WsTransport::connect(&url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(cfg, t, b);
    c.start(Duration::from_secs(10)).unwrap();
    assert!(c.capture_once().unwrap(), "first Private-mode frame: {:?}", c.log);
    let (_, w, h) = *frames.borrow().last().unwrap();
    let tree = trees.borrow().last().unwrap().clone();
    let (table, _) = privacy::element_table(&tree, target, [w, h]);
    let button = table
        .iter()
        .find(|e| e.title.as_deref() == Some("Press me"))
        .unwrap_or_else(|| panic!("no button in {table:?}"));
    // Idle pumps send client.state with the focused field before the planner runs.
    let until = Instant::now() + Duration::from_millis(1500);
    while Instant::now() < until {
        c.pump(Duration::from_millis(100)).unwrap();
    }
    std::fs::write(
        &script,
        format!("type \"hello world\"\npress #{}\ndone \"typed\"\n", button.n.unwrap()),
    )
    .unwrap();
    c.send_text("type hello world in the name field and press the button")
        .unwrap();
    let deadline = Instant::now() + Duration::from_secs(40);
    // Frames keep coming while the task runs, as they do from the real
    // runner: the brain plans its next turn on a screen newer than its steps.
    let mut last = Instant::now();
    loop {
        assert!(
            Instant::now() < deadline,
            "the task did not finish without asking: {:?} {:?}",
            c.results,
            c.log
        );
        if let Some(BrainEvent::TaskUpdated(t)) = c.pump(Duration::from_millis(100)).unwrap()
            && t.state == "done"
        {
            break;
        }
        if last.elapsed() > Duration::from_millis(500) {
            c.capture_once().unwrap();
            last = Instant::now();
        }
    }
    assert!(c.results.iter().all(|r| r.ok), "{:?}", c.results);
    let pressed = fx
        .out
        .recv_timeout(Duration::from_secs(5))
        .expect("the fixture saw no press");
    assert_eq!(pressed, "pressed name=hello world");
}

#[test]
fn an_open_modal_dialog_is_listed_first_and_marked() {
    use windows::Win32::UI::WindowsAndMessaging::{
        CreateWindowExW, MB_YESNO, MessageBoxW, WINDOW_EX_STYLE, WS_BORDER, WS_CHILD, WS_POPUP, WS_VISIBLE,
    };
    use windows::core::w;
    if !enabled() {
        return;
    }
    win::init().unwrap();
    // A window of this process with a "Yes" button, and a modal message box
    // it owns over it, whose own button is "Yes" too: on a UI thread of
    // their own, which MessageBoxW keeps pumping while the box is open.
    std::thread::spawn(|| {
        // SAFETY: plain Win32 windows of this thread; MessageBoxW runs their message loop.
        unsafe {
            let window = CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("STATIC"),
                w!("Freefall modal e2e"),
                WS_POPUP | WS_BORDER | WS_VISIBLE,
                140,
                140,
                640,
                420,
                None,
                None,
                None,
                None,
            )
            .expect("window");
            CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("BUTTON"),
                w!("Yes"),
                WS_CHILD | WS_VISIBLE,
                20,
                20,
                120,
                32,
                Some(window),
                None,
                None,
                None,
            )
            .expect("button");
            MessageBoxW(Some(window), w!("Save changes?"), w!("Freefall modal e2e"), MB_YESNO);
        }
    });
    let pid = std::process::id();
    let target = TargetBinding {
        pid,
        start_time: win::probe::start_time(pid).unwrap(),
    };
    let mut b = win::backends(Some(target), true).unwrap();
    let scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "e2e_windows".into(),
    };
    // Read as the client does each frame, until the box is up.
    let deadline = Instant::now() + Duration::from_secs(15);
    let (table, roots) = loop {
        let bounds = b.capture.display_bounds(1).unwrap();
        if let Ok(plan) = privacy::plan_capture(&scope, bounds, &b.capture.windows()) {
            let frame = [plan.region[2].round() as u32, plan.region[3].round() as u32];
            let tree = b.ax.tree(target, plan.region, frame).unwrap();
            let (table, _) = privacy::element_table(&tree, target, frame);
            let both = table.iter().filter(|e| e.title.as_deref() == Some("Yes")).count() >= 2;
            if both || Instant::now() > deadline {
                break (table, tree.len());
            }
        }
        assert!(Instant::now() < deadline, "no window of this process to read");
        std::thread::sleep(Duration::from_millis(200));
    };
    let rows: Vec<_> = table
        .iter()
        .map(|e| (e.role.as_str(), e.title.as_deref(), e.enabled, e.layer.as_deref()))
        .collect();
    // Evidence for the log: how many top-level windows UI Automation gave,
    // and what each row says (is the covered button reported enabled?).
    eprintln!("modal e2e: {roots} top-level windows read; table {rows:?}");
    let first_plain = table.iter().position(|e| e.layer.is_none()).unwrap_or(table.len());
    assert!(first_plain > 0, "nothing marked as in the open dialog: {rows:?}");
    assert!(
        table[..first_plain]
            .iter()
            .all(|e| e.layer.as_deref() == Some("dialog")),
        "{rows:?}"
    );
    let yes = |e: &&AxElement| e.role == "button" && e.title.as_deref() == Some("Yes");
    assert!(
        table[..first_plain].iter().any(|e| yes(&e)),
        "the box's own Yes: {rows:?}"
    );
    assert!(
        table[first_plain..].iter().any(|e| yes(&e)),
        "the covered Yes behind it is still listed, after it: {rows:?}"
    );
}

#[test]
fn an_open_popup_menu_is_listed_first_and_marked() {
    use windows::Win32::UI::WindowsAndMessaging::{
        AppendMenuW, CreateMenu, CreatePopupMenu, CreateWindowExW, MF_POPUP, MF_STRING, SetForegroundWindow, SetMenu,
        TPM_RETURNCMD, TrackPopupMenu, WINDOW_EX_STYLE, WS_CHILD, WS_OVERLAPPEDWINDOW, WS_VISIBLE,
    };
    use windows::core::w;
    if !enabled() {
        return;
    }
    win::init().unwrap();
    // A window of this process with a "Copy" button and a menu bar (its
    // "Edit" menu closed), and a context menu with "Copy" and "Paste" open
    // over it: on a UI thread of their own, which TrackPopupMenu keeps
    // pumping while the menu is open.
    std::thread::spawn(|| {
        // SAFETY: plain Win32 windows and menus of this thread; TrackPopupMenu runs their message loop.
        unsafe {
            let window = CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("STATIC"),
                w!("Freefall menu e2e"),
                WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                140,
                140,
                640,
                420,
                None,
                None,
                None,
                None,
            )
            .expect("window");
            CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("BUTTON"),
                w!("Copy"),
                WS_CHILD | WS_VISIBLE,
                20,
                20,
                120,
                32,
                Some(window),
                None,
                None,
                None,
            )
            .expect("button");
            let edit = CreatePopupMenu().expect("edit menu");
            AppendMenuW(edit, MF_STRING, 1, w!("Copy")).expect("edit item");
            let bar = CreateMenu().expect("menu bar");
            AppendMenuW(bar, MF_POPUP, edit.0 as usize, w!("Edit")).expect("bar item");
            SetMenu(window, Some(bar)).expect("menu bar set");
            let context = CreatePopupMenu().expect("context menu");
            AppendMenuW(context, MF_STRING, 2, w!("Copy")).expect("context item");
            AppendMenuW(context, MF_STRING, 3, w!("Paste")).expect("context item");
            let _ = SetForegroundWindow(window);
            let _ = TrackPopupMenu(context, TPM_RETURNCMD, 400, 300, None, window, None);
        }
    });
    let pid = std::process::id();
    let target = TargetBinding {
        pid,
        start_time: win::probe::start_time(pid).unwrap(),
    };
    let mut b = win::backends(Some(target), true).unwrap();
    let scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "e2e_windows".into(),
    };
    // Read as the client does each frame, until the menu is up.
    let deadline = Instant::now() + Duration::from_secs(15);
    let (table, roots) = loop {
        let bounds = b.capture.display_bounds(1).unwrap();
        if let Ok(plan) = privacy::plan_capture(&scope, bounds, &b.capture.windows()) {
            let frame = [plan.region[2].round() as u32, plan.region[3].round() as u32];
            let tree = b.ax.tree(target, plan.region, frame).unwrap();
            let (table, _) = privacy::element_table(&tree, target, frame);
            let open = table.iter().any(|e| e.title.as_deref() == Some("Paste"));
            if open || Instant::now() > deadline {
                break (table, tree.len());
            }
        }
        assert!(Instant::now() < deadline, "no window of this process to read");
        std::thread::sleep(Duration::from_millis(200));
    };
    let rows: Vec<_> = table
        .iter()
        .map(|e| (e.role.as_str(), e.title.as_deref(), e.layer.as_deref()))
        .collect();
    eprintln!("menu e2e: {roots} top-level windows read; table {rows:?}");
    let first_plain = table.iter().position(|e| e.layer.is_none()).unwrap_or(table.len());
    let open = &rows[..first_plain];
    assert!(
        open.iter().all(|(_, _, l)| *l == Some("menu")),
        "only the open menu is marked: {rows:?}"
    );
    for name in ["Copy", "Paste"] {
        assert!(
            open.contains(&("menuitem", Some(name), Some("menu"))),
            "the open menu's {name}, first: {rows:?}"
        );
    }
    let behind = &rows[first_plain..];
    assert!(
        behind.contains(&("button", Some("Copy"), None)),
        "the covered Copy is still listed, after it: {rows:?}"
    );
    assert!(
        behind.contains(&("menuitem", Some("Edit"), None)),
        "the menu bar is not an open menu: {rows:?}"
    );
}

#[test]
fn full_screen_capture_sends_the_primary_display() {
    if !enabled() {
        return;
    }
    // Each step is logged first, so a crash in native code names its call.
    eprintln!("capture e2e: backends");
    win::init().unwrap();
    let mut b = win::backends(None, false).unwrap();
    let bounds = b.capture.display_bounds(1).unwrap();
    eprintln!("capture e2e: display 1 is {bounds:?}, grabbing");
    let plan = privacy::plan_capture(&CaptureScope::FullScreen { display: 1 }, bounds, &[]).unwrap();
    let f = b.capture.grab(1, &plan).unwrap();
    eprintln!("capture e2e: frame {}x{}", f.width, f.height);
    assert_eq!(&f.jpeg[..2], &[0xFF, 0xD8]);
    assert_eq!(f.owner, None);
    assert!(f.width as f64 <= bounds[2] && f.width <= 1920 && f.height > 0);
}

/// `client.state` `ax_focus` on a real desktop: the focused element of the
/// fixture is reported by role and name, and nothing is reported for an app
/// that does not have the focus.
#[test]
fn the_focused_element_of_the_target_is_reported_and_no_other_apps() {
    if !enabled() {
        return;
    }
    win::init().unwrap();
    let fx = fixture();
    let target = TargetBinding {
        pid: fx.pid,
        start_time: win::probe::start_time(fx.pid).expect("fixture start time"),
    };
    let mut b = win::backends(Some(target), false).unwrap();
    let bounds = b.capture.display_bounds(1).unwrap();
    let frame = [bounds[2] as u32, bounds[3] as u32];
    // Focus the fixture's text field through UI Automation, then read it back.
    let deadline = Instant::now() + Duration::from_secs(10);
    let field = loop {
        let tree = b.ax.tree(target, bounds, frame).unwrap();
        let (table, _) = privacy::element_table(&tree, target, frame);
        if let Some(f) = table.into_iter().find(|e| e.role == "field") {
            break f;
        }
        assert!(Instant::now() < deadline, "the fixture's text field never showed");
        std::thread::sleep(Duration::from_millis(100));
    };
    b.ax.act(target, &field, &AxAction::Focus).unwrap();
    let focus = loop {
        if let Some(f) = b.ax.focus(target).filter(|f| f.role == "field") {
            break f;
        }
        assert!(
            Instant::now() < deadline,
            "focus never reached the field: {:?}",
            b.ax.focus(target)
        );
        std::thread::sleep(Duration::from_millis(100));
    };
    eprintln!("focus e2e: {focus:?}");
    assert_eq!(Some(focus.title.clone()), field.title.or(field.label));
    assert_eq!(focus.context, "");
    assert!(!focus.title.contains(SECRET) && !focus.context.contains(SECRET));
    // The pointer and the app in front, as `client.state` sends them.
    assert!(b.input.pointer().is_some());
    assert_eq!(b.probe.frontmost(), Some(target));
    // This test process has no focus: nothing is read for it.
    let me = std::process::id();
    let this = TargetBinding {
        pid: me,
        start_time: win::probe::start_time(me).unwrap(),
    };
    assert_eq!(b.ax.focus(this), None);
}

#[test]
fn the_hooks_see_the_users_escape_twice_and_ignore_the_agents() {
    if !enabled() {
        return;
    }
    use windows::Win32::UI::Input::KeyboardAndMouse::{
        INPUT, INPUT_0, INPUT_KEYBOARD, KEYBD_EVENT_FLAGS, KEYBDINPUT, KEYEVENTF_KEYUP, SendInput, VK_ESCAPE,
    };
    let monitor = win::monitor::Monitor::start().unwrap();
    let esc = |extra: usize| {
        let key = |flags| INPUT {
            r#type: INPUT_KEYBOARD,
            Anonymous: INPUT_0 {
                ki: KEYBDINPUT {
                    wVk: VK_ESCAPE,
                    wScan: 0,
                    dwFlags: flags,
                    time: 0,
                    dwExtraInfo: extra,
                },
            },
        };
        let inputs = [key(KEYBD_EVENT_FLAGS(0)), key(KEYEVENTF_KEYUP)];
        // SAFETY: two initialized keyboard records.
        unsafe { SendInput(&inputs, size_of::<INPUT>() as i32) };
        std::thread::sleep(Duration::from_millis(50));
    };
    // The agent's own Esc (tagged) twice: ignored.
    esc(freefall_windows::keys::EXTRA_INFO);
    esc(freefall_windows::keys::EXTRA_INFO);
    std::thread::sleep(Duration::from_millis(200));
    let mut a = InputArbiter::new();
    let decisions: Vec<Decision> = monitor.drain().into_iter().map(|e| a.observe(e, true)).collect();
    assert!(!decisions.is_empty(), "the hooks saw nothing");
    assert!(decisions.iter().all(|d| *d == Decision::Ignore), "{decisions:?}");
    // The same keys untagged (as if the user pressed them): Esc twice stops everything.
    esc(0);
    esc(0);
    std::thread::sleep(Duration::from_millis(200));
    let decisions: Vec<Decision> = monitor.drain().into_iter().map(|e| a.observe(e, true)).collect();
    assert!(decisions.contains(&Decision::KillAll), "{decisions:?}");
}

/// The fixture's top-level window and its button's center, in physical
/// pixels.
fn fixture_button() -> (windows::Win32::Foundation::HWND, (i32, i32)) {
    use windows::Win32::Foundation::RECT;
    use windows::Win32::UI::WindowsAndMessaging::{FindWindowW, GetDlgItem, GetWindowRect};
    use windows::core::w;
    // SAFETY: plain lookups of the fixture's windows; the rect is an out value.
    unsafe {
        let top = FindWindowW(w!("FreefallFixture"), None).expect("the fixture window");
        let button = GetDlgItem(Some(top), 3).expect("the fixture's button");
        let mut r = RECT::default();
        GetWindowRect(button, &mut r).unwrap();
        (top, ((r.left + r.right) / 2, (r.top + r.bottom) / 2))
    }
}

/// Bring the fixture to the front and check that `at` is on one of its
/// windows, so the real pointer reaches it there.
fn fixture_in_front(fx: &Fixture, top: windows::Win32::Foundation::HWND, at: (i32, i32)) {
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::WindowsAndMessaging::{
        GA_ROOT, GetAncestor, GetWindowThreadProcessId, SetForegroundWindow, WindowFromPoint,
    };
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        // SAFETY: plain window queries and a foreground request.
        let pid = unsafe {
            let _ = SetForegroundWindow(top);
            let under = GetAncestor(WindowFromPoint(POINT { x: at.0, y: at.1 }), GA_ROOT);
            let mut pid = 0u32;
            GetWindowThreadProcessId(under, Some(&mut pid));
            pid
        };
        if pid == fx.pid {
            return;
        }
        assert!(
            Instant::now() < deadline,
            "another window (pid {pid}) covers the fixture at {at:?}; the real pointer cannot reach it"
        );
        std::thread::sleep(Duration::from_millis(100));
    }
}

fn cursor() -> (i32, i32) {
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::WindowsAndMessaging::GetCursorPos;
    let mut p = POINT::default();
    // SAFETY: a valid out pointer.
    unsafe { GetCursorPos(&mut p) }.unwrap();
    (p.x, p.y)
}

/// Whether a virtual key or mouse button is down now.
fn key_down(vk: u16) -> bool {
    use windows::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState;
    // SAFETY: reads key state only.
    (unsafe { GetAsyncKeyState(i32::from(vk)) }) < 0
}

/// Drive mode, as in the original: the agent moves the real pointer and
/// clicks the fixture's button; the button reports the press.
#[test]
fn drive_clicks_the_fixture_button_with_the_real_pointer() {
    if !enabled() {
        return;
    }
    use freefall_client_core::lines::Button;
    use freefall_client_core::plan::PlannedEvent;
    win::init().unwrap();
    let fx = fixture();
    let target = target_of(&fx);
    let (top, at) = fixture_button();
    fixture_in_front(&fx, top, at);
    let mut b = win::backends(Some(target), false).unwrap();
    let (x, y) = (at.0 as f64, at.1 as f64);
    let click = [
        PlannedEvent::MouseMove { x, y },
        PlannedEvent::MouseDown { button: Button::Left },
        PlannedEvent::MouseUp { button: Button::Left },
    ];
    assert_eq!(
        b.input.post(&click, Mode::Drive, Some(target)),
        Ok("hid-events"),
        "Drive posts a click on the bound app with the real pointer"
    );
    let pressed = fx
        .out
        .recv_timeout(Duration::from_secs(5))
        .expect("the fixture's button saw no click from the real pointer");
    assert_eq!(pressed, "pressed name=", "the button was pressed, not something else");
    let now = cursor();
    assert!(
        (now.0 - at.0).abs() <= 1 && (now.1 - at.1).abs() <= 1,
        "the real pointer stayed on the button: it is at {now:?}, the button at {at:?}"
    );
    assert!(b.input.held().is_empty(), "nothing is left held after a click");
}

/// The whole desktop (`--desktop`), with the fixture in front: the table
/// pushed with the first frame lists the fixture's "Press me" button, its
/// centre inside the fixture's window on the frame the brain has. The
/// fixture as this app's own window (`--ui-pid`), or on the exclusion list,
/// gives no element of it.
#[test]
fn the_whole_desktop_lists_the_window_in_front() {
    if !enabled() {
        return;
    }
    use windows::Win32::Foundation::RECT;
    use windows::Win32::UI::WindowsAndMessaging::GetWindowRect;
    win::init().unwrap();
    let fx = fixture();
    let _ = target_of(&fx);
    let (top, at) = fixture_button();
    fixture_in_front(&fx, top, at);
    let mut r = RECT::default();
    // SAFETY: the fixture's window; the rect is an out value.
    unsafe { GetWindowRect(top, &mut r) }.unwrap();
    // One frame on the whole desktop: the frame's metadata and the table.
    use freefall_client_core::protocol::brain::{self as wire, ClientEvent};
    let first = |backends| {
        let (client_end, mut brain) = mem_pair();
        brain
            .send_text(
                r#"{"type":"session.created","id":"evt_b","session":"s_1","ts":1.0,"data":{"session":"s_1","brain":"freefall/0.2"}}"#
                    .into(),
            )
            .unwrap();
        let mut cfg = ClientConfig::new(CLIENT_NAME);
        cfg.mode = Mode::Drive;
        cfg.drive_consent = true;
        cfg.follow_front = true;
        let mut c = Client::new(cfg, client_end, backends);
        c.start(Duration::from_secs(5)).unwrap();
        assert!(c.capture_once().unwrap(), "the first whole-desktop frame: {:?}", c.log);
        let (mut meta, mut table) = (None, None);
        while let Ok(Some(event)) = brain.recv(Duration::from_millis(200)) {
            let Incoming::Text(t) = event else { continue };
            match wire::Incoming::parse(&t).unwrap().event {
                ClientEvent::SessionCreate(s) => {
                    assert!(s.capabilities.unwrap_or_default().iter().any(|c| c == "ax.elements"))
                }
                ClientEvent::FrameMeta(m) => meta = Some(m),
                ClientEvent::AxElements(t) => table = Some(t),
                _ => {}
            }
        }
        (
            meta.expect("frame metadata"),
            table.expect("an element table"),
            c.log.clone(),
        )
    };
    let pressable = |table: &wire::AxElements| -> Vec<wire::AxElement> {
        let all = table.elements.clone().unwrap_or_default();
        all.into_iter()
            .filter(|e| e.title.as_deref() == Some("Press me"))
            .collect()
    };
    let (meta, table, log) = first(win::backends(None, false).unwrap());
    let found = pressable(&table);
    assert_eq!(found.len(), 1, "the fixture's button, once: {table:?} {log:?}");
    let e = &found[0];
    assert_eq!(e.role, "button");
    // Frame pixels back to the screen: the region the frame shows, at its size.
    let region = meta.region.expect("whole-desktop frames say where they are");
    let (w, h) = (meta.width.unwrap() as f64, meta.height.unwrap() as f64);
    let cx = e.x as f64 + e.w as f64 / 2.0;
    let cy = e.y as f64 + e.h as f64 / 2.0;
    let (sx, sy) = (region[0] + cx * region[2] / w, region[1] + cy * region[3] / h);
    assert!(
        sx >= r.left as f64 && sx < r.right as f64 && sy >= r.top as f64 && sy < r.bottom as f64,
        "the centre ({sx}, {sy}) is inside the fixture's window {:?}",
        (r.left, r.top, r.right, r.bottom)
    );
    let slack = 3.0 * region[2] / w;
    assert!(
        (sx - at.0 as f64).abs() <= slack && (sy - at.1 as f64).abs() <= slack,
        "the centre ({sx}, {sy}) is the button's {at:?}"
    );
    // This app's own window, and an excluded app: nothing of the fixture.
    let (_, own, log) = first(win::backends_for(None, false, &[], false, fx.pid, &[]).unwrap());
    assert!(
        pressable(&own).is_empty(),
        "the app's own window is never read: {own:?} {log:?}"
    );
    let excluded = ["freefall-fixture".to_string()];
    let (_, hidden, log) = first(win::backends_for(None, false, &excluded, false, 0, &[]).unwrap());
    assert!(
        pressable(&hidden).is_empty(),
        "an excluded app is never read: {hidden:?} {log:?}"
    );
}

/// Websites that are never shared (`--exclude-site`), with a real Edge
/// window on a page this test serves. While the listed one is open no frame
/// goes out, for the whole desktop and for Edge alone; another site, or a
/// listed one in a tab behind, lets them flow.
#[test]
fn nothing_goes_out_while_a_browser_shows_a_website_that_is_never_shared() {
    if !enabled() {
        return;
    }
    use std::io::Write;
    win::init().unwrap();
    let edge = ["ProgramFiles(x86)", "ProgramFiles"]
        .iter()
        .filter_map(|root| std::env::var(root).ok())
        .map(|dir| PathBuf::from(dir).join(r"Microsoft\Edge\Application\msedge.exe"))
        .find(|p| p.exists())
        .expect("Edge");
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    std::thread::spawn(move || {
        for mut stream in listener.incoming().flatten() {
            std::thread::spawn(move || {
                let _ = BufReader::new(stream.try_clone().unwrap()).read_line(&mut String::new());
                let body = "<!doctype html><title>Balance</title><h1>1,234.56</h1><input autofocus aria-label=Account>";
                let _ = write!(stream, "HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}", body.len());
            });
        }
    });
    let profile = std::env::temp_dir().join(format!("jm-sites-test-{}", std::process::id()));
    let open = |url: String| {
        let mut cmd = Command::new(&edge);
        cmd.arg(format!("--user-data-dir={}", profile.display()));
        cmd.args(["--no-first-run", "--no-default-browser-check", "--disable-sync", "--do-not-de-elevate", "--disable-features=msImplicitSignin,msEdgeWelcomePage", "--window-position=60,60", "--window-size=900,600"]);
        Proc(cmd.arg(url).stdout(Stdio::null()).stderr(Stdio::null()).spawn().unwrap())
    };
    let first = open(format!("http://127.0.0.1:{port}/"));
    let browser = TargetBinding {
        pid: first.0.id(),
        start_time: win::probe::start_time(first.0.id()).unwrap(),
    };
    let list = |names: &[&str]| names.iter().map(|n| n.to_string()).collect::<Vec<_>>();
    let mut screen = win::backends(None, false).unwrap().capture;
    screen.refresh();
    let region = screen.display_bounds(1).unwrap();
    // What one reader of a list says, once it says `want` or 60 seconds went by.
    let says = |target: Option<TargetBinding>, names: &[&str], want: &dyn Fn(Option<&str>) -> bool| {
        let mut ax = win::backends_for(target, false, &[], false, 0, &list(names)).unwrap().ax;
        let until = Instant::now() + Duration::from_secs(60);
        loop {
            let at = Instant::now();
            let said = ax.private_site(target, region);
            if want(said.as_deref()) || Instant::now() > until {
                eprintln!("{names:?} of {target:?}: {said:?} in {:?}", at.elapsed());
                return said;
            }
            std::thread::sleep(Duration::from_millis(200));
        }
    };
    let listed = |said: Option<&str>| said.is_some_and(|w| w.contains("127.0.0.1 is on your list"));
    let free = |said: Option<&str>| said.is_none();
    for target in [None, Some(browser)] {
        let said = says(target, &["127.0.0.1"], &listed);
        assert!(listed(said.as_deref()), "{said:?}");
        let said = says(target, &["bank.example"], &free);
        assert_eq!(said, None);
    }
    // A whole session: the same page is held with the list and goes out without.
    for (names, sent) in [(&["127.0.0.1"][..], false), (&[][..], true)] {
        let (client_end, mut brain) = mem_pair();
        brain
            .send_text(
                r#"{"type":"session.created","id":"evt_b","session":"s_1","ts":1.0,"data":{"session":"s_1","brain":"freefall/0.2"}}"#
                    .into(),
            )
            .unwrap();
        let mut cfg = ClientConfig::new(CLIENT_NAME);
        cfg.mode = Mode::Guide;
        cfg.platform = Some("windows".into());
        let backends = win::backends_for(None, false, &[], false, 0, &list(names)).unwrap();
        let mut c = Client::new(cfg, client_end, backends);
        c.start(Duration::from_secs(5)).unwrap();
        // A new browser can hold a picture for a moment for other reasons.
        let until = Instant::now() + Duration::from_secs(if sent { 20 } else { 0 });
        let mut out = c.capture_once().unwrap();
        while !out && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(200));
            out = c.capture_once().unwrap();
        }
        assert_eq!(out, sent, "{:?}", c.log);
        assert_eq!(c.frames_held().is_some(), !sent, "{:?}", c.log);
        let mut pictures = 0;
        while let Ok(Some(event)) = brain.recv(Duration::from_millis(200)) {
            match event {
                Incoming::Binary(_) => pictures += 1,
                Incoming::Text(t) => assert!(sent || !t.contains("Balance"), "{t}"),
                _ => {}
            }
        }
        assert_eq!(pictures > 0, sent);
    }
    // Another tab in front of it.
    let second = open(format!("http://localhost:{port}/"));
    let said = says(None, &["127.0.0.1"], &free);
    assert_eq!(said, None, "a tab behind is not shown");
    let said = says(None, &["localhost"], &|s| s.is_some_and(|w| w.contains("localhost is on")));
    assert!(said.is_some_and(|w| w.contains("localhost is on")));
    // The address bar's suggestions are a window of their own, with no page.
    // They belong to the browser's window, so nothing is held for them.
    use freefall_client_core::plan::PlannedEvent;
    let mut input = win::backends(None, false).unwrap().input;
    let typed = [
        PlannedEvent::KeyDown { key: "ctrl".into() },
        PlannedEvent::KeyDown { key: "l".into() },
        PlannedEvent::KeyUp { key: "l".into() },
        PlannedEvent::KeyUp { key: "ctrl".into() },
        PlannedEvent::Unicode { text: "loc".into() },
    ];
    input.post(&typed, Mode::Drive, None).unwrap();
    std::thread::sleep(Duration::from_secs(2));
    for w in win::probe::raw_windows().iter().filter(|w| w.on_screen() && w.class.starts_with("Chrome_WidgetWin_")) {
        eprintln!("a window of a browser: {} {:?} tool {}", w.class, w.bounds, w.tool);
    }
    let said = says(None, &["bank.example"], &free);
    assert_eq!(said, None, "held with the suggestions open");
    drop((second, first));
    std::thread::sleep(Duration::from_secs(1));
    let _ = std::fs::remove_dir_all(&profile);
}

/// A session in Drive mode over the full screen, with real backends and
/// the real hooks, talking to an in-memory brain. Returns the client and
/// the brain's end.
fn drive_client(monitor: win::monitor::Monitor) -> (Client<MemTransport>, MemTransport) {
    let (client_end, mut brain) = mem_pair();
    brain
        .send_text(
            r#"{"type":"session.created","id":"evt_b","session":"s_1","ts":1.0,"data":{"session":"s_1","brain":"freefall/0.2"}}"#
                .into(),
        )
        .unwrap();
    let mut cfg = ClientConfig::new(CLIENT_NAME);
    cfg.mode = Mode::Drive;
    cfg.drive_consent = true;
    let b = win::backends(None, false).unwrap();
    let mut c = Client::new(cfg, client_end, b);
    c.start(Duration::from_secs(5)).unwrap();
    assert!(c.capture_once().unwrap(), "the first full-screen frame: {:?}", c.log);
    c.set_user_monitor(Box::new(move || monitor.drain()));
    (c, brain)
}

/// Run one Drive line from the brain and check that it ran.
fn drive_line(c: &mut Client<MemTransport>, brain: &mut MemTransport, id: &str, line: &str) {
    brain
        .send_text(format!(
            r#"{{"type":"computer.commands","id":"evt_{id}","session":"s_1","ts":1.0,"data":{{"cmds":[{{"cmd_id":"{id}","line":"{line}","frame_seq":1,"mode":"drive"}}]}}}}"#
        ))
        .unwrap();
    c.pump(Duration::from_secs(2)).unwrap();
    let result = c
        .results
        .iter()
        .find(|r| r.cmd_id == id)
        .unwrap_or_else(|| panic!("no result for {line:?}: {:?}", c.log));
    assert!(result.ok, "{line:?} did not run in Drive: {result:?}");
}

/// Every text event the client sent to the brain so far.
fn sent(brain: &mut MemTransport) -> Vec<String> {
    let mut out = Vec::new();
    while let Ok(Some(Incoming::Text(t))) = brain.recv(Duration::from_millis(50)) {
        out.push(t);
    }
    out
}

/// One press of `vk` (down and up) with no agent tag: the person's own.
fn press_as_person(vk: u16) {
    use windows::Win32::UI::Input::KeyboardAndMouse::{
        INPUT, INPUT_0, INPUT_KEYBOARD, KEYBD_EVENT_FLAGS, KEYBDINPUT, KEYEVENTF_KEYUP, SendInput, VIRTUAL_KEY,
    };
    let key = |flags| INPUT {
        r#type: INPUT_KEYBOARD,
        Anonymous: INPUT_0 {
            ki: KEYBDINPUT {
                wVk: VIRTUAL_KEY(vk),
                wScan: 0,
                dwFlags: flags,
                time: 0,
                dwExtraInfo: 0,
            },
        },
    };
    let inputs = [key(KEYBD_EVENT_FLAGS(0)), key(KEYEVENTF_KEYUP)];
    // SAFETY: two initialized keyboard records.
    unsafe { SendInput(&inputs, size_of::<INPUT>() as i32) };
    std::thread::sleep(Duration::from_millis(50));
}

/// One mouse event (`flags`) at the pointer with no agent tag: the person's own.
fn mouse_as_person(flags: windows::Win32::UI::Input::KeyboardAndMouse::MOUSE_EVENT_FLAGS, dx: i32) {
    use windows::Win32::UI::Input::KeyboardAndMouse::{INPUT, INPUT_0, INPUT_MOUSE, MOUSEINPUT, SendInput};
    let input = [INPUT {
        r#type: INPUT_MOUSE,
        Anonymous: INPUT_0 {
            mi: MOUSEINPUT {
                dx,
                dy: 0,
                mouseData: 0,
                dwFlags: flags,
                time: 0,
                dwExtraInfo: 0,
            },
        },
    }];
    // SAFETY: one initialized mouse record.
    unsafe { SendInput(&input, size_of::<INPUT>() as i32) };
    std::thread::sleep(Duration::from_millis(50));
}

/// The texts of the `computer.input.nack` events the client sent.
fn nacks(brain: &mut MemTransport) -> Vec<String> {
    sent(brain)
        .into_iter()
        .filter(|t| t.contains("computer.input.nack"))
        .collect()
}

/// The person's Esc twice ends a Drive session and lets go of a Shift the
/// agent held down across lines.
#[test]
fn a_held_shift_is_released_when_the_person_presses_esc_twice() {
    if !enabled() {
        return;
    }
    use windows::Win32::UI::Input::KeyboardAndMouse::VK_ESCAPE;
    win::init().unwrap();
    let monitor = win::monitor::Monitor::start().unwrap();
    let (mut c, mut brain) = drive_client(monitor);
    drive_line(&mut c, &mut brain, "c1", "hold shift");
    assert!(key_down(0x10), "the agent's Shift is down after `hold shift`");
    sent(&mut brain);

    press_as_person(VK_ESCAPE.0);
    press_as_person(VK_ESCAPE.0);
    std::thread::sleep(Duration::from_millis(200));
    let d = c.poll_user().unwrap();
    assert_eq!(d, Decision::KillAll, "Esc twice stops the session: {:?}", c.log);
    assert!(c.stopped(), "the session is stopped after Esc twice");
    assert!(!key_down(0x10), "Shift is up again after Esc twice");
    let nacks = nacks(&mut brain);
    assert!(
        nacks.iter().any(|t| t.contains(r#""released":["shift"]"#)),
        "the brain heard that Shift was let go of: {nacks:?}"
    );
}

/// The person's own mouse in Drive takes over: the agent's held mouse
/// button goes up, and the session goes on.
#[test]
fn a_held_mouse_button_is_released_when_the_person_takes_over() {
    if !enabled() {
        return;
    }
    use windows::Win32::UI::Input::KeyboardAndMouse::MOUSEEVENTF_MOVE;
    use windows::Win32::UI::WindowsAndMessaging::SetCursorPos;
    win::init().unwrap();
    let fx = fixture();
    let _ = target_of(&fx);
    let (top, _) = fixture_button();
    let (x, y) = fixture_background_point();
    let at = (x as i32, y as i32);
    fixture_in_front(&fx, top, at);
    // SAFETY: moves the pointer onto the fixture's own background.
    unsafe { SetCursorPos(at.0, at.1) }.unwrap();
    let monitor = win::monitor::Monitor::start().unwrap();
    let (mut c, mut brain) = drive_client(monitor);
    drive_line(&mut c, &mut brain, "c1", "hold mouse left");
    assert_eq!(drain(&fx, 1), ["left-down"], "the agent's button went down on the fixture");
    assert!(key_down(0x01), "the left button is down after `hold mouse left`");
    sent(&mut brain);

    // The person moves the mouse a little, three times in a row.
    for _ in 0..3 {
        mouse_as_person(MOUSEEVENTF_MOVE, 1);
    }
    std::thread::sleep(Duration::from_millis(200));
    let d = c.poll_user().unwrap();
    assert_eq!(d, Decision::Interrupt, "the person's mouse is a takeover in Drive: {:?}", c.log);
    assert!(!key_down(0x01), "the left button is up again after the takeover");
    assert_eq!(drain(&fx, 1), ["left-up"], "the fixture saw the button go up");
    assert!(!c.stopped(), "a takeover does not end the session");
    let nacks = nacks(&mut brain);
    assert!(
        nacks.iter().any(|t| t.contains("mouse_left")),
        "the brain heard that the button was let go of: {nacks:?}"
    );
}

/// A click on a window of the Jump Master app (`--ui-pid`, here the
/// fixture) is the person using the app, never a takeover. Esc twice there
/// still stops.
#[test]
fn a_click_on_the_ui_pid_window_is_not_a_takeover() {
    if !enabled() {
        return;
    }
    use windows::Win32::UI::Input::KeyboardAndMouse::{MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP, VK_ESCAPE};
    use windows::Win32::UI::WindowsAndMessaging::SetCursorPos;
    win::init().unwrap();
    let fx = fixture();
    let _ = target_of(&fx);
    let (top, _) = fixture_button();
    let (x, y) = fixture_background_point();
    let at = (x as i32, y as i32);
    fixture_in_front(&fx, top, at);
    // SAFETY: moves the pointer onto the fixture's own background.
    unsafe { SetCursorPos(at.0, at.1) }.unwrap();
    let monitor = win::monitor::Monitor::with_ui(0, fx.pid).unwrap();
    let (mut c, mut brain) = drive_client(monitor);
    drive_line(&mut c, &mut brain, "c1", "hold shift");
    sent(&mut brain);

    mouse_as_person(MOUSEEVENTF_LEFTDOWN, 0);
    mouse_as_person(MOUSEEVENTF_LEFTUP, 0);
    assert_eq!(drain(&fx, 2), ["left-down", "left-up"], "the click reached the app's window");
    std::thread::sleep(Duration::from_millis(200));
    let d = c.poll_user().unwrap();
    assert_eq!(d, Decision::Ignore, "a click on the app's own window is no takeover: {:?}", c.log);
    assert!(key_down(0x10), "the agent's Shift is still held after the click");
    assert!(nacks(&mut brain).is_empty(), "nothing was interrupted by the click");

    // Esc twice with the app in front still stops.
    press_as_person(VK_ESCAPE.0);
    press_as_person(VK_ESCAPE.0);
    std::thread::sleep(Duration::from_millis(200));
    assert_eq!(c.poll_user().unwrap(), Decision::KillAll, "Esc twice on the app's window stops");
    assert!(!key_down(0x10), "Shift is up again after Esc twice");
}

/// The bound instance of fixture `fx` (its pid), once its window is up.
fn target_of(fx: &Fixture) -> TargetBinding {
    let deadline = Instant::now() + Duration::from_secs(10);
    loop {
        if let Ok(t) = win::find_target("freefall-fixture")
            && t.pid == fx.pid
        {
            return t;
        }
        assert!(Instant::now() < deadline, "fixture pid={} not found", fx.pid);
        std::thread::sleep(Duration::from_millis(100));
    }
}

/// The fixture's list box (its only one running), its center in physical
/// pixels.
fn fixture_list() -> (windows::Win32::Foundation::HWND, (f64, f64)) {
    use windows::Win32::Foundation::RECT;
    use windows::Win32::UI::WindowsAndMessaging::{FindWindowW, GetDlgItem, GetWindowRect};
    use windows::core::w;
    // SAFETY: plain lookups of another process's windows; the rect is an out value.
    unsafe {
        let top = FindWindowW(w!("FreefallFixture"), None).expect("the fixture window");
        let list = GetDlgItem(Some(top), 4).expect("the fixture's list");
        let mut r = RECT::default();
        GetWindowRect(list, &mut r).unwrap();
        (list, (((r.left + r.right) / 2) as f64, ((r.top + r.bottom) / 2) as f64))
    }
}

fn top_row(list: windows::Win32::Foundation::HWND) -> isize {
    use windows::Win32::UI::WindowsAndMessaging::{LB_GETTOPINDEX, SendMessageW};
    // SAFETY: a message with no pointers to a list box.
    unsafe { SendMessageW(list, LB_GETTOPINDEX, None, None) }.0
}

/// Text lines one wheel notch scrolls (3 unless the runner changed it).
fn lines_per_notch() -> isize {
    use windows::Win32::UI::WindowsAndMessaging::{
        SPI_GETWHEELSCROLLLINES, SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS, SystemParametersInfoW,
    };
    let mut n = 3u32;
    // SAFETY: a u32 out value, as SPI_GETWHEELSCROLLLINES documents.
    unsafe {
        let _ = SystemParametersInfoW(
            SPI_GETWHEELSCROLLLINES,
            0,
            Some(&mut n as *mut u32 as *mut _),
            SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS(0),
        );
    }
    n as isize
}

/// `scroll X Y 0 DY` through the real line parser and planner, with a
/// one-pixel frame over the list's center: DY is screenshot pixels, DY > 0
/// is down.
fn scroll_events(at: (f64, f64), dy: i64) -> Vec<freefall_client_core::plan::PlannedEvent> {
    use freefall_client_core::lines::parse;
    use freefall_client_core::plan::{Mapping, plan};
    let map = Mapping {
        region: [at.0.floor(), at.1.floor(), 1.0, 1.0],
        frame: [1, 1],
    };
    plan(&parse(&format!("scroll 0 0 0 {dy}")).unwrap(), &map).unwrap()
}

/// Scroll distances are screenshot pixels with DY > 0 down (the brain's
/// grammar): 120 px is one wheel notch, so the list moves down by one
/// notch of rows in Background (posted WM_MOUSEWHEEL). Before the fix this
/// scrolled up, 120 notches, and anything over 273 px was refused. Drive
/// mode uses the same units with the real wheel.
#[test]
fn scroll_moves_the_fixture_list_by_the_pixels_asked() {
    if !enabled() {
        return;
    }
    win::init().unwrap();
    let fx = fixture();
    let target = target_of(&fx);
    let mut b = win::backends(Some(target), true).unwrap();
    let (list, center) = fixture_list();
    let notch = lines_per_notch();
    assert!(notch > 0, "wheel scrolling is set to pages on this desktop");
    let settle = |want: isize| {
        let deadline = Instant::now() + Duration::from_secs(3);
        while top_row(list) != want && Instant::now() < deadline {
            std::thread::sleep(Duration::from_millis(50));
        }
        top_row(list)
    };
    assert_eq!(top_row(list), 0);

    // Background: down one notch, then down two more (240 px), then up all three.
    let post = |b: &mut freefall_client_core::backend::Backends, dy: i64, mode: Mode| {
        b.input.post(&scroll_events(center, dy), mode, Some(target)).unwrap()
    };
    assert_eq!(post(&mut b, 120, Mode::Background), "pid-events");
    assert_eq!(settle(notch), notch, "120 px down is one notch down");
    post(&mut b, 240, Mode::Background);
    assert_eq!(settle(3 * notch), 3 * notch);
    post(&mut b, -360, Mode::Background);
    assert_eq!(settle(0), 0, "back to the top");
    // A page-sized scroll (over 273 px) is no longer refused.
    post(&mut b, 600, Mode::Background);
    assert_eq!(settle(5 * notch), 5 * notch);
    post(&mut b, -600, Mode::Background);
    assert_eq!(settle(0), 0);

    // Drive: the real wheel over the list, one notch down and back.
    let (top, _) = fixture_button();
    fixture_in_front(&fx, top, (center.0 as i32, center.1 as i32));
    assert_eq!(post(&mut b, 120, Mode::Drive), "hid-events");
    assert_eq!(settle(notch), notch, "Drive: 120 px down is one notch down with the real wheel");
    post(&mut b, -120, Mode::Drive);
    assert_eq!(settle(0), 0, "Drive: back to the top");
}

/// PostMessage never makes a double click by itself: a Background `double`
/// must post WM_LBUTTONDBLCLK as its second down to a window whose class
/// takes double clicks (the fixture's, CS_DBLCLKS).
#[test]
fn background_double_click_reaches_the_window_as_a_double_click() {
    if !enabled() {
        return;
    }
    use freefall_client_core::lines::Button;
    use freefall_client_core::plan::PlannedEvent;

    win::init().unwrap();
    let fx = fixture();
    let target = target_of(&fx);
    let mut b = win::backends(Some(target), true).unwrap();
    let (x, y) = fixture_background_point();
    let double = [
        PlannedEvent::MouseMove { x, y },
        PlannedEvent::MouseDown { button: Button::Left },
        PlannedEvent::MouseUp { button: Button::Left },
        PlannedEvent::MouseDown { button: Button::Left },
        PlannedEvent::MouseUp { button: Button::Left },
    ];
    assert_eq!(
        b.input.post(&double, Mode::Background, Some(target)).unwrap(),
        "pid-events"
    );
    assert_eq!(drain(&fx, 4), ["left-down", "left-up", "double-click", "left-up"]);
    // Two separate clicks are two single clicks.
    let single = &double[..3];
    b.input.post(single, Mode::Background, Some(target)).unwrap();
    b.input.post(single, Mode::Background, Some(target)).unwrap();
    assert_eq!(
        drain(&fx, 4),
        ["left-down", "left-up", "left-down", "left-up"],
        "separate clicks are not a double click"
    );
}

/// `n` lines from the fixture, waiting up to five seconds for each.
fn drain(fx: &Fixture, n: usize) -> Vec<String> {
    (0..n)
        .map_while(|_| fx.out.recv_timeout(Duration::from_secs(5)).ok())
        .collect()
}

/// A point on the fixture's own background (right of the Name field), in
/// physical pixels.
fn fixture_background_point() -> (f64, f64) {
    use windows::Win32::Foundation::RECT;
    use windows::Win32::UI::WindowsAndMessaging::{FindWindowW, GetWindowRect};
    use windows::core::w;
    let mut r = RECT::default();
    // SAFETY: plain lookups of the fixture's window; the rect is an out value.
    unsafe {
        let top = FindWindowW(w!("FreefallFixture"), None).expect("the fixture window");
        GetWindowRect(top, &mut r).unwrap();
    }
    ((r.right - 12) as f64, (r.top + 20) as f64)
}

/// A button Background posted down and never posted up (a plan cut short)
/// is let go of by release_all, as Esc twice, takeover and `release all`
/// do: the up goes to the same window.
#[test]
fn background_holds_are_released_by_release_all() {
    if !enabled() {
        return;
    }
    use freefall_client_core::lines::Button;
    use freefall_client_core::plan::PlannedEvent;

    win::init().unwrap();
    let fx = fixture();
    let target = target_of(&fx);
    let mut b = win::backends(Some(target), true).unwrap();
    let (x, y) = fixture_background_point();
    let down = [
        PlannedEvent::MouseMove { x, y },
        PlannedEvent::MouseDown { button: Button::Left },
    ];
    assert_eq!(
        b.input.post(&down, Mode::Background, Some(target)).unwrap(),
        "pid-events"
    );
    assert_eq!(drain(&fx, 1), ["left-down"]);
    assert_eq!(b.input.held(), ["mouse"]);
    assert_eq!(b.input.release_all().unwrap(), ["mouse"]);
    assert!(b.input.held().is_empty());
    assert_eq!(drain(&fx, 1), ["left-up"], "the up went to the same window");
    assert!(b.input.release_all().unwrap().is_empty(), "released once");
}

#[test]
fn background_mouse_and_wheel_reach_occluded_target_window() {
    if !enabled() {
        return;
    }
    use freefall_client_core::lines::Button;
    use freefall_client_core::plan::PlannedEvent;
    use windows::Win32::Foundation::POINT;
    use windows::Win32::UI::WindowsAndMessaging::{GetWindowThreadProcessId, WindowFromPoint};

    win::init().unwrap();
    let target_fx = fixture();
    let deadline = Instant::now() + Duration::from_secs(10);
    let target = loop {
        if let Ok(t) = win::find_target("freefall-fixture")
            && t.pid == target_fx.pid
        {
            break t;
        }
        assert!(
            Instant::now() < deadline,
            "target fixture (pid={}) not found",
            target_fx.pid
        );
        std::thread::sleep(Duration::from_millis(100));
    };

    // Start a second fixture at the exact same position so it covers target_fx.
    let cover_fx = fixture();
    let mut b = win::backends(Some(target), true).unwrap();

    // Locate the target's "Press me" button in global physical pixels (DPI-independent).
    let bounds = b.capture.display_bounds(1).unwrap();
    let frame = [bounds[2].round() as u32, bounds[3].round() as u32];
    let tree = b.ax.tree(target, bounds, frame).unwrap();
    let (table, _) = privacy::element_table(&tree, target, frame);
    let button = table
        .iter()
        .find(|e| e.title.as_deref() == Some("Press me"))
        .unwrap_or_else(|| panic!("no button in {table:?}"));
    let bx = bounds[0] + button.x as f64 + button.w as f64 / 2.0;
    let by = bounds[1] + button.y as f64 + button.h as f64 / 2.0;

    // Wait until cover_fx is actually on top at the button's screen point.
    let occlude_deadline = Instant::now() + Duration::from_secs(5);
    loop {
        let mut top_pid = 0u32;
        // SAFETY: plain read-only hit test on screen coordinates.
        unsafe {
            let h = WindowFromPoint(POINT {
                x: bx.floor() as i32,
                y: by.floor() as i32,
            });
            GetWindowThreadProcessId(h, Some(&mut top_pid));
        }
        if top_pid == cover_fx.pid {
            break;
        }
        assert!(
            Instant::now() < occlude_deadline,
            "cover fixture (pid={}) did not cover target button at ({bx}, {by}); top pid={top_pid}",
            cover_fx.pid
        );
        std::thread::sleep(Duration::from_millis(50));
    }

    // Background click must reach target_fx behind cover_fx without clicking cover_fx.
    let click = [
        PlannedEvent::MouseMove { x: bx, y: by },
        PlannedEvent::MouseDown { button: Button::Left },
        PlannedEvent::MouseUp { button: Button::Left },
    ];
    assert_eq!(
        b.input.post(&click, Mode::Background, Some(target)).unwrap(),
        "pid-events"
    );
    let pressed = target_fx
        .out
        .recv_timeout(Duration::from_secs(5))
        .expect("occluded target fixture saw no press");
    assert_eq!(pressed, "pressed name=");
    assert!(
        cover_fx.out.recv_timeout(Duration::from_millis(200)).is_err(),
        "covering fixture must not receive the background click"
    );

    // Background wheel at the occluded point also routes to target_fx without reaching cover_fx.
    let wheel = [
        PlannedEvent::MouseMove { x: bx, y: by },
        PlannedEvent::Scroll { dx: 0, dy: -120 },
    ];
    assert_eq!(
        b.input.post(&wheel, Mode::Background, Some(target)).unwrap(),
        "pid-events"
    );
    let wheeled = target_fx
        .out
        .recv_timeout(Duration::from_secs(5))
        .expect("occluded target fixture saw no wheel");
    // 120 px up is one notch up: +120 (WHEEL_DELTA).
    assert_eq!(wheeled, "wheel delta=120");
    assert!(
        cover_fx.out.recv_timeout(Duration::from_millis(200)).is_err(),
        "covering fixture must not receive the background wheel"
    );

    // A point outside the target's window is still refused.
    let away = [
        PlannedEvent::MouseMove { x: 5.0, y: 5.0 },
        PlannedEvent::MouseDown { button: Button::Left },
        PlannedEvent::MouseUp { button: Button::Left },
    ];
    assert!(
        b.input
            .post(&away, Mode::Background, Some(target))
            .unwrap_err()
            .contains("off_target_window")
    );
}

/// A window of this test process, shown without taking the foreground, with
/// the text controls a Background typing test needs. Closed on drop.
struct OwnWindow {
    main: windows::Win32::Foundation::HWND,
    /// RICHEDIT50W, multi-line, writable.
    rich: windows::Win32::Foundation::HWND,
    /// EDIT, password and read-only.
    password: windows::Win32::Foundation::HWND,
    /// EDIT, read-only.
    read_only: windows::Win32::Foundation::HWND,
    /// EDIT, writable, hidden until a test shows it.
    extra: windows::Win32::Foundation::HWND,
    /// EDIT, multi-line, hidden until a test shows it.
    notes: windows::Win32::Foundation::HWND,
    /// COMBOBOX, a list to choose from ("Abbey", "Castle Street"), hidden until a test shows it.
    list: windows::Win32::Foundation::HWND,
    ui: Option<std::thread::JoinHandle<()>>,
}

/// How often a combo box told an `own_window` that another option was chosen.
static CHOICES: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);

impl Drop for OwnWindow {
    fn drop(&mut self) {
        use windows::Win32::Foundation::{LPARAM, WPARAM};
        use windows::Win32::UI::WindowsAndMessaging::{PostMessageW, WM_CLOSE};
        // SAFETY: closes our own test window.
        unsafe {
            let _ = PostMessageW(Some(self.main), WM_CLOSE, WPARAM(0), LPARAM(0));
        }
        if let Some(h) = self.ui.take() {
            let _ = h.join();
        }
    }
}

fn own_window() -> OwnWindow {
    use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, WPARAM};
    use windows::Win32::Graphics::Gdi::{COLOR_WINDOW, HBRUSH};
    use windows::Win32::System::LibraryLoader::{GetModuleHandleW, LoadLibraryW};
    use windows::Win32::UI::WindowsAndMessaging::{
        CB_ADDSTRING, CBN_SELCHANGE, CBS_DROPDOWNLIST, CreateWindowExW, DefWindowProcW, DestroyWindow,
        DispatchMessageW, ES_AUTOHSCROLL, ES_MULTILINE, ES_PASSWORD, ES_READONLY, GetMessageW, MSG, PostQuitMessage,
        RegisterClassW, SW_HIDE, SW_SHOWNOACTIVATE, SendMessageW, ShowWindow, TranslateMessage, WINDOW_EX_STYLE,
        WINDOW_STYLE, WM_CLOSE, WM_COMMAND, WM_DESTROY, WNDCLASSW, WS_BORDER, WS_CHILD, WS_EX_NOACTIVATE, WS_POPUP,
        WS_VISIBLE,
    };
    use windows::core::{PCWSTR, w};

    extern "system" fn wndproc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
        match msg {
            WM_COMMAND if lparam.0 != 0 && (wparam.0 >> 16) as u32 == CBN_SELCHANGE => {
                CHOICES.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                LRESULT(0)
            }
            WM_CLOSE => {
                // SAFETY: closes our own test window.
                unsafe {
                    let _ = DestroyWindow(hwnd);
                }
                LRESULT(0)
            }
            WM_DESTROY => {
                // SAFETY: stops this test UI thread's message loop.
                unsafe { PostQuitMessage(0) };
                LRESULT(0)
            }
            // SAFETY: default handling for all other messages.
            _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
        }
    }

    let (tx, rx) = channel();
    let ui = std::thread::spawn(move || {
        // SAFETY: a self-contained Win32 window on this thread with its message loop.
        unsafe {
            let _ = LoadLibraryW(w!("Msftedit.dll"));
            let inst = GetModuleHandleW(None).unwrap();
            let class = w!("FreefallBgTypeTest");
            let wc = WNDCLASSW {
                lpfnWndProc: Some(wndproc),
                hInstance: inst.into(),
                lpszClassName: class,
                hbrBackground: HBRUSH((COLOR_WINDOW.0 + 1) as isize as *mut _),
                ..Default::default()
            };
            RegisterClassW(&wc);
            let main = CreateWindowExW(
                WS_EX_NOACTIVATE,
                class,
                w!("Freefall Background Type Test"),
                WS_POPUP | WS_BORDER,
                160,
                160,
                420,
                300,
                None,
                None,
                Some(inst.into()),
                None,
            )
            .unwrap();
            let child = |cls: PCWSTR, init: PCWSTR, style: u32, y: i32| {
                CreateWindowExW(
                    WINDOW_EX_STYLE(0),
                    cls,
                    init,
                    WS_CHILD | WS_VISIBLE | WINDOW_STYLE(style),
                    12,
                    y,
                    380,
                    28,
                    Some(main),
                    None,
                    Some(inst.into()),
                    None,
                )
                .unwrap()
            };
            let rich = child(w!("RICHEDIT50W"), w!(""), WS_BORDER.0 | ES_MULTILINE as u32, 12);
            let password = child(
                w!("EDIT"),
                w!("secret-val"),
                WS_BORDER.0 | (ES_PASSWORD | ES_READONLY | ES_AUTOHSCROLL) as u32,
                52,
            );
            let read_only = child(
                w!("EDIT"),
                w!("fixed"),
                WS_BORDER.0 | (ES_READONLY | ES_AUTOHSCROLL) as u32,
                92,
            );
            let extra = child(w!("EDIT"), w!(""), WS_BORDER.0 | ES_AUTOHSCROLL as u32, 132);
            let _ = ShowWindow(extra, SW_HIDE);
            let list = child(w!("COMBOBOX"), w!(""), CBS_DROPDOWNLIST as u32, 172);
            for option in [w!("Abbey"), w!("Castle Street")] {
                SendMessageW(list, CB_ADDSTRING, None, Some(LPARAM(option.as_ptr() as isize)));
            }
            let _ = ShowWindow(list, SW_HIDE);
            let notes = child(w!("EDIT"), w!("a longer text"), WS_BORDER.0 | ES_MULTILINE as u32, 212);
            let _ = ShowWindow(notes, SW_HIDE);
            let _ = ShowWindow(main, SW_SHOWNOACTIVATE);
            tx.send([main, rich, password, read_only, extra, notes, list].map(|h| h.0 as isize))
                .unwrap();
            let mut msg = MSG::default();
            while freefall_windows::hooks::pumped(GetMessageW(&mut msg, None, 0, 0).0)
                == freefall_windows::hooks::Pumped::Message
            {
                let _ = TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
        }
    });
    let h = rx.recv_timeout(Duration::from_secs(5)).expect("the test window");
    let [main, rich, password, read_only, extra, notes, list] = h.map(|h| HWND(h as *mut _));
    OwnWindow {
        main,
        rich,
        password,
        read_only,
        extra,
        notes,
        list,
        ui: Some(ui),
    }
}

/// This test process as the bound target.
fn this_process() -> TargetBinding {
    let me = std::process::id();
    TargetBinding {
        pid: me,
        start_time: win::probe::start_time(me).unwrap(),
    }
}

fn text_of(h: windows::Win32::Foundation::HWND) -> String {
    use windows::Win32::UI::WindowsAndMessaging::GetWindowTextW;
    let mut buf = [0u16; 512];
    // SAFETY: a plain text read of our own control.
    let n = unsafe { GetWindowTextW(h, &mut buf) };
    String::from_utf16_lossy(&buf[..n.max(0) as usize])
}

/// The control's text once it equals `want` (posted messages arrive a moment
/// later), else what it holds after two seconds.
fn text_becomes(h: windows::Win32::Foundation::HWND, want: &str) -> String {
    let deadline = Instant::now() + Duration::from_secs(2);
    while text_of(h) != want && Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(25));
    }
    text_of(h)
}

fn foreground() -> isize {
    use windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow;
    // SAFETY: a plain read.
    unsafe { GetForegroundWindow() }.0 as isize
}

/// Background `type #N` into a classic edit control sends its characters to
/// the control's own window, which leaves the foreground where it was;
/// ValuePattern.SetValue would bring the app to the front. The text takes the
/// place of what a one-line box holds and goes after what a longer one does.
#[test]
fn background_type_into_an_edit_element_leaves_the_foreground_alone() {
    if !enabled() {
        return;
    }
    win::init().unwrap();
    let w = own_window();
    let before = foreground();
    assert_ne!(
        before, w.main.0 as isize,
        "the test window was shown without activation"
    );
    {
        use windows::Win32::UI::WindowsAndMessaging::{SW_SHOWNOACTIVATE, SetWindowTextW, ShowWindow};
        use windows::core::w;
        // SAFETY: our own controls.
        unsafe {
            let _ = ShowWindow(w.extra, SW_SHOWNOACTIVATE);
            let _ = ShowWindow(w.notes, SW_SHOWNOACTIVATE);
            SetWindowTextW(w.extra, w!("edit me")).unwrap();
        }
    }
    let target = this_process();
    let mut b = win::backends(Some(target), true).unwrap();
    let bounds = b.capture.display_bounds(1).unwrap();
    let frame = [bounds[2].round() as u32, bounds[3].round() as u32];
    let tree = b.ax.tree(target, bounds, frame).unwrap();
    let (table, _) = privacy::element_table(&tree, target, frame);
    for (holds, control, text, want) in [
        ("edit me", w.extra, "now", "now"),
        ("a longer text", w.notes, " now", "a longer text now"),
    ] {
        let field = table
            .iter()
            .find(|e| e.value.as_deref() == Some(holds))
            .unwrap_or_else(|| panic!("no field with {holds:?} in {table:?}"));
        let via =
            b.ax.act(
                target,
                field,
                &freefall_client_core::backend::AxAction::Insert(text.into()),
            )
            .unwrap();
        assert_eq!(via, "ax-insert", "messages to the control, not SetValue");
        assert_eq!(text_becomes(control, want), want);
    }
    let read_only = table.iter().find(|e| e.value.as_deref() == Some("fixed")).unwrap();
    let insert = freefall_client_core::backend::AxAction::Insert("x".into());
    let refused = b.ax.act(target, read_only, &insert).unwrap_err();
    assert!(refused.starts_with("takes_no_text: "), "{refused}");
    assert_eq!(foreground(), before, "typing by element did not take the foreground");
    assert_eq!(text_of(w.read_only), "fixed");
    let _ = (w.password, w.rich);
}

/// Background `type #N` on a list box chooses the option that reads so, tells
/// the app as a person's choice does, and leaves the list closed and the
/// foreground alone. An option that is not there is refused with those that are.
#[test]
fn background_type_on_a_list_box_chooses_an_option() {
    use freefall_client_core::backend::AxAction;
    use std::sync::atomic::Ordering::SeqCst;
    use windows::Win32::UI::WindowsAndMessaging::{CB_GETDROPPEDSTATE, SW_SHOWNOACTIVATE, SendMessageW, ShowWindow};
    if !enabled() {
        return;
    }
    win::init().unwrap();
    let w = own_window();
    let before = foreground();
    // SAFETY: our own control.
    unsafe {
        let _ = ShowWindow(w.list, SW_SHOWNOACTIVATE);
    }
    let target = this_process();
    let mut b = win::backends(Some(target), true).unwrap();
    let bounds = b.capture.display_bounds(1).unwrap();
    let frame = [bounds[2].round() as u32, bounds[3].round() as u32];
    let tree = b.ax.tree(target, bounds, frame).unwrap();
    let (table, _) = privacy::element_table(&tree, target, frame);
    let list = table
        .iter()
        .find(|e| e.role == "combobox")
        .unwrap_or_else(|| panic!("no list box in {table:?}"));
    let mut choose = |text: &str| {
        let done = b.ax.act(target, list, &AxAction::Insert(text.into()));
        assert_eq!(foreground(), before, "{text:?} did not take the foreground");
        done
    };
    let told = CHOICES.load(SeqCst);
    assert_eq!(choose("castle street"), Ok("ax-value"));
    assert_eq!(text_becomes(w.list, "Castle Street"), "Castle Street");
    assert_eq!(CHOICES.load(SeqCst), told + 1, "the app was told once");
    assert_eq!(
        choose("Castle"),
        Err(r#"no_option: the list has "Castle Street", "Abbey""#.into())
    );
    assert_eq!(text_of(w.list), "Castle Street");
    // SAFETY: a plain read of our own control.
    let dropped = unsafe { SendMessageW(w.list, CB_GETDROPPEDSTATE, None, None) };
    assert_eq!(dropped.0, 0, "the list is closed");
}

/// Raw Background `type` while the app reports no focus: the characters go
/// to its only visible writable text control (never the frame, which drops
/// them, and never a password or read-only field), without taking the
/// foreground. With two writable fields and none clicked it is refused;
/// after a Background click on one, typing goes there.
#[test]
fn background_typing_goes_to_the_apps_text_control_when_nothing_has_focus() {
    if !enabled() {
        return;
    }
    use freefall_client_core::lines::Button;
    use freefall_client_core::plan::PlannedEvent;
    use windows::Win32::Foundation::RECT;
    use windows::Win32::UI::WindowsAndMessaging::{GetWindowRect, SW_SHOWNOACTIVATE, ShowWindow};

    win::init().unwrap();
    let w = own_window();
    let before = foreground();
    let target = this_process();
    let mut b = win::backends(Some(target), true).unwrap();
    let typed = |text: &str| vec![PlannedEvent::Unicode { text: text.into() }];

    assert_eq!(
        b.input.post(&typed("Hello"), Mode::Background, Some(target)).unwrap(),
        "pid-events"
    );
    assert_eq!(text_becomes(w.rich, "Hello"), "Hello");
    assert_eq!(foreground(), before, "typing did not take the foreground");
    assert_eq!(text_of(w.read_only), "fixed");
    assert_eq!(text_of(w.password), "secret-val");

    // A second writable field, nothing focused or clicked: refused.
    // SAFETY: our own control.
    unsafe {
        let _ = ShowWindow(w.extra, SW_SHOWNOACTIVATE);
    }
    let err = b
        .input
        .post(&typed("ambiguous"), Mode::Background, Some(target))
        .unwrap_err();
    assert!(err.starts_with("type_not_delivered: "), "{err}");

    // A Background click on the second field routes typing there.
    let mut r = RECT::default();
    // SAFETY: our own control; the rect is an out value.
    unsafe { GetWindowRect(w.extra, &mut r).unwrap() };
    let (x, y) = ((r.left + r.right) as f64 / 2.0, (r.top + r.bottom) as f64 / 2.0);
    let click = [
        PlannedEvent::MouseMove { x, y },
        PlannedEvent::MouseDown { button: Button::Left },
        PlannedEvent::MouseUp { button: Button::Left },
    ];
    b.input.post(&click, Mode::Background, Some(target)).unwrap();
    b.input.post(&typed("xy"), Mode::Background, Some(target)).unwrap();
    let got = text_becomes(w.extra, "xy");
    // On a miss, say where the text and the focus went.
    let state = || {
        use windows::Win32::UI::WindowsAndMessaging::{GUITHREADINFO, GetGUIThreadInfo, GetWindowThreadProcessId};
        let mut gui = GUITHREADINFO {
            cbSize: std::mem::size_of::<GUITHREADINFO>() as u32,
            ..Default::default()
        };
        // SAFETY: plain reads on our own window's thread.
        let read = unsafe { GetGUIThreadInfo(GetWindowThreadProcessId(w.main, None), &mut gui).is_ok() };
        let name = |h: windows::Win32::Foundation::HWND| {
            [
                (w.main, "main"),
                (w.rich, "rich"),
                (w.password, "password"),
                (w.read_only, "read_only"),
                (w.extra, "extra"),
            ]
            .iter()
            .find(|(c, _)| *c == h)
            .map_or(if h.0.is_null() { "none" } else { "other" }, |(_, n)| n)
        };
        format!(
            "rich={:?} extra={:?} read_only={:?} gui_read={read} focus={} caret={} active={} click=({x},{y}) extra_rect=({},{},{},{})",
            text_of(w.rich),
            text_of(w.extra),
            text_of(w.read_only),
            name(gui.hwndFocus),
            name(gui.hwndCaret),
            name(gui.hwndActive),
            r.left,
            r.top,
            r.right,
            r.bottom,
        )
    };
    assert_eq!(got, "xy", "{}", state());
    assert_eq!(text_of(w.rich), "Hello");
    assert_eq!(text_of(w.read_only), "fixed");
}

/// The taskbar and the desktop belong to explorer.exe, as File Explorer's
/// folder windows do: choosing File Explorer must share neither. They are
/// never in the window list that Private capture, the element table, the
/// target lookup and Background hit-testing read.
#[test]
fn the_taskbar_and_desktop_are_never_an_apps_windows() {
    if !enabled() {
        return;
    }
    use freefall_windows::winlist::is_shell_window;
    win::init().unwrap();
    let shell_here = win::probe::raw_windows()
        .iter()
        .any(|w| w.visible && is_shell_window(&w.class));
    eprintln!("shell windows on this desktop: {shell_here}");
    for (h, _) in win::probe::windows() {
        let class = win::probe::class_name(win::probe::hwnd(h));
        assert!(!is_shell_window(&class), "{class} is in the window list");
    }
    // With no folder window open, explorer binds nothing rather than the taskbar.
    if let Ok(t) = win::find_target("explorer") {
        let windows: Vec<String> = win::probe::windows()
            .into_iter()
            .filter(|(_, w)| w.owner == t)
            .map(|(h, _)| win::probe::class_name(win::probe::hwnd(h)))
            .collect();
        assert!(windows.iter().all(|c| !is_shell_window(c)), "{windows:?}");
    }
}

#[test]
fn rows_scrolled_out_of_view_are_not_read() {
    use windows::Win32::Foundation::{LPARAM, WPARAM};
    use windows::Win32::UI::WindowsAndMessaging::{
        CreateWindowExW, DispatchMessageW, GetMessageW, LB_ADDSTRING, LB_GETTOPINDEX, LB_SETTOPINDEX, MSG,
        SendMessageW, WINDOW_EX_STYLE, WINDOW_STYLE, WS_BORDER, WS_CHILD, WS_POPUP, WS_VISIBLE, WS_VSCROLL,
    };
    use windows::core::{HSTRING, PCWSTR, w};
    if !enabled() {
        return;
    }
    win::init().unwrap();
    // A window of this process: an "Above" button, a short list whose rows
    // scrolled out above it sit over that button, a long list (more rows
    // than the read's node budget), and an "After" button after both. Both
    // lists are scrolled to their end. On a UI thread of their own.
    let (tx, rx) = channel();
    std::thread::spawn(move || {
        // SAFETY: plain Win32 windows of this thread, and its message loop.
        unsafe {
            let window = CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("STATIC"),
                w!("Freefall offscreen e2e"),
                WS_POPUP | WS_BORDER | WS_VISIBLE,
                140,
                140,
                640,
                420,
                None,
                None,
                None,
                None,
            )
            .expect("window");
            let child = |class: PCWSTR, text: PCWSTR, x, y, style: WINDOW_STYLE| {
                CreateWindowExW(
                    WINDOW_EX_STYLE(0),
                    class,
                    text,
                    WS_CHILD | WS_VISIBLE | style,
                    x,
                    y,
                    200,
                    if style.contains(WS_VSCROLL) { 120 } else { 32 },
                    Some(window),
                    None,
                    None,
                    None,
                )
                .expect("child")
            };
            child(w!("BUTTON"), w!("Above"), 20, 20, WINDOW_STYLE(0));
            let short = child(w!("LISTBOX"), w!("Short"), 20, 160, WS_VSCROLL | WS_BORDER);
            let long = child(w!("LISTBOX"), w!("Long"), 260, 160, WS_VSCROLL | WS_BORDER);
            child(w!("BUTTON"), w!("After"), 20, 330, WINDOW_STYLE(0));
            // Unsorted (no LBS_SORT): row i is "{name} {i}". Returns the top row once scrolled to the end.
            let fill = |list, name: &str, rows: usize| {
                for i in 0..rows {
                    let text = HSTRING::from(format!("{name} {i}"));
                    SendMessageW(list, LB_ADDSTRING, None, Some(LPARAM(text.as_ptr() as isize)));
                }
                SendMessageW(list, LB_SETTOPINDEX, Some(WPARAM(rows - 1)), None);
                SendMessageW(list, LB_GETTOPINDEX, None, None).0 as usize
            };
            let tops = (fill(short, "Short", 40), fill(long, "Long", 4000));
            tx.send(tops).unwrap();
            let mut msg = MSG::default();
            while GetMessageW(&mut msg, None, 0, 0).as_bool() {
                DispatchMessageW(&msg);
            }
        }
    });
    let (short_top, long_top) = rx.recv_timeout(Duration::from_secs(30)).expect("the window is up");
    let pid = std::process::id();
    let target = TargetBinding {
        pid,
        start_time: win::probe::start_time(pid).unwrap(),
    };
    let mut b = win::backends(Some(target), true).unwrap();
    let scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "e2e_windows".into(),
    };
    fn count(n: &AxNode) -> usize {
        1 + n.children.iter().map(count).sum::<usize>()
    }
    // Read as the client does each frame, until "After" is listed.
    let deadline = Instant::now() + Duration::from_secs(15);
    let (table, nodes) = loop {
        let bounds = b.capture.display_bounds(1).unwrap();
        if let Ok(plan) = privacy::plan_capture(&scope, bounds, &b.capture.windows()) {
            let frame = [plan.region[2].round() as u32, plan.region[3].round() as u32];
            let tree = b.ax.tree(target, plan.region, frame).unwrap();
            let (table, _) = privacy::element_table(&tree, target, frame);
            let after = table.iter().any(|e| e.title.as_deref() == Some("After"));
            if after || Instant::now() > deadline {
                break (table, tree.iter().map(count).sum::<usize>());
            }
        }
        assert!(Instant::now() < deadline, "no window of this process to read");
        std::thread::sleep(Duration::from_millis(200));
    };
    let titles: Vec<_> = table.iter().filter_map(|e| e.title.as_deref()).collect();
    // Evidence for the log: how much was read, and what is listed.
    eprintln!("offscreen e2e: tops Short {short_top} Long {long_top}; {nodes} nodes read; table {titles:?}");
    assert!(
        short_top > 0 && long_top > 3000,
        "both lists scrolled: {short_top} {long_top}"
    );
    let row = |name: &str, t: &str| t.strip_prefix(name).and_then(|i| i.trim().parse::<usize>().ok());
    for title in ["Above", "After", "Short 39", "Long 3999"] {
        assert!(titles.contains(&title), "{title} is on screen and listed: {titles:?}");
    }
    let hidden: Vec<_> = titles
        .iter()
        .filter(|t| row("Short", t).is_some_and(|i| i < short_top) || row("Long", t).is_some_and(|i| i < long_top))
        .collect();
    assert!(
        hidden.is_empty(),
        "rows scrolled out above their list are not listed: {hidden:?}"
    );
    assert!(
        nodes < 3000,
        "the scrolled-out rows used none of the read: {nodes} nodes"
    );
}

/// Issue 17 on a real desktop: UI Automation finds the fixture's password
/// field, and the pixels over it in the encoded Private frame are black. The
/// same grab without the mask shows the field, so the check means something.
#[test]
fn the_fixtures_password_field_is_black_in_the_sent_frame() {
    if !enabled() {
        return;
    }
    win::init().unwrap();
    let fx = fixture();
    let target = target_of(&fx);
    let mut b = win::backends(Some(target), false).unwrap();
    let scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "freefall-fixture".into(),
    };
    let deadline = Instant::now() + Duration::from_secs(15);
    let (plan, fields) = loop {
        let bounds = b.capture.display_bounds(1).unwrap();
        if let Ok(plan) = privacy::plan_capture(&scope, bounds, &b.capture.windows())
            && let Ok(fields) = b.ax.secure_fields(Some(target))
            && !fields.is_empty()
        {
            break (plan, fields);
        }
        assert!(Instant::now() < deadline, "the fixture's password field was never found");
        // Past the scan's 500 ms reuse, so the next read is fresh.
        std::thread::sleep(Duration::from_millis(600));
    };
    eprintln!("mask e2e: region {:?}, fields {fields:?}", plan.region);
    let jpeg = win::jpeg::Jpeg::new().unwrap();
    let luma = |img: &freefall_windows::frame::Bgra, x: u32, y: u32| {
        let i = ((y * img.width + x) * 4) as usize;
        (img.data[i] as u32 + img.data[i + 1] as u32 + img.data[i + 2] as u32) / 3
    };
    // Interior points of each field, in frame pixels.
    let points = |img: &freefall_windows::frame::Bgra| -> Vec<(u32, u32)> {
        let sx = img.width as f64 / plan.region[2];
        let sy = img.height as f64 / plan.region[3];
        let mut out = Vec::new();
        for f in &fields {
            for fx_ in [0.2, 0.5, 0.8] {
                for fy in [0.3, 0.5, 0.7] {
                    let x = ((f[0] + f[2] * fx_ - plan.region[0]) * sx) as i64;
                    let y = ((f[1] + f[3] * fy - plan.region[1]) * sy) as i64;
                    if x >= 0 && y >= 0 && (x as u32) < img.width && (y as u32) < img.height {
                        out.push((x as u32, y as u32));
                    }
                }
            }
        }
        out
    };
    let open = b.capture.grab(1, &plan).unwrap();
    let open = jpeg.decode(&open.jpeg).unwrap();
    let shown = points(&open);
    assert!(!shown.is_empty(), "the field is not inside the frame");
    assert!(
        shown.iter().any(|&(x, y)| luma(&open, x, y) > 100),
        "the unmasked field is already dark, so this test proves nothing"
    );
    let mut masked_plan = plan.clone();
    masked_plan.mask = fields.clone();
    let sent = b.capture.grab(1, &masked_plan).unwrap();
    let sent = jpeg.decode(&sent.jpeg).unwrap();
    for (x, y) in points(&sent) {
        assert!(luma(&sent, x, y) < 24, "pixel {x},{y} over the password field is not black");
    }
}

/// The color `ColorWindow` paints, as a COLORREF (0x00BBGGRR).
static PAINTED: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0x0000_0000);

/// A plain window of this process filled with the color in `PAINTED`.
struct ColorWindow {
    main: windows::Win32::Foundation::HWND,
    ui: Option<std::thread::JoinHandle<()>>,
}

impl ColorWindow {
    /// Fill the window with `color` (0x00BBGGRR) and wait until it is painted.
    fn paint(&self, color: u32) {
        use windows::Win32::Graphics::Gdi::{InvalidateRect, RDW_UPDATENOW, RedrawWindow};
        PAINTED.store(color, std::sync::atomic::Ordering::SeqCst);
        // SAFETY: repaints our own test window; no pointers are kept.
        unsafe {
            let _ = InvalidateRect(Some(self.main), None, false);
            let _ = RedrawWindow(Some(self.main), None, None, RDW_UPDATENOW);
        }
    }

    /// Make the window `width` x `height`, where it is.
    fn resize(&self, width: i32, height: i32) {
        use windows::Win32::UI::WindowsAndMessaging::{SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOZORDER, SetWindowPos};
        // SAFETY: resizes our own test window.
        unsafe { SetWindowPos(self.main, None, 0, 0, width, height, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE) }
            .unwrap();
    }

    fn rect(&self) -> [f64; 4] {
        use windows::Win32::Foundation::RECT;
        use windows::Win32::UI::WindowsAndMessaging::GetWindowRect;
        let mut r = RECT::default();
        // SAFETY: a plain read of our own window's rect.
        unsafe { GetWindowRect(self.main, &mut r) }.unwrap();
        [
            r.left as f64,
            r.top as f64,
            (r.right - r.left) as f64,
            (r.bottom - r.top) as f64,
        ]
    }
}

impl Drop for ColorWindow {
    fn drop(&mut self) {
        use windows::Win32::Foundation::{LPARAM, WPARAM};
        use windows::Win32::UI::WindowsAndMessaging::{PostMessageW, WM_CLOSE};
        // SAFETY: closes our own test window.
        unsafe {
            let _ = PostMessageW(Some(self.main), WM_CLOSE, WPARAM(0), LPARAM(0));
        }
        if let Some(h) = self.ui.take() {
            let _ = h.join();
        }
    }
}

fn color_window() -> ColorWindow {
    use windows::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, RECT, WPARAM};
    use windows::Win32::Graphics::Gdi::{BeginPaint, CreateSolidBrush, DeleteObject, EndPaint, FillRect, PAINTSTRUCT};
    use windows::Win32::System::LibraryLoader::GetModuleHandleW;
    use windows::Win32::UI::WindowsAndMessaging::{
        CreateWindowExW, DefWindowProcW, DestroyWindow, DispatchMessageW, GetClientRect, GetMessageW, MSG,
        PostQuitMessage, RegisterClassW, SW_SHOWNOACTIVATE, ShowWindow, TranslateMessage, WM_CLOSE, WM_DESTROY,
        WM_ERASEBKGND, WM_PAINT, WNDCLASSW, WS_CAPTION, WS_OVERLAPPED,
    };
    use windows::core::w;

    extern "system" fn wndproc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
        match msg {
            WM_PAINT => {
                // SAFETY: paints our own test window with a brush made and freed here.
                unsafe {
                    let mut ps = PAINTSTRUCT::default();
                    let dc = BeginPaint(hwnd, &mut ps);
                    let mut r = RECT::default();
                    let _ = GetClientRect(hwnd, &mut r);
                    let brush = CreateSolidBrush(COLORREF(PAINTED.load(std::sync::atomic::Ordering::SeqCst)));
                    FillRect(dc, &r, brush);
                    let _ = DeleteObject(brush.into());
                    let _ = EndPaint(hwnd, &ps);
                }
                LRESULT(0)
            }
            WM_ERASEBKGND => LRESULT(1), // WM_PAINT fills it all
            WM_CLOSE => {
                // SAFETY: closes our own test window.
                unsafe {
                    let _ = DestroyWindow(hwnd);
                }
                LRESULT(0)
            }
            WM_DESTROY => {
                // SAFETY: stops this test UI thread's message loop.
                unsafe { PostQuitMessage(0) };
                LRESULT(0)
            }
            // SAFETY: default handling for all other messages.
            _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
        }
    }

    let (tx, rx) = channel();
    let ui = std::thread::spawn(move || {
        // SAFETY: a self-contained Win32 window on this thread with its message loop.
        unsafe {
            let inst = GetModuleHandleW(None).unwrap();
            let class = w!("FreefallColorTest");
            let wc = WNDCLASSW {
                lpfnWndProc: Some(wndproc),
                hInstance: inst.into(),
                lpszClassName: class,
                ..Default::default()
            };
            RegisterClassW(&wc);
            // Inside the runner's 1024x768 desktop.
            let main = CreateWindowExW(
                // An ordinary titled window: Windows refuses to capture a
                // popup that cannot be activated ("Could not capture the
                // given window").
                Default::default(),
                class,
                w!("Freefall Color Test"),
                WS_OVERLAPPED | WS_CAPTION,
                600,
                120,
                240,
                180,
                None,
                None,
                Some(inst.into()),
                None,
            )
            .unwrap();
            let _ = ShowWindow(main, SW_SHOWNOACTIVATE);
            tx.send(main.0 as isize).unwrap();
            let mut msg = MSG::default();
            while freefall_windows::hooks::pumped(GetMessageW(&mut msg, None, 0, 0).0)
                == freefall_windows::hooks::Pumped::Message
            {
                let _ = TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
        }
    });
    let h = rx.recv_timeout(Duration::from_secs(5)).expect("the color window");
    ColorWindow {
        main: windows::Win32::Foundation::HWND(h as *mut _),
        ui: Some(ui),
    }
}

/// Review_4 cc93ef261f8a (upstream pull request 381, 9a2e23fa0): a window
/// that changes several times quickly and then stays still is sent as it is
/// now. Frames were left in a two-buffer pool until a frame was wanted, and
/// Windows drops new frames once the buffers are full, so the sent frame
/// showed the second change, not the last, for as long as the window stayed
/// still.
#[test]
fn a_window_that_changed_quickly_then_stayed_still_is_sent_as_it_is_now() {
    if !enabled() {
        return;
    }
    win::init().unwrap();
    const BLACK: u32 = 0x0000_0000;
    // COLORREF 0x00BBGGRR: red, green, blue, yellow, magenta, then cyan last.
    const CHANGES: [u32; 6] = [0x0000_00FF, 0x0000_FF00, 0x00FF_0000, 0x0000_FFFF, 0x00FF_00FF, 0x00FF_FF00];
    let w = color_window();
    w.paint(BLACK);
    let target = this_process();
    let mut b = win::backends(Some(target), false).unwrap();
    let scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "e2e_windows".into(),
    };
    let deadline = Instant::now() + Duration::from_secs(10);
    let plan = loop {
        let bounds = b.capture.display_bounds(1).unwrap();
        if let Ok(plan) = privacy::plan_capture(&scope, bounds, &b.capture.windows()) {
            break plan;
        }
        assert!(Instant::now() < deadline, "the color window was never listed");
        std::thread::sleep(Duration::from_millis(100));
    };
    let jpeg = win::jpeg::Jpeg::new().unwrap();
    // The window's middle, in frame pixels, and the color there (R, G, B).
    let rect = w.rect();
    let middle = |f: &Frame| {
        let img = jpeg.decode(&f.jpeg).unwrap();
        let x = ((rect[0] + rect[2] / 2.0 - plan.region[0]) * img.width as f64 / plan.region[2]) as u32;
        let y = ((rect[1] + rect[3] / 2.0 - plan.region[1]) * img.height as f64 / plan.region[3]) as u32;
        assert!(x < img.width && y < img.height, "the window is not inside the frame");
        let i = ((y * img.width + x) * 4) as usize;
        (img.data[i + 2], img.data[i + 1], img.data[i])
    };
    let near = |got: (u8, u8, u8), want: u32| {
        let want = (want as u8, (want >> 8) as u8, (want >> 16) as u8);
        [(got.0, want.0), (got.1, want.1), (got.2, want.2)]
            .iter()
            .all(|(g, w)| g.abs_diff(*w) < 48)
    };
    // The capture is open and has sent the black window.
    let first = b.capture.grab(1, &plan).unwrap();
    eprintln!("capture e2e: first frame, middle {:?}", middle(&first));
    std::thread::sleep(Duration::from_millis(300));
    for c in CHANGES {
        w.paint(c);
        // Longer than one screen refresh, so each change is a frame of its own.
        std::thread::sleep(Duration::from_millis(50));
    }
    // Still from here on: Windows sends no more frames.
    std::thread::sleep(Duration::from_millis(500));
    let last = *CHANGES.last().unwrap();
    let got = middle(&b.capture.grab(1, &plan).unwrap());
    assert!(near(got, last), "sent {got:?}, the window shows {last:#08x} (0x00BBGGRR)");
    // And again, with nothing new from Windows: the same frame.
    let again = middle(&b.capture.grab(1, &plan).unwrap());
    assert!(near(again, last), "then sent {again:?}");
}

/// Review_4 cc93ef261f8a (upstream pull request 381, 9a2e23fa0): a window
/// made larger is sent whole once it is still. The capture's buffers were
/// remade at the new size, but nothing prompted a new frame, so the part
/// past the old size stayed black.
#[test]
fn a_window_made_larger_is_sent_whole() {
    if !enabled() {
        return;
    }
    win::init().unwrap();
    const CYAN: u32 = 0x00FF_FF00; // COLORREF 0x00BBGGRR
    let w = color_window();
    w.paint(CYAN);
    let target = this_process();
    let mut b = win::backends(Some(target), false).unwrap();
    let scope = CaptureScope::Private {
        display: 1,
        binding: target,
        name: "e2e_windows".into(),
    };
    let plan = |b: &freefall_client_core::backend::Backends| {
        let deadline = Instant::now() + Duration::from_secs(10);
        loop {
            let bounds = b.capture.display_bounds(1).unwrap();
            if let Ok(plan) = privacy::plan_capture(&scope, bounds, &b.capture.windows()) {
                return plan;
            }
            assert!(Instant::now() < deadline, "the color window was never listed");
            std::thread::sleep(Duration::from_millis(100));
        }
    };
    let small = plan(&b);
    b.capture.grab(1, &small).unwrap();
    // Inside the runner's 1024x768 desktop.
    w.resize(380, 280);
    w.paint(CYAN);
    std::thread::sleep(Duration::from_millis(500));
    let rect = w.rect();
    let large = plan(&b);
    let jpeg = win::jpeg::Jpeg::new().unwrap();
    let img = jpeg.decode(&b.capture.grab(1, &large).unwrap().jpeg).unwrap();
    // Points in the part the window grew into, away from its border.
    for (fx, fy) in [(0.9, 0.5), (0.5, 0.9), (0.9, 0.9)] {
        let x = ((rect[0] + rect[2] * fx - large.region[0]) * img.width as f64 / large.region[2]) as u32;
        let y = ((rect[1] + rect[3] * fy - large.region[1]) * img.height as f64 / large.region[3]) as u32;
        assert!(x < img.width && y < img.height, "the window is not inside the frame");
        let i = ((y * img.width + x) * 4) as usize;
        let (r, g, bl) = (img.data[i + 2], img.data[i + 1], img.data[i]);
        assert!(
            r < 48 && g > 207 && bl > 207,
            "pixel {x},{y} of the grown part is ({r}, {g}, {bl}), not cyan"
        );
    }
}
