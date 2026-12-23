//! Fake OS backends: a fixture frame, a scripted accessibility tree, an input
//! recorder. They run on any OS and never touch the real screen, pointer or
//! keyboard, so the whole client is testable on a Mac.

use std::cell::RefCell;
use std::collections::{HashMap, VecDeque};
use std::rc::Rc;

use crate::backend::{
    Accessibility, AxAction, Backends, Capture, DesktopTree, Focus, Frame, FrontFocus, Input, OutOfView, Reveal,
};
use crate::open::OpenTarget;
use crate::plan::{Held, PlannedEvent};
use crate::privacy::{AxNode, CapturePlan, ProcessProbe, TargetBinding, WindowInfo};
use crate::protocol::{AxElement, DisplayInfo, Mode, Point};

/// 1280x800 JPEG: white, a blue button-sized block in the middle.
pub const FIXTURE_JPEG: &[u8] = include_bytes!("../fixtures/frame.jpg");
pub const FIXTURE_SIZE: [u32; 2] = [1280, 800];

/// One answer of `secure_fields`: password field rects, or why it failed.
pub type SecureRead = Result<Vec<[f64; 4]>, String>;
/// The `[region, frame]` one `desktop` read was asked for.
pub type DesktopRead = ([f64; 4], [u32; 2]);

pub struct FakeCapture {
    pub display: DisplayInfo,
    pub windows: Vec<WindowInfo>,
    /// The owner the next frames report (Private mode). None = full screen.
    pub owner: Option<TargetBinding>,
    pub grabs: Rc<RefCell<u32>>,
    /// How many of the next grabs fail, like a window that closed between
    /// the window list and the read.
    pub fail_grabs: Rc<RefCell<u32>>,
    /// `plan.mask` of every grab.
    pub masks: Rc<RefCell<Vec<Vec<[f64; 4]>>>>,
    /// Displays after `display` (a second monitor), primary first.
    pub more_displays: Rc<RefCell<Vec<DisplayInfo>>>,
    /// When set, the windows the OS lists now (the app moved), instead of `windows`.
    pub moved: Rc<RefCell<Option<Vec<WindowInfo>>>>,
    /// When set, the next grab moves the windows to these while it captures.
    pub move_during_grab: Rc<RefCell<Option<Vec<WindowInfo>>>>,
}

impl FakeCapture {
    pub fn new() -> Self {
        FakeCapture {
            display: DisplayInfo {
                id: 1,
                width_pt: 1280.0,
                height_pt: 800.0,
                scale: 1.0,
                origin: [0.0, 0.0],
            },
            windows: Vec::new(),
            owner: None,
            grabs: Rc::new(RefCell::new(0)),
            fail_grabs: Rc::new(RefCell::new(0)),
            masks: Rc::default(),
            more_displays: Rc::default(),
            moved: Rc::default(),
            move_during_grab: Rc::default(),
        }
    }
}

impl Default for FakeCapture {
    fn default() -> Self {
        Self::new()
    }
}

impl Capture for FakeCapture {
    fn displays(&self) -> Vec<DisplayInfo> {
        let mut all = vec![self.display.clone()];
        all.extend(self.more_displays.borrow().iter().cloned());
        all
    }
    fn display_bounds(&self, display: u32) -> Option<[f64; 4]> {
        let d = self.displays().into_iter().find(|d| d.id == display)?;
        Some([d.origin[0], d.origin[1], d.width_pt, d.height_pt])
    }
    fn windows(&self) -> Vec<WindowInfo> {
        self.moved.borrow().clone().unwrap_or_else(|| self.windows.clone())
    }
    fn grab(&mut self, _display: u32, plan: &CapturePlan) -> Result<Frame, String> {
        *self.grabs.borrow_mut() += 1;
        self.masks.borrow_mut().push(plan.mask.clone());
        if let Some(moved) = self.move_during_grab.borrow_mut().take() {
            *self.moved.borrow_mut() = Some(moved);
        }
        let mut fail = self.fail_grabs.borrow_mut();
        if *fail > 0 {
            *fail -= 1;
            return Err("capture: window gone (fake)".into());
        }
        // The fixture stands in for whatever the plan allows; Private-mode
        // frames report the owner the test set.
        let owner = if plan.keep.is_some() { self.owner } else { None };
        Ok(Frame {
            jpeg: FIXTURE_JPEG.to_vec(),
            width: FIXTURE_SIZE[0],
            height: FIXTURE_SIZE[1],
            owner,
        })
    }
}

#[derive(Default)]
pub struct FakeAccessibility {
    pub tree: Rc<RefCell<Vec<AxNode>>>,
    pub acted: Rc<RefCell<Vec<(String, AxAction)>>>,
    pub reads: Rc<RefCell<Vec<TargetBinding>>>,
    /// What `focus` answers, and for which target it was asked.
    pub focus: Rc<RefCell<Option<Focus>>>,
    pub focus_reads: Rc<RefCell<Vec<TargetBinding>>>,
    /// What `front_focus` answers on the whole desktop, and how often it
    /// was asked.
    pub front_focus: Rc<RefCell<FrontFocus>>,
    pub front_focus_reads: Rc<RefCell<u32>>,
    /// What `secure_fields` answers: these rects, or `secure_fail` as its
    /// error. `secure_next` answers first, one read each, when not empty.
    pub secure: Rc<RefCell<Vec<[f64; 4]>>>,
    pub secure_fail: Rc<RefCell<Option<String>>>,
    pub secure_next: Rc<RefCell<VecDeque<SecureRead>>>,
    /// The target each `secure_fields` read was for.
    pub secure_reads: Rc<RefCell<Vec<Option<TargetBinding>>>>,
    /// What `private_site` answers: `site_next` first, one read each, then
    /// `site`. And the region of each read.
    pub site: Rc<RefCell<Option<String>>>,
    pub site_next: Rc<RefCell<VecDeque<Option<String>>>>,
    pub site_reads: Rc<RefCell<Vec<[f64; 4]>>>,
    /// What `private_front` answers before `site`.
    pub site_front: Rc<RefCell<Option<String>>>,
    /// The next this many tree reads fail, as a hung app's would.
    pub fail_trees: Rc<RefCell<u32>>,
    /// What `desktop` answers on the whole desktop. None (the default):
    /// this backend reads nothing there, as before.
    pub desktop: Rc<RefCell<Option<Result<DesktopTree, String>>>>,
    /// The `[region, frame]` of each `desktop` read.
    pub desktop_reads: Rc<RefCell<Vec<DesktopRead>>>,
    /// What a read asked to note what is out of view finds there.
    pub out_of_view: Rc<RefCell<Vec<OutOfView>>>,
    /// Whether reads note what is out of view now, whether the last one
    /// did, and how many did.
    pub noting: Rc<RefCell<bool>>,
    pub last_noted: Rc<RefCell<bool>>,
    pub noted_reads: Rc<RefCell<u32>>,
    /// What each `reveal` step answers, in order; once empty, an error.
    pub reveal_steps: Rc<RefCell<VecDeque<Result<Reveal, String>>>>,
    /// The element each `reveal` step was asked for.
    pub reveal_asked: Rc<RefCell<Vec<AxElement>>>,
    /// The items of a list that makes them only when scrolled to, in list
    /// order: `find_item` finds one by its title, `item_names` walks them.
    pub items: Rc<RefCell<Vec<AxNode>>>,
    /// The name each `find_item` was asked for.
    pub items_asked: Rc<RefCell<Vec<String>>>,
    /// Where the `item_names` walk is, and how many steps it took.
    pub item_walk: Rc<RefCell<usize>>,
    pub item_steps: Rc<RefCell<u32>>,
    /// The page text a tree read finds with the tree, as a desk's does.
    /// None (the default): none, as every other backend.
    pub page_text: Rc<RefCell<Option<String>>>,
    /// What the last tree read found of it, until `page_text` takes it.
    pub text_read: Option<String>,
}

impl FakeAccessibility {
    fn read_once(&self) {
        let noting = *self.noting.borrow();
        *self.last_noted.borrow_mut() = noting;
        if noting {
            *self.noted_reads.borrow_mut() += 1;
        }
    }
}

impl Accessibility for FakeAccessibility {
    fn tree(&mut self, target: TargetBinding, _region: [f64; 4], _frame: [u32; 2]) -> Result<Vec<AxNode>, String> {
        self.reads.borrow_mut().push(target);
        self.read_once();
        self.text_read = None;
        let mut fail = self.fail_trees.borrow_mut();
        if *fail > 0 {
            *fail -= 1;
            return Err("UIA: element not available (0x80040201) at C:\\Users\\me (fake)".into());
        }
        self.text_read = self.page_text.borrow().clone();
        Ok(self.tree.borrow().clone())
    }
    fn page_text(&mut self) -> Option<String> {
        self.text_read.take()
    }
    fn act(&mut self, _target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String> {
        let name = element.title.clone().or(element.label.clone()).unwrap_or_default();
        self.acted.borrow_mut().push((name, action.clone()));
        Ok(match action {
            AxAction::Press => "ax-press",
            AxAction::Focus => "ax-focus",
            AxAction::Insert(_) => "ax-insert",
        })
    }
    fn focus(&mut self, target: TargetBinding) -> Option<Focus> {
        self.focus_reads.borrow_mut().push(target);
        self.focus.borrow().clone()
    }
    fn front_focus(&mut self) -> FrontFocus {
        *self.front_focus_reads.borrow_mut() += 1;
        self.front_focus.borrow().clone()
    }
    fn reads_desktop(&self) -> bool {
        self.desktop.borrow().is_some()
    }
    fn desktop(&mut self, region: [f64; 4], frame: [u32; 2]) -> Result<DesktopTree, String> {
        self.desktop_reads.borrow_mut().push((region, frame));
        self.read_once();
        self.desktop
            .borrow()
            .clone()
            .unwrap_or_else(|| Err("no desktop reader (fake)".into()))
    }
    fn note_out_of_view(&mut self, on: bool) {
        *self.noting.borrow_mut() = on;
    }
    fn out_of_view(&self) -> Vec<OutOfView> {
        if *self.last_noted.borrow() {
            self.out_of_view.borrow().clone()
        } else {
            Vec::new()
        }
    }
    fn reveal(
        &mut self,
        _owner: TargetBinding,
        element: &AxElement,
        _region: [f64; 4],
        _frame: [u32; 2],
    ) -> Result<Reveal, String> {
        self.reveal_asked.borrow_mut().push(element.clone());
        self.reveal_steps
            .borrow_mut()
            .pop_front()
            .unwrap_or_else(|| Err("nothing scrolls it (fake)".into()))
    }
    fn find_item(
        &mut self,
        owner: TargetBinding,
        name: &str,
        _region: [f64; 4],
        _frame: [u32; 2],
    ) -> Result<Option<AxNode>, String> {
        self.items_asked.borrow_mut().push(name.to_string());
        *self.item_walk.borrow_mut() = 0;
        Ok(self
            .items
            .borrow()
            .iter()
            .find(|n| n.owner == Some(owner) && n.title.as_deref() == Some(name))
            .cloned())
    }
    fn item_names(&mut self, owner: TargetBinding, max: usize) -> Result<Option<Vec<String>>, String> {
        *self.item_steps.borrow_mut() += 1;
        let items = self.items.borrow();
        let mut at = self.item_walk.borrow_mut();
        if *at >= items.len() {
            return Ok(None);
        }
        let end = (*at + max).min(items.len());
        let names = items[*at..end]
            .iter()
            .filter(|n| n.owner == Some(owner) && !n.secure)
            .filter_map(|n| n.title.clone())
            .collect();
        *at = end;
        Ok(Some(names))
    }
    fn private_site(&mut self, _target: Option<TargetBinding>, region: [f64; 4]) -> Option<String> {
        self.site_reads.borrow_mut().push(region);
        let next = self.site_next.borrow_mut().pop_front();
        next.unwrap_or_else(|| self.site.borrow().clone())
    }
    fn private_front(&mut self) -> Option<String> {
        self.site_front.borrow().clone().or_else(|| self.site.borrow().clone())
    }
    fn secure_fields(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        self.secure_reads.borrow_mut().push(target);
        if let Some(next) = self.secure_next.borrow_mut().pop_front() {
            return next;
        }
        match self.secure_fail.borrow().clone() {
            Some(why) => Err(why),
            None => Ok(self.secure.borrow().clone()),
        }
    }
}

/// Records what would be posted and what the agent would hold. `fail_after`
/// makes the next post stop after that many events, like a SendInput call
/// that Windows cuts short; the fake then releases, as a real backend must.
#[derive(Default)]
pub struct FakeInput {
    pub posted: Rc<RefCell<Vec<(Mode, PlannedEvent)>>>,
    pub held: Rc<RefCell<Held>>,
    /// Every release, with what it let go of.
    pub released: Rc<RefCell<Vec<Vec<String>>>>,
    pub fail_after: Rc<RefCell<Option<usize>>>,
    /// Where the pointer is. None (the default): the session sends no state.
    pub pointer: Rc<RefCell<Option<Point>>>,
    /// Everything `open` was asked to open (#18).
    pub opened: Rc<RefCell<Vec<OpenTarget>>>,
    /// For each open: whether it was to come to the front (Drive).
    pub opened_in_front: Rc<RefCell<Vec<bool>>>,
}

impl Input for FakeInput {
    fn name(&self) -> &'static str {
        "fake"
    }
    fn post(
        &mut self,
        events: &[PlannedEvent],
        mode: Mode,
        target: Option<TargetBinding>,
    ) -> Result<&'static str, String> {
        assert!(
            !mode.posts_nothing(),
            "dry-run and guide must never reach an input backend"
        );
        let cut = self.fail_after.borrow_mut().take();
        for e in events.iter().take(cut.unwrap_or(usize::MAX)) {
            self.posted.borrow_mut().push((mode, e.clone()));
            self.held.borrow_mut().apply(e);
        }
        if cut.is_some_and(|n| n < events.len()) {
            self.release_all()?;
            return Err("input: blocked part way (fake)".into());
        }
        Ok(if mode == Mode::Background && target.is_some() {
            "pid-events"
        } else {
            "hid-events"
        })
    }
    fn held(&self) -> Vec<String> {
        self.held.borrow().names()
    }
    fn pointer(&self) -> Option<Point> {
        *self.pointer.borrow()
    }
    fn release_all(&mut self) -> Result<Vec<String>, String> {
        let ups = self.held.borrow().release_events();
        self.release_with(ups)
    }
    fn let_go(&mut self) -> Result<Vec<String>, String> {
        let ups = self.held.borrow().let_go_events();
        self.release_with(ups)
    }
    fn open(&mut self, target: &OpenTarget, front: bool) -> Result<&'static str, String> {
        if matches!(target, OpenTarget::App { name } if name == "Missing") {
            return Err("open_not_found".into());
        }
        self.opened.borrow_mut().push(target.clone());
        self.opened_in_front.borrow_mut().push(front);
        Ok("shell")
    }
}

impl FakeInput {
    fn release_with(&mut self, ups: Vec<PlannedEvent>) -> Result<Vec<String>, String> {
        let names = self.held.borrow().names();
        let mode = self.posted.borrow().last().map(|(m, _)| *m).unwrap_or(Mode::Drive);
        self.posted.borrow_mut().extend(ups.into_iter().map(|e| (mode, e)));
        self.held.borrow_mut().clear();
        self.released.borrow_mut().push(names.clone());
        Ok(names)
    }
}

#[derive(Default, Clone)]
pub struct FakeProbe {
    pub alive: Rc<RefCell<HashMap<u32, u64>>>,
    pub frontmost: Rc<RefCell<Option<TargetBinding>>>,
    pub front_window: Rc<RefCell<Option<u64>>>,
}

impl ProcessProbe for FakeProbe {
    fn start_time(&self, pid: u32) -> Option<u64> {
        self.alive.borrow().get(&pid).copied()
    }
    fn frontmost(&self) -> Option<TargetBinding> {
        *self.frontmost.borrow()
    }
    fn front_window(&self) -> Option<u64> {
        *self.front_window.borrow()
    }
}

/// Handles to inspect the fakes after they are boxed into `Backends`.
pub struct FakeHandles {
    pub grabs: Rc<RefCell<u32>>,
    pub fail_grabs: Rc<RefCell<u32>>,
    pub masks: Rc<RefCell<Vec<Vec<[f64; 4]>>>>,
    pub more_displays: Rc<RefCell<Vec<DisplayInfo>>>,
    pub moved: Rc<RefCell<Option<Vec<WindowInfo>>>>,
    pub move_during_grab: Rc<RefCell<Option<Vec<WindowInfo>>>>,
    pub secure: Rc<RefCell<Vec<[f64; 4]>>>,
    pub secure_fail: Rc<RefCell<Option<String>>>,
    pub secure_next: Rc<RefCell<VecDeque<SecureRead>>>,
    pub secure_reads: Rc<RefCell<Vec<Option<TargetBinding>>>>,
    pub site: Rc<RefCell<Option<String>>>,
    pub site_next: Rc<RefCell<VecDeque<Option<String>>>>,
    pub site_reads: Rc<RefCell<Vec<[f64; 4]>>>,
    pub site_front: Rc<RefCell<Option<String>>>,
    pub tree: Rc<RefCell<Vec<AxNode>>>,
    pub acted: Rc<RefCell<Vec<(String, AxAction)>>>,
    pub ax_reads: Rc<RefCell<Vec<TargetBinding>>>,
    pub posted: Rc<RefCell<Vec<(Mode, PlannedEvent)>>>,
    pub held: Rc<RefCell<Held>>,
    pub released: Rc<RefCell<Vec<Vec<String>>>>,
    pub fail_after: Rc<RefCell<Option<usize>>>,
    pub alive: Rc<RefCell<HashMap<u32, u64>>>,
    pub focus: Rc<RefCell<Option<Focus>>>,
    pub focus_reads: Rc<RefCell<Vec<TargetBinding>>>,
    pub front_focus: Rc<RefCell<FrontFocus>>,
    pub front_focus_reads: Rc<RefCell<u32>>,
    pub pointer: Rc<RefCell<Option<Point>>>,
    pub frontmost: Rc<RefCell<Option<TargetBinding>>>,
    pub opened: Rc<RefCell<Vec<OpenTarget>>>,
    pub opened_in_front: Rc<RefCell<Vec<bool>>>,
    pub fail_trees: Rc<RefCell<u32>>,
    pub desktop: Rc<RefCell<Option<Result<DesktopTree, String>>>>,
    pub desktop_reads: Rc<RefCell<Vec<DesktopRead>>>,
    pub front_window: Rc<RefCell<Option<u64>>>,
    pub out_of_view: Rc<RefCell<Vec<OutOfView>>>,
    pub noting: Rc<RefCell<bool>>,
    pub noted_reads: Rc<RefCell<u32>>,
    pub reveal_steps: Rc<RefCell<VecDeque<Result<Reveal, String>>>>,
    pub reveal_asked: Rc<RefCell<Vec<AxElement>>>,
    pub items: Rc<RefCell<Vec<AxNode>>>,
    pub items_asked: Rc<RefCell<Vec<String>>>,
    pub item_steps: Rc<RefCell<u32>>,
    pub page_text: Rc<RefCell<Option<String>>>,
}

/// Fake backends. `target` makes the fake capture report frames from that
/// app instance and lists one window for it; it is also alive in the probe.
pub fn backends(target: Option<TargetBinding>) -> (Backends, FakeHandles) {
    let mut capture = FakeCapture::new();
    let probe = FakeProbe::default();
    if let Some(t) = target {
        capture.owner = Some(t);
        capture.windows.push(WindowInfo {
            owner: t,
            rect: [100.0, 100.0, 800.0, 500.0],
            on_screen: true,
        });
        probe.alive.borrow_mut().insert(t.pid, t.start_time);
    }
    let ax = FakeAccessibility::default();
    let input = FakeInput::default();
    let handles = FakeHandles {
        grabs: capture.grabs.clone(),
        fail_grabs: capture.fail_grabs.clone(),
        masks: capture.masks.clone(),
        more_displays: capture.more_displays.clone(),
        moved: capture.moved.clone(),
        move_during_grab: capture.move_during_grab.clone(),
        secure: ax.secure.clone(),
        secure_fail: ax.secure_fail.clone(),
        secure_next: ax.secure_next.clone(),
        secure_reads: ax.secure_reads.clone(),
        site: ax.site.clone(),
        site_next: ax.site_next.clone(),
        site_reads: ax.site_reads.clone(),
        site_front: ax.site_front.clone(),
        tree: ax.tree.clone(),
        acted: ax.acted.clone(),
        ax_reads: ax.reads.clone(),
        posted: input.posted.clone(),
        held: input.held.clone(),
        released: input.released.clone(),
        fail_after: input.fail_after.clone(),
        alive: probe.alive.clone(),
        focus: ax.focus.clone(),
        focus_reads: ax.focus_reads.clone(),
        front_focus: ax.front_focus.clone(),
        front_focus_reads: ax.front_focus_reads.clone(),
        pointer: input.pointer.clone(),
        frontmost: probe.frontmost.clone(),
        opened: input.opened.clone(),
        opened_in_front: input.opened_in_front.clone(),
        fail_trees: ax.fail_trees.clone(),
        desktop: ax.desktop.clone(),
        desktop_reads: ax.desktop_reads.clone(),
        front_window: probe.front_window.clone(),
        out_of_view: ax.out_of_view.clone(),
        noting: ax.noting.clone(),
        noted_reads: ax.noted_reads.clone(),
        reveal_steps: ax.reveal_steps.clone(),
        reveal_asked: ax.reveal_asked.clone(),
        items: ax.items.clone(),
        items_asked: ax.items_asked.clone(),
        item_steps: ax.item_steps.clone(),
        page_text: ax.page_text.clone(),
    };
    (
        Backends {
            capture: Box::new(capture),
            ax: Box::new(ax),
            input: Box::new(input),
            probe: Box::new(probe),
        },
        handles,
    )
}
