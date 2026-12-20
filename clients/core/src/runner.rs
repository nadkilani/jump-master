//! The command line both client binaries share.
//!
//! ```text
//! freefall-windows --fake [--brain ws://127.0.0.1:8765/v1/session] [--text "..."]
//!                  [--mode dry-run|guide|background|drive] [--private NAME] [--seconds N]
//!                  [--live] [--desktop | --display N] [--ui-pid N]
//! ```
//!
//! Dry-run is the default. Drive acts with the real pointer and keyboard,
//! on one app (`--private`) or anywhere on the screen. `--live` serves a Live
//! session: no request text is needed, frames and commands go on until the
//! brain says Live is off, Esc twice, `--seconds` or the brain closes. `--fake` uses the fake backends (fixture frame,
//! scripted accessibility tree, input recorder): nothing on this machine is
//! captured or touched. Without `--fake` the OS backends are used once they
//! exist. A headless client denies every confirmation.

use std::time::{Duration, Instant};

use crate::backend::Backends;
use crate::fakes;
use crate::pace::Pace;
use crate::privacy::{CaptureScope, TargetBinding, private_display};
use crate::protocol::{BrainEvent, DEFAULT_BRAIN_URL, DisplayInfo, Mode};
use crate::safety::MONITOR_LOST;
use crate::session::{Client, ClientConfig, MIN_REFRESH, QueryRefresh, UserMonitor};
use crate::transport::{Transport, WsTransport};

#[derive(Debug, Clone, PartialEq)]
pub struct Args {
    pub brain: String,
    pub text: Option<String>,
    pub mode: Mode,
    pub private: Option<String>,
    pub fake: bool,
    pub seconds: u64,
    /// `--marks`: advertise `draw.marks` (the Jump Master app draws Guide marks).
    pub marks: bool,
    /// `--exclude-app NAME`, repeatable: programs whose windows are blacked
    /// out of full-screen frames and that Private mode never binds (Windows).
    pub exclude_apps: Vec<String>,
    /// `--pace-slow`: a pause before each step and typing you can follow (#14).
    pub pace: Pace,
    /// `--open`: `open` lines may start an app or show a folder or link the
    /// person approved (#18; the Jump Master worker reviews each one first).
    pub open: bool,
    /// `--routines`: advertise `routines` (the Jump Master app saves and runs
    /// routines of the bound app, issue 41). Needs `--private`.
    pub routines: bool,
    /// `--display N`: share this whole display instead of display 1 (#23).
    /// It is pinned for the run: if it goes away, capture stops, never moving
    /// to another display. Not with `--private`.
    pub display: Option<u32>,
    /// `--display-bounds X,Y,W,H`: where display N was when the person chose
    /// it (physical pixels). A layout that changed since refuses the run.
    pub display_bounds: Option<[f64; 4]>,
    /// `--live`: serve a Live session (frames out, commands in) until the
    /// brain reports Live off, Esc twice, `--seconds` (no limit when not
    /// given) or the brain closes. `--text`, when given, is sent once first.
    pub live: bool,
    /// `--desktop`: the whole desktop. Each frame shows the display that
    /// holds the window in front, chosen again for every frame. Not with
    /// `--display` or `--private`.
    pub desktop: bool,
    /// `--ui-pid N`: the Jump Master app's process. Clicks and keys on its
    /// windows are never a takeover (Esc there still counts toward Esc twice).
    pub ui_pid: Option<u32>,
    /// `--desk ws://127.0.0.1:PORT/devtools/browser/ID`: the session is bound
    /// to a browser of its own instead of an app on the person's screen (the
    /// Windows client's `desk`). Background mode only; it stands in for
    /// `--private`, and the session knows the browser as "desk".
    pub desk: Option<String>,
}

const CLIENT_FLAGS: &[&str] = &[
    "--brain",
    "--text",
    "--mode",
    "--private",
    "--seconds",
    "--fake",
    "--marks",
    "--exclude-app",
    "--pace-slow",
    "--open",
    "--routines",
    "--display",
    "--display-bounds",
    "--live",
    "--desktop",
    "--ui-pid",
    "--desk",
    "--help",
    "-h",
];

pub fn parse_args(args: &[String]) -> Result<Args, String> {
    let mut a = Args {
        brain: DEFAULT_BRAIN_URL.into(),
        text: None,
        mode: Mode::DryRun,
        private: None,
        fake: false,
        seconds: 30,
        marks: false,
        exclude_apps: Vec::new(),
        pace: Pace::Normal,
        open: false,
        routines: false,
        display: None,
        display_bounds: None,
        live: false,
        desktop: false,
        ui_pid: None,
        desk: None,
    };
    let mut seconds_given = false;
    let mut it = args.iter();
    while let Some(flag) = it.next() {
        // A missing value must never consume --fake and select the real desktop.
        let mut value = || {
            it.next()
                .filter(|v| !CLIENT_FLAGS.contains(&v.as_str()))
                .cloned()
                .ok_or_else(|| format!("{flag} needs a value"))
        };
        match flag.as_str() {
            "--brain" => a.brain = value()?,
            "--text" => a.text = Some(value()?),
            "--mode" => a.mode = Mode::parse(&value()?).ok_or("mode is dry-run, background, guide or drive")?,
            "--private" => a.private = Some(value()?),
            "--seconds" => {
                a.seconds = value()?.parse().map_err(|_| "seconds must be a number")?;
                seconds_given = true;
            }
            "--fake" => a.fake = true,
            "--marks" => a.marks = true,
            "--exclude-app" => {
                let name = value()?;
                let name = name.trim();
                if name.is_empty() || name.len() > 64 || name.chars().any(|c| c.is_control()) {
                    return Err("--exclude-app needs a program name".into());
                }
                // A repeated name is a mistake upstream, never silently merged.
                if a.exclude_apps.iter().any(|n| n.eq_ignore_ascii_case(name)) {
                    return Err(format!("--exclude-app {name} is given twice"));
                }
                a.exclude_apps.push(name.to_string());
            }
            "--pace-slow" => a.pace = Pace::Slow,
            "--open" => a.open = true,
            "--routines" => a.routines = true,
            "--display" => {
                let n = value()?;
                if a.display.is_some() {
                    return Err("--display is given twice".into());
                }
                a.display = Some(parse_display(&n).ok_or("--display needs a display number from 1 to 16")?);
            }
            "--display-bounds" => {
                let b = value()?;
                if a.display_bounds.is_some() {
                    return Err("--display-bounds is given twice".into());
                }
                a.display_bounds = Some(parse_bounds(&b).ok_or("--display-bounds needs X,Y,W,H in pixels")?);
            }
            "--live" => a.live = true,
            "--desktop" => a.desktop = true,
            "--ui-pid" => {
                let n = value()?;
                if a.ui_pid.is_some() {
                    return Err("--ui-pid is given twice".into());
                }
                let pid = (!n.is_empty() && n.len() <= 10 && n.bytes().all(|b| b.is_ascii_digit()))
                    .then(|| n.parse::<u32>().ok())
                    .flatten()
                    .filter(|p| *p != 0);
                a.ui_pid = Some(pid.ok_or("--ui-pid needs a process id")?);
            }
            "--desk" => {
                if a.desk.is_some() {
                    return Err("--desk is given twice".into());
                }
                a.desk = Some(value()?);
            }
            "--help" | "-h" => return Err(USAGE.into()),
            other => return Err(format!("unknown argument {other}\n{USAGE}")),
        }
    }
    // A desk is the one thing the session is bound to: its own browser, never
    // an app, a display or the desktop of the person as well.
    if a.desk.is_some() {
        if a.mode != Mode::Background {
            return Err("--desk needs --mode background".into());
        }
        if a.private.is_some() || a.display.is_some() || a.desktop || a.fake || a.live || a.routines {
            return Err(
                "--desk binds the session to its own browser: it cannot go with --private, --display, --desktop, --fake, --live or --routines"
                    .into(),
            );
        }
        a.private = Some("desk".into());
    }
    // Background acts only on a bound app, and only --private binds one: a full
    // screen session would answer every acting line with no_target_app (#1155).
    if a.mode == Mode::Background && a.private.is_none() {
        return Err("background mode acts on one app: add --private APP, for example --private notepad".into());
    }
    // Marks are Guide's: in an acting mode the app draws nothing.
    if a.marks && a.mode != Mode::Guide {
        return Err("--marks needs --mode guide".into());
    }
    // Opening acts on the person's desktop: in Background (without bringing
    // the app forward) or in Drive (where it comes to the front).
    if a.open && !matches!(a.mode, Mode::Background | Mode::Drive) {
        return Err("--open needs --mode background or --mode drive".into());
    }
    // A routine is tied to the one app it was recorded in.
    if a.routines && a.private.is_none() {
        return Err("--routines needs --private APP".into());
    }
    // One display, or one app: never both.
    if a.display.is_some() && a.private.is_some() {
        return Err("--display shares a whole display: it cannot go with --private".into());
    }
    if a.desktop && a.private.is_some() {
        return Err("--desktop shares the whole desktop: it cannot go with --private".into());
    }
    if a.desktop && a.display.is_some() {
        return Err("--desktop follows the window in front: it cannot go with --display".into());
    }
    if a.display_bounds.is_some() && a.display.is_none() {
        return Err("--display-bounds needs --display".into());
    }
    if a.text.as_ref().is_some_and(|text| text.trim().is_empty()) {
        return Err("--text needs a non-empty request".into());
    }
    // A Live session runs until Live goes off; a time limit only when asked.
    if a.live && !seconds_given {
        a.seconds = u64::MAX;
    }
    Ok(a)
}

pub const USAGE: &str =
    "usage: --fake [--brain URL] [--text TEXT] [--live] [--mode dry-run|guide|background|drive] [--private NAME] [--seconds N] [--marks] [--exclude-app NAME]... [--pace-slow] [--open] [--routines] [--desktop | --display N [--display-bounds X,Y,W,H]] [--ui-pid N] [--desk ws://127.0.0.1:PORT/devtools/browser/ID]";

/// A display number for `--display`: 1 to 16, digits only.
fn parse_display(s: &str) -> Option<u32> {
    if s.is_empty() || s.len() > 2 || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok().filter(|n| (1..=16).contains(n))
}

/// `X,Y,W,H` for `--display-bounds`: whole pixels, a positive size.
fn parse_bounds(s: &str) -> Option<[f64; 4]> {
    let parts: Vec<&str> = s.split(',').collect();
    if parts.len() != 4 {
        return None;
    }
    let mut out = [0.0; 4];
    for (slot, part) in out.iter_mut().zip(&parts) {
        let digits = part.strip_prefix('-').unwrap_or(part);
        if digits.is_empty() || digits.len() > 6 || !digits.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        *slot = part.parse::<i64>().ok()? as f64;
    }
    (out[2] > 0.0 && out[3] > 0.0).then_some(out)
}

/// The display `--display N` shares: it must be connected now and, when the
/// person's choice said where it was, still be there with the same size. A
/// layout that changed between the choice and the start refuses the run, so
/// what is shared is always the display the person approved.
pub fn chosen_display(displays: &[DisplayInfo], n: u32, approved: Option<[f64; 4]>) -> Result<u32, String> {
    let Some(d) = displays.iter().find(|d| d.id == n) else {
        return Err(format!("Display {n} is not connected. Choose a display again."));
    };
    if let Some(b) = approved {
        let now = [d.origin[0], d.origin[1], d.width_pt, d.height_pt];
        if now.iter().zip(b).any(|(x, y)| (x - y).abs() > 0.5) {
            return Err(format!("The displays changed since you chose display {n}. Choose a display again."));
        }
    }
    Ok(n)
}

/// The fake app instance `--private` binds to in fake runs.
pub const FAKE_TARGET: TargetBinding = TargetBinding {
    pid: 4242,
    start_time: 1,
};
/// What a run without `--text` prints: it captured nothing.
pub const NO_SCREEN_SENT: &str = "connected, no screen sent (no --text: connection check only)";
const TASK_TIMEOUT: &str = "timed out before the task ended";
/// More tries for the first frame when it was dropped or held, and the wait
/// between them.
const FIRST_FRAME_RETRIES: u32 = 4;
const FIRST_FRAME_PAUSE: Duration = Duration::from_millis(60);

/// The binaries' exit code for a run: 0 when the task finished (or there was
/// no task, only a connection check), 1 with the reason on stderr otherwise.
/// Lines already went to stdout, so a failed task still shows its results.
pub fn exit_code(result: Result<(), String>) -> i32 {
    match result {
        Ok(()) => 0,
        Err(e) => {
            eprintln!("error: {e}");
            1
        }
    }
}

pub fn main(client_name: &str, real: fn() -> Result<Backends, String>) -> i32 {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let a = match parse_args(&args) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("{e}");
            return 2;
        }
    };
    let backends = if a.fake {
        fakes::backends(a.private.as_ref().map(|_| FAKE_TARGET)).0
    } else {
        match real() {
            Ok(b) => b,
            Err(e) => {
                eprintln!("{e}");
                return 2;
            }
        }
    };
    exit_code(run_with_output(client_name, &a, backends, RunHooks::fake(), |line| {
        println!("{line}")
    }))
}

/// What an OS binary adds to [`run`]: the real Private-mode target and the
/// user-input monitor (low-level hooks on Windows).
pub struct RunHooks {
    /// The app instance `--private NAME` binds to.
    pub target: TargetBinding,
    /// User input from the OS monitor. The session owns it and polls it
    /// between brain messages and before every command (Esc twice stops
    /// everything, other input takes over).
    pub user_events: UserMonitor,
}

impl RunHooks {
    /// The hooks of a `--fake` run: the fake target and no user input.
    pub fn fake() -> Self {
        RunHooks {
            target: FAKE_TARGET,
            user_events: Box::new(Vec::new),
        }
    }
}

/// Connect, send one request, answer the brain until the task ends or time is up.
/// A timeout or a task the brain stopped is an error; its lines are dropped
/// (the binaries use [`run_with_output`], which prints them first).
pub fn run(client_name: &str, a: &Args, backends: Backends) -> Result<Vec<String>, String> {
    run_with(client_name, a, backends, RunHooks::fake())
}

/// [`run`] with a real target and a user-input monitor.
pub fn run_with(client_name: &str, a: &Args, backends: Backends, hooks: RunHooks) -> Result<Vec<String>, String> {
    let mut lines = Vec::new();
    run_with_output(client_name, a, backends, hooks, |line| lines.push(line))?;
    Ok(lines)
}

/// [`run_with`] that hands each line to `output` as it comes, so command
/// results and replies stay visible even when the task fails.
pub fn run_with_output(
    client_name: &str,
    a: &Args,
    backends: Backends,
    hooks: RunHooks,
    mut output: impl FnMut(String),
) -> Result<(), String> {
    // Don't submit a task the client would abandon at once.
    if a.text.is_some() && a.seconds == 0 {
        return Err(TASK_TIMEOUT.into());
    }
    let mut cfg = ClientConfig::new(client_name);
    cfg.mode = a.mode;
    cfg.pace = a.pace;
    cfg.open = a.open;
    // Choosing Drive is the person's consent to it, as in the original's app.
    cfg.drive_consent = a.mode == Mode::Drive;
    cfg.draw_marks = a.marks;
    cfg.routines = a.routines;
    if let Some(name) = &a.private {
        // Select once. Capture still checks the bound instance on every frame.
        let display = if cfg.platform.as_deref() == Some("windows") {
            match backends.capture.displays().as_slice() {
                [] => return Err("no display".into()),
                [only] => only.id,
                displays => private_display(hooks.target, displays, &backends.capture.windows())
                    .ok_or_else(|| format!("no visible window of {name:?} on any display"))?,
            }
        } else {
            1
        };
        cfg.scope = CaptureScope::Private {
            display,
            binding: hooks.target,
            name: name.clone(),
        };
    }
    if let Some(n) = a.display {
        cfg.scope = CaptureScope::FullScreen {
            display: chosen_display(&backends.capture.displays(), n, a.display_bounds)?,
        };
        cfg.display_chosen = true;
    }
    if a.desktop {
        cfg.follow_front = true;
    }
    let t = WsTransport::connect(&a.brain, Duration::from_secs(5))?;
    let mut c = Client::new(cfg, t, backends);
    c.set_user_monitor(hooks.user_events);
    let created = c.start(Duration::from_secs(5))?;
    output(format!("session {} with {}", created.session, created.brain));
    // No request, no frame (the original project's 0.3.0 release): a bare
    // launch only checks the connection and captures nothing. The desktop
    // app's worker always gives the task (FREEFALL_PC_TASK).
    if a.text.is_none() && !a.live {
        output(NO_SCREEN_SENT.into());
        return Ok(());
    }
    let mut sent = c.capture_once()?;
    // A first frame that was dropped or held (the screen changed while it
    // was captured, a password field could not be checked yet) is tried
    // again before the request goes out: a task that starts without a frame
    // starts with no view of the app and no element table.
    for _ in 0..FIRST_FRAME_RETRIES {
        if sent || !c.refresh_due {
            break;
        }
        std::thread::sleep(FIRST_FRAME_PAUSE);
        c.refresh_due = false;
        sent = c.capture_once()?;
    }
    for line in log_lines("capture", c.log.drain(..)) {
        output(line);
    }
    if !sent {
        // A refused first capture (Private-mode plan or guard) used to leave
        // no trace: the run exited 0 with nothing on screen (#793).
        output("first capture sent no frame".into());
    }
    if let Some(text) = &a.text {
        c.send_text(text)?;
    }
    let start = Instant::now();
    let budget = Duration::from_secs(a.seconds);
    let outcome = match &a.text {
        _ if a.live => wait_for_live(&mut c, budget, || start.elapsed(), &mut output),
        Some(text) => wait_for_task(&mut c, text, budget, || start.elapsed(), &mut output),
        None => unreachable!("a run without text or --live returned above"),
    };
    // Exit: let go of anything the agent still holds (the Drop does it too,
    // for error paths; this one reports what was released).
    let released = c.release_input();
    for r in &c.results {
        output(format!(
            "{} ok={} {}",
            r.cmd_id,
            r.ok,
            r.error.as_deref().unwrap_or_default()
        ));
    }
    for s in &c.said {
        output(format!("say: {s}"));
    }
    if let Some(line) = stopped_line(&c) {
        output(line);
    }
    if !released.is_empty() {
        output(format!("released: {}", released.join(", ")));
    }
    // Windows Background input refusals, one hint per command (public #900).
    for hint in c.refusal_hints() {
        output(hint);
    }
    // The rest of the session log: capture refusals, brain errors,
    // confirmations and release failures (public #907, #806).
    for line in log_lines("log", c.log.drain(..)) {
        output(line);
    }
    outcome.and_then(|()| lost_monitor(&c))
}

/// The exit line for a run that Esc twice, a lost input monitor or (in
/// Background, scoped) the person's own input in the shared app stopped.
fn stopped_line<T: Transport>(c: &Client<T>) -> Option<String> {
    c.stopped()
        .then(|| format!("stopped: {}", c.stop_reason().unwrap_or("you took over the shared app")))
}

/// A run that a lost input monitor stopped failed: exit 1, with the reason
/// on stderr. The user's own Esc twice did not.
fn lost_monitor<T: Transport>(c: &Client<T>) -> Result<(), String> {
    match c.stop_reason() {
        Some(reason) if c.stopped() && reason == MONITOR_LOST => Err(reason.into()),
        _ => Ok(()),
    }
}

/// Session log lines for the terminal, each with `prefix`. A run whose
/// target stays hidden logs the same refusal on every capture, so repeats
/// in a row print once with a count.
pub fn log_lines(prefix: &str, log: impl IntoIterator<Item = String>) -> Vec<String> {
    let mut runs: Vec<(String, usize)> = Vec::new();
    for line in log {
        match runs.last_mut() {
            Some((last, n)) if *last == line => *n += 1,
            _ => runs.push((line, 1)),
        }
    }
    runs.into_iter()
        .map(|(line, n)| match n {
            1 => format!("{prefix}: {line}"),
            n => format!("{prefix}: {line} (x{n})"),
        })
        .collect()
}

/// Where a submitted request ends. A `task.updated` describes the task list,
/// not the request: the planner's own `task done` lines mark tasks done (its
/// own task among them) long before its last line ran. So a run that showed a
/// busy label (Thinking) ends at the next idle label (Listening or Paused),
/// with the state of the request's task. Instant commands show Working while
/// their lines run and end the same way. Peers that send no busy label, and an
/// instant command refused before it acts, end on that task's done or stopped
/// as before. The idle
/// label the brain sends on connect, before any busy one, ends nothing.
struct RunEnd<'a> {
    /// The submitted text: the request's task is the first active one with this title.
    text: &'a str,
    /// That task's id, once seen.
    ours: Option<serde_json::Value>,
    /// Its latest state; before it is known, the latest done or stopped of a
    /// task with the request's title.
    state: Option<String>,
    /// A busy label came after the last idle one.
    busy: bool,
    /// A busy label or the request's task came: the request started.
    started: bool,
}

impl<'a> RunEnd<'a> {
    fn new(text: &'a str) -> Self {
        RunEnd {
            text,
            ours: None,
            state: None,
            busy: false,
            started: false,
        }
    }

    /// The run's result when `event` ends it.
    fn see(&mut self, event: &BrainEvent) -> Option<Result<(), String>> {
        match event {
            BrainEvent::Label(l) if matches!(l.label.as_str(), "Listening" | "Paused") => {
                // A stop or a cancelled job says idle first and stopped next:
                // then the task's own update ends the run.
                if std::mem::take(&mut self.busy) {
                    return self.outcome();
                }
            }
            BrainEvent::Label(_) => {
                self.busy = true;
                self.started = true;
            }
            BrainEvent::TaskUpdated(t) => {
                if self.ours.is_none() && t.state == "active" && t.title == self.text {
                    self.ours = Some(t.task_id.clone());
                    self.started = true;
                }
                // Another job on this session (an MCP run the brain started
                // in its place) is never this request's result.
                let mine = match &self.ours {
                    Some(id) => *id == t.task_id,
                    None => t.title == self.text,
                };
                if mine && (self.ours.is_some() || matches!(t.state.as_str(), "done" | "stopped")) {
                    self.state = Some(t.state.clone());
                }
                if mine && !self.busy {
                    return self.outcome();
                }
            }
            // The brain refused the request before any task started; nothing
            // else will come. Other errors (a bad event, a busy session) are
            // not definitive and leave the wait alone.
            BrainEvent::Error(e) if !self.started && matches!(e.code.as_str(), "missing_key" | "dry_run_only") => {
                return Some(Err(e.message.clone()));
            }
            _ => {}
        }
        None
    }

    fn outcome(&self) -> Option<Result<(), String>> {
        match self.state.as_deref() {
            Some("done") => Some(Ok(())),
            Some("stopped") => Some(Err("task stopped".into())),
            _ => None,
        }
    }
}

/// How long after the last frame the next one is due: the refresh interval,
/// or sooner (`fastest`, the client's byte-rate floor) when the screen is
/// expected to change.
fn frame_interval(interval: Duration, refresh_due: bool, fastest: Duration) -> Duration {
    if refresh_due {
        interval.min(fastest)
    } else {
        interval
    }
}

// Wake for the next scheduled frame even when the socket is quiet. Still give
// queued stop/completion messages priority when the frame is already due.
fn poll_timeout(remaining: Duration, since_frame: Duration, due: Duration) -> Duration {
    remaining
        .min(Duration::from_millis(100))
        .min(due.saturating_sub(since_frame).max(Duration::from_millis(1)))
}

/// Serve a Live session: send frames and run the commands the Live model's
/// tools send, until the brain reports Live off (an error when it says why,
/// such as a provider that could not connect), the person presses Esc twice,
/// `budget` runs out or the brain closes the connection. Idle labels end
/// nothing here: the brain says Listening after every Live `act`, once all
/// of its lines were answered.
fn wait_for_live<T: Transport>(
    c: &mut Client<T>,
    budget: Duration,
    mut elapsed: impl FnMut() -> Duration,
    mut output: impl FnMut(String),
) -> Result<(), String> {
    let mut last_frame = Duration::ZERO;
    let mut query_refresh = QueryRefresh::Off;
    let mut idle = 0;
    let mut interval = c.refresh_interval(&mut idle);
    loop {
        let now = elapsed();
        let remaining = budget.saturating_sub(now);
        if remaining.is_zero() {
            output("live: the time limit was reached".into());
            return Ok(());
        }
        c.poll_user()?;
        if c.stopped() {
            return Ok(());
        }
        let timeout = poll_timeout(
            remaining,
            now.saturating_sub(last_frame),
            frame_interval(interval, c.refresh_due, c.fastest_refresh()),
        );
        let event = match c.pump_with_refresh(timeout, &mut query_refresh) {
            Ok(event) => event,
            Err(e) => return closed_or(c, e, &mut output),
        };
        for hint in c.ink_hints.drain(..) {
            output(format!("guide (frame pixels, no overlay): {hint}"));
        }
        if c.stopped() {
            return Ok(());
        }
        if let Some(BrainEvent::LiveState(state)) = &event {
            match (state.on, state.error.as_deref()) {
                (true, _) => {
                    if matches!(query_refresh, QueryRefresh::Off) {
                        query_refresh = QueryRefresh::Ready;
                    }
                    output(format!("live: on ({})", state.provider.as_deref().unwrap_or("unknown provider")));
                }
                (false, Some(why)) => return Err(format!("Live mode ended: {why}")),
                (false, None) => {
                    output("live: off".into());
                    return Ok(());
                }
            }
        }
        let now = elapsed();
        if now >= budget {
            continue; // said at the top of the loop
        }
        if let QueryRefresh::Attempted(sent) = query_refresh {
            // Count the borrowed frame at its original earliest slot.
            // The next interval also charges the new JPEG's byte cost.
            last_frame = now.max(last_frame.saturating_add(MIN_REFRESH));
            interval = if sent { c.refresh_interval(&mut idle) } else { Duration::from_secs(1) };
            query_refresh = QueryRefresh::Replenishing;
            continue;
        }
        // Handling an action during pump can bring the deadline forward.
        let due = frame_interval(interval, c.refresh_due, c.fastest_refresh());
        if now.saturating_sub(last_frame) >= due {
            c.refresh_due = false;
            interval = match c.capture_once() {
                Ok(true) => {
                    if matches!(query_refresh, QueryRefresh::Replenishing) {
                        query_refresh = QueryRefresh::Ready;
                    }
                    c.refresh_interval(&mut idle)
                }
                Ok(false) => Duration::from_secs(1),
                Err(e) => return closed_or(c, e, &mut output),
            };
            last_frame = elapsed();
        }
    }
}

/// A Live run that failed to send or read: when the brain closed the
/// connection (the end of a Live session the app closed), the run ends
/// normally; anything else is the error. What the brain sent before it
/// closed is read first, up to a bound.
fn closed_or<T: Transport>(c: &mut Client<T>, error: String, output: &mut impl FnMut(String)) -> Result<(), String> {
    for _ in 0..4096 {
        if c.brain_closed() {
            output("live: the brain closed the session".into());
            return Ok(());
        }
        // Voice and late messages come before the close: read on.
        let _ = c.pump(Duration::ZERO);
    }
    if c.brain_closed() {
        output("live: the brain closed the session".into());
        return Ok(());
    }
    Err(error)
}

/// Answer the brain until the request `text` ends ([`RunEnd`]). `Ok` when its
/// task is done or the user pressed Esc twice (their own stop, reported as a
/// line); an error when the brain stopped or refused it or `budget` ran out.
/// Polls take the remaining budget, so a huge `--seconds` never overflows an
/// `Instant`.
fn wait_for_task<T: Transport>(
    c: &mut Client<T>,
    text: &str,
    budget: Duration,
    mut elapsed: impl FnMut() -> Duration,
    mut output: impl FnMut(String),
) -> Result<(), String> {
    let mut end = RunEnd::new(text);
    let mut last_frame = Duration::ZERO;
    let mut idle = 0;
    let mut interval = c.refresh_interval(&mut idle);
    loop {
        let now = elapsed();
        let remaining = budget.saturating_sub(now);
        if remaining.is_zero() {
            break;
        }
        c.poll_user()?;
        if c.stopped() {
            return Ok(());
        }
        let timeout = poll_timeout(
            remaining,
            now.saturating_sub(last_frame),
            frame_interval(interval, c.refresh_due, c.fastest_refresh()),
        );
        let event = c.pump(timeout)?;
        for hint in c.ink_hints.drain(..) {
            output(format!("guide (frame pixels, no overlay): {hint}"));
        }
        if c.stopped() {
            return Ok(()); // Esc twice while a batch ran
        }
        if let Some(outcome) = event.as_ref().and_then(|e| end.see(e)) {
            return outcome;
        }
        // A read can cross both the refresh interval and the task timeout.
        let now = elapsed();
        if now >= budget {
            break;
        }
        // Handling an action during pump can bring the deadline forward.
        let due = frame_interval(interval, c.refresh_due, c.fastest_refresh());
        if now.saturating_sub(last_frame) >= due {
            c.refresh_due = false;
            interval = if c.capture_once()? {
                c.refresh_interval(&mut idle)
            } else {
                Duration::from_secs(1)
            };
            last_frame = elapsed();
        }
    }
    Err(TASK_TIMEOUT.into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn log_lines_prefix_each_line_and_count_repeats() {
        // public #907: a hidden Private-mode target logs one refusal per
        // capture; the exit print says it once with a count.
        let log = [
            "no frame: NoTargetWindow",
            "no frame: NoTargetWindow",
            "brain error x: y",
            "no frame: NoTargetWindow",
        ];
        assert_eq!(
            log_lines("log", log.map(String::from)),
            [
                "log: no frame: NoTargetWindow (x2)",
                "log: brain error x: y",
                "log: no frame: NoTargetWindow",
            ]
        );
        assert!(log_lines("capture", Vec::new()).is_empty());
    }

    fn s(v: &[&str]) -> Vec<String> {
        v.iter().map(|x| x.to_string()).collect()
    }

    #[test]
    fn polls_respect_frame_deadlines_and_the_task_budget() {
        let ms = Duration::from_millis;
        let idle = frame_interval(ms(1500), false, ms(250));
        let active = frame_interval(ms(1500), true, ms(250));
        assert_eq!(idle, ms(1500));
        assert_eq!(active, ms(250));
        assert_eq!(poll_timeout(ms(500), ms(211), active), ms(39));
        assert_eq!(poll_timeout(ms(500), ms(211), idle), ms(100));
        assert_eq!(poll_timeout(ms(500), ms(1497), idle), ms(3));
        assert_eq!(poll_timeout(ms(500), ms(251), active), ms(1));
        assert_eq!(poll_timeout(ms(8), ms(211), active), ms(8));
    }

    #[test]
    fn guide_prints_each_ink_hint_once_without_showing_raw_lines() {
        use crate::protocol::{encode, ev};
        use crate::transport::mem_pair;
        use serde_json::json;

        let (transport, mut brain) = mem_pair();
        let (backends, h) = fakes::backends(None);
        let mut cfg = ClientConfig::new("freefall-windows/test");
        cfg.mode = Mode::Guide;
        let mut c = Client::new(cfg, transport, backends);
        let cmds = json!({"cmds": [
            {"cmd_id":"1","line":"circle 40, 18, 12"},
            {"cmd_id":"2","line":"arrow 10 80 40 18"},
            {"cmd_id":"3","line":"highlight 4 10 80 16"},
            {"cmd_id":"4","line":"clear"},
            {"cmd_id":"5","line":"circle 1 2 3 \"not part of v1\""}
        ]});
        let done = json!({"task_id":1, "state":"done", "title":"test"});
        brain
            .send_text(encode(ev::COMMANDS, Some("s_1"), 1.0, 1, &cmds))
            .unwrap();
        brain
            .send_text(encode(ev::TASK_UPDATED, Some("s_1"), 2.0, 2, &done))
            .unwrap();
        let mut output = Vec::new();
        let start = Instant::now();
        wait_for_task(
            &mut c,
            "test",
            Duration::from_secs(2),
            || start.elapsed(),
            |s| output.push(s),
        )
        .unwrap();
        assert_eq!(
            output,
            [
                "guide (frame pixels, no overlay): circle at (40, 18), radius 12",
                "guide (frame pixels, no overlay): arrow from (10, 80) to (40, 18)",
                "guide (frame pixels, no overlay): highlight at (4, 10), size 80 x 16",
                "guide (frame pixels, no overlay): clear",
            ]
        );
        assert!(!c.results[4].ok);
        assert!(h.posted.borrow().is_empty());
        assert!(h.acted.borrow().is_empty());
    }

    #[test]
    fn a_marks_client_advertises_marks_and_takes_them_without_input() {
        use crate::protocol::{DRAW_MARKS, encode, ev};
        use crate::transport::{Incoming, Transport, mem_pair};
        use serde_json::{Value, json};

        for marks in [false, true] {
            let (transport, mut brain) = mem_pair();
            let (backends, h) = fakes::backends(None);
            let mut cfg = ClientConfig::new("freefall-windows/test");
            cfg.mode = Mode::Guide;
            cfg.draw_marks = marks;
            let mut c = Client::new(cfg, transport, backends);
            let created = json!({"session": "s_1", "brain": "test"});
            brain
                .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
                .unwrap();
            c.start(Duration::from_secs(1)).unwrap();
            let Some(Incoming::Text(create)) = brain.recv(Duration::from_secs(1)).unwrap() else {
                panic!("no session.create");
            };
            let create: Value = serde_json::from_str(&create).unwrap();
            let caps = create["data"]["capabilities"].as_array().unwrap();
            assert_eq!(caps.contains(&json!(DRAW_MARKS)), marks);
            let cmds = json!({"cmds": [
                {"cmd_id":"1","line":"step 1 40 18 \"Chart style\" @s1 keep"},
                {"cmd_id":"2","line":"box 4 10 80 16 \"Format\""}
            ]});
            let done = json!({"task_id":1, "state":"done", "title":"test"});
            brain
                .send_text(encode(ev::COMMANDS, Some("s_1"), 1.0, 2, &cmds))
                .unwrap();
            brain
                .send_text(encode(ev::TASK_UPDATED, Some("s_1"), 2.0, 3, &done))
                .unwrap();
            let start = Instant::now();
            wait_for_task(&mut c, "test", Duration::from_secs(2), || start.elapsed(), |_| {}).unwrap();
            assert!(c.results.iter().all(|r| r.ok == marks), "{:?}", c.results);
            assert!(h.posted.borrow().is_empty());
            assert!(h.acted.borrow().is_empty());
        }
    }

    #[test]
    fn refresh_only_while_the_task_is_pending() {
        use crate::protocol::{encode, ev};
        use crate::transport::mem_pair;
        use serde_json::json;

        let check = |states: &[&str], seconds, expected, frames| {
            let (transport, mut brain) = mem_pair();
            let (backends, h) = fakes::backends(Some(FAKE_TARGET));
            let mut cfg = ClientConfig::new("test");
            cfg.scope = CaptureScope::Private {
                display: 1,
                binding: FAKE_TARGET,
                name: "Fixture".into(),
            };
            let mut c = Client::new(cfg, transport, backends);
            let created = json!({"session": "s_1", "brain": "test"});
            brain
                .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
                .unwrap();
            c.start(Duration::from_secs(1)).unwrap();
            c.capture_once().unwrap();
            for (i, state) in states.iter().enumerate() {
                let task = json!({"task_id": 1, "state": state, "title": "test"});
                brain
                    .send_text(encode(ev::TASK_UPDATED, Some("s_1"), 1.0, i as u64 + 2, &task))
                    .unwrap();
            }
            // The first read reaches the one-second refresh boundary.
            let budget = Duration::from_secs(seconds);
            let mut clock = [0, 1, 1, 1].into_iter().map(Duration::from_secs);
            let outcome = wait_for_task(&mut c, "test", budget, || clock.next().unwrap_or(budget), |_| {});
            assert_eq!(outcome, expected);
            assert_eq!(*h.grabs.borrow(), frames);
            assert_eq!(h.ax_reads.borrow().len(), frames as usize);
        };
        check(&["done"], u64::MAX, Ok(()), 1);
        check(&["stopped"], 2, Err("task stopped".into()), 1);
        check(&["active"], 1, Err(TASK_TIMEOUT.into()), 1);
        check(&["active", "done"], 2, Ok(()), 2);
    }

    const ASK: &str = "What colour is the picture?";

    /// One brain event for [`run_events`]: a label, a task update (id, state,
    /// title), a say line or an error (code, message).
    enum B {
        L(&'static str),
        T(u64, &'static str, &'static str),
        Say,
        E(&'static str, &'static str),
    }
    use B::{E, L, Say, T};

    /// Submit [`ASK`], send `events` as the brain would, and wait. Returns the
    /// outcome, the say lines received and the frames sent while waiting.
    fn run_events(events: &[B], budget: Duration) -> (Result<(), String>, Vec<String>, u32) {
        use crate::protocol::{encode, ev};
        use crate::transport::mem_pair;
        use serde_json::json;

        let (transport, mut brain) = mem_pair();
        let (backends, h) = fakes::backends(Some(FAKE_TARGET));
        let mut c = Client::new(ClientConfig::new("test"), transport, backends);
        let created = json!({"session": "s_1", "brain": "test"});
        brain
            .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
            .unwrap();
        c.start(Duration::from_secs(1)).unwrap();
        c.send_text(ASK).unwrap();
        for (i, e) in events.iter().enumerate() {
            let (kind, data) = match e {
                L(label) => (ev::LABEL_UPDATED, json!({"label": label})),
                T(id, state, title) => (
                    ev::TASK_UPDATED,
                    json!({"task_id": id, "state": state, "title": title, "notes": [], "origin": "user"}),
                ),
                Say => (ev::SAY, json!({"text": "Your answer is blue"})),
                E(code, message) => (ev::ERROR, json!({"code": code, "message": message})),
            };
            brain
                .send_text(encode(kind, Some("s_1"), 1.0, i as u64 + 2, &data))
                .unwrap();
        }
        let grabs = *h.grabs.borrow();
        // A fake clock: every read moves a quarter second, so frames refresh
        // and the budget runs out without sleeping.
        let mut now = Duration::ZERO;
        let outcome = wait_for_task(
            &mut c,
            ASK,
            budget,
            || {
                now += Duration::from_millis(250);
                now
            },
            |_| {},
        );
        let frames = *h.grabs.borrow() - grabs;
        (outcome, c.said.clone(), frames)
    }

    fn answered(events: &[B]) {
        let (outcome, said, _) = run_events(events, Duration::from_secs(60));
        assert_eq!((outcome, said.len()), (Ok(()), 1));
    }

    fn stopped(events: &[B]) {
        let (outcome, said, _) = run_events(events, Duration::from_secs(60));
        assert_eq!((outcome, said.len()), (Err("task stopped".into()), 0));
    }

    #[test]
    fn a_planned_request_ends_at_idle_not_at_a_task_done() {
        // The brain's order: Listening on connect, the request's task, then
        // Thinking; the planner's lines; the final task update, then Listening.
        // Plain request.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // A second task added and left queued.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(2, "queued", "second job"),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // Another task marked done before the answer.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(2, "queued", "second job"),
            T(2, "done", "second job"),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // The planner marks its own task done first, then answers.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "done", ASK),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // Another task becomes the active one and is done.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(2, "queued", "second job"),
            T(1, "queued", ASK),
            T(2, "active", "second job"),
            T(2, "done", "second job"),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // A note first (the task is sent again), then its own done.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "active", ASK),
            T(1, "done", ASK),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // A second task with the same title.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(2, "queued", ASK),
            T(2, "done", ASK),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // The connect-time Listening arrives after the task, before Thinking.
        answered(&[
            T(1, "active", ASK),
            L("Listening"),
            L("Thinking"),
            T(1, "done", ASK),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        // Task ids count across the brain's sessions.
        answered(&[
            L("Listening"),
            T(7, "active", ASK),
            L("Thinking"),
            T(3, "done", ASK),
            Say,
            T(7, "done", ASK),
            L("Listening"),
        ]);
    }

    #[test]
    fn a_planned_request_that_runs_out_of_turns_fails() {
        // max_turns after the planner's own done: stopped, then Listening.
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "done", ASK),
            T(1, "stopped", ASK),
            L("Listening"),
        ]);
        // ... after another task's done.
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(2, "queued", "second job"),
            T(2, "done", "second job"),
            T(1, "stopped", ASK),
            L("Listening"),
        ]);
        // ... after a note only (this one already failed before).
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "active", ASK),
            T(1, "stopped", ASK),
            L("Listening"),
        ]);
        // Stopped by the app or cancelled: idle first, then the stopped task.
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            L("Paused"),
            T(1, "stopped", ASK),
        ]);
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            L("Listening"),
            T(1, "stopped", ASK),
        ]);
    }

    #[test]
    fn a_stop_after_an_early_done_fails_when_stopped_comes_first() {
        // After the planner's own early done, a stop or a cancel that
        // publishes the stopped task before its idle label fails the run.
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "done", ASK),
            T(1, "stopped", ASK),
            L("Paused"),
        ]);
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "done", ASK),
            T(1, "stopped", ASK),
            L("Listening"),
        ]);
        // An early done, the answer, the final done, then Listening: success.
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Thinking"),
            T(1, "done", ASK),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
    }

    #[test]
    fn an_instant_command_that_shows_working_ends_at_listening() {
        answered(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Working"),
            Say,
            T(1, "done", ASK),
            L("Listening"),
        ]);
        stopped(&[
            L("Listening"),
            T(1, "active", ASK),
            L("Working"),
            T(1, "stopped", ASK),
            L("Listening"),
        ]);
    }

    #[test]
    fn a_done_task_without_the_final_idle_is_still_pending() {
        // The run is not over until Listening: frames keep going, then the budget ends it.
        let (outcome, said, frames) = run_events(
            &[
                L("Listening"),
                T(1, "active", ASK),
                L("Thinking"),
                T(2, "done", "second job"),
                T(1, "done", ASK),
            ],
            Duration::from_secs(3),
        );
        assert_eq!((outcome, said.len()), (Err(TASK_TIMEOUT.into()), 0));
        assert!(frames >= 1);
    }

    #[test]
    fn an_instant_command_ends_on_its_task() {
        // Without a busy label (an instant command refused before it acts, or
        // a peer that sends no labels) the task's update ends the run.
        answered(&[L("Listening"), T(1, "active", ASK), Say, T(1, "done", ASK)]);
        stopped(&[L("Listening"), T(1, "active", ASK), T(1, "stopped", ASK)]);
        // Another task's update does not end it.
        answered(&[T(1, "active", ASK), T(2, "done", "second job"), Say, T(1, "done", ASK)]);
    }

    #[test]
    fn a_request_the_brain_refuses_before_it_starts_fails_at_once() {
        for code in ["missing_key", "dry_run_only"] {
            let message = "No key for the model. Add it in Settings.";
            let (outcome, said, frames) = run_events(&[L("Listening"), E(code, message)], Duration::from_secs(3));
            // The brain's own words, and no frame after the refusal.
            assert_eq!((outcome, said.len(), frames), (Err(message.into()), 0, 0));
        }
        // Other errors, and refusals once the task runs, do not end the wait.
        for events in [
            &[L("Listening"), E("bad_event", "Invalid event or busy session")][..],
            &[
                T(1, "active", ASK),
                L("Thinking"),
                E("missing_key", "No key"),
                L("Listening"),
            ][..],
        ] {
            let (outcome, _, _) = run_events(events, Duration::from_secs(3));
            assert_eq!(outcome, Err(TASK_TIMEOUT.into()));
        }
    }

    #[test]
    fn another_tasks_run_is_not_this_requests_result() {
        // An MCP run_task reached the session first: the brain refuses the
        // request as busy and runs the other job to its end. Its done and the
        // final Listening are not this request's; the budget ends the wait.
        // (Five seconds, so the fake clock reaches the final Listening.)
        let (outcome, said, _) = run_events(
            &[
                L("Listening"),
                T(1, "active", "other job"),
                L("Thinking"),
                E("bad_event", "Invalid event or busy session"),
                Say,
                T(1, "done", "other job"),
                L("Listening"),
            ],
            Duration::from_secs(5),
        );
        assert_eq!((outcome, said.len()), (Err(TASK_TIMEOUT.into()), 1));
        // The request's own task still counts before its id is known, as when
        // its first update is already its done.
        answered(&[L("Listening"), L("Working"), Say, T(1, "done", ASK), L("Listening")]);
    }

    #[test]
    fn missing_values_cannot_swallow_client_flags() {
        for option in ["--text", "--private", "--brain", "--mode", "--seconds"] {
            for flag in [
                "--fake",
                "--private",
                "--mode",
                "--text",
                "--brain",
                "--seconds",
                "--help",
                "-h",
            ] {
                assert_eq!(parse_args(&s(&[option, flag])), Err(format!("{option} needs a value")));
            }
        }
    }

    #[test]
    fn flags_inside_request_text_are_literal() {
        for text in ["-1", "--example", "explain --fake"] {
            let args = parse_args(&s(&["--text", text, "--fake"])).unwrap();
            assert!(args.fake);
            assert_eq!(args.text.as_deref(), Some(text));
        }
    }

    #[test]
    fn the_stopped_line_names_why_the_run_stopped() {
        use crate::safety::{MONITOR_LOST_TAG, UserEvent, UserEventKind};
        use crate::transport::mem_pair;

        let esc = |tag, t| UserEvent {
            kind: UserEventKind::KeyDown { escape: true },
            tag,
            t,
        };
        // The exit line and the run's result.
        let end = |events: &[UserEvent]| {
            let (transport, _brain) = mem_pair();
            let (backends, _) = fakes::backends(None);
            let mut c = Client::new(ClientConfig::new("test"), transport, backends);
            assert_eq!((stopped_line(&c), lost_monitor(&c)), (None, Ok(())));
            for e in events {
                c.on_user_event(*e).unwrap();
            }
            (stopped_line(&c), lost_monitor(&c))
        };
        let lost = [esc(MONITOR_LOST_TAG, 5.0), esc(MONITOR_LOST_TAG, 5.01)];
        assert_eq!(
            end(&lost),
            (Some(format!("stopped: {MONITOR_LOST}")), Err(MONITOR_LOST.to_string()))
        );
        assert_eq!(
            MONITOR_LOST,
            "the input monitor stopped, so Esc twice could no longer be heard"
        );
        // The user's own stop is not a failure.
        let real = [esc(0, 1.0), esc(0, 1.2)];
        assert_eq!(end(&real), (Some("stopped: Esc pressed twice".into()), Ok(())));
        // A loss after a real Esc twice keeps the first reason.
        assert_eq!(
            end(&[real[0], real[1], lost[0], lost[1]]),
            (Some("stopped: Esc pressed twice".into()), Ok(()))
        );
    }

    #[test]
    fn the_persons_input_in_background_stops_nothing() {
        use crate::safety::{UserEvent, UserEventKind};
        use crate::transport::mem_pair;

        let (transport, _brain) = mem_pair();
        let (backends, _) = fakes::backends(Some(FAKE_TARGET));
        let mut cfg = ClientConfig::new("freefall-windows/0.4");
        cfg.mode = Mode::Background;
        cfg.scope = CaptureScope::Private { display: 1, binding: FAKE_TARGET, name: "notepad".into() };
        let mut c = Client::new(cfg, transport, backends);
        let key = UserEvent { kind: UserEventKind::KeyDown { escape: false }, tag: 0, t: 1.0 };
        c.on_user_event(key).unwrap();
        assert!(!c.stopped());
        assert_eq!(stopped_line(&c), None);
        assert_eq!(lost_monitor(&c), Ok(()));
    }

    #[test]
    fn routines_need_a_bound_app_and_are_advertised_only_then() {
        use crate::protocol::{ROUTINES, encode, ev};
        use crate::transport::{Incoming, Transport, mem_pair};
        use serde_json::{Value, json};

        let a = parse_args(&s(&["--fake", "--mode", "background", "--private", "notepad", "--routines"])).unwrap();
        assert!(a.routines);
        assert!(parse_args(&s(&["--fake", "--routines"])).is_err(), "a routine is tied to one app");
        assert!(!parse_args(&s(&["--fake", "--private", "notepad"])).unwrap().routines);
        for (routines, private) in [(false, true), (true, false), (true, true)] {
            let (transport, mut brain) = mem_pair();
            let target = private.then_some(FAKE_TARGET);
            let (backends, _h) = fakes::backends(target);
            let mut cfg = ClientConfig::new("freefall-windows/test");
            cfg.routines = routines;
            if private {
                cfg.scope = CaptureScope::Private {
                    display: 1,
                    binding: FAKE_TARGET,
                    name: "notepad".into(),
                };
            }
            let mut c = Client::new(cfg, transport, backends);
            let created = json!({"session": "s_1", "brain": "test"});
            brain
                .send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created))
                .unwrap();
            c.start(Duration::from_secs(1)).unwrap();
            let Some(Incoming::Text(create)) = brain.recv(Duration::from_secs(1)).unwrap() else {
                panic!("no session.create");
            };
            let create: Value = serde_json::from_str(&create).unwrap();
            let caps = create["data"]["capabilities"].as_array().unwrap();
            assert_eq!(caps.contains(&json!(ROUTINES)), routines && private);
        }
    }

    #[test]
    fn marks_are_for_guide_only() {
        let a = parse_args(&s(&["--fake", "--mode", "guide", "--marks"])).unwrap();
        assert!(a.marks);
        assert!(!parse_args(&s(&["--fake", "--mode", "guide"])).unwrap().marks);
        assert!(parse_args(&s(&["--marks"])).is_err(), "dry run draws nothing");
        assert!(parse_args(&s(&["--mode", "background", "--private", "notepad", "--marks"])).is_err());
        // A flag is never taken as a missing value.
        assert!(parse_args(&s(&["--private", "--marks"])).is_err());
    }

    #[test]
    fn a_desk_is_a_background_session_bound_to_its_own_browser() {
        let url = "ws://127.0.0.1:9222/devtools/browser/abc";
        let a = parse_args(&s(&["--mode", "background", "--desk", url, "--open"])).unwrap();
        assert_eq!(a.desk.as_deref(), Some(url));
        assert_eq!(
            a.private.as_deref(),
            Some("desk"),
            "the session knows the browser as its one app"
        );
        assert!(a.open, "a desk goes to pages with open lines");
        assert_eq!(parse_args(&s(&["--fake"])).unwrap().desk, None);
        for mode in ["drive", "guide", "dry-run"] {
            assert!(parse_args(&s(&["--mode", mode, "--desk", url])).is_err(), "{mode}");
        }
        for extra in [
            &["--private", "notepad"][..],
            &["--display", "2"],
            &["--desktop"],
            &["--fake"],
            &["--live"],
            &["--routines"],
            &["--desk", url],
        ] {
            let mut args = s(&["--mode", "background", "--desk", url]);
            args.extend(s(extra));
            assert!(parse_args(&args).is_err(), "{extra:?}");
        }
        assert!(
            parse_args(&s(&["--mode", "background", "--desk", "--open"])).is_err(),
            "a flag is never an address"
        );
    }

    #[test]
    fn a_chosen_display_is_a_number_and_never_goes_with_one_app() {
        let a = parse_args(&s(&["--fake", "--display", "2", "--display-bounds", "-1920,0,1920,1080"])).unwrap();
        assert_eq!(a.display, Some(2));
        assert_eq!(a.display_bounds, Some([-1920.0, 0.0, 1920.0, 1080.0]));
        assert_eq!(parse_args(&s(&["--fake"])).unwrap().display, None);
        for bad in ["0", "17", "-1", "+2", "2.0", " 2", "", "02x", "999"] {
            assert!(parse_args(&s(&["--fake", "--display", bad])).is_err(), "{bad:?}");
        }
        for bad in ["1,2,3", "0,0,0,10", "0,0,10,-1", "a,0,1,1", "0,0,1.5,1", "0,0,1,1,1", "--fake"] {
            assert!(parse_args(&s(&["--fake", "--display", "2", "--display-bounds", bad])).is_err(), "{bad:?}");
        }
        assert!(parse_args(&s(&["--fake", "--display", "2", "--display", "3"])).is_err());
        assert!(parse_args(&s(&["--fake", "--display-bounds", "0,0,10,10"])).is_err(), "bounds without a display");
        assert!(parse_args(&s(&["--fake", "--display", "2", "--private", "notepad"])).is_err());
        assert!(parse_args(&s(&["--fake", "--display", "--fake"])).is_err(), "a flag is never a number");
        assert!(parse_args(&s(&["--mode", "background", "--display", "2"])).is_err(), "background needs one app");
    }

    #[test]
    fn a_chosen_display_must_still_be_where_the_person_chose_it() {
        let d = |id, origin: [f64; 2], w, h| DisplayInfo {
            id,
            width_pt: w,
            height_pt: h,
            scale: 1.0,
            origin,
        };
        let desk = [d(1, [0.0, 0.0], 1920.0, 1080.0), d(2, [-1920.0, 0.0], 1920.0, 1080.0)];
        assert_eq!(chosen_display(&desk, 2, Some([-1920.0, 0.0, 1920.0, 1080.0])), Ok(2));
        assert_eq!(chosen_display(&desk, 2, None), Ok(2));
        assert!(chosen_display(&desk, 3, None).unwrap_err().contains("not connected"));
        // Rearranged, or another display took the number: refused, never another display.
        let moved = chosen_display(&desk, 2, Some([1920.0, 0.0, 1920.0, 1080.0])).unwrap_err();
        assert!(moved.contains("changed"), "{moved}");
        assert!(chosen_display(&desk, 2, Some([-1920.0, 0.0, 2560.0, 1440.0])).is_err());
        assert!(chosen_display(&desk[..1], 2, Some([-1920.0, 0.0, 1920.0, 1080.0])).is_err());
    }

    #[test]
    fn excluded_apps_are_named_once_each() {
        let a = parse_args(&s(&["--fake", "--exclude-app", "1Password", "--exclude-app", "Authy Desktop"])).unwrap();
        assert_eq!(a.exclude_apps, ["1Password", "Authy Desktop"]);
        assert!(parse_args(&s(&["--fake"])).unwrap().exclude_apps.is_empty());
        assert!(parse_args(&s(&["--exclude-app", "KeePass", "--exclude-app", "keepass"])).is_err());
        assert!(parse_args(&s(&["--exclude-app", " "])).is_err());
        assert!(parse_args(&s(&["--exclude-app", "--fake"])).is_err(), "a flag is never a name");
        assert!(parse_args(&s(&["--exclude-app"])).is_err());
    }

    #[test]
    fn dry_run_is_the_default_and_drive_is_an_ordinary_mode() {
        let a = parse_args(&s(&["--fake", "--text", "hi"])).unwrap();
        assert_eq!(
            (a.mode, a.fake, a.brain.as_str()),
            (Mode::DryRun, true, DEFAULT_BRAIN_URL)
        );
        assert!(parse_args(&s(&["--text", "  "])).is_err());
        // Drive needs no other flag: full screen, one app, a display or the whole desktop.
        for extra in [&[][..], &["--private", "notepad"], &["--display", "2"], &["--desktop"], &["--open"]] {
            let mut args = s(&["--mode", "drive"]);
            args.extend(s(extra));
            assert_eq!(parse_args(&args).map(|a| a.mode), Ok(Mode::Drive), "{extra:?}");
        }
        assert!(
            parse_args(&s(&["--mode", "background"]))
                .unwrap_err()
                .contains("--private"),
            "full screen binds no app, so background could never act"
        );
        for mode in ["dry-run", "guide"] {
            assert!(parse_args(&s(&["--mode", mode])).is_ok(), "{mode} needs no --private");
        }
        assert!(parse_args(&s(&["--mode"])).is_err());
        assert!(parse_args(&s(&["--bogus"])).is_err());
        assert_eq!(
            parse_args(&s(&["--mode", "background", "--private", "FixtureApp"]))
                .unwrap()
                .private
                .as_deref(),
            Some("FixtureApp")
        );
    }

    #[test]
    fn live_needs_no_text_and_has_no_time_limit_unless_asked() {
        let a = parse_args(&s(&["--fake", "--live"])).unwrap();
        assert!(a.live && a.text.is_none());
        assert_eq!(a.seconds, u64::MAX, "no --seconds: no limit");
        assert_eq!(parse_args(&s(&["--live", "--seconds", "90"])).unwrap().seconds, 90);
        // A task given with Live is sent once first.
        assert_eq!(parse_args(&s(&["--live", "--text", "open mail"])).unwrap().text.as_deref(), Some("open mail"));
        assert!(!parse_args(&s(&["--fake"])).unwrap().live);
        assert_eq!(parse_args(&s(&["--fake"])).unwrap().seconds, 30);
        // Any length of run, as the original allows.
        assert_eq!(parse_args(&s(&["--seconds", "86400"])).unwrap().seconds, 86_400);
    }

    #[test]
    fn the_whole_desktop_and_a_display_go_with_every_mode_but_not_with_one_app() {
        for mode in ["dry-run", "guide", "drive"] {
            assert!(parse_args(&s(&["--mode", mode, "--desktop"])).unwrap().desktop, "{mode}");
            assert_eq!(parse_args(&s(&["--mode", mode, "--display", "2"])).unwrap().display, Some(2), "{mode}");
        }
        assert!(parse_args(&s(&["--desktop", "--private", "notepad"])).is_err());
        assert!(parse_args(&s(&["--desktop", "--display", "2"])).is_err());
    }

    #[test]
    fn the_ui_pid_is_a_process_number() {
        assert_eq!(parse_args(&s(&["--ui-pid", "4321"])).unwrap().ui_pid, Some(4321));
        assert_eq!(parse_args(&s(&["--fake"])).unwrap().ui_pid, None);
        for bad in ["0", "-1", "x", "", "99999999999", "--fake"] {
            assert!(parse_args(&s(&["--ui-pid", bad])).is_err(), "{bad:?}");
        }
        assert!(parse_args(&s(&["--ui-pid", "1", "--ui-pid", "2"])).is_err());
    }

    #[test]
    fn open_goes_with_background_and_drive() {
        assert!(parse_args(&s(&["--mode", "drive", "--open"])).unwrap().open);
        assert!(parse_args(&s(&["--mode", "background", "--private", "notepad", "--open"])).unwrap().open);
        assert!(parse_args(&s(&["--open"])).is_err(), "dry run opens nothing");
    }

    /// A Drive Live session against a scripted brain in memory: `script`
    /// is sent first, then `wait_for_live` runs on a fake clock that moves
    /// a quarter second per read. Returns the outcome, the output lines,
    /// the client and the fake handles.
    fn live_run(
        script: &[(&str, serde_json::Value)],
        voice: usize,
        close: bool,
        budget: Duration,
        user: Vec<Vec<crate::safety::UserEvent>>,
    ) -> (Result<(), String>, Vec<String>, Client<crate::transport::MemTransport>, fakes::FakeHandles) {
        use crate::media::{MediaKind, encode as media};
        use crate::protocol::{encode, ev};
        use crate::transport::mem_pair;
        use serde_json::json;

        let (transport, mut brain) = mem_pair();
        let (backends, h) = fakes::backends(None);
        let mut cfg = ClientConfig::new("freefall-test/0.1");
        cfg.mode = Mode::Drive;
        cfg.drive_consent = true;
        let mut c = Client::new(cfg, transport, backends);
        let mut polls = user.into_iter();
        c.set_user_monitor(Box::new(move || polls.next().unwrap_or_default()));
        let created = json!({"session": "s_1", "brain": "test"});
        brain.send_text(encode(ev::SESSION_CREATED, Some("s_1"), 0.0, 1, &created)).unwrap();
        c.start(Duration::from_secs(1)).unwrap();
        assert!(c.capture_once().unwrap());
        for _ in 0..voice {
            // Agent voice: the app's to play, never this client's.
            brain.send_binary(media(MediaKind::VoiceOut, 1.0, 1, &[0u8; 960])).unwrap();
        }
        for (i, (kind, data)) in script.iter().enumerate() {
            brain.send_text(encode(kind, Some("s_1"), 1.0, i as u64 + 2, data)).unwrap();
        }
        if close {
            drop(brain);
        } else {
            std::mem::forget(brain); // kept open: the run must end on its own
        }
        let mut output = Vec::new();
        let mut now = Duration::ZERO;
        let outcome = wait_for_live(
            &mut c,
            budget,
            || {
                now += Duration::from_millis(250);
                now
            },
            |l| output.push(l),
        );
        (outcome, output, c, h)
    }

    #[test]
    fn live_query_refresh_borrows_one_frame_and_repays_it_before_the_next_burst() {
        use crate::protocol::{Envelope, encode, ev};
        use crate::transport::{Incoming, mem_pair};
        use serde_json::json;

        let (transport, mut brain) = mem_pair();
        let (backends, h) = fakes::backends(Some(FAKE_TARGET));
        let mut cfg = ClientConfig::new("freefall-windows/test");
        cfg.scope = CaptureScope::Private { display: 1, binding: FAKE_TARGET, name: "Test".into() };
        let mut c = Client::new(cfg, transport, backends);
        assert!(c.capture_once().unwrap());
        brain.send_text(encode(ev::LIVE_STATE, None, 0., 1, &json!({"on":true}))).unwrap();
        for i in 1..=26 {
            let query = json!({"query_id":i.to_string(),"out_of_view":true});
            brain.send_text(encode(ev::AX_QUERY, None, 0., i + 1, &query)).unwrap();
        }
        brain.send_text(encode(ev::LIVE_STATE, None, 0., 28, &json!({"on":false}))).unwrap();
        let mut ticks = 0;
        let elapsed = || {
            // Two clock reads per event, one extra after a scheduled grab.
            let now = Duration::from_millis(ticks * 10);
            *h.tree.borrow_mut() = vec![crate::privacy::AxNode {
                role: "button".into(),
                title: Some(ticks.to_string()),
                enabled: true,
                owner: Some(FAKE_TARGET),
                rect: [10, 10, 80, 30],
                ..Default::default()
            }];
            ticks += 1;
            now
        };
        wait_for_live(&mut c, Duration::from_secs(1), elapsed, |_| {}).unwrap();
        let mut tables = Vec::new();
        let mut answers = 0;
        while let Some(message) = brain.recv(Duration::ZERO).unwrap() {
            if let Incoming::Text(text) = message {
                let e: Envelope = serde_json::from_str(&text).unwrap();
                if e.kind == ev::AX_ELEMENTS {
                    tables.push(answers);
                } else if e.kind == ev::AX_RESULT {
                    answers += 1;
                }
            }
        }
        assert_eq!(answers, 26);
        // Initial, ahead of answer 1, scheduled after 500 ms, ahead of answer 26.
        assert_eq!(tables, [0, 0, 25, 25]);
        assert!(h.desktop_reads.borrow().is_empty());
        assert!(h.posted.borrow().is_empty());
    }

    #[test]
    fn live_runs_every_line_of_an_act_past_listening_and_ends_when_live_goes_off() {
        use crate::protocol::ev;
        use serde_json::json;
        let act = json!({"cmds": [
            {"cmd_id": "a1", "line": "click 10 10", "frame_seq": 1, "mode": "drive"},
            {"cmd_id": "a2", "line": "type \"hi\"", "frame_seq": 1, "mode": "drive"},
            {"cmd_id": "a3", "line": "press enter", "frame_seq": 1, "mode": "drive"}
        ]});
        let second = json!({"cmds": [{"cmd_id": "b1", "line": "click 20 20", "frame_seq": 1, "mode": "drive"}]});
        let script = [
            (ev::LIVE_STATE, json!({"on": true, "provider": "gemini-live", "fps": 1.0, "audio_rate": 24000})),
            (ev::LABEL_UPDATED, json!({"label": "Working"})),
            (ev::COMMANDS, act),
            // The brain says Listening after each Live act: the session goes on.
            (ev::LABEL_UPDATED, json!({"label": "Listening"})),
            (ev::COMMANDS, second),
            (ev::LABEL_UPDATED, json!({"label": "Listening"})),
            (ev::LIVE_STATE, json!({"on": false, "provider": "gemini-live"})),
        ];
        let (outcome, output, c, h) = live_run(&script, 50, false, Duration::MAX, vec![]);
        assert_eq!(outcome, Ok(()), "{output:?}");
        assert_eq!(output, ["live: on (gemini-live)", "live: off"]);
        let ran: Vec<(&str, bool)> = c.results.iter().map(|r| (r.cmd_id.as_str(), r.ok)).collect();
        assert_eq!(ran, [("a1", true), ("a2", true), ("a3", true), ("b1", true)], "{:?}", c.results);
        assert!(!h.posted.borrow().is_empty(), "Drive posted the lines");
        assert!(!c.stopped());
    }

    #[test]
    fn live_that_could_not_start_or_broke_off_fails_with_the_brains_reason() {
        use crate::protocol::ev;
        use serde_json::json;
        let off = [(ev::LIVE_STATE, json!({"on": false, "provider": "gemini-live", "error": "invalid key"}))];
        let (outcome, _, _, _) = live_run(&off, 0, false, Duration::MAX, vec![]);
        assert_eq!(outcome, Err("Live mode ended: invalid key".into()));
    }

    #[test]
    fn live_ends_quietly_when_the_brain_closes_or_time_is_up() {
        let (outcome, output, _, _) = live_run(&[], 3, true, Duration::MAX, vec![]);
        assert_eq!(outcome, Ok(()));
        assert_eq!(output, ["live: the brain closed the session"]);
        // --seconds with --live: a limit the person asked for, not a failure.
        let (outcome, output, _, h) = live_run(&[], 0, false, Duration::from_secs(3), vec![]);
        assert_eq!(outcome, Ok(()));
        assert_eq!(output, ["live: the time limit was reached"]);
        assert!(*h.grabs.borrow() >= 2, "frames kept going while Live waited");
    }

    #[test]
    fn esc_twice_ends_a_live_run_and_lets_go_of_what_is_held() {
        use crate::protocol::ev;
        use crate::safety::{UserEvent, UserEventKind};
        use serde_json::json;
        let esc = |t| UserEvent { kind: UserEventKind::KeyDown { escape: true }, tag: 0, t };
        let hold = json!({"cmds": [{"cmd_id": "h1", "line": "hold shift", "frame_seq": 1, "mode": "drive"}]});
        let script = [(ev::LIVE_STATE, json!({"on": true})), (ev::COMMANDS, hold)];
        let user = vec![vec![], vec![], vec![], vec![esc(1.0), esc(1.2)]];
        let (outcome, _, c, h) = live_run(&script, 0, false, Duration::MAX, user);
        assert_eq!(outcome, Ok(()));
        assert!(c.stopped());
        assert_eq!(c.stop_reason(), Some("Esc pressed twice"));
        assert!(h.held.borrow().is_empty(), "shift was let go");
    }
}
