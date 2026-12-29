//! AETHER 1.0 Native Desktop Shell (Tauri 2)
//!
//! Responsibilities:
//! - Background execution in Windows 11 System Tray (close minimizes to tray).
//! - Auto-spawning & clean shutdown of local Python FastAPI backend (127.0.0.1:8765)
//!   with CREATE_NO_WINDOW on Windows and per-session Bearer token kept strictly in Rust memory.
//! - Zero-secret IPC bridge (`aether_api_request` / `aether_api_stream`) so session tokens
//!   never enter WebView2 JavaScript, localStorage, or bundles.
//! - Global Kill-Switch (`Ctrl+Alt+F9`) active from any Windows window.
//! - Floating Orb window choreography (`set_orb_window_mode`) & optional Windows Autostart.

use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, LogicalSize, Manager, RunEvent, Size, State, WindowEvent};
use tauri_plugin_autostart::ManagerExt as AutostartManagerExt;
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
    .stdin(Stdio::null())
    .stdout(Stdio::null())
    .stderr(Stdio::null());

    #[cfg(target_os = "windows")]
    cmd.creation_flags(CREATE_NO_WINDOW);

    cmd.spawn().ok()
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

#[tauri::command]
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
                        error: Some(err.to_string()),
                    },
                );
            }
        }
    });

    Ok(())
}

#[tauri::command]
fn set_orb_window_mode(
    app: AppHandle,
    floating: bool,
    always_on_top: bool,
) -> Result<(), String> {
    let win = app
        .get_webview_window("main")
        .ok_or_else(|| "Main window not found".to_string())?;
    let _ = win.set_decorations(!floating);
    let _ = win.set_always_on_top(floating && always_on_top);
    let target_size = if floating {
        Size::Logical(LogicalSize::new(380.0, 460.0))
    } else {
        Size::Logical(LogicalSize::new(1120.0, 780.0))
    };
    let _ = win.set_size(target_size);
    let _ = win.show();
    let _ = win.set_focus();
    Ok(())
}

#[tauri::command]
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

#[tauri::command]
fn set_windows_autostart(app: AppHandle, enabled: bool) -> Result<bool, String> {
    let mgr = app.autolaunch();
    if enabled {
        mgr.enable().map_err(|e| e.to_string())?;
    } else {
        mgr.disable().map_err(|e| e.to_string())?;
    }
    Ok(mgr.is_enabled().unwrap_or(enabled))
}

#[tauri::command]
fn get_windows_autostart(app: AppHandle) -> Result<bool, String> {
    Ok(app.autolaunch().is_enabled().unwrap_or(false))
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let port: u16 = std::env::var("AETHER_BACKEND_PORT")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(DEFAULT_BACKEND_PORT);
    let backend_url = format!("http://{BACKEND_HOST}:{port}");
    let session_token = generate_session_token();
    let child_arc = Arc::new(Mutex::new(spawn_local_backend(port, &session_token)));
    let quitting = Arc::new(AtomicBool::new(false));

    let kill_switch_shortcut = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::F9);
    let ks_url = backend_url.clone();
    let ks_token = session_token.clone();

    let app_state = BackendState {
        backend_url: backend_url.clone(),
        session_token: session_token.clone(),
        child: Arc::clone(&child_arc),
        quitting: Arc::clone(&quitting),
    };

    let tray_child = Arc::clone(&child_arc);
    let tray_quitting = Arc::clone(&quitting);
    let tray_url = backend_url.clone();
    let tray_token = session_token.clone();

    let exit_child = Arc::clone(&child_arc);

    let builder = tauri::Builder::default()
        .manage(app_state)
        .plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            Some(vec!["--background"]),
        ))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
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
            set_orb_window_mode,
            trigger_native_kill_switch,
            set_windows_autostart,
            get_windows_autostart,
        ])
        .setup(move |app| {
            // Register global Ctrl+Alt+F9 Kill-Switch across all Windows windows.
            let _ = app.global_shortcut().register(kill_switch_shortcut);

            let item_toggle_orb =
                MenuItem::with_id(app, "toggle_orb", "Pokaż/Ukryj Orba", true, None::<&str>)?;
            let item_open_panel =
                MenuItem::with_id(app, "open_panel", "Otwórz pełny panel", true, None::<&str>)?;
            let item_pause =
                MenuItem::with_id(app, "pause_listening", "Wstrzymaj nasłuch", true, None::<&str>)?;
            let item_settings =
                MenuItem::with_id(app, "open_settings", "Ustawienia", true, None::<&str>)?;
            let sep = PredefinedMenuItem::separator(app)?;
            let item_quit =
                MenuItem::with_id(app, "quit", "Zakończ AETHER", true, None::<&str>)?;

            let menu = Menu::with_items(
                app,
                &[
                    &item_toggle_orb,
                    &item_open_panel,
                    &item_pause,
                    &item_settings,
                    &sep,
                    &item_quit,
                ],
            )?;

            let mut tray_builder = TrayIconBuilder::with_id("aether-tray")
                .menu(&menu)
                .tooltip("AETHER 1.0 — Osobisty Asystent AI")
                .on_menu_event(move |app_handle, event| match event.id().as_ref() {
                    "toggle_orb" => {
                        if let Some(win) = app_handle.get_webview_window("main") {
                            if win.is_visible().unwrap_or(false) {
                                let _ = win.hide();
                            } else {
                                let _ = win.show();
                                let _ = win.set_focus();
                            }
                        }
                        let _ = app_handle.emit("aether://tray-toggle-orb", true);
                    }
                    "open_panel" => {
                        if let Some(win) = app_handle.get_webview_window("main") {
                            let _ = win.set_decorations(true);
                            let _ = win.set_always_on_top(false);
                            let _ = win.set_size(Size::Logical(LogicalSize::new(1120.0, 780.0)));
                            let _ = win.show();
                            let _ = win.set_focus();
                        }
                        let _ = app_handle.emit("aether://window-mode", "full");
                    }
                    "pause_listening" => {
                        let url = tray_url.clone();
                        let tok = tray_token.clone();
                        std::thread::spawn(move || {
                            let _ = send_backend_post(&url, &tok, "/api/v1/voice/session/stop");
                        });
                        let _ = app_handle.emit("aether://pause-listening", true);
                    }
                    "open_settings" => {
                        if let Some(win) = app_handle.get_webview_window("main") {
                            let _ = win.set_decorations(true);
                            let _ = win.set_always_on_top(false);
                            let _ = win.set_size(Size::Logical(LogicalSize::new(1120.0, 780.0)));
                            let _ = win.show();
                            let _ = win.set_focus();
                        }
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
                                let _ = win.show();
                                let _ = win.set_focus();
                            }
                        }
                    }
                });

            if let Some(icon) = app.default_window_icon() {
                tray_builder = tray_builder.icon(icon.clone());
            }
            let _ = tray_builder.build(app)?;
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
