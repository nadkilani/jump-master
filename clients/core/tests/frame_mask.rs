//! Password fields blacked out of frames (#17), Windows privacy holds, and capture
//! following the shared app to another display (#31).
//! A whole session against a scripted brain in memory, with the fake OS
//! backends: nothing on this machine is captured or touched.

use std::time::Duration;

use freefall_client_core::fakes::{self, FakeHandles};
use freefall_client_core::media;
use freefall_client_core::plan::PlannedEvent;
use freefall_client_core::privacy::{CaptureScope, TargetBinding, WindowInfo};
use freefall_client_core::protocol::*;
use freefall_client_core::transport::{Incoming, MemTransport, Transport, mem_pair};
use freefall_client_core::{Client, ClientConfig};
use serde_json::{Value, json};

const APP: TargetBinding = TargetBinding {
    pid: 4242,
    start_time: 1,
};
const T: Duration = Duration::from_millis(200);
/// The fake app's window: [100, 100, 800, 500] on display 1 (1280x800).
const FIELD: [f64; 4] = [140.0, 160.0, 200.0, 24.0];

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
                let (kind, ts, seq, _) = media::decode(&b).unwrap();
                ("media".into(), json!({"kind": kind as u8, "ts": ts, "seq": seq}))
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
    /// Read a frame: its media, its metadata and (Private mode) its table.
    fn frame(&mut self, private: bool) -> Value {
        self.expect("media");
        let meta = self.expect(ev::FRAME_META);
        if private {
            self.expect(ev::AX_ELEMENTS);
        }
        meta
    }
}

fn session(client: &str, mode: Mode, private: bool) -> (Client<MemTransport>, Brain, FakeHandles) {
    let (client_end, brain_end) = mem_pair();
    let (backends, handles) = fakes::backends(private.then_some(APP));
    let mut cfg = ClientConfig::new(client);
    cfg.mode = mode;
    if private {
        cfg.scope = CaptureScope::Private {
            display: 1,
            binding: APP,
            name: "FixtureApp".into(),
        };
    }
    let mut brain = Brain(brain_end);
    brain.say("session.created", json!({"session": "s_1", "brain": "freefall/0.2"}));
    let mut c = Client::new(cfg, client_end, backends);
    c.start(Duration::from_secs(1)).unwrap();
    brain.expect("session.create");
    (c, brain, handles)
}

fn command(brain: &mut Brain, c: &mut Client<MemTransport>, cmds: Value) -> Vec<Value> {
    brain.say("computer.commands", json!({ "cmds": cmds }));
    c.pump(T).unwrap();
    brain.expect("computer.command.results")["results"]
        .as_array()
        .unwrap()
        .clone()
}

fn click(seq: u32, mode: &str) -> Value {
    json!([{"cmd_id": format!("c{seq}"), "line": "click 10 10", "frame_seq": seq, "mode": mode}])
}

#[test]
fn password_fields_reach_the_grab_as_the_mask_on_the_full_screen() {
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::DryRun, false);
    *h.secure.borrow_mut() = vec![FIELD];
    assert!(c.capture_once().unwrap());
    brain.frame(false);
    assert_eq!(*h.masks.borrow(), vec![vec![FIELD]]);
    assert_eq!(*h.secure_reads.borrow(), vec![None], "read once before the grab, no target");
}

#[test]
fn private_frames_mask_the_targets_fields_inside_the_region_only() {
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::DryRun, true);
    // One field in the app's window, one partly over its edge, one far outside the region.
    let edge = [80.0, 300.0, 40.0, 20.0];
    *h.secure.borrow_mut() = vec![FIELD, edge, [1200.0, 700.0, 50.0, 20.0]];
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    assert_eq!(*h.masks.borrow(), vec![vec![FIELD, edge]]);
    assert_eq!(h.secure_reads.borrow()[0], Some(APP), "only the bound app is asked");
}

#[test]
fn windows_waits_for_a_usable_mask_before_grabbing_or_sending() {
    for private in [false, true] {
        let (mut c, mut brain, h) = session("freefall-windows/test", Mode::DryRun, private);
        *h.pointer.borrow_mut() = Some(Point { x: 5.0, y: 5.0 });
        c.hold_report_after = 0.0;
        h.secure_next.borrow_mut().extend([
            Err("provider-specific detail".into()),
            Ok(vec![FIELD, [0.0, 0.0, 0.0, 20.0]]),
            Ok(vec![FIELD, [f64::NAN, 1.0, 5.0, 5.0]]),
            Ok(vec![FIELD]),
        ]);
        for attempt in 0..3 {
            assert!(!c.capture_once().unwrap());
            assert!(c.frames_held().is_some());
            if attempt == 0 {
                let state = brain.expect(ev::CLIENT_STATE);
                assert_eq!(state["frames_held"], "frame held: Windows could not check password field locations");
            }
            assert!(brain.idle());
            assert_eq!(*h.grabs.borrow(), 0);
        }
        assert!(c.log.iter().all(|l| !l.contains("provider-specific detail")));
        assert!(c.capture_once().unwrap());
        assert!(brain.expect(ev::CLIENT_STATE).get("frames_held").is_none());
        assert_eq!(brain.frame(private)["seq"], 1);
        assert_eq!(*h.masks.borrow(), vec![vec![FIELD]]);
        assert!(c.frames_held().is_none());
    }
}

#[test]
fn windows_recheck_waits_for_a_new_observation_after_a_mask_failure() {
    let (mut c, mut brain, h) = session("freefall-windows/test", Mode::Background, true);
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    *h.secure_fail.borrow_mut() = Some("busy".into());
    let refused = command(&mut brain, &mut c, click(1, "background"));
    assert_eq!(refused[0]["error"], "stale_target");
    *h.secure_fail.borrow_mut() = None;
    assert_eq!(command(&mut brain, &mut c, click(1, "background"))[0]["error"], "stale_target");
    assert_eq!(*h.grabs.borrow(), 1);
    assert!(h.posted.borrow().is_empty());
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    assert_eq!(command(&mut brain, &mut c, click(1, "background"))[0]["error"], "stale_target");
    assert!(h.posted.borrow().is_empty());
    assert_eq!(command(&mut brain, &mut c, click(2, "background"))[0]["ok"], true);
}

#[test]
fn a_field_that_cannot_be_checked_never_holds_the_frame() {
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::DryRun, false);
    *h.secure_fail.borrow_mut() = Some("the focused element may be a password field and could not be checked".into());
    assert!(c.capture_once().unwrap(), "sent, as in the original");
    brain.frame(false);
    assert_eq!(c.frames_held(), None);
    assert!(c.log.iter().any(|l| l.starts_with("password fields not checked")), "{:?}", c.log);
    assert_eq!(*h.masks.borrow(), vec![Vec::<[f64; 4]>::new()]);
}

#[test]
fn a_field_with_no_usable_bounds_is_left_out_and_the_rest_masked() {
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::DryRun, false);
    for bad in [[0.0, 0.0, 0.0, 20.0], [f64::NAN, 1.0, 5.0, 5.0]] {
        *h.secure.borrow_mut() = vec![FIELD, bad];
        assert!(c.capture_once().unwrap());
        brain.frame(false);
    }
    assert!(h.masks.borrow().iter().all(|m| *m == vec![FIELD]), "{:?}", h.masks.borrow());
}

#[test]
fn a_field_or_window_that_moves_during_the_grab_drops_no_frame() {
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::DryRun, false);
    let moved = [FIELD[0] + 30.0, FIELD[1], FIELD[2], FIELD[3]];
    h.secure_next.borrow_mut().extend([Ok(vec![FIELD]), Ok(vec![moved])]);
    assert!(c.capture_once().unwrap());
    brain.frame(false);
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::DryRun, true);
    *h.move_during_grab.borrow_mut() = Some(vec![WindowInfo {
        owner: APP,
        rect: [160.0, 100.0, 800.0, 500.0],
        on_screen: true,
    }]);
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    assert!(!c.log.iter().any(|l| l.starts_with("frame dropped")), "{:?}", c.log);
}

#[test]
fn input_goes_on_when_a_field_cannot_be_checked_and_the_recheck_masks_too() {
    let (mut c, mut brain, h) = session("freefall-test/0.1", Mode::Background, true);
    *h.secure.borrow_mut() = vec![FIELD];
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    // A click on that frame: the recheck grabs again with the same mask, so
    // the fresh frame matches and the click goes out.
    let r = command(&mut brain, &mut c, click(1, "background"));
    assert_eq!(r[0]["ok"], true, "{r:?}");
    assert_eq!(h.masks.borrow().len(), 2);
    assert!(h.masks.borrow().iter().all(|m| *m == vec![FIELD]));
    assert!(!h.posted.borrow().is_empty());
}

// --- #31: following the app between displays ---

/// Display 2 at 150% scaling: 2560x1440 physical pixels, to the left of
/// display 1 at a negative origin. Windows coordinates are physical pixels,
/// so one global space holds both displays whatever their scaling.
fn second_display(h: &FakeHandles) {
    h.more_displays.borrow_mut().push(DisplayInfo {
        id: 2,
        origin: [-2560.0, -200.0],
        width_pt: 2560.0,
        height_pt: 1440.0,
        scale: 1.0,
    });
}

fn app_at(rect: [f64; 4]) -> Vec<WindowInfo> {
    vec![WindowInfo {
        owner: APP,
        rect,
        on_screen: true,
    }]
}

fn first_move(posted: &[(Mode, PlannedEvent)]) -> (f64, f64) {
    posted
        .iter()
        .find_map(|(_, e)| match e {
            PlannedEvent::MouseMove { x, y } => Some((*x, *y)),
            _ => None,
        })
        .expect("a pointer event")
}

#[test]
fn a_click_planned_before_the_app_moved_display_never_lands_at_the_old_place() {
    let (mut c, mut brain, h) = session("freefall-windows/0.1", Mode::Background, true);
    second_display(&h);
    assert!(c.capture_once().unwrap());
    assert_eq!(brain.frame(true)["display"], 1);
    // Dragged to display 2 between two steps. Before any new frame, the
    // stale-input recheck from 0.4.0 refuses a click planned on frame 1.
    *h.moved.borrow_mut() = Some(app_at([-2000.0, 0.0, 1200.0, 900.0]));
    let r = command(&mut brain, &mut c, click(1, "background"));
    assert_eq!(r[0]["error"], "stale_target", "{r:?}");
    assert!(h.posted.borrow().is_empty());
    // The next capture follows the app without a new approval.
    assert!(c.capture_once().unwrap());
    let meta = brain.frame(true);
    assert_eq!(meta["display"], 2);
    assert_eq!(meta["region"], json!([-2008.0, -8.0, 1216.0, 916.0]));
    assert!(c.log.iter().any(|l| l == "the shared app moved from display 1 to display 2"));
    // Frame 1 stays refused; frame 2 maps onto display 2.
    let r = command(&mut brain, &mut c, click(1, "background"));
    assert_eq!(r[0]["error"], "stale_target");
    assert!(h.posted.borrow().is_empty());
    let r = command(&mut brain, &mut c, click(2, "background"));
    assert_eq!(r[0]["ok"], true, "{r:?}");
    let (x, y) = first_move(&h.posted.borrow());
    assert!((-2008.0..-792.0).contains(&x) && (-8.0..908.0).contains(&y), "{x} {y}");
}

#[test]
fn an_element_table_from_the_old_display_is_stale() {
    let (mut c, mut brain, h) = session("freefall-windows/0.1", Mode::Background, true);
    second_display(&h);
    h.tree.borrow_mut().push(freefall_client_core::privacy::AxNode {
        role: "button".into(),
        title: Some("Send".into()),
        enabled: true,
        owner: Some(APP),
        rect: [600, 300, 80, 30],
        ..Default::default()
    });
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    *h.moved.borrow_mut() = Some(app_at([-2000.0, 0.0, 1200.0, 900.0]));
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    let r = command(
        &mut brain,
        &mut c,
        json!([{"cmd_id": "e", "line": "press #1", "frame_seq": 1, "mode": "background",
                "element": {"table": "t1", "n": 1}}]),
    );
    assert_eq!(r[0]["error"], "stale_target", "{r:?}");
    assert!(h.acted.borrow().is_empty());
}

#[test]
fn an_app_split_across_displays_pauses_with_a_reason() {
    let (mut c, mut brain, h) = session("freefall-windows/0.1", Mode::Background, true);
    second_display(&h);
    *h.pointer.borrow_mut() = Some(Point { x: 5.0, y: 5.0 });
    c.hold_report_after = 0.0;
    assert!(c.capture_once().unwrap());
    brain.frame(true);
    let posted = h.posted.borrow().len();
    // Half on each display.
    *h.moved.borrow_mut() = Some(app_at([-500.0, 100.0, 1000.0, 500.0]));
    assert!(!c.capture_once().unwrap());
    let state = brain.expect(ev::CLIENT_STATE);
    let why = state["frames_held"].as_str().unwrap();
    assert!(why.contains("split across displays"), "{why}");
    assert_eq!(*h.grabs.borrow(), 1, "no pixel captured while split");
    let r = command(&mut brain, &mut c, click(1, "background"));
    assert_eq!(r[0]["error"], "stale_target");
    assert_eq!(h.posted.borrow().len(), posted);
    // Moved onto display 1 again: frames resume there.
    *h.moved.borrow_mut() = Some(app_at([100.0, 100.0, 800.0, 500.0]));
    assert!(c.capture_once().unwrap());
    assert!(brain.expect(ev::CLIENT_STATE).get("frames_held").is_none());
    assert_eq!(brain.frame(true)["display"], 1);
}

#[test]
fn unplugging_the_display_the_app_is_on_follows_it_to_where_windows_put_it() {
    let (mut c, mut brain, h) = session("freefall-windows/0.1", Mode::DryRun, true);
    second_display(&h);
    *h.moved.borrow_mut() = Some(app_at([-2000.0, 0.0, 1200.0, 900.0]));
    assert!(c.capture_once().unwrap());
    assert_eq!(brain.frame(true)["display"], 2);
    // Display 2 is unplugged; Windows moves the window onto display 1.
    h.more_displays.borrow_mut().clear();
    *h.moved.borrow_mut() = Some(app_at([50.0, 40.0, 1000.0, 700.0]));
    assert!(c.capture_once().unwrap());
    let meta = brain.frame(true);
    assert_eq!(meta["display"], 1);
    assert_eq!(meta["region"], json!([42.0, 32.0, 1016.0, 716.0]));
}

#[test]
fn other_clients_keep_their_one_display() {
    // Linux knows one display per session: no following.
    let (mut c, mut brain, h) = session("freefall-linux/0.1", Mode::DryRun, true);
    second_display(&h);
    *h.moved.borrow_mut() = Some(app_at([-2000.0, 0.0, 1200.0, 900.0]));
    assert!(!c.capture_once().unwrap());
    assert!(brain.idle());
    assert!(c.log.iter().any(|l| l == "no frame: NoTargetWindow"), "{:?}", c.log);
}
