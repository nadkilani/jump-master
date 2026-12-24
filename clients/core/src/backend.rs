//! The OS seams. Each client implements these for its platform; `fakes`
//! implements them for tests on any OS.

use crate::open::OpenTarget;
use crate::plan::PlannedEvent;
use crate::privacy::{AxNode, CapturePlan, ProcessProbe, TargetBinding, WindowInfo};
use crate::protocol::{AxElement, DisplayInfo, FrontUnread, Mode, Point};

/// One encoded frame.
#[derive(Debug, Clone)]
pub struct Frame {
    pub jpeg: Vec<u8>,
    pub width: u32,
    pub height: u32,
    /// The process the pixels came from: Some(binding) for a Private-mode
    /// frame built only from that process's windows, None for full screen.
    pub owner: Option<TargetBinding>,
}

pub trait Capture {
    /// Re-read the display layout before bounds are used for a frame
    /// (#748). Default: no-op for backends that already read live
    /// coordinates (X11) or cannot change (portal snapshots). The session
    /// calls this at the top of every capture cycle.
    fn refresh(&mut self) {}
    fn displays(&self) -> Vec<DisplayInfo>;
    /// `[x, y, w, h]` of a display in global points.
    fn display_bounds(&self, display: u32) -> Option<[f64; 4]>;
    /// Top-level windows with their owning process (for Private mode).
    fn windows(&self) -> Vec<WindowInfo>;
    /// Capture what `plan` allows: its region, masked to `plan.keep` when set.
    /// Windows: Windows.Graphics.Capture (per window in Private mode).
    /// Linux: X11 per-window capture, or the ScreenCast portal on Wayland.
    fn grab(&mut self, display: u32, plan: &CapturePlan) -> Result<Frame, String>;
}

#[derive(Debug, Clone, PartialEq)]
pub enum AxAction {
    Press,
    Focus,
    /// `type #N "text"`: the text takes the place of what a field known to
    /// hold one line has, goes after what any other field has, and picks the
    /// option of a list box that reads exactly so. An element that takes no
    /// text answers `takes_no_text`, a list without that option `no_option`.
    /// (Linux: the text goes in at the caret, and no option is picked.)
    Insert(String),
}

/// Focusing an element, or pressing a text field, in Background mode (#747).
pub const BACKGROUND_FOCUS: &str =
    "background_focus: focusing would steal the foreground in Background mode; use coordinates or Drive mode";
/// The same for a list box on Windows and at a desk, where [`AxAction::Insert`] chooses.
pub const BACKGROUND_FOCUS_LIST: &str = "background_focus: focusing would steal the foreground in Background mode; \
     to choose from a list write type #N \"the option's text\"";

pub trait Accessibility {
    /// The bound target's accessibility tree, rects in pixels of the frame
    /// that shows `region` at `frame` size. Reads only that process.
    /// Windows: UI Automation. Linux: AT-SPI.
    fn tree(&mut self, target: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String>;
    /// Act on an element without the pointer (invoke, focus, set value).
    /// Returns the `observed.via` value: ax-press, ax-focus, ax-insert, ax-value.
    fn act(&mut self, target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String>;
    /// The element with keyboard focus when it belongs to the bound target:
    /// what Space or Return would press. None when nothing of the target has
    /// focus or the backend cannot tell. Reads only that process.
    fn focus(&mut self, _target: TargetBinding) -> Option<Focus> {
        None
    }
    /// Password fields on screen now, `[x, y, w, h]` in global points, to
    /// black out of the next frame: their bounds only, never a value.
    /// `target` is the bound app in Private mode, None for full screen.
    /// Err holds the frame (nothing is sent): the backend could not tell
    /// whether a password field is showing, or where. Default: none, for a
    /// backend that does not mask.
    fn secure_fields(&mut self, _target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        Ok(Vec::new())
    }
    /// [`Accessibility::secure_fields`] read again right after a grab, to
    /// compare with the read before it: never answered from a scan made
    /// before the grab (a backend that reuses scans scans again here).
    fn secure_fields_fresh(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        self.secure_fields(target)
    }
    /// Why nothing of the screen may go out now: a browser window that
    /// `region` (global points) would show has a website open that is never
    /// shared (`--exclude-site`), or does not say which one it has open.
    /// Read fresh on every call. Default: none, for a backend with no list.
    fn private_site(&mut self, _target: Option<TargetBinding>, _region: [f64; 4]) -> Option<String> {
        None
    }
    /// [`Accessibility::private_site`] for the window in front alone, on
    /// whichever display it is: where keys go without a bound app.
    fn private_front(&mut self) -> Option<String> {
        None
    }
    /// The readable text of the page the last [`Accessibility::tree`] read
    /// (`ax.elements` `page_text`), taken: a second call gives None. Only a
    /// backend bound to a web page of its own (a desk) has any: from the
    /// top of what shows and on below it, never a field's value, never
    /// hidden text. None after a failed read. Default: none.
    fn page_text(&mut self) -> Option<String> {
        None
    }
    /// Whether [`Accessibility::desktop`] reads anything. Default: no, and
    /// the session then sends no element tables on the whole desktop and
    /// answers `ax.query` there with none.
    fn reads_desktop(&self) -> bool {
        false
    }
    /// The whole desktop (no bound app): what a screen reader would read
    /// of the window in front and of the taskbar, rects in pixels of the
    /// frame that shows `region` at `frame`. Never a window that is not on
    /// the frame, an excluded app's or this app's own. Err: nothing could
    /// be read at all.
    fn desktop(&mut self, _region: [f64; 4], _frame: [u32; 2]) -> Result<DesktopTree, String> {
        Err("this client reads no elements on the whole desktop".into())
    }
    /// The whole desktop (no bound app): the app whose window is in front
    /// and its focused element, read the way [`Accessibility::focus`] reads
    /// a bound target's. Nothing for an excluded app or this app's own
    /// window. Default: nothing known.
    fn front_focus(&mut self) -> FrontFocus {
        FrontFocus::default()
    }
    /// Whether the reads that follow ([`Accessibility::tree`],
    /// [`Accessibility::desktop`]) also note what is scrolled out of view,
    /// for an `ax.query` that asks for it. The session turns it on for that
    /// one answer only, so frames and their tables read as before. Default:
    /// this backend notes nothing.
    fn note_out_of_view(&mut self, _on: bool) {}
    /// What the last read noted out of view (the bound target's, or the
    /// window in front's on the whole desktop), nearest to the view first,
    /// at most [`crate::privacy::MAX_OUT_OF_VIEW`]. Empty when the read was
    /// not asked to note it.
    fn out_of_view(&self) -> Vec<OutOfView> {
        Vec::new()
    }
    /// One step towards showing `element`, one of the last read's
    /// [`Accessibility::out_of_view`] as the table gave it: when it shows
    /// now, [`Reveal::InView`] with its rectangle read now (pixels of the
    /// frame that shows `region` at `frame`), and nothing moves; otherwise
    /// one scroll. Err when it is gone, belongs to another app instance
    /// than `owner`, or nothing can scroll it. Never moves the pointer and
    /// never types. Default: this backend scrolls nothing.
    fn reveal(
        &mut self,
        _owner: TargetBinding,
        _element: &AxElement,
        _region: [f64; 4],
        _frame: [u32; 2],
    ) -> Result<Reveal, String> {
        Err("this client cannot scroll an element into view".into())
    }
    /// Look in the lists of `owner`'s windows of the last read that make
    /// their items only when scrolled to (a virtualized list, as File
    /// Explorer's; UI Automation's ItemContainerPattern) for an item named
    /// exactly `name`. Found: it is made, asked once to scroll into view,
    /// and answered read as the elements are (rectangle in pixels of the
    /// frame that shows `region` at `frame`, maybe still out of view);
    /// [`Accessibility::reveal`] then takes it as one of `out_of_view`.
    /// Never a password field, never another process's. Ok(None): no list
    /// has it, and the next [`Accessibility::item_names`] walk from the
    /// first item. Default: this backend has no such list.
    fn find_item(
        &mut self,
        _owner: TargetBinding,
        _name: &str,
        _region: [f64; 4],
        _frame: [u32; 2],
    ) -> Result<Option<AxNode>, String> {
        Ok(None)
    }
    /// The names of the next `max` items at most of the lists
    /// [`Accessibility::find_item`] looked in, in list order, after the
    /// ones walked so far: Some(names) for each step, with the unnamed and
    /// password items left out, None once every item was walked. Only
    /// reads names; nothing is made or scrolled. Default: none.
    fn item_names(&mut self, _owner: TargetBinding, _max: usize) -> Result<Option<Vec<String>>, String> {
        Ok(None)
    }
}

/// An element a read found scrolled out of view: read as the elements in
/// view are, without what is under it, and where it is.
#[derive(Debug, Clone, PartialEq)]
pub struct OutOfView {
    pub node: AxNode,
    /// "above", "below", "left" or "right" of what shows.
    pub side: &'static str,
}

/// One step of [`Accessibility::reveal`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reveal {
    /// It shows, at this rectangle in frame pixels.
    InView([i64; 4]),
    /// It did not show yet; one scroll went to the app.
    Scrolled,
}

/// [`Accessibility::front_focus`]: `client.state` `frontmost_bundle` and
/// `ax_focus` on the whole desktop.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct FrontFocus {
    /// The program of the window in front, as the platform names apps
    /// (Windows: the image name, lowercase, without folder or `.exe`).
    pub app: Option<String>,
    /// Its focused element; None when the focus is in another process or
    /// unknown.
    pub focus: Option<Focus>,
}

/// One part of the desktop that was read: its accessibility tree and the
/// app instance it belongs to. Nodes of any other process under it are
/// never listed.
#[derive(Debug, Clone, PartialEq)]
pub struct DesktopRoot {
    pub owner: TargetBinding,
    pub nodes: Vec<AxNode>,
    /// The window in front (and its own menus and dialogs), not the taskbar.
    pub front: bool,
}

/// What [`Accessibility::desktop`] read.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct DesktopTree {
    /// The window in front first, then the taskbar.
    pub roots: Vec<DesktopRoot>,
    /// Frame-pixel rects blacked out of the frame (the windows of excluded
    /// apps): no element whose centre is in one is listed.
    pub hidden: Vec<[i64; 4]>,
    /// Why the window in front gave nothing (no window, an excluded app,
    /// this app's own window, not on the frame, not responding), or why one
    /// of its windows that is still open could not be read this time (UI
    /// Automation ran out of time on a busy app). Local only: it can name
    /// nothing, and it never goes to the brain.
    pub front_refused: Option<String>,
    /// What the brain may be told of it (`ax.elements` `front_unread`):
    /// only that the app in front is not answering. None for every other
    /// reason, and when the window in front was read.
    pub front_unread: Option<FrontUnread>,
}

/// The focused element as `client.state` reports it (`ax_focus`): its role,
/// its name and the title and text of the dialog around it ("" without one).
/// Never a field's value.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Focus {
    pub role: String,
    pub title: String,
    pub context: String,
    /// The platform's id for the element (Windows: its AutomationId; ""
    /// when it has none). Never read for a password field.
    pub id: String,
    /// Whether it is a multi-line text area; None when the backend cannot
    /// tell. Never read for a password field.
    pub multiline: Option<bool>,
}

pub trait Input {
    /// `input_backend` in session.create.
    fn name(&self) -> &'static str;
    /// Post events. Background mode delivers to `target` only (no pointer
    /// takeover); drive mode posts system input. Returns `observed.via`.
    fn post(
        &mut self,
        events: &[PlannedEvent],
        mode: Mode,
        target: Option<TargetBinding>,
    ) -> Result<&'static str, String>;
    /// Keys and buttons the agent holds down now (`plan::Held::names`). A
    /// backend that posts system input tracks them, leaves them out of its
    /// "user holds a modifier" check, and lets go of them in `release_all`.
    fn held(&self) -> Vec<String> {
        Vec::new()
    }
    /// Where the pointer is, in global points. None when the backend cannot
    /// tell; the session then sends no `client.state`.
    fn pointer(&self) -> Option<Point> {
        None
    }
    /// Let go of everything the agent holds; returns what was released. The
    /// session calls it on Esc twice, user takeover, a failed post, `release
    /// all` and exit. A backend whose post fails part way through also
    /// releases before returning the error.
    fn release_all(&mut self) -> Result<Vec<String>, String> {
        Ok(Vec::new())
    }
    /// Let go as a stop does (Esc twice, takeover, a failed post, exit): a
    /// held mouse button first goes back to where it went down
    /// (`Held::let_go_events`), so the control it was dragged onto does not
    /// fire. Backends that hold a button override it.
    fn let_go(&mut self) -> Result<Vec<String>, String> {
        self.release_all()
    }
    /// Open what the person approved (#18), already checked by
    /// [`crate::open::classify`]: an app Start knows by that exact name, a
    /// folder in the file manager, an https link in the default browser.
    /// `front`: bring it to the front (Drive); otherwise only start it.
    /// Returns `observed.via`. Default: this client opens nothing.
    fn open(&mut self, _target: &OpenTarget, _front: bool) -> Result<&'static str, String> {
        Err("open_unavailable: this client cannot open apps, folders or links".into())
    }
}

/// Every OS seam a client needs, boxed so the session is OS-neutral.
pub struct Backends {
    pub capture: Box<dyn Capture>,
    pub ax: Box<dyn Accessibility>,
    pub input: Box<dyn Input>,
    pub probe: Box<dyn ProcessProbe>,
}
