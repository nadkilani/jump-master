//! Action pace (#14) in a whole session with the fake backends: the same
//! steps at every pace, the pause taken without blocking, the checks after
//! it, and Stop or takeover cutting a slow line short.

use std::cell::RefCell;
use std::rc::Rc;
use std::time::Duration;

use freefall_client_core::fakes::{self, FakeHandles};
use freefall_client_core::pace::Pace;
use freefall_client_core::plan::PlannedEvent;
use freefall_client_core::privacy::{AxNode, CaptureScope, TargetBinding};
use freefall_client_core::protocol::*;
use freefall_client_core::safety::{UserEvent, UserEventKind};
use freefall_client_core::transport::{Incoming, MemTransport, Transport, mem_pair};
use freefall_client_core::{Client, ClientConfig};
use serde_json::{Value, json};

const APP: TargetBinding = TargetBinding { pid: 4242, start_time: 1 };
const PAUSE: Duration = Duration::from_millis(40);

struct Brain(MemTransport);

impl Brain {
    fn say(&mut self, kind: &str, data: Value) {
        let env = json!({"type": kind, "id": "evt_b", "session": "s_1", "ts": 1.0, "data": data});
        self.0.send_text(env.to_string()).unwrap();
    }
    /// Every text event the client sent so far, skipping frames.
    fn drain(&mut self) -> Vec<(String, Value)> {
        let mut out = Vec::new();
        while let Some(m) = self.0.recv(Duration::from_millis(5)).unwrap() {
            if let Incoming::Text(t) = m {
                let v: Value = serde_json::from_str(&t).unwrap();
                out.push((v["type"].as_str().unwrap().to_string(), v["data"].clone()));
            }
        }
        out
    }
    fn results(&mut self) -> Vec<Value> {
        self.drain()
            .into_iter()
            .filter(|(k, _)| k == "computer.command.results")
            .flat_map(|(_, d)| d["results"].as_array().unwrap().clone())
            .collect()
    }
}

fn session(mode: Mode, pace: Pace) -> (Client<MemTransport>, Brain, FakeHandles) {
    let (client_end, brain_end) = mem_pair();
    let (backends, handles) = fakes::backends(Some(APP));
    let mut cfg = ClientConfig::new("freefall-test/0.1");
    cfg.mode = mode;
    cfg.pace = pace;
    cfg.scope = CaptureScope::Private { display: 1, binding: APP, name: "FixtureApp".into() };
    let mut brain = Brain(brain_end);
    brain.say("session.created", json!({"session": "s_1", "brain": "freefall/0.2"}));
    let mut c = Client::new(cfg, client_end, backends);
    c.pace_pause = PAUSE;
    c.start(Duration::from_secs(1)).unwrap();
    handles.tree.borrow_mut().push(AxNode {
        role: "field".into(),
        title: Some("Name".into()),
        enabled: true,
        owner: Some(APP),
        rect: [600, 300, 80, 30],
        ..Default::default()
    });
    assert!(c.capture_once().unwrap());
    brain.drain();
    (c, brain, handles)
}

fn cmd(id: &str, line: &str, mode: Mode) -> Value {
    json!({"cmd_id": id, "line": line, "frame_seq": 1, "mode": mode.as_str()})
}

const FIVE: [&str; 5] = ["click 640 360", "type \"abc\"", "press return", "wait 10", "click 10 10"];

/// Runs the five steps and returns what was posted, the results and how
/// many pumps it took (the pause never blocks a pump).
fn run_five(pace: Pace) -> (Vec<String>, Vec<Value>, Vec<Duration>) {
    let (mut c, mut brain, h) = session(Mode::Background, pace);
    let gaps = Rc::new(RefCell::new(Vec::new()));
    let g = gaps.clone();
    c.set_sleeper(Box::new(move |d| g.borrow_mut().push(d)));
    let cmds: Vec<Value> = FIVE.iter().enumerate().map(|(i, l)| cmd(&format!("c{i}"), l, Mode::Background)).collect();
    brain.say("computer.commands", json!({ "cmds": cmds }));
    let mut results = Vec::new();
    for _ in 0..200 {
        c.pump(Duration::from_millis(5)).unwrap();
        results.extend(brain.results());
        if results.len() == FIVE.len() {
            break;
        }
    }
    let posted = h.posted.borrow().iter().map(|(_, e)| e.to_string()).collect();
    let gaps = gaps.borrow().clone();
    (posted, results, gaps)
}

#[test]
fn every_pace_runs_the_same_steps_and_only_slow_waits() {
    let (normal, normal_results, normal_gaps) = run_five(Pace::Normal);
    let (slow, slow_results, slow_gaps) = run_five(Pace::Slow);
    assert!(normal_results.iter().chain(&slow_results).all(|r| r["ok"] == json!(true)));
    let ids = |r: &[Value]| r.iter().map(|r| r["cmd_id"].clone()).collect::<Vec<_>>();
    assert_eq!(ids(&normal_results), ids(&slow_results), "same steps, same order");
    // The same input, typed in one piece or a character at a time.
    let joined = |v: &[String]| v.iter().filter(|e| !e.starts_with("unicode")).cloned().collect::<Vec<_>>();
    assert_eq!(joined(&normal), joined(&slow));
    assert_eq!(normal.iter().filter(|e| e.starts_with("unicode")).count(), 1);
    assert_eq!(slow.iter().filter(|e| e.starts_with("unicode")).count(), 3);
    assert!(normal_gaps.is_empty());
    assert_eq!(slow_gaps, [Duration::from_millis(60); 2]);
}

#[test]
fn the_pause_does_not_block_and_the_line_is_checked_after_it() {
    let (mut c, mut brain, h) = session(Mode::Background, Pace::Slow);
    brain.say("computer.commands", json!({"cmds": [cmd("c1", "click 640 360", Mode::Background)]}));
    let started = std::time::Instant::now();
    c.pump(Duration::from_millis(5)).unwrap();
    assert!(started.elapsed() < PAUSE, "the pump came back during the pause");
    assert!(h.posted.borrow().is_empty() && brain.results().is_empty(), "nothing yet");
    // The app changes during the pause: the click is refused, never posted.
    h.tree.borrow_mut()[0].title = Some("Delete everything".into());
    std::thread::sleep(PAUSE);
    c.pump(Duration::from_millis(5)).unwrap();
    let r = brain.results();
    assert_eq!(r[0]["error"], json!("stale_target"));
    assert!(h.posted.borrow().is_empty());
}

fn esc(t: f64) -> UserEvent {
    UserEvent { kind: UserEventKind::KeyDown { escape: true }, tag: 0, t }
}

#[test]
fn esc_twice_during_the_pause_drops_the_line() {
    let (mut c, mut brain, h) = session(Mode::Background, Pace::Slow);
    let mut polls = vec![vec![], vec![], vec![esc(1.0), esc(1.2)]].into_iter();
    c.set_user_monitor(Box::new(move || polls.next().unwrap_or_default()));
    brain.say("computer.commands", json!({"cmds": [cmd("c1", "click 640 360", Mode::Background)]}));
    for _ in 0..3 {
        c.pump(Duration::from_millis(5)).unwrap();
    }
    assert!(c.stopped());
    let r = brain.results();
    assert_eq!(r[0]["error"], json!("bad_command: interrupted by the user"));
    assert!(h.posted.borrow().is_empty());
}

/// Background ignores the person's own input (as the original does): a click
/// in the app between typed pieces does not cut the line short.
#[test]
fn a_click_between_typed_pieces_does_not_stop_a_background_line() {
    let (mut c, mut brain, h) = session(Mode::Background, Pace::Slow);
    let clicked = Rc::new(RefCell::new(false));
    let seen = clicked.clone();
    c.set_user_monitor(Box::new(move || {
        if *seen.borrow() {
            vec![UserEvent { kind: UserEventKind::MouseDown, tag: 0, t: 1.0 }]
        } else {
            vec![]
        }
    }));
    let set = clicked.clone();
    c.set_sleeper(Box::new(move |_| *set.borrow_mut() = true));
    c.pace_pause = Duration::ZERO;
    brain.say("computer.commands", json!({"cmds": [cmd("c1", "type \"secret\"", Mode::Background)]}));
    c.pump(Duration::from_millis(5)).unwrap();
    let typed: String = h
        .posted
        .borrow()
        .iter()
        .filter_map(|(_, e)| match e {
            PlannedEvent::Unicode { text } => Some(text.clone()),
            _ => None,
        })
        .collect();
    assert_eq!(typed, "secret", "the whole line went out");
    assert!(!c.stopped());
    assert!(!brain.drain().iter().any(|(k, _)| k == "computer.input.nack"));
}

#[test]
fn dry_run_and_guide_take_no_pause() {
    for mode in [Mode::DryRun, Mode::Guide] {
        let (mut c, mut brain, h) = session(mode, Pace::Slow);
        c.pace_pause = Duration::from_secs(60);
        brain.say("computer.commands", json!({"cmds": [cmd("c1", "click 640 360", mode)]}));
        c.pump(Duration::from_millis(5)).unwrap();
        assert_eq!(brain.results().len(), 1, "{mode:?}");
        assert!(h.posted.borrow().is_empty());
    }
}

/// One text goes out in pieces, and the website opens after the first.
#[test]
fn a_website_that_is_never_shared_gets_no_more_of_a_text() {
    let (mut c, mut brain, h) = session(Mode::Background, Pace::Slow);
    c.pace_pause = Duration::ZERO;
    let (site, posted) = (h.site.clone(), h.posted.clone());
    c.set_sleeper(Box::new(move |_| {
        if !posted.borrow().is_empty() {
            *site.borrow_mut() = Some("frame held: a website".into());
        }
    }));
    brain.say("computer.commands", json!({"cmds": [cmd("c1", "type \"one two three four five six\"", Mode::Background)]}));
    c.pump(Duration::from_millis(5)).unwrap();
    assert_eq!(h.posted.borrow().len(), 1, "{:?}", h.posted.borrow());
}
