//! UI Automation on the bound target only: ElementFromHandleBuildCache on each
//! of the target's top-level windows with one cache request (control view,
//! subtree), then `uia::to_ax`. Without a bound target (the whole desktop),
//! the same read of the windows `desktop::plan` picks: the window in front
//! and the taskbar. Field values are read afterwards for plain
//! text fields only; a password field, and anything under one, is never read.
//! What is scrolled or collapsed out of view is not kept (`uia::read_subtree`).
//! Only for an `ax.query` that asks is it noted (`uia::read_subtree_noting`,
//! with a cache request that also holds whether a list scrolls), and one
//! such element is scrolled into view by `reveal`: ScrollItemPattern, else
//! the ScrollPattern of the nearest list or page above it that scrolls.
//! A list that makes its items only when scrolled to (File Explorer's) has
//! nothing out of view to read: `find_item` asks it for an item by name
//! (ItemContainerPattern), makes it (VirtualizedItemPattern) and scrolls it
//! into view (ScrollItemPattern), and `item_names` walks its items' names.
//!
//! A Store app is read from its CoreWindow (winlist::owner), never from the
//! frame host that draws every Store app.
//!
//! Acting never touches the pointer: InvokePattern, TogglePattern,
//! SelectionItemPattern, ExpandCollapsePattern, ValuePattern.SetValue and
//! SetFocus on the element the session picked from the table, and as the last
//! press choice LegacyIAccessible DoDefaultAction (classic Win32 controls with
//! none of those patterns). One action is chosen in `uia::plan_act`; never a
//! password field.

use std::time::{Duration, Instant};

use freefall_client_core::backend::{
    Accessibility, AxAction, DesktopRoot, DesktopTree, Focus, FrontFocus, OutOfView, Reveal,
};
use freefall_client_core::plan::PlannedEvent;
use freefall_client_core::privacy::{AxNode, MAX_OUT_OF_VIEW, TargetBinding};
use freefall_client_core::protocol::AxElement;
use windows::Win32::Foundation::{HWND, LPARAM, WPARAM};
use windows::Win32::System::Com::{CLSCTX_INPROC_SERVER, CoCreateInstance};
use windows::Win32::System::Variant::{VARIANT, VT_BOOL, VariantClear};
use windows::Win32::UI::Accessibility::{
    CUIAutomation8, IUIAutomation, IUIAutomation2, IUIAutomationCacheRequest, IUIAutomationElement,
    IUIAutomationExpandCollapsePattern, IUIAutomationItemContainerPattern, IUIAutomationVirtualizedItemPattern,
    IUIAutomationInvokePattern, IUIAutomationLegacyIAccessiblePattern, IUIAutomationScrollItemPattern,
    IUIAutomationScrollPattern, IUIAutomationSelectionItemPattern,
    IUIAutomationTextPattern, IUIAutomationTogglePattern, IUIAutomationValuePattern, UIA_TextPatternId,
    ScrollAmount_LargeDecrement, ScrollAmount_LargeIncrement, ScrollAmount_NoAmount, ScrollAmount_SmallDecrement,
    TreeScope_Children, TreeScope_Descendants, TreeScope_Subtree, UIA_IsScrollPatternAvailablePropertyId,
    UIA_ScrollItemPatternId, UIA_ScrollPatternId,
    UIA_AutomationIdPropertyId, UIA_BoundingRectanglePropertyId, UIA_ControlTypePropertyId,
    UIA_ExpandCollapsePatternId, UIA_HelpTextPropertyId, UIA_InvokePatternId, UIA_IsEnabledPropertyId,
    UIA_IsOffscreenPropertyId, UIA_IsPasswordPropertyId, UIA_LegacyIAccessiblePatternId, UIA_NamePropertyId,
    UIA_NativeWindowHandlePropertyId, UIA_PROPERTY_ID, UIA_ProcessIdPropertyId, UIA_SelectionItemPatternId,
    UIA_TogglePatternId, UIA_ValuePatternId, UIA_WindowIsModalPropertyId, UIA_ClassNamePropertyId,
    UIA_IsDialogPropertyId, UIA_IsItemContainerPatternAvailablePropertyId, UIA_ItemContainerPatternId,
    UIA_VirtualizedItemPatternId, TreeScope_Element, UIA_E_TIMEOUT, UIA_AriaPropertiesPropertyId,
    ExpandCollapseState_Collapsed,
};
use windows::Win32::Graphics::Gdi::GetWindowRgnBox;
use windows::Win32::UI::WindowsAndMessaging::{
    CB_GETCOUNT, CB_GETCURSEL, CB_GETLBTEXT, CB_GETLBTEXTLEN, CB_SETCURSEL, CBN_SELCHANGE, CBN_SELENDOK,
    GW_CHILD, GetDlgCtrlID, GetParent, WM_COMMAND,
    GA_ROOTOWNER, GW_OWNER, GWL_EXSTYLE, GWL_STYLE, GetAncestor, GetForegroundWindow, GetWindow, GetWindowDisplayAffinity, GetWindowLongW, IsHungAppWindow, IsWindow, SMTO_ABORTIFHUNG,
    SendMessageTimeoutW, WM_GETTEXTLENGTH, WS_CAPTION, WS_EX_LAYERED,
    WS_EX_NOREDIRECTIONBITMAP, WS_EX_TRANSPARENT,
};
use windows::core::{BSTR, Interface};

use super::probe;
use crate::background::{self, Msg};
use crate::desktop;
use crate::mask::{self, FocusedRead, ScanKey};
use crate::sites::{self, Shown};
use crate::uia::{self, FocusNode, Patterns, UiaAct, UiaElement, property};
use crate::winlist;

// The pure module's ids are the SDK's: checked when this compiles for Windows.
const _: () = {
    assert!(UIA_BoundingRectanglePropertyId.0 == property::BOUNDING_RECTANGLE);
    assert!(UIA_ProcessIdPropertyId.0 == property::PROCESS_ID);
    assert!(UIA_ControlTypePropertyId.0 == property::CONTROL_TYPE);
    assert!(UIA_NamePropertyId.0 == property::NAME);
    assert!(UIA_IsEnabledPropertyId.0 == property::IS_ENABLED);
    assert!(UIA_AutomationIdPropertyId.0 == property::AUTOMATION_ID);
    assert!(UIA_HelpTextPropertyId.0 == property::HELP_TEXT);
    assert!(UIA_IsPasswordPropertyId.0 == property::IS_PASSWORD);
    assert!(UIA_WindowIsModalPropertyId.0 == property::WINDOW_IS_MODAL);
    assert!(UIA_NativeWindowHandlePropertyId.0 == property::NATIVE_WINDOW_HANDLE);
    assert!(UIA_IsOffscreenPropertyId.0 == property::IS_OFFSCREEN);
    assert!(UIA_ClassNamePropertyId.0 == property::CLASS_NAME);
    assert!(UIA_IsDialogPropertyId.0 == uia::IS_DIALOG);
    assert!(UIA_IsScrollPatternAvailablePropertyId.0 == property::IS_SCROLL_PATTERN_AVAILABLE);
};

/// How long a list box is given to show its options, or that it took one.
const LIST_WAIT: Duration = Duration::from_secs(1);

fn err(what: &'static str) -> impl Fn(windows::core::Error) -> String {
    move |e| format!("uia: {what}: {e}")
}

/// A cached element of the target, as `uia::read_subtree` walks it.
#[derive(Clone)]
struct CachedElement(IUIAutomationElement);

impl uia::Cached for CachedElement {
    fn is_offscreen(&self) -> Option<bool> {
        // SAFETY: a cached read on an element from this thread's UIA client.
        unsafe { self.0.CachedIsOffscreen() }.ok().map(|b| b.as_bool())
    }

    fn is_password(&self) -> bool {
        // SAFETY: as above.
        unsafe { self.0.CachedIsPassword() }
            .map(|b| b.as_bool())
            .unwrap_or(true) // unknown: treat as secret
    }

    fn rect(&self) -> [i64; 4] {
        // SAFETY: as above.
        let r = unsafe { self.0.CachedBoundingRectangle() }.unwrap_or_default();
        [
            r.left as i64,
            r.top as i64,
            (r.right - r.left) as i64,
            (r.bottom - r.top) as i64,
        ]
    }

    fn children(&self) -> impl Iterator<Item = Self> {
        // SAFETY: as above; the list is the element's cached children.
        let list = unsafe { self.0.GetCachedChildren() }.ok();
        let n = list.as_ref().and_then(|l| unsafe { l.Length() }.ok()).unwrap_or(0);
        (0..n).filter_map(move |i| unsafe { list.as_ref()?.GetElement(i) }.ok().map(CachedElement))
    }

    fn control_type(&self) -> i32 {
        // SAFETY: as above.
        unsafe { self.0.CachedControlType() }.map(|c| c.0).unwrap_or(0)
    }

    fn name(&self) -> String {
        // SAFETY: as above.
        unsafe { self.0.CachedName() }.map(|s| s.to_string()).unwrap_or_default()
    }

    fn scrollable(&self) -> bool {
        // SAFETY: as above; only the noting cache request holds it, and
        // one that is not cached reads as "does not scroll".
        unsafe { self.0.GetCachedPropertyValue(UIA_IsScrollPatternAvailablePropertyId) }
            .ok()
            .and_then(|v| bool::try_from(&v).ok())
            .unwrap_or(false)
    }
}

pub struct WinAx {
    /// Background mode (#747): focus-stealing UIA actions are refused.
    background: bool,
    uia: IUIAutomation,
    cache: IUIAutomationCacheRequest,
    /// `cache` and whether a list scrolls, for a read that notes what is
    /// out of view; the reads for frames keep the smaller request.
    cache_noting: IUIAutomationCacheRequest,
    /// The next reads note what is out of view (`note_out_of_view`).
    noting: bool,
    /// What the last read noted out of view, rects in frame pixels,
    /// nearest first; their live elements are in `store` too.
    hidden: Vec<(UiaElement, uia::Side)>,
    /// The element of the last read whose reveal already asked
    /// ScrollItemPattern: the next steps use the list's scroll pattern.
    scroll_item_tried: Option<usize>,
    /// The process whose windows are being read (`read_windows`), and
    /// which other processes drew inside them as helpers
    /// (`uia::drawing_helper`), asked once each.
    reading: Option<u32>,
    helpers: std::collections::HashMap<u32, bool>,
    /// Live elements of the last read, indexed by `UiaElement::handle`.
    store: Vec<IUIAutomationElement>,
    /// The top-level elements of the last read's bound target, or of the
    /// window in front on the whole desktop (never the taskbar's): where
    /// `find_item` looks for lists.
    roots: Vec<(u32, IUIAutomationElement)>,
    /// The item `find_item` found, made and read; its live element is in
    /// `store`. `reveal` takes it as one of `hidden`.
    item: Option<UiaElement>,
    /// After a `find_item` that found nothing: the walk of those lists.
    walk: Option<(TargetBinding, uia::ItemWalk<ItemList>)>,
    last: Vec<UiaElement>,
    /// The last scan for password fields: when, under which key, the rects.
    secure_scan: Option<(Instant, ScanKey, Vec<[f64; 4]>)>,
    /// The whole desktop: programs never read (`--exclude-app`), and this
    /// app's own process (`--ui-pid`, 0: none).
    excluded: Vec<String>,
    /// Websites that are never shared (`--exclude-site`).
    sites: Vec<String>,
    ui_pid: u32,
}

/// Does a picture of the screen show this window and nothing of what is
/// behind it? Not one that lets things through, has a shape of its own, or is
/// left out of pictures, as this app's own windows can be.
fn covers(hwnd: isize) -> bool {
    let h = probe::hwnd(hwnd);
    let mut affinity = 0u32;
    let mut shape = windows::Win32::Foundation::RECT::default();
    // SAFETY: reads of one window into locals; a stale handle fails or reads 0.
    unsafe {
        let (style, ex) = (GetWindowLongW(h, GWL_STYLE) as u32, GetWindowLongW(h, GWL_EXSTYLE) as u32);
        style & WS_CAPTION.0 == WS_CAPTION.0
            && ex & (WS_EX_LAYERED.0 | WS_EX_TRANSPARENT.0 | WS_EX_NOREDIRECTIONBITMAP.0) == 0
            && GetWindowDisplayAffinity(h, &mut affinity).is_ok()
            && affinity == 0
            && GetWindowRgnBox(h, &mut shape).0 == 0
    }
}

impl WinAx {
    pub fn new(background: bool) -> Result<WinAx, String> {
        // SAFETY: COM is initialized (MTA) by win::init.
        unsafe {
            // CUIAutomation8 gives IUIAutomation2, which takes time limits:
            // a hung target app holds a call for seconds, not 20 s
            // (review_7 d50bdaa3, upstream pull request 1782).
            let uia2: IUIAutomation2 =
                CoCreateInstance(&CUIAutomation8, None, CLSCTX_INPROC_SERVER).map_err(err("CUIAutomation8"))?;
            // A refused limit leaves Windows' own 20 s in place, as before:
            // that is slower with a hung app, and still better than no client.
            let _ = uia2.SetConnectionTimeout(uia::CONNECTION_TIMEOUT_MS);
            let _ = uia2.SetTransactionTimeout(uia::TRANSACTION_TIMEOUT_MS);
            let uia: IUIAutomation = uia2.cast().map_err(err("IUIAutomation"))?;
            let cache = uia.CreateCacheRequest().map_err(err("cache request"))?;
            for id in property::CACHED {
                cache.AddProperty(UIA_PROPERTY_ID(id)).map_err(err("cache property"))?;
            }
            for id in property::DIALOG {
                // An older system refuses IsDialog: the others still tell a dialog.
                let _ = cache.AddProperty(UIA_PROPERTY_ID(id));
            }
            cache.SetTreeScope(TreeScope_Subtree).map_err(err("tree scope"))?;
            cache
                .SetTreeFilter(&uia.ControlViewCondition().map_err(err("control view"))?)
                .map_err(err("tree filter"))?;
            let cache_noting = cache.Clone().map_err(err("cache request"))?;
            // An older system that refuses it: no list scrolls, and only a
            // page (a Document) is taken for one.
            let _ = cache_noting.AddProperty(UIA_IsScrollPatternAvailablePropertyId);
            Ok(WinAx {
                background,
                uia,
                cache,
                cache_noting,
                noting: false,
                hidden: Vec::new(),
                scroll_item_tried: None,
                reading: None,
                helpers: std::collections::HashMap::new(),
                store: Vec::new(),
                roots: Vec::new(),
                item: None,
                walk: None,
                last: Vec::new(),
                secure_scan: None,
                excluded: Vec::new(),
                sites: Vec::new(),
                ui_pid: 0,
            })
        }
    }

    /// On the whole desktop, never read these programs' windows nor this
    /// app's own (`desktop::plan`).
    pub fn desktop_scope(mut self, excluded: &[String], ui_pid: u32) -> WinAx {
        self.excluded = excluded.to_vec();
        self.ui_pid = ui_pid;
        self
    }

    /// Hold everything while a browser shows one of `sites` (`crate::sites`).
    pub fn never_sharing(mut self, sites: &[String]) -> WinAx {
        self.sites = sites.to_vec();
        self
    }

    /// What one browser window says about its page: the address bar and the
    /// address of each page, read live. It goes down through the panes and
    /// bars of the browser's own window, never into a page. A part that
    /// cannot be read makes the window unknown.
    fn shown(&self, hwnd: isize, class: &str) -> Shown {
        // SAFETY: GetWindow only reads a window handle; an error means no owner.
        let owned = unsafe { GetWindow(probe::hwnd(hwnd), GW_OWNER) }.is_ok_and(|o| !o.is_invalid());
        let mut out = Shown::default();
        // A page that is being opened, or a button that went away while this
        // read, is there a moment later: one more look before anything holds.
        for _ in 0..2 {
            out = self.look_at(hwnd, class);
            // The address bar's suggestions, a menu, a tip: a window of the
            // browser's window, which says itself what is open.
            out.main &= !owned;
            if !out.main || !(out.partial || out.pages.is_empty()) {
                break;
            }
        }
        out
    }

    fn look_at(&self, hwnd: isize, class: &str) -> Shown {
        let mut out = Shown { main: sites::is_browser_window(class), partial: true, ..Shown::default() };
        // SAFETY: live reads on a window from this thread's UIA client, each
        // within its time limits; a window that hangs is not asked at all.
        unsafe {
            if IsHungAppWindow(probe::hwnd(hwnd)).as_bool() {
                return out;
            }
            let (Ok(root), Ok(walker)) = (self.uia.ElementFromHandle(probe::hwnd(hwnd)), self.uia.ControlViewWalker()) else {
                return out;
            };
            let value = |e: &IUIAutomationElement| {
                e.GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .and_then(|p| p.CurrentValue())
                    .ok()
                    .map(|v| v.to_string())
            };
            // The end of a row is an empty answer; anything else is a part not read.
            let one = |next: windows::core::Result<IUIAutomationElement>, all: &mut bool| {
                *all &= next.as_ref().err().is_none_or(|e| e.code().is_ok());
                next.ok()
            };
            let mut all = true;
            let mut waiting = std::collections::VecDeque::from([(root, 0)]);
            let mut looked = 0;
            while let Some((parent, depth)) = waiting.pop_front() {
                let mut next = one(walker.GetFirstChildElement(&parent), &mut all);
                while let Some(e) = next {
                    looked += 1;
                    if looked > sites::MOST_PARTS {
                        return out;
                    }
                    let kind = e.CurrentControlType().map(|c| c.0).unwrap_or(0);
                    if kind == uia::control::DOCUMENT {
                        // Firefox keeps the pages of tabs behind, off the screen.
                        let behind = class == sites::FIREFOX_WINDOW && e.CurrentIsOffscreen().is_ok_and(|b| b.as_bool());
                        if !behind {
                            out.pages.push(value(&e).unwrap_or_default());
                        }
                    } else if kind == uia::control::EDIT
                        && sites::is_address_bar(
                            &e.CurrentClassName().map(|s| s.to_string()).unwrap_or_default(),
                            &e.CurrentAutomationId().map(|s| s.to_string()).unwrap_or_default(),
                        )
                    {
                        out.typing |= e.CurrentHasKeyboardFocus().map(|b| b.as_bool()).unwrap_or(true);
                        out.bar = value(&e).or(out.bar);
                    } else if sites::may_hold_a_page(kind) {
                        if depth >= sites::MOST_DEPTH {
                            return out;
                        }
                        waiting.push_back((e.clone(), depth + 1));
                    }
                    next = one(walker.GetNextSiblingElement(&e), &mut all);
                }
            }
            out.partial = !all;
        }
        out
    }

    /// A program that browses, whose windows are not blacked out anyway. One
    /// whose path cannot be read counts when its window looks like one.
    fn browses(&self, pid: u32, class: &str) -> bool {
        match probe::image_path(pid) {
            Some(p) => sites::is_browser(&p) && !mask::is_excluded(&p, &self.excluded),
            None => sites::is_browser_window(class),
        }
    }

    /// Read top-level windows of process `pid`, given bottom first as
    /// (window, UI Automation root), with one budget: each root's cached
    /// subtree, rects mapped to the frame that shows `region` at `frame`.
    /// A window that closed meanwhile adds nothing; a window Windows calls
    /// not responding ends the read. Also says why a window that is still
    /// open could not be read (a busy app runs out the transaction time
    /// limit), with how long the read took, so the log tells it from an
    /// app that shows nothing yet.
    ///
    /// `note`: also note what is scrolled out of view, into `self.hidden`.
    /// `lists`: keep the roots read, for `find_item`.
    fn read_windows(
        &mut self,
        pid: u32,
        windows: &[(isize, isize)],
        region: [f64; 4],
        frame: [u32; 2],
        note: bool,
        lists: bool,
    ) -> Result<(Vec<UiaElement>, Option<String>), String> {
        let began = Instant::now();
        let mut budget = uia::Budget::default();
        let mut out = Vec::new();
        let mut missed = None;
        let mut found = note.then(|| uia::OutOfViewFound::new(MAX_OUT_OF_VIEW));
        self.reading = Some(pid);
        for (hwnd, root) in windows {
            if probe::pid_of(probe::hwnd(*root)) != pid {
                continue; // changed owner between the list and the read
            }
            // Windows already calls it "not responding": do not wait on it.
            // SAFETY: a plain query on a window handle.
            if unsafe { IsHungAppWindow(probe::hwnd(*root)) }.as_bool() {
                self.reading = None;
                return Err(format!("uia: {}", desktop::NOT_RESPONDING));
            }
            let cache = if note { &self.cache_noting } else { &self.cache };
            // SAFETY: a window of `pid`, checked just above.
            let element = match unsafe { self.uia.ElementFromHandleBuildCache(probe::hwnd(*root), cache) } {
                Ok(r) => r,
                Err(e) => {
                    // Closed between the list and the read: nothing to say.
                    // SAFETY: a plain query on a window handle.
                    if missed.is_none() && unsafe { IsWindow(Some(probe::hwnd(*root))) }.as_bool() {
                        // Out of time: said as not responding (desktop::front_unread).
                        let busy = if timed_out(&e) {
                            format!("{}: ", desktop::NOT_RESPONDING)
                        } else {
                            String::new()
                        };
                        missed = Some(format!(
                            "uia: {busy}no answer from a window after {} ms: {e}",
                            began.elapsed().as_millis()
                        ));
                    }
                    continue;
                }
            };
            if lists {
                self.roots.push((pid, element.clone()));
            }
            let mut read = |e: &CachedElement, under_password| self.read(e, under_password);
            let root = CachedElement(element);
            let kept = match found.as_mut() {
                Some(found) => uia::read_subtree_noting(&root, &mut budget, &mut read, found),
                None => uia::read_subtree(&root, false, 0, None, &mut budget, &mut read),
            };
            if let Some(mut e) = kept {
                // For uia::layer: a popup menu is a top-level window of its own,
                // and a dialog of another window has that window as its owner.
                e.top_level = true;
                // SAFETY: a top-level window handle; GetWindow only reads it.
                e.owned = unsafe { GetWindow(probe::hwnd(*hwnd), GW_OWNER) }.is_ok_and(|o| !o.is_invalid());
                map_rects(&mut e, region, frame);
                out.push(e);
            }
        }
        // An owned dialog can also be listed under its owner: read it once.
        uia::drop_nested_windows(&mut out);
        // What is out of view is read last, without its value or state,
        // and only the nearest few: a long list costs no more than those.
        for (side, e) in found.map(uia::OutOfViewFound::into_found).unwrap_or_default() {
            let mut u = self.read(&e, true);
            if u.name.trim().is_empty() {
                u.name = uia::label(&e);
            }
            map_rects(&mut u, region, frame);
            self.hidden.push((u, side));
        }
        self.reading = None;
        Ok((out, missed))
    }

    /// One cached element to the pure struct; its value read only when allowed.
    fn read(&mut self, e: &CachedElement, under_password: bool) -> UiaElement {
        let (is_password, rect) = (uia::Cached::is_password(e), uia::Cached::rect(e));
        let e = &e.0;
        // SAFETY: a cached read on an element from this thread's UIA client.
        let own_pid = unsafe { e.CachedProcessId() }.unwrap_or(0) as u32;
        let (helpers, excluded) = (&mut self.helpers, &self.excluded);
        let process_id = uia::counted_as(own_pid, self.reading, &mut |pid| {
            *helpers.entry(pid).or_insert_with(|| {
                probe::image_path(pid).is_some_and(|p| uia::drawing_helper(&p) && !mask::is_excluded(&p, excluded))
            })
        });
        // SAFETY: cached reads on an element from this thread's UIA client.
        unsafe {
            let control_type = e.CachedControlType().map(|c| c.0).unwrap_or(0); // unknown: "group", never listed as a control
            // WindowPattern.IsModal: a window that is not modal, or anything
            // that is not a window, reads false (the property's default).
            let is_modal = control_type == uia::control::WINDOW
                && e.GetCachedPropertyValue(UIA_WindowIsModalPropertyId)
                    .is_ok_and(|mut v| {
                        let inner = &v.Anonymous.Anonymous;
                        let modal = inner.vt == VT_BOOL && inner.Anonymous.boolVal.0 != 0;
                        let _ = VariantClear(&mut v);
                        modal
                    });
            let mut out = UiaElement {
                handle: self.store.len(),
                window: e.CachedNativeWindowHandle().map(|h| h.0 as isize).unwrap_or(0),
                control_type,
                name: e.CachedName().map(|s| s.to_string()).unwrap_or_default(),
                automation_id: e.CachedAutomationId().map(|s| s.to_string()).unwrap_or_default(),
                help_text: e.CachedHelpText().map(|s| s.to_string()).unwrap_or_default(),
                is_enabled: e.CachedIsEnabled().map(|b| b.as_bool()).unwrap_or(false),
                is_password,
                is_modal,
                class_name: e.CachedClassName().map(|s| s.to_string()).unwrap_or_default(),
                // Not cached (an older system) or not a boolean: not a dialog.
                is_dialog: e
                    .GetCachedPropertyValue(UIA_IsDialogPropertyId)
                    .ok()
                    .and_then(|v| bool::try_from(&v).ok())
                    .unwrap_or(false),
                process_id,
                // Screen rect for now; mapped to frame pixels by `tree`.
                rect,
                ..Default::default()
            };
            self.store.push(e.clone());
            if uia::reads_value(control_type, is_password, under_password)
                && let Ok(p) = e.GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                && let Ok(v) = p.CurrentValue()
            {
                out.value = Some(uia::clip_value(&v.to_string()));
            }
            // A document with no value (Windows 11 Notepad's text area): the
            // start of its own text, unless it is a web page. A framework id
            // that cannot be read is taken for a page, so nothing is read.
            if out.value.is_none()
                && uia::reads_text(control_type, is_password, under_password)
                && !e.CurrentFrameworkId().map(|f| uia::web_framework(&f.to_string())).unwrap_or(true)
                && let Ok(p) = e.GetCurrentPatternAs::<IUIAutomationTextPattern>(UIA_TextPatternId)
                && let Ok(r) = p.DocumentRange()
                && let Ok(t) = r.GetText(uia::MAX_VALUE_CHARS as i32)
            {
                let t = t.to_string();
                if !t.trim().is_empty() {
                    out.value = Some(uia::clip_value(&t));
                }
            }
            // On or off, for Guide's pointer and its follow-up (issue 9). A
            // failed read leaves the value out: unknown, never off.
            if uia::reads_state(control_type, is_password, under_password) {
                out.value = if control_type == uia::control::RADIO_BUTTON {
                    e.GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                        .and_then(|p| p.CurrentIsSelected())
                        .ok()
                        .map(|b| uia::selected_value(b.as_bool()))
                } else {
                    e.GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                        .and_then(|p| p.CurrentToggleState())
                        .ok()
                        .and_then(|t| uia::toggle_value(t.0))
                };
            }
            out
        }
    }

    fn patterns(e: &IUIAutomationElement) -> Patterns {
        // SAFETY: pattern queries on a live element; failures mean "not supported".
        unsafe {
            Patterns {
                invoke: e
                    .GetCurrentPatternAs::<IUIAutomationInvokePattern>(UIA_InvokePatternId)
                    .is_ok(),
                toggle: e
                    .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                    .is_ok(),
                selection_item: e
                    .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                    .is_ok(),
                expand_collapse: e
                    .GetCurrentPatternAs::<IUIAutomationExpandCollapsePattern>(UIA_ExpandCollapsePatternId)
                    .is_ok(),
                value: e
                    .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .is_ok(),
                default_action: e
                    .GetCurrentPatternAs::<IUIAutomationLegacyIAccessiblePattern>(UIA_LegacyIAccessiblePatternId)
                    .and_then(|p| p.CurrentDefaultAction())
                    .is_ok_and(|a| !a.is_empty()),
            }
        }
    }

    /// The focused element when it belongs to process `pid`: what Space or
    /// Return would press. Only elements of that process are read: the walk
    /// up stops at the first element of another process (the desktop, a
    /// Store app's frame).
    fn focus_in(&self, pid: u32) -> Option<Focus> {
        // SAFETY: live reads on elements from this thread's UIA client, of
        // process `pid` only.
        unsafe {
            let own = |e: &IUIAutomationElement| uia::is_targets(pid, e.CurrentProcessId().ok().map(|p| p as u32));
            let flag = |e: &IUIAutomationElement, id: i32| {
                e.GetCurrentPropertyValue(UIA_PROPERTY_ID(id))
                    .ok()
                    .and_then(|v| bool::try_from(&v).ok())
                    .unwrap_or(false)
            };
            let node = |e: &IUIAutomationElement| FocusNode {
                control_type: e.CurrentControlType().map(|c| c.0).unwrap_or(0),
                name: e.CurrentName().map(|s| s.to_string()).unwrap_or_default(),
                help_text: e.CurrentHelpText().map(|s| s.to_string()).unwrap_or_default(),
                class_name: e.CurrentClassName().map(|s| s.to_string()).unwrap_or_default(),
                is_password: e.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true), // unknown: treat as secret
                is_dialog: flag(e, uia::IS_DIALOG),
                has_text_pattern: flag(e, uia::IS_TEXT_PATTERN_AVAILABLE),
                ..Default::default()
            };
            let focused = self.uia.GetFocusedElement().ok()?;
            if !own(&focused) {
                return None;
            }
            let mut me = node(&focused);
            // Its id and whether it takes several lines: never read for a
            // password field. A classic edit window's style says; its
            // window is the focused element's own, so of the same process.
            if !me.is_password {
                me.automation_id = focused.CurrentAutomationId().map(|s| s.to_string()).unwrap_or_default();
                me.multiline = window_multiline(&focused, me.control_type);
            }
            let walker = self.uia.ControlViewWalker().ok()?;
            let mut above: Vec<IUIAutomationElement> = Vec::new();
            let mut parent = walker.GetParentElement(&focused).ok();
            while let Some(p) = parent {
                if !uia::walks_up(above.len(), own(&p)) {
                    break;
                }
                parent = walker.GetParentElement(&p).ok();
                above.push(p);
            }
            let nodes: Vec<FocusNode> = above.iter().map(node).collect();
            // The text in the dialog around it: its text elements, a bounded
            // read, never a password field's.
            let mut texts = Vec::new();
            if let Some(i) = uia::dialog_around(&nodes)
                && let Ok(is_text) = self
                    .uia
                    .CreatePropertyCondition(UIA_ControlTypePropertyId, &VARIANT::from(uia::control::TEXT))
                && let Ok(found) = above[i].FindAll(TreeScope_Descendants, &is_text)
            {
                for k in 0..found.Length().unwrap_or(0).min(uia::DIALOG_NODES as i32) {
                    if let Ok(t) = found.GetElement(k)
                        && own(&t)
                        && !t.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true)
                        && let Ok(name) = t.CurrentName()
                    {
                        texts.push(name.to_string());
                    }
                }
            }
            Some(uia::focus_report(&me, &nodes, &texts))
        }
    }
}

/// [`uia::multiline`] of a live element, from its own window's class and style.
fn window_multiline(e: &IUIAutomationElement, control_type: i32) -> Option<bool> {
    // SAFETY: plain reads on a live element and its window; no handle: no window of its own.
    unsafe {
        let window = e.CurrentNativeWindowHandle().ok().filter(|h| !h.is_invalid());
        let class = window.map(probe::class_name);
        let style = window.map(|h| GetWindowLongW(h, GWL_STYLE) as u32);
        uia::multiline(control_type, class.as_deref(), style)
    }
}

/// The element's own window, when it is one of the target that `takes`
/// messages, by its class and style.
fn own_window(e: &IUIAutomationElement, target: TargetBinding, takes: impl Fn(&str, u32) -> bool) -> Option<HWND> {
    // SAFETY: reads on a live element and its window; 0 means no window of its own.
    let (h, style) = unsafe {
        let h = e.CurrentNativeWindowHandle().ok()?;
        (h, GetWindowLongW(h, GWL_STYLE) as u32)
    };
    (!h.0.is_null()
        && probe::pid_of(h) == target.pid
        && probe::start_time(target.pid) == Some(target.start_time)
        && takes(&probe::class_name(h), style))
    .then_some(h)
}

/// One message, sent and waited for (so the text is in before the next
/// command runs), with a bound in case the app hangs.
fn send(h: HWND, msg: u32, wparam: usize, lparam: isize) -> Result<usize, String> {
    let mut out = 0usize;
    // SAFETY: to a window of the target, checked by the caller; plain values,
    // or a buffer of the caller's that is alive and large enough.
    let r = unsafe {
        SendMessageTimeoutW(
            h,
            msg,
            WPARAM(wparam),
            LPARAM(lparam),
            SMTO_ABORTIFHUNG,
            2000,
            Some(&mut out),
        )
    };
    if r.0 == 0 {
        return Err("uia: the control did not answer".into());
    }
    Ok(out)
}

/// Types `text` as SetValue would set it: over all of the text, or with the
/// caret at its end, then each character (Return and Tab as key messages, as
/// in background typing).
fn type_into(h: HWND, text: &str, replace: bool) -> Result<(), String> {
    const EM_SETSEL: u32 = 0x00B1;
    let end = send(h, WM_GETTEXTLENGTH, 0, 0)?;
    send(h, EM_SETSEL, if replace { 0 } else { end }, end as isize)?;
    for m in background::messages(&[PlannedEvent::Unicode { text: text.into() }])? {
        match m {
            Msg::Char { unit } => send(h, background::WM_CHAR, unit as usize, 1)?,
            Msg::Key { msg, vk } => send(h, msg, vk as usize, background::key_lparam(msg, 0, false))?,
            _ => return Err("bad_command: element text has no such key".into()),
        };
    }
    Ok(())
}

/// Chooses the option that reads as `want` in a classic combo box
/// ([`uia::chooses_by_message`]) and tells its parent as the box itself does.
/// Its list stays closed. Text that is no option goes into its text box, when
/// it has one.
fn choose_by_message(h: HWND, want: &str) -> Result<(), String> {
    let count = send(h, CB_GETCOUNT, 0, 0)? as i32;
    let mut options = Vec::new();
    for i in 0..count.clamp(0, 5_000) as usize {
        let len = send(h, CB_GETLBTEXTLEN, i, 0)? as i32;
        // Room to spare: the option may change between the two messages.
        let mut text = vec![0u16; len.max(0) as usize + 1_024];
        let n = send(h, CB_GETLBTEXT, i, text.as_mut_ptr() as isize)? as i32;
        options.push(String::from_utf16_lossy(&text[..(n.max(0) as usize).min(text.len())]));
    }
    let i = match uia::pick_option(&options, want) {
        Ok(i) => i,
        Err(no_option) => {
            // SAFETY: reads the box's own child window; an error means none.
            let edit = unsafe { GetWindow(h, GW_CHILD) }.ok();
            let edit = edit.filter(|e| uia::types_by_message(&probe::class_name(*e)));
            return type_into(edit.ok_or(no_option)?, want, true);
        }
    };
    if send(h, CB_GETCURSEL, 0, 0)? == i {
        return Ok(());
    }
    send(h, CB_SETCURSEL, i, 0)?;
    // SAFETY: reads who the box belongs to and its id there.
    let (parent, id) = unsafe { (GetParent(h), GetDlgCtrlID(h)) };
    if let Ok(parent) = parent {
        for told in [CBN_SELENDOK, CBN_SELCHANGE] {
            // An app that asks something about the choice answers late: the box says below what it holds.
            let _ = send(
                parent,
                WM_COMMAND,
                ((told as usize) << 16) | (id as usize & 0xFFFF),
                h.0 as isize,
            );
        }
    }
    if send(h, CB_GETCURSEL, 0, 0)? != i {
        return Err(uia::OPTION_NOT_KEPT.into());
    }
    Ok(())
}

fn map_rects(e: &mut UiaElement, region: [f64; 4], frame: [u32; 2]) {
    let r = e.rect;
    e.rect = uia::frame_rect([r[0] as f64, r[1] as f64, r[2] as f64, r[3] as f64], region, frame);
    for c in &mut e.children {
        map_rects(c, region, frame);
    }
}

/// The app did not answer within TRANSACTION_TIMEOUT_MS: asking on costs as much again.
fn timed_out(e: &windows::core::Error) -> bool {
    e.code().0 as u32 == UIA_E_TIMEOUT
}

/// Sets the value of a box that is also a list and says whether it shows
/// (None: the box refused it). A browser says a list box can be written, and
/// then drops what is written; another app may show it later.
fn set_value_shows(e: &IUIAutomationElement, value: &str) -> Result<Option<bool>, String> {
    // SAFETY: ValuePattern on a live, writable element of the target.
    unsafe {
        let p = e
            .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
            .map_err(err("value"))?;
        match p.SetValue(&BSTR::from(value)) {
            Err(e) if timed_out(&e) => return Err(err("set value")(e)),
            Err(_) => return Ok(None),
            Ok(()) => {}
        }
        within(LIST_WAIT, || match p.CurrentValue().map(|v| v.to_string()) {
            Ok(now) => uia::shows(&now, value).then_some(Ok(Some(true))),
            Err(e) => timed_out(&e).then(|| Err(err("value")(e))),
        })
        .unwrap_or(Ok(Some(false)))
    }
}

/// What `look` finds, asked again until it does or the time is up.
fn within<T>(wait: Duration, mut look: impl FnMut() -> Option<T>) -> Option<T> {
    let until = Instant::now() + wait;
    loop {
        match look() {
            None if Instant::now() < until => std::thread::sleep(Duration::from_millis(50)),
            found => return found,
        }
    }
}

impl WinAx {
    /// Chooses the option that reads as `want` in a list box, through its
    /// patterns alone. The list is opened only when the option does not show
    /// without, never in Background mode, and is closed again whatever came of
    /// it. After a call that ran out of time nothing but that closing is tried.
    fn choose(&self, list: &IUIAutomationElement, want: &str) -> Result<(), String> {
        // SAFETY: finds, reads and patterns on a live element of the target
        // and on the options in it.
        unsafe {
            let is_option = self
                .uia
                .CreatePropertyCondition(UIA_ControlTypePropertyId, &VARIANT::from(uia::control::LIST_ITEM))
                .map_err(err("options"))?;
            // Names and states come with the options, in one call to the app.
            let read = self.cache.Clone().map_err(err("cache request"))?;
            read.SetTreeScope(TreeScope_Element).map_err(err("tree scope"))?;
            let find = || -> Result<IUIAutomationElement, String> {
                let found = list
                    .FindAllBuildCache(TreeScope_Descendants, &is_option, &read)
                    .map_err(err("options"))?;
                let mut options: Vec<IUIAutomationElement> = (0..found.Length().unwrap_or(0))
                    .filter_map(|i| found.GetElement(i).ok())
                    .collect();
                options.retain(|o| o.CachedIsEnabled().is_ok_and(|b| b.as_bool()));
                if options.is_empty() && self.background {
                    return Err(uia::LIST_STAYS_SHUT.into());
                }
                let names: Vec<String> = options
                    .iter()
                    .map(|o| o.CachedName().map(|n| n.to_string()).unwrap_or_default())
                    .collect();
                Ok(options.swap_remove(uia::pick_option(&names, want)?))
            };
            let mut option = find();
            if let Err(e) = &option
                && (self.background || !e.starts_with("no_option: "))
            {
                return Err(e.clone());
            }
            let opens = list
                .GetCurrentPatternAs::<IUIAutomationExpandCollapsePattern>(UIA_ExpandCollapsePatternId)
                .ok();
            let asked_to_open = option.is_err() && opens.is_some();
            if asked_to_open && opens.as_ref().is_some_and(|p| p.Expand().is_ok()) {
                within(LIST_WAIT, || {
                    option = find();
                    (!matches!(&option, Err(e) if e.starts_with("no_option: "))).then_some(())
                });
            }
            let chosen = option.and_then(|o| {
                let Ok(p) = o.GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                else {
                    return o
                        .GetCurrentPatternAs::<IUIAutomationInvokePattern>(UIA_InvokePatternId)
                        .and_then(|p| p.Invoke())
                        .map_err(err("choose"));
                };
                match p.CurrentIsSelected() {
                    Ok(b) if b.as_bool() => return Ok(()),
                    Err(e) if timed_out(&e) => return Err(err("choose")(e)),
                    _ => p.Select().map_err(err("choose"))?,
                }
                // An option that is gone with its list cannot say; one that says no was not kept.
                within(LIST_WAIT, || match p.CurrentIsSelected() {
                    Ok(b) => b.as_bool().then_some(Ok(())),
                    Err(e) if timed_out(&e) => Some(Err(err("choose")(e))),
                    Err(_) => Some(Ok(())),
                })
                .unwrap_or_else(|| Err(uia::OPTION_NOT_KEPT.into()))
            });
            if let Some(p) = opens
                && p.CurrentExpandCollapseState()
                    .is_ok_and(|s| s != ExpandCollapseState_Collapsed)
            {
                let _ = p.Collapse();
            }
            if asked_to_open {
                chosen.map_err(uia::after_opening)
            } else {
                chosen
            }
        }
    }
}

impl Accessibility for WinAx {
    fn tree(&mut self, target: TargetBinding, region: [f64; 4], frame: [u32; 2]) -> Result<Vec<AxNode>, String> {
        self.forget_reads();
        if probe::start_time(target.pid) != Some(target.start_time) {
            return Err("uia: the target app exited".into());
        }
        // Only the target's own top-level windows: no other process is read.
        // A Store app is read from its CoreWindow: the frame around it
        // belongs to the frame host, and to_ax drops other processes' nodes.
        let windows: Vec<(isize, isize)> = winlist::paint_order(&probe::windows(), target)
            .into_iter()
            .filter_map(|(hwnd, _)| {
                let (pid, root) = probe::owner_of(probe::hwnd(hwnd));
                (pid == target.pid).then_some((hwnd, root))
            })
            .collect();
        // A target Windows calls not responding: the session sends an
        // empty table for this frame.
        let note = self.noting;
        self.last = self
            .read_windows(target.pid, &windows, region, frame, note, true)
            .map_err(|_| "uia: the target app is not responding".to_string())?
            .0;
        let start = probe::memo_start_time();
        Ok(self.last.iter().map(|e| uia::to_ax(e, &start)).collect())
    }

    fn reads_desktop(&self) -> bool {
        true
    }

    /// The whole desktop: the window in front and the taskbar, as
    /// `desktop::plan` picks them, each read for its own app instance.
    fn desktop(&mut self, region: [f64; 4], frame: [u32; 2]) -> Result<DesktopTree, String> {
        self.forget_reads();
        let note = self.noting;
        let mut raws = probe::raw_windows();
        // SAFETY: no arguments; a null handle when no window is in front.
        let front = unsafe { GetForegroundWindow() }.0 as isize;
        // Start and Search are in front without being in the list (on the
        // Windows runner the screen list was empty while Start was open):
        // read the window in front all the same, as the topmost one.
        if front != 0 && !raws.iter().any(|w| w.hwnd == front) {
            raws.insert(0, probe::raw_window_of(front));
        }
        let images = std::cell::RefCell::new(std::collections::HashMap::new());
        let image = |pid: u32| {
            images
                .borrow_mut()
                .entry(pid)
                .or_insert_with(|| probe::image_path(pid))
                .clone()
        };
        // SAFETY: GetWindow only reads a window handle; an error means no owner.
        let owner_of = |h: isize| unsafe { GetWindow(probe::hwnd(h), GW_OWNER) }.map_or(0, |o| o.0 as isize);
        let plan = desktop::plan(&raws, front, region, &image, &self.excluded, self.ui_pid, &owner_of);
        let start = probe::memo_start_time();
        let mut out = DesktopTree {
            hidden: plan.hidden.iter().map(|r| uia::frame_rect(*r, region, frame)).collect(),
            ..Default::default()
        };
        // Ok: why a window of the part that is still open gave nothing.
        let mut part =
            |ax: &mut WinAx, pid: u32, windows: &[(isize, isize)], front: bool| -> Result<Option<String>, String> {
                let start_time = start(pid).ok_or("the app exited")?;
                // Only the window in front notes what is out of view.
                // Only its lists are looked in by name: never the taskbar's.
                let (read, missed) = ax.read_windows(pid, windows, region, frame, front && note, front)?;
                let mut nodes: Vec<AxNode> = read.iter().map(|e| uia::to_ax(e, &start)).collect();
                if !front {
                    desktop::drop_excluded_names(&mut nodes, &ax.excluded);
                }
                let owner = TargetBinding { pid, start_time };
                out.roots.push(DesktopRoot { owner, nodes, front });
                Ok(missed)
            };
        match &plan.front {
            Ok((pid, windows)) => match part(self, *pid, windows, true) {
                // Logged by the session: a window in front that is slow to
                // answer UI Automation, not one with nothing in it.
                Ok(missed) => out.front_refused = missed,
                Err(why) => out.front_refused = Some(why),
            },
            Err(why) => out.front_refused = Some((*why).to_string()),
        }
        out.front_unread = out.front_refused.as_deref().and_then(desktop::front_unread);
        for (pid, hwnd) in &plan.taskbars {
            // A taskbar that cannot be read leaves the window in front.
            let _ = part(self, *pid, &[(*hwnd, *hwnd)], false);
        }
        Ok(out)
    }

    fn act(&mut self, target: TargetBinding, element: &AxElement, action: &AxAction) -> Result<&'static str, String> {
        let start = probe::memo_start_time();
        let found = uia::locate(&self.last, element, &start, target)
            .ok_or("stale_target")?
            .clone();
        let live = self.store.get(found.handle).ok_or("stale_target")?.clone();
        let mut e = found;
        e.patterns = Self::patterns(&live);
        // The table's flag is from the last read: ask the live element too.
        // SAFETY: a property read on a live element of the target.
        let live_password = || unsafe { live.CurrentIsPassword() }.ok().map(|b| b.as_bool());
        e.is_password = uia::password_now(e.is_password, live_password());
        // The current text, to add to (never read for a password field:
        // plan_act refuses those before anything is read or written).
        let current = if matches!(action, AxAction::Insert(_)) && !e.is_password {
            // SAFETY: reads on a live, non-password element of the target.
            unsafe {
                e.multiline = window_multiline(&live, e.control_type).or_else(|| {
                    let said = live.GetCurrentPropertyValue(UIA_AriaPropertiesPropertyId).ok();
                    let said = said.and_then(|v| BSTR::try_from(&v).ok()).unwrap_or_default();
                    let web = live
                        .CurrentFrameworkId()
                        .map_or(true, |f| uia::web_framework(&f.to_string()));
                    uia::page_multiline(e.control_type, &said.to_string(), web)
                });
                let p = live
                    .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .ok();
                // A value that is only read is never written: a list box is chosen from.
                let p = p.filter(|p| !p.CurrentIsReadOnly().map(|b| b.as_bool()).unwrap_or(true));
                e.patterns.value = p.is_some();
                p.and_then(|p| p.CurrentValue().ok()).map(|v| v.to_string())
            }
        } else {
            None
        };
        let act = uia::plan_act(&e, action, current.as_deref(), self.background)?;
        // Once more just before text goes in: it may have become a password
        // field while its value was read.
        if matches!(act, UiaAct::SetValue(_) | UiaAct::Choose(_)) && uia::password_now(false, live_password()) {
            return Err("bad_command: secure text fields are never read or typed by element".into());
        }
        // Background: text for a classic edit control goes to the control's
        // own window as messages, which leave the foreground alone; SetValue
        // would bring the app to the front.
        if self.background
            && let (UiaAct::SetValue(_), AxAction::Insert(text)) = (&act, action)
            && let Some(h) = own_window(&live, target, |class, _| uia::types_by_message(class))
        {
            type_into(h, text, uia::replaces(&e, current.as_deref().unwrap_or("")))?;
            return Ok("ax-insert");
        }
        if let AxAction::Insert(text) = action
            && uia::role(e.control_type) == "combobox"
        {
            if let Some(h) = own_window(&live, target, uia::chooses_by_message) {
                choose_by_message(h, text)?;
                return Ok("ax-value");
            }
            // SAFETY: no arguments; a null handle, no window in front, has no owner.
            let in_front = || probe::window_owner_pid(unsafe { GetForegroundWindow() }) == target.pid;
            let was_in_front = in_front();
            let shows = match &act {
                UiaAct::SetValue(v) => set_value_shows(&live, v),
                _ => Ok(None),
            };
            let done = shows.and_then(|shows| match shows {
                Some(true) => Ok(()),
                Some(false) => self.choose(&live, text).map_err(uia::after_writing),
                None => self.choose(&live, text),
            });
            if self.background && !was_in_front && in_front() {
                return Err(uia::FOREGROUND_TAKEN.into());
            }
            return done.map(|()| "ax-value");
        }
        // SAFETY: pattern calls on a live element of the bound target.
        unsafe {
            match &act {
                UiaAct::Invoke => live
                    .GetCurrentPatternAs::<IUIAutomationInvokePattern>(UIA_InvokePatternId)
                    .and_then(|p| p.Invoke()),
                UiaAct::Toggle => live
                    .GetCurrentPatternAs::<IUIAutomationTogglePattern>(UIA_TogglePatternId)
                    .and_then(|p| p.Toggle()),
                UiaAct::Select => live
                    .GetCurrentPatternAs::<IUIAutomationSelectionItemPattern>(UIA_SelectionItemPatternId)
                    .and_then(|p| p.Select()),
                UiaAct::Expand => live
                    .GetCurrentPatternAs::<IUIAutomationExpandCollapsePattern>(UIA_ExpandCollapsePatternId)
                    .and_then(|p| p.Expand()),
                UiaAct::DefaultAction => live
                    .GetCurrentPatternAs::<IUIAutomationLegacyIAccessiblePattern>(UIA_LegacyIAccessiblePatternId)
                    .and_then(|p| p.DoDefaultAction()),
                UiaAct::Focus => live.SetFocus(),
                UiaAct::SetValue(v) => live
                    .GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId)
                    .and_then(|p| p.SetValue(&BSTR::from(v.as_str()))),
                // Only a list box is chosen from, and that returned above.
                UiaAct::Choose(_) => return Err(uia::TAKES_NO_TEXT.into()),
            }
        }
        .map_err(err("act"))?;
        Ok(act.via())
    }
    fn private_site(&mut self, target: Option<TargetBinding>, region: [f64; 4]) -> Option<String> {
        if self.sites.is_empty() {
            return None;
        }
        let raws = probe::raw_windows();
        if raws.is_empty() {
            return Some(sites::HOLD_UNKNOWN_SITE.into()); // Windows did not list them
        }
        let mut above: Vec<[f64; 4]> = Vec::new();
        let mut shown = Vec::new();
        for w in raws.iter().filter(|w| w.on_screen()) {
            let (pid, root) = winlist::owner(w);
            let ours = match target {
                Some(t) => pid == t.pid,
                None => freefall_client_core::geometry::intersect(w.rect(), region).is_some(),
            };
            // In one app's frames other windows never cover it: they are
            // not in the picture.
            if ours && !(target.is_none() && sites::covered(w.rect(), &above)) && self.browses(pid, &w.class) {
                shown.push(self.shown(root, &w.class));
            }
            if target.is_none() && covers(w.hwnd) {
                above.push(w.rect());
            }
        }
        sites::held(&shown, &self.sites)
    }

    fn private_front(&mut self) -> Option<String> {
        if self.sites.is_empty() {
            return None;
        }
        // SAFETY: no arguments; a null handle when no window is in front.
        let h = unsafe { GetForegroundWindow() };
        if h.is_invalid() {
            return None;
        }
        // The browser's own window, not a menu or a dialog of it, says what is open.
        // SAFETY: reads who a window belongs to; a stale handle gives a null one.
        let top = unsafe { GetAncestor(h, GA_ROOTOWNER) };
        let h = if top.is_invalid() { h } else { top };
        let class = probe::class_name(h);
        if !self.browses(probe::owner_of(h).0, &class) {
            return None;
        }
        sites::held(&[self.shown(h.0 as isize, &class)], &self.sites)
    }

    fn secure_fields(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        self.secure(target)
    }
    fn secure_fields_fresh(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        // The check after a grab: a scan reused from before it would only
        // agree with itself.
        self.secure_scan = None;
        self.secure(target)
    }

    fn focus(&mut self, target: TargetBinding) -> Option<Focus> {
        if probe::start_time(target.pid) != Some(target.start_time) {
            return None;
        }
        self.focus_in(target.pid)
    }

    /// The app whose window is in front and its focused element, read as
    /// [`WinAx::focus_in`] reads a bound target's: the Start menu's or the
    /// taskbar search's box too, as their windows are in front while they
    /// have focus. Nothing for an excluded app or this app's own window.
    fn front_focus(&mut self) -> FrontFocus {
        // SAFETY: no arguments; a null handle when no window is in front.
        let h = unsafe { GetForegroundWindow() };
        if h.is_invalid() {
            return FrontFocus::default();
        }
        let (pid, _) = probe::owner_of(h);
        let image = probe::image_path(pid);
        let class = probe::class_name(h);
        let Some(app) = desktop::front_app(
            probe::pid_of(h),
            pid,
            &class,
            image.as_deref(),
            &self.excluded,
            self.ui_pid,
        ) else {
            return FrontFocus::default();
        };
        FrontFocus {
            app: Some(app),
            focus: self.focus_in(pid),
        }
    }

    fn note_out_of_view(&mut self, on: bool) {
        self.noting = on;
    }

    fn out_of_view(&self) -> Vec<OutOfView> {
        let start = probe::memo_start_time();
        self.hidden
            .iter()
            .map(|(e, side)| OutOfView {
                node: uia::to_ax(e, &start),
                side: side.as_str(),
            })
            .collect()
    }

    fn reveal(
        &mut self,
        owner: TargetBinding,
        element: &AxElement,
        region: [f64; 4],
        frame: [u32; 2],
    ) -> Result<Reveal, String> {
        let start = probe::memo_start_time();
        let noted: Vec<UiaElement> = self.hidden.iter().map(|(e, _)| e.clone()).chain(self.item.clone()).collect();
        let found = uia::locate(&noted, element, &start, owner).ok_or("it is no longer where it was listed")?;
        let handle = found.handle;
        let live = self.store.get(handle).ok_or("it is no longer where it was listed")?.clone();
        // SAFETY: live reads and scroll patterns on an element of `owner`
        // from the last read, and on the elements above it of that same
        // process; nothing is typed, the pointer never moves.
        unsafe {
            // A field that turned into a password field is never scrolled to.
            if live.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true) {
                return Err("a password field is never scrolled to".into());
            }
            let at = screen_rect(&live).ok_or("its place cannot be read")?;
            let at_i64 = [at[0] as i64, at[1] as i64, at[2] as i64, at[3] as i64];
            let rect = uia::frame_rect(at, region, frame);
            let offscreen = live.CurrentIsOffscreen().map(|b| b.as_bool()).unwrap_or(true);
            let mut covered = false;
            if uia::revealed(offscreen, rect, frame) {
                let ct = live.CurrentControlType().map(|t| t.0).unwrap_or(0);
                if matches!(ct, uia::control::LIST_ITEM | uia::control::DATA_ITEM) {
                    covered = self.covered_by_header(&live, owner.pid, at_i64);
                }
                if !covered {
                    return Ok(Reveal::InView(rect));
                }
            }
            // The element's own ScrollItemPattern first, once: browsers and
            // most lists scroll it into view in one call. Skip when already
            // placed under a column header (ScrollIntoView put it there).
            if !covered && self.scroll_item_tried != Some(handle) {
                self.scroll_item_tried = Some(handle);
                if let Ok(p) = live.GetCurrentPatternAs::<IUIAutomationScrollItemPattern>(UIA_ScrollItemPatternId)
                    && p.ScrollIntoView().is_ok()
                {
                    return Ok(Reveal::Scrolled);
                }
            }
            // Then a page at a time (or one line up when covered by column
            // headers), by the scroll pattern of the nearest list or page
            // above it.
            let walker = self.uia.ControlViewWalker().map_err(err("walker"))?;
            let mut above = walker.GetParentElement(&live).ok();
            let mut depth = 0;
            while let Some(a) = above {
                if depth >= uia::REVEAL_DEPTH || a.CurrentProcessId().map(|p| p as u32).ok() != Some(owner.pid) {
                    break;
                }
                if let Ok(p) = a.GetCurrentPatternAs::<IUIAutomationScrollPattern>(UIA_ScrollPatternId)
                    && let Some(r) = screen_rect(&a)
                {
                    let vertical = p.CurrentVerticallyScrollable().map(|b| b.as_bool()).unwrap_or(false);
                    let horizontal = p.CurrentHorizontallyScrollable().map(|b| b.as_bool()).unwrap_or(false);
                    let step = uia::reveal_step(
                        at_i64,
                        [r[0] as i64, r[1] as i64, r[2] as i64, r[3] as i64],
                        covered,
                        vertical,
                        horizontal,
                    )
                    .map(|s| match s {
                        uia::RevealStep::PageDown => (ScrollAmount_NoAmount, ScrollAmount_LargeIncrement),
                        uia::RevealStep::PageUp => (ScrollAmount_NoAmount, ScrollAmount_LargeDecrement),
                        uia::RevealStep::PageRight => (ScrollAmount_LargeIncrement, ScrollAmount_NoAmount),
                        uia::RevealStep::PageLeft => (ScrollAmount_LargeDecrement, ScrollAmount_NoAmount),
                        uia::RevealStep::LineUp => (ScrollAmount_NoAmount, ScrollAmount_SmallDecrement),
                    });
                    if let Some((h, v)) = step {
                        p.Scroll(h, v).map_err(err("scroll"))?;
                        return Ok(Reveal::Scrolled);
                    }
                }
                above = walker.GetParentElement(&a).ok();
                depth += 1;
            }
        }
        Err("nothing scrolls it into view".into())
    }

    fn find_item(
        &mut self,
        owner: TargetBinding,
        name: &str,
        region: [f64; 4],
        frame: [u32; 2],
    ) -> Result<Option<AxNode>, String> {
        self.item = None;
        self.walk = None;
        if probe::start_time(owner.pid) != Some(owner.start_time) {
            return Err("uia: the app exited".into());
        }
        let lists = self.item_lists(owner.pid)?;
        let want = VARIANT::from(name);
        // SAFETY: live reads and patterns on the lists of `owner`'s windows
        // of the last read and on their items, checked to be of `owner`'s
        // process; nothing is typed, the pointer never moves.
        unsafe {
            for list in &lists {
                // Not found answers no element (an empty error).
                let Ok(found) = list.0.FindItemByProperty(None, UIA_NamePropertyId, &want) else {
                    continue;
                };
                if found.CurrentProcessId().map(|p| p as u32).ok() != Some(owner.pid)
                    || found.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true)
                {
                    continue;
                }
                // File Explorer answered a part of a name ("file 075") with
                // an item of another name, and that item was clicked: only
                // an item named as asked is the one. A placeholder with no
                // name yet is checked once it is made.
                let named = found.CurrentName().map(|n| n.to_string()).unwrap_or_default();
                if !named.trim().is_empty() && !uia::names_item(&named, name) {
                    continue;
                }
                // A placeholder until it is made: make it, then have its
                // list scroll to it. `reveal` reads where it shows then.
                let made = found
                    .GetCurrentPatternAs::<IUIAutomationVirtualizedItemPattern>(UIA_VirtualizedItemPatternId);
                if let Ok(v) = made {
                    v.Realize().map_err(err("make the item"))?;
                }
                if let Ok(p) = found.GetCurrentPatternAs::<IUIAutomationScrollItemPattern>(UIA_ScrollItemPatternId) {
                    let _ = p.ScrollIntoView();
                }
                let one = self.cache.Clone().map_err(err("cache request"))?;
                one.SetTreeScope(TreeScope_Element).map_err(err("tree scope"))?;
                let cached = found.BuildUpdatedCache(&one).map_err(err("read the item"))?;
                let mut u = self.read(&CachedElement(cached), true);
                if !uia::names_item(&u.name, name) {
                    continue;
                }
                map_rects(&mut u, region, frame);
                // ScrollIntoView was asked: the reveal's steps go on with
                // the scroll pattern of the list.
                self.scroll_item_tried = Some(u.handle);
                let node = uia::to_ax(&u, &probe::memo_start_time());
                self.item = Some(u);
                return Ok(Some(node));
            }
        }
        self.walk = Some((owner, uia::ItemWalk::new(lists)));
        Ok(None)
    }

    fn item_names(&mut self, owner: TargetBinding, max: usize) -> Result<Option<Vec<String>>, String> {
        match self.walk.as_mut() {
            Some((o, walk)) if *o == owner => Ok(walk.step(max)),
            _ => Ok(None),
        }
    }
}

/// One list of an app that makes its items only when scrolled to, and the
/// app's process: an item of any other is never named.
struct ItemList(IUIAutomationItemContainerPattern, u32);

impl uia::ItemList for ItemList {
    type Item = IUIAutomationElement;

    fn next_item(&self, after: Option<&IUIAutomationElement>) -> Option<IUIAutomationElement> {
        // SAFETY: a live call on a list of the app; property 0 with an empty
        // value is any item, the one after `after` (the first for none).
        unsafe { self.0.FindItemByProperty(after, UIA_PROPERTY_ID(0), &VARIANT::default()) }.ok()
    }

    fn item_name(&self, item: &IUIAutomationElement) -> Option<String> {
        // SAFETY: live reads of an item of that list.
        unsafe {
            let own = item.CurrentProcessId().map(|p| p as u32).ok() == Some(self.1);
            let secret = item.CurrentIsPassword().map(|b| b.as_bool()).unwrap_or(true);
            (own && !secret).then(|| item.CurrentName().ok().map(|n| n.to_string())).flatten()
        }
    }
}

fn screen_rect(e: &IUIAutomationElement) -> Option<[f64; 4]> {
    // SAFETY: a live read of an element's bounds.
    unsafe { e.CurrentBoundingRectangle() }.ok().map(|r| {
        [
            r.left as f64,
            r.top as f64,
            (r.right - r.left) as f64,
            (r.bottom - r.top) as f64,
        ]
    })
}

impl WinAx {
    /// A new read: what the last one kept for a reveal or a find is gone.
    fn forget_reads(&mut self) {
        self.store.clear();
        self.last.clear();
        self.hidden.clear();
        self.roots.clear();
        self.item = None;
        self.walk = None;
        self.scroll_item_tried = None;
        self.helpers.clear();
    }

    /// The lists in `pid`'s windows of the last read that make their items
    /// only when scrolled to, at most `uia::MAX_ITEM_LISTS`, in tree order.
    fn item_lists(&self, pid: u32) -> Result<Vec<ItemList>, String> {
        let mut out = Vec::new();
        // SAFETY: live reads on the last read's roots of `pid` and on the
        // elements under them, checked to be of `pid`'s process.
        unsafe {
            let has = self
                .uia
                .CreatePropertyCondition(UIA_IsItemContainerPatternAvailablePropertyId, &VARIANT::from(true))
                .map_err(err("condition"))?;
            for (p, root) in &self.roots {
                if *p != pid {
                    continue;
                }
                let Ok(found) = root.FindAll(TreeScope_Subtree, &has) else {
                    continue;
                };
                for i in 0..found.Length().unwrap_or(0) {
                    if out.len() >= uia::MAX_ITEM_LISTS {
                        return Ok(out);
                    }
                    let Ok(e) = found.GetElement(i) else { continue };
                    if e.CurrentProcessId().map(|p| p as u32).ok() != Some(pid) {
                        continue;
                    }
                    // Lists and grids only, never a tree (uia::item_list_type).
                    if !e.CurrentControlType().map(|t| uia::item_list_type(t.0)).unwrap_or(false) {
                        continue;
                    }
                    let list = e.GetCurrentPatternAs::<IUIAutomationItemContainerPattern>(UIA_ItemContainerPatternId);
                    if let Ok(list) = list {
                        out.push(ItemList(list, pid));
                    }
                }
            }
        }
        Ok(out)
    }

    /// Whether a list row at screen rectangle `at` lies under one of its
    /// ancestor list's column headers (File Explorer's ScrollIntoView on a
    /// row above the viewport places it behind the sticky Header bar).
    unsafe fn covered_by_header(&self, live: &IUIAutomationElement, pid: u32, at: [i64; 4]) -> bool {
        let Ok(walker) = (unsafe { self.uia.ControlViewWalker() }) else {
            return false;
        };
        let mut above = unsafe { walker.GetParentElement(live) }.ok();
        let mut depth = 0;
        while let Some(a) = above {
            if depth >= uia::REVEAL_DEPTH || unsafe { a.CurrentProcessId() }.map(|p| p as u32).ok() != Some(pid) {
                break;
            }
            if unsafe { a.CurrentControlType() }.map(|t| uia::item_list_type(t.0)).unwrap_or(false) {
                let headers = unsafe { self.list_headers(&a, pid) };
                return uia::under_header(at, &headers);
            }
            above = unsafe { walker.GetParentElement(&a) }.ok();
            depth += 1;
        }
        false
    }

    /// Screen rectangles of a list's direct `Header` children (column headers
    /// in details view).
    unsafe fn list_headers(&self, list: &IUIAutomationElement, pid: u32) -> Vec<[i64; 4]> {
        let Ok(cond) = (unsafe {
            self.uia
                .CreatePropertyCondition(UIA_ControlTypePropertyId, &VARIANT::from(uia::control::HEADER))
        }) else {
            return Vec::new();
        };
        let Ok(found) = (unsafe { list.FindAll(TreeScope_Children, &cond) }) else {
            return Vec::new();
        };
        let mut out = Vec::new();
        for i in 0..unsafe { found.Length() }.unwrap_or(0) {
            let Ok(h) = (unsafe { found.GetElement(i) }) else {
                continue;
            };
            if unsafe { h.CurrentProcessId() }.map(|p| p as u32).ok() != Some(pid) {
                continue;
            }
            if let Some(r) = screen_rect(&h) {
                let rect = [r[0] as i64, r[1] as i64, r[2] as i64, r[3] as i64];
                if rect[2] > 1 && rect[3] > 1 {
                    out.push(rect);
                }
            }
        }
        out
    }

    /// Password fields to black out of the next frame (#17): bounds only,
    /// never a value. See `Accessibility::secure_fields`.
    ///
    /// - The focused element fails closed: when UI Automation cannot say
    ///   whether it is a password field, or cannot place one, the frame is
    ///   held. In Private mode only the bound app's focus counts, since no
    ///   other app's pixels enter its frames.
    /// - Other password fields: `FindAll` on IsPassword over the bound
    ///   app's windows (Private mode) or the window in front (full screen),
    ///   at most `SECURE_SCAN_LIMIT` (more holds the frame), reused for `SECURE_SCAN_TTL_MS` while
    ///   those windows stay put and the focus does not move. A window that
    ///   cannot be searched holds the frame.
    fn secure(&mut self, target: Option<TargetBinding>) -> Result<Vec<[f64; 4]>, String> {
        // SAFETY: live reads of the focused element's process, IsPassword
        // and bounds on this thread's UIA client; never a value.
        let focused = unsafe { self.uia.GetFocusedElement() }.map_err(|_| mask::HOLD_UNKNOWN.to_string())?;
        let pid = unsafe { focused.CurrentProcessId() }.ok().map(|p| p as u32);
        let mut rects = Vec::new();
        let mut focused_rect = None;
        let counts = match target {
            Some(t) => {
                pid.ok_or(mask::HOLD_UNKNOWN)?;
                uia::is_targets(t.pid, pid)
            }
            None => true,
        };
        if counts {
            let read = FocusedRead {
                is_password: unsafe { focused.CurrentIsPassword() }.ok().map(|b| b.as_bool()),
                rect: screen_rect(&focused),
            };
            focused_rect = read.rect;
            rects.extend(mask::focused_secure(Some(&read))?);
        }
        // The windows to search: the target's (a Store app from its
        // CoreWindow), or the one in front on the full screen.
        let windows = probe::windows();
        let rect_of = |hwnd: isize| windows.iter().find(|(h, _)| *h == hwnd).map(|(_, w)| w.rect);
        let roots: Vec<(isize, [f64; 4])> = match target {
            Some(t) => winlist::paint_order(&windows, t)
                .into_iter()
                .filter_map(|(hwnd, rect)| {
                    let (pid, root) = probe::owner_of(probe::hwnd(hwnd));
                    (pid == t.pid).then_some((root, rect))
                })
                .collect(),
            None => {
                // SAFETY: no arguments; a null handle means no window in front.
                let front = unsafe { GetForegroundWindow() };
                if front.0.is_null() {
                    Vec::new()
                } else {
                    let h = front.0 as isize;
                    vec![(h, rect_of(h).unwrap_or_default())]
                }
            }
        };
        let key = ScanKey {
            roots,
            focused: focused_rect,
        };
        if let Some((at, of, found)) = &self.secure_scan
            && *of == key
            && at.elapsed() < Duration::from_millis(mask::SECURE_SCAN_TTL_MS)
        {
            rects.extend(found.iter().copied());
            return Ok(rects);
        }
        let found = self.scan_secure(&key)?;
        rects.extend(found.iter().copied());
        self.secure_scan = Some((Instant::now(), key, found));
        Ok(rects)
    }

    fn scan_secure(&self, key: &ScanKey) -> Result<Vec<[f64; 4]>, String> {
        let mut rects = Vec::new();
        // SAFETY: UIA finds on windows from this thread's client; only
        // IsPassword and the bounds of the matches are read.
        unsafe {
            let is_password = self
                .uia
                .CreatePropertyCondition(UIA_IsPasswordPropertyId, &VARIANT::from(true))
                .map_err(|_| mask::HOLD_SCAN_FAILED.to_string())?;
            for (root, _) in &key.roots {
                // A hung window cannot be searched: hold the frame now
                // rather than after the time limit.
                if IsHungAppWindow(probe::hwnd(*root)).as_bool() {
                    return Err(mask::HOLD_SCAN_FAILED.into());
                }
                // A missing provider can also mean a live window could not
                // be inspected. Never cache a partial scan as a success.
                let window = self
                    .uia
                    .ElementFromHandle(probe::hwnd(*root))
                    .map_err(|_| mask::HOLD_SCAN_FAILED.to_string())?;
                let found = window
                    .FindAll(TreeScope_Subtree, &is_password)
                    .map_err(|_| mask::HOLD_SCAN_FAILED.to_string())?;
                let n = found.Length().map_err(|_| mask::HOLD_SCAN_FAILED.to_string())?;
                if rects.len() + n.max(0) as usize > mask::SECURE_SCAN_LIMIT {
                    return Err(mask::HOLD_TOO_MANY.into());
                }
                for i in 0..n {
                    // A match that cannot be placed cannot be masked: hold.
                    let r = found
                        .GetElement(i)
                        .ok()
                        .and_then(|e| screen_rect(&e))
                        .ok_or(mask::HOLD_SCAN_FAILED)?;
                    // Zero size: not drawn (a hidden field), nothing to mask.
                    if r[2] > 0.0 && r[3] > 0.0 {
                        rects.push(r);
                    }
                }
            }
        }
        Ok(rects)
    }
}
