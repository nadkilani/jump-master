//! One client session with the brain: send frames and element tables, run the
//! brain's commands through the mode gate, answer confirmations and queries.
//!
//! Defaults are the safe ones: dry-run mode (plan, post nothing), full-screen
//! capture unless the user picks Private mode, confirmations denied by a
//! client without UI, Esc twice stops everything.

use std::collections::VecDeque;
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::backend::{self, AxAction, Backends, FrontFocus, Reveal};
use crate::geometry::{self, Placement};
use crate::lines::{self, Line};
use crate::media::{self, MediaKind};
use crate::pace::Pace;
use crate::plan::{self, Mapping};
use crate::privacy::{self, CapturePlan, CaptureScope, FrameGuard, Refusal, TargetBinding, WindowInfo};
use crate::protocol::*;
use crate::safety::{self, ConfirmPolicy, Decision, InputArbiter, UserEvent};
use crate::transport::{Incoming, Transport};

#[derive(Debug, Clone)]
pub struct ClientConfig {
    /// `client` in session.create, e.g. "freefall-windows/0.2".
    pub client_name: String,
    pub mode: Mode,
    pub scope: CaptureScope,
    pub drive_consent: bool,
    pub confirm: ConfirmPolicy,
    /// `platform` in session.create (macos, windows, linux): the brain plans
    /// ctrl shortcuts on Windows and Linux. From the client name by default.
    pub platform: Option<String>,
    /// Advertise `draw.marks` and accept the marks lines (lines::parse_with):
    /// the Jump Master app draws them. Guide only (runner::parse_args).
    pub draw_marks: bool,
    /// How fast this client's own input goes out (#14). Never the checks.
    pub pace: Pace,
    /// `open` may start what the person approved (#18). Off: dry-run only.
    pub open: bool,
    /// Advertise `routines` (runner::parse_args `--routines`, bound app only).
    pub routines: bool,
    /// The person chose this display (`--display N`, #23): its frames say
    /// where they are (`region`), and if it goes away the run ends.
    pub display_chosen: bool,
    /// The whole desktop (`--desktop`): before every frame, the full-screen
    /// scope moves to the display that holds the app in front. Frames say
    /// where they are (`region`).
    pub follow_front: bool,
}

impl ClientConfig {
    pub fn new(client_name: &str) -> Self {
        ClientConfig {
            client_name: client_name.to_string(),
            mode: Mode::DryRun,
            scope: CaptureScope::FullScreen { display: 1 },
            drive_consent: false,
            confirm: ConfirmPolicy::Deny,
            platform: platform_of(client_name).map(str::to_string),
            draw_marks: false,
            pace: Pace::Normal,
            open: false,
            routines: false,
            display_chosen: false,
            follow_front: false,
        }
    }
}

/// Drains the user's input since the last call (the OS monitor).
pub type UserMonitor = Box<dyn FnMut() -> Vec<UserEvent>>;

// Frame mappings by seq, up to four a second. A command names the frame its
// model saw, and a thinking model can take longer than 16 s, so one may be a
// minute's worth old, like the macOS app (64). One that needs the person's OK
// can wait ten minutes for it: the screen is compared again before it runs,
// so it may be older. A mapping is a few numbers.
const KEEP_FRAMES: usize = 64;
const KEEP_REVIEWED: usize = 4096;
/// The longest `client.state` is held back after a command ran. The app
/// needs time to move focus, and the brain waits for this report before a
/// Space, a Return or a sentence goes out, so it leaves as soon as the focus
/// has settled: see [`STATE_SETTLE`].
pub const STATE_LAG: Duration = Duration::from_millis(1200);
/// The report after a command goes out early, once this long has passed
/// since the command ran and two reads of the focus [`SETTLE_GAP`] apart say
/// the same. The brain trusts a report from this long after a line that may
/// have moved focus (its FOCUS_REPORT_LAG_S, a little less). Most clicks
/// settle at once, so the wait before the next typed sentence is about a
/// third of a second instead of 1.2 s; an app still moving focus gets the
/// whole [`STATE_LAG`].
pub const STATE_SETTLE: Duration = Duration::from_millis(250);
pub const SETTLE_GAP: Duration = Duration::from_millis(90);
/// `ax_focus.id` is at most this many characters.
const FOCUS_ID_LIMIT: usize = 200;
/// The pointer is compared this coarsely, to keep traffic low (as on macOS).
const POINTER_STEP: f64 = 50.0;
const KEEP_TABLES: usize = 32;
/// Steps an `ax.query` `reveal` takes at most: each one scroll or one look
/// at where the element is now.
pub const REVEAL_TRIES: u32 = 8;
/// The wait after each step of a reveal, for the app to scroll and its
/// accessibility tree to follow.
pub const REVEAL_SETTLE: Duration = Duration::from_millis(120);
/// An `ax.query` `find_item` that finds no item of the name walks the
/// app's lists for their names: at most this many items, for at most this
/// long, this many items a step, asking the user monitor before each step.
pub const ITEM_WALK_MAX: usize = privacy::MAX_ITEM_NAMES;
pub const ITEM_WALK_TIME: Duration = Duration::from_millis(1500);
pub const ITEM_WALK_STEP: usize = 50;
/// The end of every `reveal_error`: the brain never clicks after one.
const NOTHING: &str = "nothing was clicked";

/// What one `ax.query` read (`Client::read_for_query`).
struct QueryRead {
    elements: Vec<AxElement>,
    frame: Option<[u32; 2]>,
    unreadable: bool,
    out_of_view: Option<Vec<AxElement>>,
    owner: Option<TargetBinding>,
}
/// After the window in front changes on the whole desktop, frames (and the
/// element table with each) go out at the fastest rate for this long: an
/// app that just opened fills in its window over the next moments.
pub const FRONT_SETTLE: Duration = Duration::from_secs(2);
/// After an action, frames go out at the fastest rate for this long: a page
/// often answers just after the first frame, and the brain waits 1.5 s for it.
pub const ACT_SETTLE: Duration = Duration::from_secs(2);
/// Past [`FRONT_SETTLE`], frames stay at the fastest rate up to this long
/// after the window in front changed while its part of the table is still
/// filling in: it gave no element, or differs from the read before. A
/// folder, Settings or Paint fills in over several seconds, and at the
/// idle second-long gap each step of that reached the list late.
pub const FRONT_FILL: Duration = Duration::from_secs(10);
/// Captures in a row the OS failed (the display went away, the grab failed)
/// before the run ends with the reason. A failed capture sends the brain
/// nothing and the next refresh, a second later, tries again: about half a
/// minute of failures.
pub const MAX_CAPTURE_FAILURES: u32 = 30;
/// Frames held this long (seconds) go into `client.state` as
/// `frames_held`: the brain starts no turn until they flow again, and the
/// app says why. Shorter holds only refuse input.
pub const HOLD_REPORT_AFTER: f64 = 2.0;
/// A website that is never shared must be gone this long before frames flow
/// again: a browser can still paint the old page after its address changed.
/// As long, the focused control is not read again after it was on one.
pub const SITE_GONE: Duration = Duration::from_secs(1);
/// Why no frame went out this time, besides an OS failure.
enum Planned {
    /// Capture this, with the known password fields masked.
    Plan(CapturePlan),
    /// Windows could not establish where to mask. Retry without taking a picture.
    HoldMask,
    /// A browser shows a website that is never shared, or does not say which.
    HoldSite(String),
    /// Nothing to capture (Private mode, the target has no window on screen).
    Refused(Refusal),
}
/// A bound app's windows, on whichever display.
const EVERYWHERE: [f64; 4] = [-1e6, -1e6, 2e6, 2e6];
const MASK_HOLD: &str = "frame held: Windows could not check password field locations";
/// Capture caps (#6), whatever the refresh asks for: at most one scheduled
/// screen frame per [`MIN_REFRESH`] (240 a minute), and frames of at most
/// [`MAX_FRAME_BYTES_PER_SEC`] on average, about 117 MiB a minute. A larger
/// frame waits longer before the next. Frames are encoded and sent one at
/// a time, never queued, so a superseded frame is never sent.
pub const MIN_REFRESH: Duration = Duration::from_millis(250);
pub const MAX_FRAME_BYTES_PER_SEC: u64 = 2_048_000;
pub const MAX_CAPTURES_PER_MINUTE: u64 = 60_000 / MIN_REFRESH.as_millis() as u64;
pub const MAX_FRAME_BYTES_PER_MINUTE: u64 = MAX_FRAME_BYTES_PER_SEC * 60;

const POINTER_REFUSAL_HINT: &str =
    "Background pointer input refused. Check that the requested point is inside the target window and unobstructed.";
const KEYBOARD_REFUSAL_HINT: &str = "Background keyboard/text input refused. Check that the target window is still open and the intended field is selected.";

struct InputRefusal {
    cmd_id: String,
    hint: &'static str,
}

/// Only attribute refusals when the plan identifies exactly one input family.
fn refusal_hint(events: &[plan::PlannedEvent]) -> Option<&'static str> {
    let (mut pointer, mut keys) = (false, false);
    for e in events {
        match e {
            plan::PlannedEvent::MouseMove { .. }
            | plan::PlannedEvent::MouseDown { .. }
            | plan::PlannedEvent::MouseUp { .. }
            | plan::PlannedEvent::Scroll { .. } => pointer = true,
            plan::PlannedEvent::KeyDown { .. }
            | plan::PlannedEvent::KeyUp { .. }
            | plan::PlannedEvent::Unicode { .. } => keys = true,
            plan::PlannedEvent::Sleep { .. } => {}
        }
    }
    match (pointer, keys) {
        (true, false) => Some(POINTER_REFUSAL_HINT),
        (false, true) => Some(KEYBOARD_REFUSAL_HINT),
        _ => None,
    }
}

/// The contiguous run of private observations with the same layout: the same
/// region, frame size and element table. Pixels may differ inside a run (a
/// blinking caret, a spinner, a video), so a step planned on any frame of the
/// run still means the same controls. `jpeg` is the latest image and `still`
/// says whether it equals the one before, which only paces the refresh.
struct StableView {
    first: u32,
    mapping: Mapping,
    table: u32,
    jpeg: Vec<u8>,
    still: bool,
}

pub struct Client<T: Transport> {
    pub cfg: ClientConfig,
    t: T,
    b: Backends,
    started: Instant,
    ids: u64,
    pub session: Option<String>,
    seq: u32,
    frames: VecDeque<(u32, Mapping)>,
    /// Captures in a row the OS failed; a frame sent resets it.
    capture_failures: u32,
    pub(crate) refresh_due: bool,
    stable: Option<StableView>,
    /// The size of the last frame of the shared app, for the capture caps.
    last_frame_bytes: u64,
    guard: FrameGuard,
    tables: VecDeque<(String, Vec<AxElement>)>,
    last_table: Option<(Vec<AxElement>, [u32; 2])>,
    /// The last table's `front_unread`: a table that differs only in it is
    /// sent in full, not as `unchanged`.
    last_front_unread: Option<FrontUnread>,
    /// The last table's `page_text`, the same way.
    last_page_text: Option<String>,
    table_serial: u32,
    arbiter: InputArbiter,
    /// Commands not finished yet, the running one first.
    queue: VecDeque<WireCommand>,
    /// When the `wait` at the front of the queue is over.
    wake: Option<Instant>,
    /// When the pace's pause before the command at the front is over, and
    /// which command it was taken for (#14).
    pace_wake: Option<(String, Instant)>,
    /// The pace's pause before each line; tests shorten it.
    pub pace_pause: Duration,
    /// Sleeps the gap between typed pieces; tests use a simulated clock.
    sleeper: Box<dyn FnMut(Duration)>,
    /// Results not sent yet.
    finished: Vec<CommandResult>,
    stopped: bool,
    /// The OS user-input monitor (low-level hooks on Windows), polled between
    /// brain messages and before every command, so takeover and Esc twice
    /// fire while a batch runs.
    monitor: Option<UserMonitor>,
    /// The last command that ran, and when: `ax_focus.after_cmd`.
    last_ran: Option<(String, Instant)>,
    /// The last `client.state` sent, its pointer rounded to POINTER_STEP.
    last_state: Option<ClientState>,
    /// `after_cmd` of the last `client.state` sent: each command that ran
    /// gets one report after [`STATE_LAG`], even an unchanged one.
    reported_after: Option<String>,
    /// See [`STATE_LAG`]; tests shorten it.
    pub state_lag: Duration,
    /// See [`STATE_SETTLE`]; tests shorten it.
    pub state_settle: Duration,
    /// The focus last read while waiting for it to settle after `last_ran`,
    /// and when it was first read that way.
    settling: Option<(FrontFocus, Instant)>,
    /// The command whose report went out early: nothing more to wait for.
    settled_for: Option<String>,
    /// Local-only notes (never sent to the brain or a model).
    pub log: Vec<String>,
    /// Local hints for the terminal. Drained after each pump.
    pub(crate) ink_hints: Vec<String>,
    pub said: Vec<String>,
    pub labels: Vec<String>,
    pub results: Vec<CommandResult>,
    /// Local Windows diagnostics, kept separate from the session log and wire results.
    refusals: Vec<InputRefusal>,
    /// Frames held now: why, and since when (session clock). Input that
    /// would post is refused as stale_target while it lasts.
    hold: Option<(String, f64)>,
    /// The hold went out in `client.state` (it lasted `hold_report_after`).
    hold_reported: bool,
    /// The hold is for a website that is never shared ([`Client::hold_site`]).
    site_held: bool,
    /// Since when no such website shows, while `site_held`.
    site_gone: Option<Instant>,
    /// When the window in front was last found on one, by a report of its focus.
    focus_private: Option<Instant>,
    /// The hold is for the window in front, not for what is in the picture.
    front_held: bool,
    /// See [`SITE_GONE`]; tests shorten it.
    pub site_gone_after: Duration,
    /// See [`HOLD_REPORT_AFTER`]; tests shorten it.
    pub hold_report_after: f64,
    /// The first frame seq after the shared app moved to another display
    /// (#31). A command planned on an earlier frame is refused as
    /// stale_target: its coordinates are on the old display.
    geometry_from: u32,
    /// The brain closed the connection (`pump` then returns an error).
    brain_closed: bool,
    /// The whole desktop: the window in front at the last look
    /// ([`Client::watch_front`]), and when it last changed.
    front_seen: Option<Option<u64>>,
    front_moved: Option<Instant>,
    /// When the last action was posted, or was about to be.
    acted: Option<Instant>,
    /// The last whole-desktop read: the window in front gave no element, or
    /// the table differs from the one before ([`FRONT_FILL`]).
    front_filling: bool,
}

/// A page's text as `ax.elements` carries it: at most [`MAX_PAGE_TEXT`]
/// characters, so a backend that read more still sends a valid table.
fn page_text_cap(text: String) -> String {
    match text.char_indices().nth(MAX_PAGE_TEXT) {
        Some((cut, _)) => text[..cut].to_string(),
        None => text,
    }
}

impl<T: Transport> Client<T> {
    pub fn new(cfg: ClientConfig, t: T, b: Backends) -> Self {
        let guard = FrameGuard::new(&cfg.scope);
        Client {
            cfg,
            t,
            b,
            started: Instant::now(),
            ids: 0,
            session: None,
            seq: 0,
            frames: VecDeque::new(),
            capture_failures: 0,
            refresh_due: false,
            stable: None,
            last_frame_bytes: 0,
            guard,
            tables: VecDeque::new(),
            last_table: None,
            last_front_unread: None,
            last_page_text: None,
            table_serial: 0,
            arbiter: InputArbiter::new(),
            queue: VecDeque::new(),
            wake: None,
            pace_wake: None,
            pace_pause: crate::pace::SLOW_PAUSE,
            sleeper: Box::new(std::thread::sleep),
            finished: Vec::new(),
            stopped: false,
            monitor: None,
            last_ran: None,
            last_state: None,
            reported_after: None,
            state_lag: STATE_LAG,
            state_settle: STATE_SETTLE,
            settling: None,
            settled_for: None,
            log: Vec::new(),
            ink_hints: Vec::new(),
            said: Vec::new(),
            labels: Vec::new(),
            results: Vec::new(),
            refusals: Vec::new(),
            hold: None,
            hold_reported: false,
            site_held: false,
            site_gone: None,
            focus_private: None,
            front_held: false,
            site_gone_after: SITE_GONE,
            hold_report_after: HOLD_REPORT_AFTER,
            geometry_from: 0,
            brain_closed: false,
            front_seen: None,
            front_moved: None,
            acted: None,
            front_filling: false,
        }
    }

    /// The brain closed the connection: nothing more will come.
    pub fn brain_closed(&self) -> bool {
        self.brain_closed
    }

    /// Why frames are held now, if they are.
    pub fn frames_held(&self) -> Option<&str> {
        self.hold.as_ref().map(|(why, _)| why.as_str())
    }

    pub fn now(&self) -> f64 {
        self.started.elapsed().as_secs_f64()
    }

    pub fn stopped(&self) -> bool {
        self.stopped
    }

    /// Why everything stopped: Esc pressed twice, or the input monitor stopped.
    pub fn stop_reason(&self) -> Option<&str> {
        self.arbiter.kill.reason()
    }

    fn send(&mut self, kind: &str, data: &impl Serialize) -> Result<(), String> {
        self.ids += 1;
        let text = encode(kind, self.session.as_deref(), self.now(), self.ids, data);
        self.t.send_text(text)
    }

    fn binding(&self) -> Option<TargetBinding> {
        self.cfg.scope.binding()
    }

    /// Send `session.create` and wait for `session.created`.
    pub fn start(&mut self, timeout: Duration) -> Result<SessionCreated, String> {
        let mut modes = vec![Mode::DryRun];
        if self.cfg.mode != Mode::DryRun {
            modes.push(self.cfg.mode);
        }
        let target_app = match &self.cfg.scope {
            CaptureScope::Private { name, .. } => Some(name.clone()),
            CaptureScope::FullScreen { .. } => None,
        };
        let mut capabilities = vec![CAPABILITIES[0].to_string()];
        // Element tables: of the bound target, or on the whole desktop of
        // the window in front, when the backend reads it.
        if target_app.is_some() || self.desktop_elements() {
            capabilities.push(CAPABILITIES[1].to_string());
        }
        if self.cfg.draw_marks {
            capabilities.push(DRAW_MARKS.to_string());
        }
        if self.cfg.routines && target_app.is_some() {
            capabilities.push(ROUTINES.to_string());
        }
        // The brain uses the first display until the frame metadata arrives.
        let mut displays = self.b.capture.displays();
        let shown = self.cfg.scope.display();
        if self.cfg.platform.as_deref() == Some("windows")
            && let Some(index) = displays.iter().position(|d| d.id == shown)
        {
            displays[..=index].rotate_right(1);
        }
        let create = SessionCreate {
            client: self.cfg.client_name.clone(),
            displays,
            modes,
            mode: self.cfg.mode,
            input_backend: if self.cfg.mode.posts_nothing() {
                "dry-run".into()
            } else {
                self.b.input.name().into()
            },
            target_app,
            capabilities,
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            platform: self.cfg.platform.clone(),
        };
        self.send(ev::SESSION_CREATE, &create)?;
        let deadline = Instant::now() + timeout;
        while Instant::now() < deadline {
            if let Some(BrainEvent::SessionCreated(c)) = self.pump(deadline - Instant::now())? {
                return Ok(c);
            }
        }
        Err("no session.created from the brain".into())
    }

    pub fn send_text(&mut self, text: &str) -> Result<(), String> {
        self.send(ev::INPUT_TEXT_APPEND, &json!({ "text": text }))
    }

    /// Capture and send one frame if the scope allows it, then the target's
    /// element table (Private mode). Returns whether a frame was sent.
    pub fn capture_once(&mut self) -> Result<bool, String> {
        if self.stopped || self.guard.tripped().is_some() {
            return Ok(false);
        }
        // Live layout first (#748): bounds, windows and input must agree
        // with the OS right now, not with startup coordinates.
        self.b.capture.refresh();
        let windows = self.b.capture.windows();
        // The shared app moved to another display, or is split across two (#31).
        if let Some(why) = self.follow_app(&windows) {
            return self.hold_frames(why);
        }
        self.follow_front(&windows);
        let display = self.cfg.scope.display();
        // A display can go away between captures (lid closed, monitor
        // unplugged, a resolution change): no frame this time.
        let Some(bounds) = self.b.capture.display_bounds(display) else {
            // A display the person chose is never swapped for another (#23).
            if self.cfg.display_chosen {
                return Err(format!("Display {display} was disconnected, so Freefall stopped sharing it."));
            }
            return self.capture_failed(format!("UnknownDisplay {display}"));
        };
        let plan = match self.frame_plan(bounds, &windows) {
            Planned::Plan(plan) => plan,
            Planned::HoldMask => return self.hold_frames(MASK_HOLD.into()),
            Planned::HoldSite(why) => return self.hold_site(why),
            Planned::Refused(why) => {
                self.stable = None;
                self.log.push(format!("no frame: {why:?}"));
                return Ok(false);
            }
        };
        // Commands run in this same loop, so every input acknowledged so far
        // was posted before this instant and none during the grab.
        let captured = self.now();
        // A grab can fail for a moment (a window closed or moved between the
        // window list and the read, a device reset): no frame this time.
        let frame = match self.b.capture.grab(display, &plan) {
            Ok(frame) => frame,
            Err(why) => {
                // A target that exited, or whose pid was reused, stops
                // capture for good, as a frame from it would.
                if let Some(target) = self.binding()
                    && !self.guard.allow(Some(target), self.b.probe.as_ref())
                {
                    self.log
                        .push(format!("capture stopped: {}", self.guard.tripped().unwrap_or("guard")));
                    return Ok(false);
                }
                return self.capture_failed(why);
            }
        };
        self.capture_failures = 0;
        if !self.guard.allow(frame.owner, self.b.probe.as_ref()) {
            self.stable = None;
            self.log
                .push(format!("capture stopped: {}", self.guard.tripped().unwrap_or("guard")));
            return Ok(false);
        }
        // The page may have changed before the grab: it is not sent then.
        if self.site_shows(plan.region)? {
            return Ok(false);
        }
        // Frames flow again: the brain hears it before the frame arrives.
        self.release_hold()?;
        self.seq += 1;
        let seq = self.seq;
        let size = [frame.width, frame.height];
        self.t
            .send_binary(media::encode(MediaKind::ScreenFrame, self.now(), seq, &frame.jpeg))?;
        let private = plan.keep.is_some();
        let meta = FrameMeta {
            seq,
            width: frame.width,
            height: frame.height,
            display,
            scale: frame.width as f64 / plan.region[2],
            changed_rect: None,
            region: (private || self.cfg.display_chosen || self.cfg.follow_front).then_some(plan.region),
            windows: plan.windows,
            captured: Some(captured),
        };
        self.send(ev::FRAME_META, &meta)?;
        self.frames.push_back((
            seq,
            Mapping {
                region: plan.region,
                frame: size,
            },
        ));
        while self.frames.len() > KEEP_REVIEWED {
            self.frames.pop_front();
        }
        self.last_frame_bytes = frame.jpeg.len() as u64;
        if self.desktop_elements() && !self.send_desktop_table(seq, plan.region, size)? {
            return Ok(true);
        }
        if let Some(target) = self.binding() {
            if !self.send_table(target, seq, plan.region, size)? {
                return Ok(true);
            }
            let mapping = Mapping { region: plan.region, frame: size };
            let serial = self.table_serial;
            match self.stable.as_mut().filter(|view| view.mapping == mapping && view.table == serial) {
                Some(view) => {
                    view.still = view.jpeg == frame.jpeg;
                    view.jpeg = frame.jpeg;
                }
                None => {
                    self.stable = Some(StableView {
                        first: seq,
                        mapping,
                        table: serial,
                        jpeg: frame.jpeg,
                        still: false,
                    });
                }
            }
        }
        Ok(true)
    }

    /// A capture the OS failed: nothing goes to the brain and the next
    /// refresh tries again; [`MAX_CAPTURE_FAILURES`] in a row end the run.
    fn capture_failed(&mut self, why: String) -> Result<bool, String> {
        self.capture_failures += 1;
        if self.capture_failures >= MAX_CAPTURE_FAILURES {
            return Err(format!("capture failed {MAX_CAPTURE_FAILURES} times in a row: {why}"));
        }
        self.log.push(format!("no frame: {why}"));
        Ok(false)
    }

    /// What one frame may show, with the password fields to black out of
    /// it (#17). Every path that grabs pixels plans through here: sent
    /// frames and the recheck before a reviewed or Private-mode step.
    fn frame_plan(&mut self, bounds: [f64; 4], windows: &[WindowInfo]) -> Planned {
        let mut plan = match privacy::plan_capture(&self.cfg.scope, bounds, windows) {
            Ok(plan) => plan,
            Err(why) => return Planned::Refused(why),
        };
        let mut site = self.b.ax.private_site(self.binding(), plan.region);
        // Input was refused for the window in front on another display: this
        // holds until that window goes, or the brain would plan it again.
        if site.is_none() && self.front_held {
            site = self.b.ax.private_front();
            self.front_held = site.is_some();
        }
        if let Some(why) = site {
            self.site_gone = None;
            return Planned::HoldSite(why);
        }
        if self.site_held
            && let Some((why, _)) = &self.hold
            && self.site_gone.get_or_insert_with(Instant::now).elapsed() < self.site_gone_after
        {
            return Planned::HoldSite(why.clone());
        }
        // A failed Windows query is different from a successful empty scan.
        // Keep the reason generic so provider details stay out of client.state.
        let windows_mask = self.cfg.platform.as_deref() == Some("windows");
        let secure = match self.b.ax.secure_fields(self.binding()) {
            Ok(rects) if windows_mask && rects.iter().any(|r| !geometry::maskable(r)) => return Planned::HoldMask,
            Ok(rects) => rects,
            Err(_) if windows_mask => return Planned::HoldMask,
            Err(why) => {
                self.log.push(format!("password fields not checked: {}", held_reason(&why)));
                Vec::new()
            }
        };
        plan.mask = secure
            .iter()
            .filter(|r| geometry::maskable(r) && geometry::intersect(**r, plan.region).is_some())
            .copied()
            .collect();
        Planned::Plan(plan)
    }

    /// Send nothing this time and say why: in the log at once, in
    /// `client.state` once the hold has lasted [`HOLD_REPORT_AFTER`]. The
    /// next capture comes sooner than after a failure.
    fn hold_frames(&mut self, why: String) -> Result<bool, String> {
        let now = self.now();
        let changed = match &mut self.hold {
            Some((held, _)) if *held == why => false,
            Some((held, _)) => {
                *held = why.clone();
                true
            }
            None => {
                self.hold = Some((why.clone(), now));
                true
            }
        };
        if changed {
            self.log.push(why);
        }
        // Nothing is seen while frames are held: a review or a plan from
        // before the hold needs a fresh view after it (#50).
        self.stable = None;
        self.refresh_due = true;
        let since = self.hold.as_ref().map_or(now, |(_, since)| *since);
        if self.hold_reported && changed {
            self.report_hold()?;
        } else if !self.hold_reported && now - since >= self.hold_report_after {
            self.hold_reported = true;
            self.report_hold()?;
        }
        Ok(false)
    }

    /// [`Client::hold_frames`] for a website that is never shared: the
    /// focused control, which can name what is on the page, is not read
    /// either until frames flow again.
    fn hold_site(&mut self, why: String) -> Result<bool, String> {
        self.site_held = true;
        self.hold_frames(held_reason(&why))
    }

    /// Whether a website that is never shared shows in `region` now. Asked
    /// after each read of the screen and before it is sent, since the person
    /// can open one at any moment. When it does, everything is held.
    fn site_shows(&mut self, region: [f64; 4]) -> Result<bool, String> {
        match self.b.ax.private_site(self.binding(), region) {
            Some(why) => {
                self.site_gone = None;
                self.hold_site(why)?;
                Ok(true)
            }
            None => Ok(false),
        }
    }

    /// Whether input could reach a website that is never shared: one in the
    /// picture, or, without a bound app, in the window in front on any
    /// display, where keys go. Asked right before anything is posted: a
    /// site can open between two commands, by the first of them too.
    fn input_reaches_site(&mut self) -> Result<bool, String> {
        if let Some((_, m)) = self.frames.back().copied()
            && self.site_shows(m.region)?
        {
            return Ok(true);
        }
        match self.binding() {
            None => match self.b.ax.private_front() {
                Some(why) => {
                    self.front_held = true;
                    self.site_gone = None;
                    self.hold_site(why)?;
                    Ok(true)
                }
                None => Ok(false),
            },
            Some(_) => Ok(false),
        }
    }

    /// A frame is about to go out: the hold is over.
    fn release_hold(&mut self) -> Result<(), String> {
        self.site_held = false;
        self.site_gone = None;
        self.front_held = false;
        if self.hold.take().is_none() {
            return Ok(());
        }
        self.log.push("frames flow again".into());
        if std::mem::take(&mut self.hold_reported) {
            self.report_hold()?;
        }
        Ok(())
    }

    /// `client.state` now, whatever is queued: a hold that starts, changes
    /// or ends. It carries no focus (the brain then asks before Space or
    /// Return until the next report names one).
    fn report_hold(&mut self) -> Result<(), String> {
        if self.session.is_none() {
            return Ok(());
        }
        let Some(pointer) = self.b.input.pointer() else {
            return Ok(());
        };
        let state = self.state(self.b.input.held(), pointer, self.b.probe.frontmost(), None, None);
        self.last_state = None;
        self.send(ev::CLIENT_STATE, &state)
    }

    /// Windows, Private mode: capture follows the bound app to the display
    /// that shows its top window, without a new approval, because the
    /// scope is still that one app instance (#31). Returns a reason to
    /// hold frames when its window is split across displays.
    fn follow_app(&mut self, windows: &[WindowInfo]) -> Option<String> {
        let CaptureScope::Private { display, binding, .. } = &self.cfg.scope else {
            return None;
        };
        if self.cfg.platform.as_deref() != Some("windows") {
            return None;
        }
        let (current, binding) = (*display, *binding);
        match geometry::placement(binding, &self.b.capture.displays(), windows) {
            Placement::On(display) if display != current => {
                self.follow_to(display);
                None
            }
            Placement::Split(displays) => Some(geometry::split_reason(&displays)),
            _ => None,
        }
    }

    /// The whole desktop: the frame shows the display of the app in front
    /// (its topmost window, or the display holding most of it). Each frame
    /// carries its own mapping, so a command planned on the last frame still
    /// lands where the model saw it. No app in front, or one with no window
    /// on a display, keeps the current display.
    fn follow_front(&mut self, windows: &[WindowInfo]) {
        if !self.cfg.follow_front {
            return;
        }
        let CaptureScope::FullScreen { display } = self.cfg.scope else {
            return;
        };
        let Some(front) = self.b.probe.frontmost() else {
            return;
        };
        let next = match geometry::placement(front, &self.b.capture.displays(), windows) {
            Placement::On(d) => d,
            Placement::Split(ds) => ds[0],
            Placement::Hidden => return,
        };
        if next != display {
            self.log.push(format!("the window in front is on display {next}"));
            self.cfg.scope = CaptureScope::FullScreen { display: next };
        }
    }

    /// The whole desktop with element tables: when another window comes to
    /// the front (alt+tab, an app that opened, Start), the next frame and
    /// its table are due now, and frames come at the fastest rate for
    /// [`FRONT_SETTLE`]. Called whenever the session looks for a message,
    /// about ten times a second.
    pub fn watch_front(&mut self) {
        if !self.desktop_elements() {
            return;
        }
        let now = self.b.probe.front_window();
        if let Some(before) = self.front_seen
            && before != now
            && now.is_some()
        {
            self.refresh_due = true;
            self.front_moved = Some(Instant::now());
        }
        self.front_seen = Some(now);
    }

    /// Capture moves to `display`. Everything planned on the old display is
    /// dropped: commands that name an earlier frame or table are refused as
    /// stale_target, and the recheck before a step has no observation to
    /// match until a fresh frame is sent.
    fn follow_to(&mut self, display: u32) {
        if let CaptureScope::Private { display: current, .. } = &mut self.cfg.scope {
            self.log.push(format!("the shared app moved from display {current} to display {display}"));
            *current = display;
        }
        self.geometry_from = self.seq + 1;
        self.tables.clear();
        self.last_table = None;
        self.stable = None;
        self.last_frame_bytes = 0;
        self.refresh_due = true;
    }

    pub(crate) fn refresh_interval(&self, idle: &mut u32) -> Duration {
        // The window in front just changed: its table follows promptly, and
        // keeps following while that window is still filling in.
        if self.front_moved.is_some_and(|at| {
            let since = at.elapsed();
            since < FRONT_SETTLE || (self.front_filling && since < FRONT_FILL)
        }) {
            *idle = 0;
            return self.fastest_refresh();
        }
        if self.acted.is_some_and(|at| at.elapsed() < ACT_SETTLE) {
            *idle = 0;
            return self.fastest_refresh();
        }
        let Some(view) = &self.stable else { return Duration::from_secs(1); };
        let same = view.still;
        *idle = if same { (*idle + 1).min(4) } else { 0 };
        // No capture queue. At most four scheduled grabs/s and roughly 2 MiB/s.
        let ms = [250, 350, 550, 900, 1500][*idle as usize];
        Duration::from_millis(ms).max(self.fastest_refresh())
    }

    /// The shortest wait before the next scheduled frame, also after an
    /// action asked for a prompt one: the capture caps for the last frame's size.
    pub(crate) fn fastest_refresh(&self) -> Duration {
        let bytes = self.last_frame_bytes;
        MIN_REFRESH.max(Duration::from_millis(bytes * 1000 / MAX_FRAME_BYTES_PER_SEC))
    }

    ///
    /// False: a website that is never shared came up meanwhile, and nothing
    /// was sent.
    fn send_table(&mut self, target: TargetBinding, seq: u32, region: [f64; 4], size: [u32; 2]) -> Result<bool, String> {
        // A failed accessibility read (a busy or hung target app) sends an
        // empty table for this frame: the planner uses coordinates, and an
        // element line naming it is refused as stale_target.
        let tree = self.b.ax.tree(target, region, size).unwrap_or_else(|why| {
            self.log.push(format!("no table: {why}"));
            Vec::new()
        });
        let (elements, truncated) = privacy::element_table(&tree, target, size);
        // A desk's page text, read with the tree (None for every other backend).
        let text = self.b.ax.page_text().filter(|t| !t.is_empty()).map(page_text_cap);
        if self.site_shows(region)? {
            return Ok(false);
        }
        self.publish_table(seq, size, elements, truncated, None, text)?;
        Ok(true)
    }

    /// The whole desktop has element tables: no bound app, and a backend
    /// that reads the window in front.
    fn desktop_elements(&self) -> bool {
        self.binding().is_none() && self.b.ax.reads_desktop()
    }

    /// The whole desktop's table for the frame that shows `region` at
    /// `size`: the window in front and the taskbar. Also says whether the
    /// window in front gave any element, and when it gave none because its
    /// app is not answering, that (`front_unread`). A failed read gives an
    /// empty table, so the brain never keeps the last window's.
    fn read_desktop(&mut self, region: [f64; 4], size: [u32; 2]) -> (Vec<AxElement>, bool, bool, Option<FrontUnread>) {
        let (elements, truncated, front, _, unread) = self.read_desktop_of(region, size);
        (elements, truncated, front, unread)
    }

    /// [`Client::read_desktop`], and the app instance of the window in
    /// front when one was read.
    fn read_desktop_of(
        &mut self,
        region: [f64; 4],
        size: [u32; 2],
    ) -> (Vec<AxElement>, bool, bool, Option<TargetBinding>, Option<FrontUnread>) {
        match self.b.ax.desktop(region, size) {
            Ok(tree) => {
                if let Some(why) = &tree.front_refused {
                    self.log.push(format!("window in front not read: {why}"));
                }
                let (elements, truncated, front_rows) = privacy::desktop_table(&tree.roots, &tree.hidden, size);
                let owner = tree.roots.iter().find(|r| r.front).map(|r| r.owner);
                // Only when the table holds nothing of it: a window that
                // answered in part has its controls listed.
                let unread = tree.front_unread.filter(|_| front_rows == 0);
                (elements, truncated, front_rows > 0, owner, unread)
            }
            Err(why) => {
                self.log.push(format!("no table: {why}"));
                (Vec::new(), false, false, None, None)
            }
        }
    }

    /// What an `ax.query` answers: the elements of the bound target (on
    /// the whole desktop, of the window in front and the taskbar), the
    /// frame size, whether the window in front could not be read, and,
    /// when `out_of_view` asks, what is scrolled out of view and whose it
    /// is. Only that question has the backend note what is out of view, so
    /// the tables sent with frames are read as before.
    fn read_for_query(&mut self, last: Option<Mapping>, out_of_view: bool) -> QueryRead {
        if out_of_view {
            self.b.ax.note_out_of_view(true);
        }
        let (elements, frame, unreadable, owner) = match (self.binding(), last) {
            (Some(target), Some(m)) => {
                // A failed read answers with no elements, not the end of the session.
                let tree = self.b.ax.tree(target, m.region, m.frame).unwrap_or_else(|why| {
                    self.log.push(format!("no elements: {why}"));
                    Vec::new()
                });
                (privacy::element_table(&tree, target, m.frame).0, Some(m.frame), false, Some(target))
            }
            (Some(_), None) => (Vec::new(), None, false, None),
            (None, Some(m)) if self.desktop_elements() => {
                let (elements, _, front, owner, _) = self.read_desktop_of(m.region, m.frame);
                (elements, Some(m.frame), !front, owner)
            }
            (None, _) => (Vec::new(), None, true, None),
        };
        let hidden = out_of_view.then(|| {
            let found = self.b.ax.out_of_view();
            self.b.ax.note_out_of_view(false);
            owner.map(|o| privacy::out_of_view_table(&found, o)).unwrap_or_default()
        });
        QueryRead {
            elements,
            frame,
            unreadable,
            out_of_view: hidden,
            owner,
        }
    }

    /// `ax.query` `reveal`: scroll `want`, one of an earlier answer's
    /// `out_of_view`, into view and wait until it holds still there. It is
    /// found again in a fresh read by role and names, nearest to where it
    /// was; one that shows already (the person scrolled) is answered as it
    /// is when it is the only one of its kind. Then at most
    /// [`REVEAL_TRIES`] steps, each asking the user monitor first as a
    /// paced line does: Esc twice or the person's own input ends it. Never
    /// in Dry run or Guide, never while frames are held. Ok: the element
    /// with its rectangle read after the last scroll settled.
    fn reveal(&mut self, want: &AxElement, last: Option<Mapping>) -> Result<AxElement, String> {
        let m = self.may_scroll(last)?;
        let read = self.read_for_query(Some(m), true);
        let same = |e: &&AxElement| {
            e.role == want.role
                && (&e.title, &e.label, &e.placeholder, &e.id) == (&want.title, &want.label, &want.placeholder, &want.id)
        };
        let hidden = read.out_of_view.unwrap_or_default();
        let Some(el) = hidden
            .iter()
            .filter(same)
            .min_by_key(|e| (e.x - want.x).abs() + (e.y - want.y).abs())
            .cloned()
        else {
            let mut shown = read.elements.iter().filter(same);
            return match (shown.next(), shown.next()) {
                (Some(e), None) => Ok(AxElement { n: None, ..e.clone() }),
                (Some(_), Some(_)) => Err(format!("more than one of it shows now: {NOTHING}")),
                _ => Err(format!("it is no longer in the app: {NOTHING}")),
            };
        };
        let owner = read.owner.ok_or_else(|| format!("no app to scroll: {NOTHING}"))?;
        self.reveal_steps(owner, el, m)
    }

    /// Whether a reveal or a `find_item` may scroll the app now: never in
    /// Dry run or Guide, never once stopped or while frames are held, and
    /// only with a frame to place it on (its mapping).
    fn may_scroll(&self, last: Option<Mapping>) -> Result<Mapping, String> {
        if self.cfg.mode.posts_nothing() {
            return Err(format!("this mode never scrolls the app: {NOTHING}"));
        }
        if self.stopped {
            return Err(format!("stopped by the user: {NOTHING}"));
        }
        if self.hold.is_some() {
            return Err(format!("the screen is held: {NOTHING}"));
        }
        last.ok_or_else(|| format!("no frame yet: {NOTHING}"))
    }

    /// At most [`REVEAL_TRIES`] steps towards showing `el`, an element of
    /// `owner`'s, each asking the user monitor first as a paced line does,
    /// until it holds still in view: its rectangle read after the last
    /// scroll settled.
    fn reveal_steps(&mut self, owner: TargetBinding, el: AxElement, m: Mapping) -> Result<AxElement, String> {
        let mut settled: Option<[i64; 4]> = None;
        for _ in 0..REVEAL_TRIES {
            if self.poll_user()? != Decision::Ignore || self.stopped {
                return Err(format!("stopped by the user's own input: {NOTHING}"));
            }
            if self.site_shows(m.region)? {
                return Err(format!("the screen is held: {NOTHING}"));
            }
            match self.b.ax.reveal(owner, &el, m.region, m.frame) {
                Ok(Reveal::InView(r)) if settled == Some(r) => {
                    return Ok(AxElement {
                        side: None,
                        x: r[0],
                        y: r[1],
                        w: r[2],
                        h: r[3],
                        ..el
                    });
                }
                Ok(Reveal::InView(r)) => settled = Some(r),
                Ok(Reveal::Scrolled) => settled = None,
                Err(why) => return Err(format!("{why}: {NOTHING}")),
            }
            (self.sleeper)(REVEAL_SETTLE);
        }
        Err(format!("not in view after {REVEAL_TRIES} tries: {NOTHING}"))
    }

    /// `ax.query` `find_item`: look in the lists of the app (the window in
    /// front on the whole desktop) that make their items only when
    /// scrolled to for an item named exactly `name`, and scroll it into
    /// view as a reveal does. The same rules as a reveal: never in Dry run
    /// or Guide, and Esc twice or the person's own input stops it before
    /// each step. When no list has it, the names of their items, walked a
    /// step at a time up to [`ITEM_WALK_MAX`] items or [`ITEM_WALK_TIME`],
    /// so the brain can choose one and ask for it by that name: then the
    /// second value is Some, and the first an Err.
    fn find_item(&mut self, name: &str, last: Option<Mapping>) -> (Result<AxElement, String>, Option<Vec<String>>) {
        let m = match self.may_scroll(last) {
            Ok(m) => m,
            Err(why) => return (Err(why), None),
        };
        let read = self.read_for_query(Some(m), false);
        let Some(owner) = read.owner else {
            return (Err(format!("no app to look in: {NOTHING}")), None);
        };
        let stopped = |c: &mut Self| c.poll_user() != Ok(Decision::Ignore) || c.stopped;
        let stop = || Err(format!("stopped by the user's own input: {NOTHING}"));
        if stopped(self) {
            return (stop(), None);
        }
        if self.site_shows(m.region) != Ok(false) {
            return (Err(format!("the screen is held: {NOTHING}")), None);
        }
        match self.b.ax.find_item(owner, name, m.region, m.frame) {
            Err(why) => (Err(format!("{why}: {NOTHING}")), None),
            Ok(Some(node)) => match privacy::found_item(&node, owner) {
                Some(el) => (self.reveal_steps(owner, el, m), None),
                None => (Err(format!("that item cannot be shown: {NOTHING}")), None),
            },
            Ok(None) => {
                let began = Instant::now();
                let (mut walked, mut names) = (0, Vec::new());
                while walked < ITEM_WALK_MAX && began.elapsed() < ITEM_WALK_TIME {
                    if stopped(self) {
                        return (stop(), None);
                    }
                    if self.site_shows(m.region) != Ok(false) {
                        return (Err(format!("the screen is held: {NOTHING}")), None);
                    }
                    match self.b.ax.item_names(owner, ITEM_WALK_STEP.min(ITEM_WALK_MAX - walked)) {
                        Ok(Some(step)) => names.extend(step),
                        Ok(None) => break,
                        Err(why) => {
                            self.log.push(format!("item names: {why}"));
                            break;
                        }
                    }
                    walked += ITEM_WALK_STEP;
                }
                // Counts only, never a name: whether the lists could be walked.
                self.log.push(format!(
                    "item lookup: no item of that name; walked {} names in {} ms",
                    names.len(),
                    began.elapsed().as_millis()
                ));
                let why = format!("no item named that in the app's lists: {NOTHING}");
                (Err(why), Some(privacy::item_names(names)))
            }
        }
    }

    /// False as for [`Client::send_table`].
    fn send_desktop_table(&mut self, seq: u32, region: [f64; 4], size: [u32; 2]) -> Result<bool, String> {
        let (elements, truncated, front, unread) = self.read_desktop(region, size);
        if self.site_shows(region)? {
            return Ok(false);
        }
        let same = self.last_table.as_ref().is_some_and(|(e, s)| *e == elements && *s == size);
        self.front_filling = !(front && same);
        self.publish_table(seq, size, elements, truncated, unread, None)?;
        Ok(true)
    }

    /// Send a table for frame `seq`: `unchanged` when it equals the last,
    /// `front_unread` and `page_text` included.
    fn publish_table(
        &mut self,
        seq: u32,
        size: [u32; 2],
        elements: Vec<AxElement>,
        truncated: bool,
        front_unread: Option<FrontUnread>,
        page_text: Option<String>,
    ) -> Result<(), String> {
        if self.last_table.as_ref() == Some(&(elements.clone(), size))
            && self.last_front_unread == front_unread
            && self.last_page_text == page_text
            && let Some((table, _)) = self.tables.back()
        {
            let table = table.clone();
            return self.send(
                ev::AX_ELEMENTS,
                &AxElements {
                    table,
                    frame_seq: seq,
                    frame: size,
                    elements: None,
                    truncated: None,
                    unchanged: Some(true),
                    front_unread: None,
                    page_text: None,
                },
            );
        }
        self.table_serial += 1;
        let table = format!("t{}", self.table_serial);
        self.tables.push_back((table.clone(), elements.clone()));
        while self.tables.len() > KEEP_TABLES {
            self.tables.pop_front();
        }
        self.last_table = Some((elements.clone(), size));
        self.last_front_unread = front_unread;
        self.last_page_text = page_text.clone();
        self.send(
            ev::AX_ELEMENTS,
            &AxElements {
                table,
                frame_seq: seq,
                frame: size,
                elements: Some(elements),
                truncated: truncated.then_some(true),
                unchanged: None,
                front_unread,
                page_text,
            },
        )
    }

    /// Receive and handle at most one message, and carry on after a `wait`
    /// that is over. Returns early when a `wait` ends before `timeout`.
    pub fn pump(&mut self, timeout: Duration) -> Result<Option<BrainEvent>, String> {
        let left = |t: Instant| t.saturating_duration_since(Instant::now());
        let next = self.wake.into_iter().chain(self.pace_wake.as_ref().map(|(_, t)| *t)).min();
        let timeout = next.map_or(timeout, |t| timeout.min(left(t)));
        let text = match self.t.recv(timeout)? {
            // Only when nothing has arrived: a stop already sent comes first.
            None => {
                self.watch_front();
                self.run_queue()?;
                self.publish_state()?;
                return Ok(None);
            }
            // Agent voice (Live mode) is the app's to play, never this
            // client's: dropped quietly. Voice can arrive many times a
            // second, so a `wait` that is over and the state report still
            // get their turn, as when nothing arrived.
            Some(Incoming::Binary(_)) => {
                self.watch_front();
                self.run_queue()?;
                self.publish_state()?;
                return Ok(None);
            }
            Some(Incoming::Closed) => {
                self.brain_closed = true;
                return Err(match self.t.close_reason() {
                    Some(why) => format!("brain closed the session: {why}"),
                    None => "brain closed the session".into(),
                });
            }
            Some(Incoming::Text(t)) => t,
        };
        // A message this client cannot read is logged and dropped, as the
        // macOS client does, instead of ending the session: nothing in it runs.
        let event = match BrainEvent::parse(&text) {
            Ok(event) => event,
            Err(why) => {
                self.log.push(format!("bad event: {why}"));
                return Ok(None);
            }
        };
        self.handle(&event)?;
        Ok(Some(event))
    }

    fn handle(&mut self, event: &BrainEvent) -> Result<(), String> {
        match event {
            BrainEvent::SessionCreated(c) => self.session = Some(c.session.clone()),
            BrainEvent::Label(l) => {
                if matches!(l.label.as_str(), "Paused" | "Listening") {
                    // The task ended. As on macOS, what is left never runs and
                    // nothing stays held; the brain forgets its holds here too.
                    self.queue.clear();
                    self.wake = None;
                    self.pace_wake = None;
                    self.release_input();
                }
                self.labels.push(l.label.clone());
            }
            BrainEvent::Say(s) => self.said.push(s.text.clone()),
            BrainEvent::Error(e) => self.log.push(format!("brain error {}: {}", e.code, e.message)),
            BrainEvent::Commands(c) => {
                self.queue.extend(c.cmds.iter().cloned());
                self.run_queue()?;
            }
            BrainEvent::ConfirmRequest(r) => {
                let approved = self.cfg.confirm == ConfirmPolicy::Approve && !self.stopped;
                self.log.push(format!("confirm {:?}: {}", approved, r.summary));
                self.send(
                    ev::CONFIRM_REPLY,
                    &ConfirmReply {
                        confirm_id: r.confirm_id.clone(),
                        approved,
                    },
                )?;
            }
            BrainEvent::AxQuery(q) => {
                // Only the bound target's elements. Without one, on the
                // whole desktop, the window in front and the taskbar when
                // the backend reads them (never an excluded app's or this
                // app's own window); otherwise nothing, and the answer says
                // so, so the brain does not ask again.
                let last = self.frames.back().map(|(_, m)| *m);
                let (mut revealed, mut reveal_error, mut item_names) = (None, None, None);
                // A website that is never shared: nothing of the screen is
                // read out, and nothing scrolls (`may_scroll`).
                if let Some(m) = last {
                    self.site_shows(m.region)?;
                }
                let shown = if let Some(want) = &q.reveal {
                    Some(self.reveal(want, last))
                } else if let Some(name) = q.find_item.as_deref().filter(|n| !n.trim().is_empty()) {
                    let (shown, names) = self.find_item(name, last);
                    item_names = names;
                    Some(shown)
                } else {
                    None
                };
                // What is out of view only when asked, and read after a
                // reveal: the answer shows the app as it is now.
                let asked_to_show = shown.is_some();
                let asked = q.out_of_view == Some(true) || asked_to_show;
                match shown {
                    Some(Ok(e)) => revealed = Some(Box::new(e)),
                    Some(Err(why)) => reveal_error = Some(why),
                    None => {}
                }
                let mut read = self.read_for_query(last, asked);
                let private = match last {
                    Some(m) => self.site_shows(m.region)?,
                    None => false,
                };
                if private || self.site_held {
                    read = QueryRead {
                        elements: Vec::new(),
                        frame: read.frame,
                        unreadable: true,
                        out_of_view: read.out_of_view.map(|_| Vec::new()),
                        owner: None,
                    };
                    (revealed, item_names) = (None, None);
                    reveal_error = asked_to_show.then(|| format!("the screen is held: {NOTHING}"));
                }
                // The screen no longer holds what the last table said: the
                // next frame and its table are due now, not at the idle gap.
                // Not while captures fail: a run ends after so many of them.
                if let Some((elements, size)) = &self.last_table
                    && !self.site_held
                    && self.capture_failures == 0
                    && (*elements != read.elements || Some(*size) != read.frame)
                {
                    self.refresh_due = true;
                }
                let app = match &self.cfg.scope {
                    CaptureScope::Private { name, .. } => Some(name.clone()),
                    CaptureScope::FullScreen { .. } => None,
                };
                self.send(
                    ev::AX_RESULT,
                    &AxResult {
                        query_id: q.query_id.clone(),
                        app,
                        elements: read.elements,
                        frame: read.frame,
                        unreadable: read.unreadable.then_some(true),
                        out_of_view: read.out_of_view,
                        revealed,
                        reveal_error,
                        item_names,
                    },
                )?;
            }
            BrainEvent::TaskUpdated(_) | BrainEvent::LiveState(_) | BrainEvent::Other(_) => {}
        }
        Ok(())
    }

    /// Run queued commands up to a `wait` that is not over, and send their
    /// results. It never sleeps: frames, queries and stop go on meanwhile.
    fn run_queue(&mut self) -> Result<(), String> {
        while let Some(c) = self.queue.front().cloned() {
            // The user moves first: a takeover or Esc twice since the last
            // command NACKs the rest, which then never run.
            if self.poll_user()? != Decision::Ignore {
                break;
            }
            if let Ok(Line::Wait { ms }) = lines::parse(&c.line)
                && !self.stopped
            {
                let now = Instant::now();
                if now < *self.wake.get_or_insert(now + Duration::from_millis(ms)) {
                    break;
                }
                self.wake = None;
            }
            // The pace's pause before a line that posts input, taken like a
            // wait: frames, Stop and takeover go on, and the line is checked
            // against the screen after it, right before it posts (#14).
            if !self.stopped
                && !self.cfg.mode.posts_nothing()
                && let Ok(line) = lines::parse(&c.line)
                && !self.cfg.pace.before(&line).is_zero()
            {
                let now = Instant::now();
                let due = match &self.pace_wake {
                    Some((id, due)) if *id == c.cmd_id => *due,
                    _ => {
                        let due = now + self.pace_pause;
                        self.pace_wake = Some((c.cmd_id.clone(), due));
                        due
                    }
                };
                if now < due {
                    break;
                }
                self.pace_wake = None;
            }
            let result = self.execute(&c);
            if self.queue.is_empty() {
                break; // A takeover during preflight already NACKed this command.
            }
            self.last_ran = Some((c.cmd_id.clone(), Instant::now()));
            self.finished.push(result);
            self.queue.pop_front();
        }
        self.send_results()
    }

    fn send_results(&mut self) -> Result<(), String> {
        if self.finished.is_empty() {
            return Ok(());
        }
        let results = std::mem::take(&mut self.finished);
        self.results.extend(results.iter().cloned());
        self.send(ev::COMMAND_RESULTS, &CommandResults { results })
    }

    fn execute(&mut self, c: &WireCommand) -> CommandResult {
        let outcome = self.run(c);
        let at = self.now();
        match outcome {
            Ok(observed) => CommandResult {
                cmd_id: c.cmd_id.clone(),
                ok: true,
                at,
                error: None,
                observed: Some(observed),
            },
            Err(error) => CommandResult {
                cmd_id: c.cmd_id.clone(),
                ok: false,
                at,
                error: Some(error),
                observed: None,
            },
        }
    }

    /// Where frame `seq` maps pixels: from the frame history, or, once it is
    /// evicted, from the run of unchanged views it belongs to (#50).
    fn mapping_for(&self, seq: u32, reviewed: bool) -> Option<Mapping> {
        let keep = if reviewed { KEEP_REVIEWED } else { KEEP_FRAMES };
        let kept = self.frames.iter().rev().take(keep).find(|(s, _)| *s == seq);
        kept.map(|(_, m)| *m).or_else(|| {
            self.stable.as_ref().filter(|view| (view.first..=self.seq).contains(&seq)).map(|view| view.mapping)
        })
    }

    // Re-read only the private surface. A missing observation, different layout,
    // changed form value or replaced process invalidates an action.
    fn recheck(&mut self, seq: u32) -> Result<(), String> {
        let target = self.binding().ok_or("no_target_app")?;
        self.b.capture.refresh();
        let display = self.cfg.scope.display();
        let bounds = self.b.capture.display_bounds(display).ok_or("stale_target")?;
        // The same masked plan as a sent frame: a password field is blacked
        // out of this grab too, and one that cannot be checked refuses.
        let windows = self.b.capture.windows();
        let plan = match self.frame_plan(bounds, &windows) {
            Planned::Plan(plan) => plan,
            Planned::Refused(_) => return Err("stale_target".into()),
            Planned::HoldMask => {
                self.hold_frames(MASK_HOLD.into())?;
                return Err("stale_target".into());
            }
            Planned::HoldSite(why) => {
                self.hold_site(why)?;
                return Err("stale_target".into());
            }
        };
        // The frame must belong to the current run of unchanged views (#50):
        // it outlives the frame history, and a change that reverted ended it.
        let view = self.stable.as_ref().ok_or("stale_target")?;
        let mapping = view.mapping;
        if !(view.first..=self.seq).contains(&seq) || mapping.region != plan.region || view.table != self.table_serial {
            return Err("stale_target".into());
        }
        let fresh = self.b.capture.grab(display, &plan);
        let fresh = fresh.map_err(|why| read_failed(&mut self.log, "grab", why))?;
        // Pixels may differ from the planned frame (a caret blinks); the
        // process that owns the window and the element table below may not.
        if !self.guard.allow(fresh.owner, self.b.probe.as_ref()) {
            return Err("stale_target".into());
        }
        let tree = self.b.ax.tree(target, plan.region, mapping.frame);
        let tree = tree.map_err(|why| read_failed(&mut self.log, "table", why))?;
        let table = privacy::element_table(&tree, target, mapping.frame).0;
        if self.last_table.as_ref() != Some(&(table, mapping.frame)) {
            return Err("stale_target".into());
        }
        Ok(())
    }

    fn run(&mut self, c: &WireCommand) -> Result<Value, String> {
        if self.stopped {
            return Err("bad_command: stopped by the user".into());
        }
        let line = lines::parse_with(&c.line, self.cfg.draw_marks).map_err(|e| format!("bad_command: {e}"))?;
        if !line.posts_input() {
            if let Line::Ink { hint } = line {
                self.ink_hints.push(hint);
            }
            return Ok(json!({ "via": "noop" }));
        }
        let target = self.binding();
        safety::check_mode(self.cfg.mode, c.mode, self.cfg.drive_consent, target.is_some())?;
        if let Some(seq) = c.reviewed_seq {
            self.recheck(seq)?;
        }
        if line.is_element() {
            return self.run_element(c, &line);
        }
        if matches!(&line, Line::Release { key } if key == "all") {
            if self.cfg.mode == Mode::DryRun {
                return Ok(json!({ "via": "dry-run", "planned": ["release all"] }));
            }
            // The brain's own `release all` ends a drag where the pointer is.
            let released = self.release(false);
            return Ok(json!({ "via": "hid-events", "released": released }));
        }
        if let Line::Open { target } = &line {
            return self.open(c, target);
        }
        let seq = c.frame_seq.or(c.seq).ok_or("no_frame_mapping")?;
        // Planned on a frame from before the app changed display (#31).
        if seq < self.geometry_from {
            return Err("stale_target".into());
        }
        let mapping = self.mapping_for(seq, c.reviewed_seq.is_some()).ok_or("no_frame_mapping")?;
        // A reviewed step was rechecked on the screen the person reviewed:
        // its coordinates must mean the same place there.
        if let Some(reviewed) = c.reviewed_seq
            && self.mapping_for(reviewed, true) != Some(mapping)
        {
            return Err("stale_target".into());
        }
        let events = plan::plan(&line, &mapping)?;
        if self.cfg.mode == Mode::DryRun {
            let planned: Vec<String> = events.iter().map(ToString::to_string).collect();
            return Ok(json!({ "via": "dry-run", "planned": planned }));
        }
        if target.is_some() && c.reviewed_seq.is_none() {
            self.recheck(seq)?;
        }
        self.before_post()?;
        let posted = self.post_paced(&line, &events, target);
        self.expect_answer(); // slow typing may have taken longer than that
        match posted {
            Ok(via) => Ok(json!({ "via": via })),
            Err(e) => {
                // Part of the events may have gone out: let go of anything
                // the agent still holds before reporting the failure.
                let released = self.release_input();
                if !released.is_empty() {
                    self.log.push(format!("released after a failed post: {released:?}"));
                }
                if self.cfg.platform.as_deref() == Some("windows")
                    && self.cfg.mode == Mode::Background
                    && e == "off_target_window"
                    && let Some(hint) = refusal_hint(&events)
                {
                    self.refusals.push(InputRefusal {
                        cmd_id: c.cmd_id.clone(),
                        hint,
                    });
                }
                Err(e)
            }
        }
    }

    /// Post a line's events. At a slow pace, typed text in Background mode
    /// goes out in pieces with a gap between them, and the user monitor is
    /// asked again before each piece after the first: Esc twice or a
    /// takeover stops the line within one gap (#14).
    fn post_paced(
        &mut self,
        line: &Line,
        events: &[plan::PlannedEvent],
        target: Option<TargetBinding>,
    ) -> Result<&'static str, String> {
        let (pieces, gap) = match line {
            Line::Type { text } if self.cfg.mode == Mode::Background => self.cfg.pace.typing(text),
            _ => (Vec::new(), Duration::ZERO),
        };
        if pieces.len() < 2 {
            return self.b.input.post(events, self.cfg.mode, target);
        }
        let mut via = "";
        for (i, piece) in pieces.into_iter().enumerate() {
            if i > 0 {
                (self.sleeper)(gap);
                if self.poll_user()? != Decision::Ignore || self.stopped {
                    return Err("interrupted by user".into());
                }
                if self.input_reaches_site()? {
                    return Err("stale_target".into());
                }
            }
            via = self
                .b
                .input
                .post(&[plan::PlannedEvent::Unicode { text: piece }], self.cfg.mode, target)?;
        }
        Ok(via)
    }

    /// How the gaps between typed pieces are slept (tests: a simulated clock).
    pub fn set_sleeper(&mut self, sleeper: Box<dyn FnMut(Duration)>) {
        self.sleeper = sleeper;
    }

    /// Let go of every key and button the agent holds (drive mode), as a stop
    /// does: a held mouse button goes back to where it went down first.
    /// Returns the names released; a failure is logged, never fatal.
    pub fn release_input(&mut self) -> Vec<String> {
        self.release(true)
    }

    fn release(&mut self, back: bool) -> Vec<String> {
        if self.cfg.mode.posts_nothing() {
            return Vec::new();
        }
        let res = if back {
            self.b.input.let_go()
        } else {
            self.b.input.release_all()
        };
        match res {
            Ok(names) => names,
            Err(e) => {
                self.log.push(format!("release failed: {e}"));
                Vec::new()
            }
        }
    }

    /// The OS user-input monitor, polled between brain messages and before
    /// every command.
    pub fn set_user_monitor(&mut self, monitor: UserMonitor) {
        self.monitor = Some(monitor);
    }

    /// Feed everything the user did since the last poll to the session.
    /// Returns the strongest decision (KillAll over Interrupt over Ignore).
    pub fn poll_user(&mut self) -> Result<Decision, String> {
        let events = match self.monitor.as_mut() {
            Some(m) => m(),
            None => return Ok(Decision::Ignore),
        };
        let mut strongest = Decision::Ignore;
        for e in events {
            match self.on_user_event(e)? {
                Decision::KillAll => strongest = Decision::KillAll,
                Decision::Interrupt if strongest == Decision::Ignore => strongest = Decision::Interrupt,
                _ => {}
            }
        }
        Ok(strongest)
    }

    /// `open "..."`: no input events (#18). The bound app itself (`Notepad`
    /// is `notepad.exe`) already runs: nothing opens and the person keeps
    /// the focus. Anything else must pass [`crate::open::classify`] (an app,
    /// a folder, a web link or a mail draft; never a shell, a script or
    /// arguments) and opens in a session started with `--open`: in
    /// Background it only starts, in Drive it comes to the front, as the
    /// original's Mac app does. Dry-run checks and plans it and opens
    /// nothing. Opening never changes the scope: frames and input stay on
    /// what the person shared.
    fn open(&mut self, _c: &WireCommand, name: &str) -> Result<Value, String> {
        let app = |s: &str| s.trim().to_lowercase().trim_end_matches(".exe").to_string();
        let bound = match &self.cfg.scope {
            CaptureScope::Private { name: target, .. } => app(name) == app(target),
            CaptureScope::FullScreen { .. } => false,
        };
        if bound {
            return Ok(match self.cfg.mode {
                Mode::DryRun => json!({ "via": "dry-run", "planned": ["open"] }),
                _ => json!({ "via": "noop", "open": "app" }),
            });
        }
        // A session that cannot open anything stays on its one app, as before.
        if !self.cfg.open && matches!(self.cfg.scope, CaptureScope::Private { .. }) {
            return Err("off_target_app".into());
        }
        let target = crate::open::classify(name)?;
        if self.cfg.mode == Mode::DryRun {
            return Ok(json!({ "via": "dry-run", "planned": ["open"], "open": target.kind() }));
        }
        if !self.cfg.open || !matches!(self.cfg.mode, Mode::Background | Mode::Drive) {
            return Err("open_unavailable: this session cannot open apps, folders or links".into());
        }
        // The person may have pressed Esc twice while this waited.
        if self.poll_user()? != Decision::Ignore || self.stopped {
            return Err("bad_command: interrupted by the user".into());
        }
        // Frames are held: nothing acts on the desktop until they flow (#17).
        if self.hold.is_some() || self.input_reaches_site()? {
            return Err("stale_target".into());
        }
        let via = self.b.input.open(&target, self.cfg.mode == Mode::Drive)?;
        self.expect_answer();
        Ok(json!({ "via": via, "open": target.kind() }))
    }

    fn before_post(&mut self) -> Result<(), String> {
        // Frames are held: the planner's newest frame may no longer show
        // the screen (a field may have moved under its mask, the app may be
        // split across displays). Nothing is posted until frames flow.
        if self.hold.is_some() || self.input_reaches_site()? {
            return Err("stale_target".into());
        }
        self.expect_answer();
        Ok(())
    }

    /// Something was done, or is about to be: look now, and often for [`ACT_SETTLE`].
    fn expect_answer(&mut self) {
        self.refresh_due = true;
        self.acted = Some(Instant::now());
    }

    fn run_element(&mut self, c: &WireCommand, line: &Line) -> Result<Value, String> {
        let target = self.binding().ok_or("no_target_app")?;
        let r = c.element.as_ref().ok_or("bad_command: element line without a table")?;
        let n = match line {
            Line::PressElement { n } | Line::TypeElement { n, .. } | Line::FocusElement { n } => *n,
            _ => unreachable!(),
        };
        if n != r.n {
            return Err("bad_command: element id differs from the table reference".into());
        }
        if c.frame_seq.is_some_and(|seq| seq < self.geometry_from) {
            return Err("stale_target".into());
        }
        let (_, table) = self.tables.iter().find(|(t, _)| *t == r.table).ok_or("stale_target")?;
        let el = table.iter().find(|e| e.n == Some(n)).cloned().ok_or("stale_target")?;
        // Re-read: the element must still be there with the same role, name and frame.
        let m = self.frames.back().map(|(_, m)| *m).ok_or("no_frame_mapping")?;
        // The frame the line was planned on must show what is shared now.
        {
            self.b.capture.refresh();
            let display = self.cfg.scope.display();
            let bounds = self.b.capture.display_bounds(display).ok_or("stale_target")?;
            let plan = privacy::plan_capture(&self.cfg.scope, bounds, &self.b.capture.windows()).map_err(|_| "stale_target")?;
            let planned = c
                .frame_seq
                .and_then(|seq| self.mapping_for(seq, c.reviewed_seq.is_some()))
                .ok_or("stale_target")?;
            if planned.region != plan.region || m.region != plan.region {
                return Err("stale_target".into());
            }
        }
        let tree = self.b.ax.tree(target, m.region, m.frame);
        let tree = tree.map_err(|why| read_failed(&mut self.log, "table", why))?;
        let (now, _) = privacy::element_table(&tree, target, m.frame);
        let same = |e: &AxElement| {
            e.role == el.role
                && (
                    e.title.as_ref(),
                    e.label.as_ref(),
                    e.placeholder.as_ref(),
                    e.id.as_ref(),
                ) == (
                    el.title.as_ref(),
                    el.label.as_ref(),
                    el.placeholder.as_ref(),
                    el.id.as_ref(),
                )
                && (e.x - el.x).abs() <= 1
                && (e.y - el.y).abs() <= 1
                && (e.w - el.w).abs() <= 1
                && (e.h - el.h).abs() <= 1
        };
        let mut live = now.into_iter().filter(same);
        let current = live.next().ok_or("stale_target")?;
        // A row has to name one control. Twins with the same role, names and
        // frame cannot be told apart, in the table the planner read or on
        // this re-read, so the line is refused before anything is acted on.
        if live.next().is_some() || table.iter().filter(|e| same(e)).count() > 1 {
            return Err("off_target_element: more than one element matches".into());
        }
        let action = match line {
            Line::PressElement { .. } => AxAction::Press,
            Line::FocusElement { .. } => AxAction::Focus,
            Line::TypeElement { text, .. } => AxAction::Insert(text.clone()),
            _ => unreachable!(),
        };
        if current.enabled == Some(false) && action != AxAction::Focus {
            return Err("element_disabled".into());
        }
        // Background mode must not steal foreground focus (#747): a Focus
        // action (or Press on a text field, which focuses) is refused
        // recoverably so the planner can use coordinates or ask for Drive.
        // Dry-run above already planned it without posting anything.
        if self.cfg.mode == Mode::Background
            && (matches!(action, AxAction::Focus)
                || (matches!(action, AxAction::Press)
                    && matches!(current.role.as_str(), "field" | "combobox" | "document")))
        {
            let chooses = current.role == "combobox" && self.cfg.platform.as_deref() == Some("windows");
            return Err(if chooses {
                backend::BACKGROUND_FOCUS_LIST
            } else {
                backend::BACKGROUND_FOCUS
            }
            .into());
        }
        let read_back = json!({ "role": current.role, "title": current.title, "label": current.label });
        if self.cfg.mode == Mode::DryRun {
            let verb = match action {
                AxAction::Press => "press",
                AxAction::Focus => "focus",
                AxAction::Insert(_) => "insert",
            };
            return Ok(json!({ "via": "dry-run", "planned": [format!("ax {verb} #{n}")], "element": read_back }));
        }
        self.before_post()?;
        let done = self.b.ax.act(target, &current, &action);
        self.expect_answer();
        let via = done?;
        Ok(json!({ "via": via, "element": read_back }))
    }

    /// Feed one user input event from the OS monitor. Esc twice stops the
    /// session for good; other user input NACKs what is in flight.
    ///
    /// Takeover follows the original: it applies while commands are in
    /// flight or the agent holds a key or button, and not in background or
    /// guide mode (the person keeps working, in the shared app too). In
    /// Drive it stops the running command, NACKs the rest and lets go of
    /// what is held; the session goes on and the brain hears it from
    /// `computer.input.nack`. Esc twice applies in every mode and stops
    /// everything.
    pub fn on_user_event(&mut self, e: UserEvent) -> Result<Decision, String> {
        let interrupts = !matches!(self.cfg.mode, Mode::Background | Mode::Guide);
        let busy = interrupts && (!self.queue.is_empty() || !self.b.input.held().is_empty());
        let d = self.arbiter.observe(e, busy);
        let scope = match d {
            Decision::Ignore => return Ok(d),
            Decision::Interrupt => NackScope::UserInput,
            Decision::KillAll => {
                self.stopped = true;
                NackScope::Escape
            }
        };
        let released = self.release_input();
        self.wake = None;
        self.pace_wake = None;
        let cmd_ids: Vec<String> = self.queue.drain(..).map(|c| c.cmd_id).collect();
        let at = self.now();
        self.finished.extend(cmd_ids.iter().map(|id| CommandResult {
            cmd_id: id.clone(),
            ok: false,
            at,
            error: Some("bad_command: interrupted by the user".into()),
            observed: None,
        }));
        let nack = InputNack {
            scope,
            cmd_ids,
            released,
        };
        self.send(ev::INPUT_NACK, &nack)?;
        self.send_results()?;
        self.report_released()?;
        Ok(d)
    }

    /// Right after Esc twice or a takeover let go of what the agent held:
    /// `client.state` with what is still down (nothing), so the brain stops
    /// counting released keys as held. It carries no focus: the brain asks
    /// before Space or Return until a fresh report names one.
    fn report_released(&mut self) -> Result<(), String> {
        if self.session.is_none() {
            return Ok(());
        }
        let Some(pointer) = self.b.input.pointer() else {
            return Ok(());
        };
        let state = self.state(self.b.input.held(), pointer, self.b.probe.frontmost(), None, None);
        self.last_state = None;
        self.send(ev::CLIENT_STATE, &state)
    }

    /// `client.state` with the pointer and held keys. `frontmost` is the
    /// frontmost app instance; only the target's name is ever sent.
    pub fn send_state(
        &mut self,
        held: Vec<String>,
        pointer: Point,
        frontmost: Option<TargetBinding>,
    ) -> Result<(), String> {
        let state = self.state(held, pointer, frontmost, None, None);
        self.send(ev::CLIENT_STATE, &state)
    }

    fn state(
        &self,
        held: Vec<String>,
        pointer: Point,
        frontmost: Option<TargetBinding>,
        front_app: Option<String>,
        ax_focus: Option<AxFocus>,
    ) -> ClientState {
        ClientState {
            held,
            frontmost_app: privacy::frontmost_for_wire(frontmost, &self.cfg.scope),
            frontmost_bundle: front_app,
            pointer,
            ax_focus,
            drive_consent: (self.cfg.mode == Mode::Drive).then_some(self.cfg.drive_consent),
            frames_held: self.reported_hold().map(|(why, _)| why.clone()),
            frames_held_since: self.reported_hold().map(|(_, since)| *since),
        }
    }

    fn reported_hold(&self) -> Option<&(String, f64)> {
        self.hold.as_ref().filter(|_| self.hold_reported)
    }

    /// Send `client.state` when it changed: held keys, the pointer, whether
    /// the target is in front and, in Private mode, the focused element of
    /// the bound target (what Space or Return would press, for the brain's
    /// safety gate). On the whole desktop, from a backend that reads it
    /// (as for element tables), the app in front (`frontmost_bundle`) and
    /// its focused element, except in Background mode, where keys do not
    /// follow the window in front.
    ///
    /// Nothing goes out while commands are queued, for [`STATE_LAG`] after
    /// the last one ran, or from a backend that cannot tell where the
    /// pointer is. A report without `ax_focus` tells the brain nothing is
    /// focused, so the brain asks before Space or Return as it does today.
    /// A report goes out when it changed, and once after each command that
    /// ran even when it did not: the brain waits for a report after a line
    /// that may have moved focus, and an unchanged one is its answer too.
    pub fn publish_state(&mut self) -> Result<(), String> {
        if self.session.is_none() || self.stopped || !self.queue.is_empty() {
            return Ok(());
        }
        // After a command: nothing before STATE_SETTLE, then as soon as the
        // focus reads the same twice, and at STATE_LAG whatever it reads.
        let ran = self.last_ran.as_ref().map(|(id, at)| (id.clone(), at.elapsed()));
        let waiting = ran
            .as_ref()
            .is_some_and(|(id, waited)| *waited < self.state_lag && self.settled_for.as_ref() != Some(id));
        if waiting && ran.as_ref().is_some_and(|(_, waited)| *waited < self.state_settle.min(self.state_lag)) {
            self.settling = None;
            return Ok(());
        }
        let Some(pointer) = self.b.input.pointer() else {
            return Ok(());
        };
        let after_cmd = ran.map(|(id, _)| id);
        let front = match self.binding() {
            // Not even the name of a control on it.
            _ if self.site_held || self.focus_private.is_some_and(|at| at.elapsed() < self.site_gone_after) => {
                FrontFocus::default()
            }
            Some(target) => FrontFocus {
                app: None,
                focus: self.b.ax.focus(target),
            },
            None if self.desktop_elements() && self.cfg.mode != Mode::Background => self.b.ax.front_focus(),
            None => FrontFocus::default(),
        };
        if waiting {
            match &self.settling {
                Some((seen, since)) if *seen == front => {
                    if since.elapsed() < SETTLE_GAP {
                        return Ok(());
                    }
                }
                _ => {
                    self.settling = Some((front, Instant::now()));
                    return Ok(());
                }
            }
            self.settled_for = after_cmd.clone();
        }
        self.settling = None;
        let (front_app, focus) = (front.app, front.focus);
        let ax_focus = focus.filter(|f| !f.role.is_empty()).map(|f| {
            let secret = f.role == "securefield";
            let id: String = f.id.trim().chars().take(FOCUS_ID_LIMIT).collect();
            AxFocus {
                id: (!secret && !id.is_empty()).then_some(id),
                multiline: f.multiline.filter(|_| !secret),
                role: f.role,
                title: f.title,
                context: (!f.context.trim().is_empty()).then_some(f.context),
                after_cmd: after_cmd.clone(),
            }
        });
        let front_app = front_app.filter(|a| !a.is_empty()).map(|a| a.chars().take(255).collect());
        let state = self.state(self.b.input.held(), pointer, self.b.probe.frontmost(), front_app, ax_focus);
        let mut coarse = state.clone();
        coarse.pointer = Point {
            x: (pointer.x / POINTER_STEP).round() * POINTER_STEP,
            y: (pointer.y / POINTER_STEP).round() * POINTER_STEP,
        };
        if self.last_state.as_ref() == Some(&coarse) && self.reported_after == after_cmd {
            return Ok(());
        }
        // Its name is on the page: the next report, without a focus, goes out
        // in its place. The window can be on a display that is not shared,
        // so this asks about that window and holds nothing.
        if state.ax_focus.is_some()
            && match self.binding() {
                Some(target) => self.b.ax.private_site(Some(target), EVERYWHERE).is_some(),
                None => self.b.ax.private_front().is_some(),
            }
        {
            self.focus_private = Some(Instant::now());
            return Ok(());
        }
        self.last_state = Some(coarse);
        self.reported_after = after_cmd;
        self.send(ev::CLIENT_STATE, &state)
    }

    /// The CLI prints these once at exit, after releasing input.
    pub fn refusal_hints(&self) -> impl Iterator<Item = String> + '_ {
        self.refusals.iter().map(|r| format!("{}: {}", r.cmd_id, r.hint))
    }
}

/// The backend's reason, as the brain and the log say it ("frame held: ...").
fn held_reason(why: &str) -> String {
    let why = why.trim();
    let why = if why.starts_with("frame held:") {
        why.to_string()
    } else {
        format!("frame held: {why}")
    };
    // client.state's frames_held is at most 200 printable characters.
    why.chars().filter(|c| !c.is_control()).take(200).collect()
}

/// Exit, an error or a panic: never leave a key or button down.
impl<T: Transport> Drop for Client<T> {
    fn drop(&mut self) {
        let _ = self.release_input();
    }
}

/// A screen or element re-read the OS failed for a moment, right before
/// acting: nothing is posted, and the command is refused as stale_target,
/// which the brain answers with a fresh frame. The OS's own words stay in
/// the local log: they can name paths or windows and are no model input.
fn read_failed(log: &mut Vec<String>, what: &str, why: String) -> String {
    log.push(format!("re-read failed ({what}): {why}"));
    "stale_target".into()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn review_survives_history_eviction_only_while_unchanged() {
        let (transport, _peer) = crate::transport::mem_pair();
        let target = crate::runner::FAKE_TARGET;
        let (b, h) = crate::fakes::backends(Some(target));
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Background;
        cfg.scope = CaptureScope::Private { display: 1, binding: target, name: "Test".into() };
        let mut c = Client::new(cfg, transport, b);
        h.tree.borrow_mut().push(privacy::AxNode {
            role: "button".into(),
            title: Some("Test".into()),
            enabled: true,
            owner: Some(target),
            rect: [10, 10, 80, 30],
            ..Default::default()
        });
        // Past the frame history: frame 1 is evicted.
        let n = KEEP_FRAMES as u32 + 24;
        for _ in 0..n {
            assert!(c.capture_once().unwrap());
        }
        assert!(c.mapping_for(1, false).is_some());
        assert!(c.mapping_for(0, false).is_none() && c.mapping_for(n + 1, false).is_none());
        c.recheck(1).unwrap();
        let saved = h.tree.borrow().clone();
        assert!(!saved.is_empty());
        h.tree.borrow_mut().clear();
        assert!(c.capture_once().unwrap());
        *h.tree.borrow_mut() = saved;
        assert!(c.capture_once().unwrap());
        assert!(c.mapping_for(1, false).is_none() && c.mapping_for(1, true).is_some());
        assert_eq!(c.recheck(1).unwrap_err(), "stale_target");
        c.recheck(n + 2).unwrap();
    }

    #[test]
    fn a_step_planned_before_the_reviewed_screen_still_runs_after_a_long_wait() {
        // One reply types and then presses: both lines name the frame from
        // before the typing, and the press is reviewed on a later one.
        let (transport, _peer) = crate::transport::mem_pair();
        let target = crate::runner::FAKE_TARGET;
        let (b, h) = crate::fakes::backends(Some(target));
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Background;
        cfg.scope = CaptureScope::Private { display: 1, binding: target, name: "Test".into() };
        let mut c = Client::new(cfg, transport, b);
        let node = |title: &str| privacy::AxNode {
            role: "button".into(),
            title: Some(title.into()),
            enabled: true,
            owner: Some(target),
            rect: [10, 10, 80, 30],
            ..Default::default()
        };
        let press = || -> WireCommand {
            serde_json::from_value(json!({"cmd_id": "x", "line": "press return", "seq": 1, "frame_seq": 1,
                "reviewed_seq": 2, "mode": "background"}))
            .unwrap()
        };
        *h.tree.borrow_mut() = vec![node("Before")];
        assert!(c.capture_once().unwrap());
        *h.tree.borrow_mut() = vec![node("After")];
        for _ in 0..2400 {
            assert!(c.capture_once().unwrap());
        }
        c.run(&press()).unwrap();
        *h.tree.borrow_mut() = vec![node("Another")];
        assert!(c.capture_once().unwrap());
        assert_eq!(c.run(&press()).unwrap_err(), "stale_target");
    }

    #[test]
    fn a_step_nobody_reviewed_is_refused_once_its_frame_is_old() {
        let (transport, _peer) = crate::transport::mem_pair();
        let (b, _h) = crate::fakes::backends(None);
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Drive;
        cfg.drive_consent = true;
        let mut c = Client::new(cfg, transport, b);
        for _ in 0..100 {
            assert!(c.capture_once().unwrap());
        }
        let press = |frame: u32| -> WireCommand {
            serde_json::from_value(json!({"cmd_id": "x", "line": "press return", "seq": frame, "frame_seq": frame,
                "mode": "drive"}))
            .unwrap()
        };
        assert_eq!(c.run(&press(20)).unwrap_err(), "no_frame_mapping");
        assert_ne!(c.run(&press(90)).err().as_deref(), Some("no_frame_mapping"));
    }

    #[test]
    fn a_password_field_that_cannot_be_checked_never_holds_a_frame() {
        // As in the original: frames always go. A field read that fails
        // masks nothing this time and is logged; known fields are masked.
        let (transport, _peer) = crate::transport::mem_pair();
        let target = crate::runner::FAKE_TARGET;
        let (b, h) = crate::fakes::backends(Some(target));
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Background;
        cfg.scope = CaptureScope::Private { display: 1, binding: target, name: "Test".into() };
        let mut c = Client::new(cfg, transport, b);
        assert!(c.capture_once().unwrap());
        *h.secure_fail.borrow_mut() = Some("busy".into());
        assert!(c.capture_once().unwrap(), "sent, not held");
        assert!(c.frames_held().is_none());
        assert!(c.log.iter().any(|l| l.starts_with("password fields not checked")), "{:?}", c.log);
        *h.secure_fail.borrow_mut() = None;
        // A read after the grab that differs no longer drops the frame.
        h.secure_next.borrow_mut().extend([Ok(Vec::new()), Err("busy".to_string())]);
        assert!(c.capture_once().unwrap(), "sent, not dropped");
    }

    #[test]
    fn background_escape_needs_two_taps() {
        let (transport, _peer) = crate::transport::mem_pair();
        let (b, _) = crate::fakes::backends(Some(crate::runner::FAKE_TARGET));
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Background;
        let mut c = Client::new(cfg, transport, b);
        let mut esc = UserEvent { kind: safety::UserEventKind::KeyDown { escape: true }, tag: 0, t: 1.0 };
        assert_eq!(c.on_user_event(esc).unwrap(), Decision::Ignore);
        assert!(!c.stopped());
        esc.t = 1.9;
        assert_eq!(c.on_user_event(esc).unwrap(), Decision::KillAll);
        assert!(c.stopped());
    }

    #[test]
    fn background_ignores_the_persons_input_and_drive_interrupts_without_ending() {
        let target = crate::runner::FAKE_TARGET;
        let key = |tag| UserEvent { kind: safety::UserEventKind::KeyDown { escape: false }, tag, t: 1. };
        let cmd: WireCommand = serde_json::from_value(json!({"cmd_id":"next", "line":"press a"})).unwrap();
        // Background: the person types in the shared app; nothing is dropped.
        let (transport, _peer) = crate::transport::mem_pair();
        let (b, _h) = crate::fakes::backends(Some(target));
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Background;
        cfg.scope = CaptureScope::Private { display: 1, binding: target, name: "Test".into() };
        let mut client = Client::new(cfg, transport, b);
        client.queue.push_back(cmd.clone());
        assert_eq!(client.on_user_event(key(0)).unwrap(), Decision::Ignore);
        assert!(!client.stopped() && client.queue.len() == 1);
        // Drive: the agent's own key is ignored; the person's interrupts what
        // is queued, and the session goes on.
        let (transport, _peer) = crate::transport::mem_pair();
        let (b, _h) = crate::fakes::backends(None);
        let mut cfg = ClientConfig::new("windows");
        cfg.mode = Mode::Drive;
        cfg.drive_consent = true;
        let mut client = Client::new(cfg, transport, b);
        client.queue.push_back(cmd.clone());
        assert_eq!(client.on_user_event(key(safety::EVENT_TAG)).unwrap(), Decision::Ignore);
        assert_eq!(client.on_user_event(key(0)).unwrap(), Decision::Interrupt);
        assert!(client.queue.is_empty(), "the queued command was NACKed");
        assert!(!client.stopped(), "a takeover in Drive does not end the session");
        // Idle: the person's input is nobody's business.
        assert_eq!(client.on_user_event(key(0)).unwrap(), Decision::Ignore);
    }

    #[test]
    fn capture_stays_under_the_stated_rate_and_bytes_a_minute() {
        let (transport, _peer) = crate::transport::mem_pair();
        let target = crate::runner::FAKE_TARGET;
        let (b, _h) = crate::fakes::backends(Some(target));
        let mut cfg = ClientConfig::new("windows");
        cfg.scope = CaptureScope::Private { display: 1, binding: target, name: "Test".into() };
        let mut client = Client::new(cfg, transport, b);
        assert_eq!((MAX_CAPTURES_PER_MINUTE, MAX_FRAME_BYTES_PER_MINUTE), (240, 122_880_000));
        let m = Mapping { region: [0.0, 0.0, 10.0, 10.0], frame: [10, 10] };
        // A changing screen (never idle) with an action asking for a prompt
        // frame every time: the fastest the runner may go (runner.rs
        // wait_for_task takes the shorter of the two). One simulated minute
        // at each frame size, from a tiny frame to a 4K screenshot and more.
        for size in [1_000usize, 20_000, 300_000, 512_000, 900_000, 2_500_000, 8_000_000] {
            let (mut frames, mut bytes, mut t, mut n) = (0u64, 0u64, Duration::ZERO, 0u32);
            while t < Duration::from_secs(60) {
                n += 1;
                // A new view every frame: each starts its own run.
                client.seq = n;
                client.last_frame_bytes = size as u64;
                client.stable = Some(StableView { first: n, mapping: m, table: n, jpeg: vec![n as u8; size], still: false });
                frames += 1;
                bytes += size as u64;
                let mut idle = 0;
                let gap = client.refresh_interval(&mut idle).min(client.fastest_refresh());
                assert_eq!(idle, 0, "a changing screen never backs off");
                assert!(gap >= MIN_REFRESH);
                t += gap;
            }
            assert!(frames <= MAX_CAPTURES_PER_MINUTE, "{size}: {frames} frames");
            // The last frame may start just before the minute ends.
            assert!(bytes <= MAX_FRAME_BYTES_PER_MINUTE + size as u64, "{size}: {bytes} bytes");
            client.stable = None;
        }
        // A screen that stopped changing backs off to one frame every 1.5 s.
        client.seq = 2;
        client.last_frame_bytes = 1_000;
        client.stable = Some(StableView { first: 1, mapping: m, table: 1, jpeg: vec![1; 1_000], still: true });
        let mut idle = 4;
        assert_eq!(client.refresh_interval(&mut idle), Duration::from_millis(1500));
        // An action ends that: the page may answer after the first frame.
        client.before_post().unwrap();
        assert_eq!((client.refresh_interval(&mut idle), idle), (MIN_REFRESH, 0));
        client.acted = Some(Instant::now() - ACT_SETTLE);
        idle = 4;
        assert_eq!(client.refresh_interval(&mut idle), Duration::from_millis(1500));
    }

    #[test]
    fn a_new_window_in_front_brings_the_next_frame_and_table_forward() {
        let (transport, _peer) = crate::transport::mem_pair();
        let (b, h) = crate::fakes::backends(None);
        *h.desktop.borrow_mut() = Some(Ok(Default::default()));
        let mut cfg = ClientConfig::new("windows");
        cfg.follow_front = true;
        let mut c = Client::new(cfg, transport, b);
        *h.front_window.borrow_mut() = Some(1);
        // The first look only learns which window is in front.
        c.watch_front();
        let mut idle = 4;
        assert!(!c.refresh_due);
        assert_eq!(
            c.refresh_interval(&mut idle),
            Duration::from_secs(1),
            "full screen, nothing changed"
        );
        // Notepad came to the front after `press enter`: the next frame is
        // due now, and frames come at the fastest rate while it fills in.
        *h.front_window.borrow_mut() = Some(2);
        c.watch_front();
        assert!(c.refresh_due);
        assert_eq!(c.refresh_interval(&mut idle), MIN_REFRESH);
        // No window in front for a moment (a locked screen) is no change.
        c.refresh_due = false;
        *h.front_window.borrow_mut() = None;
        c.watch_front();
        assert!(!c.refresh_due);
        // Without a desktop reader nothing is watched.
        *h.desktop.borrow_mut() = None;
        *h.front_window.borrow_mut() = Some(3);
        c.watch_front();
        assert!(!c.refresh_due);
        // The pump looks every time nothing arrived.
        *h.desktop.borrow_mut() = Some(Ok(Default::default()));
        *h.front_window.borrow_mut() = Some(4);
        c.pump(Duration::ZERO).unwrap();
        assert!(c.refresh_due);
    }

    #[test]
    fn a_question_that_finds_the_last_table_out_of_date_brings_the_next_frame_forward() {
        use crate::backend::{DesktopRoot, DesktopTree};
        use crate::privacy::AxNode;
        use crate::transport::Transport;
        let owner = TargetBinding { pid: 50, start_time: 5 };
        let tree = |title: &str| DesktopTree {
            roots: vec![DesktopRoot {
                owner,
                front: true,
                nodes: vec![AxNode {
                    role: "button".into(),
                    title: Some(title.into()),
                    enabled: true,
                    owner: Some(owner),
                    rect: [100, 100, 80, 30],
                    ..Default::default()
                }],
            }],
            ..Default::default()
        };
        let (transport, mut brain) = crate::transport::mem_pair();
        let (b, h) = crate::fakes::backends(None);
        *h.desktop.borrow_mut() = Some(Ok(tree("Wait")));
        let mut c = Client::new(ClientConfig::new("windows"), transport, b);
        let mut ask = |c: &mut Client<_>| {
            let query = json!({"type": "ax.query", "id": "e", "session": "s", "ts": 1.0, "data": {"query_id": "q"}});
            brain.send_text(query.to_string()).unwrap();
            c.pump(Duration::from_secs(1)).unwrap();
        };
        // No table went out yet: there is nothing to be out of date.
        ask(&mut c);
        assert!(!c.refresh_due);
        assert!(c.capture_once().unwrap());
        // The screen is as the table says: the idle gap stays.
        ask(&mut c);
        assert!(!c.refresh_due);
        *h.desktop.borrow_mut() = Some(Ok(tree("Continue")));
        ask(&mut c);
        assert!(c.refresh_due);
        c.refresh_due = false;
        assert!(c.capture_once().unwrap());
        ask(&mut c);
        assert!(!c.refresh_due, "the new table went out");
        // Nor while captures fail: MAX_CAPTURE_FAILURES in a row end the run.
        *h.desktop.borrow_mut() = Some(Ok(tree("Private")));
        c.capture_failures = 1;
        ask(&mut c);
        assert!(!c.refresh_due);
        c.capture_failures = 0;
        // Nothing is hurried while a website that is never shared shows.
        *h.desktop.borrow_mut() = Some(Ok(tree("Private")));
        c.site_held = true;
        ask(&mut c);
        assert!(!c.refresh_due);
    }

    #[test]
    fn a_window_still_filling_in_is_read_at_the_fastest_rate_for_a_bounded_time() {
        use crate::backend::{DesktopRoot, DesktopTree};
        use crate::privacy::{AxNode, TargetBinding};
        let owner = TargetBinding { pid: 50, start_time: 5 };
        let tree = |titles: &[&str]| DesktopTree {
            roots: vec![DesktopRoot {
                owner,
                front: true,
                nodes: titles
                    .iter()
                    .enumerate()
                    .map(|(i, t)| AxNode {
                        role: "button".into(),
                        title: Some((*t).into()),
                        enabled: true,
                        owner: Some(owner),
                        rect: [100, 100 + 40 * i as i64, 80, 30],
                        ..Default::default()
                    })
                    .collect(),
            }],
            ..Default::default()
        };
        let (transport, _peer) = crate::transport::mem_pair();
        let (b, h) = crate::fakes::backends(None);
        *h.desktop.borrow_mut() = Some(Ok(tree(&[])));
        let mut c = Client::new(ClientConfig::new("windows"), transport, b);
        let mut idle = 0;
        // A folder opened 3 s ago: past FRONT_SETTLE.
        c.front_moved = Some(Instant::now() - Duration::from_secs(3));
        // Its window gave nothing yet: read again soon.
        assert!(c.capture_once().unwrap());
        assert_eq!(c.refresh_interval(&mut idle), MIN_REFRESH);
        // The navigation pane came, then the files: still filling in.
        *h.desktop.borrow_mut() = Some(Ok(tree(&["Back"])));
        assert!(c.capture_once().unwrap());
        assert_eq!(c.refresh_interval(&mut idle), MIN_REFRESH);
        *h.desktop.borrow_mut() = Some(Ok(tree(&["Back", "alpha-report.txt"])));
        assert!(c.capture_once().unwrap());
        assert_eq!(c.refresh_interval(&mut idle), MIN_REFRESH);
        // The same read twice: it has filled in, back to the usual gap.
        assert!(c.capture_once().unwrap());
        assert_eq!(c.refresh_interval(&mut idle), Duration::from_secs(1));
        // Never past FRONT_FILL, even for a window that keeps changing or
        // never gives an element.
        *h.desktop.borrow_mut() = Some(Ok(tree(&[])));
        assert!(c.capture_once().unwrap());
        assert_eq!(c.refresh_interval(&mut idle), MIN_REFRESH);
        c.front_moved = Some(Instant::now() - FRONT_FILL);
        assert_eq!(c.refresh_interval(&mut idle), Duration::from_secs(1));
        // Nothing changed in front for a while: no faster than before.
        c.front_moved = None;
        assert_eq!(c.refresh_interval(&mut idle), Duration::from_secs(1));
    }

    #[test]
    fn a_refusal_hint_needs_one_unambiguous_input_family() {
        use crate::lines::parse;
        use crate::plan::plan;
        let m = Mapping {
            region: [0.0, 0.0, 10.0, 10.0],
            frame: [10, 10],
        };
        let planned = |l: &str| plan(&parse(l).unwrap(), &m).unwrap();
        assert_eq!(refusal_hint(&planned("click 1 1")), Some(POINTER_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned(r#"type "x""#)), Some(KEYBOARD_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned("press a")), Some(KEYBOARD_REFUSAL_HINT));
        assert_eq!(refusal_hint(&planned("wait 10")), None, "sleeps only");
        assert_eq!(refusal_hint(&[]), None, "nothing to post");
        let mixed = [planned("click 1 1"), planned("press a")].concat();
        assert_eq!(refusal_hint(&mixed), None, "both families: no guess");
    }
}

