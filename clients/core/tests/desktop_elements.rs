//! The whole desktop (no bound app): the client reads the window in front
//! and the taskbar through the backend's `desktop` reader, pushes element
//! tables with each frame and answers `ax.query` with them, and says when it
//! cannot give elements. Fake backends: nothing on this machine is read.

use std::time::Duration;

use freefall_client_core::backend::{DesktopRoot, DesktopTree, Focus, FrontFocus};
use freefall_client_core::fakes::{self, FakeHandles};
use freefall_client_core::media;
use freefall_client_core::privacy::{AxNode, TargetBinding};
use freefall_client_core::protocol::*;
use freefall_client_core::transport::{Incoming, MemTransport, Transport, mem_pair};
use freefall_client_core::{Client, ClientConfig};
use serde_json::{Value, json};

const FRONT: TargetBinding = TargetBinding { pid: 50, start_time: 5 };
const SHELL: TargetBinding = TargetBinding { pid: 60, start_time: 6 };
const OTHER: TargetBinding = TargetBinding { pid: 70, start_time: 7 };
const T: Duration = Duration::from_millis(200);

struct Brain(MemTransport);

impl Brain {
    fn say(&mut self, kind: &str, data: Value) {
        let env = json!({"type": kind, "id": "evt_b", "session": "s_1", "ts": 1.0, "data": data});
        self.0.send_text(env.to_string()).unwrap();
    }
    fn next(&mut self) -> (String, Value) {
        match self.0.recv(T).unwrap().expect("client sent nothing") {
            Incoming::Text(t) => {
                let v: Value = serde_json::from_str(&t).unwrap();
                (v["type"].as_str().unwrap().to_string(), v["data"].clone())
            }
            Incoming::Binary(b) => {
                let (_, _, seq, _) = media::decode(&b).unwrap();
                ("media".into(), json!({ "seq": seq }))
            }
            Incoming::Closed => panic!("closed"),
        }
    }
    fn expect(&mut self, kind: &str) -> Value {
        let (k, d) = self.next();
        assert_eq!(k, kind, "{d}");
        d
    }
    fn idle(&mut self) -> bool {
        self.0.recv(Duration::from_millis(20)).unwrap().is_none()
    }
    /// What else came, by kind.
    fn rest(&mut self) -> Vec<(String, String)> {
        let mut out = Vec::new();
        while let Some(m) = self.0.recv(Duration::from_millis(20)).unwrap() {
            out.push(match m {
                Incoming::Text(t) => (serde_json::from_str::<Value>(&t).unwrap()["type"].as_str().unwrap().into(), t),
                _ => ("media".into(), String::new()),
            });
        }
        out
    }
}

fn node(role: &str, title: &str, owner: TargetBinding, rect: [i64; 4]) -> AxNode {
    AxNode {
        role: role.into(),
        title: Some(title.into()),
        enabled: true,
        owner: Some(owner),
        rect,
        ..Default::default()
    }
}

/// Notepad in front (a window with a menu bar, a text area, a password
/// field and a node of another process inside it) and the taskbar.
fn notepad() -> DesktopTree {
    let mut window = node("window", "Untitled - Notepad", FRONT, [100, 50, 800, 600]);
    let mut pw = node("field", "Password", FRONT, [120, 400, 200, 24]);
    pw.secure = true;
    pw.children.push(node("text", "hunter2", FRONT, [120, 400, 50, 20]));
    window.children = vec![
        node("menuitem", "File", FRONT, [110, 60, 40, 20]),
        node("document", "Text editor", FRONT, [110, 90, 780, 300]),
        pw,
        node("button", "Theirs", OTHER, [700, 60, 40, 20]),
        node("button", "Off the frame", FRONT, [5000, 60, 40, 20]),
    ];
    let mut bar = node("group", "Taskbar", SHELL, [0, 752, 1280, 48]);
    bar.children = vec![
        node("button", "Start", SHELL, [600, 756, 40, 40]),
        node("button", "Notepad - 1 running window", SHELL, [700, 756, 40, 40]),
    ];
    DesktopTree {
        roots: vec![
            DesktopRoot {
                owner: FRONT,
                nodes: vec![window],
                front: true,
            },
            DesktopRoot {
                owner: SHELL,
                nodes: vec![bar],
                front: false,
            },
        ],
        hidden: Vec::new(),
        front_refused: None,
        front_unread: None,
    }
}

fn desktop_session(tree: Option<DesktopTree>) -> (Client<MemTransport>, Brain, FakeHandles, Value) {
    let (client_end, brain_end) = mem_pair();
    let (backends, handles) = fakes::backends(None);
    *handles.desktop.borrow_mut() = tree.map(Ok);
    let mut cfg = ClientConfig::new("freefall-windows/0.4");
    cfg.mode = Mode::Drive;
    cfg.drive_consent = true;
    cfg.follow_front = true;
    let mut brain = Brain(brain_end);
    brain.say("session.created", json!({"session": "s_1", "brain": "freefall/0.2"}));
    let mut c = Client::new(cfg, client_end, backends);
    c.start(Duration::from_secs(1)).unwrap();
    let create = brain.expect("session.create");
    (c, brain, handles, create)
}

fn titles(table: &Value) -> Vec<String> {
    table["elements"]
        .as_array()
        .unwrap()
        .iter()
        .map(|e| e["title"].as_str().unwrap_or("").to_string())
        .collect()
}

#[test]
fn the_whole_desktop_pushes_a_table_of_the_window_in_front_and_the_taskbar() {
    let (mut c, mut brain, h, create) = desktop_session(Some(notepad()));
    assert_eq!(create["capabilities"], json!(["ax.query", "ax.elements"]));
    assert_eq!(create["target_app"], Value::Null);
    assert!(c.capture_once().unwrap());
    brain.expect("media");
    let meta = brain.expect("media.frame.meta");
    assert_eq!(meta["region"], json!([0.0, 0.0, 1280.0, 800.0]));
    let table = brain.expect("ax.elements");
    assert_eq!(
        (table["table"].clone(), table["frame"].clone()),
        (json!("t1"), json!([1280, 800]))
    );
    // Reading order within each group; the text area is a control too.
    assert_eq!(
        titles(&table),
        ["File", "Text editor", "Start", "Notepad - 1 running window"],
        "no password field or what is under it, no other process, nothing off the frame"
    );
    // The reader was asked for the frame the brain has.
    assert_eq!(
        h.desktop_reads.borrow().last(),
        Some(&([0.0, 0.0, 1280.0, 800.0], [1280, 800]))
    );
    assert!(h.ax_reads.borrow().is_empty(), "no app is read as a bound target");
    // The same screen: the table holds, said in a short note.
    assert!(c.capture_once().unwrap());
    brain.expect("media");
    brain.expect("media.frame.meta");
    let same = brain.expect("ax.elements");
    assert_eq!(
        (same["table"].clone(), same["unchanged"].clone()),
        (json!("t1"), json!(true))
    );
    // Another window in front: a new table at once with the next frame.
    let mut calc = notepad();
    calc.roots[0].nodes = vec![node("button", "Equals", FRONT, [300, 300, 60, 40])];
    *h.desktop.borrow_mut() = Some(Ok(calc));
    assert!(c.capture_once().unwrap());
    brain.expect("media");
    brain.expect("media.frame.meta");
    let next = brain.expect("ax.elements");
    assert_eq!(next["table"], json!("t2"));
    assert_eq!(titles(&next)[0], "Equals");
}

const BANK: &str = "frame held: bank.example is on your list of websites that are never shared";

/// A website on the person's list (`--exclude-site`) can come up at any
/// moment. `at`: which of the reads of one frame is the first to see it.
#[test]
fn a_website_that_is_never_shared_holds_the_picture_and_the_table_whenever_it_comes_up() {
    for (at, sent) in [(0, 0), (1, 0), (2, 2)] {
        let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
        h.site_next.borrow_mut().extend((0..at).map(|_| None));
        *h.site.borrow_mut() = Some(BANK.into());
        c.capture_once().unwrap();
        let kinds: Vec<String> = brain.rest().into_iter().map(|(k, _)| k).collect();
        assert_eq!(kinds.len(), sent, "read {at}: {kinds:?}");
        assert!(!kinds.iter().any(|k| k == "ax.elements"), "read {at}: {kinds:?}");
        assert_eq!(*h.grabs.borrow() as usize, at.min(1), "read {at}: no picture is even taken before the first one");
        assert_eq!(c.frames_held(), Some(BANK));
        // It goes away: the old page may still be painted for a moment.
        *h.site.borrow_mut() = None;
        assert!(!c.capture_once().unwrap());
        assert_eq!(c.frames_held(), Some(BANK));
        // Back for one look and gone again: the wait starts anew.
        c.site_gone_after = Duration::from_millis(80);
        *h.site.borrow_mut() = Some(BANK.into());
        std::thread::sleep(Duration::from_millis(100));
        assert!(!c.capture_once().unwrap());
        *h.site.borrow_mut() = None;
        assert!(!c.capture_once().unwrap(), "read {at}");
        c.site_gone_after = Duration::ZERO;
        assert!(c.capture_once().unwrap());
        brain.expect("media");
        brain.expect("media.frame.meta");
        assert_eq!(titles(&brain.expect("ax.elements"))[0], "File");
        assert_eq!(c.frames_held(), None);
        assert!(h.site_reads.borrow().iter().all(|r| *r == [0.0, 0.0, 1280.0, 800.0]));
    }
}

#[test]
fn a_website_that_is_never_shared_is_not_read_out_and_takes_no_input() {
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    assert!(c.capture_once().unwrap());
    brain.rest();
    // Seen before the question is read, or only after it.
    for before in [Some(BANK.to_string()), None] {
        h.site_next.borrow_mut().push_back(before);
        *h.site.borrow_mut() = Some(BANK.into());
        brain.say("ax.query", json!({"query_id": "q1", "out_of_view": true}));
        c.pump(T).unwrap();
        let res = brain.expect("ax.result");
        assert_eq!(
            (res["elements"].clone(), res["unreadable"].clone(), res["out_of_view"].clone()),
            (json!([]), json!(true), json!([]))
        );
        assert_eq!(c.frames_held(), Some(BANK));
    }
    // The name of the control that has the focus is on the page too. Until
    // a new picture goes out it is not even read.
    let focused = FrontFocus {
        app: Some("browser".into()),
        focus: Some(Focus { role: "field".into(), title: "Account 1234".into(), ..Default::default() }),
    };
    *h.front_focus.borrow_mut() = focused.clone();
    *h.pointer.borrow_mut() = Some(Point { x: 10.0, y: 10.0 });
    let reads = *h.front_focus_reads.borrow();
    c.publish_state().unwrap();
    assert_eq!(*h.front_focus_reads.borrow(), reads);

    // The first to see the site is the report of the focus itself.
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    assert!(c.capture_once().unwrap());
    brain.rest();
    *h.front_focus.borrow_mut() = focused;
    *h.pointer.borrow_mut() = Some(Point { x: 10.0, y: 10.0 });
    *h.site.borrow_mut() = Some(BANK.into());
    for _ in 0..3 {
        c.publish_state().unwrap();
    }
    assert!(!brain.rest().iter().any(|(_, text)| text.contains("1234")));
    // So is one on a display that is not shared; the picture goes on.
    *h.site.borrow_mut() = None;
    *h.site_front.borrow_mut() = Some(BANK.into());
    c.site_gone_after = Duration::ZERO;
    for _ in 0..3 {
        c.publish_state().unwrap();
    }
    assert!(!brain.rest().iter().any(|(_, text)| text.contains("1234")));
    assert!(c.capture_once().unwrap());
    // Off it, the name goes out: the lines above can fail.
    *h.site_front.borrow_mut() = None;
    c.publish_state().unwrap();
    assert!(brain.rest().iter().any(|(_, text)| text.contains("1234")));
}

/// The website can open after the last picture, by the first of several
/// commands too, or be in front on a display that is not shared.
#[test]
fn nothing_is_typed_or_clicked_on_a_website_that_is_never_shared() {
    for (site, front, posted) in [(None, false, true), (Some(BANK), false, false), (None, true, false)] {
        let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
        assert!(c.capture_once().unwrap());
        *h.site.borrow_mut() = site.map(String::from);
        *h.site_front.borrow_mut() = front.then(|| BANK.into());
        let cmds: Vec<Value> = ["type \"100\"", "press enter", "click 500 300"]
            .iter()
            .enumerate()
            .map(|(i, line)| json!({"cmd_id": format!("c{i}"), "line": line, "frame_seq": 1, "mode": "drive"}))
            .collect();
        brain.say("computer.commands", json!({ "cmds": cmds }));
        c.pump(T).unwrap();
        assert_eq!(!h.posted.borrow().is_empty(), posted, "{site:?} {front} {:?}", c.log);
        // The person learns why, also when the picture itself is free, and it goes on by itself.
        assert_eq!(c.frames_held(), (!posted).then_some(BANK));
        c.site_gone_after = Duration::ZERO;
        assert_eq!(c.capture_once().unwrap(), posted);
        (*h.site.borrow_mut(), *h.site_front.borrow_mut()) = (None, None);
        assert!(c.capture_once().unwrap());
    }
}

/// It opens after the first of three commands.
#[test]
fn a_website_that_opens_in_the_middle_of_a_step_gets_no_more_input() {
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    assert!(c.capture_once().unwrap());
    let before = h.site_reads.borrow().len();
    let ask = |brain: &mut Brain| {
        let cmds: Vec<Value> = ["press a", "press b", "press c"]
            .iter()
            .enumerate()
            .map(|(i, line)| json!({"cmd_id": format!("c{i}"), "line": line, "frame_seq": 1, "mode": "drive"}))
            .collect();
        brain.say("computer.commands", json!({ "cmds": cmds }));
    };
    h.site_next.borrow_mut().extend([None, Some(BANK.into())]);
    ask(&mut brain);
    c.pump(T).unwrap();
    assert!(h.site_reads.borrow().len() > before + 1);
    let posted = format!("{:?}", h.posted.borrow());
    assert!(posted.contains("\"a\"") && !posted.contains("\"b\"") && !posted.contains("\"c\""), "{posted}");
}

#[test]
fn ax_query_on_the_whole_desktop_answers_from_the_window_in_front() {
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    // Before any frame there is no mapping: nothing to give.
    brain.say("ax.query", json!({"query_id": "q0"}));
    c.pump(T).unwrap();
    let early = brain.expect("ax.result");
    assert_eq!(
        (early["elements"].clone(), early["unreadable"].clone()),
        (json!([]), json!(true))
    );
    assert!(c.capture_once().unwrap());
    while !brain.idle() {}
    brain.say("ax.query", json!({"query_id": "q1"}));
    c.pump(T).unwrap();
    let res = brain.expect("ax.result");
    assert_eq!(res["frame"], json!([1280, 800]));
    assert_eq!(res["app"], Value::Null, "no app's name is sent");
    assert!(res.get("unreadable").is_none(), "{res}");
    assert_eq!(titles(&res)[..2], ["File", "Text editor"]);

    // A window in front with no accessibility tree (a game), or one the
    // reader refused (an excluded app, this app's own window): the taskbar
    // still answers, and the answer says the window in front gives nothing.
    let mut game = notepad();
    game.roots[0].nodes = vec![node("window", "Game", FRONT, [0, 0, 1280, 752])];
    *h.desktop.borrow_mut() = Some(Ok(game));
    brain.say("ax.query", json!({"query_id": "q2"}));
    c.pump(T).unwrap();
    let res = brain.expect("ax.result");
    assert_eq!(res["unreadable"], json!(true));
    assert_eq!(titles(&res), ["Start", "Notepad - 1 running window"]);
    let mut refused = notepad();
    refused.roots.remove(0);
    refused.front_refused = Some("an excluded app".into());
    *h.desktop.borrow_mut() = Some(Ok(refused));
    brain.say("ax.query", json!({"query_id": "q3"}));
    c.pump(T).unwrap();
    assert_eq!(brain.expect("ax.result")["unreadable"], json!(true));
    assert!(
        c.log.iter().any(|l| l == "window in front not read: an excluded app"),
        "{:?}",
        c.log
    );

    // A read that failed: no elements, and an empty table with the next
    // frame, so the brain never keeps the last window's.
    *h.desktop.borrow_mut() = Some(Err("uia: not available".into()));
    brain.say("ax.query", json!({"query_id": "q4"}));
    c.pump(T).unwrap();
    let res = brain.expect("ax.result");
    assert_eq!(
        (res["elements"].clone(), res["unreadable"].clone()),
        (json!([]), json!(true))
    );
    assert!(c.capture_once().unwrap());
    brain.expect("media");
    brain.expect("media.frame.meta");
    let table = brain.expect("ax.elements");
    assert_eq!(table["elements"], json!([]));
}

#[test]
fn a_window_in_front_that_is_not_answering_is_said_with_the_table_and_cleared_after() {
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    let mut frame = |brain: &mut Brain| {
        assert!(c.capture_once().unwrap());
        brain.expect("media");
        brain.expect("media.frame.meta");
        brain.expect("ax.elements")
    };
    let first = frame(&mut brain);
    assert!(first.get("front_unread").is_none(), "{first}");
    // The app in front stops answering: the taskbar alone, said why.
    let mut busy = notepad();
    busy.roots.remove(0);
    busy.front_refused = Some("uia: not responding".into());
    busy.front_unread = Some(FrontUnread::NotResponding);
    *h.desktop.borrow_mut() = Some(Ok(busy.clone()));
    let table = frame(&mut brain);
    assert_eq!(table["front_unread"], json!("not_responding"));
    assert_eq!(titles(&table), ["Start", "Notepad - 1 running window"]);
    // Still not answering: the same table holds, as before.
    let same = frame(&mut brain);
    assert_eq!(
        (same["table"].clone(), same["unchanged"].clone()),
        (table["table"].clone(), json!(true))
    );
    // The same elements, now for another reason (an excluded app): not the
    // same table, and nothing said of it.
    let mut excluded = busy.clone();
    excluded.front_refused = Some("an app on the exclusion list".into());
    excluded.front_unread = None;
    *h.desktop.borrow_mut() = Some(Ok(excluded));
    let quiet = frame(&mut brain);
    assert_ne!(quiet["table"], table["table"]);
    assert!(quiet.get("unchanged").is_none(), "{quiet}");
    assert!(quiet.get("front_unread").is_none(), "{quiet}");
    assert_eq!(titles(&quiet), titles(&table));
    // Not answering again, then answering: its controls, and no word of it.
    *h.desktop.borrow_mut() = Some(Ok(busy.clone()));
    assert_eq!(frame(&mut brain)["front_unread"], json!("not_responding"));
    *h.desktop.borrow_mut() = Some(Ok(notepad()));
    let back = frame(&mut brain);
    assert!(back.get("front_unread").is_none(), "{back}");
    assert_eq!(titles(&back)[..2], ["File", "Text editor"]);
    // A window that answered in part has its controls listed: nothing said.
    let mut part = notepad();
    part.front_refused = Some("uia: not responding: no answer from a window after 2010 ms".into());
    part.front_unread = Some(FrontUnread::NotResponding);
    *h.desktop.borrow_mut() = Some(Ok(part));
    let partly = frame(&mut brain);
    assert!(partly.get("front_unread").is_none(), "{partly}");
}

#[test]
fn a_client_without_a_desktop_reader_sends_no_tables_and_says_so() {
    let (mut c, mut brain, h, create) = desktop_session(None);
    assert_eq!(create["capabilities"], json!(["ax.query"]));
    assert!(c.capture_once().unwrap());
    brain.expect("media");
    brain.expect("media.frame.meta");
    assert!(brain.idle(), "no table without a reader");
    brain.say("ax.query", json!({"query_id": "q1"}));
    c.pump(T).unwrap();
    assert_eq!(
        brain.expect("ax.result"),
        json!({"query_id": "q1", "app": null, "elements": [], "unreadable": true})
    );
    assert!(h.desktop_reads.borrow().is_empty());
}

#[test]
fn excluded_windows_on_top_hide_what_is_under_them() {
    // An excluded app's window (blacked out of the frame) over the window
    // in front: what it covers is not listed.
    let mut tree = notepad();
    tree.hidden = vec![[100, 50, 100, 60]]; // covers File (centre 130 70)
    let (mut c, mut brain, _h, _) = desktop_session(Some(tree));
    assert!(c.capture_once().unwrap());
    brain.expect("media");
    brain.expect("media.frame.meta");
    let table = brain.expect("ax.elements");
    assert!(!titles(&table).contains(&"File".to_string()), "{table}");
    assert!(titles(&table).contains(&"Text editor".to_string()));
}

#[test]
fn element_lines_stay_refused_on_the_whole_desktop() {
    // The brain clicks a listed element by its centre; acting on it by
    // number needs a bound app.
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    assert!(c.capture_once().unwrap());
    while !brain.idle() {}
    brain.say(
        "computer.commands",
        json!({"cmds": [{"cmd_id": "c1", "line": "press #1", "frame_seq": 1, "mode": "drive", "element": {"table": "t1", "n": 1}}]}),
    );
    c.pump(T).unwrap();
    let r = brain.expect("computer.command.results");
    assert_eq!(r["results"][0]["error"], json!("no_target_app"));
    assert!(h.acted.borrow().is_empty());
}

fn state(brain: &mut Brain) -> Value {
    loop {
        let (k, d) = brain.next();
        if k == "client.state" {
            return d;
        }
    }
}

#[test]
fn the_whole_desktop_reports_the_app_in_front_and_its_focus() {
    let (mut c, mut brain, h, _) = desktop_session(Some(notepad()));
    *h.pointer.borrow_mut() = Some(Point { x: 400.0, y: 300.0 });
    *h.frontmost.borrow_mut() = Some(FRONT);
    *h.front_focus.borrow_mut() = FrontFocus {
        app: Some("notepad".into()),
        focus: Some(Focus {
            role: "document".into(),
            title: "Text editor".into(),
            ..Default::default()
        }),
    };
    c.pump(T).unwrap();
    let s = state(&mut brain);
    assert_eq!(s["frontmost_bundle"], json!("notepad"));
    assert_eq!(s["ax_focus"], json!({"role": "document", "title": "Text editor"}));
    assert_eq!(
        s["frontmost_app"],
        Value::Null,
        "frontmost_app stays the target's name only"
    );
    assert!(h.focus_reads.borrow().is_empty(), "no app is read as a bound target");
    // The Start menu's search box: its own app and focus.
    *h.front_focus.borrow_mut() = FrontFocus {
        app: Some("startmenuexperiencehost".into()),
        focus: Some(Focus {
            role: "field".into(),
            title: "Search box".into(),
            id: " SearchTextBox ".into(),
            multiline: Some(false),
            ..Default::default()
        }),
    };
    c.pump(T).unwrap();
    let s = state(&mut brain);
    assert_eq!(s["frontmost_bundle"], json!("startmenuexperiencehost"));
    assert_eq!(
        s["ax_focus"],
        json!({"role": "field", "title": "Search box", "id": "SearchTextBox", "multiline": false})
    );
    // An excluded app or this app's own window in front: the reader gives
    // nothing, and nothing is named.
    *h.front_focus.borrow_mut() = FrontFocus::default();
    c.pump(T).unwrap();
    let s = state(&mut brain);
    assert!(
        s.get("frontmost_bundle").is_none() && s.get("ax_focus").is_none(),
        "{s}"
    );

    // A client that reads nothing on the whole desktop never asks.
    let (mut c, mut brain, h, _) = desktop_session(None);
    *h.pointer.borrow_mut() = Some(Point { x: 400.0, y: 300.0 });
    *h.front_focus.borrow_mut() = FrontFocus {
        app: Some("notepad".into()),
        focus: None,
    };
    c.pump(T).unwrap();
    let s = state(&mut brain);
    assert!(
        s.get("frontmost_bundle").is_none() && s.get("ax_focus").is_none(),
        "{s}"
    );
    assert_eq!(*h.front_focus_reads.borrow(), 0);
}
