//! Start-up decisions: development builds, waiting for the backend and starting hidden in the tray.

use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

pub const HEALTH_INTERVAL: Duration = Duration::from_millis(500);
pub const HEALTH_TIMEOUT: Duration = Duration::from_secs(30);

/// A debug build opens a console and loads its page from the Vite server, so it must never be
/// started by Windows.
pub fn is_development_build(exe: &Path) -> bool {
    let parts: Vec<String> = exe
        .components()
        .map(|c| c.as_os_str().to_string_lossy().to_lowercase())
        .collect();
    cfg!(debug_assertions) || parts.windows(2).any(|p| p[0] == "target" && p[1] == "debug")
}

pub fn started_in_background() -> bool {
    std::env::args().any(|arg| arg == "--background")
}

/// Ask `probe` every `interval` until it succeeds; `false` after `timeout`.
pub fn wait_until_ready(mut probe: impl FnMut() -> bool, interval: Duration, timeout: Duration) -> bool {
    let started = Instant::now();
    loop {
        if probe() {
            return true;
        }
        if started.elapsed() + interval > timeout {
            return false;
        }
        std::thread::sleep(interval);
    }
}

pub fn backend_answers(url: &str) -> bool {
    ureq::get(&format!("{url}/api/health"))
        .timeout(Duration::from_millis(1500))
        .call()
        .is_ok_and(|response| response.status() == 200)
}

/// Remembers a click on the tray icon made before the backend was ready.
#[derive(Default)]
pub struct StartupGate {
    ready: AtomicBool,
    wanted: AtomicBool,
}

impl StartupGate {
    /// True when the window may be shown now; otherwise it opens as soon as the backend answers.
    pub fn may_show(&self) -> bool {
        self.wanted.store(true, Ordering::SeqCst);
        self.ready.load(Ordering::SeqCst)
    }

    /// Returns whether the user already asked for the window.
    pub fn open(&self) -> bool {
        self.ready.store(true, Ordering::SeqCst);
        self.wanted.load(Ordering::SeqCst)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn debug_folder_is_a_development_build() {
        assert!(is_development_build(Path::new(
            r"C:\Users\x\AETHER\src-tauri\Target\Debug\aether-desktop-shell.exe"
        )));
    }

    #[test]
    fn waits_until_the_backend_answers() {
        let mut calls = 0;
        let ready = wait_until_ready(
            || {
                calls += 1;
                calls == 3
            },
            Duration::from_millis(5),
            Duration::from_secs(5),
        );
        assert!(ready);
        assert_eq!(calls, 3);
    }

    #[test]
    fn gives_up_after_the_timeout() {
        let started = Instant::now();
        assert!(!wait_until_ready(|| false, Duration::from_millis(5), Duration::from_millis(40)));
        assert!(started.elapsed() < Duration::from_secs(2));
    }

    #[test]
    fn early_click_opens_the_window_later() {
        let gate = StartupGate::default();
        assert!(!gate.may_show());
        assert!(gate.open());
        assert!(gate.may_show());
        assert!(!StartupGate::default().open());
    }
}
