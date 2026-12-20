//! Windows.Graphics.Capture. Full screen (the default): one capture item for
//! the chosen monitor. Private mode (opt-in): one item per top-level window of
//! the bound app instance, composited on black; no window means no frame,
//! and a failed window capture means no frame (never a fallback to the
//! monitor). D3D11 staging readback, then JPEG through WIC.
//!
//! Capture sessions stay open between frames, so Windows keeps its yellow
//! capture border around what is being shared for the whole run: the
//! system's own live indicator, next to the client's disclosure line.

use std::collections::HashMap;
use std::collections::hash_map::Entry;
use std::sync::Arc;
use std::time::{Duration, Instant};

use freefall_client_core::backend::{Capture, Frame};
use freefall_client_core::privacy::{CapturePlan, TargetBinding, WindowInfo};
use freefall_client_core::protocol::DisplayInfo;
use windows::Foundation::TypedEventHandler;
use windows::Graphics::Capture::{
    Direct3D11CaptureFrame, Direct3D11CaptureFramePool, GraphicsCaptureItem, GraphicsCaptureSession,
};
use windows::Graphics::DirectX::Direct3D11::IDirect3DDevice;
use windows::Graphics::DirectX::DirectXPixelFormat;
use windows::Graphics::SizeInt32;
use windows::Win32::Foundation::{HMODULE, LPARAM, RECT};
use windows::Win32::Graphics::Direct3D::D3D_DRIVER_TYPE_HARDWARE;
use windows::Win32::Graphics::Direct3D11::{
    D3D11_CPU_ACCESS_READ, D3D11_CREATE_DEVICE_BGRA_SUPPORT, D3D11_MAP_READ, D3D11_MAPPED_SUBRESOURCE,
    D3D11_SDK_VERSION, D3D11_TEXTURE2D_DESC, D3D11_USAGE_STAGING, D3D11CreateDevice, ID3D11Device, ID3D11DeviceContext,
    ID3D11Multithread, ID3D11Texture2D,
};
use windows::Win32::Graphics::Dxgi::IDXGIDevice;
use windows::Win32::Graphics::Gdi::{EnumDisplayMonitors, GetMonitorInfoW, HDC, HMONITOR, MONITORINFO};
use windows::Win32::System::RemoteDesktop::ProcessIdToSessionId;
use windows::Win32::System::Threading::GetCurrentProcessId;
use windows::Win32::System::WinRT::Direct3D11::{CreateDirect3D11DeviceFromDXGIDevice, IDirect3DDxgiInterfaceAccess};
use windows::Win32::System::WinRT::Graphics::Capture::IGraphicsCaptureItemInterop;
use windows::Win32::UI::HiDpi::{GetDpiForMonitor, MDT_EFFECTIVE_DPI};
use windows::Win32::UI::WindowsAndMessaging::MONITORINFOF_PRIMARY;
use windows::core::{BOOL, IInspectable, Interface};

use super::jpeg::Jpeg;
use super::probe;
use crate::frame::{self, Bgra, Layer, NewestFrame};
use crate::mask;
use crate::reuse::FrameCache;
use crate::staging::StagingKey;
use crate::winlist;

const FORMAT: DirectXPixelFormat = DirectXPixelFormat::B8G8R8A8UIntNormalized;
const FIRST_FRAME_WAIT: Duration = Duration::from_secs(2);

fn err(what: &'static str) -> impl Fn(windows::core::Error) -> String {
    move |e| format!("capture: {what}: {e}")
}

struct D3d {
    device: ID3D11Device,
    context: ID3D11DeviceContext,
    winrt: IDirect3DDevice,
}

/// A stream's staging texture and the layout it was created for, reused
/// while the captured texture keeps that layout (`StagingKey::matches`).
struct StagingTexture {
    key: StagingKey,
    texture: ID3D11Texture2D,
}

impl D3d {
    fn new() -> Result<D3d, String> {
        let mut device: Option<ID3D11Device> = None;
        let mut context: Option<ID3D11DeviceContext> = None;
        // SAFETY: out pointers are valid for the call.
        unsafe {
            D3D11CreateDevice(
                None,
                D3D_DRIVER_TYPE_HARDWARE,
                HMODULE::default(),
                D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                None,
                D3D11_SDK_VERSION,
                Some(&mut device),
                None,
                Some(&mut context),
            )
        }
        .map_err(err("D3D11 device"))?;
        let device = device.ok_or("capture: no D3D11 device")?;
        let context = context.ok_or("capture: no D3D11 context")?;
        // The frame pools are free-threaded: Windows uses this device from its
        // capture thread while ours copies and maps on the immediate context.
        // The immediate context is not thread-safe on its own.
        let guard: ID3D11Multithread = context.cast().map_err(err("D3D11 multithread"))?;
        // SAFETY: a valid context; the call only sets a flag.
        let _ = unsafe { guard.SetMultithreadProtected(true) };
        let dxgi: IDXGIDevice = device.cast().map_err(err("DXGI device"))?;
        // SAFETY: a valid DXGI device.
        let winrt: IDirect3DDevice = unsafe { CreateDirect3D11DeviceFromDXGIDevice(&dxgi) }
            .and_then(|i| i.cast())
            .map_err(err("WinRT device"))?;
        Ok(D3d { device, context, winrt })
    }

    /// Read `texture` back through the caller's staging texture, created
    /// (or recreated after a layout change) here.
    fn read(
        &self,
        texture: &ID3D11Texture2D,
        size: SizeInt32,
        staging: &mut Option<StagingTexture>,
    ) -> Result<Bgra, String> {
        let mut desc = D3D11_TEXTURE2D_DESC::default();
        // SAFETY: valid out pointer; the staging texture is created, copied,
        // mapped and unmapped on this thread, and read only while mapped.
        unsafe {
            texture.GetDesc(&mut desc);
            let key = StagingKey {
                width: desc.Width,
                height: desc.Height,
                mip_levels: desc.MipLevels,
                array_size: desc.ArraySize,
                format: desc.Format.0,
                sample_count: desc.SampleDesc.Count,
                sample_quality: desc.SampleDesc.Quality,
            };
            if !staging.as_ref().is_some_and(|s| s.key.matches(&key)) {
                desc.Usage = D3D11_USAGE_STAGING;
                desc.BindFlags = 0;
                desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ.0 as u32;
                desc.MiscFlags = 0;
                let mut created: Option<ID3D11Texture2D> = None;
                self.device
                    .CreateTexture2D(&desc, None, Some(&mut created))
                    .map_err(err("staging texture"))?;
                let texture = created.ok_or("capture: no staging texture")?;
                *staging = Some(StagingTexture { key, texture });
            }
            let staging = &staging.as_ref().ok_or("capture: no staging texture")?.texture;
            self.context.CopyResource(staging, texture);
            let mut mapped = D3D11_MAPPED_SUBRESOURCE::default();
            self.context
                .Map(staging, 0, D3D11_MAP_READ, 0, Some(&mut mapped))
                .map_err(err("map"))?;
            let w = (size.Width.max(1) as u32).min(desc.Width);
            let h = (size.Height.max(1) as u32).min(desc.Height);
            let pitch = mapped.RowPitch as usize;
            let row = w as usize * 4;
            // D3D11 guarantees `pitch` bytes per row except the last, which
            // may end right after its pixels: never claim more than that.
            let img = if mapped.pData.is_null() || h == 0 || row == 0 || pitch < row {
                Err("capture: short texture readback".into())
            } else {
                let len = pitch * (h as usize - 1) + row;
                let bytes = std::slice::from_raw_parts(mapped.pData as *const u8, len);
                Bgra::from_rows(w, h, pitch, bytes)
            };
            self.context.Unmap(staging, 0);
            img
        }
    }
}

/// A started capture: its frame pool, its session, the newest frame it sent
/// that nobody has read, and the registration of the handler that puts it
/// there.
struct Running {
    pool: Direct3D11CaptureFramePool,
    session: GraphicsCaptureSession,
    newest: Arc<NewestFrame<Direct3D11CaptureFrame>>,
    arrived: i64,
}

impl Running {
    fn start(d3d: &D3d, item: &GraphicsCaptureItem, size: SizeInt32) -> Result<Running, String> {
        let pool = Direct3D11CaptureFramePool::CreateFreeThreaded(&d3d.winrt, FORMAT, frame::POOL_BUFFERS, size)
            .map_err(err("frame pool"))?;
        // Windows keeps the frames nobody took, drops every new one once all
        // buffers are held, and sends a frame only when something changed.
        // Frames left in the pool until a read were therefore the oldest
        // since the last read, and after a few quick changes a still window
        // never showed its final state. So each frame is taken as it arrives
        // (on Windows' own thread: the pool is free threaded) and the one it
        // replaces handed back: what waits is always the newest.
        let newest: Arc<NewestFrame<Direct3D11CaptureFrame>> = Arc::default();
        let slot = Arc::clone(&newest);
        let arrived = pool
            .FrameArrived(&TypedEventHandler::<Direct3D11CaptureFramePool, IInspectable>::new(
                move |pool, _| {
                    if let Some(pool) = pool.as_ref() {
                        while let Ok(f) = pool.TryGetNextFrame() {
                            if let Some(old) = slot.put(f) {
                                let _ = old.Close();
                            }
                        }
                    }
                    Ok(())
                },
            ))
            .map_err(err("frame handler"))?;
        let running = Running {
            session: pool.CreateCaptureSession(item).map_err(err("session"))?,
            pool,
            newest,
            arrived,
        };
        running.session.StartCapture().map_err(err("start"))?;
        Ok(running)
    }
}

impl Drop for Running {
    fn drop(&mut self) {
        // Ends the capture (and its border), then hands back the frame still
        // waiting before the pool's buffers go.
        let _ = self.pool.RemoveFrameArrived(self.arrived);
        let _ = self.session.Close();
        if let Some(f) = self.newest.take() {
            let _ = f.Close();
        }
        let _ = self.pool.Close();
    }
}

/// One open capture: an item (monitor or window), its running capture, and
/// the last frame (Windows only sends a frame when something changed).
struct Stream {
    item: GraphicsCaptureItem,
    running: Running,
    /// The Private-mode target this window stream was opened for; None for
    /// monitor streams.
    owner: Option<TargetBinding>,
    /// The size of the pool's buffers.
    size: SizeInt32,
    last: Option<Bgra>,
    /// Kept per stream: Private mode reads windows of different sizes in
    /// turn, and one shared texture would be recreated on every read.
    staging: Option<StagingTexture>,
    /// The content size the capture was last started again for: once per
    /// size, so a window that keeps growing past it cannot loop.
    restarted_for: Option<SizeInt32>,
}

impl Stream {
    fn open(d3d: &D3d, item: GraphicsCaptureItem, owner: Option<TargetBinding>) -> Result<Stream, String> {
        let size = item.Size().map_err(err("item size"))?;
        let running = Running::start(d3d, &item, size)?;
        Ok(Stream {
            item,
            running,
            owner,
            size,
            last: None,
            staging: None,
            restarted_for: None,
        })
    }

    /// The newest frame, read back. Waits for the first frame of a capture;
    /// later, an unchanged screen reuses the previous one. The bool is true
    /// when a new frame arrived from Windows since the last call (new pixels
    /// that must be encoded again).
    fn latest(&mut self, d3d: &D3d) -> Result<(&Bgra, bool), String> {
        let mut deadline = Instant::now()
            + if self.last.is_none() {
                FIRST_FRAME_WAIT
            } else {
                Duration::ZERO
            };
        let mut changed = false;
        // A capture started again for a grown window: wait for its first frame.
        let mut waiting = false;
        loop {
            if let Some(f) = self.running.newest.take() {
                let content = f.ContentSize().map_err(err("content size"));
                match content {
                    Ok(content) if frame::has_pixels(content.Width, content.Height) => {
                        let img = Self::read(d3d, &f, content, &mut self.staging);
                        let _ = f.Close(); // hands the buffer back to the pool
                        self.last = Some(img?);
                        changed = true;
                        waiting = false;
                        if frame::grew_past(
                            [content.Width, content.Height],
                            [self.size.Width, self.size.Height],
                        ) && self.restarted_for != Some(content)
                        {
                            // The window or monitor grew past the buffers, so
                            // this frame holds only their part of it, and new
                            // buffers alone would leave it so until the window
                            // next redraws. A capture always sends a first
                            // frame: start one at the new size, then stop the
                            // old one (so the border stays up), and wait for
                            // that frame. Without it the cut-off frame stands,
                            // still only this item's own pixels.
                            let running = Running::start(d3d, &self.item, content)?;
                            self.running = running;
                            self.size = content;
                            self.restarted_for = Some(content);
                            waiting = true;
                            deadline = Instant::now() + FIRST_FRAME_WAIT;
                        }
                    }
                    // A minimized or mid-resize window sends an empty frame:
                    // skip it and keep the last frame, as for an unchanged
                    // screen.
                    Ok(_) => {
                        let _ = f.Close();
                    }
                    Err(e) => {
                        let _ = f.Close();
                        return Err(e);
                    }
                }
            }
            if (self.last.is_some() && !waiting) || Instant::now() >= deadline {
                break;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let last = self
            .last
            .as_ref()
            .ok_or_else(|| "capture: Windows.Graphics.Capture sent no frame".to_string())?;
        Ok((last, changed))
    }

    /// A frame's pixels: a content smaller than the buffers is read as its
    /// part of them, a larger one is cut off at them.
    fn read(
        d3d: &D3d,
        f: &Direct3D11CaptureFrame,
        content: SizeInt32,
        staging: &mut Option<StagingTexture>,
    ) -> Result<Bgra, String> {
        let surface = f.Surface().map_err(err("surface"))?;
        let access: IDirect3DDxgiInterfaceAccess = surface.cast().map_err(err("surface access"))?;
        // SAFETY: the surface wraps a D3D11 texture on our device.
        let texture: ID3D11Texture2D = unsafe { access.GetInterface() }.map_err(err("texture"))?;
        d3d.read(&texture, content, staging)
    }
}

#[derive(Clone, Copy, PartialEq)]
struct Monitor {
    handle: HMONITOR,
    /// `[left, top, right, bottom]`, physical pixels.
    rect: [i32; 4],
    /// Its scaling (1.0 at 100%, 1.5 at 150%); NaN when Windows would not say.
    scale: f64,
}

unsafe extern "system" fn collect_monitor(m: HMONITOR, _: HDC, _: *mut RECT, lparam: LPARAM) -> BOOL {
    // SAFETY: lparam is the &mut Vec<(HMONITOR, bool, RECT)> passed below.
    let out = unsafe { &mut *(lparam.0 as *mut Vec<(HMONITOR, bool, RECT)>) };
    let mut info = MONITORINFO {
        cbSize: size_of::<MONITORINFO>() as u32,
        ..Default::default()
    };
    // SAFETY: valid monitor handle from the enumeration and a sized struct.
    if unsafe { GetMonitorInfoW(m, &mut info) }.as_bool() {
        out.push((m, info.dwFlags & MONITORINFOF_PRIMARY != 0, info.rcMonitor));
    }
    BOOL(1)
}

/// A monitor's effective scaling, for the margin around a masked field.
fn monitor_scale(m: HMONITOR) -> f64 {
    let (mut x, mut y) = (0u32, 0u32);
    // SAFETY: a monitor handle from the enumeration and two out pointers.
    match unsafe { GetDpiForMonitor(m, MDT_EFFECTIVE_DPI, &mut x, &mut y) } {
        Ok(()) if x > 0 => x as f64 / 96.0,
        _ => f64::NAN,
    }
}

/// Monitors, the primary first: display 1 is the primary monitor.
fn monitors() -> Vec<Monitor> {
    let mut found: Vec<(HMONITOR, bool, RECT)> = Vec::new();
    // SAFETY: the callback only pushes into `found`, which outlives the call.
    let _ = unsafe { EnumDisplayMonitors(None, None, Some(collect_monitor), LPARAM(&mut found as *mut _ as isize)) };
    found.sort_by_key(|(_, primary, r)| (!primary, r.left, r.top));
    found
        .into_iter()
        .map(|(handle, _, r)| Monitor {
            handle,
            rect: [r.left, r.top, r.right, r.bottom],
            scale: monitor_scale(handle),
        })
        .collect()
}

pub struct WinCapture {
    jpeg: Jpeg,
    monitors: Vec<Monitor>,
    /// Display ids tied to these handles, even after a layout change: Private
    /// mode, and a display the person chose (`--display N`, #23), so display
    /// N is always the monitor that was N at the start, or none.
    private_handles: Option<Vec<isize>>,
    /// Open streams: monitors keyed by -(display id), windows by HWND.
    streams: HashMap<isize, Stream>,
    /// Private mode: the bound app instance. None: full screen only.
    target: Option<TargetBinding>,
    /// The last encoded frame and what it was encoded for.
    last: FrameCache<GrabKey>,
    /// Programs whose windows full-screen frames black out (`--exclude-app`).
    excluded: Vec<String>,
    /// Last, so it drops last: fields drop in this order, and the streams'
    /// pools and sessions close before the device they were made on
    /// (review_6 c940b43b).
    d3d: D3d,
}

/// Everything a frame's pixels depend on besides whether a source stream
/// produced a new frame. Equal keys with an unchanged source can reuse the
/// last encoded frame.
#[derive(PartialEq)]
enum GrabKey {
    Full {
        display: u32,
        region: [f64; 4],
        /// Password fields and excluded windows blacked out, and the scale
        /// their margin was drawn at.
        mask: Vec<[f64; 4]>,
        scale: u64,
    },
    Private {
        target: TargetBinding,
        region: [f64; 4],
        mask: Vec<[f64; 4]>,
        scale: u64,
        /// One entry per composited layer: window, its rect and the kept
        /// part, bottom first.
        layers: Vec<(isize, [f64; 4], [f64; 4])>,
    },
}

impl WinCapture {
    /// `pin`: tie display ids to monitors for the whole run (`--display N`).
    pub fn new(target: Option<TargetBinding>, excluded: Vec<String>, pin: bool) -> Result<WinCapture, String> {
        let mut session = 0u32;
        // SAFETY: plain out-parameter call on this process's own id.
        let session = unsafe { ProcessIdToSessionId(GetCurrentProcessId(), &mut session) }
            .ok()
            .map(|_| session);
        let supported =
            GraphicsCaptureSession::IsSupported().map_err(|e| format!("{} ({:#010x})", e.message(), e.code().0));
        if let Some(why) = frame::capture_unavailable(session, supported) {
            return Err(why);
        }
        let monitors = monitors();
        if monitors.is_empty() {
            return Err("capture: no monitor".into());
        }
        Ok(WinCapture {
            d3d: D3d::new()?,
            jpeg: Jpeg::new()?,
            private_handles: (target.is_some() || pin).then(|| monitors.iter().map(|m| m.handle.0 as isize).collect()),
            monitors,
            streams: HashMap::new(),
            target,
            last: FrameCache::new(),
            excluded,
        })
    }

    /// The scale of the monitor that is `display` in this session.
    fn display_scale(&self, display: u32) -> f64 {
        self.session_monitors()
            .find(|(id, _)| *id == display)
            .map_or(f64::NAN, |(_, m)| m.scale)
    }

    fn interop() -> Result<IGraphicsCaptureItemInterop, String> {
        windows::core::factory::<GraphicsCaptureItem, IGraphicsCaptureItemInterop>().map_err(err("interop"))
    }

    /// Re-enumerate monitors and drop streams whose layout moved (#748).
    /// The session calls this at the top of every capture cycle, so
    /// bounds, the display list and the frame crop can never disagree
    /// with live window/input coordinates. Cheap (EnumDisplayMonitors
    /// only). Only full screen can reuse the last layout if enumeration fails.
    fn refresh_layout(&mut self) {
        let fresh = monitors();
        if fresh.is_empty() && self.target.is_none() {
            return;
        }
        let old_pairs: Vec<(isize, [i32; 4])> = self.monitors.iter().map(|m| (m.handle.0 as isize, m.rect)).collect();
        let new_pairs: Vec<(isize, [i32; 4])> = fresh.iter().map(|m| (m.handle.0 as isize, m.rect)).collect();
        if self.private_handles.is_some() {
            // Pinned ids are not indexes: any change reopens the monitor streams.
            if old_pairs != new_pairs {
                self.streams.retain(|k, _| *k >= 0);
            }
        } else {
            for key in winlist::stale_monitor_keys(&old_pairs, &new_pairs) {
                self.streams.remove(&key);
            }
        }
        if old_pairs != new_pairs {
            self.last.clear();
        }
        // Private mode: a monitor connected during the run gets the next
        // unused id, so the session can follow the app onto it (#31). An id
        // is never given to another monitor.
        if let Some(handles) = &mut self.private_handles {
            for m in &fresh {
                let h = m.handle.0 as isize;
                if !handles.contains(&h) {
                    handles.push(h);
                }
            }
        }
        self.monitors = fresh;
    }

    fn session_monitors(&self) -> impl Iterator<Item = (u32, &Monitor)> {
        self.monitors.iter().enumerate().filter_map(|(i, m)| {
            let id = winlist::display_id(self.private_handles.as_deref(), i, m.handle.0 as isize)?;
            Some((id, m))
        })
    }

    fn monitor_stream<'a>(
        d3d: &D3d,
        streams: &'a mut HashMap<isize, Stream>,
        m: Monitor,
        display: u32,
    ) -> Result<(&'a Bgra, [i32; 4], bool), String> {
        let key = -(display as isize);
        let stream = match streams.entry(key) {
            Entry::Occupied(entry) => entry.into_mut(),
            Entry::Vacant(entry) => {
                // SAFETY: a monitor handle from EnumDisplayMonitors.
                let item: GraphicsCaptureItem =
                    unsafe { Self::interop()?.CreateForMonitor(m.handle) }.map_err(err("monitor item"))?;
                entry.insert(Stream::open(d3d, item, None)?)
            }
        };
        let (img, changed) = stream.latest(d3d)?;
        Ok((img, m.rect, changed))
    }

    fn window_stream<'a>(
        d3d: &D3d,
        streams: &'a mut HashMap<isize, Stream>,
        hwnd: isize,
        owner: TargetBinding,
    ) -> Result<(&'a Bgra, bool), String> {
        let stream = match streams.entry(hwnd) {
            Entry::Occupied(entry) => entry.into_mut(),
            Entry::Vacant(entry) => {
                // SAFETY: a top-level window handle of the bound target, checked by the caller.
                let item: GraphicsCaptureItem =
                    unsafe { Self::interop()?.CreateForWindow(probe::hwnd(hwnd)) }.map_err(err("window item"))?;
                entry.insert(Stream::open(d3d, item, Some(owner))?)
            }
        };
        stream.latest(d3d)
    }
}

fn encode(jpeg: &Jpeg, img: Bgra, owner: Option<TargetBinding>) -> Result<Frame, String> {
    let img = frame::fit(img, frame::MAX_EDGE);
    Ok(Frame {
        jpeg: jpeg.encode(&img)?,
        width: img.width,
        height: img.height,
        owner,
    })
}

fn intersect(a: [f64; 4], b: [f64; 4]) -> Option<[f64; 4]> {
    let x1 = a[0].max(b[0]);
    let y1 = a[1].max(b[1]);
    let x2 = (a[0] + a[2]).min(b[0] + b[2]);
    let y2 = (a[1] + a[3]).min(b[1] + b[3]);
    (x2 > x1 && y2 > y1).then_some([x1, y1, x2 - x1, y2 - y1])
}

impl Capture for WinCapture {
    fn refresh(&mut self) {
        self.refresh_layout();
    }

    fn displays(&self) -> Vec<DisplayInfo> {
        // Per-monitor DPI aware: points are physical pixels on Windows.
        self.session_monitors()
            .map(|(id, m)| DisplayInfo {
                id,
                width_pt: (m.rect[2] - m.rect[0]) as f64,
                height_pt: (m.rect[3] - m.rect[1]) as f64,
                scale: 1.0,
                origin: [m.rect[0] as f64, m.rect[1] as f64],
            })
            .collect()
    }

    fn display_bounds(&self, display: u32) -> Option<[f64; 4]> {
        // Layout is refreshed by the session (refresh()) before this read
        // each capture cycle; never the startup layout (#748).
        let (_, m) = self.session_monitors().find(|(id, _)| *id == display)?;
        Some([
            m.rect[0] as f64,
            m.rect[1] as f64,
            (m.rect[2] - m.rect[0]) as f64,
            (m.rect[3] - m.rect[1]) as f64,
        ])
    }

    fn windows(&self) -> Vec<WindowInfo> {
        probe::windows().into_iter().map(|(_, w)| w).collect()
    }

    fn grab(&mut self, display: u32, plan: &CapturePlan) -> Result<Frame, String> {
        let grabbed = self.grab_frame(display, plan);
        if grabbed.is_err() {
            // A failed grab can have used up a stream's new frame without
            // encoding it, so the cached frame may be older than the streams:
            // the next grab builds a fresh one.
            self.last.clear();
        }
        grabbed
    }

    fn private_frame_pending(&self) -> bool {
        let mut target_alive: Option<bool> = None;
        frame::private_frame_pending(
            self.target,
            self.streams
                .iter()
                .map(|(&key, stream)| (key, stream.owner, stream.running.newest.as_ref())),
            |hwnd, target| {
                let (pid, _) = probe::owner_of(probe::hwnd(hwnd));
                if pid == 0 || pid != target.pid {
                    return false;
                }
                *target_alive.get_or_insert_with(|| probe::start_time(pid) == Some(target.start_time))
            },
        )
    }
}

impl WinCapture {
    fn grab_frame(&mut self, display: u32, plan: &CapturePlan) -> Result<Frame, String> {
        let Some(keep) = &plan.keep else {
            // Full screen: the monitor, cropped to the plan's region. The
            // layout is fresh before the crop (Private mode crops nothing to
            // a monitor, so it relies on the session's refresh()).
            self.refresh_layout();
            // Password fields, and every window of an excluded app: blacked
            // out before the frame is downscaled or encoded.
            let mut fields = plan.mask.clone();
            let images = std::cell::RefCell::new(HashMap::new());
            let image = |pid: u32| images.borrow_mut().entry(pid).or_insert_with(|| probe::image_path(pid)).clone();
            fields.extend(mask::excluded_rects(&probe::raw_windows(), &image, &self.excluded));
            let scale = self.display_scale(display);
            // The monitor that is `display` in this session: a pinned display
            // that went away is an error, never another monitor.
            let monitor = self
                .session_monitors()
                .find(|(id, _)| *id == display)
                .map(|(_, m)| *m)
                .ok_or("capture: unknown display")?;
            let key = GrabKey::Full {
                display,
                region: plan.region,
                mask: fields.clone(),
                scale: scale.to_bits(),
            };
            let Self {
                d3d, jpeg, streams, last, ..
            } = self;
            let (img, rect, changed) = Self::monitor_stream(d3d, streams, monitor, display)?;
            if let Some(frame) = last.reuse(&key, changed) {
                return Ok(frame);
            }
            let mut img = frame::crop(img, [rect[0] as f64, rect[1] as f64], plan.region)?;
            mask::apply(&mut img, plan.region, &fields, scale);
            let frame = encode(jpeg, img, None)?;
            last.remember(key, &frame);
            return Ok(frame);
        };
        // Private mode: only the bound instance's own windows, each from its
        // own capture item. Anything missing fails closed.
        let target = self.target.ok_or("capture: Private mode without a bound target")?;
        let windows = probe::windows();
        let order = winlist::paint_order(&windows, target);
        let mut wanted: Vec<(isize, [f64; 4], [f64; 4])> = Vec::new();
        for (hwnd, rect) in order {
            // The app the window belongs to (a Store app frame: the app, not the frame host).
            let (pid, _) = probe::owner_of(probe::hwnd(hwnd));
            if pid != target.pid || probe::start_time(pid) != Some(target.start_time) {
                return Err("capture: a window changed owner".into());
            }
            for k in keep {
                if let Some(part) = intersect(rect, *k) {
                    wanted.push((hwnd, rect, part));
                }
            }
        }
        if wanted.is_empty() {
            return Err("capture: no window of the target app on screen".into());
        }
        // Close streams of windows that are gone; the monitor streams stay.
        let live: Vec<isize> = wanted.iter().map(|(h, _, _)| *h).collect();
        self.streams.retain(|k, _| *k < 0 || live.contains(k));
        let scale = self.display_scale(display);
        let Self {
            d3d,
            jpeg,
            streams,
            last,
            ..
        } = self;
        // Each window is read once, then its owner is checked again: a Store
        // frame can be handed to another app between the check above and the
        // capture. A window that fails is dropped with every layer it has, and
        // its pixels are never composited. A window that passes keeps its
        // stream's image, which compositing borrows below.
        let mut checked: HashMap<isize, bool> = HashMap::new();
        let mut layers_meta: Vec<(isize, [f64; 4], [f64; 4])> = Vec::with_capacity(wanted.len());
        let mut changed = false;
        for (hwnd, rect, part) in wanted {
            let owned = match checked.get(&hwnd) {
                Some(&owned) => owned,
                None => {
                    changed |= Self::window_stream(d3d, streams, hwnd, target)?.1;
                    let (pid, _) = probe::owner_of(probe::hwnd(hwnd));
                    let owned = pid == target.pid && probe::start_time(pid) == Some(target.start_time);
                    if !owned {
                        streams.remove(&hwnd);
                    }
                    checked.insert(hwnd, owned);
                    owned
                }
            };
            if owned {
                layers_meta.push((hwnd, rect, part));
            }
        }
        if layers_meta.is_empty() {
            return Err("capture: no window of the target app on screen".into());
        }
        let key = GrabKey::Private {
            target,
            region: plan.region,
            mask: plan.mask.clone(),
            scale: scale.to_bits(),
            layers: layers_meta.clone(),
        };
        if let Some(frame) = last.reuse(&key, changed) {
            return Ok(frame);
        }
        let layers = layers_meta
            .iter()
            .map(|(hwnd, rect, part)| {
                let image = streams
                    .get(hwnd)
                    .and_then(|s| s.last.as_ref())
                    .ok_or("capture: missing window frame")?;
                Ok(Layer {
                    image,
                    origin: [rect[0], rect[1]],
                    keep: *part,
                })
            })
            .collect::<Result<Vec<Layer>, String>>()?;
        let mut img = frame::composite(plan.region, &layers);
        // The bound app's own password fields, before anything is encoded.
        mask::apply(&mut img, plan.region, &plan.mask, scale);
        let frame = encode(jpeg, img, Some(target))?;
        last.remember(key, &frame);
        Ok(frame)
    }
}
