//! The client against the real Python brain with the scripted fake model
//! (`fake:demo`), over a loopback WebSocket. Fake OS backends: nothing on
//! this machine is captured or touched.
//!
//! Runs when FREEFALL_PYTHON points at a Python with the brain installed
//! (`make test-clients` sets it); skipped otherwise.

use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

use freefall_client_core::fakes;
use freefall_client_core::privacy::{AxNode, CaptureScope, TargetBinding};
use freefall_client_core::protocol::{BrainEvent, Mode};
use freefall_client_core::safety::ConfirmPolicy;
use freefall_client_core::transport::WsTransport;
use freefall_client_core::{Client, ClientConfig};

/// The brain lets one agent act at a time on this computer (a lock file in
/// the home folder): tests that act in Background take turns.
static ACTING: std::sync::Mutex<()> = std::sync::Mutex::new(());

const APP: TargetBinding = TargetBinding {
    pid: 4242,
    start_time: 1,
};

struct FakeBrain {
    child: Child,
    url: String,
}

impl Drop for FakeBrain {
    fn drop(&mut self) {
        drop(self.child.stdin.take()); // the script exits when stdin closes
        let deadline = Instant::now() + Duration::from_secs(3);
        while Instant::now() < deadline {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn repo() -> PathBuf {
    // No canonicalize: on Windows it yields a \\?\ path some tools reject.
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..").join("..")
}

fn brain() -> Option<FakeBrain> {
    brain_with("fake:demo", None)
}

/// The fake brain with `provider`; `script` (one reply per turn, as
/// FREEFALL_FAKE_SCRIPT_FILE reads it) is what a `fake:` model other than
/// the demo says.
fn brain_with(provider: &str, script: Option<(&str, &str)>) -> Option<FakeBrain> {
    let Ok(python) = std::env::var("FREEFALL_PYTHON") else {
        eprintln!("skipped: set FREEFALL_PYTHON to a Python with the brain installed");
        return None;
    };
    let root = repo();
    let data = root.join(".scratch/fake-brain");
    std::fs::create_dir_all(&data).unwrap();
    let mut command = Command::new(python);
    if let Some((name, text)) = script {
        let file = data.join(name);
        std::fs::write(&file, text).unwrap();
        command.env("FREEFALL_FAKE_SCRIPT_FILE", file);
    }
    let mut child = command
        .arg(root.join("clients/scripts/fake_brain.py"))
        .arg("--provider")
        .arg(provider)
        .arg("--data-dir")
        .arg(&data)
        .current_dir(&root)
        .env_remove("OPENAI_API_KEY")
        .env_remove("ANTHROPIC_API_KEY")
        .env_remove("GEMINI_API_KEY")
        .env_remove("OPENROUTER_API_KEY")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .expect("start the fake brain");
    let mut line = String::new();
    BufReader::new(child.stdout.take().unwrap())
        .read_line(&mut line)
        .unwrap();
    let port = line
        .trim()
        .strip_prefix("PORT ")
        .unwrap_or_else(|| panic!("fake brain said {line:?}"));
    Some(FakeBrain {
        child,
        url: format!("ws://127.0.0.1:{port}/v1/session"),
    })
}

fn run_demo(c: &mut Client<WsTransport>) {
    c.capture_once().unwrap();
    c.send_text("show me a dry run").unwrap();
    let deadline = Instant::now() + Duration::from_secs(20);
    let mut last = Instant::now();
    while Instant::now() < deadline {
        if let Some(BrainEvent::TaskUpdated(t)) = c.pump(Duration::from_millis(100)).unwrap()
            && t.state == "done"
        {
            return;
        }
        if last.elapsed() > Duration::from_millis(500) {
            c.capture_once().unwrap();
            last = Instant::now();
        }
    }
    panic!("task did not finish: results {:?} log {:?}", c.results, c.log);
}

#[test]
fn dry_run_demo_with_the_real_brain_posts_nothing() {
    let Some(b) = brain() else { return };
    let (backends, h) = fakes::backends(None);
    let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(ClientConfig::new("freefall-test/0.1"), t, backends);
    let created = c.start(Duration::from_secs(5)).unwrap();
    assert_eq!(created.brain, "freefall/0.2");
    run_demo(&mut c);
    let lines: Vec<&str> = c.results.iter().map(|r| r.cmd_id.as_str()).collect();
    assert!(c.results.len() >= 4, "{lines:?}");
    assert!(c.results.iter().all(|r| r.ok), "{:?}", c.results);
    let click = c.results.iter().find(|r| {
        r.observed
            .as_ref()
            .is_some_and(|o| o["planned"].to_string().contains("mouse_down"))
    });
    assert!(click.is_some(), "the demo click was planned: {:?}", c.results);
    assert!(c.said.iter().any(|s| s.contains("This is a demo") && s.contains("click and type nothing")), "{:?}", c.said);
    assert!(h.posted.borrow().is_empty(), "dry-run posts nothing");
}

#[test]
fn runner_distinguishes_a_connection_check_from_an_unfinished_request() {
    use freefall_client_core::runner::{Args, parse_args, run};

    let Some(b) = brain() else { return };
    let mut args = parse_args(&["--fake".into(), "--brain".into(), b.url.clone()]).unwrap();
    let request = |args: &Args| run("freefall-test/0.1", args, fakes::backends(None).0);
    args.seconds = 0;
    assert!(request(&args).is_ok());
    args.text = Some("show me a dry run".into());
    assert_eq!(request(&args).unwrap_err(), "timed out before the task ended");

    // A typed click has no pointer. The brain stops this instant task before it can act.
    args.text = Some("click".into());
    args.seconds = 5;
    assert_eq!(request(&args).unwrap_err(), "task stopped");
}

#[test]
fn a_bare_run_says_it_was_a_connection_check() {
    // No --text used to print only the session line and exit 0 (#793), and
    // then still sent one frame (the original project's 0.3.0 release).
    let Some(b) = brain() else { return };
    let args: Vec<String> = ["--fake", "--brain", &b.url].iter().map(|s| s.to_string()).collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    let (backends, h) = fakes::backends(None);
    let out = freefall_client_core::runner::run("freefall-test/0.1", &a, backends).unwrap();
    assert!(
        out.iter().any(|l| l == freefall_client_core::runner::NO_SCREEN_SENT),
        "{out:?}"
    );
    // No request, no frame: nothing was captured.
    assert_eq!(*h.grabs.borrow(), 0, "{out:?}");
    assert!(!out.iter().any(|l| l.starts_with("capture")), "{out:?}");
}

#[test]
fn a_refused_first_capture_leaves_a_line() {
    // Private mode with no window of the bound app: the run used to exit 0
    // and say nothing (#793).
    let Some(b) = brain_with("fake:quick", Some(("quick.txt", "done \"nothing to do\"\n"))) else {
        return;
    };
    let args: Vec<String> = [
        "--fake", "--brain", &b.url, "--private", "FakeApp", "--text", "hi", "--seconds", "5",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    // backends(None): the bound app has no window, so the plan refuses. The
    // task itself may end either way; its lines are printed.
    let mut out = Vec::new();
    let _ = freefall_client_core::runner::run_with_output(
        "freefall-test/0.1",
        &a,
        fakes::backends(None).0,
        freefall_client_core::runner::RunHooks::fake(),
        |l| out.push(l),
    );
    assert!(out.iter().any(|l| l == "first capture sent no frame"), "{out:?}");
    assert!(out.iter().any(|l| l == "capture: no frame: NoTargetWindow"), "{out:?}");
}

#[test]
fn a_window_that_moves_during_the_first_grab_still_sends_the_first_frame() {
    // As in the original, a frame is not dropped because the shared app's
    // window moved while it was captured: the request starts with a frame.
    use freefall_client_core::privacy::WindowInfo;
    use freefall_client_core::runner::FAKE_TARGET;
    let Some(b) = brain_with("fake:quick", Some(("quick-moved.txt", "done \"nothing to do\"\n"))) else {
        return;
    };
    let args: Vec<String> = [
        "--fake", "--brain", &b.url, "--private", "FakeApp", "--text", "hi", "--seconds", "5",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    let (backends, h) = fakes::backends(Some(FAKE_TARGET));
    *h.move_during_grab.borrow_mut() = Some(vec![WindowInfo {
        owner: FAKE_TARGET,
        rect: [160.0, 100.0, 800.0, 500.0],
        on_screen: true,
    }]);
    let out = freefall_client_core::runner::run("freefall-test/0.1", &a, backends).unwrap();
    assert!(!out.iter().any(|l| l.contains("frame dropped")), "{out:?}");
    assert!(!out.iter().any(|l| l == "first capture sent no frame"), "{out:?}");
    assert!(*h.grabs.borrow() >= 1, "{out:?}");
}

#[test]
fn runner_takes_the_largest_seconds_without_overflowing() {
    // --seconds is a budget, not a deadline added to Instant::now().
    let Some(b) = brain() else { return };
    let args: Vec<String> = ["--fake", "--brain", &b.url, "--text", "show me a dry run"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    let mut a = freefall_client_core::runner::parse_args(&args).unwrap();
    a.seconds = u64::MAX;
    let out = freefall_client_core::runner::run("freefall-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(out.iter().any(|l| l.starts_with("say: ")), "{out:?}");
}

#[test]
fn the_binaries_runner_finishes_the_demo() {
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    let out = freefall_client_core::runner::run("freefall-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(out[0].starts_with("session s_"), "{out:?}");
    assert!(out.iter().any(|l| l.starts_with("say: ")), "{out:?}");
    assert!(
        !out.iter().any(|l| l.contains("ok=false") || l.contains("timed out")),
        "{out:?}"
    );
}

#[test]
fn the_runner_stops_on_escape_twice_from_the_monitor() {
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    // The user presses Esc twice on the monitor's second poll.
    let mut polls = 0;
    let esc = |t| freefall_client_core::safety::UserEvent {
        kind: freefall_client_core::safety::UserEventKind::KeyDown { escape: true },
        tag: 0,
        t,
    };
    let hooks = freefall_client_core::runner::RunHooks {
        target: freefall_client_core::runner::FAKE_TARGET,
        user_events: Box::new(move || {
            polls += 1;
            if polls == 2 { vec![esc(1.0), esc(1.3)] } else { vec![] }
        }),
    };
    let out = freefall_client_core::runner::run_with("freefall-test/0.1", &a, fakes::backends(None).0, hooks).unwrap();
    assert!(out.iter().any(|l| l == "stopped: Esc pressed twice"), "{out:?}");
    assert!(!out.iter().any(|l| l.contains("timed out")), "{out:?}");
}

#[test]
fn the_runner_fails_when_the_input_monitor_is_lost() {
    use freefall_client_core::safety::{MONITOR_LOST, MONITOR_LOST_TAG, UserEvent, UserEventKind};
    let Some(b) = brain() else { return };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--text",
        "show me a dry run",
        "--seconds",
        "20",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    // The hooks are lost on the monitor's second poll (what Windows posts).
    let mut polls = 0;
    let lost = |t| UserEvent {
        kind: UserEventKind::KeyDown { escape: true },
        tag: MONITOR_LOST_TAG,
        t,
    };
    let hooks = freefall_client_core::runner::RunHooks {
        target: freefall_client_core::runner::FAKE_TARGET,
        user_events: Box::new(move || {
            polls += 1;
            if polls == 2 {
                vec![lost(1.0), lost(1.01)]
            } else {
                vec![]
            }
        }),
    };
    // Stopped everything, and failed: the binaries exit 1 with this on stderr.
    let mut out = Vec::new();
    let r = freefall_client_core::runner::run_with_output(
        "freefall-test/0.1",
        &a,
        fakes::backends(None).0,
        hooks,
        |line| out.push(line),
    );
    assert_eq!(r, Err(MONITOR_LOST.to_string()), "{out:?}");
    assert!(out.iter().any(|l| *l == format!("stopped: {MONITOR_LOST}")), "{out:?}");
}

#[test]
fn private_background_demo_with_the_real_brain_stays_on_the_target() {
    let _turn = ACTING.lock().unwrap_or_else(|e| e.into_inner());
    let Some(b) = brain() else { return };
    let (backends, h) = fakes::backends(Some(APP));
    h.tree.borrow_mut().push(AxNode {
        role: "button".into(),
        title: Some("Search".into()),
        enabled: true,
        owner: Some(APP),
        rect: [600, 300, 80, 30],
        ..Default::default()
    });
    // The text field the demo clicks before it types.
    h.tree.borrow_mut().push(AxNode {
        role: "field".into(),
        title: Some("Message".into()),
        enabled: true,
        owner: Some(APP),
        rect: [540, 340, 200, 40],
        ..Default::default()
    });
    let mut cfg = ClientConfig::new("freefall-test/0.1");
    cfg.mode = Mode::Background;
    cfg.scope = CaptureScope::Private {
        display: 1,
        binding: APP,
        name: "FixtureApp".into(),
    };
    // This client reports no keyboard focus and cannot approve (Deny). The
    // demo clicks the text field under (640, 360) and types a phrase with
    // spaces: the click names the focus (a "field"), so nothing asks.
    assert_eq!(cfg.confirm, ConfirmPolicy::Deny);
    let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
    let mut c = Client::new(cfg, t, backends);
    c.start(Duration::from_secs(5)).unwrap();
    run_demo(&mut c);
    assert!(!c.log.iter().any(|l| l.starts_with("confirm ")), "{:?}", c.log);
    assert!(c.results.iter().all(|r| r.ok), "{:?}", c.results);
    let posted = h.posted.borrow();
    assert!(!posted.is_empty(), "background input went to the fake target");
    assert!(posted.iter().all(|(m, _)| *m == Mode::Background));
    assert!(h.ax_reads.borrow().iter().all(|r| *r == APP));
    assert!(!c.log.iter().any(|l| l.starts_with("brain error")), "{:?}", c.log);
}

#[test]
fn the_runner_waits_for_its_own_request_past_task_done_lines() {
    // The planner marks its own task done and finishes a task it added
    // before its last lines run. The run used to end at the first task.updated
    // "done", so the PC reported the task finished with lines still to run.
    let script = concat!(
        "say \"first part\"\n",
        "task done 1\n",
        "task add \"side job\"\n",
        "task done 2\n",
        "wait 1500\n",
        "say \"second part\"\n",
        "done \"both parts\"\n",
    );
    let Some(b) = brain_with("fake:early-done", Some(("early-done.txt", script))) else {
        return;
    };
    let args: Vec<String> = ["--fake", "--brain", &b.url, "--text", "two parts", "--seconds", "20"]
        .iter()
        .map(|s| s.to_string())
        .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    let start = Instant::now();
    let out = freefall_client_core::runner::run("freefall-test/0.1", &a, fakes::backends(None).0).unwrap();
    assert!(out.iter().any(|l| l == "say: second part"), "{out:?}");
    assert!(!out.iter().any(|l| l.contains("ok=false")), "{out:?}");
    // It ends when the request ends, not when the budget runs out.
    assert!(start.elapsed() < Duration::from_secs(10), "{:?}", start.elapsed());
}

#[test]
fn the_runner_ends_promptly_when_its_request_fails() {
    // A planner that keeps opening an app outside the shared one: the client
    // refuses each time, the brain stops the task after its retries, and the
    // run fails at once instead of waiting out --seconds.
    let script = "open \"Elsewhere\"\ndone \"opened\"\n";
    let Some(b) = brain_with("fake:refused", Some(("refused.txt", script))) else {
        return;
    };
    let args: Vec<String> = [
        "--fake",
        "--brain",
        &b.url,
        "--private",
        "FakeApp",
        "--text",
        "open another app",
        "--seconds",
        "60",
    ]
    .iter()
    .map(|s| s.to_string())
    .collect();
    let a = freefall_client_core::runner::parse_args(&args).unwrap();
    let start = Instant::now();
    let backends = fakes::backends(Some(freefall_client_core::runner::FAKE_TARGET)).0;
    let err = freefall_client_core::runner::run("freefall-test/0.1", &a, backends).unwrap_err();
    assert_eq!(err, "task stopped");
    assert!(start.elapsed() < Duration::from_secs(30), "{:?}", start.elapsed());
}

#[test]
fn an_ok_in_a_delete_dialog_asks_the_real_brain_first() {
    // The element table names the dialog an element sits in (the original
    // project's 0.3.0 release): the brain's gate reads OK under "Delete
    // report? ... cannot be undone." as a delete and asks first. The same OK
    // outside a dialog does not ask. This client cannot approve (Deny).
    let _turn = ACTING.lock().unwrap_or_else(|e| e.into_inner());
    for in_dialog in [true, false] {
        let name = if in_dialog { "dialog-ok.txt" } else { "plain-ok.txt" };
        let Some(b) = brain_with("fake:dialog", Some((name, "click #2\ndone \"clicked\"\n"))) else {
            return;
        };
        let (backends, h) = fakes::backends(Some(APP));
        let node = |role: &str, title: &str, rect: [i64; 4]| AxNode {
            role: role.into(),
            title: Some(title.into()),
            enabled: true,
            owner: Some(APP),
            rect,
            ..Default::default()
        };
        let mut dialog = node("window", "Delete report?", [400, 300, 500, 300]);
        dialog.dialog = in_dialog;
        dialog.children = vec![
            node("text", "Report 12 will be deleted. This cannot be undone.", [420, 340, 400, 30]),
            node("button", "OK", [600, 500, 80, 30]),
        ];
        h.tree.borrow_mut().push(node("button", "New report", [10, 10, 100, 30]));
        h.tree.borrow_mut().push(dialog);
        let mut cfg = ClientConfig::new("freefall-test/0.1");
        cfg.mode = Mode::Background;
        cfg.scope = CaptureScope::Private {
            display: 1,
            binding: APP,
            name: "FixtureApp".into(),
        };
        let t = WsTransport::connect(&b.url, Duration::from_secs(5)).unwrap();
        let mut c = Client::new(cfg, t, backends);
        c.start(Duration::from_secs(5)).unwrap();
        c.capture_once().unwrap();
        c.send_text("delete the report").unwrap();
        let deadline = Instant::now() + Duration::from_secs(20);
        let mut ended = false;
        while Instant::now() < deadline && !ended {
            if let Some(BrainEvent::TaskUpdated(t)) = c.pump(Duration::from_millis(100)).unwrap() {
                ended = matches!(t.state.as_str(), "done" | "stopped" | "failed");
            }
        }
        let asked = c.log.iter().any(|l| l.starts_with("confirm "));
        assert_eq!(asked, in_dialog, "in a dialog: {in_dialog}; log {:?}", c.log);
        if in_dialog {
            assert!(h.posted.borrow().is_empty(), "the declined click posted nothing");
            assert!(!c.results.iter().any(|r| r.ok), "{:?}", c.results);
        }
    }
}
