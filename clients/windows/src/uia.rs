//! UI Automation elements to the core's normalized accessibility nodes. Pure:
//! the real backend reads these fields with IUIAutomation (cached properties,
//! a cache request scoped to the target's top-level windows) and hands them
//! here, so the mapping and the privacy rules are tested on any OS.

use freefall_client_core::backend::{AxAction, BACKGROUND_FOCUS, BACKGROUND_FOCUS_LIST, Focus};
use freefall_client_core::privacy::{AxNode, TargetBinding};
use freefall_client_core::protocol::AxElement;

/// UIA_*ControlTypeId values.
pub mod control {
    pub const BUTTON: i32 = 50000;
    pub const CHECK_BOX: i32 = 50002;
    pub const COMBO_BOX: i32 = 50003;
    pub const EDIT: i32 = 50004;
    pub const HYPERLINK: i32 = 50005;
    pub const IMAGE: i32 = 50006;
    pub const LIST_ITEM: i32 = 50007;
    /// A menu: an open popup when it is a top-level window of its own (see
    /// `layer`), but WPF's menu bar and a web page's role=menu are menus too.
    pub const MENU: i32 = 50009;
    pub const MENU_ITEM: i32 = 50011;
    pub const RADIO_BUTTON: i32 = 50013;
    pub const SLIDER: i32 = 50015;
    pub const SPINNER: i32 = 50016;
    pub const TAB_ITEM: i32 = 50019;
    pub const TEXT: i32 = 50020;
    pub const TREE_ITEM: i32 = 50024;
    pub const DATA_ITEM: i32 = 50029;
    /// The row of column headers at the top of a list in details view.
    pub const HEADER: i32 = 50034;
    pub const DOCUMENT: i32 = 50030;
    pub const SPLIT_BUTTON: i32 = 50031;
    pub const WINDOW: i32 = 50032;
}

pub fn role(control_type: i32) -> &'static str {
    use control::*;
    match control_type {
        BUTTON | SPLIT_BUTTON => "button",
        EDIT => "field",
        DOCUMENT => "document", // a whole page or document: not a text field for the focus floor
        HYPERLINK => "link",
        TAB_ITEM => "tab",
        MENU_ITEM => "menuitem",
        DATA_ITEM => "cell",
        LIST_ITEM | TREE_ITEM => "row",
        CHECK_BOX => "checkbox",
        RADIO_BUTTON => "radio",
        COMBO_BOX => "combobox",
        SLIDER | SPINNER => "slider",
        TEXT => "text",
        IMAGE => "image",
        WINDOW => "window",
        _ => "group",
    }
}

/// The layer an element opens on top of the app, for itself and everything
/// under it. The element table lists what is in it first, so a covered
/// control with the same name behind it is not taken for it.
/// - "menu": a menu that is a top-level window of its own, as an open popup
///   is (a context menu, a menu bar's drop-down). A menu inside a window is
///   never marked: it can be always on screen (WPF's menu bar, a web page's
///   role=menu).
/// - "dialog": a window that is modal (WindowPattern.IsModal: a message box,
///   a "Save changes?" prompt, a file dialog), unless it is a top-level
///   window with no owner window. That one is the app's own window (the main
///   window of a dialog-based app), not something open on top of it.
pub fn layer(e: &UiaElement) -> Option<&'static str> {
    match e.control_type {
        control::MENU if e.top_level => Some("menu"),
        control::WINDOW if e.is_modal && (e.owned || !e.top_level) => Some("dialog"),
        _ => None,
    }
}

/// UIA_*PropertyId values the backend's one cache request holds. The value
/// (ValuePattern.Value) is deliberately not cached: it is read afterwards for
/// text fields only, and never for a password field or anything under it.
pub mod property {
    pub const BOUNDING_RECTANGLE: i32 = 30001;
    pub const PROCESS_ID: i32 = 30002;
    pub const CONTROL_TYPE: i32 = 30003;
    pub const NAME: i32 = 30005;
    pub const IS_ENABLED: i32 = 30010;
    pub const AUTOMATION_ID: i32 = 30011;
    pub const HELP_TEXT: i32 = 30013;
    pub const IS_PASSWORD: i32 = 30019;
    /// WindowPattern.IsModal; false for anything that is not a window.
    pub const WINDOW_IS_MODAL: i32 = 30077;
    pub const NATIVE_WINDOW_HANDLE: i32 = 30020;
    pub const IS_OFFSCREEN: i32 = 30022;
    pub const CLASS_NAME: i32 = 30012;

    pub const CACHED: [i32; 11] = [
        BOUNDING_RECTANGLE,
        PROCESS_ID,
        CONTROL_TYPE,
        NAME,
        IS_ENABLED,
        AUTOMATION_ID,
        HELP_TEXT,
        IS_PASSWORD,
        WINDOW_IS_MODAL,
        NATIVE_WINDOW_HANDLE,
        IS_OFFSCREEN,
    ];

    /// Cached too, each only when the system accepts it: they tell a dialog
    /// (`uia::is_dialog`), and one that is not cached reads as "not a dialog".
    /// UIA_IsDialogPropertyId exists from Windows 10 1809 on.
    pub const DIALOG: [i32; 2] = [CLASS_NAME, super::IS_DIALOG];

    /// Cached only by a read that notes what is out of view: a list or
    /// page that scrolls (`Cached::scrollable`).
    pub const IS_SCROLL_PATTERN_AVAILABLE: i32 = 30034;
}

/// A dialog or alert, whose name and text become the `dialog` of every
/// element in it (the original project's 0.3.0 release): UIA's IsDialog (set
/// by apps and browsers for role="dialog" and role="alertdialog"), a modal
/// window (WindowPattern.IsModal), or a classic Win32 dialog box window.
/// Wider than [`layer`]: the text only lets the brain's gate ask more.
pub fn is_dialog(e: &UiaElement) -> bool {
    e.is_dialog || e.is_modal || (e.control_type == control::WINDOW && e.class_name == DIALOG_CLASS)
}

/// Longest field value put in an element table.
pub const MAX_VALUE_CHARS: usize = 200;

/// Is the value of this element read for the table? Text fields and combo
/// boxes only, never a password field, never anything under one.
pub fn reads_value(control_type: i32, is_password: bool, under_password: bool) -> bool {
    !is_password && !under_password && matches!(control_type, control::EDIT | control::COMBO_BOX)
}

/// Is this element's own text (TextPattern) read as its value when it has
/// none? A document only: the text area of Windows 11 Notepad offers no
/// ValuePattern, so what was typed in it was in no element table. Never a
/// password field, never anything under one. The read is capped at
/// MAX_VALUE_CHARS, so a long document costs no more than a short one.
pub fn reads_text(control_type: i32, is_password: bool, under_password: bool) -> bool {
    !is_password && !under_password && control_type == control::DOCUMENT
}

/// A UIA framework id that is a browser engine ("Chrome" for Edge, Chrome and
/// apps built on them, "Gecko" for Firefox). A page's document is not read
/// as one value: its text is already in the table line by line.
pub fn web_framework(framework_id: &str) -> bool {
    let f = framework_id.trim();
    f.eq_ignore_ascii_case("chrome") || f.eq_ignore_ascii_case("gecko")
}

/// Whether an item a list gave for a lookup by name is named as asked:
/// the same name, spaces around it and letter case aside. A list may
/// answer a part of a name with whatever it finds first.
pub fn names_item(got: &str, asked: &str) -> bool {
    let (got, asked) = (got.trim(), asked.trim());
    !asked.is_empty() && got.to_lowercase() == asked.to_lowercase()
}

/// A program that draws inside another app's window and has no window of
/// its own to be chosen by: the WebView2 runtime, which shows the search
/// results of Windows 11's Start and Search and the content of apps built
/// on it (new Outlook, Teams). UI Automation reports what it draws under
/// its own process, so the table, which keeps only the window's own
/// process, held one search box for an open Search window. Its elements in
/// a window being read count as that window's.
pub fn drawing_helper(image_path: &str) -> bool {
    crate::winlist::exe_matches(image_path, "msedgewebview2.exe")
}

/// The process an element counts as when the window of `owner` is read:
/// `owner` for an element of a drawing helper (`helper`: whether its
/// process is one, and not an excluded app), its own otherwise.
pub fn counted_as(pid: u32, owner: Option<u32>, helper: &mut dyn FnMut(u32) -> bool) -> u32 {
    match owner {
        Some(o) if pid != 0 && pid != o && helper(pid) => o,
        _ => pid,
    }
}

/// A field value as the table holds it: at most MAX_VALUE_CHARS characters.
pub fn clip_value(v: &str) -> String {
    v.chars().take(MAX_VALUE_CHARS).collect()
}

/// Is the on or off state of this element read for the table (issue 9)?
/// Checkboxes (TogglePattern) and radio buttons (SelectionItemPattern) only,
/// never a password field, never anything under one. Guide's pointer keeps
/// the state it saw, and a follow-up step acts only when it differs.
pub fn reads_state(control_type: i32, is_password: bool, under_password: bool) -> bool {
    !is_password && !under_password && matches!(control_type, control::CHECK_BOX | control::RADIO_BUTTON)
}

/// TogglePattern.ToggleState (Off 0, On 1, Indeterminate 2) as the table's
/// value; None for anything else, so an unknown state is never shown as off.
pub fn toggle_value(state: i32) -> Option<String> {
    match state {
        0 => Some("off".into()),
        1 => Some("on".into()),
        2 => Some("mixed".into()),
        _ => None,
    }
}

/// SelectionItemPattern.IsSelected of a radio button as the table's value.
pub fn selected_value(selected: bool) -> String {
    if selected { "on" } else { "off" }.into()
}

/// Each top-level window of the target is read as its own root, and UI
/// Automation may list an owned window (a dialog) below its owner as well,
/// so its controls would be read twice. Take out the copy below another
/// root, and keep the root.
///
/// A copy is told by its window handle alone, never by text, frame or
/// process, and 0 (unknown) is never a copy. Roots are never taken out, and
/// a copy goes only when the root for its window read at least as many
/// nodes, so a root that was cut short never costs the fuller copy.
pub fn drop_nested_windows(roots: &mut [UiaElement]) {
    fn size(e: &UiaElement) -> usize {
        1 + e.children.iter().map(size).sum::<usize>()
    }
    fn prune(e: &mut UiaElement, own: isize, tops: &[(isize, usize)]) {
        e.children
            .retain(|c| c.window == 0 || c.window == own || !tops.iter().any(|(w, n)| *w == c.window && *n >= size(c)));
        for c in &mut e.children {
            prune(c, own, tops);
        }
    }
    // Sizes as read, before anything is taken out.
    let tops: Vec<(isize, usize)> = roots.iter().map(|r| (r.window, size(r))).collect();
    for r in roots.iter_mut() {
        let own = r.window;
        prune(r, own, &tops);
    }
}

/// The control patterns an element supports, asked at act time.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Patterns {
    pub invoke: bool,
    pub toggle: bool,
    pub selection_item: bool,
    pub expand_collapse: bool,
    pub value: bool,
    /// LegacyIAccessiblePattern: classic Win32 controls that offer none of
    /// the patterns above still have a default action (from public #75).
    pub default_action: bool,
}

/// The UIA properties the backend caches for each element.
#[derive(Debug, Clone, Default)]
pub struct UiaElement {
    /// Index of the live IUIAutomationElement in the backend's store.
    pub handle: usize,
    /// UIA_NativeWindowHandlePropertyId: the window this node is, 0 when it
    /// is not a window of its own or the handle is unknown.
    pub window: isize,
    pub patterns: Patterns,
    pub control_type: i32,
    pub name: String,
    pub automation_id: String,
    pub help_text: String,
    /// ValuePattern.Value; never read for password fields.
    pub value: Option<String>,
    pub is_enabled: bool,
    /// UIA_IsPasswordPropertyId.
    pub is_password: bool,
    /// UIA_WindowIsModalPropertyId (WindowPattern.IsModal).
    pub is_modal: bool,
    /// UIA_ClassNamePropertyId.
    pub class_name: String,
    /// UIA_IsDialogPropertyId.
    pub is_dialog: bool,
    /// Set by the backend on each top-level window it reads.
    pub top_level: bool,
    /// A top-level window with an owner window (GW_OWNER): a message box or
    /// dialog of another window.
    pub owned: bool,
    pub process_id: u32,
    /// BoundingRectangle mapped to frame pixels by the backend.
    pub rect: [i64; 4],
    /// Whether it takes several lines, asked at act time only
    /// ([`multiline`], [`page_multiline`]); None: not known.
    pub multiline: Option<bool>,
    pub children: Vec<UiaElement>,
}

/// How long one UI Automation call waits for the target app
/// (IUIAutomation2 TransactionTimeout; Windows' default is 20 s). A hung
/// app otherwise holds the session thread, and with it Esc twice and a
/// takeover, for that long. A call that runs out fails: the tree read gives
/// an empty table, the password scan holds the frame.
pub const TRANSACTION_TIMEOUT_MS: u32 = 5_000;
/// How long connecting to the app's UI Automation provider may take
/// (IUIAutomation2 ConnectionTimeout).
pub const CONNECTION_TIMEOUT_MS: u32 = 2_000;

/// Is the element a password field now? Asked on the live element just
/// before its value is read or written: the table's flag is from the last
/// read, and a field can turn into a password field after it (a sign-in page
/// that swaps its fields). A field the table saw as one stays one, and a
/// failed live read counts as one.
pub fn password_now(cached: bool, live: Option<bool>) -> bool {
    cached || live.unwrap_or(true)
}

/// Bounds of one read, so a huge app cannot stall the session: it ends once
/// MAX_NODES elements are kept, or MAX_SEEN were looked at (kept or not).
pub const MAX_NODES: usize = 3000;
pub const MAX_SEEN: usize = 60_000;
pub const MAX_DEPTH: usize = 40;

/// What one read has used of its bounds, over all of the target's windows.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Budget {
    pub kept: usize,
    pub seen: usize,
}

impl Budget {
    fn spent(&self) -> bool {
        self.kept >= MAX_NODES || self.seen >= MAX_SEEN
    }
}

/// One element of a window's cached subtree as the read walks it: the
/// backend's IUIAutomationElement.
pub trait Cached: Sized + Clone {
    /// UIA_IsOffscreenPropertyId: scrolled or collapsed out of view. None
    /// when it cannot be read.
    fn is_offscreen(&self) -> Option<bool>;
    /// UIA_IsPasswordPropertyId; unknown is a secret.
    fn is_password(&self) -> bool;
    /// BoundingRectangle as `[left, top, width, height]` in screen pixels.
    fn rect(&self) -> [i64; 4];
    fn children(&self) -> impl Iterator<Item = Self>;
    /// UIA_ControlTypePropertyId, 0 when unknown. Asked of every element
    /// by every read (a list's column headers, `under_header`).
    fn control_type(&self) -> i32;
    /// UIA_NamePropertyId, "" when unknown. Asked only by a read that notes
    /// what is out of view.
    fn name(&self) -> String;
    /// UIA_IsScrollPatternAvailablePropertyId: a list or page that scrolls.
    /// Asked only by a read that notes what is out of view.
    fn scrollable(&self) -> bool;
}

/// Where an element scrolled out of view is, from what shows of the list or
/// page around it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Above,
    Below,
    Left,
    Right,
}

impl Side {
    pub fn as_str(self) -> &'static str {
        match self {
            Side::Above => "above",
            Side::Below => "below",
            Side::Left => "left",
            Side::Right => "right",
        }
    }
}

/// The side of `view` the centre of `rect` lies beyond, and how far beyond
/// that edge; None when the centre is inside it. Above and below first: a
/// page scrolls up and down far more often than sideways.
pub fn side_of(rect: [i64; 4], view: [i64; 4]) -> Option<(Side, i64)> {
    let (cx, cy) = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2);
    if cy < view[1] {
        Some((Side::Above, view[1] - cy))
    } else if cy >= view[1] + view[3] {
        Some((Side::Below, cy - (view[1] + view[3]) + 1))
    } else if cx < view[0] {
        Some((Side::Left, view[0] - cx))
    } else if cx >= view[0] + view[2] {
        Some((Side::Right, cx - (view[0] + view[2]) + 1))
    } else {
        None
    }
}

/// Controls listed when scrolled out of view: rows, links, buttons and
/// fields, and the other controls a click acts on. A menu item is not one:
/// what is out of view in a menu is a closed menu, not a scrolled one.
pub fn listed_out_of_view(control_type: i32) -> bool {
    use control::*;
    matches!(
        control_type,
        BUTTON
            | SPLIT_BUTTON
            | EDIT
            | HYPERLINK
            | LIST_ITEM
            | TREE_ITEM
            | DATA_ITEM
            | CHECK_BOX
            | RADIO_BUTTON
            | TAB_ITEM
            | COMBO_BOX
    )
}

/// What opens and closes (a combo box's list, a menu, a split button's
/// drop-down): what is under it and out of view is closed, never scrolled
/// away, and no scroll brings it into view.
fn closes(control_type: i32) -> bool {
    use control::*;
    matches!(control_type, COMBO_BOX | MENU | MENU_ITEM | SPLIT_BUTTON)
}

/// The name an element out of view is listed by: its own, else for a row
/// with none (a web page's list item) the name of the first text in it.
pub fn label<E: Cached>(e: &E) -> String {
    let own = e.name();
    if !own.trim().is_empty() {
        return own;
    }
    if !matches!(e.control_type(), control::LIST_ITEM | control::TREE_ITEM | control::DATA_ITEM) {
        return own;
    }
    e.children()
        .take(4)
        .find(|c| c.control_type() == control::TEXT && !c.name().trim().is_empty())
        .map(|c| c.name())
        .unwrap_or(own)
}

/// What a read that notes it found scrolled out of view: at most `cap`,
/// nearest to the view first (then in tree order), so a long list costs no
/// more than its nearest rows.
pub struct OutOfViewFound<E> {
    cap: usize,
    order: usize,
    found: Vec<(i64, usize, Side, E)>,
}

impl<E> OutOfViewFound<E> {
    pub fn new(cap: usize) -> Self {
        OutOfViewFound {
            cap,
            order: 0,
            found: Vec::new(),
        }
    }

    fn offer(&mut self, distance: i64, side: Side, e: E) {
        let key = (distance, self.order);
        self.order += 1;
        if self.cap == 0 {
            return;
        }
        if self.found.len() >= self.cap {
            match self.found.last() {
                Some(last) if (last.0, last.1) <= key => return,
                _ => {
                    self.found.pop();
                }
            }
        }
        let at = self.found.partition_point(|f| (f.0, f.1) <= key);
        self.found.insert(at, (distance, key.1, side, e));
    }

    pub fn len(&self) -> usize {
        self.found.len()
    }

    pub fn is_empty(&self) -> bool {
        self.found.is_empty()
    }

    /// Nearest first.
    pub fn into_found(self) -> Vec<(Side, E)> {
        self.found.into_iter().map(|(_, _, side, e)| (side, e)).collect()
    }
}

/// Is an element its provider calls offscreen in view all the same, going by
/// its box? It is when the box is more than a line and centred in `view`:
/// what shows of the elements in view above it (None: nothing bounds it).
fn shown(rect: [i64; 4], view: Option<[i64; 4]>) -> bool {
    let (cx, cy) = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2);
    rect[2] > 1 && rect[3] > 1 && view.is_none_or(|v| cx >= v[0] && cy >= v[1] && cx < v[0] + v[2] && cy < v[1] + v[3])
}

/// `view` for what is under an element in view: the part of it the element's
/// box covers. A box with no area bounds nothing, and a box apart from
/// `view` (a menu opened beside its item) is in view by itself.
fn narrow(view: Option<[i64; 4]>, rect: [i64; 4]) -> Option<[i64; 4]> {
    if rect[2] <= 0 || rect[3] <= 0 {
        return view;
    }
    let Some(v) = view else { return Some(rect) };
    let (left, top) = (v[0].max(rect[0]), v[1].max(rect[1]));
    let (right, bottom) = (
        (v[0] + v[2]).min(rect[0] + rect[2]),
        (v[1] + v[3]).min(rect[1] + rect[3]),
    );
    Some(if right > left && bottom > top {
        [left, top, right - left, bottom - top]
    } else {
        rect
    })
}

/// A window's cached subtree to the pure structs. `read` reads one element
/// (told whether it is under a password field: then no value or state is
/// read); its children are set here. The root is read with `view` None.
///
/// An element scrolled or collapsed out of view is not kept: it would be
/// listed where it is not shown, and a long list scrolled to its end would
/// use up the read before its visible rows. It is out of view when UI
/// Automation calls it offscreen and its box bears that out (`shown`). A
/// provider also calls an element offscreen that has no size of its own and
/// is given the box of what holds it (Chromium: the hidden checkbox of a
/// drawn switch): that one is read as before.
///
/// An element out of view is looked at all the same, and kept when something
/// under it is in view (a page section scrolled away that holds a pinned
/// bar). A window's root is always kept, and an element that cannot say
/// whether it is offscreen is read as before.
pub fn read_subtree<E: Cached>(
    e: &E,
    under_password: bool,
    depth: usize,
    view: Option<[i64; 4]>,
    budget: &mut Budget,
    read: &mut dyn FnMut(&E, bool) -> UiaElement,
) -> Option<UiaElement> {
    let at = At {
        under_password,
        depth,
        view,
        scrolls: false,
        closed: false,
        covered: false,
    };
    walk(e, at, budget, read, &mut None)
}

/// [`read_subtree`] of a window's root that also notes, in `found`, the
/// controls scrolled out of view that a scroll can bring back
/// ([`listed_out_of_view`], with a name, never a password field or anything
/// under one): those under a list or page that scrolls and is in view, and
/// not under anything that closes ([`closes`]: a closed combo box's options
/// are out of view too). They are not kept in the tree, and they cost the
/// read nothing of its bounds: the walk looks at them already.
pub fn read_subtree_noting<E: Cached>(
    e: &E,
    budget: &mut Budget,
    read: &mut dyn FnMut(&E, bool) -> UiaElement,
    found: &mut OutOfViewFound<E>,
) -> Option<UiaElement> {
    let at = At {
        under_password: false,
        depth: 0,
        view: None,
        scrolls: false,
        closed: false,
        covered: false,
    };
    walk(e, at, budget, read, &mut Some(found))
}

/// Where the walk is: under a password field, how deep, what shows of the
/// elements in view above (`shown`), whether it is a row under its list's
/// column headers or inside one (`covered`), and for a read that notes what
/// is out of view, whether a list or page in view above scrolls and whether
/// something above closes.
#[derive(Clone, Copy)]
struct At {
    under_password: bool,
    depth: usize,
    view: Option<[i64; 4]>,
    scrolls: bool,
    closed: bool,
    covered: bool,
}

/// Children of a list looked at for its column headers, at most.
const HEADER_SCAN: usize = 512;

/// The boxes of a list's column headers (its Header children). File
/// Explorer keeps a row it has scrolled away (the one with the focus) in the
/// tree, calls it on screen and places it under the headers: a click on it
/// lands on a header's "Filter dropdown". Empty for anything that is not a
/// list, a data grid or a table.
fn header_rects<E: Cached>(e: &E, control_type: i32) -> Vec<[i64; 4]> {
    if !item_list_type(control_type) {
        return Vec::new();
    }
    e.children()
        .take(HEADER_SCAN)
        .filter(|c| c.control_type() == control::HEADER)
        .map(|c| c.rect())
        .filter(|r| r[2] > 1 && r[3] > 1)
        .collect()
}

/// Whether the centre line of a row lies under one of its list's column
/// headers: then the header is what a click on the row would reach.
pub fn under_header(rect: [i64; 4], headers: &[[i64; 4]]) -> bool {
    let cy = rect[1] + rect[3] / 2;
    rect[2] > 1
        && rect[3] > 1
        && headers
            .iter()
            .any(|h| cy >= h[1] && cy < h[1] + h[3] && rect[0] < h[0] + h[2] && h[0] < rect[0] + rect[2])
}

fn walk<E: Cached>(
    e: &E,
    at: At,
    budget: &mut Budget,
    read: &mut dyn FnMut(&E, bool) -> UiaElement,
    found: &mut Option<&mut OutOfViewFound<E>>,
) -> Option<UiaElement> {
    budget.seen += 1;
    let rect = e.rect();
    let in_view = !at.covered && (at.depth == 0 || e.is_offscreen() != Some(true) || shown(rect, at.view));
    // Only a read that notes what is out of view asks more of an element.
    let (mut scrolls, mut closed) = (at.scrolls, at.closed);
    // A cached read, asked of every element: a list's column headers.
    let control_type = e.control_type();
    if found.is_some() {
        scrolls |= in_view && (control_type == control::DOCUMENT || e.scrollable());
        closed |= closes(control_type);
    }
    // A visible descendant needs its ancestors too. Reserve this slot
    // before walking the children and return it if the branch is dropped.
    budget.kept += 1;
    let mut children = Vec::new();
    if at.depth < MAX_DEPTH && !budget.spent() {
        let under = at.under_password || e.is_password();
        let next = At {
            under_password: under,
            depth: at.depth + 1,
            view: if in_view { narrow(at.view, rect) } else { at.view },
            scrolls,
            closed,
            covered: at.covered,
        };
        let headers = header_rects(e, control_type);
        for c in e.children() {
            if budget.spent() {
                break;
            }
            let mut at_child = next;
            if !headers.is_empty()
                && matches!(c.control_type(), control::LIST_ITEM | control::DATA_ITEM)
                && under_header(c.rect(), &headers)
            {
                at_child.covered = true;
            }
            children.extend(walk(&c, at_child, budget, read, found));
        }
    }
    if !in_view && children.is_empty() {
        budget.kept -= 1;
        if let Some(f) = found.as_deref_mut()
            && at.scrolls
            && !at.closed
            && !at.under_password
            && listed_out_of_view(control_type)
            && rect[2] > 1
            && rect[3] > 1
            && let Some(view) = at.view
            && let Some((side, distance)) = side_of(rect, view)
            && !e.is_password()
            && !label(e).trim().is_empty()
        {
            f.offer(distance, side, e.clone());
        }
        return None;
    }
    let mut out = read(e, at.under_password);
    out.children = children;
    Some(out)
}

/// How many elements above one being revealed are asked for a scroll
/// pattern.
pub const REVEAL_DEPTH: usize = 16;

/// Lists of one app looked in for an item by name (`find_item`), at most.
pub const MAX_ITEM_LISTS: usize = 8;

/// Whether a container of this control type is looked in for an item by
/// name: a list (50008), a data grid (50028) or a table (50036). Never a
/// tree: asking File Explorer's navigation tree for an item it does not hold
/// makes it open its nodes (Network among them), and on the test machine
/// Explorer then stopped answering for over five seconds.
pub fn item_list_type(control_type: i32) -> bool {
    matches!(control_type, 50008 | 50028 | 50036)
}

/// A list that makes its items only when they are scrolled to (a
/// virtualized list: UI Automation's ItemContainerPattern), so what is
/// scrolled away is not in the tree to read.
pub trait ItemList {
    type Item: Clone;
    /// The item after `after`, or the first for None, named or not
    /// (FindItemByProperty with no property). None at the end, or when the
    /// list cannot say.
    fn next_item(&self, after: Option<&Self::Item>) -> Option<Self::Item>;
    /// Its name as the list shows it once scrolled to; None for an
    /// unnamed item, a password field or another process's, which are
    /// never named to the brain.
    fn item_name(&self, item: &Self::Item) -> Option<String>;
}

/// The items of an app's lists, walked one list after the other a step at
/// a time, so the session can ask the user monitor between steps and stop
/// the walk at its caps.
pub struct ItemWalk<L: ItemList> {
    lists: Vec<L>,
    list: usize,
    after: Option<L::Item>,
}

impl<L: ItemList> ItemWalk<L> {
    pub fn new(lists: Vec<L>) -> Self {
        ItemWalk {
            lists,
            list: 0,
            after: None,
        }
    }

    /// The names of the next `max` items at most, in list order, the
    /// unnamed ones left out; None once every item was walked.
    pub fn step(&mut self, max: usize) -> Option<Vec<String>> {
        if self.list >= self.lists.len() {
            return None;
        }
        let (mut names, mut walked) = (Vec::new(), 0);
        while walked < max && self.list < self.lists.len() {
            let list = &self.lists[self.list];
            match list.next_item(self.after.as_ref()) {
                Some(item) => {
                    walked += 1;
                    names.extend(list.item_name(&item).filter(|n| !n.trim().is_empty()));
                    self.after = Some(item);
                }
                None => {
                    self.list += 1;
                    self.after = None;
                }
            }
        }
        Some(names)
    }
}

/// Whether an element being revealed shows now: UI Automation no longer
/// calls it offscreen, it has a size, and its centre is on the frame.
pub fn revealed(offscreen: bool, rect: [i64; 4], frame: [u32; 2]) -> bool {
    let (cx, cy) = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2);
    !offscreen && rect[2] > 1 && rect[3] > 1 && cx >= 0 && cy >= 0 && cx < frame[0] as i64 && cy < frame[1] as i64
}

/// One scroll step on an ancestor container when revealing an element.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RevealStep {
    PageDown,
    PageUp,
    PageRight,
    PageLeft,
    /// One line up so a row sitting under its list's sticky column headers
    /// moves down into the visible area below them.
    LineUp,
}

/// Which way to scroll `container` so an element at `at` comes into view.
/// When `covered` (a row placed under its list's column headers by
/// ScrollIntoView when scrolling up, as File Explorer does), `at` is inside
/// `container` so `side_of` is None: scrolling up one line pushes the row
/// below the headers.
pub fn reveal_step(
    at: [i64; 4],
    container: [i64; 4],
    covered: bool,
    vertical: bool,
    horizontal: bool,
) -> Option<RevealStep> {
    if covered {
        return vertical.then_some(RevealStep::LineUp);
    }
    match side_of(at, container)?.0 {
        Side::Below if vertical => Some(RevealStep::PageDown),
        Side::Above if vertical => Some(RevealStep::PageUp),
        Side::Right if horizontal => Some(RevealStep::PageRight),
        Side::Left if horizontal => Some(RevealStep::PageLeft),
        _ => None,
    }
}

fn non_empty(s: &str) -> Option<String> {
    (!s.trim().is_empty()).then(|| s.to_string())
}

/// `start_time` answers the start time of a pid (GetProcessTimes), so each
/// node carries the app instance it belongs to and the core can drop nodes
/// of any other process.
pub fn to_ax(e: &UiaElement, start_time: &dyn Fn(u32) -> Option<u64>) -> AxNode {
    AxNode {
        role: role(e.control_type).to_string(),
        title: non_empty(&e.name),
        label: non_empty(&e.help_text),
        placeholder: None,
        id: non_empty(&e.automation_id),
        value: if e.is_password { None } else { e.value.clone() },
        enabled: e.is_enabled,
        secure: e.is_password,
        owner: start_time(e.process_id).map(|start_time| TargetBinding {
            pid: e.process_id,
            start_time,
        }),
        rect: e.rect,
        layer: layer(e).map(str::to_string),
        dialog: !e.is_password && is_dialog(e),
        children: if e.is_password {
            Vec::new()
        } else {
            e.children.iter().map(|c| to_ax(c, start_time)).collect()
        },
    }
}

/// A BoundingRectangle (`[left, top, width, height]` in screen pixels) to
/// pixels of the frame that shows `region` (global points; on Windows the
/// client is per-monitor DPI aware, so points are physical pixels) at `frame`.
pub fn frame_rect(screen: [f64; 4], region: [f64; 4], frame: [u32; 2]) -> [i64; 4] {
    let sx = frame[0] as f64 / region[2];
    let sy = frame[1] as f64 / region[3];
    [
        ((screen[0] - region[0]) * sx).round() as i64,
        ((screen[1] - region[1]) * sy).round() as i64,
        (screen[2] * sx).round() as i64,
        (screen[3] * sy).round() as i64,
    ]
}

/// The live element the session picked from the table: walked with the same
/// rules as the table (other processes and password subtrees skipped), same
/// role and names, rect within a pixel. None when it is gone, and None when
/// more than one control matches: twins cannot be told apart, so neither is
/// acted on.
pub fn locate<'a>(
    roots: &'a [UiaElement],
    el: &AxElement,
    start_time: &dyn Fn(u32) -> Option<u64>,
    target: TargetBinding,
) -> Option<&'a UiaElement> {
    /// Keeps the first match in `first` and returns the second, if any.
    fn walk<'a>(
        e: &'a UiaElement,
        el: &AxElement,
        start_time: &dyn Fn(u32) -> Option<u64>,
        target: TargetBinding,
        first: &mut Option<&'a UiaElement>,
    ) -> Option<&'a UiaElement> {
        if e.is_password || start_time(e.process_id) != Some(target.start_time) || e.process_id != target.pid {
            return None;
        }
        let n = to_ax(
            &UiaElement {
                children: Vec::new(),
                ..e.clone()
            },
            start_time,
        );
        let close = |a: i64, b: i64| (a - b).abs() <= 1;
        if n.role == el.role
            && (n.title.as_ref(), n.label.as_ref(), n.id.as_ref())
                == (el.title.as_ref(), el.label.as_ref(), el.id.as_ref())
            && close(n.rect[0], el.x)
            && close(n.rect[1], el.y)
            && close(n.rect[2], el.w)
            && close(n.rect[3], el.h)
        {
            if first.is_some() {
                return Some(e);
            }
            *first = Some(e);
        }
        e.children.iter().find_map(|c| walk(c, el, start_time, target, first))
    }
    let mut first = None;
    let twin = roots.iter().find_map(|r| walk(r, el, start_time, target, &mut first));
    if twin.is_some() { None } else { first }
}

/// What the backend does through UI Automation for one action.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum UiaAct {
    Invoke,
    Toggle,
    Select,
    Expand,
    /// LegacyIAccessiblePattern.DoDefaultAction: the last press fallback.
    DefaultAction,
    Focus,
    /// ValuePattern.SetValue with the whole new value.
    SetValue(String),
    /// Choose the option of a list box that reads so ([`pick_option`]).
    Choose(String),
}

impl UiaAct {
    /// `observed.via` for the result.
    pub fn via(&self) -> &'static str {
        match self {
            UiaAct::Invoke | UiaAct::Toggle | UiaAct::Select | UiaAct::Expand | UiaAct::DefaultAction => "ax-press",
            UiaAct::Focus => "ax-focus",
            UiaAct::SetValue(_) | UiaAct::Choose(_) => "ax-value",
        }
    }
}

/// In Background mode, is text typed into this element as WM_CHAR messages
/// sent to its own window instead of ValuePattern.SetValue? Only for the
/// classic edit classes (Edit, RichEdit*: Windows 11 Notepad's text area is
/// RichEditD2DPT), which take WM_CHAR and EM_SETSEL. SetValue on them brings
/// the app to the front; messages to the control leave the
/// foreground alone. Measured on Windows 11 26200: posted characters reached
/// Notepad with the foreground unchanged; SetValue made Notepad the
/// foreground window.
pub fn types_by_message(window_class: &str) -> bool {
    crate::winlist::is_text_control_class(window_class)
}

/// A classic Win32 combo box (Windows Forms' wrapper of it included) that
/// keeps its options as text: it tells and takes them as messages to its own
/// window, which opens no list and leaves the foreground alone.
pub fn chooses_by_message(window_class: &str, style: u32) -> bool {
    const CBS_OWNERDRAW: u32 = 0x0030; // fixed or variable
    const CBS_HASSTRINGS: u32 = 0x0200;
    let c = window_class.to_ascii_lowercase();
    (c == "combobox" || c.starts_with("windowsforms10.combobox."))
        && (style & CBS_OWNERDRAW == 0 || style & CBS_HASSTRINGS != 0)
}

/// Typed into something that takes no text. The brain lets the task go on
/// after it (RECOVERY_HINTS), so nothing may have been typed or chosen.
pub const TAKES_NO_TEXT: &str = "takes_no_text: element takes no text";
/// A list box took the choice and then showed another option.
pub const OPTION_NOT_KEPT: &str = "option_not_kept: the list shows another option again";
/// A list whose options show only once it is open. Nothing proves that
/// opening it leaves the foreground alone, so Background mode does not.
pub const LIST_STAYS_SHUT: &str = "background_focus: this list shows its options only when it opens, which could steal \
     the foreground in Background mode, so type #N cannot choose from it; click it and then the option by their position";
/// A list box brought its app to the front in Background mode. The brain does
/// not know the code, so the task stops.
pub const FOREGROUND_TAKEN: &str = "foreground_taken: the list box brought its app to the front";
/// How much of a list a `no_option` error names.
const OPTIONS_NAMED: usize = 20;
const OPTION_CHARS: usize = 60;

/// An option as a `no_option` error writes it, without the mark of a cut one,
/// and whether it is cut. An option is an app's or a page's words, so without
/// quotes and control characters.
fn option_said(name: &str) -> (String, bool) {
    let clean: String = name
        .chars()
        .filter(|c| *c != '"' && (c.is_whitespace() || !c.is_control()))
        .collect();
    let clean = one_line(&clean);
    let said: String = clean.chars().take(OPTION_CHARS).collect();
    (said.trim_end().to_string(), clean.chars().count() > OPTION_CHARS)
}

/// Which of a list's `options` reads as `want`, spaces aside: as written, or
/// else in other capitals, or else as the error below writes it, each only
/// when that is a single one. Never by a part of it that no error named. The
/// error names options, those that hold `want` first, and marks a cut one.
pub fn pick_option(options: &[String], want: &str) -> Result<usize, String> {
    let names: Vec<String> = options.iter().map(|o| one_line(o)).collect();
    let (want, lower) = (one_line(want), one_line(want).to_lowercase());
    let whole = want.strip_suffix('…').or(want.strip_suffix("...")).unwrap_or(&want);
    let (whole, clean) = (whole.trim_end().to_lowercase(), want.replace('"', "").to_lowercase());
    let ways: [&dyn Fn(&str) -> bool; 3] = [&|n| n == want, &|n| n.to_lowercase() == lower, &|n| {
        let (said, cut) = option_said(n);
        !said.is_empty() && said.to_lowercase() == if cut { &whole } else { &clean }.as_str()
    }];
    for fits in ways {
        let mut hits = (0..names.len()).filter(|i| fits(&names[*i]));
        match (hits.next(), hits.next()) {
            (Some(i), None) => return Ok(i),
            (Some(_), Some(_)) => break,
            _ => {}
        }
    }
    let (near, others): (Vec<&String>, Vec<&String>) = names
        .iter()
        .filter(|n| !n.is_empty())
        .partition(|n| n.to_lowercase().contains(&lower));
    let said: Vec<String> = near
        .iter()
        .chain(&others)
        .take(OPTIONS_NAMED)
        .map(|n| match option_said(n) {
            (said, true) => format!("\"{said}…\""),
            (said, false) => format!("\"{said}\""),
        })
        .collect();
    Err(match near.len() + others.len() - said.len() {
        _ if said.is_empty() => "no_option: the list has nothing to choose".into(),
        0 => format!("no_option: the list has {}", said.join(", ")),
        more => format!("no_option: the list has {} and {more} more", said.join(", ")),
    })
}

/// Whether a list box that holds `now` took the text `want`: as an option
/// would be picked by it. Another value than before is no proof: the app may
/// have put one of its own there.
pub fn shows(now: &str, want: &str) -> bool {
    pick_option(&[now.to_string()], want).is_ok()
}

/// The refusal of a list box that was opened to look for the option, which may
/// have moved the focus: not one that says that nothing happened.
pub fn after_opening(refusal: String) -> String {
    match refusal.strip_prefix("no_option: ") {
        Some(why) => format!("list_opened: the list was opened to look and closed again; {why}"),
        None => refusal,
    }
}

/// The refusal of a list box that was written to before and did not show it.
/// The text may still land, so none that says that nothing happened.
pub fn after_writing(refusal: String) -> String {
    for code in ["no_option: ", "list_opened: ", "background_focus: "] {
        if let Some(why) = refusal.strip_prefix(code) {
            return format!("option_not_kept: the text was written, but the box does not show it; {why}");
        }
    }
    refusal
}

/// Does typed text take the place of `current`, what the element holds? Only
/// where it is known to be one line: a box that says so, a list box with a
/// text part, or a number. Anywhere else it is added, so a text that may be
/// long is never lost.
pub fn replaces(e: &UiaElement, current: &str) -> bool {
    let one = e
        .multiline
        .map_or(matches!(role(e.control_type), "combobox" | "slider"), |many| !many);
    one && !current.contains(['\n', '\r'])
}

/// Pick the pattern for an action, without the pointer. `current` is the
/// field's ValuePattern.Value read just before (never for a password field);
/// typed text takes its place or is added to it ([`replaces`]).
/// `background` is the session mode: in
/// Background mode the client must not steal foreground focus (#747), so
/// actions whose whole point is focusing are refused with a recoverable
/// `background_focus` error the planner can work around (invoke by
/// coordinate, or switch modes). Invoke/SetValue still run: refusing
/// them would break background element work entirely, and whether the
/// target window incidentally activates is the app's doing, reported
/// honestly in the issue thread for the maintainer's call.
pub fn plan_act(e: &UiaElement, action: &AxAction, current: Option<&str>, background: bool) -> Result<UiaAct, String> {
    if e.is_password {
        return Err("bad_command: secure text fields are never read or typed by element".into());
    }
    if background {
        let wants_focus = match action {
            AxAction::Focus => true,
            // Press on a field plans to Focus (below): same refusal.
            AxAction::Press => matches!(role(e.control_type), "field" | "combobox" | "document"),
            AxAction::Insert(_) => false,
        };
        if wants_focus {
            return Err(if role(e.control_type) == "combobox" {
                BACKGROUND_FOCUS_LIST
            } else {
                BACKGROUND_FOCUS
            }
            .into());
        }
    }
    let p = e.patterns;
    let field = matches!(role(e.control_type), "field" | "combobox" | "document");
    Ok(match action {
        AxAction::Focus => UiaAct::Focus,
        AxAction::Press if p.invoke => UiaAct::Invoke,
        AxAction::Press if p.toggle => UiaAct::Toggle,
        AxAction::Press if p.selection_item => UiaAct::Select,
        AxAction::Press if p.expand_collapse => UiaAct::Expand,
        // "press #N" on a text field focuses it (the planner prompt says so).
        AxAction::Press if field => UiaAct::Focus,
        // Only when no modern pattern is there: one action, chosen here, never a try-and-fall-through.
        AxAction::Press if p.default_action => UiaAct::DefaultAction,
        AxAction::Press => return Err("bad_command: element has no press action".into()),
        AxAction::Insert(text) if p.value => {
            let current = current.ok_or("bad_command: could not read the current field value")?;
            UiaAct::SetValue(if replaces(e, current) {
                text.clone()
            } else {
                format!("{current}{text}")
            })
        }
        AxAction::Insert(text) if role(e.control_type) == "combobox" => UiaAct::Choose(text.clone()),
        AxAction::Insert(_) => return Err(TAKES_NO_TEXT.into()),
    })
}

/// UIA_IsDialogPropertyId (Windows 10 1809 and later).
pub const IS_DIALOG: i32 = 30174;
/// UIA_IsTextPatternAvailablePropertyId.
pub const IS_TEXT_PATTERN_AVAILABLE: i32 = 30040;
/// The window class of a classic Win32 dialog box (MessageBox, DialogBox).
pub const DIALOG_CLASS: &str = "#32770";
/// Limits of a focus report, as on macOS (ElementContext.swift).
pub const NAME_LIMIT: usize = 120;
pub const DIALOG_LIMIT: usize = 200;
pub const DIALOG_NODES: usize = 80;
/// How far up from the focused element the backend walks.
pub const FOCUS_DEPTH: usize = 12;

/// The focused element, or one element above it, as the backend read it
/// live. Never a value.
#[derive(Debug, Clone, Default)]
pub struct FocusNode {
    pub control_type: i32,
    pub name: String,
    pub help_text: String,
    pub class_name: String,
    pub is_password: bool,
    /// UIA_IsDialogPropertyId.
    pub is_dialog: bool,
    /// UIA_IsTextPatternAvailablePropertyId: the element holds text a
    /// caret moves through, whatever its control type says.
    pub has_text_pattern: bool,
    /// UIA_AutomationIdPropertyId (read for the focused element only).
    pub automation_id: String,
    /// [`multiline`], for the focused element only.
    pub multiline: Option<bool>,
}

/// The classic edit controls whose ES_MULTILINE style says whether they
/// take several lines: Win32's Edit and RichEdit, and Windows Forms' wrappers
/// of them. Any case.
pub fn is_edit_class(class: &str) -> bool {
    let c = class.to_ascii_lowercase();
    c == "edit"
        || c.starts_with("richedit")
        || c.starts_with("windowsforms10.edit.")
        || c.starts_with("windowsforms10.richedit")
}

/// ES_MULTILINE, the same bit for Edit and RichEdit controls.
pub const ES_MULTILINE: u32 = 0x0004;

/// Whether the focused element is a multi-line text area, when UI
/// Automation tells cheaply: a Document control is one; an Edit control
/// that is a classic edit window (`window_class`, with its window `style`)
/// is one when it has ES_MULTILINE. Anything else (a WinUI, WPF or web text
/// box, which UI Automation does not tell): None.
pub fn multiline(control_type: i32, window_class: Option<&str>, style: Option<u32>) -> Option<bool> {
    match (control_type, window_class, style) {
        (control::DOCUMENT, _, _) => Some(true),
        (control::EDIT, Some(class), Some(style)) if is_edit_class(class) => Some(style & ES_MULTILINE != 0),
        _ => None,
    }
}

/// The same from UIA's AriaProperties ("readonly=false;multiline=true"),
/// where Edge and Chrome say it of a page's text fields. A list box of a page
/// (`web`) that does not say may be a text area or formatted text, so it is
/// taken for one.
pub fn page_multiline(control_type: i32, properties: &str, web: bool) -> Option<bool> {
    let said = properties
        .split(';')
        .find_map(|p| p.trim().strip_prefix("multiline="))
        .and_then(|v| v.parse().ok());
    said.or((web && control_type == control::COMBO_BOX).then_some(true))
}

/// The dialog around the focused element: the nearest window above it that
/// says it is a dialog or is a classic dialog box. `ancestors` is nearest
/// first. A titled pane or group is not one (a settings page titled
/// "Notifications for sent mail" must not make every switch in it ask).
pub fn dialog_around(ancestors: &[FocusNode]) -> Option<usize> {
    ancestors
        .iter()
        .position(|a| a.control_type == control::WINDOW && (a.is_dialog || a.class_name == DIALOG_CLASS))
}

fn one_line(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// A dialog's title and the text in it, each once, as one line of at most
/// DIALOG_LIMIT characters: "Delete report 12? This cannot be undone."
pub fn dialog_text(title: &str, texts: &[String]) -> String {
    let mut parts: Vec<String> = Vec::new();
    for t in std::iter::once(title).chain(texts.iter().map(String::as_str)) {
        let t = one_line(t);
        if !t.is_empty() && !parts.contains(&t) {
            parts.push(t);
        }
    }
    parts.join(" ").chars().take(DIALOG_LIMIT).collect()
}

/// Whether a focused element (or one above it) is the bound target's, by the
/// process UI Automation says it is in: anything else, or a process that
/// cannot be read, is never reported. The caller has checked the target's
/// start time, so a reused pid is not the target.
pub fn is_targets(target_pid: u32, pid: Option<u32>) -> bool {
    pid == Some(target_pid)
}

/// Whether the walk up from the focused element reads one more element:
/// at most FOCUS_DEPTH, and never past the first one of another process.
pub fn walks_up(kept: usize, targets: bool) -> bool {
    targets && kept < FOCUS_DEPTH
}

/// `client.state` `ax_focus` for the focused element: what Space or Return
/// would press, for the brain's safety gate. The same rules as the macOS
/// client (AXSearch.focus):
/// - role: the table's role, "securefield" for a password field, and
///   "document" for a focused Text control with a TextPattern. A Text
///   control is a label in the table, but one that takes the keyboard
///   focus and has a TextPattern is a text area: Windows Terminal's
///   is one, and Return in it runs a command. macOS reports a
///   terminal as a text area, which the gate asks about;
/// - title: its name, else its help text, else the name of the nearest named
///   element above it that is not a window;
/// - context: the title and text of the dialog around it (`dialog_around`,
///   whose texts the backend read into `dialog_texts`), else "".
pub fn focus_report(focused: &FocusNode, ancestors: &[FocusNode], dialog_texts: &[String]) -> Focus {
    let title = [&focused.name, &focused.help_text]
        .into_iter()
        .chain(
            ancestors
                .iter()
                .filter(|a| a.control_type != control::WINDOW)
                .map(|a| &a.name),
        )
        .find(|n| !n.trim().is_empty())
        .map(|n| n.chars().take(NAME_LIMIT).collect::<String>())
        .unwrap_or_default();
    Focus {
        role: if focused.is_password {
            "securefield".into()
        } else if focused.control_type == control::TEXT && focused.has_text_pattern {
            "document".into()
        } else {
            role(focused.control_type).into()
        },
        title,
        context: dialog_around(ancestors)
            .map(|i| dialog_text(&ancestors[i].name, dialog_texts))
            .unwrap_or_default(),
        // A password field: its role and label only.
        id: if focused.is_password {
            String::new()
        } else {
            focused.automation_id.trim().to_string()
        },
        multiline: focused.multiline.filter(|_| !focused.is_password),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use freefall_client_core::privacy::{MAX_OUT_OF_VIEW, element_table};

    fn node(control_type: i32, name: &str) -> FocusNode {
        FocusNode {
            control_type,
            name: name.into(),
            ..Default::default()
        }
    }

    /// Review_2 (onlymaz 040793632): a field that became a password field
    /// after the table was read is refused, and so is one whose live state
    /// cannot be read.
    #[test]
    fn a_field_that_is_a_password_field_now_is_never_read_or_written() {
        assert!(!password_now(false, Some(false)));
        assert!(password_now(false, Some(true)), "turned into a password field");
        assert!(password_now(false, None), "unknown: treated as secret");
        assert!(password_now(true, Some(false)), "the table's flag stands");
        let field = UiaElement {
            control_type: control::EDIT,
            is_password: password_now(false, Some(true)),
            patterns: Patterns {
                value: true,
                ..Default::default()
            },
            ..Default::default()
        };
        assert!(plan_act(&field, &AxAction::Insert("x".into()), Some(""), false).is_err());
    }

    /// Review_7 (d50bdaa3) and upstream pull request 1782: a hung app holds a
    /// UI Automation call for seconds, not Windows' default 20 s.
    #[test]
    fn ui_automation_calls_wait_seconds_not_twenty() {
        for ms in [TRANSACTION_TIMEOUT_MS, CONNECTION_TIMEOUT_MS] {
            assert!((1_000..=5_000).contains(&ms), "{ms} ms");
        }
    }

    #[test]
    fn focus_report_names_the_element_and_the_dialog_around_it() {
        let dialog = FocusNode {
            is_dialog: true,
            ..node(control::WINDOW, "Notepad")
        };
        let above = [node(0, ""), dialog, node(control::WINDOW, "notes.txt - Notepad")];
        let texts = ["Do you want to save\n changes?".to_string(), "Notepad".to_string()];
        let f = focus_report(&node(control::BUTTON, "Don't save"), &above, &texts);
        assert_eq!(
            (f.role.as_str(), f.title.as_str(), f.context.as_str()),
            ("button", "Don't save", "Notepad Do you want to save changes?")
        );
    }

    #[test]
    fn focus_report_without_a_dialog_has_no_context() {
        // The app's own window and a titled pane are not dialogs.
        let above = [
            node(0, "Notifications for sent mail"),
            node(control::WINDOW, "Settings"),
        ];
        let f = focus_report(&node(control::CHECK_BOX, "Play a sound"), &above, &[]);
        assert_eq!((f.title.as_str(), f.context.as_str()), ("Play a sound", ""));
        assert_eq!(dialog_around(&above), None);
    }

    #[test]
    fn a_classic_dialog_box_is_a_dialog_by_its_class() {
        let boxed = FocusNode {
            class_name: DIALOG_CLASS.into(),
            ..node(control::WINDOW, "Confirm delete")
        };
        let f = focus_report(&node(control::BUTTON, "Yes"), &[boxed], &["Delete 3 files?".into()]);
        assert_eq!(f.context, "Confirm delete Delete 3 files?");
    }

    #[test]
    fn an_unnamed_focus_takes_help_text_then_the_nearest_named_parent_never_a_window() {
        let help = FocusNode {
            help_text: "Search the web".into(),
            ..node(control::EDIT, " ")
        };
        assert_eq!(focus_report(&help, &[], &[]).title, "Search the web");
        let above = [node(0, ""), node(0, "Address bar"), node(control::WINDOW, "Browser")];
        assert_eq!(focus_report(&node(control::EDIT, ""), &above, &[]).title, "Address bar");
        let window_only = [node(control::WINDOW, "Browser")];
        assert_eq!(focus_report(&node(control::EDIT, ""), &window_only, &[]).title, "");
    }

    #[test]
    fn focus_is_read_only_inside_the_bound_target() {
        assert!(is_targets(10, Some(10)));
        // Another app, the desktop, or a process UI Automation cannot name.
        assert!(!is_targets(10, Some(11)));
        assert!(!is_targets(10, Some(0)));
        assert!(!is_targets(10, None));
        // The walk up stops at another process and at FOCUS_DEPTH.
        assert!(walks_up(0, true) && walks_up(FOCUS_DEPTH - 1, true));
        assert!(!walks_up(0, false) && !walks_up(FOCUS_DEPTH, true));
    }

    #[test]
    fn a_secure_field_reports_its_label_never_a_value() {
        // FocusNode has no value at all: what a field holds is never read for
        // the report. A password field is named by its label and role only,
        // and its help text is the only other name it can take.
        let secret = FocusNode {
            is_password: true,
            help_text: "8 or more characters".into(),
            ..node(control::EDIT, "")
        };
        let f = focus_report(&secret, &[node(0, "Sign in")], &[]);
        assert_eq!(
            (f.role.as_str(), f.title.as_str(), f.context.as_str()),
            ("securefield", "8 or more characters", "")
        );
    }

    #[test]
    fn a_password_field_is_reported_as_secure_and_long_text_is_cut() {
        let secret = FocusNode {
            is_password: true,
            ..node(control::EDIT, "Password")
        };
        assert_eq!(focus_report(&secret, &[], &[]).role, "securefield");
        let long = "x".repeat(500);
        assert_eq!(
            focus_report(&node(control::BUTTON, &long), &[], &[]).title.len(),
            NAME_LIMIT
        );
        assert_eq!(dialog_text(&long, &[]).len(), DIALOG_LIMIT);
    }

    #[test]
    fn a_focused_text_control_with_a_text_pattern_is_a_document() {
        // Windows Terminal's text area: control type Text, TextPattern.
        let terminal = FocusNode {
            has_text_pattern: true,
            ..node(control::TEXT, "PowerShell")
        };
        assert_eq!(focus_report(&terminal, &[], &[]).role, "document");
        // A plain label that somehow has the focus stays a label, and the
        // pattern changes no other control's role.
        assert_eq!(focus_report(&node(control::TEXT, "Ready"), &[], &[]).role, "text");
        let button = FocusNode {
            has_text_pattern: true,
            ..node(control::BUTTON, "Send")
        };
        assert_eq!(focus_report(&button, &[], &[]).role, "button");
        // A password field is secret whatever else it is.
        let secret = FocusNode {
            has_text_pattern: true,
            is_password: true,
            ..node(control::TEXT, "PIN")
        };
        assert_eq!(focus_report(&secret, &[], &[]).role, "securefield");
    }

    #[test]
    fn the_report_names_the_automation_id_and_a_multi_line_area_never_for_a_password_field() {
        let search = FocusNode {
            automation_id: " SearchTextBox ".into(),
            multiline: Some(false),
            ..node(control::EDIT, "Search")
        };
        let f = focus_report(&search, &[], &[]);
        assert_eq!((f.id.as_str(), f.multiline), ("SearchTextBox", Some(false)));
        let secret = FocusNode {
            is_password: true,
            automation_id: "PasswordBox".into(),
            multiline: Some(false),
            ..node(control::EDIT, "Password")
        };
        let f = focus_report(&secret, &[], &[]);
        assert_eq!((f.role.as_str(), f.id.as_str(), f.multiline), ("securefield", "", None));
        assert_eq!(focus_report(&node(control::EDIT, "Name"), &[], &[]).multiline, None);
    }

    #[test]
    fn a_document_or_a_classic_multi_line_edit_is_multi_line_and_anything_else_unknown() {
        assert_eq!(multiline(control::DOCUMENT, None, None), Some(true));
        // Classic Notepad's text area, a RichEdit and a Windows Forms box.
        assert_eq!(multiline(control::EDIT, Some("Edit"), Some(0x5021_0144)), Some(true));
        assert_eq!(
            multiline(control::EDIT, Some("RICHEDIT50W"), Some(ES_MULTILINE)),
            Some(true)
        );
        assert_eq!(
            multiline(control::EDIT, Some("WindowsForms10.EDIT.app.0.141b42a_r6_ad1"), Some(0)),
            Some(false)
        );
        // A single-line box: the Run dialog's, a combo box's edit.
        assert_eq!(multiline(control::EDIT, Some("Edit"), Some(0x5001_0080)), Some(false));
        // Not a classic edit window, or its style unknown: cannot tell.
        assert_eq!(multiline(control::EDIT, Some("TextBox"), Some(ES_MULTILINE)), None);
        assert_eq!(multiline(control::EDIT, None, None), None);
        assert_eq!(multiline(control::EDIT, Some("Edit"), None), None);
        assert_eq!(multiline(control::BUTTON, Some("Button"), Some(ES_MULTILINE)), None);
        // Edge and Chrome say it in the element's ARIA properties.
        for (said, want) in [
            ("readonly=false;multiline=false;required=false", Some(false)),
            ("readonly=false;multiline=true", Some(true)),
            ("readonly=false", None),
            ("multiline=;x", None),
            ("", None),
        ] {
            assert_eq!(page_multiline(control::EDIT, said, true), want, "{said:?}");
            assert_eq!(page_multiline(control::COMBO_BOX, said, false), want, "{said:?}");
            // A page's list box that does not say is added to, never typed over.
            let list = page_multiline(control::COMBO_BOX, said, true);
            assert_eq!(list, want.or(Some(true)), "{said:?}");
        }
    }

    #[test]
    fn a_document_is_not_a_text_field() {
        // The brain treats "field" as a text field that keeps focus; a
        // Document is a whole web page or document.
        assert_eq!(role(control::DOCUMENT), "document");
        assert_eq!(role(control::EDIT), "field");
    }

    #[test]
    fn maps_controls_and_never_lists_password_fields_or_other_processes() {
        let me = TargetBinding {
            pid: 10,
            start_time: 99,
        };
        let el = |control_type, name: &str, pid, rect| UiaElement {
            control_type,
            name: name.into(),
            is_enabled: true,
            process_id: pid,
            rect,
            ..Default::default()
        };
        let mut pw = el(control::EDIT, "Password", 10, [0, 40, 100, 20]);
        pw.is_password = true;
        pw.value = Some("hunter2".into());
        let mut window = el(control::WINDOW, "Sign in", 10, [0, 0, 400, 300]);
        window.children = vec![
            el(control::EDIT, "User", 10, [0, 10, 100, 20]),
            pw,
            el(control::BUTTON, "OK", 10, [0, 80, 50, 20]),
            el(control::BUTTON, "Injected", 11, [0, 120, 50, 20]),
        ];
        let start = |pid: u32| Some(if pid == 10 { 99 } else { 1 });
        let node = to_ax(&window, &start);
        assert_eq!(node.children[1].value, None);
        let (table, _) = element_table(&[node], me, [400, 300]);
        let names: Vec<_> = table
            .iter()
            .map(|e| (e.role.as_str(), e.title.clone().unwrap()))
            .collect();
        assert_eq!(names, vec![("field", "User".to_string()), ("button", "OK".to_string())]);
        assert_eq!(role(control::SPLIT_BUTTON), "button");
        assert_eq!(role(12345), "group");
    }

    #[test]
    fn an_open_modal_window_or_menu_is_listed_first_and_marked() {
        let me = TargetBinding {
            pid: 10,
            start_time: 99,
        };
        let start = |pid: u32| (pid == 10).then_some(99);
        let el = |control_type, name: &str, rect, children| UiaElement {
            control_type,
            name: name.into(),
            is_enabled: true,
            process_id: 10,
            rect,
            children,
            ..Default::default()
        };
        let toolbar = vec![
            el(control::BUTTON, "Save", [20, 40, 90, 26], vec![]),
            el(control::BUTTON, "Delete", [120, 40, 90, 26], vec![]),
        ];
        // WinAx::tree reads the target's top-level windows topmost first:
        // a modal prompt the main window owns, over the main window.
        let top = |mut e: UiaElement, owned| {
            e.top_level = true;
            e.owned = owned;
            e
        };
        let mut prompt = top(
            el(
                control::WINDOW,
                "Save changes?",
                [440, 220, 400, 180],
                vec![
                    el(control::BUTTON, "Save", [460, 300, 90, 26], vec![]),
                    el(control::BUTTON, "Don't Save", [560, 300, 90, 26], vec![]),
                ],
            ),
            true,
        );
        prompt.is_modal = true;
        let main = top(el(control::WINDOW, "Report", [0, 0, 1280, 800], toolbar.clone()), false);
        let rows = |roots: &[UiaElement]| {
            let nodes: Vec<_> = roots.iter().map(|r| to_ax(r, &start)).collect();
            element_table(&nodes, me, [1280, 800])
                .0
                .into_iter()
                .map(|e| (e.title.unwrap(), e.layer, e.y))
                .collect::<Vec<_>>()
        };
        let dialog = Some("dialog".to_string());
        assert_eq!(
            rows(&[prompt.clone(), main.clone()]),
            vec![
                ("Save".into(), dialog.clone(), 300),
                ("Don't Save".into(), dialog, 300),
                ("Save".into(), None, 40),
                ("Delete".into(), None, 40),
            ]
        );
        // The same modal window with no owner window is an app's own window
        // (a dialog-based app), and one that is not modal is a palette:
        // nothing is marked either way.
        prompt.owned = false;
        assert!(
            rows(&[prompt.clone(), main.clone()])
                .iter()
                .all(|(_, l, _)| l.is_none())
        );
        prompt.owned = true;
        prompt.is_modal = false;
        assert!(rows(&[prompt, main.clone()]).iter().all(|(_, l, _)| l.is_none()));

        // A context menu (a top-level popup) over a same-named button behind it.
        let menu = top(
            el(
                control::MENU,
                "Context",
                [300, 200, 160, 60],
                vec![
                    el(control::MENU_ITEM, "Copy", [300, 205, 160, 24], vec![]),
                    el(control::MENU_ITEM, "Delete", [300, 235, 160, 24], vec![]),
                ],
            ),
            true,
        );
        let menu_layer = Some("menu".to_string());
        assert_eq!(
            rows(&[menu, main])[..3],
            [
                ("Copy".into(), menu_layer.clone(), 205),
                ("Delete".into(), menu_layer, 235),
                ("Save".into(), None, 40),
            ]
        );
    }

    #[test]
    fn a_menu_inside_a_window_is_never_taken_for_an_open_one() {
        let me = TargetBinding {
            pid: 10,
            start_time: 99,
        };
        let start = |pid: u32| (pid == 10).then_some(99);
        let el = |control_type, name: &str, rect, children| UiaElement {
            control_type,
            name: name.into(),
            is_enabled: true,
            process_id: 10,
            rect,
            children,
            ..Default::default()
        };
        let item = |name: &str, x| el(control::MENU_ITEM, name, [x, 0, 50, 22], vec![]);
        // A WPF window with no menu open: its menu bar is a Menu, not a
        // MenuBar; a toolbar under it; a page with a role=menu nav in it.
        let mut window = el(
            control::WINDOW,
            "Report",
            [0, 0, 1280, 800],
            vec![
                el(
                    control::MENU,
                    "",
                    [0, 0, 1280, 22],
                    vec![item("File", 0), item("Edit", 50), item("View", 100)],
                ),
                el(control::BUTTON, "Save", [0, 30, 60, 26], vec![]),
                el(control::BUTTON, "View", [70, 30, 60, 26], vec![]),
                el(
                    control::DOCUMENT,
                    "Page",
                    [0, 60, 1280, 740],
                    vec![el(
                        control::MENU,
                        "Site",
                        [0, 70, 200, 30],
                        vec![el(control::MENU_ITEM, "Home", [0, 70, 80, 30], vec![])],
                    )],
                ),
            ],
        );
        window.top_level = true;
        let rows = |w: &UiaElement| {
            element_table(&[to_ax(w, &start)], me, [1280, 800])
                .0
                .into_iter()
                .map(|e| (e.title.unwrap(), e.layer))
                .collect::<Vec<_>>()
        };
        let names = |r: &[(String, Option<String>)]| r.iter().map(|(t, _)| t.clone()).collect::<Vec<_>>();
        let table = rows(&window);
        assert!(table.iter().all(|(_, l)| l.is_none()), "nothing is open: {table:?}");
        // Reading order, as without layers: the bar's View, then the toolbar's.
        assert_eq!(names(&table), ["File", "Edit", "View", "Save", "View", "Page", "Home"]);

        // A modal window inside the window (an in-app dialog) is open on top.
        let mut sheet = el(
            control::WINDOW,
            "Rename",
            [400, 300, 300, 120],
            vec![el(control::BUTTON, "Save", [420, 380, 80, 26], vec![])],
        );
        sheet.is_modal = true;
        window.children.push(sheet);
        let table = rows(&window);
        assert_eq!(table[0], ("Save".into(), Some("dialog".into())), "{table:?}");
        assert!(table[1..].iter().all(|(_, l)| l.is_none()), "{table:?}");
    }

    #[test]
    fn only_open_menus_and_modal_dialogs_open_a_layer() {
        let at = |control_type, is_modal, top_level, owned| {
            layer(&UiaElement {
                control_type,
                is_modal,
                top_level,
                owned,
                ..Default::default()
            })
        };
        // A popup menu is a top-level window of its own; one inside a window is not open.
        assert_eq!(at(control::MENU, false, true, false), Some("menu"));
        assert_eq!(at(control::MENU, false, true, true), Some("menu"));
        assert_eq!(at(control::MENU, false, false, false), None);
        // A modal window: owned at the top level, or inside a window.
        assert_eq!(at(control::WINDOW, true, true, true), Some("dialog"));
        assert_eq!(at(control::WINDOW, true, false, false), Some("dialog"));
        assert_eq!(at(control::WINDOW, true, true, false), None, "an app's own window");
        assert_eq!(at(control::WINDOW, false, true, true), None);
        assert_eq!(at(control::BUTTON, true, true, true), None);
        assert_eq!(at(control::MENU_ITEM, false, true, false), None);
        assert_eq!(role(control::MENU), "group", "the menu itself is never a row");
    }

    #[test]
    fn a_button_in_a_dialog_carries_its_text() {
        // From the original project's 0.3.0 release: the gate reads an OK
        // under "Delete report? This cannot be undone." as a delete.
        let me = TargetBinding {
            pid: 10,
            start_time: 99,
        };
        let start = |pid: u32| (pid == 10).then_some(99);
        let el = |control_type, name: &str, rect| UiaElement {
            control_type,
            name: name.into(),
            is_enabled: true,
            process_id: 10,
            rect,
            ..Default::default()
        };
        type Mark = fn(&mut UiaElement);
        let dialogs: [(&str, Mark); 4] = [
            ("IsDialog", |d| d.is_dialog = true),
            ("modal window", |d| d.is_modal = true),
            ("Win32 dialog box", |d| d.class_name = DIALOG_CLASS.into()),
            ("pane with IsDialog (a web dialog)", |d| {
                d.control_type = 50033; // Pane
                d.is_dialog = true;
            }),
        ];
        for (what, mark) in dialogs {
            let mut d = el(control::WINDOW, "Delete report?", [50, 50, 300, 200]);
            mark(&mut d);
            let mut pw = el(control::EDIT, "Password", [60, 100, 100, 20]);
            pw.is_password = true;
            pw.children = vec![el(control::TEXT, "hunter2", [60, 100, 10, 10])];
            d.children = vec![
                el(control::TEXT, "This cannot be undone.", [60, 60, 200, 20]),
                pw,
                el(control::BUTTON, "OK", [60, 150, 50, 20]),
            ];
            let mut main = el(control::WINDOW, "Reports", [0, 0, 400, 300]);
            main.children = vec![el(control::BUTTON, "New", [10, 10, 50, 20]), d];
            let (table, _) = element_table(&[to_ax(&main, &start)], me, [400, 300]);
            let dialog = |t: &str| {
                table
                    .iter()
                    .find(|e| e.title.as_deref() == Some(t))
                    .unwrap()
                    .dialog
                    .clone()
            };
            assert_eq!(
                dialog("OK").as_deref(),
                Some("Delete report? This cannot be undone."),
                "{what}"
            );
            assert_eq!(dialog("New"), None, "{what}: outside the dialog");
        }
        // An ordinary window, and a pane that only has the dialog class name, are not dialogs.
        let mut pane = el(50033, "x", [0, 0, 1, 1]);
        pane.class_name = DIALOG_CLASS.into();
        assert!(!is_dialog(&el(control::WINDOW, "Reports", [0, 0, 1, 1])) && !is_dialog(&pane));
        // A password field is never a dialog, whatever it says.
        let mut pw = el(control::WINDOW, "x", [0, 0, 1, 1]);
        (pw.is_password, pw.is_dialog) = (true, true);
        assert!(!to_ax(&pw, &start).dialog);
    }

    #[test]
    fn rects_map_into_the_frame() {
        // A 2560-wide region shown in a 1280-wide frame, offset by its origin.
        assert_eq!(
            frame_rect([300.0, 200.0, 100.0, 40.0], [100.0, 100.0, 2560.0, 1600.0], [1280, 800]),
            [100, 50, 50, 20]
        );
        assert_eq!(
            frame_rect([0.0, 0.0, 10.0, 10.0], [0.0, 0.0, 100.0, 100.0], [100, 100]),
            [0, 0, 10, 10]
        );
    }

    fn fixture() -> (UiaElement, TargetBinding) {
        let me = TargetBinding {
            pid: 10,
            start_time: 99,
        };
        let mut field = UiaElement {
            handle: 1,
            control_type: control::EDIT,
            name: "Name".into(),
            is_enabled: true,
            process_id: 10,
            rect: [10, 20, 200, 24],
            ..Default::default()
        };
        field.patterns.value = true;
        let mut button = UiaElement {
            handle: 2,
            control_type: control::BUTTON,
            name: "Press me".into(),
            is_enabled: true,
            process_id: 10,
            rect: [10, 100, 90, 30],
            ..Default::default()
        };
        button.patterns.invoke = true;
        let mut pw = UiaElement {
            handle: 3,
            control_type: control::EDIT,
            name: "Press me".into(),
            is_password: true,
            is_enabled: true,
            process_id: 10,
            rect: [10, 100, 90, 30],
            ..Default::default()
        };
        pw.patterns = Patterns {
            invoke: true,
            value: true,
            ..Default::default()
        };
        let window = UiaElement {
            handle: 0,
            control_type: control::WINDOW,
            name: "Fixture".into(),
            is_enabled: true,
            process_id: 10,
            rect: [0, 0, 400, 300],
            children: vec![pw, field, button],
            ..Default::default()
        };
        (window, me)
    }

    #[test]
    fn locate_picks_neither_of_two_twins() {
        let (window, me) = fixture();
        let start = |pid: u32| (pid == 10).then_some(99);
        let (table, _) = element_table(&[to_ax(&window, &start)], me, [400, 300]);
        let button = table.iter().find(|e| e.role == "button").unwrap();
        let found = |roots: &[UiaElement]| locate(roots, button, &start, me).map(|e| e.handle);
        // A copy of the button with another handle, placed before or after it.
        let twin = |change: &dyn Fn(&mut UiaElement)| {
            let mut t = window.children[2].clone();
            t.handle = 7;
            change(&mut t);
            t
        };
        let with = |t: UiaElement, first: bool| {
            let mut w = window.clone();
            w.children.insert(if first { 0 } else { w.children.len() }, t);
            w
        };
        assert_eq!(found(std::slice::from_ref(&window)), Some(2));
        let same: [&dyn Fn(&mut UiaElement); 3] = [
            &|_| {},
            &|t| t.is_enabled = false,
            // One pixel apart is inside the tolerance.
            &|t| t.rect[0] += 1,
        ];
        for change in same {
            for first in [false, true] {
                assert_eq!(found(&[with(twin(change), first)]), None);
            }
        }
        // A twin inside the match, and one under another root.
        let mut nested = window.clone();
        nested.children[2].children.push(twin(&|_| {}));
        assert_eq!(found(&[nested]), None);
        assert_eq!(found(&[window.clone(), twin(&|_| {})]), None);
        assert_eq!(found(&[twin(&|_| {}), window.clone()]), None);
        // Controls: whatever tells the two apart, or keeps the copy out of
        // the walk, leaves the one button.
        let apart: [&dyn Fn(&mut UiaElement); 7] = [
            &|t| t.rect[0] += 2,
            &|t| t.automation_id = "other".into(),
            &|t| t.name = "Press me too".into(),
            &|t| t.help_text = "Help".into(),
            &|t| t.control_type = control::EDIT,
            &|t| t.is_password = true,
            &|t| t.process_id = 11,
        ];
        for change in apart {
            for first in [false, true] {
                assert_eq!(found(&[with(twin(change), first)]), Some(2));
            }
        }
    }

    #[test]
    fn locate_finds_the_table_element_and_never_a_password_field() {
        let (window, me) = fixture();
        let start = |pid: u32| (pid == 10).then_some(99);
        let (table, _) = element_table(&[to_ax(&window, &start)], me, [400, 300]);
        let button = table.iter().find(|e| e.role == "button").unwrap();
        // The password field has the same name and rect; it is skipped, the button found.
        assert_eq!(
            locate(std::slice::from_ref(&window), button, &start, me)
                .unwrap()
                .handle,
            2
        );
        let mut moved = button.clone();
        moved.y += 5;
        assert!(locate(std::slice::from_ref(&window), &moved, &start, me).is_none());
        let reused = TargetBinding { pid: 10, start_time: 1 };
        assert!(
            locate(std::slice::from_ref(&window), button, &start, reused).is_none(),
            "pid reused"
        );
    }

    #[test]
    fn actions_pick_a_pattern_without_the_pointer() {
        let (window, _) = fixture();
        let [pw, field, button] = [&window.children[0], &window.children[1], &window.children[2]];
        assert_eq!(plan_act(button, &AxAction::Press, None, false).unwrap(), UiaAct::Invoke);
        assert_eq!(
            plan_act(button, &AxAction::Focus, None, false).unwrap().via(),
            "ax-focus"
        );
        assert!(plan_act(button, &AxAction::Insert("x".into()), None, false).is_err());
        assert_eq!(plan_act(field, &AxAction::Press, None, false).unwrap(), UiaAct::Focus);
        let insert = AxAction::Insert("lo".into());
        let set = plan_act(field, &insert, Some("hel"), false).unwrap();
        assert_eq!((set.via(), set), ("ax-value", UiaAct::SetValue("hello".into())));
        let empty = plan_act(field, &insert, Some(""), false).unwrap();
        assert_eq!(empty, UiaAct::SetValue("lo".into()));
        assert!(plan_act(field, &insert, None, false).is_err());
        // Known to hold one line: the text takes its place. Never where a line break says otherwise.
        let mut line = field.clone();
        line.multiline = Some(false);
        let set = |e: &UiaElement, holds: &str| plan_act(e, &insert, Some(holds), false).unwrap();
        assert_eq!(set(&line, "hel"), UiaAct::SetValue("lo".into()));
        assert_eq!(set(&line, "a\nb"), UiaAct::SetValue("a\nblo".into()));
        line.multiline = Some(true);
        assert_eq!(set(&line, "hel"), UiaAct::SetValue("hello".into()));
        // A list box: its text part is one line, and one that cannot be written is chosen from.
        let mut list = field.clone();
        list.control_type = control::COMBO_BOX;
        assert_eq!(set(&list, "hel"), UiaAct::SetValue("lo".into()));
        list.multiline = Some(true);
        assert_eq!(set(&list, "hel"), UiaAct::SetValue("hello".into()));
        list.patterns.value = false;
        let choose = plan_act(&list, &insert, None, true).unwrap();
        assert_eq!((choose.via(), choose), ("ax-value", UiaAct::Choose("lo".into())));
        list.is_password = true;
        assert!(plan_act(&list, &insert, None, false).unwrap_err().contains("secure"));
        // What takes no text does not end the task: the brain knows this code.
        for e in [
            button,
            &UiaElement {
                patterns: Patterns::default(),
                ..field.clone()
            },
        ] {
            assert_eq!(plan_act(e, &insert, None, false), Err(TAKES_NO_TEXT.into()));
        }
        assert!(TAKES_NO_TEXT.starts_with("takes_no_text: "));
        assert!(plan_act(pw, &AxAction::Insert("secret".into()), None, false).is_err());
        assert!(plan_act(pw, &AxAction::Press, None, false).is_err());
        let mut check = UiaElement {
            control_type: control::CHECK_BOX,
            ..Default::default()
        };
        check.patterns.toggle = true;
        assert_eq!(plan_act(&check, &AxAction::Press, None, false).unwrap(), UiaAct::Toggle);
        let text = UiaElement {
            control_type: control::TEXT,
            ..Default::default()
        };
        assert!(plan_act(&text, &AxAction::Press, None, false).is_err());
    }

    #[test]
    fn an_option_is_picked_by_its_whole_text_and_a_missing_one_names_the_list() {
        let list = |names: &[&str]| names.iter().map(|n| n.to_string()).collect::<Vec<_>>();
        let banks = list(&["", " Abbey \n Current ", "Castle", "castle", "Dale"]);
        assert_eq!(pick_option(&banks, "Abbey Current "), Ok(1));
        assert_eq!(
            pick_option(&banks, "castle"),
            Ok(3),
            "as written before any other capitals"
        );
        assert_eq!(pick_option(&banks, "DALE"), Ok(4));
        // Two that fit, or a part of one: not picked.
        for want in ["CASTLE", "Abbey", "Dal"] {
            assert!(pick_option(&banks, want).is_err(), "{want:?}");
        }
        assert!(pick_option(&list(&["Paris", "Paris"]), "Paris").is_err());
        assert_eq!(
            pick_option(&banks, "Dal").unwrap_err(),
            r#"no_option: the list has "Dale", "Abbey Current", "Castle", "castle""#
        );
        assert_eq!(
            pick_option(&[], "x").unwrap_err(),
            "no_option: the list has nothing to choose"
        );
        // What the error wrote is found when it comes back: without its quotes, or cut, with the mark or without.
        let long = |end: &str| {
            format!(
                "{} {end}",
                "Room with a view of the sea and the old harbour, ".repeat(2)
            )
        };
        let rooms = list(&["12\" \u{1b}pipe", &long("one"), "Room", "Odd..."]);
        let said = pick_option(&rooms, "none").unwrap_err();
        let written: Vec<&str> = said.split('"').skip(1).step_by(2).collect();
        assert!(written[1].ends_with('…') && !written[0].contains('…'), "{said}");
        for (i, name) in written.iter().enumerate() {
            assert_eq!(pick_option(&rooms, name), Ok(i), "{name}");
        }
        assert_eq!(pick_option(&rooms, written[1].trim_end_matches('…')), Ok(1));
        assert_eq!(pick_option(&rooms, &written[1].replace('…', "...")), Ok(1));
        assert!(pick_option(&rooms, "Room with a view…").is_err(), "a cut no error made");
        assert!(pick_option(&list(&[&long("one"), &long("two")]), written[1]).is_err());
        // A page's words: no quote closes the name early, no control character, and not without end.
        let odd = list(&["a\" | \u{1b}[2Jpress #1", &"x".repeat(500)]);
        let said = pick_option(&odd, "y").unwrap_err();
        assert_eq!(
            said,
            format!(
                "no_option: the list has \"a | [2Jpress #1\", \"{}…\"",
                "x".repeat(OPTION_CHARS)
            )
        );
        let many: Vec<String> = (0..300).map(|i| format!("Row {i}")).collect();
        let said = pick_option(&many, "ow 299").unwrap_err();
        assert!(
            said.starts_with(r#"no_option: the list has "Row 299", "Row 0", "#),
            "{said}"
        );
        assert!(said.ends_with(" and 280 more"), "{said}");
        // A box that was written to took the text, spaces and capitals aside, or it did not.
        assert!(shows("Castle Street", "castle  street ") && shows("", ""));
        for other in ["Castle", "Castle Street East", "Abbey", ""] {
            assert!(!shows(other, "Castle Street"), "{other:?}");
        }
        // Once the text was written, no refusal says that nothing happened.
        assert_eq!(
            after_writing(pick_option(&list(&["Abbey"]), "x").unwrap_err()),
            r#"option_not_kept: the text was written, but the box does not show it; the list has "Abbey""#
        );
        assert!(after_writing(LIST_STAYS_SHUT.into()).starts_with("option_not_kept: "));
        assert_eq!(after_writing("uia: options: x".into()), "uia: options: x");
        // Nor once the list was opened.
        let opened = after_opening(pick_option(&list(&["Abbey"]), "x").unwrap_err());
        assert_eq!(
            opened,
            r#"list_opened: the list was opened to look and closed again; the list has "Abbey""#
        );
        assert!(after_writing(opened).starts_with("option_not_kept: "));
        assert_eq!(after_opening(OPTION_NOT_KEPT.into()), OPTION_NOT_KEPT);
    }

    #[test]
    fn classic_combo_boxes_that_hold_text_are_told_by_message() {
        for (class, style, takes) in [
            ("ComboBox", 0x0003, true),
            ("COMBOBOX", 0x0002, true),
            ("WindowsForms10.COMBOBOX.app.0.141b42a_r6_ad1", 0x0213, true),
            ("ComboBox", 0x0013, false), // drawn by the app, which holds no text for them
            ("ComboBoxEx32", 0x0003, false),
            ("Edit", 0, false),
        ] {
            assert_eq!(chooses_by_message(class, style), takes, "{class} {style:#x}");
        }
    }

    #[test]
    fn default_action_is_the_last_press_fallback_and_never_for_passwords() {
        // A classic Win32 control with only LegacyIAccessible: pressable without the pointer.
        let mut legacy = UiaElement {
            control_type: control::BUTTON,
            ..Default::default()
        };
        legacy.patterns.default_action = true;
        let act = plan_act(&legacy, &AxAction::Press, None, false).unwrap();
        assert_eq!((act.via(), act), ("ax-press", UiaAct::DefaultAction));
        // A modern pattern always wins; a text field is still focused, not "pressed".
        legacy.patterns.invoke = true;
        assert_eq!(
            plan_act(&legacy, &AxAction::Press, None, false).unwrap(),
            UiaAct::Invoke
        );
        let mut field = UiaElement {
            control_type: control::EDIT,
            ..Default::default()
        };
        field.patterns.default_action = true;
        assert_eq!(plan_act(&field, &AxAction::Press, None, false).unwrap(), UiaAct::Focus);
        // Never on a password field, and never for typing.
        let mut pw = UiaElement {
            control_type: control::EDIT,
            is_password: true,
            ..Default::default()
        };
        pw.patterns.default_action = true;
        assert!(plan_act(&pw, &AxAction::Press, None, false).is_err());
        let mut other = UiaElement {
            control_type: control::BUTTON,
            ..Default::default()
        };
        other.patterns.default_action = true;
        assert!(plan_act(&other, &AxAction::Insert("x".into()), None, false).is_err());
    }

    #[test]
    fn states_are_read_for_checkboxes_and_radio_buttons_only() {
        assert!(reads_state(control::CHECK_BOX, false, false));
        assert!(reads_state(control::RADIO_BUTTON, false, false));
        assert!(!reads_state(control::CHECK_BOX, false, true), "under a password field");
        assert!(!reads_state(control::CHECK_BOX, true, false), "a password field");
        assert!(!reads_state(control::BUTTON, false, false));
        assert!(!reads_state(control::EDIT, false, false));
        assert_eq!(toggle_value(0).as_deref(), Some("off"));
        assert_eq!(toggle_value(1).as_deref(), Some("on"));
        assert_eq!(toggle_value(2).as_deref(), Some("mixed"));
        assert_eq!(toggle_value(7), None, "an unknown state is left out, never shown as off");
        assert_eq!((selected_value(true).as_str(), selected_value(false).as_str()), ("on", "off"));
    }

    #[test]
    fn values_are_read_for_plain_fields_only() {
        assert!(reads_value(control::EDIT, false, false));
        assert!(!reads_value(control::EDIT, true, false), "password field");
        assert!(!reads_value(control::EDIT, false, true), "under a password field");
        assert!(!reads_value(control::BUTTON, false, false));
        assert!(!reads_value(control::DOCUMENT, false, false), "documents can be huge");
        assert!(reads_text(control::DOCUMENT, false, false), "a capped read of the document's own text");
        assert!(!reads_text(control::DOCUMENT, true, false) && !reads_text(control::DOCUMENT, false, true));
        assert!(!reads_text(control::EDIT, false, false) && !reads_text(control::TEXT, false, false));
        assert!(web_framework("Chrome") && web_framework("Gecko") && web_framework(" chrome "));
        assert!(!web_framework("Win32") && !web_framework("XAML") && !web_framework(""));
        assert_eq!(clip_value(&"x".repeat(500)).len(), MAX_VALUE_CHARS);
        assert!(
            !property::CACHED.contains(&30045) && !property::DIALOG.contains(&30045),
            "the value is never in the cache request"
        );
    }
    #[test]
    fn background_refuses_focus_stealing_actions() {
        // #747: in Background mode, Focus and Press-on-a-field (which plans
        // to Focus) would steal the foreground window. Refuse recoverably.
        let button = UiaElement {
            control_type: control::BUTTON,
            patterns: Patterns {
                invoke: true,
                ..Default::default()
            },
            ..Default::default()
        };
        let field = UiaElement {
            control_type: control::EDIT,
            patterns: Patterns {
                value: true,
                ..Default::default()
            },
            ..Default::default()
        };
        let err = plan_act(&button, &AxAction::Focus, None, true).unwrap_err();
        assert!(err.starts_with("background_focus"), "{err}");
        let err = plan_act(&field, &AxAction::Press, None, true).unwrap_err();
        assert!(err.starts_with("background_focus"), "{err}");
        let mut list = field.clone();
        list.control_type = control::COMBO_BOX;
        let err = plan_act(&list, &AxAction::Press, None, true).unwrap_err();
        assert!(
            err.starts_with("background_focus: ") && err.contains("write type #N"),
            "{err}"
        );
        // Invoke and SetValue still run in Background.
        assert_eq!(plan_act(&button, &AxAction::Press, None, true).unwrap(), UiaAct::Invoke);
        assert!(matches!(
            plan_act(&field, &AxAction::Insert("x".into()), Some(""), true).unwrap(),
            UiaAct::SetValue(_)
        ));
        // Drive mode (background=false) keeps Focus.
        assert_eq!(plan_act(&button, &AxAction::Focus, None, false).unwrap(), UiaAct::Focus);
    }

    #[test]
    fn only_classic_edit_windows_take_typed_messages() {
        for class in ["Edit", "EDIT", "RichEdit20W", "RICHEDIT50W", "RichEditD2DPT"] {
            assert!(types_by_message(class), "{class}");
        }
        // WinUI and XAML text boxes have no window of their own (the
        // element's window is the app's) and keep SetValue.
        for class in [
            "",
            "Rich",
            "NotepadTextBox",
            "Windows.UI.Core.CoreWindow",
            "Chrome_RenderWidgetHostHWND",
        ] {
            assert!(!types_by_message(class), "{class}");
        }
    }

    const ME: TargetBinding = TargetBinding {
        pid: 10,
        start_time: 99,
    };

    /// A window of the target: `window` is its handle, 0 when unknown.
    fn win(window: isize, name: &str, children: Vec<UiaElement>) -> UiaElement {
        UiaElement {
            window,
            control_type: control::WINDOW,
            name: name.into(),
            is_enabled: true,
            process_id: ME.pid,
            rect: [0, 0, 400, 300],
            children,
            ..Default::default()
        }
    }

    /// A "Save" button; `handle` tells one read of it from another.
    fn save(handle: usize) -> UiaElement {
        UiaElement {
            handle,
            control_type: control::BUTTON,
            name: "Save".into(),
            is_enabled: true,
            process_id: ME.pid,
            rect: [300, 250, 80, 30],
            ..Default::default()
        }
    }

    /// The handles of every "Save" read, in tree order.
    fn saves(roots: &[UiaElement]) -> Vec<usize> {
        fn walk(e: &UiaElement, out: &mut Vec<usize>) {
            if e.name == "Save" {
                out.push(e.handle);
            }
            e.children.iter().for_each(|c| walk(c, out));
        }
        let mut out = Vec::new();
        roots.iter().for_each(|r| walk(r, &mut out));
        out
    }

    /// The "Save" rows of the table, and the read that a lookup of the first one reaches.
    #[test]
    fn an_item_found_by_name_has_that_name() {
        assert!(names_item("jm-file-075", "jm-file-075"));
        assert!(names_item(" JM-File-075 ", "jm-file-075"));
        assert!(!names_item("jm-file-127", "file 075"));
        assert!(!names_item("jm-file-075", "file 075"), "a part of a name is chosen by the brain, not here");
        assert!(!names_item("", "file 075") && !names_item("x", " "));
    }

    #[test]
    fn what_a_webview_draws_in_a_window_counts_as_that_window() {
        assert!(drawing_helper(r"C:\Program Files (x86)\Microsoft\EdgeWebView\Application\131.0\msedgewebview2.exe"));
        assert!(drawing_helper("MSEdgeWebView2.EXE"));
        assert!(!drawing_helper(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"));
        assert!(!drawing_helper(r"C:\Windows\notepad.exe"));
        let mut helper = |pid: u32| pid == 77;
        assert_eq!(counted_as(77, Some(10), &mut helper), 10, "the helper's element is the window's");
        assert_eq!(counted_as(88, Some(10), &mut helper), 88, "another app's stays its own");
        assert_eq!(counted_as(10, Some(10), &mut helper), 10);
        assert_eq!(counted_as(77, None, &mut helper), 77, "no window being read: nothing is adopted");
        assert_eq!(counted_as(0, Some(10), &mut helper), 0, "an unread process is never adopted");
    }

    fn listed(roots: &[UiaElement]) -> (usize, Option<usize>) {
        let start = |_: u32| Some(ME.start_time);
        let nodes: Vec<_> = roots.iter().map(|r| to_ax(r, &start)).collect();
        let (table, _) = element_table(&nodes, ME, [400, 300]);
        let rows: Vec<_> = table.iter().filter(|e| e.title.as_deref() == Some("Save")).collect();
        (rows.len(), locate(roots, rows[0], &start, ME).map(|e| e.handle))
    }

    fn deduped(mut roots: Vec<UiaElement>) -> Vec<UiaElement> {
        drop_nested_windows(&mut roots);
        roots
    }

    #[test]
    fn a_dialog_listed_under_its_owner_is_read_once() {
        let dialog = |handle| win(0xD1, "Save As", vec![save(handle)]);
        let owner = || win(0xA0, "Notes", vec![save(5), dialog(11)]);
        for owner_first in [true, false] {
            let roots = if owner_first {
                vec![owner(), dialog(21)]
            } else {
                vec![dialog(21), owner()]
            };
            // As read: the dialog's button twice, so a lookup picks neither.
            assert_eq!(saves(&roots).len(), 3);
            let roots = deduped(roots);
            // The copy under the owner is gone; both roots and the owner's own button stay.
            assert_eq!(roots.len(), 2, "no root is taken out");
            let mut left = saves(&roots);
            left.sort();
            assert_eq!(left, [5, 21]);
            let names: Vec<_> = roots.iter().map(|r| r.name.as_str()).collect();
            assert_eq!(
                names,
                if owner_first {
                    ["Notes", "Save As"]
                } else {
                    ["Save As", "Notes"]
                }
            );
        }
        // With only the dialog's button, the table has one row and the lookup reaches the root's read.
        let roots = vec![win(0xA0, "Notes", vec![dialog(11)]), dialog(21)];
        assert_eq!(listed(&roots), (2, None), "as read: twins");
        assert_eq!(listed(&deduped(roots)), (1, Some(21)));
        // A dialog of the dialog, listed under both: each window once.
        let inner = |handle| win(0xD2, "Confirm", vec![save(handle)]);
        let roots = deduped(vec![
            win(0xA0, "Notes", vec![win(0xD1, "Save As", vec![inner(1)])]),
            win(0xD1, "Save As", vec![inner(2)]),
            inner(3),
        ]);
        assert_eq!((roots.len(), saves(&roots)), (3, vec![3]));
    }

    #[test]
    fn separate_windows_and_unknown_handles_are_never_merged() {
        let unchanged = |roots: Vec<UiaElement>| {
            let before = format!("{roots:?}");
            assert_eq!(format!("{:?}", deduped(roots)), before);
        };
        // One ordinary window, and a dialog read as its own root only.
        unchanged(vec![win(0xA0, "Notes", vec![save(1)])]);
        unchanged(vec![win(0xA0, "Notes", vec![]), win(0xD1, "Save As", vec![save(1)])]);
        // Two windows alike in title, role and frame are still two: twins, refused.
        let two = vec![win(0xA0, "Notes", vec![save(1)]), win(0xB0, "Notes", vec![save(2)])];
        assert_eq!(listed(&two), (2, None));
        unchanged(two);
        // The same text and frame under another handle is another window.
        unchanged(vec![
            win(0xA0, "Notes", vec![win(0xD2, "Save As", vec![save(1)])]),
            win(0xD1, "Save As", vec![save(2)]),
        ]);
        // Unknown handles (0) say nothing: on both roots, on the root, on the copy.
        for (root, copy) in [(0, 0), (0, 0xD1), (0xD1, 0)] {
            unchanged(vec![
                win(0, "Notes", vec![win(copy, "Save As", vec![save(1)])]),
                win(root, "Save As", vec![save(2)]),
            ]);
        }
        // A part of a window that reports its own window's handle stays.
        unchanged(vec![win(0xA0, "Notes", vec![win(0xA0, "Pane", vec![save(1)])])]);
    }

    #[test]
    fn the_only_readable_copy_is_never_taken_out() {
        let full = |handle| win(0xD1, "Save As", vec![save(handle), win(0, "Folders", vec![])]);
        let cut = || win(0xD1, "Save As", vec![]);
        // The dialog's own root is missing: what the owner lists is all there is.
        let roots = deduped(vec![win(0xA0, "Notes", vec![full(11)])]);
        assert_eq!(saves(&roots), [11]);
        // Its root was cut short: the fuller copy under the owner stays, and so does the root.
        for owner_first in [true, false] {
            let owner = win(0xA0, "Notes", vec![full(11)]);
            let roots = deduped(if owner_first {
                vec![owner, cut()]
            } else {
                vec![cut(), owner]
            });
            assert_eq!((roots.len(), saves(&roots)), (2, vec![11]));
            assert_eq!(listed(&roots), (1, Some(11)));
        }
        // The copy under the owner was the one cut short: the full root stays.
        let roots = deduped(vec![win(0xA0, "Notes", vec![cut()]), full(21)]);
        assert_eq!((roots.len(), saves(&roots)), (2, vec![21]));
        assert!(roots[0].children.is_empty());
    }

    const LIST: i32 = 50008;
    const TOOL_BAR: i32 = 50021;
    const GROUP: i32 = 50026;

    /// A cached element as its provider reports it, for `read_subtree`.
    #[derive(Default)]
    struct Fake {
        control_type: i32,
        name: String,
        offscreen: Option<bool>,
        password: bool,
        scrollable: bool,
        rect: [i64; 4],
        children: Vec<Fake>,
    }

    thread_local! {
        /// How often a read asked an element what only a read that notes
        /// what is out of view asks.
        static NOTING_ASKS: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
    }

    fn noting_asked() -> u32 {
        NOTING_ASKS.with(|c| c.get())
    }

    fn asked() {
        NOTING_ASKS.with(|c| c.set(c.get() + 1));
    }

    impl Cached for &Fake {
        fn is_offscreen(&self) -> Option<bool> {
            self.offscreen
        }
        fn is_password(&self) -> bool {
            self.password
        }
        fn rect(&self) -> [i64; 4] {
            self.rect
        }
        fn children(&self) -> impl Iterator<Item = Self> {
            self.children.iter()
        }
        fn control_type(&self) -> i32 {
            self.control_type
        }
        fn name(&self) -> String {
            asked();
            self.name.clone()
        }
        fn scrollable(&self) -> bool {
            asked();
            self.scrollable
        }
    }

    /// An element in view.
    fn fake(control_type: i32, name: &str, rect: [i64; 4], children: Vec<Fake>) -> Fake {
        Fake {
            control_type,
            name: name.into(),
            offscreen: Some(false),
            rect,
            children,
            ..Default::default()
        }
    }

    /// Called offscreen by its provider, with all that is under it.
    fn out(mut e: Fake) -> Fake {
        e.offscreen = Some(true);
        e.children = e.children.into_iter().map(out).collect();
        e
    }

    /// One read of a window of pid 10, as the backend does it: what is kept,
    /// what the read used of its bounds, and which elements `read` was told
    /// are under a password field.
    fn read_fake(root: &Fake) -> (UiaElement, Budget, Vec<String>) {
        let (mut budget, mut under) = (Budget::default(), Vec::new());
        let e = read_subtree(&root, false, 0, None, &mut budget, &mut |e: &&Fake, under_password| {
            if under_password {
                under.push(e.name.clone());
            }
            UiaElement {
                control_type: e.control_type,
                name: e.name.clone(),
                is_enabled: true,
                is_password: e.password,
                process_id: 10,
                rect: e.rect,
                ..Default::default()
            }
        })
        .expect("a window's root is always kept");
        (e, budget, under)
    }

    /// The table of one kept window, each row as "role title".
    fn listed_rows(e: &UiaElement, frame: [u32; 2]) -> Vec<String> {
        let me = TargetBinding {
            pid: 10,
            start_time: 99,
        };
        let (table, _) = element_table(&[to_ax(e, &|_| Some(99))], me, frame);
        table
            .iter()
            .map(|e| format!("{} {}", e.role, e.title.as_deref().unwrap_or_default()))
            .collect()
    }

    #[test]
    fn what_is_scrolled_or_collapsed_out_of_view_is_not_listed() {
        // A browser whose page is scrolled: the link "Pricing" is above the
        // page, so its rect lies over the address field. A closed combo box
        // has its options all the same, where its open list would be: over
        // the Send button.
        let options = fake(
            LIST,
            "Country",
            [120, 424, 200, 40],
            vec![
                fake(control::LIST_ITEM, "Albania", [120, 424, 200, 20], vec![]),
                fake(control::LIST_ITEM, "Belgium", [120, 444, 200, 20], vec![]),
            ],
        );
        let window = fake(
            control::WINDOW,
            "Example - Browser",
            [0, 0, 1280, 800],
            vec![
                fake(
                    TOOL_BAR,
                    "Toolbar",
                    [0, 30, 1280, 60],
                    vec![
                        fake(control::BUTTON, "Back", [8, 40, 32, 32], vec![]),
                        fake(control::EDIT, "Address and search bar", [100, 40, 900, 32], vec![]),
                    ],
                ),
                fake(
                    control::DOCUMENT,
                    "Example",
                    [0, 90, 1280, 710],
                    vec![
                        out(fake(control::HYPERLINK, "Pricing", [120, 50, 80, 20], vec![])),
                        fake(control::HYPERLINK, "Docs", [120, 300, 60, 20], vec![]),
                        fake(control::COMBO_BOX, "Country", [120, 400, 200, 24], vec![out(options)]),
                        fake(control::BUTTON, "Send", [120, 430, 80, 30], vec![]),
                    ],
                ),
            ],
        );
        let (e, budget, _) = read_fake(&window);
        assert_eq!(
            listed_rows(&e, [1280, 800]),
            [
                "button Back",
                "field Address and search bar",
                "document Example",
                "link Docs",
                "combobox Country",
                "button Send"
            ]
        );
        assert_eq!(budget, Budget { kept: 8, seen: 12 });
    }

    #[test]
    fn a_long_list_scrolled_to_its_end_still_lists_what_is_in_view() {
        // 4000 rows, each with its text. The last ten show; the others are
        // scrolled out above the list, more of them than a read keeps. OK
        // comes after the list.
        let rows = (0..4000i64)
            .map(|i| {
                let (name, rect) = (format!("Row {i}"), [20, 100 + (i - 3990) * 20, 300, 20]);
                let row = fake(
                    control::LIST_ITEM,
                    &name,
                    rect,
                    vec![fake(control::TEXT, &name, rect, vec![])],
                );
                if i < 3990 { out(row) } else { row }
            })
            .collect();
        let window = fake(
            control::WINDOW,
            "Picker",
            [0, 0, 1280, 800],
            vec![
                fake(LIST, "Items", [20, 100, 300, 200], rows),
                fake(control::BUTTON, "OK", [1100, 740, 80, 30], vec![]),
            ],
        );
        let (e, budget, _) = read_fake(&window);
        let rows = listed_rows(&e, [1280, 800]);
        let shown: Vec<_> = rows.iter().filter(|r| r.starts_with("row ")).collect();
        assert_eq!(
            (shown.len(), shown[0].as_str(), shown[9].as_str()),
            (10, "row Row 3990", "row Row 3999")
        );
        assert!(rows.iter().any(|r| r == "button OK"), "{rows:?}");
        // The 7980 elements out of view were looked at, and none was kept.
        assert_eq!(budget, Budget { kept: 23, seen: 8003 });
    }

    #[test]
    fn an_element_out_of_view_is_kept_for_what_is_in_view_under_it() {
        // A page header scrolled away, whose bar stays pinned to the top of
        // the page: the header says it is out of view, its bar says it is not.
        let header = Fake {
            offscreen: Some(true),
            ..fake(
                GROUP,
                "Header",
                [0, -200, 1280, 120],
                vec![
                    out(fake(control::HYPERLINK, "Old news", [20, -150, 80, 20], vec![])),
                    fake(
                        TOOL_BAR,
                        "Pinned bar",
                        [0, 90, 1280, 40],
                        vec![fake(control::HYPERLINK, "Home", [20, 100, 60, 20], vec![])],
                    ),
                ],
            )
        };
        let footer = fake(
            GROUP,
            "Footer",
            [0, 2000, 1280, 120],
            vec![fake(control::HYPERLINK, "Contact", [20, 2040, 80, 20], vec![])],
        );
        let window = fake(
            control::WINDOW,
            "Example - Browser",
            [0, 0, 1280, 800],
            vec![fake(
                control::DOCUMENT,
                "Example",
                [0, 90, 1280, 710],
                vec![header, out(footer)],
            )],
        );
        let (e, budget, _) = read_fake(&window);
        let names = |e: &UiaElement| e.children.iter().map(|c| c.name.clone()).collect::<Vec<_>>();
        let page = &e.children[0];
        assert_eq!(names(page), ["Header"]);
        assert_eq!(names(&page.children[0]), ["Pinned bar"]);
        assert_eq!(names(&page.children[0].children[0]), ["Home"]);
        assert_eq!(listed_rows(&e, [1280, 800]), ["document Example", "link Home"]);
        assert_eq!(budget, Budget { kept: 5, seen: 8 });
    }

    #[test]
    fn an_item_is_looked_for_in_lists_and_grids_never_in_a_tree() {
        for list in [50008, 50028, 50036] {
            assert!(item_list_type(list));
        }
        // Tree, tree item, pane, window, combo box, menu.
        for other in [50023, 50024, 50033, 50032, 50003, 50009] {
            assert!(!item_list_type(other));
        }
    }

    #[test]
    fn an_element_called_offscreen_is_out_of_view_only_when_its_box_agrees() {
        // Chromium calls a control offscreen that has no size of its own, and
        // gives it the box of what holds it: the hidden checkbox of a drawn
        // switch, which is still what toggles it. Read as before.
        let checkbox = |name: &str, rect| out(fake(control::CHECK_BOX, name, rect, vec![]));
        // A menu opened beside its item is in view by itself: its rows are
        // judged against the menu's own box, not the item's.
        let menu = fake(
            LIST,
            "Products",
            [100, 130, 200, 300],
            vec![
                fake(control::HYPERLINK, "Tables", [100, 130, 200, 30], vec![]),
                out(fake(control::CHECK_BOX, "Only new", [100, 160, 200, 30], vec![])),
                out(fake(control::HYPERLINK, "Scrolled away", [100, 60, 200, 30], vec![])),
            ],
        );
        let page = fake(
            control::DOCUMENT,
            "Example",
            [0, 90, 1280, 710],
            vec![
                fake(control::MENU_ITEM, "Products", [100, 100, 80, 30], vec![menu]),
                fake(
                    GROUP,
                    "Dark mode",
                    [400, 300, 60, 34],
                    vec![checkbox("Dark mode", [400, 300, 60, 34])],
                ),
                // The same kind of switch further up the page, scrolled away with it.
                out(fake(
                    GROUP,
                    "Compact",
                    [400, -300, 60, 34],
                    vec![checkbox("Compact", [400, -300, 60, 34])],
                )),
                // Clipped to a line at the edge of the page: nothing of it shows.
                out(fake(control::HYPERLINK, "Clipped", [120, 90, 80, 1], vec![])),
            ],
        );
        let (e, budget, _) = read_fake(&fake(
            control::WINDOW,
            "Example - Browser",
            [0, 0, 1280, 800],
            vec![page],
        ));
        assert_eq!(
            listed_rows(&e, [1280, 800]),
            [
                "document Example",
                "menuitem Products",
                "link Tables",
                "checkbox Only new",
                "checkbox Dark mode"
            ]
        );
        assert_eq!(budget, Budget { kept: 8, seen: 12 });
    }

    #[test]
    fn a_row_under_its_lists_column_headers_is_not_read() {
        // File Explorer after a scroll: the row that had the focus stays in
        // the tree, called on screen, placed under the column headers.
        let row = |name: &str, y| {
            fake(
                control::LIST_ITEM,
                name,
                [300, y, 600, 24],
                vec![fake(control::EDIT, "Name", [300, y, 200, 24], vec![])],
            )
        };
        let list = fake(
            LIST,
            "Items View",
            [300, 170, 600, 400],
            vec![
                fake(
                    control::HEADER,
                    "Header",
                    [300, 170, 600, 26],
                    vec![fake(control::SPLIT_BUTTON, "Name", [300, 170, 200, 26], vec![])],
                ),
                row("jm-file-000", 171),
                row("jm-file-127", 196),
                row("jm-file-128", 220),
            ],
        );
        let (e, _, _) = read_fake(&fake(control::WINDOW, "Folder", [0, 0, 1280, 800], vec![list]));
        let rows = listed_rows(&e, [1280, 800]);
        assert!(!rows.iter().any(|r| r.contains("jm-file-000")), "{rows:?}");
        assert!(rows.iter().any(|r| r.contains("jm-file-127")), "{rows:?}");
        assert!(rows.iter().any(|r| r.contains("jm-file-128")), "{rows:?}");
        assert!(rows.iter().any(|r| r == "button Name"), "{rows:?}");
        assert!(under_header([300, 171, 600, 24], &[[300, 170, 600, 26]]));
        assert!(!under_header([300, 196, 600, 24], &[[300, 170, 600, 26]]));
        assert!(!under_header([1000, 171, 100, 24], &[[300, 170, 600, 26]]));
    }

    #[test]
    fn a_revealed_row_under_column_headers_scrolls_up_one_line() {
        let list = [300, 170, 600, 400];
        let under = [300, 171, 600, 24];
        // Inside the list bounds, so side_of is None, but covered by the header:
        // scroll up one line to push the row below the header bar.
        assert_eq!(reveal_step(under, list, true, true, false), Some(RevealStep::LineUp));
        assert_eq!(reveal_step(under, list, true, false, true), None);
        // Not covered and inside the list: no scroll needed.
        assert_eq!(reveal_step([300, 220, 600, 24], list, false, true, true), None);
        // Outside the list: page in each direction.
        assert_eq!(reveal_step([300, 620, 600, 24], list, false, true, false), Some(RevealStep::PageDown));
        assert_eq!(reveal_step([300, 100, 600, 24], list, false, true, false), Some(RevealStep::PageUp));
        assert_eq!(reveal_step([950, 220, 100, 24], list, false, false, true), Some(RevealStep::PageRight));
        assert_eq!(reveal_step([100, 220, 100, 24], list, false, false, true), Some(RevealStep::PageLeft));
    }

    #[test]
    fn a_root_and_an_element_that_cannot_say_are_read_as_before() {
        let buttons = vec![
            Fake {
                offscreen: None,
                ..fake(control::BUTTON, "Cannot say", [10, 10, 80, 30], vec![])
            },
            fake(control::BUTTON, "Shown", [10, 50, 80, 30], vec![]),
            out(fake(control::BUTTON, "Scrolled away", [10, -40, 80, 30], vec![])),
        ];
        // A root is kept whatever it says of itself.
        let window = Fake {
            offscreen: Some(true),
            ..fake(control::WINDOW, "Window", [0, 0, 400, 300], buttons)
        };
        let (e, budget, _) = read_fake(&window);
        assert_eq!(listed_rows(&e, [400, 300]), ["button Cannot say", "button Shown"]);
        assert_eq!(budget, Budget { kept: 3, seen: 4 });
        // With nothing in view under it, a root is kept alone: also a root
        // with no box (it bounds nothing, so a line under it is what is dropped).
        for (window, button) in [([0, 0, 400, 300], [10, -40, 80, 30]), ([0, 0, 0, 0], [10, 0, 80, 1])] {
            let away = fake(control::BUTTON, "Scrolled away", button, vec![]);
            let (e, budget, _) = read_fake(&out(fake(control::WINDOW, "Window", window, vec![away])));
            assert!(e.children.is_empty());
            assert_eq!(budget, Budget { kept: 1, seen: 2 });
        }
    }

    #[test]
    fn what_is_under_a_password_field_is_still_told_so() {
        // `reads_value` never reads a value under a password element: also
        // when that element is out of view and kept for what is under it.
        let vault = Fake {
            password: true,
            offscreen: Some(true),
            ..fake(
                GROUP,
                "Vault",
                [0, 0, 0, 0],
                vec![fake(
                    control::EDIT,
                    "Pin",
                    [10, 10, 80, 30],
                    vec![fake(control::TEXT, "Hint", [10, 10, 80, 30], vec![])],
                )],
            )
        };
        let window = fake(
            control::WINDOW,
            "Window",
            [0, 0, 400, 300],
            vec![vault, fake(control::EDIT, "Name", [10, 50, 80, 30], vec![])],
        );
        let (e, _, under) = read_fake(&window);
        assert_eq!(under, ["Hint", "Pin"]);
        assert_eq!(listed_rows(&e, [400, 300]), ["field Name"]);
    }

    #[test]
    fn a_read_ends_at_what_it_keeps_or_looks_at() {
        let buttons = |n: usize, y: i64| -> Vec<Fake> {
            (0..n)
                .map(|i| fake(control::BUTTON, &format!("Button {i}"), [0, y, 10, 10], vec![]))
                .collect()
        };
        // All in view: MAX_NODES are kept, as before.
        let wide = fake(control::WINDOW, "Wide", [0, 0, 10, 10], buttons(MAX_NODES + 500, 0));
        let (e, budget, _) = read_fake(&wide);
        assert_eq!(e.children.len(), MAX_NODES - 1);
        assert_eq!(
            budget,
            Budget {
                kept: MAX_NODES,
                seen: MAX_NODES
            }
        );
        // With one slot left, a pinned button and its hidden parent cannot
        // both fit. The next visible sibling can still use that slot.
        let mut children = buttons(MAX_NODES - 2, 0);
        children.push(Fake {
            offscreen: Some(true),
            ..fake(GROUP, "Scrolled", [0, -100, 10, 10], buttons(1, 0))
        });
        children.push(fake(control::BUTTON, "Last", [0, 0, 10, 10], vec![]));
        let (e, budget, _) = read_fake(&fake(control::WINDOW, "Full", [0, 0, 10, 10], children));
        assert_eq!(budget.kept, MAX_NODES);
        assert_eq!(e.children.last().unwrap().name, "Last");
        // All out of view: the read ends at MAX_SEEN, before the button after them.
        let mut children: Vec<Fake> = buttons(MAX_SEEN, -100).into_iter().map(out).collect();
        children.push(fake(control::BUTTON, "Last", [0, 0, 10, 10], vec![]));
        let (e, budget, _) = read_fake(&fake(control::WINDOW, "Long", [0, 0, 10, 10], children));
        assert!(e.children.is_empty());
        assert_eq!(
            budget,
            Budget {
                kept: 1,
                seen: MAX_SEEN
            }
        );
        // Deeper than MAX_DEPTH: cut there, as before.
        let mut deep = fake(GROUP, "Deepest", [0, 0, 10, 10], vec![]);
        for _ in 0..MAX_DEPTH + 5 {
            deep = fake(GROUP, "Group", [0, 0, 10, 10], vec![deep]);
        }
        assert_eq!(read_fake(&deep).1.kept, MAX_DEPTH + 1);
    }

    /// One read of a window that notes what is out of view: the tree as
    /// `read_fake` gives it, and what was noted (side and name, nearest
    /// first).
    fn read_noting(root: &Fake) -> (UiaElement, Budget, Vec<(Side, String)>) {
        let mut budget = Budget::default();
        let mut found = OutOfViewFound::new(MAX_OUT_OF_VIEW);
        let e = read_subtree_noting(
            &root,
            &mut budget,
            &mut |e: &&Fake, _| UiaElement {
                control_type: e.control_type,
                name: e.name.clone(),
                is_enabled: true,
                is_password: e.password,
                process_id: 10,
                rect: e.rect,
                ..Default::default()
            },
            &mut found,
        )
        .expect("a window's root is always kept");
        let noted = found.into_found().into_iter().map(|(side, e)| (side, label(&e))).collect();
        (e, budget, noted)
    }

    /// A page of `n` links "Entry i", 30 pixels apart from `top`, in a
    /// browser window 800 high whose page shows from y 90.
    fn long_page(n: i64, top: i64) -> Fake {
        let entries = (0..n)
            .map(|i| {
                let rect = [20, top + 30 * i, 200, 20];
                let link = fake(control::HYPERLINK, &format!("Entry {i}"), rect, vec![]);
                if rect[1] + 10 < 90 || rect[1] + 10 >= 800 { out(link) } else { link }
            })
            .collect();
        fake(
            control::WINDOW,
            "Example - Browser",
            [0, 0, 1280, 800],
            vec![
                fake(control::BUTTON, "Back", [8, 40, 32, 32], vec![]),
                fake(control::DOCUMENT, "Example", [0, 90, 1280, 710], entries),
            ],
        )
    }

    #[test]
    fn a_read_that_is_not_asked_notes_nothing_and_asks_nothing_more() {
        let page = long_page(200, -1000);
        let before = noting_asked();
        let (e, budget, _) = read_fake(&page);
        assert_eq!(noting_asked(), before, "a plain read asks no element more than before");
        // The same tree, and the same use of its bounds, as a read that notes.
        let (noted, noted_budget, found) = read_noting(&page);
        assert_eq!(format!("{e:?}"), format!("{noted:?}"));
        assert_eq!(budget, noted_budget);
        assert!(!found.is_empty());
        let shown = listed_rows(&e, [1280, 800]);
        assert_eq!(shown.first().map(String::as_str), Some("button Back"));
        assert!(shown.iter().all(|r| !r.starts_with("link ") || r.starts_with("link Entry ")));
    }

    #[test]
    fn what_is_scrolled_away_is_noted_nearest_first_with_its_side_and_capped() {
        // Entries 0 to 35 are above the page's view, 60 and on below it.
        let (e, _, noted) = read_noting(&long_page(400, -1000));
        let rows = listed_rows(&e, [1280, 800]);
        assert!(rows.contains(&"link Entry 36".to_string()) && !rows.contains(&"link Entry 35".to_string()));
        assert_eq!(noted.len(), MAX_OUT_OF_VIEW);
        // Nearest first, each side in its own order.
        assert_eq!(noted[0], (Side::Below, "Entry 60".to_string()));
        assert_eq!(noted[1], (Side::Above, "Entry 35".to_string()));
        let below: Vec<&str> = noted.iter().filter(|(s, _)| *s == Side::Below).map(|(_, n)| n.as_str()).collect();
        assert_eq!(below[..3], ["Entry 60", "Entry 61", "Entry 62"]);
        let above: Vec<&str> = noted.iter().filter(|(s, _)| *s == Side::Above).map(|(_, n)| n.as_str()).collect();
        assert_eq!(above[..3], ["Entry 35", "Entry 34", "Entry 33"]);
        // A cap of 0 keeps nothing, a short page everything.
        let mut none = OutOfViewFound::new(0);
        none.offer(1, Side::Below, ());
        assert!(none.is_empty());
        let (_, _, few) = read_noting(&long_page(30, -100));
        assert_eq!(few.len(), 6, "{few:?}");
    }

    #[test]
    fn a_long_list_scrolled_to_its_end_notes_the_rows_just_above_it() {
        let rows = (0..4000i64)
            .map(|i| {
                let (name, rect) = (format!("Row {i}"), [20, 100 + (i - 3990) * 20, 300, 20]);
                let row = fake(control::LIST_ITEM, "", rect, vec![fake(control::TEXT, &name, rect, vec![])]);
                if i < 3990 { out(row) } else { row }
            })
            .collect();
        let list = Fake {
            scrollable: true,
            ..fake(LIST, "Items", [20, 100, 300, 200], rows)
        };
        let window = fake(control::WINDOW, "Picker", [0, 0, 1280, 800], vec![list]);
        let (_, plain, _) = read_fake(&window);
        let (_, budget, noted) = read_noting(&window);
        assert_eq!(budget, plain, "noting keeps the read's bounds");
        assert_eq!(noted.len(), MAX_OUT_OF_VIEW);
        // A row with no name of its own is named by its text.
        assert_eq!(noted[0], (Side::Above, "Row 3989".to_string()));
        assert_eq!(noted[MAX_OUT_OF_VIEW - 1], (Side::Above, format!("Row {}", 3990 - MAX_OUT_OF_VIEW)));
    }

    #[test]
    fn out_of_view_notes_keep_the_privacy_rules_and_skip_what_is_closed() {
        let below = |control_type, name: &str, y| out(fake(control_type, name, [20, y, 200, 20], vec![]));
        let mut secret = below(control::EDIT, "Password", 900);
        secret.password = true;
        let vault = Fake {
            password: true,
            ..out(fake(GROUP, "Vault", [0, 950, 400, 100], vec![below(control::BUTTON, "Reveal", 960)]))
        };
        let unnamed = out(fake(control::LIST_ITEM, "", [20, 1000, 200, 20], vec![]));
        let combo = fake(
            control::COMBO_BOX,
            "Country",
            [20, 300, 200, 24],
            vec![out(fake(
                LIST,
                "Countries",
                [20, 324, 200, 400],
                vec![below(control::LIST_ITEM, "Albania", 900)],
            ))],
        );
        let page = fake(
            control::DOCUMENT,
            "Example",
            [0, 90, 1280, 710],
            vec![
                combo,
                secret,
                vault,
                unnamed,
                below(control::TEXT, "Footer text", 1100),
                below(control::BUTTON, "Zebra settings", 1200),
            ],
        );
        // A pane that does not scroll: what is beyond it is not noted.
        let pane = fake(GROUP, "Pane", [900, 90, 300, 300], vec![below(control::BUTTON, "Clipped", 500)]);
        let window = fake(control::WINDOW, "Example - Browser", [0, 0, 1280, 800], vec![page, pane]);
        let (_, _, noted) = read_noting(&window);
        assert_eq!(noted, [(Side::Below, "Zebra settings".to_string())]);
    }

    #[test]
    fn a_revealed_element_shows_only_when_not_offscreen_sized_and_on_the_frame() {
        assert!(revealed(false, [20, 420, 300, 24], [1280, 800]));
        assert!(!revealed(true, [20, 420, 300, 24], [1280, 800]), "still called offscreen");
        assert!(!revealed(false, [20, 1400, 300, 24], [1280, 800]), "below the frame");
        assert!(!revealed(false, [20, -100, 300, 24], [1280, 800]), "above the frame");
        assert!(!revealed(false, [20, 420, 1, 24], [1280, 800]), "no size");
    }

    #[test]
    fn a_side_is_told_by_the_centre_of_the_box() {
        let view = [0, 100, 400, 300];
        assert_eq!(side_of([10, 0, 10, 20], view), Some((Side::Above, 90)));
        assert_eq!(side_of([10, 395, 10, 20], view), Some((Side::Below, 6)));
        assert_eq!(side_of([-50, 200, 10, 20], view), Some((Side::Left, 45)));
        assert_eq!(side_of([500, 200, 10, 20], view), Some((Side::Right, 106)));
        assert_eq!(side_of([10, 200, 10, 20], view), None);
    }

    /// A list of names; "secret" stands for a password field.
    struct Names(Vec<&'static str>);

    impl ItemList for Names {
        type Item = usize;
        fn next_item(&self, after: Option<&usize>) -> Option<usize> {
            let i = after.map_or(0, |a| a + 1);
            (i < self.0.len()).then_some(i)
        }
        fn item_name(&self, item: &usize) -> Option<String> {
            let n = self.0[*item];
            (n != "secret").then(|| n.to_string())
        }
    }

    #[test]
    fn a_walk_names_the_items_of_each_list_in_turn_a_step_at_a_time() {
        let mut walk = ItemWalk::new(vec![
            Names(vec!["Desktop", "Downloads"]),
            Names(vec![]),
            Names(vec!["a.txt", "secret", "", "b.txt", "c.txt"]),
        ]);
        assert_eq!(walk.step(3).unwrap(), ["Desktop", "Downloads", "a.txt"]);
        // An unnamed or password item counts as walked and is never named.
        assert_eq!(walk.step(3).unwrap(), ["b.txt"]);
        assert_eq!(walk.step(3).unwrap(), ["c.txt"]);
        assert_eq!(walk.step(3), None);
        assert_eq!(ItemWalk::<Names>::new(Vec::new()).step(5), None);
    }
}
