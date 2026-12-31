//! `aether-ext://localhost/<id>`: pages of installed `sandbox_html` extensions.
//!
//! The packaged window has a strict CSP without inline scripts, and an `srcdoc` frame would inherit
//! it. These pages come from their own origin with their own CSP instead: inline code runs, but
//! nothing can be loaded or sent anywhere. The frame itself is still `sandbox="allow-scripts"`.

use std::time::Duration;
use tauri::http::{Response, StatusCode};

pub const SCHEME: &str = "aether-ext";
const CSP: &str = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; \
                   img-src data: blob:; worker-src blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'";

/// Extension ids are lowercase slugs; anything else never reaches the backend URL.
fn extension_id(path: &str) -> Option<&str> {
    let id = path.strip_prefix('/')?;
    let valid = (1..=80).contains(&id.len())
        && id.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'-' | b'_' | b'.'))
        && !id.contains("..");
    valid.then_some(id)
}

fn load(backend_url: &str, token: &str, id: &str) -> Option<String> {
    let raw = ureq::get(&format!("{backend_url}/api/extensions/{id}/ui"))
        .timeout(Duration::from_secs(10))
        .set("Authorization", &format!("Bearer {token}"))
        .set("X-Aether-UI", "1")
        .call()
        .ok()?
        .into_string()
        .ok()?;
    let page: serde_json::Value = serde_json::from_str(&raw).ok()?;
    Some(page.get("html")?.as_str()?.to_string())
}

pub fn respond(backend_url: &str, token: &str, path: &str) -> Response<Vec<u8>> {
    let page = extension_id(path).and_then(|id| load(backend_url, token, id));
    let status = if page.is_some() { StatusCode::OK } else { StatusCode::NOT_FOUND };
    Response::builder()
        .status(status)
        .header("Content-Type", "text/html; charset=utf-8")
        .header("Content-Security-Policy", CSP)
        .header("X-Content-Type-Options", "nosniff")
        .header("Cache-Control", "no-store")
        .body(page.unwrap_or_default().into_bytes())
        .unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_plain_ids_are_accepted() {
        assert_eq!(extension_id("/ultra-orb-forge"), Some("ultra-orb-forge"));
        for bad in ["", "/", "/a/b", "/../status", "/a%2Fb", "/A", "/a?x=1", "/a..b"] {
            assert_eq!(extension_id(bad), None, "{bad}");
        }
    }
}
