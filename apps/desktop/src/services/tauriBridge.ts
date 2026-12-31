/**
 * Safe bridge to the Tauri 2 native runtime (window, tray, IPC proxy, Kill-Switch).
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

export interface NativeSseStreamPayload {
  stream_id: string;
  chunk: string;
  done: boolean;
  error: string | null;
}

export async function tauriApiStream(
  path: string,
  body: unknown,
  onChunk: (chunk: string) => void,
  signal?: AbortSignal
): Promise<void> {
  const { listen } = await import("@tauri-apps/api/event");
  const streamId =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;

  await new Promise<void>((resolve, reject) => {
    let settled = false;
    let started = false;
    let unlisten: (() => void) | null = null;

    const cleanup = () => {
      if (unlisten) {
        unlisten();
        unlisten = null;
      }
      signal?.removeEventListener("abort", onAbort);
    };

    const finish = (err?: Error) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (err) {
        reject(err);
      } else {
        resolve();
      }
    };

    const cancelNativeStream = () => {
      void invokeTauri("aether_api_stream_cancel", { streamId }).catch(() => undefined);
    };

    const onAbort = () => {
      if (started) {
        cancelNativeStream();
      }
      const abortErr = new Error("Aborted");
      abortErr.name = "AbortError";
      finish(abortErr);
    };

    if (signal?.aborted) {
      onAbort();
      return;
    }

    signal?.addEventListener("abort", onAbort, { once: true });

    listen<NativeSseStreamPayload>("aether://sse", (event) => {
      const payload = event.payload;
      if (payload.stream_id !== streamId) {
        return;
      }
      if (settled) {
        return;
      }
      if (payload.chunk) {
        try {
          onChunk(payload.chunk);
        } catch (err) {
          cancelNativeStream();
          finish(err instanceof Error ? err : new Error(String(err)));
          return;
        }
      }
      if (payload.done) {
        if (payload.error) {
          finish(new Error(payload.error));
        } else {
          finish();
        }
      }
    })
      .then((unlistenFn) => {
        if (settled) {
          unlistenFn();
          return;
        }
        unlisten = unlistenFn;
        started = true;
        return invokeTauri("aether_api_stream", {
          streamId,
          path,
          body: body !== undefined ? body : null,
        });
      })
      .catch((err) => {
        finish(err instanceof Error ? err : new Error(String(err)));
      });
  });
}

/** Subscribe to a native event; a no-op outside Tauri. Returns an unsubscribe function. */
export function onNativeEvent<T>(name: string, handler: (payload: T) => void): () => void {
  if (!isTauriRuntime()) {
    return () => undefined;
  }
  let active = true;
  let unlisten: (() => void) | null = null;
  void import("@tauri-apps/api/event")
    .then(({ listen }) =>
      listen<T>(name, (event) => {
        if (active) {
          handler(event.payload);
        }
      })
    )
    .then((fn) => {
      if (active) {
        unlisten = fn;
      } else {
        fn();
      }
    })
    .catch(() => undefined);
  return () => {
    active = false;
    unlisten?.();
  };
}

export interface NativeOrbPlacement {
  opens_left: boolean;
  opens_up: boolean;
}

async function invokeOptional<T>(
  cmd: string,
  args?: Record<string, unknown>
): Promise<T | null> {
  if (!isTauriRuntime()) {
    return null;
  }
  try {
    return await invokeTauri<T>(cmd, args);
  } catch {
    return null;
  }
}

export function getNativeOrbPlacement(): Promise<NativeOrbPlacement | null> {
  return invokeOptional("get_orb_placement");
}

/** What the pointer and the keyboard do around the Orb. Never says which key was pressed. */
export interface NativeOrbAttention {
  x: number;
  y: number;
  /** Logical pixels from the Orb window; 0 inside. */
  distance: number;
  button_down: boolean;
  /** The active window belongs to another program. */
  external: boolean;
  foreground_changes: number;
  /** Tick of the last input of any kind. */
  last_input: number;
}

export function getNativeOrbAttention(): Promise<NativeOrbAttention | null> {
  return invokeOptional("get_orb_attention");
}

/** Resize the Orb window for a panel of the given CSS height (0 = sphere only). */
export function setNativeOrbPanel(
  panelHeight: number,
  focus: boolean
): Promise<NativeOrbPlacement | null> {
  return invokeOptional("set_orb_panel", { panelHeight, focus });
}

/** Start a native window drag; resolves once the Orb is dropped, snapped and its position saved. */
export async function dragNativeOrb(): Promise<void> {
  await invokeOptional("drag_orb_window");
}

/** Register the Orb bar shortcut preset. Throws a readable message when another app owns it. */
export async function setNativeCommandBarShortcut(preset: string): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    await invokeTauri("set_command_bar_shortcut", { preset });
  } catch (err) {
    throw new Error(typeof err === "string" ? err : "Nie udało się ustawić skrótu paska Orba.");
  }
}

export interface ActionShortcuts {
  mic: string;
  scene: string;
  context: string;
}

/** Register the microphone, scene and quick context shortcuts; the error names the one that another program owns. */
export async function setNativeActionShortcuts(shortcuts: ActionShortcuts): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  try {
    await invokeTauri("set_action_shortcuts", { ...shortcuts });
  } catch (err) {
    throw new Error(typeof err === "string" ? err : "Nie udało się ustawić skrótu globalnego.");
  }
}

/** Forget the saved Orb position and return it to the default screen corner. */
export async function resetNativeOrbPosition(): Promise<void> {
  await invokeOptional("reset_orb_position");
}

/** The tray menu is drawn by the shell, so it has to be told the language. */
export async function setNativeLanguage(language: "pl" | "en"): Promise<void> {
  await invokeOptional("set_shell_language", { language });
}

export interface NativeShellStatus {
  kill_switch: boolean;
  push_to_talk: boolean;
}

/** Which global shortcuts Windows really gave to AETHER; null outside the desktop app. */
export function getNativeShellStatus(): Promise<NativeShellStatus | null> {
  return invokeOptional("get_shell_status");
}

export async function hideNativeToTray(): Promise<void> {
  await invokeOptional("hide_to_tray");
}

/**
 * Give focus back to the user's previous window before Screen Vision runs, so the backend's hard R4
 * guard checks that window instead of AETHER. `false` means it could not be done: do not capture.
 */
export async function yieldFocusForVision(): Promise<boolean> {
  if (!isTauriRuntime()) {
    return true;
  }
  return (await invokeOptional<boolean>("yield_focus_for_vision")) === true;
}
