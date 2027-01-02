//! Floating Orb window choreography for the single `main` window.
//!
//! The Orb lives in a fixed `ORB_CELL` square. Opening the command bar grows the window away from
//! that square, so the sphere never moves on screen. All coordinates below are physical pixels.

use serde::Serialize;
use std::path::PathBuf;
use std::sync::Mutex;
use tauri::{AppHandle, LogicalSize, Manager, PhysicalPosition, PhysicalSize, State, WebviewWindow};

/// Logical size of the collapsed window (sphere + soft glow).
pub const ORB_CELL: f64 = 180.0;
/// Logical transparent margin between the cell edge and the 96 px sphere.
const ORB_INSET: f64 = 42.0;
/// Logical distance at which a dropped Orb sticks to a screen edge.
const SNAP_DISTANCE: f64 = 28.0;
const SNAP_GAP: f64 = 6.0;
const PANEL_WIDTH: f64 = 404.0;
/// The panel tucks under the transparent part of the cell by this much.
const PANEL_OVERLAP: f64 = 32.0;
const PANEL_MAX_HEIGHT: f64 = 388.0;
const FULL_SIZE: (f64, f64) = (1120.0, 780.0);

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Area {
    pub x: i32,
    pub y: i32,
    pub w: i32,
    pub h: i32,
    pub scale: f64,
}

/// Which side of the Orb the panel opens towards.
#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
pub struct OrbPlacement {
    pub opens_left: bool,
    pub opens_up: bool,
}

#[derive(Default)]
struct Inner {
    floating: bool,
    always_on_top: bool,
    /// While the user drags, nothing else may reposition the window.
    dragging: bool,
    /// Top-left corner of the Orb cell.
    pos: Option<(i32, i32)>,
}

pub struct OrbWindowState(Mutex<Inner>);

impl Default for OrbWindowState {
    fn default() -> Self {
        Self(Mutex::new(Inner {
            always_on_top: true,
            ..Inner::default()
        }))
    }
}

impl OrbWindowState {
    fn lock(&self) -> std::sync::MutexGuard<'_, Inner> {
        self.0.lock().unwrap_or_else(|e| e.into_inner())
    }

    pub fn is_floating(&self) -> bool {
        self.lock().floating
    }

    pub fn always_on_top(&self) -> bool {
        self.lock().always_on_top
    }
}

fn px(logical: f64, scale: f64) -> i32 {
    (logical * scale).round() as i32
}

/// Work area holding the sphere centre, or the nearest one when the monitor layout has changed.
fn pick_area(pos: (i32, i32), areas: &[Area]) -> Option<Area> {
    areas.iter().copied().min_by_key(|a| {
        let half = px(ORB_CELL / 2.0, a.scale);
        let (cx, cy) = ((pos.0 + half) as i64, (pos.1 + half) as i64);
        let dx = (a.x as i64 - cx).max(cx - (a.x + a.w) as i64).max(0);
        let dy = (a.y as i64 - cy).max(cy - (a.y + a.h) as i64).max(0);
        dx * dx + dy * dy
    })
}

/// Keep the visible sphere inside `area`; the transparent margin may hang off the screen.
fn clamp_to_area(pos: (i32, i32), area: Area, snap: bool) -> (i32, i32) {
    let axis = |value: i32, start: i32, len: i32| {
        let inset = px(ORB_INSET, area.scale);
        let gap = px(SNAP_GAP, area.scale);
        let min = start - inset + gap;
        let max = (start + len - px(ORB_CELL, area.scale) + inset - gap).max(min);
        let near = px(SNAP_DISTANCE, area.scale);
        if snap && value - min < near {
            min
        } else if snap && max - value < near {
            max
        } else {
            value.clamp(min, max)
        }
    };
    (
        axis(pos.0, area.x, area.w),
        axis(pos.1, area.y, area.h),
    )
}

fn default_position(area: Area) -> (i32, i32) {
    let margin = px(ORB_CELL + 16.0, area.scale);
    (area.x + area.w - margin, area.y + area.h - margin)
}

fn placement_for(pos: (i32, i32), area: Area) -> OrbPlacement {
    let below = pos.1 + px(ORB_CELL - PANEL_OVERLAP + PANEL_MAX_HEIGHT, area.scale);
    OrbPlacement {
        opens_left: pos.0 + px(ORB_CELL / 2.0, area.scale) > area.x + area.w / 2,
        opens_up: below > area.y + area.h,
    }
}

/// Window rectangle `(x, y, w, h)` for the Orb cell plus an optional panel of `panel` logical height.
fn window_rect(pos: (i32, i32), area: Area, panel: f64) -> (i32, i32, i32, i32) {
    let cell = px(ORB_CELL, area.scale);
    if panel <= 0.0 {
        return (pos.0, pos.1, cell, cell);
    }
    let place = placement_for(pos, area);
    let w = px(PANEL_WIDTH, area.scale);
    let h = px(
        ORB_CELL - PANEL_OVERLAP + panel.min(PANEL_MAX_HEIGHT),
        area.scale,
    )
    .max(cell);
    (
        if place.opens_left { pos.0 + cell - w } else { pos.0 },
        if place.opens_up { pos.1 + cell - h } else { pos.1 },
        w,
        h,
    )
}

fn main_window(app: &AppHandle) -> Result<WebviewWindow, String> {
    app.get_webview_window("main")
        .ok_or_else(|| "Main window not found".to_string())
}

fn work_areas(win: &WebviewWindow) -> Vec<Area> {
    win.available_monitors()
        .unwrap_or_default()
        .iter()
        .map(|m| {
            let r = m.work_area();
            Area {
                x: r.position.x,
                y: r.position.y,
                w: r.size.width as i32,
                h: r.size.height as i32,
                scale: m.scale_factor(),
            }
        })
        .collect()
}

fn position_file(app: &AppHandle) -> Option<PathBuf> {
    app.path()
        .app_config_dir()
        .ok()
        .map(|dir| dir.join("orb-position.json"))
}

fn load_position(app: &AppHandle) -> Option<(i32, i32)> {
    let raw = std::fs::read_to_string(position_file(app)?).ok()?;
    serde_json::from_str(&raw).ok()
}

fn save_position(app: &AppHandle, pos: (i32, i32)) {
    let Some(file) = position_file(app) else {
        return;
    };
    if let Some(dir) = file.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    if let Ok(raw) = serde_json::to_string(&pos) {
        let _ = std::fs::write(file, raw);
    }
}

/// Move and resize in one step so the Orb does not visibly jump.
fn set_window_rect(win: &WebviewWindow, (x, y, w, h): (i32, i32, i32, i32)) {
    #[cfg(target_os = "windows")]
    if let Ok(hwnd) = win.hwnd() {
        use windows_sys::Win32::UI::WindowsAndMessaging::{
            SetWindowPos, SWP_NOACTIVATE, SWP_NOZORDER,
        };
        // SAFETY: `hwnd` belongs to the live window borrowed for this call.
        let ok = unsafe {
            SetWindowPos(
                hwnd.0 as _,
                std::ptr::null_mut(),
                x,
                y,
                w,
                h,
                SWP_NOZORDER | SWP_NOACTIVATE,
            )
        };
        if ok != 0 {
            return;
        }
    }
    let _ = win.set_position(PhysicalPosition::new(x, y));
    let _ = win.set_size(PhysicalSize::new(w.max(1) as u32, h.max(1) as u32));
}

/// Validate the stored position against the current monitors and lay the window out around it.
fn layout(app: &AppHandle, win: &WebviewWindow, panel: f64, snap: bool) -> Result<OrbPlacement, String> {
    let state = app.state::<OrbWindowState>();
    let areas = work_areas(win);
    let first = *areas.first().ok_or("No monitor available")?;
    let stored = state.lock().pos.or_else(|| load_position(app));
    let (area, pos) = match stored {
        Some(p) => {
            let area = pick_area(p, &areas).unwrap_or(first);
            (area, clamp_to_area(p, area, snap))
        }
        None => {
            let primary = win
                .primary_monitor()
                .ok()
                .flatten()
                .and_then(|m| {
                    let p = m.work_area().position;
                    areas.iter().copied().find(|a| (a.x, a.y) == (p.x, p.y))
                })
                .unwrap_or(first);
            (primary, default_position(primary))
        }
    };
    state.lock().pos = Some(pos);
    set_window_rect(win, window_rect(pos, area, panel));
    Ok(placement_for(pos, area))
}

pub fn apply_mode(app: &AppHandle, floating: bool, always_on_top: bool) -> Result<(), String> {
    let win = main_window(app)?;
    {
        let state = app.state::<OrbWindowState>();
        let mut inner = state.lock();
        inner.floating = floating;
        if floating {
            inner.always_on_top = always_on_top;
        }
    }
    let _ = win.unminimize();
    if floating {
        let _ = win.unmaximize();
        let _ = win.set_decorations(false);
        let _ = win.set_shadow(false);
        let _ = win.set_resizable(false);
        let _ = win.set_skip_taskbar(true);
        let _ = win.set_always_on_top(always_on_top);
        let _ = win.set_min_size(Some(LogicalSize::new(140.0, 140.0)));
        layout(app, &win, 0.0, false)?;
    } else {
        let _ = win.set_decorations(true);
        let _ = win.set_shadow(true);
        let _ = win.set_resizable(true);
        let _ = win.set_skip_taskbar(false);
        let _ = win.set_always_on_top(false);
        let _ = win.set_min_size(Some(LogicalSize::new(340.0, 340.0)));
        let _ = win.set_size(LogicalSize::new(FULL_SIZE.0, FULL_SIZE.1));
        let _ = win.center();
    }
    #[cfg(target_os = "windows")]
    foreground::capture_current();
    let _ = win.show();
    let _ = win.set_focus();
    Ok(())
}

#[tauri::command]
pub fn set_orb_window_mode(
    app: AppHandle,
    floating: bool,
    always_on_top: bool,
) -> Result<(), String> {
    apply_mode(&app, floating, always_on_top)
}

/// Grow the Orb window for a panel of `panel_height` logical px (0 collapses back to the sphere).
#[tauri::command]
pub fn set_orb_panel(
    app: AppHandle,
    state: State<'_, OrbWindowState>,
    panel_height: f64,
    focus: bool,
) -> Result<OrbPlacement, String> {
    if !state.is_floating() {
        return Err("Floating Orb mode is not active".to_string());
    }
    let win = main_window(&app)?;
    if state.lock().dragging {
        return get_orb_placement(app, state);
    }
    let placement = layout(&app, &win, panel_height, false)?;
    if focus {
        #[cfg(target_os = "windows")]
        foreground::capture_current();
        let _ = win.show();
        let _ = win.set_focus();
    }
    Ok(placement)
}

/// Side the panel will open towards, so the UI can anchor the sphere before the window grows.
#[tauri::command]
pub fn get_orb_placement(app: AppHandle, state: State<'_, OrbWindowState>) -> Result<OrbPlacement, String> {
    let win = main_window(&app)?;
    let areas = work_areas(&win);
    let pos = state.lock().pos.ok_or("Orb position unknown")?;
    let area = pick_area(pos, &areas).ok_or("No monitor available")?;
    Ok(placement_for(clamp_to_area(pos, area, false), area))
}

/// Native drag of the collapsed Orb; returns after the button is released and the position is saved.
#[tauri::command(async)]
pub fn drag_orb_window(app: AppHandle, state: State<'_, OrbWindowState>) -> Result<(), String> {
    if !state.is_floating() {
        return Err("Floating Orb mode is not active".to_string());
    }
    let win = main_window(&app)?;
    layout(&app, &win, 0.0, false)?;
    state.lock().dragging = true;
    let started = win.start_dragging();
    if started.is_ok() {
        wait_for_mouse_release();
    }
    state.lock().dragging = false;
    started.map_err(|e| e.to_string())?;
    // The mode may have changed mid-drag (tray, shortcut); never shrink the full panel.
    if !state.is_floating() {
        return Ok(());
    }
    let dropped = win.outer_position().map_err(|e| e.to_string())?;
    state.lock().pos = Some((dropped.x, dropped.y));
    layout(&app, &win, 0.0, true)?;
    if let Some(pos) = state.lock().pos {
        save_position(&app, pos);
    }
    Ok(())
}

/// Forget the dragged position; the Orb returns to the default corner of the primary monitor.
#[tauri::command]
pub fn reset_orb_position(app: AppHandle, state: State<'_, OrbWindowState>) -> Result<(), String> {
    if let Some(file) = position_file(&app).filter(|f| f.exists()) {
        std::fs::remove_file(file).map_err(|e| e.to_string())?;
    }
    state.lock().pos = None;
    if state.is_floating() {
        layout(&app, &main_window(&app)?, 0.0, false)?;
    }
    Ok(())
}

#[tauri::command]
pub fn hide_to_tray(app: AppHandle) -> Result<(), String> {
    main_window(&app)?.hide().map_err(|e| e.to_string())
}

fn wait_for_mouse_release() {
    #[cfg(target_os = "windows")]
    {
        use std::time::{Duration, Instant};
        use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
            GetAsyncKeyState, VK_LBUTTON, VK_RBUTTON,
        };
        // Physical buttons: checking both also covers a left-handed (swapped) mouse.
        // SAFETY: GetAsyncKeyState has no preconditions.
        let pressed = || unsafe {
            GetAsyncKeyState(VK_LBUTTON as i32) < 0 || GetAsyncKeyState(VK_RBUTTON as i32) < 0
        };
        let started = Instant::now();
        while pressed() && started.elapsed() < Duration::from_secs(60) {
            std::thread::sleep(Duration::from_millis(12));
        }
        // Let the final WM_MOVE settle before reading the position.
        std::thread::sleep(Duration::from_millis(30));
    }
}

/// Tracks the last foreground window that is not AETHER.
///
/// The backend's hard R4 guard for Screen Vision inspects the *foreground* window. Clicking the Orb
/// makes AETHER the foreground window, which would hide e.g. a password manager from that guard.
#[cfg(target_os = "windows")]
mod foreground {
    use std::ffi::c_void;
    use std::sync::atomic::{AtomicPtr, AtomicU32, Ordering};
    use windows_sys::core::BOOL;
    use windows_sys::Win32::Foundation::{HWND, LPARAM, RECT};
    use windows_sys::Win32::UI::Accessibility::{SetWinEventHook, HWINEVENTHOOK};
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        EnumWindows, GetClassNameW, GetForegroundWindow, GetWindowRect, GetWindowThreadProcessId,
        IsIconic, IsWindow, IsWindowVisible, SetForegroundWindow, EVENT_SYSTEM_FOREGROUND,
        WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS,
    };

    static LAST_EXTERNAL: AtomicPtr<c_void> = AtomicPtr::new(std::ptr::null_mut());
    /// How many times another program came to the foreground.
    static CHANGES: AtomicU32 = AtomicU32::new(0);

    pub fn changes() -> u32 {
        CHANGES.load(Ordering::SeqCst)
    }

    pub fn is_external() -> bool {
        let mut pid = 0u32;
        // SAFETY: `pid` is a valid out pointer; a null window leaves it at 0.
        unsafe { GetWindowThreadProcessId(GetForegroundWindow(), &mut pid) };
        pid != 0 && pid != std::process::id()
    }

    /// Taskbar, tray, and desktop shell surfaces are not what the user is inspecting.
    fn is_shell_surface(hwnd: HWND) -> bool {
        let mut buf = [0u16; 64];
        // SAFETY: the buffer outlives the call and its length is passed along.
        let len = unsafe { GetClassNameW(hwnd, buf.as_mut_ptr(), buf.len() as i32) };
        let class = String::from_utf16_lossy(&buf[..len.max(0) as usize]);
        matches!(
            class.as_str(),
            "Shell_TrayWnd"
                | "Shell_SecondaryTrayWnd"
                | "NotifyIconOverflowWindow"
                | "TopLevelWindowForOverflowXamlIsland"
                | "Progman"
                | "WorkerW"
        )
    }

    fn is_usable_external(hwnd: HWND) -> bool {
        if hwnd.is_null() {
            return false;
        }
        let mut pid = 0u32;
        // SAFETY: `pid` is a valid out pointer; stale handles are rejected by IsWindow.
        unsafe {
            if IsWindow(hwnd) == 0 || IsWindowVisible(hwnd) == 0 || IsIconic(hwnd) != 0 {
                return false;
            }
            GetWindowThreadProcessId(hwnd, &mut pid);
        }
        if pid == 0 || pid == std::process::id() || is_shell_surface(hwnd) {
            return false;
        }
        let mut rect = RECT { left: 0, top: 0, right: 0, bottom: 0 };
        // SAFETY: `rect` is a valid out pointer.
        if unsafe { GetWindowRect(hwnd, &mut rect) } == 0 {
            return false;
        }
        rect.right - rect.left > 0 && rect.bottom - rect.top > 0
    }

    fn remember(hwnd: HWND) {
        if is_usable_external(hwnd) {
            LAST_EXTERNAL.store(hwnd, Ordering::SeqCst);
        }
    }

    /// Record the current foreground window right before AETHER takes focus.
    pub fn capture_current() {
        // SAFETY: GetForegroundWindow has no preconditions.
        remember(unsafe { GetForegroundWindow() });
    }

    unsafe extern "system" fn find_first_external_cb(hwnd: HWND, lparam: LPARAM) -> BOOL {
        if is_usable_external(hwnd) {
            let slot = lparam as *mut HWND;
            if !slot.is_null() {
                unsafe { *slot = hwnd };
            }
            return 0; // stop enumeration on the topmost external window
        }
        1
    }

    fn find_top_external_hwnd() -> Option<HWND> {
        let mut found: HWND = std::ptr::null_mut();
        // SAFETY: `found` outlives the synchronous EnumWindows call.
        unsafe {
            EnumWindows(Some(find_first_external_cb), (&mut found as *mut HWND) as LPARAM);
        }
        if found.is_null() { None } else { Some(found) }
    }

    unsafe extern "system" fn on_foreground(
        _hook: HWINEVENTHOOK,
        _event: u32,
        hwnd: HWND,
        _object: i32,
        _child: i32,
        _thread: u32,
        _time: u32,
    ) {
        remember(hwnd);
        CHANGES.fetch_add(1, Ordering::SeqCst);
    }

    /// Must run on the main thread: out-of-context hooks are delivered through its message loop.
    pub fn start_tracking() {
        // SAFETY: the callback is a static function and the hook lives until process exit.
        unsafe {
            remember(GetForegroundWindow());
            if LAST_EXTERNAL.load(Ordering::SeqCst).is_null() {
                if let Some(top) = find_top_external_hwnd() {
                    LAST_EXTERNAL.store(top, Ordering::SeqCst);
                }
            }
            SetWinEventHook(
                EVENT_SYSTEM_FOREGROUND,
                EVENT_SYSTEM_FOREGROUND,
                std::ptr::null_mut(),
                Some(on_foreground),
                0,
                0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS,
            );
        }
    }

    /// Hand focus back; `true` once the previous window is in front (or when no external window exists).
    pub fn restore_previous() -> bool {
        let mut hwnd = LAST_EXTERNAL.load(Ordering::SeqCst);
        if !is_usable_external(hwnd) {
            match find_top_external_hwnd() {
                Some(top) => {
                    LAST_EXTERNAL.store(top, Ordering::SeqCst);
                    hwnd = top;
                }
                // Empty desktop (no external app windows open): nothing sensitive can be hidden.
                None => return true,
            }
        }
        // SAFETY: `hwnd` was just validated by `is_usable_external`.
        unsafe {
            SetForegroundWindow(hwnd);
            for _ in 0..25 {
                if GetForegroundWindow() == hwnd {
                    return true;
                }
                std::thread::sleep(std::time::Duration::from_millis(12));
            }
        }
        false
    }
}

/// Where the user's attention is, read only while a bar by the Orb is open.
///
/// Windows gives the time of the last input, never which key it was. Nothing is hooked or recorded.
#[derive(Clone, Copy, Debug, PartialEq, Serialize)]
pub struct OrbAttention {
    /// Cursor in logical pixels.
    x: f64,
    y: f64,
    /// Logical distance between the cursor and the nearest edge of the Orb window; 0 inside it.
    distance: f64,
    button_down: bool,
    /// Another program is in the foreground.
    external: bool,
    foreground_changes: u32,
    last_input: u32,
}

/// Distance from a point to a rectangle `(x, y, w, h)`; 0 inside.
#[cfg(any(target_os = "windows", test))]
fn distance_to(point: (i32, i32), rect: (i32, i32, i32, i32)) -> f64 {
    let gap = |value: i32, start: i32, len: i32| (start - value).max(value - (start + len)).max(0) as f64;
    gap(point.0, rect.0, rect.2).hypot(gap(point.1, rect.1, rect.3))
}

#[tauri::command]
pub fn get_orb_attention(app: AppHandle, state: State<'_, OrbWindowState>) -> Result<OrbAttention, String> {
    if !state.is_floating() {
        return Err("Floating Orb mode is not active".to_string());
    }
    let win = main_window(&app)?;
    let at = win.outer_position().map_err(|e| e.to_string())?;
    let size = win.outer_size().map_err(|e| e.to_string())?;
    let scale = win.scale_factor().map_err(|e| e.to_string())?;
    attention((at.x, at.y, size.width as i32, size.height as i32), scale)
}

#[cfg(target_os = "windows")]
fn attention(window: (i32, i32, i32, i32), scale: f64) -> Result<OrbAttention, String> {
    use windows_sys::Win32::Foundation::POINT;
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
        GetAsyncKeyState, GetLastInputInfo, LASTINPUTINFO, VK_LBUTTON, VK_RBUTTON,
    };
    use windows_sys::Win32::UI::WindowsAndMessaging::GetCursorPos;

    let mut cursor = POINT { x: 0, y: 0 };
    let mut input = LASTINPUTINFO { cbSize: std::mem::size_of::<LASTINPUTINFO>() as u32, dwTime: 0 };
    // SAFETY: both pointers are valid for the calls; only the two mouse buttons are asked about.
    let (known, button_down) = unsafe {
        (
            GetCursorPos(&mut cursor) != 0 && GetLastInputInfo(&mut input) != 0,
            GetAsyncKeyState(VK_LBUTTON as i32) < 0 || GetAsyncKeyState(VK_RBUTTON as i32) < 0,
        )
    };
    if !known {
        // A locked screen has no cursor.
        return Err("Cursor position is unavailable".to_string());
    }
    Ok(OrbAttention {
        x: cursor.x as f64 / scale,
        y: cursor.y as f64 / scale,
        distance: distance_to((cursor.x, cursor.y), window) / scale,
        button_down,
        external: foreground::is_external(),
        foreground_changes: foreground::changes(),
        last_input: input.dwTime,
    })
}

#[cfg(not(target_os = "windows"))]
fn attention(_window: (i32, i32, i32, i32), _scale: f64) -> Result<OrbAttention, String> {
    Err("Only available on Windows".to_string())
}

pub fn start_foreground_tracking() {
    #[cfg(target_os = "windows")]
    foreground::start_tracking();
}

/// Collapse the Orb and give focus back so Screen Vision and its R4 guard see the user's window.
#[tauri::command(async)]
pub fn yield_focus_for_vision(app: AppHandle, state: State<'_, OrbWindowState>) -> Result<bool, String> {
    if state.is_floating() {
        layout(&app, &main_window(&app)?, 0.0, false)?;
    }
    #[cfg(target_os = "windows")]
    return Ok(foreground::restore_previous());
    #[cfg(not(target_os = "windows"))]
    Ok(false)
}

#[cfg(test)]
mod tests {
    use super::*;

    const FHD: Area = Area { x: 0, y: 0, w: 1920, h: 1032, scale: 1.0 };
    const LEFT_HIDPI: Area = Area { x: -2560, y: 0, w: 2560, h: 1400, scale: 1.5 };

    #[test]
    fn position_from_a_removed_monitor_returns_to_a_visible_one() {
        let pos = (3000, 2000);
        let area = pick_area(pos, &[FHD]).unwrap();
        // Sphere (inset 42, gap 6) ends flush inside the work area.
        assert_eq!(clamp_to_area(pos, area, false), (1920 - 180 + 36, 1032 - 180 + 36));
    }

    #[test]
    fn picks_the_monitor_under_the_sphere() {
        assert_eq!(pick_area((-1000, 300), &[FHD, LEFT_HIDPI]), Some(LEFT_HIDPI));
        assert_eq!(pick_area((500, 300), &[FHD, LEFT_HIDPI]), Some(FHD));
    }

    #[test]
    fn snaps_only_near_an_edge() {
        assert_eq!(clamp_to_area((-15, 400), FHD, true), (-36, 400));
        assert_eq!(clamp_to_area((-15, 400), FHD, false), (-15, 400));
        assert_eq!(clamp_to_area((600, 400), FHD, true), (600, 400));
    }

    #[test]
    fn distance_is_measured_from_the_nearest_edge() {
        let window = (100, 100, 380, 180);
        assert_eq!(distance_to((200, 150), window), 0.0);
        assert_eq!(distance_to((610, 150), window), 130.0);
        assert_eq!(distance_to((97, 96), window), 5.0);
    }

    #[test]
    fn opening_the_panel_never_moves_the_sphere() {
        for pos in [(0, 0), (1700, 0), (0, 850), (1700, 850)] {
            let place = placement_for(pos, FHD);
            let (x, y, w, h) = window_rect(pos, FHD, 200.0);
            let cell_x = if place.opens_left { x + w - 180 } else { x };
            let cell_y = if place.opens_up { y + h - 180 } else { y };
            assert_eq!((cell_x, cell_y), pos);
        }
    }
}
