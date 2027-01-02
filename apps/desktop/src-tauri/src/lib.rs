//! AETHER 1.0 Native Desktop Shell (Tauri 2)
//!
//! Responsibilities:
//! - Background execution in Windows 11 System Tray (close minimizes to tray).
//! - Auto-spawning & clean shutdown of local Python FastAPI backend (127.0.0.1:8765)
//!   with CREATE_NO_WINDOW on Windows and per-session Bearer token kept strictly in Rust memory.
//! - Zero-secret IPC bridge (`aether_api_request` / `aether_api_stream`) so session tokens
//!   never enter WebView2 JavaScript, localStorage, or bundles.
//! - Global Kill-Switch (`Ctrl+Alt+F9`) active from any Windows window.
//! - Global shortcuts of the microphone (`Ctrl+Shift+M`), a scene and the quick context action.
//! - Floating Orb window choreography (`set_orb_window_mode`).
//! - Quiet start from Windows autostart (`--background`): the window waits for the backend.

mod extension_frame;
mod orb_window;
mod startup;

use orb_window::OrbWindowState;
use serde::{Deserialize, Serialize};
use startup::StartupGate;
use std::collections::HashSet;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, RunEvent, State, WindowEvent};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

#[cfg(target_os = "windows")]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

const BACKEND_HOST: &str = "127.0.0.1";
const DEFAULT_BACKEND_PORT: u16 = 8765;

pub struct BackendState {
    pub backend_url: String,
    pub session_token: String,
    pub child: Arc<Mutex<Option<Child>>>,
    pub quitting: Arc<AtomicBool>,
    /// Streams aborted by the UI; the reader thread drops the connection when it sees its id here.
    pub cancelled_streams: Arc<Mutex<HashSet<String>>>,
}

#[derive(Serialize)]
pub struct ApiProxyResponse {
    pub status: u16,
    pub body: String,
}

#[derive(Serialize, Clone)]
struct SseStreamPayload {
    stream_id: String,
    chunk: String,
    done: bool,
    error: Option<String>,
}

#[derive(Deserialize)]
pub struct ApiProxyRequest {
    pub method: String,
    pub path: String,
    pub body: Option<serde_json::Value>,
}

fn generate_session_token() -> String {
    if let Ok(existing) = std::env::var("AETHER_SESSION_TOKEN") {
        let trimmed = existing.trim();
        if trimmed.len() >= 16 {
            return trimmed.to_string();
        }
    }
    let mut buf = [0u8; 32];
    if getrandom::getrandom(&mut buf).is_ok() {
        buf.iter().map(|b| format!("{b:02x}")).collect()
    } else {
        // Fallback entropy using timestamp + pid if OS RNG is unavailable.
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        format!("aether_{:032x}_{:08x}", nanos, std::process::id())
    }
}

fn find_python_executable() -> Option<(PathBuf, PathBuf)> {
    if let Ok(explicit) = std::env::var("AETHER_PYTHON_EXE") {
        let py = PathBuf::from(explicit);
        if py.is_file() {
            let repo_root = py
                .parent()
                .and_then(|p| p.parent())
                .and_then(|p| p.parent())
                .and_then(|p| p.parent())
                .map(PathBuf::from)
                .unwrap_or_else(|| PathBuf::from("."));
            return Some((py, repo_root));
        }
    }

    let mut search_roots: Vec<PathBuf> = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        search_roots.push(cwd);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            search_roots.push(dir.to_path_buf());
        }
    }
    // The installed application lives outside the project; its backend stays where it was built.
    search_roots.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")));

    for root in search_roots {
        let mut cursor = Some(root.as_path());
        while let Some(dir) = cursor {
            #[cfg(target_os = "windows")]
            let candidate = dir.join("backend").join(".venv").join("Scripts").join("python.exe");
            #[cfg(not(target_os = "windows"))]
            let candidate = dir.join("backend").join(".venv").join("bin").join("python");

            if candidate.is_file() {
                return Some((candidate, dir.to_path_buf()));
            }
            cursor = dir.parent();
        }
    }
    None
}

fn spawn_local_backend(port: u16, session_token: &str) -> Option<Child> {
    if std::env::var("AETHER_EXTERNAL_BACKEND").ok().as_deref() == Some("1") {
        return None;
    }

    if std::net::TcpStream::connect((BACKEND_HOST, port)).is_ok() {
        // The new backend cannot bind, and whoever holds the port has a different session token.
        eprintln!(
            "[AETHER] Port {port} jest zajęty (zapewne przez backend z poprzedniej sesji). \
             API będzie zwracać 401, dopóki ten proces nie zostanie zamknięty."
        );
    }

    let (python_exe, repo_root) = find_python_executable()?;
    let backend_dir = repo_root.join("backend");
    let mut cmd = Command::new(&python_exe);
    cmd.args([
        "-m",
        "aether",
        "--host",
        BACKEND_HOST,
        "--port",
        &port.to_string(),
    ])
    .current_dir(&backend_dir)
    .env("AETHER_SESSION_TOKEN", session_token)
    .env("AETHER_PROJECT_ROOT", &repo_root)
    .env("PYTHONUTF8", "1")
    .env("AETHER_SHELL_DEV", if cfg!(debug_assertions) { "1" } else { "0" })
    .stdin(Stdio::null())
    .stdout(Stdio::null())
    .stderr(Stdio::null());

    if let Ok(exe) = std::env::current_exe() {
        // Windows autostart is registered by the backend, which refuses development builds.
        if !startup::is_development_build(&exe) {
            cmd.env("AETHER_SHELL_EXE", exe);
        } else {
            cmd.env("AETHER_SHELL_DEV", "1").env("AETHER_SHELL_EXE", exe);
        }
    }

    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let child = cmd.spawn().ok()?;
    #[cfg(target_os = "windows")]
    kill_with_this_process(&child);
    Some(child)
}

/// Tie the backend process tree to this process, so that a crash or Ctrl+C in `tauri dev`
/// (where no exit handler runs) cannot leave an orphan holding the port with a stale token.
#[cfg(target_os = "windows")]
fn kill_with_this_process(child: &Child) {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    // SAFETY: plain Win32 calls on handles owned here. The job handle is deliberately never closed:
    // Windows closes it when this process ends, which is what terminates the backend.
    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return;
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            std::ptr::from_ref(&info).cast(),
            std::mem::size_of_val(&info) as u32,
        );
        AssignProcessToJobObject(job, child.as_raw_handle());
    }
}

fn stop_local_backend(child_arc: &Arc<Mutex<Option<Child>>>) {
    if let Ok(mut guard) = child_arc.lock() {
        if let Some(mut child) = guard.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

fn send_backend_post(backend_url: &str, token: &str, path: &str) -> Result<String, String> {
    let url = format!("{backend_url}{path}");
    let resp = ureq::post(&url)
        .timeout(Duration::from_secs(10))
        .set("Authorization", &format!("Bearer {token}"))
        .set("X-Aether-UI", "1")
        .set("Content-Type", "application/json")
        .send_string("{}");

    match resp {
        Ok(r) => r.into_string().map_err(|e| e.to_string()),
        Err(ureq::Error::Status(code, r)) => {
            let body = r.into_string().unwrap_or_default();
            Err(format!("HTTP {code}: {body}"))
        }
        Err(e) => Err(e.to_string()),
    }
}

// `async`: a slow backend call must not block the main thread (window drag, tray, shortcuts).
#[tauri::command(async)]
fn aether_api_request(
    state: State<'_, BackendState>,
    req: ApiProxyRequest,
) -> Result<ApiProxyResponse, String> {
    if !req.path.starts_with('/') {
        return Err("Invalid API path".to_string());
    }
    let url = format!("{}{}", state.backend_url, req.path);
    let method = req.method.to_uppercase();
    let mut http_req = match method.as_str() {
        "GET" => ureq::get(&url),
        "POST" => ureq::post(&url),
        "PUT" => ureq::put(&url),
        "DELETE" => ureq::delete(&url),
        _ => return Err(format!("Unsupported HTTP method: {method}")),
    }
    .timeout(Duration::from_secs(45))
    .set("Accept", "application/json")
    .set("X-Aether-UI", "1");

    if req.path != "/health" {
        http_req = http_req.set("Authorization", &format!("Bearer {}", state.session_token));
    }

    let result = if let Some(body_val) = req.body {
        http_req
            .set("Content-Type", "application/json")
            .send_json(body_val)
    } else if method == "POST" || method == "PUT" {
        http_req.send_string("")
    } else {
        http_req.call()
    };

    match result {
        Ok(resp) => {
            let status = resp.status();
            let body = resp.into_string().unwrap_or_default();
            Ok(ApiProxyResponse { status, body })
        }
        Err(ureq::Error::Status(code, resp)) => {
            let body = resp.into_string().unwrap_or_default();
            Ok(ApiProxyResponse { status: code, body })
        }
        Err(err) => Err(format!("Backend request failed: {err}")),
    }
}

#[tauri::command]
fn aether_api_stream(
    app: AppHandle,
    state: State<'_, BackendState>,
    stream_id: String,
    path: String,
    body: serde_json::Value,
) -> Result<(), String> {
    if !path.starts_with('/') {
        return Err("Invalid stream path".to_string());
    }
    let url = format!("{}{}", state.backend_url, path);
    let token = state.session_token.clone();
    let cancelled = Arc::clone(&state.cancelled_streams);

    std::thread::spawn(move || {
        let resp = ureq::post(&url)
            .timeout(Duration::from_secs(120))
            .set("Authorization", &format!("Bearer {token}"))
            .set("X-Aether-UI", "1")
            .set("Accept", "text/event-stream")
            .set("Content-Type", "application/json")
            .send_json(body);

        match resp {
            Ok(r) => {
                let reader = BufReader::new(r.into_reader());
                for line_res in reader.lines() {
                    if take_cancelled(&cancelled, &stream_id) {
                        return;
                    }
                    match line_res {
                        Ok(line) => {
                            let _ = app.emit(
                                "aether://sse",
                                SseStreamPayload {
                                    stream_id: stream_id.clone(),
                                    chunk: format!("{line}\n"),
                                    done: false,
                                    error: None,
                                },
                            );
                        }
                        Err(e) => {
                            let _ = app.emit(
                                "aether://sse",
                                SseStreamPayload {
                                    stream_id: stream_id.clone(),
                                    chunk: String::new(),
                                    done: true,
                                    error: Some(e.to_string()),
                                },
                            );
                            return;
                        }
                    }
                }
                let _ = app.emit(
                    "aether://sse",
                    SseStreamPayload {
                        stream_id,
                        chunk: String::new(),
                        done: true,
                        error: None,
                    },
                );
            }
            Err(err) => {
                let _ = app.emit(
                    "aether://sse",
                    SseStreamPayload {
                        stream_id,
                        chunk: String::new(),
                        done: true,
                        error: Some(describe_stream_error(err)),
                    },
                );
            }
        }
    });

    Ok(())
}

fn take_cancelled(cancelled: &Mutex<HashSet<String>>, stream_id: &str) -> bool {
    cancelled
        .lock()
        .map(|mut set| set.remove(stream_id))
        .unwrap_or(false)
}

/// Prefer the backend's own `detail` message over ureq's URL + status text.
fn describe_stream_error(err: ureq::Error) -> String {
    match err {
        ureq::Error::Status(code, resp) => resp
            .into_string()
            .ok()
            .and_then(|raw| serde_json::from_str::<serde_json::Value>(&raw).ok())
            .and_then(|v| v.get("detail")?.as_str().map(str::to_string))
            .unwrap_or_else(|| format!("HTTP {code}")),
        ureq::Error::Transport(_) => "Brak połączenia z lokalnym backendem AETHER.".to_string(),
    }
}

/// Stop reading an aborted stream, which disconnects from the backend and ends generation there.
#[tauri::command]
fn aether_api_stream_cancel(state: State<'_, BackendState>, stream_id: String) {
    if let Ok(mut set) = state.cancelled_streams.lock() {
        set.insert(stream_id);
    }
}

#[tauri::command(async)]
fn trigger_native_kill_switch(
    app: AppHandle,
    state: State<'_, BackendState>,
) -> Result<serde_json::Value, String> {
    let raw = send_backend_post(
        &state.backend_url,
        &state.session_token,
        "/api/v1/system/kill-switch",
    )?;
    let parsed: serde_json::Value =
        serde_json::from_str(&raw).unwrap_or_else(|_| serde_json::json!({ "triggered": true }));
    let _ = app.emit("aether://kill-switch", &parsed);
    Ok(parsed)
}

/// Global shortcuts that Windows gave to AETHER; another program may already own one.
#[derive(Default)]
struct ShellShortcuts {
    kill_switch: AtomicBool,
    push_to_talk: AtomicBool,
}

#[derive(Serialize)]
struct ShellStatus {
    kill_switch: bool,
    push_to_talk: bool,
}

#[tauri::command]
fn get_shell_status(shortcuts: State<'_, ShellShortcuts>) -> ShellStatus {
    ShellStatus {
        kill_switch: shortcuts.kill_switch.load(Ordering::SeqCst),
        push_to_talk: shortcuts.push_to_talk.load(Ordering::SeqCst),
    }
}

/// Show the full window, or do it as soon as the backend is ready.
fn show_main_window(app: &AppHandle) {
    if !app.state::<StartupGate>().may_show() {
        return;
    }
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_focus();
    }
}

/// Tray menu entries, kept so that their language can follow the interface.
struct TrayMenu(Vec<MenuItem<tauri::Wry>>);

const TRAY_PL: [&str; 6] = [
    "Pokaż/Ukryj Orba",
    "Otwórz pełny panel",
    "Wstrzymaj nasłuch",
    "Włącz/Wyłącz tryb uśpienia («Hej AETHER»)",
    "Ustawienia",
    "Zakończ AETHER",
];
const TRAY_EN: [&str; 6] = [
    "Show/hide the Orb",
    "Open the full panel",
    "Pause listening",
    "Turn standby on/off (“Hey AETHER”)",
    "Settings",
    "Quit AETHER",
];

fn tray_texts(language: &str) -> [&'static str; 6] {
    if language == "pl" {
        TRAY_PL
    } else {
        TRAY_EN
    }
}

/// Language of Windows, used until the interface reports the one chosen in Settings.
fn system_language() -> &'static str {
    #[cfg(target_os = "windows")]
    {
        const LANG_POLISH: u16 = 0x15;
        // SAFETY: GetUserDefaultUILanguage has no preconditions.
        let id = unsafe { windows_sys::Win32::Globalization::GetUserDefaultUILanguage() };
        if id & 0x3ff != LANG_POLISH {
            return "en";
        }
    }
    "pl"
}

#[tauri::command]
fn set_shell_language(menu: State<'_, TrayMenu>, language: String) {
    for (item, text) in menu.0.iter().zip(tray_texts(&language)) {
        let _ = item.set_text(text);
    }
}

const DEFAULT_COMMAND_BAR_PRESET: &str = "Alt+P";

/// Global shortcut(s) that open the Orb command bar (empty when disabled or taken by another app).
#[derive(Default)]
struct CommandBarShortcut(Mutex<Vec<Shortcut>>);

impl CommandBarShortcut {
    fn is_current(&self, shortcut: &Shortcut) -> bool {
        self.0
            .lock()
            .map(|cur| cur.contains(shortcut))
            .unwrap_or(false)
    }
}

/// Only fixed presets are accepted, so the UI can never grab an arbitrary system-wide key.
fn command_bar_preset(preset: &str) -> Result<Vec<Shortcut>, String> {
    let ctrl_alt = Modifiers::CONTROL | Modifiers::ALT;
    match preset {
        // Alt+P registers both Alt+P and Ctrl+Alt+P (Polish AltGr+P) so neither conflicts with 'ó'.
        "Alt+P" => Ok(vec![
            Shortcut::new(Some(Modifiers::ALT), Code::KeyP),
            Shortcut::new(Some(ctrl_alt), Code::KeyP),
        ]),
        "Ctrl+Alt+P" => Ok(vec![Shortcut::new(Some(ctrl_alt), Code::KeyP)]),
        "Ctrl+Alt+A" => Ok(vec![Shortcut::new(Some(ctrl_alt), Code::KeyA)]),
        "Ctrl+Alt+Space" => Ok(vec![Shortcut::new(Some(ctrl_alt), Code::Space)]),
        "disabled" => Ok(Vec::new()),
        _ => Err("Nieznany skrót paska Orba.".to_string()),
    }
}

fn apply_command_bar_shortcut(app: &AppHandle, preset: &str) -> Result<(), String> {
    let wanted = command_bar_preset(preset)?;
    let state = app.state::<CommandBarShortcut>();
    let mut current = state.0.lock().map_err(|e| e.to_string())?;
    if *current == wanted {
        return Ok(());
    }
    let mut registered = Vec::new();
    for &keys in &wanted {
        if current.contains(&keys) || app.global_shortcut().register(keys).is_ok() {
            registered.push(keys);
        }
    }
    if !wanted.is_empty() && registered.is_empty() {
        return Err(format!(
            "Skrót {preset} jest zajęty przez inny program. Wybierz inny w Ustawieniach."
        ));
    }
    for old in current.drain(..) {
        if !registered.contains(&old) {
            let _ = app.global_shortcut().unregister(old);
        }
    }
    *current = registered;
    Ok(())
}

#[tauri::command(async)]
fn set_command_bar_shortcut(app: AppHandle, preset: String) -> Result<(), String> {
    apply_command_bar_shortcut(&app, &preset)
}

const DEFAULT_MIC_PRESET: &str = "Ctrl+Shift+M";

fn kill_switch_keys() -> Shortcut {
    Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::F9)
}

fn push_to_talk_keys() -> Shortcut {
    Shortcut::new(Some(Modifiers::CONTROL | Modifiers::SHIFT), Code::Space)
}

/// What a configurable global shortcut does.
#[derive(Clone, Copy, PartialEq, Debug)]
enum ShellAction {
    Microphone,
    Scene,
    QuickContext,
}

/// Shortcuts of the microphone, the scene and the quick context action that Windows gave to AETHER.
#[derive(Default)]
struct ActionShortcuts(Mutex<Vec<(ShellAction, Shortcut)>>);

impl ActionShortcuts {
    fn action(&self, shortcut: &Shortcut) -> Option<ShellAction> {
        let current = self.0.lock().ok()?;
        current.iter().find(|(_, keys)| keys == shortcut).map(|(action, _)| *action)
    }
}

/// The same fixed list as in the backend; nothing else can be taken away from Windows.
fn action_preset(preset: &str) -> Result<Option<Shortcut>, String> {
    let ctrl_alt = Modifiers::CONTROL | Modifiers::ALT;
    let ctrl_shift = Modifiers::CONTROL | Modifiers::SHIFT;
    let (modifiers, code) = match preset {
        "Ctrl+Shift+M" => (Some(ctrl_shift), Code::KeyM),
        "Ctrl+Shift+E" => (Some(ctrl_shift), Code::KeyE),
        "Ctrl+Alt+M" => (Some(ctrl_alt), Code::KeyM),
        "Ctrl+Alt+N" => (Some(ctrl_alt), Code::KeyN),
        "Ctrl+Alt+E" => (Some(ctrl_alt), Code::KeyE),
        "Ctrl+Alt+G" => (Some(ctrl_alt), Code::KeyG),
        "Ctrl+Alt+Q" => (Some(ctrl_alt), Code::KeyQ),
        "Ctrl+Alt+F8" => (Some(ctrl_alt), Code::F8),
        "F8" => (None, Code::F8),
        "disabled" => return Ok(None),
        _ => return Err("Nieznany skrót globalny.".to_string()),
    };
    Ok(Some(Shortcut::new(modifiers, code)))
}

/// Presets of the three actions as shortcuts, or an error when two of them (or a fixed one) are the same.
fn wanted_actions(
    mic: &str,
    scene: &str,
    context: &str,
    command_bar: &[Shortcut],
) -> Result<Vec<(ShellAction, Shortcut, String)>, String> {
    let mut taken = vec![kill_switch_keys(), push_to_talk_keys()];
    taken.extend_from_slice(command_bar);
    let mut wanted = Vec::new();
    for (action, preset) in [
        (ShellAction::Microphone, mic),
        (ShellAction::Scene, scene),
        (ShellAction::QuickContext, context),
    ] {
        let Some(keys) = action_preset(preset)? else { continue };
        if taken.contains(&keys) {
            return Err(format!("Skrót {preset} jest już używany przez AETHER. Wybierz inny."));
        }
        taken.push(keys);
        wanted.push((action, keys, preset.to_string()));
    }
    Ok(wanted)
}

fn apply_action_shortcuts(app: &AppHandle, mic: &str, scene: &str, context: &str) -> Result<(), String> {
    let command_bar = app.state::<CommandBarShortcut>().0.lock().map_err(|e| e.to_string())?.clone();
    let wanted = wanted_actions(mic, scene, context, &command_bar)?;
    let state = app.state::<ActionShortcuts>();
    let mut current = state.0.lock().map_err(|e| e.to_string())?;
    let previous = std::mem::take(&mut *current);
    for (_, keys) in &previous {
        if !wanted.iter().any(|(_, new, _)| new == keys) {
            let _ = app.global_shortcut().unregister(*keys);
        }
    }
    // One shortcut taken by another program must not switch off the others.
    let mut busy = Vec::new();
    for (action, keys, preset) in wanted {
        let ours = previous.iter().any(|(_, old)| *old == keys);
        if ours || app.global_shortcut().register(keys).is_ok() {
            current.push((action, keys));
        } else {
            busy.push(preset);
        }
    }
    if busy.is_empty() {
        Ok(())
    } else {
        Err(format!(
            "Skrót {} jest zajęty przez inny program. Wybierz inny w Ustawieniach.",
            busy.join(", ")
        ))
    }
}

#[tauri::command(async)]
fn set_action_shortcuts(app: AppHandle, mic: String, scene: String, context: String) -> Result<(), String> {
    apply_action_shortcuts(&app, &mic, &scene, &context)
}

/// Is the task still waiting for the user's consent a moment after it started?
fn waits_for_consent(backend_url: &str, token: &str, started: &serde_json::Value) -> bool {
    let Some(id) = started["task"]["id"].as_str() else { return false };
    std::thread::sleep(Duration::from_millis(700));
    ureq::get(&format!("{backend_url}/api/v1/tasks/{id}"))
        .timeout(Duration::from_secs(5))
        .set("Authorization", &format!("Bearer {token}"))
        .set("X-Aether-UI", "1")
        .call()
        .ok()
        .and_then(|response| response.into_string().ok())
        .is_some_and(|body| body.contains("\"waiting_for_approval\""))
}

/// Runs outside the main thread, also when the window is hidden or a game is on top.
fn run_shell_action(app: &AppHandle, action: ShellAction, backend_url: &str, token: &str) {
    let (path, event) = match action {
        ShellAction::QuickContext => {
            let _ = app.emit("aether://quick-context", true);
            if let Some(win) = app.get_webview_window("main") {
                if !win.is_visible().unwrap_or(false) {
                    show_main_window(app);
                }
            }
            return;
        }
        ShellAction::Microphone => ("/api/v1/voice/mic/toggle", "aether://microphone"),
        ShellAction::Scene => ("/api/v1/scene-shortcut/run", "aether://scene-shortcut"),
    };
    let payload = match send_backend_post(backend_url, token, path) {
        Ok(raw) => serde_json::from_str(&raw).unwrap_or(serde_json::Value::Null),
        Err(error) => serde_json::json!({ "error": error }),
    };
    let _ = app.emit(event, &payload);
    if action == ShellAction::Scene && waits_for_consent(backend_url, token, &payload) {
        // The card with all the steps has to be seen before anything happens.
        show_main_window(app);
    }
}

#[cfg(test)]
mod shortcut_tests {
    use super::*;

    #[test]
    fn only_known_presets_are_accepted() {
        let presets = ["Alt+P", "Ctrl+Alt+P", "Ctrl+Alt+A", "Ctrl+Alt+Space"]
            .map(|p| command_bar_preset(p).unwrap());
        assert_eq!(presets[0].len(), 2);
        assert!(presets[1] != presets[2] && presets[2] != presets[3]);
        assert_eq!(command_bar_preset("disabled"), Ok(Vec::new()));
        assert!(command_bar_preset("Ctrl+Alt+O").is_err());
        assert!(command_bar_preset("Ctrl+C").is_err());
        assert!(command_bar_preset(DEFAULT_COMMAND_BAR_PRESET).is_ok());
    }

    #[test]
    fn default_shortcuts_do_not_collide_and_repeated_ones_are_refused() {
        let bar = command_bar_preset(DEFAULT_COMMAND_BAR_PRESET).unwrap();
        let wanted = wanted_actions(DEFAULT_MIC_PRESET, "Ctrl+Alt+N", "Ctrl+Alt+E", &bar).unwrap();
        assert_eq!(wanted.len(), 3);
        assert!(wanted_actions("Ctrl+Shift+M", "Ctrl+Shift+M", "disabled", &bar).is_err());
        assert!(wanted_actions("Ctrl+Alt+F9", "disabled", "disabled", &bar).is_err());
        assert!(wanted_actions("Ctrl+Shift+Space", "disabled", "disabled", &bar).is_err());
        let conflict = [action_preset("Ctrl+Alt+N").unwrap().unwrap()];
        assert!(wanted_actions("disabled", "Ctrl+Alt+N", "disabled", &conflict).is_err());
        assert!(wanted_actions("disabled", "disabled", "disabled", &bar).unwrap().is_empty());
    }

    #[test]
    fn a_pressed_shortcut_finds_its_action() {
        let keys = |preset| action_preset(preset).unwrap().unwrap();
        let state = ActionShortcuts(Mutex::new(vec![(ShellAction::Scene, keys("F8"))]));
        assert_eq!(state.action(&keys("F8")), Some(ShellAction::Scene));
        assert_eq!(state.action(&keys("Ctrl+Alt+F8")), None);
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port: u16 = std::env::var("AETHER_BACKEND_PORT")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(DEFAULT_BACKEND_PORT);
    let backend_url = format!("http://{BACKEND_HOST}:{port}");
    let session_token = generate_session_token();
    let child_arc: Arc<Mutex<Option<Child>>> = Arc::default();
    let quitting = Arc::new(AtomicBool::new(false));

    let kill_switch_shortcut = kill_switch_keys();
    let ks_url = backend_url.clone();
    let ks_token = session_token.clone();

    let app_state = BackendState {
        backend_url: backend_url.clone(),
        session_token: session_token.clone(),
        child: Arc::clone(&child_arc),
        quitting: Arc::clone(&quitting),
        cancelled_streams: Arc::default(),
    };

    let push_to_talk_shortcut = push_to_talk_keys();

    let setup_child = Arc::clone(&child_arc);
    let setup_url = backend_url.clone();
    let setup_token = session_token.clone();
    let tray_child = Arc::clone(&child_arc);
    let tray_quitting = Arc::clone(&quitting);
    let tray_url = backend_url.clone();
    let tray_token = session_token.clone();

    let exit_child = Arc::clone(&child_arc);

    let mut builder = tauri::Builder::default();
    if !cfg!(debug_assertions) {
        // AETHER started with Windows already waits in the tray; a second copy could not use its backend.
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_main_window(app)));
    }
    let builder = builder
        .manage(app_state)
        .manage(OrbWindowState::default())
        .manage(CommandBarShortcut::default())
        .manage(ActionShortcuts::default())
        .manage(ShellShortcuts::default())
        .manage(StartupGate::default())
        .register_asynchronous_uri_scheme_protocol(extension_frame::SCHEME, |ctx, request, responder| {
            let state = ctx.app_handle().state::<BackendState>();
            let (url, token) = (state.backend_url.clone(), state.session_token.clone());
            let path = request.uri().path().to_string();
            std::thread::spawn(move || responder.respond(extension_frame::respond(&url, &token, &path)));
        })
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() == ShortcutState::Pressed
                        && app.state::<CommandBarShortcut>().is_current(shortcut)
                    {
                        let _ = app.emit("aether://command-bar", true);
                        return;
                    }
                    if let Some(action) = app.state::<ActionShortcuts>().action(shortcut) {
                        if event.state() == ShortcutState::Pressed {
                            let (app, url, token) = (app.clone(), ks_url.clone(), ks_token.clone());
                            std::thread::spawn(move || run_shell_action(&app, action, &url, &token));
                        }
                        return;
                    }
                    if shortcut == &push_to_talk_shortcut {
                        if event.state() == ShortcutState::Pressed {
                            let _ = app.emit("aether://push-to-talk", true);
                        }
                        return;
                    }
                    if shortcut == &kill_switch_shortcut
                        && event.state() == ShortcutState::Pressed
                    {
                        let app_handle = app.clone();
                        let url = ks_url.clone();
                        let token = ks_token.clone();
                        std::thread::spawn(move || {
                            let res = send_backend_post(&url, &token, "/api/v1/system/kill-switch");
                            let payload = res
                                .ok()
                                .and_then(|raw| serde_json::from_str::<serde_json::Value>(&raw).ok())
                                .unwrap_or_else(|| serde_json::json!({ "triggered": true, "orb_state": "idle" }));
                            let _ = app_handle.emit("aether://kill-switch", payload);
                        });
                    }
                })
                .build(),
        )
        .invoke_handler(tauri::generate_handler![
            aether_api_request,
            aether_api_stream,
            aether_api_stream_cancel,
            orb_window::set_orb_window_mode,
            orb_window::set_orb_panel,
            orb_window::get_orb_placement,
            orb_window::get_orb_attention,
            orb_window::drag_orb_window,
            orb_window::hide_to_tray,
            orb_window::reset_orb_position,
            orb_window::yield_focus_for_vision,
            trigger_native_kill_switch,
            get_shell_status,
            set_shell_language,
            set_command_bar_shortcut,
            set_action_shortcuts,
        ])
        .setup(move |app| {
            // Here and not earlier: a second copy of the program has already exited.
            if let Ok(mut child) = setup_child.lock() {
                *child = spawn_local_backend(port, &setup_token);
            }
            // Register global Ctrl+Alt+F9 Kill-Switch across all Windows windows.
            let shortcuts = app.state::<ShellShortcuts>();
            let kill_switch = app.global_shortcut().register(kill_switch_shortcut).is_ok();
            shortcuts.kill_switch.store(kill_switch, Ordering::SeqCst);
            let push_to_talk = app.global_shortcut().register(push_to_talk_shortcut).is_ok();
            shortcuts.push_to_talk.store(push_to_talk, Ordering::SeqCst);
            // The UI re-applies the preset saved in Settings as soon as it has loaded.
            if let Err(err) = apply_command_bar_shortcut(app.handle(), DEFAULT_COMMAND_BAR_PRESET) {
                eprintln!("[AETHER] {err}");
            }
            if let Err(err) = apply_action_shortcuts(app.handle(), DEFAULT_MIC_PRESET, "disabled", "disabled") {
                eprintln!("[AETHER] {err}");
            }
            orb_window::start_foreground_tracking();

            let texts = tray_texts(system_language());
            let item = |id: &str, text: &str| MenuItem::with_id(app, id, text, true, None::<&str>);
            let item_toggle_orb = item("toggle_orb", texts[0])?;
            let item_open_panel = item("open_panel", texts[1])?;
            let item_pause = item("pause_listening", texts[2])?;
            let item_standby = item("toggle_standby", texts[3])?;
            let item_settings = item("open_settings", texts[4])?;
            let sep = PredefinedMenuItem::separator(app)?;
            let item_quit = item("quit", texts[5])?;

            let menu = Menu::with_items(
                app,
                &[
                    &item_toggle_orb,
                    &item_open_panel,
                    &item_pause,
                    &item_standby,
                    &item_settings,
                    &sep,
                    &item_quit,
                ],
            )?;

            app.manage(TrayMenu(vec![
                item_toggle_orb,
                item_open_panel,
                item_pause,
                item_standby,
                item_settings,
                item_quit,
            ]));

            let mut tray_builder = TrayIconBuilder::with_id("aether-tray")
                .menu(&menu)
                .tooltip("AETHER 1.0")
                .on_menu_event(move |app_handle, event| match event.id().as_ref() {
                    "toggle_orb" | "open_panel" | "open_settings"
                        if !app_handle.state::<StartupGate>().may_show() => {}
                    "toggle_orb" => {
                        let orb = app_handle.state::<OrbWindowState>();
                        let shown = app_handle
                            .get_webview_window("main")
                            .is_some_and(|win| win.is_visible().unwrap_or(false));
                        if shown && orb.is_floating() {
                            let _ = orb_window::hide_to_tray(app_handle.clone());
                        } else {
                            let _ = orb_window::apply_mode(app_handle, true, orb.always_on_top());
                            let _ = app_handle.emit("aether://window-mode", "floating");
                        }
                    }
                    "open_panel" => {
                        let _ = orb_window::apply_mode(app_handle, false, false);
                        let _ = app_handle.emit("aether://window-mode", "full");
                    }
                    "pause_listening" => {
                        let url = tray_url.clone();
                        let tok = tray_token.clone();
                        std::thread::spawn(move || {
                            let _ = send_backend_post(&url, &tok, "/api/v1/voice/pause-listening");
                        });
                        let _ = app_handle.emit("aether://pause-listening", true);
                    }
                    "toggle_standby" => {
                        let url = tray_url.clone();
                        let tok = tray_token.clone();
                        let handle = app_handle.clone();
                        std::thread::spawn(move || {
                            let error =
                                send_backend_post(&url, &tok, "/api/v1/voice/standby").err();
                            // The UI re-reads the state, or shows why standby could not start.
                            let _ = handle.emit("aether://standby-changed", error);
                        });
                    }
                    "open_settings" => {
                        let _ = orb_window::apply_mode(app_handle, false, false);
                        let _ = app_handle.emit("aether://window-mode", "full");
                        let _ = app_handle.emit("aether://navigate", "settings");
                    }
                    "quit" => {
                        tray_quitting.store(true, Ordering::SeqCst);
                        stop_local_backend(&tray_child);
                        app_handle.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        let app_handle = tray.app_handle();
                        if let Some(win) = app_handle.get_webview_window("main") {
                            if win.is_visible().unwrap_or(false) {
                                let _ = win.hide();
                            } else {
                                show_main_window(app_handle);
                            }
                        }
                    }
                });

            if let Some(icon) = app.default_window_icon() {
                tray_builder = tray_builder.icon(icon.clone());
            }
            let _ = tray_builder.build(app)?;

            if startup::started_in_background() {
                // Started by Windows: stay in the tray. A click before the backend answers is remembered.
                let handle = app.handle().clone();
                std::thread::spawn(move || {
                    let ready = startup::wait_until_ready(
                        || startup::backend_answers(&setup_url),
                        startup::HEALTH_INTERVAL,
                        startup::HEALTH_TIMEOUT,
                    );
                    if handle.state::<StartupGate>().open() || !ready {
                        // Without a backend the window explains the problem better than an empty tray icon.
                        show_main_window(&handle);
                    }
                });
            } else {
                app.state::<StartupGate>().open();
                show_main_window(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let quitting = window.state::<BackendState>().quitting.load(Ordering::SeqCst);
                if !quitting {
                    // Close minimizes to System Tray instead of terminating AETHER.
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        });

    let app = builder
        .build(tauri::generate_context!())
        .expect("error while building AETHER Tauri 2 application");

    app.run(move |_app_handle, event| {
        if let RunEvent::Exit = event {
            stop_local_backend(&exit_child);
        }
    });
}
