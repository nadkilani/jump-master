//! Process identity (OpenProcess plus GetProcessTimes) and the top-level
//! window list (EnumWindows, visible, not cloaked). The decisions are in
//! [`crate::winlist`]; this only reads the raw values.

use std::ffi::c_void;

use freefall_client_core::privacy::{ProcessProbe, TargetBinding, WindowInfo};
use windows::Win32::Foundation::{CloseHandle, FILETIME, HANDLE, HWND, LPARAM, RECT, WAIT_TIMEOUT};
use windows::Win32::Graphics::Dwm::{DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS, DwmGetWindowAttribute};
use windows::Win32::System::Threading::{
    GetProcessTimes, OpenProcess, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION, PROCESS_SYNCHRONIZE,
    QueryFullProcessImageNameW, WaitForSingleObject,
};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumChildWindows, EnumWindows, GA_ROOT, GWL_EXSTYLE, GetAncestor, GetClassNameW, GetWindowLongPtrW, GetWindowRect,
    GetWindowThreadProcessId, IsIconic, IsWindowVisible, WS_EX_APPWINDOW, WS_EX_TOOLWINDOW,
};
use windows::core::{BOOL, PWSTR};

use crate::winlist::{self, RawWindow};

struct Process(HANDLE);

impl Drop for Process {
    fn drop(&mut self) {
        // SAFETY: the handle came from OpenProcess and is closed once.
        unsafe {
            let _ = CloseHandle(self.0);
        }
    }
}

fn open(pid: u32) -> Option<Process> {
    if pid == 0 {
        return None;
    }
    // SAFETY: query access plus SYNCHRONIZE (to tell a live process from an
    // exited one); the handle is owned by Process.
    unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_SYNCHRONIZE, false, pid) }
        .ok()
        .map(Process)
}

/// The creation time of a running process (FILETIME ticks), None when the
/// pid is gone, has exited, or cannot be opened.
pub fn start_time(pid: u32) -> Option<u64> {
    let p = open(pid)?;
    // A process object outlives its process while anyone holds a handle.
    // Signalled means exited. (GetProcessTimes' exit time is undefined while
    // the process runs, so it cannot answer this.)
    // SAFETY: a zero timeout wait on a handle we own.
    if unsafe { WaitForSingleObject(p.0, 0) } != WAIT_TIMEOUT {
        return None;
    }
    let (mut created, mut exited, mut kernel, mut user) = (
        FILETIME::default(),
        FILETIME::default(),
        FILETIME::default(),
        FILETIME::default(),
    );
    // SAFETY: four valid out pointers for the duration of the call.
    unsafe { GetProcessTimes(p.0, &mut created, &mut exited, &mut kernel, &mut user) }.ok()?;
    let t = winlist::filetime(created.dwLowDateTime, created.dwHighDateTime);
    (t != 0).then_some(t)
}

/// [`start_time`] remembered per pid for one read (a tree has thousands of
/// nodes from a handful of processes).
pub fn memo_start_time() -> impl Fn(u32) -> Option<u64> {
    let seen = std::cell::RefCell::new(std::collections::HashMap::new());
    move |pid| *seen.borrow_mut().entry(pid).or_insert_with(|| start_time(pid))
}

/// Full image path of a process (for `--private NAME`).
pub fn image_path(pid: u32) -> Option<String> {
    let p = open(pid)?;
    let mut buf = vec![0u16; 1024];
    let mut len = buf.len() as u32;
    // SAFETY: buf holds len u16s; len is updated to the written length.
    unsafe { QueryFullProcessImageNameW(p.0, PROCESS_NAME_WIN32, PWSTR(buf.as_mut_ptr()), &mut len) }.ok()?;
    Some(String::from_utf16_lossy(&buf[..len as usize]))
}

pub fn hwnd(raw: isize) -> HWND {
    HWND(raw as *mut c_void)
}

pub fn pid_of(h: HWND) -> u32 {
    let mut pid = 0u32;
    // SAFETY: valid out pointer; an invalid hwnd yields pid 0.
    unsafe { GetWindowThreadProcessId(h, Some(&mut pid)) };
    pid
}

unsafe extern "system" fn collect(h: HWND, lparam: LPARAM) -> BOOL {
    // SAFETY: lparam is the &mut Vec<HWND> passed to EnumWindows or
    // EnumChildWindows below, alive for the call.
    let out = unsafe { &mut *(lparam.0 as *mut Vec<HWND>) };
    out.push(h);
    BOOL(1)
}

fn top_level_hwnds() -> Vec<HWND> {
    let mut hwnds: Vec<HWND> = Vec::new();
    // SAFETY: the callback only pushes into `hwnds`, which outlives the call.
    if unsafe { EnumWindows(Some(collect), LPARAM(&mut hwnds as *mut Vec<HWND> as isize)) }.is_err() {
        return Vec::new();
    }
    hwnds
}

/// Every top-level window, topmost first.
pub fn raw_windows() -> Vec<RawWindow> {
    top_level_hwnds().into_iter().map(raw_window).collect()
}

/// One window by handle, for a foreground window [`raw_windows`] does not
/// list: Start, Search and other shell surfaces are not "desktop app"
/// windows, and EnumWindows leaves those out.
pub fn raw_window_of(h: isize) -> RawWindow {
    raw_window(hwnd(h))
}

pub fn class_name(h: HWND) -> String {
    let mut buf = [0u16; 256];
    // SAFETY: buf is a valid out buffer; a stale handle yields 0 characters.
    let n = unsafe { GetClassNameW(h, &mut buf) };
    String::from_utf16_lossy(&buf[..n.max(0) as usize])
}

/// A Store app frame's child windows as (class, pid, hwnd); empty for any
/// other window (only the frame is ever re-attributed, see winlist::owner).
fn hosted(h: HWND, class: &str) -> Vec<(String, u32, isize)> {
    if class != winlist::FRAME_HOST_CLASS {
        return Vec::new();
    }
    let mut children: Vec<HWND> = Vec::new();
    // SAFETY: the callback only pushes into `children`, which outlives the call.
    let _ = unsafe { EnumChildWindows(Some(h), Some(collect), LPARAM(&mut children as *mut Vec<HWND> as isize)) };
    children
        .into_iter()
        .map(|c| (class_name(c), pid_of(c), c.0 as isize))
        .collect()
}

fn raw_owner_window(h: HWND) -> RawWindow {
    let class = class_name(h);
    let pid = pid_of(h);
    RawWindow {
        hwnd: h.0 as isize,
        pid,
        hosted: hosted(h, &class),
        frame_host: frame_host(pid, &class),
        class,
        ..Default::default()
    }
}

/// The app process a top-level window belongs to, and the window UI
/// Automation starts from (a Store app's CoreWindow, else the window).
pub fn owner_of(h: HWND) -> (u32, isize) {
    winlist::owner(&raw_owner_window(h))
}

/// The owning app process of any window (top-level or child): resolves a
/// Store app's `ApplicationFrameWindow` and its frame-host children to the
/// hosted `CoreWindow`'s process; any other window keeps its own pid.
pub fn window_owner_pid(h: HWND) -> u32 {
    if h.0.is_null() {
        return 0;
    }
    let pid = pid_of(h);
    if pid == 0 {
        return 0;
    }
    // SAFETY: plain read on a window handle; returns null if stale or desktop.
    let root = unsafe { GetAncestor(h, GA_ROOT) };
    let root = if root.0.is_null() { h } else { root };
    winlist::window_owner_pid(pid, &raw_owner_window(root))
}

/// The window's process is ApplicationFrameHost.exe; only asked for windows
/// of the Store frame class (an image path read per frame, not per window).
fn frame_host(pid: u32, class: &str) -> bool {
    class == winlist::FRAME_HOST_CLASS && image_path(pid).is_some_and(|p| winlist::is_frame_host_image(&p))
}

fn is_cloaked(h: HWND) -> bool {
    let mut cloaked = 0u32;
    // SAFETY: read-only query on a window handle; a stale handle fails harmlessly.
    unsafe { DwmGetWindowAttribute(h, DWMWA_CLOAKED, &mut cloaked as *mut u32 as *mut c_void, 4) }.is_ok()
        && cloaked != 0
}

fn window_bounds(h: HWND) -> [i32; 4] {
    let mut r = RECT::default();
    // SAFETY: read-only queries on a window handle; a stale handle fails harmlessly.
    unsafe {
        if DwmGetWindowAttribute(
            h,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            &mut r as *mut RECT as *mut c_void,
            size_of::<RECT>() as u32,
        )
        .is_err()
        {
            let _ = GetWindowRect(h, &mut r);
        }
    }
    [r.left, r.top, r.right, r.bottom]
}

fn raw_window(h: HWND) -> RawWindow {
    let cloaked = is_cloaked(h);
    let bounds = window_bounds(h);
    // SAFETY: read-only queries on a window handle; a stale handle fails harmlessly.
    unsafe {
        let ex = GetWindowLongPtrW(h, GWL_EXSTYLE) as u32;
        let class = class_name(h);
        let pid = pid_of(h);
        RawWindow {
            hwnd: h.0 as isize,
            pid,
            hosted: hosted(h, &class),
            frame_host: frame_host(pid, &class),
            class,
            visible: IsWindowVisible(h).as_bool(),
            cloaked,
            iconic: IsIconic(h).as_bool(),
            tool: ex & WS_EX_TOOLWINDOW.0 != 0 && ex & WS_EX_APPWINDOW.0 == 0,
            bounds,
        }
    }
}

/// Visible top-level windows with their app instance, topmost first.
pub fn windows() -> Vec<(isize, WindowInfo)> {
    winlist::window_infos(&raw_windows(), &start_time)
}

struct WinWindowQuery;

impl winlist::WindowQuery for WinWindowQuery {
    fn is_visible(&mut self, h: isize) -> bool {
        // SAFETY: read-only query on a window handle; a stale handle yields false.
        unsafe { IsWindowVisible(hwnd(h)) }.as_bool()
    }

    fn is_iconic(&mut self, h: isize) -> bool {
        // SAFETY: read-only query on a window handle; a stale handle yields false.
        unsafe { IsIconic(hwnd(h)) }.as_bool()
    }

    fn class_name(&mut self, h: isize) -> String {
        class_name(hwnd(h))
    }

    fn pid(&mut self, h: isize) -> u32 {
        pid_of(hwnd(h))
    }

    fn is_cloaked(&mut self, h: isize) -> bool {
        is_cloaked(hwnd(h))
    }

    fn is_frame_host(&mut self, pid: u32) -> bool {
        frame_host(pid, winlist::FRAME_HOST_CLASS)
    }

    fn hosted(&mut self, h: isize) -> Vec<(String, u32, isize)> {
        hosted(hwnd(h), winlist::FRAME_HOST_CLASS)
    }

    fn bounds(&mut self, h: isize) -> [i32; 4] {
        window_bounds(hwnd(h))
    }

    fn start_time(&mut self, pid: u32) -> Option<u64> {
        start_time(pid)
    }
}

/// The bound target's on-screen top-level windows for UI Automation, bottom
/// first as `(hwnd, uia_root)`, filtering out invisible and unrelated windows
/// before DWM, bounds, Store frame child or process-time queries run.
pub fn target_tree_windows(target: TargetBinding) -> Vec<(isize, isize)> {
    let hwnds: Vec<isize> = top_level_hwnds().into_iter().map(|h| h.0 as isize).collect();
    winlist::target_tree_windows(&hwnds, target, &mut WinWindowQuery)
}

/// The real process probe for the frame guard.
pub struct WinProbe;

impl ProcessProbe for WinProbe {
    fn start_time(&self, pid: u32) -> Option<u64> {
        start_time(pid)
    }
    /// The app of the foreground window (a Store app, not its frame host).
    fn frontmost(&self) -> Option<TargetBinding> {
        // SAFETY: no preconditions; a null handle when no window is in front.
        let h = unsafe { windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow() };
        if h.is_invalid() {
            return None;
        }
        let (pid, _) = owner_of(h);
        start_time(pid).map(|start_time| TargetBinding { pid, start_time })
    }
    /// The foreground window's handle: another window in front (alt+tab
    /// between two windows of one app too) is another number.
    fn front_window(&self) -> Option<u64> {
        // SAFETY: no preconditions; a null handle when no window is in front.
        let h = unsafe { windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow() };
        (!h.is_invalid()).then_some(h.0 as usize as u64)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_live_process_has_a_stable_start_time_and_an_exited_one_has_none() {
        let me = std::process::id();
        let t = start_time(me).expect("own start time");
        assert_eq!(start_time(me), Some(t), "the same instance answers the same time");
        assert!(image_path(me).unwrap().to_ascii_lowercase().ends_with(".exe"));

        let mut child = std::process::Command::new("cmd")
            .args(["/C", "exit 0"])
            .spawn()
            .unwrap();
        let pid = child.id();
        child.wait().unwrap();
        // `child` still holds its handle, so the pid cannot be reused yet:
        // the exited process must answer None anyway. (From public #75.)
        assert_eq!(start_time(pid), None);
        assert_eq!(start_time(0), None);
    }

    #[test]
    fn an_ordinary_window_is_its_own_owner() {
        assert_eq!(window_owner_pid(hwnd(0)), 0);
        for w in raw_windows()
            .into_iter()
            .filter(|w| w.class != winlist::FRAME_HOST_CLASS)
            .take(20)
        {
            assert_eq!(owner_of(hwnd(w.hwnd)), (w.pid, w.hwnd));
            assert_eq!(window_owner_pid(hwnd(w.hwnd)), w.pid);
        }
    }

    #[test]
    fn target_tree_windows_matches_own_process_and_rejects_reused_or_exited() {
        let me = std::process::id();
        let t = start_time(me).expect("own start time");
        let own = TargetBinding { pid: me, start_time: t };
        let expected: Vec<(isize, isize)> = winlist::paint_order(&windows(), own)
            .into_iter()
            .filter_map(|(h, _)| {
                let (pid, root) = owner_of(hwnd(h));
                (pid == own.pid).then_some((h, root))
            })
            .collect();
        assert_eq!(target_tree_windows(own), expected);
        assert!(
            target_tree_windows(TargetBinding {
                pid: me,
                start_time: t.wrapping_add(1),
            })
            .is_empty(),
            "reused pid (wrong start time) must match nothing"
        );
        assert!(
            target_tree_windows(TargetBinding { pid: 0, start_time: 1 }).is_empty(),
            "invalid pid 0 must match nothing"
        );
        let mut child = std::process::Command::new("cmd")
            .args(["/C", "exit 0"])
            .spawn()
            .unwrap();
        let pid = child.id();
        child.wait().unwrap();
        assert!(
            target_tree_windows(TargetBinding { pid, start_time: 1 }).is_empty(),
            "exited process must match nothing"
        );
    }
}
