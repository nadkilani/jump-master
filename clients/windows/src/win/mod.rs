//! The real Windows backends. Compiled on Windows only; every decision they
//! make lives in the OS-neutral modules next to this one, tested on any OS.

pub mod ax;
pub mod capture;
pub mod input;
pub mod jpeg;
pub mod monitor;
pub mod open;
pub mod picture;
pub mod probe;

use freefall_client_core::backend::Backends;
use freefall_client_core::privacy::TargetBinding;
use windows::Win32::System::Com::{COINIT_MULTITHREADED, CoInitializeEx};
use windows::Win32::UI::HiDpi::{DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, SetProcessDpiAwarenessContext};

use crate::winlist;

/// Once per process, on the thread that runs the session: per-monitor DPI
/// awareness (every coordinate is a physical pixel) and a COM apartment.
pub fn init() -> Result<(), String> {
    // SAFETY: process-wide settings, called before any window or COM object.
    unsafe {
        // Fails when already set (by a manifest): fine either way.
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let hr = CoInitializeEx(None, COINIT_MULTITHREADED);
        if hr.is_err() {
            return Err(format!("COM: {}", windows::core::Error::from(hr)));
        }
    }
    Ok(())
}

/// The app instance for `--private NAME` (the executable) or `--private
/// pid:N` (one process): the process of the topmost visible window, or of
/// the named pid. With `FREEFALL_PC_TARGET` (the PC app's pid and creation
/// time) only that process's windows are candidates, before the name or pid
/// is resolved: a second copy of the app is never chosen instead (#53), and
/// the executable match and the Windows Terminal refusal still apply.
pub fn find_target(spec: &str) -> Result<TargetBinding, String> {
    let selected = std::env::var("FREEFALL_PC_TARGET").ok();
    winlist::find_selected(&probe::windows(), spec, selected.as_deref(), &probe::image_path)
}

/// Capture, UI Automation, input and the process probe. `target` is the
/// bound instance in Private mode; None for full screen.
pub fn backends(target: Option<TargetBinding>, background: bool) -> Result<Backends, String> {
    backends_excluding(target, background, &[])
}

/// [`backends`] whose full-screen frames black out the windows of these
/// programs (`--exclude-app`, see `crate::mask`).
pub fn backends_excluding(
    target: Option<TargetBinding>,
    background: bool,
    excluded: &[String],
) -> Result<Backends, String> {
    backends_pinned(target, background, excluded, false)
}

/// [`backends_excluding`] whose display numbers stay tied to the monitors
/// they named at the start (`pin`: `--display N`, #23).
pub fn backends_pinned(
    target: Option<TargetBinding>,
    background: bool,
    excluded: &[String],
    pin: bool,
) -> Result<Backends, String> {
    backends_for(target, background, excluded, pin, 0, &[])
}

/// [`backends_pinned`] whose element reader, on the whole desktop, never
/// reads the windows of `ui_pid` (this app's own, `--ui-pid`; 0: none) nor
/// those of the excluded programs, and which holds everything while a browser
/// shows one of `sites` (`--exclude-site`, see `crate::sites`).
pub fn backends_for(
    target: Option<TargetBinding>,
    background: bool,
    excluded: &[String],
    pin: bool,
    ui_pid: u32,
    sites: &[String],
) -> Result<Backends, String> {
    Ok(Backends {
        capture: Box::new(capture::WinCapture::new(target, excluded.to_vec(), pin)?),
        ax: Box::new(ax::WinAx::new(background)?.desktop_scope(excluded, ui_pid).never_sharing(sites)),
        input: Box::new(input::WinInput::default()),
        probe: Box::new(probe::WinProbe),
    })
}
