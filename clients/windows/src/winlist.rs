//! Top-level windows and process identity, pure: the real backend reads the
//! raw values with EnumWindows, GetWindowThreadProcessId, IsWindowVisible,
//! IsIconic, DwmGetWindowAttribute (DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS),
//! GetClassNameW, EnumChildWindows (Store app frames only) and the process
//! image path, and hands them here. Process identity is pid plus creation
//! time (GetProcessTimes); a process counts as alive only while a zero-timeout
//! wait on its handle times out (win/probe.rs), never from its exit time.

use freefall_client_core::privacy::{TargetBinding, WindowInfo};

/// Private mode keeps the display ids announced at startup. A new monitor
/// cannot take over an old id, even if Windows puts it in the same slot.
/// Full screen follows the current primary monitor (index zero).
pub fn display_id(private_handles: Option<&[isize]>, index: usize, handle: isize) -> Option<u32> {
    let index = match private_handles {
        Some(initial) => initial.iter().position(|&h| h == handle)?,
        None => index,
    };
    Some(index as u32 + 1)
}

/// Which monitor streams a re-enumerated layout invalidates (#748), pure:
/// a stream (keyed by -(display index + 1)) survives only when its monitor
/// still exists at the same index with the same handle and rect. Handles
/// and rects arrive as plain values so this runs on any OS; the Windows
/// backend maps its HMONITOR/RECT pairs in and drops the returned keys.
pub fn stale_monitor_keys(old: &[(isize, [i32; 4])], new: &[(isize, [i32; 4])]) -> Vec<isize> {
    let mut stale = Vec::new();
    for (i, (handle, rect)) in old.iter().enumerate() {
        let survives = new.get(i).is_some_and(|(h, r)| h == handle && r == rect);
        if !survives {
            stale.push(-((i as isize) + 1));
        }
    }
    stale
}

/// A FILETIME (100 ns ticks since 1601) as one number: the process creation
/// time that pins a pid to one process instance.
pub fn filetime(low: u32, high: u32) -> u64 {
    ((high as u64) << 32) | low as u64
}

/// One top-level window as EnumWindows reports it, in z-order (topmost first).
#[derive(Debug, Clone, Default, PartialEq)]
pub struct RawWindow {
    /// HWND as an integer, so this stays OS-neutral.
    pub hwnd: isize,
    pub pid: u32,
    pub visible: bool,
    /// DWMWA_CLOAKED: on another virtual desktop, or a suspended UWP frame.
    pub cloaked: bool,
    pub iconic: bool,
    /// WS_EX_TOOLWINDOW without WS_EX_APPWINDOW (tooltips, floating palettes
    /// still count: they are the app's pixels; only invisible ones are dropped).
    pub tool: bool,
    /// DWMWA_EXTENDED_FRAME_BOUNDS: `[left, top, right, bottom]` in physical
    /// pixels, without the invisible resize borders.
    pub bounds: [i32; 4],
    /// GetClassNameW.
    pub class: String,
    /// A Store app frame's child windows as (class, pid, hwnd); empty otherwise.
    pub hosted: Vec<(String, u32, isize)>,
    /// The window's own process image is ApplicationFrameHost.exe (read only
    /// for windows of FRAME_HOST_CLASS).
    pub frame_host: bool,
}

/// The frame every Store (UWP) app is drawn in. It belongs to
/// ApplicationFrameHost.exe, which all Store apps share.
pub const FRAME_HOST_CLASS: &str = "ApplicationFrameWindow";
/// The Store app's own window inside that frame, owned by the app's process.
pub const CORE_WINDOW_CLASS: &str = "Windows.UI.Core.CoreWindow";
/// The process that draws every Store app frame.
pub const FRAME_HOST_IMAGE: &str = "ApplicationFrameHost.exe";
/// The desktop shell's own surfaces: taskbars, and the desktop with its
/// icons and wallpaper. explorer.exe draws them, often in the same process
/// as File Explorer windows, and the taskbar is always on top. They are never
/// an app's window, so `--private explorer` binds a File Explorer window and
/// no Private frame or element table shows the desktop or the taskbar's list
/// of other running apps.
pub const SHELL_CLASSES: [&str; 5] = [
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Progman",
    "WorkerW",
    "#32769",
];

/// The window class is one of the shell's desktop or taskbar windows
/// (exact, case-sensitive: Windows reports these names as written).
pub fn is_shell_window(class: &str) -> bool {
    SHELL_CLASSES.contains(&class)
}

/// The image path names the Store frame host (any folder, any case).
pub fn is_frame_host_image(image_path: &str) -> bool {
    image_path
        .rsplit(['\\', '/'])
        .next()
        .is_some_and(|f| f.eq_ignore_ascii_case(FRAME_HOST_IMAGE))
}

/// The app process a top-level window belongs to, and the window UI
/// Automation starts from. A Store app frame is attributed to the app's own
/// process through its CoreWindow child, so binding Calculator never binds
/// the frame host that draws every Store app. Only a window whose class is
/// the frame's *and* whose process is ApplicationFrameHost.exe is
/// re-attributed: any other program can register that class name. A frame
/// without that child (the app is suspended) stays with the frame host and
/// never matches a Store app target. (From public #75 by Kaviraj19.)
pub fn owner(w: &RawWindow) -> (u32, isize) {
    if w.class == FRAME_HOST_CLASS
        && w.frame_host
        && let Some((_, pid, hwnd)) = w
            .hosted
            .iter()
            .find(|(class, pid, _)| class == CORE_WINDOW_CLASS && *pid != w.pid)
    {
        return (*pid, *hwnd);
    }
    (w.pid, w.hwnd)
}

/// The owning app process of a window (top-level or child) whose own process
/// is `pid` and whose top-level ancestor is `root`. A Store app's
/// `ApplicationFrameWindow` and its frame-host children (such as
/// `ApplicationFrameTitleBarWindow`) share `root.pid`
/// (`ApplicationFrameHost.exe`) and are attributed to the hosted
/// `CoreWindow`'s process through [`owner`]. Any other window (including a
/// child from another process) keeps its own `pid`.
pub fn window_owner_pid(pid: u32, root: &RawWindow) -> u32 {
    if pid == root.pid { owner(root).0 } else { pid }
}

fn has_area(bounds: [i32; 4]) -> bool {
    bounds[2] > bounds[0] && bounds[3] > bounds[1]
}

impl RawWindow {
    pub fn on_screen(&self) -> bool {
        self.visible && !self.cloaked && !self.iconic && has_area(self.bounds)
    }
    pub fn rect(&self) -> [f64; 4] {
        let [l, t, r, b] = self.bounds;
        [l as f64, t as f64, (r - l) as f64, (b - t) as f64]
    }
}

/// Visible windows (not cloaked, not minimized) with their owning app
/// instance; windows whose process start time cannot be read are left out
/// (they can never match a binding), and so are the shell's surfaces
/// ([`SHELL_CLASSES`]). Order kept: topmost first.
pub fn window_infos(raws: &[RawWindow], start_time: &dyn Fn(u32) -> Option<u64>) -> Vec<(isize, WindowInfo)> {
    raws.iter()
        .filter(|w| w.visible && !is_shell_window(&w.class))
        .filter_map(|w| {
            let (pid, _) = owner(w);
            let start_time = start_time(pid)?;
            Some((
                w.hwnd,
                WindowInfo {
                    owner: TargetBinding { pid, start_time },
                    rect: w.rect(),
                    on_screen: w.on_screen(),
                },
            ))
        })
        .collect()
}

/// The target's windows to capture in Private mode, bottom first (paint
/// order), so where two of its windows overlap the upper one wins.
pub fn paint_order(windows: &[(isize, WindowInfo)], binding: TargetBinding) -> Vec<(isize, [f64; 4])> {
    windows
        .iter()
        .rev()
        .filter(|(_, w)| w.owner == binding && w.on_screen)
        .map(|(h, w)| (*h, w.rect))
        .collect()
}

/// Lazy per-window queries for [`target_tree_windows`], so invisible and
/// unrelated windows are filtered out before DWM, bounds, child-window or
/// process-time queries run.
pub trait WindowQuery {
    fn is_visible(&mut self, hwnd: isize) -> bool;
    fn is_iconic(&mut self, hwnd: isize) -> bool;
    fn class_name(&mut self, hwnd: isize) -> String;
    fn pid(&mut self, hwnd: isize) -> u32;
    fn is_cloaked(&mut self, hwnd: isize) -> bool;
    fn is_frame_host(&mut self, pid: u32) -> bool;
    fn hosted(&mut self, hwnd: isize) -> Vec<(String, u32, isize)>;
    fn bounds(&mut self, hwnd: isize) -> [i32; 4];
    fn start_time(&mut self, pid: u32) -> Option<u64>;
}

/// The bound target's on-screen top-level windows for UI Automation, bottom
/// first as `(hwnd, uia_root)`.
///
/// Matches `paint_order(&window_infos(raws, start_time), target)` paired with
/// each window's UI Automation root from [`owner`], while skipping DWM,
/// bounds, Store frame child and process-time queries on invisible or
/// unrelated windows.
pub fn target_tree_windows(
    hwnds: &[isize],
    target: TargetBinding,
    query: &mut impl WindowQuery,
) -> Vec<(isize, isize)> {
    let mut out = Vec::new();
    for &hwnd in hwnds.iter().rev() {
        if !query.is_visible(hwnd) || query.is_iconic(hwnd) {
            continue;
        }
        let class = query.class_name(hwnd);
        if is_shell_window(&class) {
            continue;
        }
        let pid = query.pid(hwnd);
        let is_frame = class == FRAME_HOST_CLASS;
        if pid != target.pid && !is_frame {
            continue;
        }
        if query.is_cloaked(hwnd) {
            continue;
        }
        let (owner_pid, root) = if is_frame {
            let frame_host = query.is_frame_host(pid);
            let hosted = if frame_host { query.hosted(hwnd) } else { Vec::new() };
            let raw = RawWindow {
                hwnd,
                pid,
                class,
                hosted,
                frame_host,
                ..Default::default()
            };
            owner(&raw)
        } else {
            (pid, hwnd)
        };
        if owner_pid != target.pid {
            continue;
        }
        if !has_area(query.bounds(hwnd)) {
            continue;
        }
        if query.start_time(owner_pid) != Some(target.start_time) {
            continue;
        }
        out.push((hwnd, root));
    }
    out
}

/// The target's topmost on-screen window containing `(x, y)` (global
/// physical pixels), ignoring other apps' windows in front of it.
/// Background mouse and wheel messages go to this window even when another
/// app covers it.
pub fn window_at(windows: &[(isize, WindowInfo)], binding: TargetBinding, x: f64, y: f64) -> Option<isize> {
    windows
        .iter()
        .find(|(_, w)| {
            w.owner == binding
                && w.on_screen
                && x >= w.rect[0]
                && x < w.rect[0] + w.rect[2]
                && y >= w.rect[1]
                && y < w.rect[1] + w.rect[3]
        })
        .map(|(h, _)| *h)
}

/// The first non-null window of `candidates` (focus, caret, active), else
/// `fallback` (the target's topmost window). Background keys go there.
pub fn first_window(candidates: &[isize], fallback: isize) -> isize {
    candidates.iter().copied().find(|h| *h != 0).unwrap_or(fallback)
}

/// Win32 edit-control style flags checked so background typing never targets
/// a password field or read-only display box.
pub const ES_PASSWORD: u32 = 0x0020;
pub const ES_READONLY: u32 = 0x0800;

/// Win32 class names of classic and DirectWrite text-editing controls
/// (classic `Edit`, RichEdit, and Windows 11 Notepad's `RichEditD2DPT`).
pub fn is_text_control_class(class: &str) -> bool {
    let lower = class.to_ascii_lowercase();
    lower == "edit" || lower.starts_with("richedit")
}

/// One descendant child window under the target's topmost window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ChildWindow {
    pub hwnd: isize,
    pub class: String,
    pub visible: bool,
    pub enabled: bool,
    pub has_area: bool,
    pub password: bool,
    pub read_only: bool,
    /// True when this child is (or sits inside) the last clicked child window.
    pub under_clicked: bool,
}

impl ChildWindow {
    /// True when this child is a visible, enabled, non-password, writable
    /// text control with non-zero bounds (excludes hidden tabs and secrets).
    pub fn is_writable_text(&self) -> bool {
        self.visible
            && self.enabled
            && self.has_area
            && !self.password
            && !self.read_only
            && is_text_control_class(&self.class)
    }
}

/// Target window chosen for background key/char messages.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KeyTarget {
    /// `GUITHREADINFO` reported an active focus or caret control.
    Focus(isize),
    /// A prior click landed on (or inside a wrapper around) this writable text control.
    ClickedText(isize),
    /// The window has a single visible writable text control (e.g. Notepad).
    UniqueText(isize),
    /// A prior click hit this non-top-level child (e.g. a custom editor pane).
    Clicked(isize),
    /// Multiple writable text controls exist and none was focused or clicked.
    AmbiguousText(isize),
    /// No child editor found; fell back to `hwndActive` or `top`.
    TopFallback(isize),
}

impl KeyTarget {
    pub fn hwnd(self) -> isize {
        match self {
            KeyTarget::Focus(h)
            | KeyTarget::ClickedText(h)
            | KeyTarget::UniqueText(h)
            | KeyTarget::Clicked(h)
            | KeyTarget::AmbiguousText(h)
            | KeyTarget::TopFallback(h) => h,
        }
    }
}

/// Choose the target window for background keyboard input.
///
/// When an app is in the background, `GetGUIThreadInfo` reports null
/// `hwndFocus` and `hwndCaret`, and `hwndActive` is the outer frame window
/// (`Notepad`, `FreefallFixture`, etc.) which discards `WM_CHAR`. Prefer a
/// focused/caret control first, then a clicked text child, then a unique
/// visible writable text child (`RichEditD2DPT`, `Edit`), never guessing
/// blindly when multiple writable fields exist.
pub fn background_key_target(
    focus_candidates: &[isize],
    last_clicked: Option<isize>,
    children: &[ChildWindow],
    active: isize,
    top: isize,
) -> KeyTarget {
    // Focus on a control wins. Focus on the frame itself (`top` or `active`)
    // is weaker: a posted click on a text field makes the field ask for
    // focus, and while the app is in the background Windows can leave the
    // frame holding it. The clicked field is then where the text belongs.
    let frame = |h: isize| h == top || h == active;
    if let Some(h) = focus_candidates.iter().copied().find(|h| *h != 0 && !frame(*h)) {
        return KeyTarget::Focus(h);
    }
    let frame_focus = focus_candidates.iter().copied().find(|h| *h != 0);
    let writable: Vec<&ChildWindow> = children.iter().filter(|c| c.is_writable_text()).collect();
    if let Some(clicked) = last_clicked {
        if let Some(exact) = writable.iter().find(|c| c.hwnd == clicked) {
            return KeyTarget::ClickedText(exact.hwnd);
        }
        let under: Vec<isize> = writable.iter().filter(|c| c.under_clicked).map(|c| c.hwnd).collect();
        if under.len() == 1 {
            return KeyTarget::ClickedText(under[0]);
        }
    }
    if let Some(h) = frame_focus {
        return KeyTarget::Focus(h);
    }
    if writable.len() == 1 {
        return KeyTarget::UniqueText(writable[0].hwnd);
    }
    let fallback = if active != 0 { active } else { top };
    if writable.len() > 1 {
        return KeyTarget::AmbiguousText(fallback);
    }
    if let Some(clicked) = last_clicked
        && clicked != 0
        && clicked != top
        && children
            .iter()
            .find(|c| c.hwnd == clicked)
            .is_none_or(|c| c.visible && c.enabled && !c.password)
    {
        return KeyTarget::Clicked(clicked);
    }
    KeyTarget::TopFallback(fallback)
}

/// `--private NAME`: the executable's file stem, case-insensitive
/// (`notepad`, `Notepad.exe` and a full path all match notepad.exe).
pub fn exe_matches(image_path: &str, name: &str) -> bool {
    let want = app_name(name);
    !want.is_empty() && app_name(image_path).eq_ignore_ascii_case(want)
}

/// The app's name from its image path or `--private` name: the file name
/// without its folder and `.exe` suffix (`C:\Windows\notepad.exe` is
/// `notepad`). The brain knows a `--private pid:N` app by this name.
pub fn app_name(path: &str) -> &str {
    let file = path.rsplit(['\\', '/']).next().unwrap_or(path);
    // Any case: an image may be named Foo.Exe, and the PC passes Foo.
    match file
        .len()
        .checked_sub(4)
        .and_then(|i| file.get(i..).map(|ext| (i, ext)))
    {
        Some((i, ext)) if ext.eq_ignore_ascii_case(".exe") => &file[..i],
        _ => file,
    }
}

/// The `--private` name the session uses for a bound target: a `pid:N`
/// spec becomes the process's app name (session.create, element tables and
/// `open` know the app by name, never by pid); a name stays as it is.
pub fn session_app_name(spec: &str, image_path: Option<&str>) -> String {
    match (spec.strip_prefix("pid:"), image_path) {
        (Some(_), Some(path)) if !app_name(path).is_empty() => app_name(path).to_string(),
        _ => spec.to_string(),
    }
}

/// Pick the app instance for `--private`: `NAME` takes the process of the
/// topmost visible window whose executable matches; `pid:N` names one
/// process directly, for two instances of one app or an executable the name
/// does not match (as on Linux). `image` answers the image path of a pid
/// (QueryFullProcessImageNameW); the pid path asks it only to recognise
/// Windows Terminal, which Private mode refuses by any name (public #919).
pub fn find_target(
    windows: &[(isize, WindowInfo)],
    spec: &str,
    image: &dyn Fn(u32) -> Option<String>,
) -> Result<TargetBinding, String> {
    // Windows Terminal holds many tabs, each running its own program, so
    // binding it could show or type into the wrong tab. Private mode refuses
    // it outright, whatever windows are on screen (public #919).
    if exe_matches(spec, TERMINAL) {
        return Err(terminal_refusal());
    }
    if exe_matches(spec, FRAME_HOST_IMAGE) {
        return Err(FRAME_HOST_REFUSAL.into());
    }
    if let Some(pid) = spec.strip_prefix("pid:") {
        let pid: u32 = pid.parse().map_err(|_| "pid:N needs a number")?;
        let found = windows.iter().find(|(_, w)| w.on_screen && w.owner.pid == pid);
        // The same refusal by pid: the reason is what the window holds, not
        // what the process is called.
        if found
            .as_ref()
            .is_some_and(|(_, w)| image(w.owner.pid).is_some_and(|p| exe_matches(&p, TERMINAL)))
        {
            return Err(terminal_refusal());
        }
        // A frame the frame host still owns is a Store app that is
        // suspended or starting: its process draws every Store app's frame.
        if found
            .as_ref()
            .is_some_and(|(_, w)| image(w.owner.pid).is_some_and(|p| is_frame_host_image(&p)))
        {
            return Err(FRAME_HOST_REFUSAL.into());
        }
        return found
            .map(|(_, w)| w.owner)
            .ok_or_else(|| format!("no visible window of process {pid}; start it first"));
    }
    windows
        .iter()
        .filter(|(_, w)| w.on_screen)
        .find(|(_, w)| image(w.owner.pid).is_some_and(|p| exe_matches(&p, spec)))
        .map(|(_, w)| w.owner)
        .ok_or_else(|| {
            let missing = format!("no visible window of an app named {spec:?}; start it first");
            // Windows Terminal draws cmd, PowerShell and every other console
            // program it hosts, so those have no window of their own and
            // `--private cmd` finds nothing (public #919). Binding Windows
            // Terminal instead would share every Terminal window and every
            // tab, other programs' included, so Private mode never does that
            // and the hint does not suggest it.
            let terminal = windows
                .iter()
                .any(|(_, w)| w.on_screen && image(w.owner.pid).is_some_and(|p| exe_matches(&p, TERMINAL)));
            if terminal && !exe_matches(spec, TERMINAL) {
                let stem = spec.rsplit(['\\', '/']).next().unwrap_or(spec);
                format!(
                    "{missing}. If it runs in Windows Terminal, Private mode cannot share it: Windows \
                     Terminal shows it inside a window whose tabs can hold other programs. Start it in \
                     a console window of its own (conhost.exe {stem}) and try again"
                )
            } else {
                missing
            }
        })
}

/// Why Private mode never binds ApplicationFrameHost, by name or by pid
/// (the original project's 0.3.0 release): it draws the
/// frame of every Store app, and a frame whose app cannot be read
/// (suspended, starting) stays with it, so binding it could share another
/// Store app's window.
const FRAME_HOST_REFUSAL: &str = "Private mode cannot share ApplicationFrameHost: it draws the frame of every \
     Store app, so the agent could see another app. Name the Store app itself instead (for example Notepad or \
     CalculatorApp)";

/// [`find_target`] among the windows of one selected process only:
/// `selected` is the PC app's `PID-CREATIONTIME` identity. The process is
/// bound before the name or pid is resolved, so a second copy of the same
/// app is never chosen instead of it, and a closed, hidden or replaced
/// process (a reused pid has another creation time) is refused with no
/// fallback (#53). The executable match and the Windows Terminal refusal
/// still apply to the selected process.
pub fn find_selected(
    windows: &[(isize, WindowInfo)],
    spec: &str,
    selected: Option<&str>,
    image: &dyn Fn(u32) -> Option<String>,
) -> Result<TargetBinding, String> {
    let Some(expected) = selected else {
        return find_target(windows, spec, image);
    };
    let candidates: Vec<(isize, WindowInfo)> = windows
        .iter()
        .filter(|(_, w)| w.on_screen && format!("{}-{}", w.owner.pid, w.owner.start_time) == expected)
        .cloned()
        .collect();
    if candidates.is_empty() && !exe_matches(spec, TERMINAL) {
        return Err("The selected app closed, changed or is hidden. Restore it or choose a running app.".into());
    }
    find_target(&candidates, spec, image)
}

/// The executable that hosts console programs on Windows 11 (public #919).
const TERMINAL: &str = "WindowsTerminal";

/// Why Private mode never binds Windows Terminal, by name or by pid (public
/// #919): its tabs can hold other programs, so the agent could see or type
/// into the wrong one.
fn terminal_refusal() -> String {
    "Private mode cannot share Windows Terminal: its tabs can hold other programs, so \
     the agent could see or type into the wrong one. Start the shell in a console window \
     of its own (for example conhost.exe powershell) and name the shell instead (--private \
     powershell)"
        .to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn raw(hwnd: isize, pid: u32, bounds: [i32; 4]) -> RawWindow {
        RawWindow {
            hwnd,
            pid,
            visible: true,
            bounds,
            ..Default::default()
        }
    }

    #[test]
    fn filetime_joins_the_halves() {
        assert_eq!(filetime(0x0000_0001, 0x01DB_0000), 0x01DB_0000_0000_0001);
    }

    #[test]
    fn lists_visible_uncloaked_windows_with_their_instance() {
        let mut cloaked = raw(3, 20, [0, 0, 100, 100]);
        cloaked.cloaked = true;
        let mut minimized = raw(4, 10, [0, 0, 100, 100]);
        minimized.iconic = true;
        let mut hidden = raw(5, 10, [0, 0, 100, 100]);
        hidden.visible = false;
        let raws = [
            raw(1, 10, [100, 50, 500, 350]),
            raw(2, 99, [0, 0, 10, 10]),
            cloaked,
            minimized,
            hidden,
        ];
        let start = |pid: u32| (pid != 99).then_some(pid as u64 * 1000);
        let list = window_infos(&raws, &start);
        assert_eq!(list.len(), 3, "hidden and unreadable processes dropped: {list:?}");
        assert_eq!(
            list[0].1,
            WindowInfo {
                owner: TargetBinding {
                    pid: 10,
                    start_time: 10000
                },
                rect: [100.0, 50.0, 400.0, 300.0],
                on_screen: true
            }
        );
        assert!(!list[1].1.on_screen, "cloaked is not on screen");
        assert!(!list[2].1.on_screen, "minimized is not on screen");
    }

    #[test]
    fn a_store_app_frame_belongs_to_the_app_not_the_frame_host() {
        let mut frame = raw(1, 500, [0, 0, 300, 400]);
        frame.class = FRAME_HOST_CLASS.into();
        frame.frame_host = true;
        frame.hosted = vec![
            ("ApplicationFrameTitleBarWindow".into(), 500, 11),
            (CORE_WINDOW_CLASS.into(), 42, 12),
        ];
        assert_eq!(owner(&frame), (42, 12), "the app's process, read from its CoreWindow");
        // The class name alone is not enough: any program can register it.
        let mut imposter = frame.clone();
        imposter.frame_host = false;
        assert_eq!(
            owner(&imposter),
            (500, 1),
            "not ApplicationFrameHost.exe: never re-attributed"
        );
        let list = window_infos(&[frame.clone()], &|pid| Some(pid as u64));
        assert_eq!(
            (list[0].0, list[0].1.owner.pid),
            (1, 42),
            "the frame is listed (captured) as the app's window"
        );
        // Suspended: the CoreWindow is gone, the frame stays with the host.
        frame.hosted.truncate(1);
        assert_eq!(owner(&frame), (500, 1));
        // Only the frame class is re-attributed, never an ordinary window.
        let mut other = raw(2, 7, [0, 0, 1, 1]);
        other.hosted = vec![(CORE_WINDOW_CLASS.into(), 42, 12)];
        assert_eq!(owner(&other), (7, 2));
    }

    #[test]
    fn window_owner_pid_attributes_store_frames_and_host_children_only() {
        let mut frame = raw(1, 500, [0, 0, 300, 400]);
        frame.class = FRAME_HOST_CLASS.into();
        frame.frame_host = true;
        frame.hosted = vec![
            ("ApplicationFrameTitleBarWindow".into(), 500, 11),
            (CORE_WINDOW_CLASS.into(), 42, 12),
        ];
        // 1. Store app ApplicationFrameWindow itself -> 42.
        assert_eq!(window_owner_pid(500, &frame), 42);
        // 2. Store app frame-host child (ApplicationFrameTitleBarWindow) -> 42.
        assert_eq!(window_owner_pid(500, &frame), 42);
        // 3. Store app CoreWindow or child -> 42.
        assert_eq!(window_owner_pid(42, &frame), 42);
        // 4. Unrelated third-party process child inside Store frame -> 999.
        assert_eq!(window_owner_pid(999, &frame), 999);

        // 5. Another Store app's frame -> 43 (never 42).
        let mut other_frame = frame.clone();
        other_frame.hwnd = 2;
        other_frame.hosted = vec![(CORE_WINDOW_CLASS.into(), 43, 13)];
        assert_eq!(window_owner_pid(500, &other_frame), 43);

        // 6. Suspended Store app frame (no CoreWindow child) -> 500.
        let mut suspended = frame.clone();
        suspended.hosted.truncate(1);
        assert_eq!(window_owner_pid(500, &suspended), 500);

        // 7. Imposter ApplicationFrameWindow (frame_host: false) -> 500.
        let mut imposter = frame;
        imposter.frame_host = false;
        assert_eq!(window_owner_pid(500, &imposter), 500);

        // 8. Ordinary window and out-of-process child.
        let ordinary = raw(10, 10, [0, 0, 200, 200]);
        assert_eq!(window_owner_pid(10, &ordinary), 10);
        assert_eq!(window_owner_pid(11, &ordinary), 11);
    }

    #[test]
    fn names_the_frame_host_image_in_any_folder_and_case() {
        assert!(is_frame_host_image(r"C:\Windows\System32\ApplicationFrameHost.exe"));
        assert!(is_frame_host_image(r"C:\WINDOWS\system32\applicationframehost.EXE"));
        // A look-alike name in a writable folder (not a user profile path, which the leak scan refuses).
        assert!(!is_frame_host_image(r"C:\Windows\Temp\ApplicationFrameHost.exe.evil"));
        assert!(!is_frame_host_image(r"C:\x\NotApplicationFrameHost.exe"));
        assert!(!is_frame_host_image(""));
    }

    #[test]
    fn binding_one_store_app_never_captures_another() {
        let frame = |hwnd, app_pid, core| RawWindow {
            class: FRAME_HOST_CLASS.into(),
            frame_host: true,
            hosted: vec![(CORE_WINDOW_CLASS.into(), app_pid, core)],
            ..raw(hwnd, 500, [0, 0, 100, 100])
        };
        let list = window_infos(&[frame(1, 42, 11), frame(2, 43, 12)], &|pid| Some(pid as u64));
        let calculator = TargetBinding {
            pid: 42,
            start_time: 42,
        };
        let order = paint_order(&list, calculator);
        assert_eq!(
            order.iter().map(|(h, _)| *h).collect::<Vec<_>>(),
            vec![1],
            "only Calculator's frame, not every Store app"
        );
        let host = TargetBinding {
            pid: 500,
            start_time: 500,
        };
        assert!(
            paint_order(&list, host).is_empty(),
            "the frame host owns no attributed frame"
        );
    }

    #[test]
    fn the_frame_host_itself_is_never_bound() {
        // Binding ApplicationFrameHost would share every frame it still owns,
        // such as a suspended Store app's (window 3, no CoreWindow). Refused
        // by any spelling of its name and by its pid.
        let frame = |hwnd, hosted: Vec<(String, u32, isize)>| RawWindow {
            class: FRAME_HOST_CLASS.into(),
            frame_host: true,
            hosted,
            ..raw(hwnd, 500, [0, 0, 400, 300])
        };
        let raws = [
            frame(1, vec![(CORE_WINDOW_CLASS.into(), 42, 11)]),
            frame(3, vec![("ApplicationFrameTitleBarWindow".into(), 500, 90)]),
        ];
        let list = window_infos(&raws, &|pid| Some(pid as u64));
        let image = |pid: u32| {
            Some(
                match pid {
                    500 => r"C:\Windows\System32\ApplicationFrameHost.exe",
                    42 => r"C:\Program Files\WindowsApps\Microsoft.WindowsNotepad_8wekyb3d8bbwe\Notepad\Notepad.exe",
                    _ => return None,
                }
                .to_string(),
            )
        };
        for spec in [
            "ApplicationFrameHost",
            "applicationframehost.EXE",
            r"C:\Windows\System32\ApplicationFrameHost.exe",
            "pid:500",
        ] {
            let e = find_target(&list, spec, &image).unwrap_err();
            assert!(e.contains("cannot share ApplicationFrameHost"), "{spec}: {e}");
        }
        // The Store app itself still binds, by name and by pid.
        assert_eq!(find_target(&list, "Notepad", &image).unwrap().pid, 42);
        assert_eq!(find_target(&list, "pid:42", &image).unwrap().pid, 42);
    }

    #[test]
    fn private_mode_paints_only_the_target_bottom_first() {
        let me = TargetBinding { pid: 10, start_time: 1 };
        let other = TargetBinding { pid: 11, start_time: 1 };
        let reused = TargetBinding { pid: 10, start_time: 2 };
        let w = |owner, x| WindowInfo {
            owner,
            rect: [x, 0.0, 10.0, 10.0],
            on_screen: true,
        };
        let list = vec![
            (1, w(me, 1.0)),
            (2, w(other, 2.0)),
            (3, w(reused, 3.0)),
            (4, w(me, 4.0)),
        ];
        assert_eq!(
            paint_order(&list, me),
            vec![(4, [4.0, 0.0, 10.0, 10.0]), (1, [1.0, 0.0, 10.0, 10.0])]
        );
    }

    #[test]
    fn keys_go_to_the_focus_then_caret_then_active_window() {
        assert_eq!(first_window(&[7, 8, 9], 1), 7);
        assert_eq!(
            first_window(&[0, 8, 9], 1),
            8,
            "no focus (app in the background): the caret's window"
        );
        assert_eq!(first_window(&[0, 0, 9], 1), 9);
        assert_eq!(first_window(&[0, 0, 0], 1), 1, "the topmost window last");
    }

    #[test]
    fn background_hit_test_finds_occluded_target_and_respects_target_z_order() {
        let me = TargetBinding { pid: 10, start_time: 1 };
        let other = TargetBinding { pid: 11, start_time: 1 };
        let reused = TargetBinding { pid: 10, start_time: 2 };
        let win = |owner, rect, on_screen| WindowInfo { owner, rect, on_screen };
        // Topmost first: another app's window covers everything, then an
        // off-screen window of the target, then two overlapping target windows.
        let list = vec![
            (99, win(other, [0.0, 0.0, 500.0, 500.0], true)),
            (98, win(reused, [0.0, 0.0, 500.0, 500.0], true)),
            (1, win(me, [10.0, 10.0, 200.0, 200.0], false)),
            (2, win(me, [50.0, 50.0, 100.0, 100.0], true)),
            (3, win(me, [10.0, 10.0, 200.0, 200.0], true)),
        ];
        // Covered by `other` and `reused`, still resolves the target's topmost window at the point.
        assert_eq!(window_at(&list, me, 75.0, 75.0), Some(2));
        // Outside window 2, inside window 3.
        assert_eq!(window_at(&list, me, 20.0, 20.0), Some(3));
        // Half-open bounds: top-left inclusive, bottom-right exclusive.
        assert_eq!(window_at(&list, me, 10.0, 10.0), Some(3));
        assert_eq!(window_at(&list, me, 210.0, 210.0), None);
        // Outside all target windows and non-finite points return None.
        assert_eq!(window_at(&list, me, 400.0, 400.0), None);
        assert_eq!(window_at(&list, me, f64::NAN, 75.0), None);
    }

    #[test]
    fn finds_the_target_by_executable_name() {
        assert!(exe_matches(r"C:\Windows\System32\notepad.exe", "Notepad"));
        assert!(exe_matches(r"C:\x\freefall-fixture.exe", "freefall-fixture.exe"));
        assert!(!exe_matches(r"C:\x\notepad++.exe", "notepad"));
        assert!(!exe_matches(r"C:\x\a.exe", ""));
        // The .exe suffix in any case, on either side.
        assert!(exe_matches("notepad.exe", "C:/Windows/Notepad.Exe"));
        assert!(exe_matches(r"C:\Apps\笔记.Pro.eXe", "笔记.pro"));
        assert!(!exe_matches("editor.exe.bak", "editor"));
        assert!(!exe_matches("editor.exe.exe", "editor"));
        assert!(!exe_matches(".ExE", ""));
        let a = TargetBinding { pid: 1, start_time: 5 };
        let b = TargetBinding { pid: 2, start_time: 6 };
        let w = |owner, on_screen| WindowInfo {
            owner,
            rect: [0.0, 0.0, 1.0, 1.0],
            on_screen,
        };
        let list = vec![(1, w(a, false)), (2, w(b, true)), (3, w(a, true))];
        let image = |pid: u32| {
            Some(if pid == 1 {
                r"C:\a\notepad.exe".to_string()
            } else {
                r"C:\b\calc.exe".to_string()
            })
        };
        assert_eq!(find_target(&list, "notepad", &image).unwrap(), a);
        assert_eq!(find_target(&list, "Notepad.ExE", &image).unwrap(), a);
        assert!(
            find_target(&list, "word", &image)
                .unwrap_err()
                .ends_with("start it first")
        );
    }

    #[test]
    fn the_selected_copy_is_bound_before_names_are_resolved() {
        // #53: two copies of one app. The front one used to win by name and
        // the selected one behind it was refused as changed.
        let front = TargetBinding { pid: 10, start_time: 100 };
        let back = TargetBinding { pid: 11, start_time: 200 };
        let w = |owner| WindowInfo { owner, rect: [0.0, 0.0, 1.0, 1.0], on_screen: true };
        let list = vec![(1, w(front)), (2, w(back))];
        let image = |_| Some(r"C:\t\freefall-fixture.exe".to_string());
        for spec in ["freefall-fixture", "pid:11"] {
            assert_eq!(find_selected(&list, spec, Some("11-200"), &image).unwrap(), back, "{spec}");
        }
        for spec in ["freefall-fixture", "pid:10"] {
            assert_eq!(find_selected(&list, spec, Some("10-100"), &image).unwrap(), front, "{spec}");
        }
        // Without a selection, the name still means the front copy.
        assert_eq!(find_selected(&list, "freefall-fixture", None, &image).unwrap(), front);
        // A reused pid (another creation time) or a closed copy: no fallback.
        for gone in ["11-1", "12-300"] {
            let e = find_selected(&list, "freefall-fixture", Some(gone), &image).unwrap_err();
            assert!(e.starts_with("The selected app closed"), "{gone}: {e}");
        }
        // A hidden selected copy is not bound either.
        let hidden = vec![(1, w(front)), (2, WindowInfo { on_screen: false, ..w(back) })];
        assert!(find_selected(&hidden, "freefall-fixture", Some("11-200"), &image).is_err());
        // The executable must still match the selected process.
        assert!(find_selected(&list, "notepad", Some("11-200"), &image).is_err());
        // Windows Terminal stays refused, selected or not.
        let terminal = |_| Some(r"C:\Program Files\WindowsApps\Terminal\WindowsTerminal.exe".to_string());
        for spec in ["WindowsTerminal", "pid:11"] {
            let e = find_selected(&list, spec, Some("11-200"), &terminal).unwrap_err();
            assert!(e.contains("cannot share Windows Terminal"), "{spec}: {e}");
        }
    }

    #[test]
    fn a_console_program_in_windows_terminal_is_never_bound_to_the_terminal() {
        // public #919, Windows 11: `--private cmd` and `--private powershell`
        // found nothing while both ran, because Windows Terminal owns their
        // windows. Private mode must never fall back to the Terminal (it
        // would share every Terminal window and every tab), and the hint
        // must not tell the user to bind it either.
        let terminal = TargetBinding { pid: 1, start_time: 5 };
        let w = |on_screen| WindowInfo {
            owner: terminal,
            rect: [0.0, 0.0, 1.0, 1.0],
            on_screen,
        };
        let list = vec![(1, w(true)), (2, w(true))];
        let image = |_| Some(r"C:\Program Files\WindowsApps\Terminal\WindowsTerminal.exe".to_string());
        for (name, stem) in [
            ("cmd", "cmd"),
            ("powershell.exe", "powershell.exe"),
            (r"C:\x\pwsh", "pwsh"),
        ] {
            let e = find_target(&list, name, &image).unwrap_err();
            assert!(e.contains("Private mode cannot share it"), "{e}");
            assert!(e.contains(&format!("(conhost.exe {stem})")), "{e}");
            assert!(!e.contains("--private"), "never points at the Terminal: {e}");
        }
        // Naming the Terminal itself is refused (see the test below).
        assert!(find_target(&list, "windowsterminal", &image).is_err());
        // No Terminal on screen: the plain message.
        let hidden = vec![(1, w(false))];
        assert!(
            find_target(&hidden, "cmd", &image)
                .unwrap_err()
                .ends_with("start it first")
        );
    }

    #[test]
    fn windows_terminal_itself_is_refused_in_any_case() {
        // Windows Terminal holds many tabs, so binding it could show or type
        // into the wrong one: `--private WindowsTerminal` is refused even
        // when a Terminal window is on screen, and no window is bound.
        let terminal = TargetBinding { pid: 1, start_time: 5 };
        let w = WindowInfo {
            owner: terminal,
            rect: [0.0, 0.0, 1.0, 1.0],
            on_screen: true,
        };
        let list = vec![(1, w.clone())];
        let image = |_| Some(r"C:\Program Files\WindowsApps\Terminal\WindowsTerminal.exe".to_string());
        for name in [
            "WindowsTerminal",
            "windowsterminal",
            "WINDOWSTERMINAL",
            "WindowsTerminal.exe",
            "windowsterminal.EXE",
            r"C:\Program Files\WindowsApps\Terminal\WindowsTerminal.exe",
        ] {
            let e = find_target(&list, name, &image).unwrap_err();
            assert!(e.contains("cannot share Windows Terminal"), "{name}: {e}");
            assert!(e.contains("console window of its own"), "{name}: {e}");
            assert!(!e.contains("--private WindowsTerminal"), "{name}: {e}");
        }
        // Refused with no Terminal on screen too.
        assert!(
            find_target(&[], "WindowsTerminal", &image)
                .unwrap_err()
                .contains("cannot share Windows Terminal")
        );
        // The shell's own console window (conhost) is still accepted.
        let shell = TargetBinding { pid: 2, start_time: 7 };
        let list = vec![(1, w.clone()), (2, WindowInfo { owner: shell, ..w })];
        let image = |pid: u32| {
            Some(if pid == 1 {
                r"C:\Program Files\WindowsApps\Terminal\WindowsTerminal.exe".to_string()
            } else {
                r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe".to_string()
            })
        };
        assert_eq!(find_target(&list, "powershell", &image).unwrap(), shell);
        assert_eq!(find_target(&list, "PowerShell.exe", &image).unwrap(), shell);
    }

    #[test]
    fn a_clicked_text_field_outranks_focus_on_the_frame_but_not_focus_on_a_control() {
        let child = |hwnd: isize| ChildWindow {
            hwnd,
            class: "Edit".into(),
            visible: true,
            enabled: true,
            has_area: true,
            password: false,
            read_only: false,
            under_clicked: false,
        };
        let two = [child(30), child(31)];
        // The frame (top 1, active 1) holds focus after a posted click on field 31.
        assert_eq!(
            background_key_target(&[1, 0], Some(31), &two, 1, 1),
            KeyTarget::ClickedText(31)
        );
        // The active window differs from the top one: still a frame.
        assert_eq!(
            background_key_target(&[5, 0], Some(31), &two, 5, 1),
            KeyTarget::ClickedText(31)
        );
        // Nothing clicked: the frame keeps the keys, as before.
        assert_eq!(background_key_target(&[1, 0], None, &two, 1, 1), KeyTarget::Focus(1));
        // The click was on something that is no text field: the frame keeps them.
        assert_eq!(
            background_key_target(&[1, 0], Some(77), &two, 1, 1),
            KeyTarget::Focus(1)
        );
        // A control has focus: it wins over an older click.
        assert_eq!(
            background_key_target(&[30, 0], Some(31), &two, 1, 1),
            KeyTarget::Focus(30)
        );
        assert_eq!(
            background_key_target(&[0, 30], Some(31), &two, 1, 1),
            KeyTarget::Focus(30)
        );
    }

    #[test]
    fn background_key_target_selects_writable_child_and_skips_passwords() {
        let child = |hwnd, class: &str| ChildWindow {
            hwnd,
            class: class.into(),
            visible: true,
            enabled: true,
            has_area: true,
            password: false,
            read_only: false,
            under_clicked: false,
        };
        // Foreground focus or caret wins first.
        assert_eq!(
            background_key_target(&[7, 0], Some(9), &[child(10, "RichEditD2DPT")], 1, 1),
            KeyTarget::Focus(7)
        );
        assert_eq!(
            background_key_target(&[0, 8], None, &[child(10, "RichEditD2DPT")], 1, 1),
            KeyTarget::Focus(8)
        );

        // Windows 11 Notepad in background: inactive tab is hidden, active tab
        // RichEditD2DPT is unique visible writable text child (never outer frame 1).
        let mut hidden_tab = child(11, "RichEditD2DPT");
        hidden_tab.visible = false;
        let notepad_children = vec![
            child(10, "NotepadTextBox"),
            child(12, "RichEditD2DPT"),
            hidden_tab,
            child(13, "Windows.UI.Composition.DesktopWindowContentBridge"),
        ];
        assert_eq!(
            background_key_target(&[0, 0], None, &notepad_children, 1, 1),
            KeyTarget::UniqueText(12)
        );

        // Clicking the NotepadTextBox wrapper still selects its RichEditD2DPT child.
        let mut clicked_wrapper = notepad_children.clone();
        clicked_wrapper[1].under_clicked = true;
        assert_eq!(
            background_key_target(&[0, 0], Some(10), &clicked_wrapper, 1, 1),
            KeyTarget::ClickedText(12)
        );

        // Password and read-only edits are never auto-selected; FreefallFixture's
        // single plain EDIT is chosen over its ES_PASSWORD field.
        let mut pw = child(21, "EDIT");
        pw.password = true;
        let mut ro = child(22, "Edit");
        ro.read_only = true;
        let fixture_children = vec![child(20, "EDIT"), pw, ro, child(23, "BUTTON")];
        assert_eq!(
            background_key_target(&[0, 0], None, &fixture_children, 1, 1),
            KeyTarget::UniqueText(20)
        );

        // Multiple writable fields without focus or click report AmbiguousText;
        // clicking one selects it cleanly.
        let two_fields = vec![child(30, "EDIT"), child(31, "EDIT")];
        assert_eq!(
            background_key_target(&[0, 0], None, &two_fields, 1, 1),
            KeyTarget::AmbiguousText(1)
        );
        assert_eq!(
            background_key_target(&[0, 0], Some(31), &two_fields, 1, 1),
            KeyTarget::ClickedText(31)
        );

        // Custom pane with no Win32 Edit children uses last_clicked if non-top.
        let custom = vec![child(40, "CustomEditorPane")];
        assert_eq!(
            background_key_target(&[0, 0], Some(40), &custom, 1, 1),
            KeyTarget::Clicked(40)
        );
        assert_eq!(
            background_key_target(&[0, 0], None, &custom, 99, 1),
            KeyTarget::TopFallback(99)
        );
    }

    #[test]
    fn desktop_taskbar_and_desktop_window_classes_are_the_shell() {
        for class in [
            "Progman",
            "WorkerW",
            "Shell_TrayWnd",
            "Shell_SecondaryTrayWnd",
            "#32769",
        ] {
            assert!(is_shell_window(class), "{class}");
        }
        for class in [
            "CabinetWClass",
            "ExploreWClass",
            "Notepad",
            "Chrome_WidgetWin_1",
            "progman",
            "",
        ] {
            assert!(!is_shell_window(class), "{class}");
        }
    }

    #[test]
    fn the_taskbar_and_desktop_never_belong_to_an_app() {
        // Seen on Windows 11: the shell (pid 10) draws the always-on-top
        // taskbar and the desktop; File Explorer (pid 20) is below the taskbar.
        let shell = |class: &str, bounds| RawWindow {
            class: class.into(),
            ..raw(1, 10, bounds)
        };
        let explorer = RawWindow {
            class: "CabinetWClass".into(),
            ..raw(2, 20, [673, 0, 1798, 634])
        };
        let mut raws = vec![
            shell("Shell_TrayWnd", [0, 0, 48, 1080]),
            explorer,
            shell("Shell_SecondaryTrayWnd", [1920, 1040, 3840, 1080]),
            shell("WorkerW", [0, 0, 1920, 1080]),
            shell("Progman", [0, 0, 1920, 1080]),
        ];
        for (i, w) in raws.iter_mut().enumerate() {
            w.hwnd = i as isize + 1;
        }
        let list = window_infos(&raws, &|pid| Some(pid as u64));
        assert_eq!(list.iter().map(|(h, _)| *h).collect::<Vec<_>>(), [2], "{list:?}");
        let image = |_| Some(r"C:\Windows\explorer.exe".to_string());
        let target = find_target(&list, "explorer", &image).unwrap();
        assert_eq!(target.pid, 20, "the File Explorer window, not the taskbar");
        // Even when File Explorer runs in the shell's own process, only its
        // own window is captured and read.
        let same = window_infos(
            &raws
                .iter()
                .map(|w| RawWindow { pid: 10, ..w.clone() })
                .collect::<Vec<_>>(),
            &|pid| Some(pid as u64),
        );
        let shell_binding = TargetBinding {
            pid: 10,
            start_time: 10,
        };
        assert_eq!(paint_order(&same, shell_binding), [(2, [673.0, 0.0, 1125.0, 634.0])]);
    }

    #[test]
    fn a_file_explorer_bound_by_pid_never_brings_the_taskbar_or_desktop() {
        // The desktop app passes `--private pid:N` from the approved identity
        // (issue 17). File Explorer in the shell's own process (pid 10): the
        // pid binds the process, and only the File Explorer window is listed,
        // captured or read.
        let raws: Vec<RawWindow> = [
            ("Shell_TrayWnd", [0, 0, 1920, 48]),
            ("CabinetWClass", [673, 0, 1798, 634]),
            ("Progman", [0, 0, 1920, 1080]),
            ("WorkerW", [0, 0, 1920, 1080]),
        ]
        .iter()
        .enumerate()
        .map(|(i, (class, bounds))| RawWindow {
            class: (*class).into(),
            ..raw(i as isize + 1, 10, *bounds)
        })
        .collect();
        let list = window_infos(&raws, &|pid| Some(pid as u64));
        let image = |_| Some(r"C:\Windows\explorer.exe".to_string());
        let target = find_target(&list, "pid:10", &image).unwrap();
        assert_eq!(target.pid, 10);
        assert_eq!(paint_order(&list, target), [(2, [673.0, 0.0, 1125.0, 634.0])]);
        assert_eq!(session_app_name("pid:10", Some(r"C:\Windows\explorer.exe")), "explorer");
    }

    #[test]
    fn a_pid_target_is_named_by_its_app_for_the_session() {
        assert_eq!(app_name(r"C:\Windows\System32\notepad.exe"), "notepad");
        assert_eq!(app_name("Notepad"), "Notepad");
        assert_eq!(session_app_name("pid:42", Some(r"C:\a\Same.exe")), "Same");
        assert_eq!(
            session_app_name("pid:42", None),
            "pid:42",
            "no image: the spec, never empty"
        );
        assert_eq!(session_app_name("notepad", Some(r"C:\a\other.exe")), "notepad");
    }

    #[test]
    fn finds_one_process_by_pid_when_a_name_cannot_pick_it() {
        let first = TargetBinding { pid: 1, start_time: 5 };
        let second = TargetBinding { pid: 2, start_time: 6 };
        let w = |owner, on_screen| WindowInfo {
            owner,
            rect: [0.0, 0.0, 1.0, 1.0],
            on_screen,
        };
        // Two instances of one app: one executable, two processes, in
        // z-order (topmost first), plus an off-screen window of the first.
        let list = vec![(1, w(first, true)), (2, w(second, true)), (3, w(first, false))];
        let image = |_pid: u32| Some(r"C:\a\same.exe".to_string());
        // The name can only take the topmost instance; pid:N takes that process.
        assert_eq!(find_target(&list, "same", &image).unwrap(), first);
        assert_eq!(find_target(&list, "pid:2", &image).unwrap(), second);
        assert_eq!(find_target(&list, "pid:1", &image).unwrap(), first);
        // The pid's window must be on screen, like the name path's.
        let hidden = TargetBinding { pid: 3, start_time: 7 };
        let only_hidden = vec![(1, w(hidden, false))];
        assert_eq!(
            find_target(&only_hidden, "pid:3", &image).unwrap_err(),
            "no visible window of process 3; start it first"
        );
        assert!(find_target(&list, "pid:99", &image).is_err());
        // `pid:` needs a number; anything else is still a name.
        assert_eq!(find_target(&list, "pid:x", &image).unwrap_err(), "pid:N needs a number");
        assert!(find_target(&list, "pid:", &image).is_err());
        // Windows Terminal is refused by pid too: the reason is what its
        // window holds, not what the process is called (public #919).
        let terminal_image = |pid: u32| {
            Some(if pid == 2 {
                r"C:\Program Files\WindowsApps\Terminal\WindowsTerminal.exe".to_string()
            } else {
                r"C:\a\same.exe".to_string()
            })
        };
        let e = find_target(&list, "pid:2", &terminal_image).unwrap_err();
        assert!(e.contains("cannot share Windows Terminal"), "{e}");
        assert_eq!(find_target(&list, "pid:1", &terminal_image).unwrap(), first);
    }

    /// Reference implementation of the old `ax::WinAx::tree` discovery path:
    /// full `window_infos` + `paint_order` + `owner` resolution.
    fn old_tree_windows(
        raws: &[RawWindow],
        target: TargetBinding,
        start_time: &dyn Fn(u32) -> Option<u64>,
    ) -> Vec<(isize, isize)> {
        paint_order(&window_infos(raws, start_time), target)
            .into_iter()
            .filter_map(|(hwnd, _)| {
                let w = raws.iter().find(|r| r.hwnd == hwnd)?;
                let (pid, root) = owner(w);
                (pid == target.pid).then_some((hwnd, root))
            })
            .collect()
    }

    struct CountingQuery<'a> {
        raws: &'a [RawWindow],
        start: &'a dyn Fn(u32) -> Option<u64>,
        visible: Vec<isize>,
        iconic: Vec<isize>,
        class_name: Vec<isize>,
        pid: Vec<isize>,
        cloaked: Vec<isize>,
        frame_host: Vec<u32>,
        hosted: Vec<isize>,
        bounds: Vec<isize>,
        start_time: Vec<u32>,
    }

    impl<'a> CountingQuery<'a> {
        fn new(raws: &'a [RawWindow], start: &'a dyn Fn(u32) -> Option<u64>) -> Self {
            Self {
                raws,
                start,
                visible: Vec::new(),
                iconic: Vec::new(),
                class_name: Vec::new(),
                pid: Vec::new(),
                cloaked: Vec::new(),
                frame_host: Vec::new(),
                hosted: Vec::new(),
                bounds: Vec::new(),
                start_time: Vec::new(),
            }
        }

        fn find(&self, hwnd: isize) -> &RawWindow {
            self.raws.iter().find(|w| w.hwnd == hwnd).expect("hwnd in snapshot")
        }
    }

    impl WindowQuery for CountingQuery<'_> {
        fn is_visible(&mut self, hwnd: isize) -> bool {
            self.visible.push(hwnd);
            self.find(hwnd).visible
        }

        fn is_iconic(&mut self, hwnd: isize) -> bool {
            self.iconic.push(hwnd);
            self.find(hwnd).iconic
        }

        fn class_name(&mut self, hwnd: isize) -> String {
            self.class_name.push(hwnd);
            self.find(hwnd).class.clone()
        }

        fn pid(&mut self, hwnd: isize) -> u32 {
            self.pid.push(hwnd);
            self.find(hwnd).pid
        }

        fn is_cloaked(&mut self, hwnd: isize) -> bool {
            self.cloaked.push(hwnd);
            self.find(hwnd).cloaked
        }

        fn is_frame_host(&mut self, pid: u32) -> bool {
            self.frame_host.push(pid);
            self.raws.iter().any(|w| w.pid == pid && w.frame_host)
        }

        fn hosted(&mut self, hwnd: isize) -> Vec<(String, u32, isize)> {
            self.hosted.push(hwnd);
            self.find(hwnd).hosted.clone()
        }

        fn bounds(&mut self, hwnd: isize) -> [i32; 4] {
            self.bounds.push(hwnd);
            self.find(hwnd).bounds
        }

        fn start_time(&mut self, pid: u32) -> Option<u64> {
            self.start_time.push(pid);
            (self.start)(pid)
        }
    }

    #[test]
    fn target_tree_windows_matches_paint_order_with_mixed_owners_and_skips_unrelated_work() {
        let target = TargetBinding {
            pid: 10,
            start_time: 1000,
        };
        let mut hidden_other = raw(1, 20, [0, 0, 400, 300]);
        hidden_other.visible = false;
        let mut hidden_target = raw(2, 10, [0, 0, 400, 300]);
        hidden_target.visible = false;
        let mut minimized_other = raw(3, 21, [0, 0, 400, 300]);
        minimized_other.iconic = true;
        let mut minimized_target = raw(4, 10, [0, 0, 400, 300]);
        minimized_target.iconic = true;
        let shell_target = RawWindow {
            class: "Shell_TrayWnd".into(),
            ..raw(5, 10, [0, 0, 1920, 48])
        };
        let shell_other = RawWindow {
            class: "Progman".into(),
            ..raw(6, 22, [0, 0, 1920, 1080])
        };
        let other_top = RawWindow {
            class: "Chrome_WidgetWin_1".into(),
            ..raw(7, 23, [0, 0, 800, 600])
        };
        let target_popup = RawWindow {
            class: "#32768".into(),
            tool: true,
            ..raw(8, 10, [100, 100, 260, 220])
        };
        let mut cloaked_target = raw(9, 10, [0, 0, 400, 300]);
        cloaked_target.cloaked = true;
        let zero_area_target = raw(10, 10, [50, 50, 50, 200]);
        let inverted_target = raw(11, 10, [200, 200, 100, 100]);
        let other_mid = RawWindow {
            class: "Notepad".into(),
            ..raw(12, 24, [10, 10, 500, 500])
        };
        let target_main = RawWindow {
            class: "CabinetWClass".into(),
            ..raw(13, 10, [20, 20, 900, 700])
        };

        // Topmost first, as EnumWindows produces them.
        let raws = [
            hidden_other,
            other_top,
            shell_target,
            target_popup,
            minimized_other,
            cloaked_target,
            zero_area_target,
            other_mid,
            hidden_target,
            minimized_target,
            inverted_target,
            target_main,
            shell_other,
        ];
        let hwnds: Vec<isize> = raws.iter().map(|w| w.hwnd).collect();
        let start = |pid: u32| Some(pid as u64 * 100);

        let old = old_tree_windows(&raws, target, &start);
        let mut query = CountingQuery::new(&raws, &start);
        let new = target_tree_windows(&hwnds, target, &mut query);

        assert_eq!(new, old);
        assert_eq!(
            new,
            vec![(13, 13), (8, 8)],
            "bottom first, tool popup kept, shell dropped"
        );

        // Hidden windows stop at is_visible.
        assert!(!query.iconic.contains(&1));
        assert!(!query.iconic.contains(&2));
        // Minimized windows stop at is_iconic.
        assert!(!query.class_name.contains(&3));
        assert!(!query.class_name.contains(&4));
        // Shell windows stop before pid/DWM/bounds/start_time.
        assert!(!query.pid.contains(&5));
        assert!(!query.pid.contains(&6));
        // Unrelated visible ordinary windows never touch DWM, bounds, frame host or start_time.
        for unrelated in [1, 3, 6, 7, 12] {
            assert!(!query.cloaked.contains(&unrelated), "cloaked queried on {unrelated}");
            assert!(!query.bounds.contains(&unrelated), "bounds queried on {unrelated}");
        }
        assert!(query.frame_host.is_empty());
        assert!(query.hosted.is_empty());
        // Cloaked target window skips bounds; zero-area and inverted target windows skip start_time.
        assert!(!query.bounds.contains(&9));
        assert_eq!(query.bounds, vec![13, 11, 10, 8]);
        assert_eq!(
            query.start_time,
            vec![10, 10],
            "start_time only for on-screen target windows"
        );
    }

    #[test]
    fn target_tree_windows_matches_hosted_store_frames_imposters_and_suspended() {
        let host_pid = 500;
        let imposter_pid = 600;
        let app_a = TargetBinding {
            pid: 42,
            start_time: 4200,
        };
        let app_b = TargetBinding {
            pid: 43,
            start_time: 4300,
        };
        let imposter_target = TargetBinding {
            pid: imposter_pid,
            start_time: 60000,
        };
        let host_target = TargetBinding {
            pid: host_pid,
            start_time: 50000,
        };

        let store_frame = |hwnd, hosted: Vec<(String, u32, isize)>| RawWindow {
            class: FRAME_HOST_CLASS.into(),
            frame_host: true,
            hosted,
            ..raw(hwnd, host_pid, [0, 0, 500, 400])
        };

        let mut hidden_frame = store_frame(1, vec![(CORE_WINDOW_CLASS.into(), 42, 101)]);
        hidden_frame.visible = false;
        let mut cloaked_frame = store_frame(2, vec![(CORE_WINDOW_CLASS.into(), 42, 102)]);
        cloaked_frame.cloaked = true;
        let other_store_frame = store_frame(3, vec![(CORE_WINDOW_CLASS.into(), 43, 103)]);
        // Multiple children: titlebar, host-pid CoreWindow (ignored), then app A's CoreWindow.
        let app_a_frame_top = store_frame(
            4,
            vec![
                ("ApplicationFrameTitleBarWindow".into(), host_pid, 1040),
                (CORE_WINDOW_CLASS.into(), host_pid, 1041),
                (CORE_WINDOW_CLASS.into(), 42, 104),
                (CORE_WINDOW_CLASS.into(), 43, 1042),
            ],
        );
        let imposter_frame = RawWindow {
            class: FRAME_HOST_CLASS.into(),
            frame_host: false,
            hosted: vec![(CORE_WINDOW_CLASS.into(), 42, 105)],
            ..raw(5, imposter_pid, [0, 0, 300, 300])
        };
        let suspended_frame = store_frame(6, vec![("ApplicationFrameTitleBarWindow".into(), host_pid, 1060)]);
        let app_a_classic = RawWindow {
            class: "AppDialog".into(),
            ..raw(7, 42, [10, 10, 210, 210])
        };
        let app_a_frame_bottom = store_frame(8, vec![(CORE_WINDOW_CLASS.into(), 42, 108)]);
        let unrelated = RawWindow {
            class: "OtherApp".into(),
            ..raw(9, 99, [0, 0, 800, 600])
        };

        let raws = [
            hidden_frame,
            cloaked_frame,
            other_store_frame,
            app_a_frame_top,
            imposter_frame,
            suspended_frame,
            app_a_classic,
            app_a_frame_bottom,
            unrelated,
        ];
        let hwnds: Vec<isize> = raws.iter().map(|w| w.hwnd).collect();
        let start = |pid: u32| Some(pid as u64 * 100);

        for target in [app_a, app_b, imposter_target, host_target] {
            let old = old_tree_windows(&raws, target, &start);
            let mut query = CountingQuery::new(&raws, &start);
            let new = target_tree_windows(&hwnds, target, &mut query);
            assert_eq!(new, old, "parity mismatch for {target:?}");

            // Hidden and cloaked Store frames never run image_path or EnumChildWindows.
            assert!(!query.hosted.contains(&1));
            assert!(!query.hosted.contains(&2));
            // Imposter frame (frame_host: false) never runs EnumChildWindows.
            assert!(!query.hosted.contains(&5));
            // Unrelated ordinary window never touches DWM, bounds or start_time.
            assert!(!query.cloaked.contains(&9));
            assert!(!query.bounds.contains(&9));
            assert!(!query.start_time.contains(&99));
        }

        // Verify concrete outputs and call savings for Store app A.
        let mut query = CountingQuery::new(&raws, &start);
        let got = target_tree_windows(&hwnds, app_a, &mut query);
        assert_eq!(got, vec![(8, 108), (7, 7), (4, 104)]);
        assert!(!query.bounds.contains(&3), "other Store app frame skips bounds");
        assert!(!query.bounds.contains(&5), "imposter frame skips bounds");
        assert!(!query.bounds.contains(&6), "suspended frame skips bounds");
        assert_eq!(query.start_time, vec![42, 42, 42]);

        // Verify frame host sees only the uncloaked suspended frame, never attributed frames.
        let mut host_query = CountingQuery::new(&raws, &start);
        assert_eq!(target_tree_windows(&hwnds, host_target, &mut host_query), vec![(6, 6)]);
    }

    #[test]
    fn target_tree_windows_matches_on_pid_reuse_and_failed_checks() {
        let target = TargetBinding {
            pid: 42,
            start_time: 1000,
        };
        let store_frame = RawWindow {
            class: FRAME_HOST_CLASS.into(),
            frame_host: true,
            hosted: vec![(CORE_WINDOW_CLASS.into(), 42, 201)],
            ..raw(2, 500, [0, 0, 500, 400])
        };
        let raws = [
            raw(1, 42, [0, 0, 400, 300]),
            store_frame,
            raw(3, 43, [0, 0, 400, 300]),
            // Failed bounds query -> [0, 0, 0, 0].
            raw(4, 42, [0, 0, 0, 0]),
            // Failed pid query -> 0.
            raw(5, 0, [0, 0, 400, 300]),
            // Failed class name query -> "".
            RawWindow {
                class: String::new(),
                ..raw(6, 42, [0, 0, 100, 100])
            },
            // Failed image_path -> frame_host false.
            RawWindow {
                class: FRAME_HOST_CLASS.into(),
                frame_host: false,
                hosted: vec![(CORE_WINDOW_CLASS.into(), 42, 701)],
                ..raw(7, 501, [0, 0, 400, 300])
            },
            // Failed EnumChildWindows -> hosted empty.
            RawWindow {
                class: FRAME_HOST_CLASS.into(),
                frame_host: true,
                hosted: Vec::new(),
                ..raw(8, 500, [0, 0, 400, 300])
            },
        ];
        let hwnds: Vec<isize> = raws.iter().map(|w| w.hwnd).collect();

        // 1. Healthy target: matches classic window, Store frame, and empty-class window; drops failed checks.
        let healthy = |pid: u32| Some(if pid == 42 || pid == 43 { 1000 } else { 5000 });
        let mut q = CountingQuery::new(&raws, &healthy);
        assert_eq!(
            target_tree_windows(&hwnds, target, &mut q),
            old_tree_windows(&raws, target, &healthy)
        );
        assert_eq!(
            target_tree_windows(&hwnds, target, &mut CountingQuery::new(&raws, &healthy)),
            vec![(6, 6), (2, 201), (1, 1)]
        );
        assert!(
            !q.start_time.contains(&43),
            "other pid with same start time never queried"
        );

        // 2. PID reuse: pid 42 now has a different creation time -> nothing matches.
        let reused = |pid: u32| Some(if pid == 42 { 2000 } else { 1000 });
        assert_eq!(
            target_tree_windows(&hwnds, target, &mut CountingQuery::new(&raws, &reused)),
            old_tree_windows(&raws, target, &reused)
        );
        assert!(target_tree_windows(&hwnds, target, &mut CountingQuery::new(&raws, &reused)).is_empty());

        // 3. Failed start_time (exited process or OpenProcess/GetProcessTimes error) -> nothing matches.
        let failed = |_pid: u32| None;
        assert_eq!(
            target_tree_windows(&hwnds, target, &mut CountingQuery::new(&raws, &failed)),
            old_tree_windows(&raws, target, &failed)
        );
        assert!(target_tree_windows(&hwnds, target, &mut CountingQuery::new(&raws, &failed)).is_empty());

        // 4. Failed EnumWindows (empty hwnd list) -> nothing matches.
        assert_eq!(
            target_tree_windows(&[], target, &mut CountingQuery::new(&raws, &healthy)),
            old_tree_windows(&[], target, &healthy)
        );
    }
}

#[cfg(test)]
mod layout_tests {
    use super::{display_id, stale_monitor_keys};

    fn m(handle: isize, rect: [i32; 4]) -> (isize, [i32; 4]) {
        (handle, rect)
    }

    #[test]
    fn private_display_tracks_the_original_monitor_after_an_insertion() {
        let initial = [10, 20];
        let live = [
            m(10, [0, 0, 100, 100]),
            m(30, [-100, 0, 0, 100]),
            m(20, [100, 20, 300, 120]),
        ];
        let (_, bounds) = live
            .iter()
            .enumerate()
            .find_map(|(i, m)| (display_id(Some(&initial), i, m.0) == Some(2)).then_some(m))
            .unwrap();
        assert_eq!(*bounds, [100, 20, 300, 120]);
    }

    #[test]
    fn a_replacement_monitor_cannot_take_over_a_private_display_id() {
        assert_eq!(display_id(Some(&[10, 20]), 1, 30), None);
    }

    #[test]
    fn only_full_screen_follows_a_new_primary_monitor() {
        assert_eq!(display_id(None, 0, 20), Some(1));
        assert_eq!(display_id(Some(&[10, 20]), 0, 20), Some(2));
    }

    #[test]
    fn unchanged_layout_keeps_every_stream() {
        let a = vec![m(1, [0, 0, 100, 100]), m(2, [100, 0, 100, 100])];
        assert!(stale_monitor_keys(&a, &a).is_empty());
    }

    #[test]
    fn moved_monitor_drops_only_its_stream() {
        let old = vec![m(1, [0, 0, 100, 100]), m(2, [100, 156, 200, 200])];
        let new = vec![m(1, [0, 0, 100, 100]), m(2, [100, 0, 200, 200])];
        assert_eq!(stale_monitor_keys(&old, &new), vec![-2]);
    }

    #[test]
    fn replugged_or_reordered_monitors_drop_their_streams() {
        let old = vec![m(1, [0, 0, 100, 100]), m(2, [100, 0, 100, 100])];
        let new = vec![m(7, [0, 0, 100, 100]), m(8, [100, 0, 100, 100])];
        assert_eq!(stale_monitor_keys(&old, &new), vec![-1, -2]);
        let shorter = vec![m(1, [0, 0, 100, 100])];
        assert_eq!(stale_monitor_keys(&old, &shorter), vec![-2]);
    }
}
