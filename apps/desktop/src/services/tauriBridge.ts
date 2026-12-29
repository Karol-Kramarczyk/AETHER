/**
 * Safe bridge to the Tauri 2 native runtime (window, tray, IPC proxy, autostart, Kill-Switch).
 *
 * Security invariant: session tokens stay strictly inside Rust memory (`BackendState`)
 * and are NEVER exposed to WebView2 JavaScript, localStorage, or bundles.
 * In browser / Vite dev / Vitest environments, all helpers gracefully no-op.
 */

interface TauriInternals {
  invoke: <T = unknown>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: TauriInternals;
  }
}

export interface NativeApiProxyResponse {
  status: number;
  body: string;
}

export function isTauriRuntime(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.__TAURI_INTERNALS__?.invoke === "function"
  );
}

export async function invokeTauri<T = unknown>(
  cmd: string,
  args: Record<string, unknown> = {}
): Promise<T> {
  if (!isTauriRuntime()) {
    throw new Error(`Tauri runtime unavailable for command '${cmd}'`);
  }
  return window.__TAURI_INTERNALS__!.invoke<T>(cmd, args);
}

export async function tauriApiRequest(
  method: "GET" | "POST" | "PUT" | "DELETE",
  path: string,
  body?: unknown
): Promise<NativeApiProxyResponse> {
  return invokeTauri<NativeApiProxyResponse>("aether_api_request", {
    req: {
      method,
      path,
      body: body !== undefined ? body : null,
    },
  });
}

export async function setNativeOrbWindowMode(
  floating: boolean,
  alwaysOnTop: boolean
): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    await invokeTauri("set_orb_window_mode", {
      floating,
      alwaysOnTop,
    });
  } catch {
    // Graceful no-op outside native window permissions.
  }
}

export async function setNativeAutostart(enabled: boolean): Promise<boolean | null> {
  if (!isTauriRuntime()) {
    return null;
  }
  try {
    return await invokeTauri<boolean>("set_windows_autostart", { enabled });
  } catch {
    return null;
  }
}
