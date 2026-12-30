import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { SECONDARY_BUTTON } from "../settings/ui";

const ALLOWED_MESSAGE_TYPES = new Set([
  "aether:ext:ready",
  "aether:ext:ping",
  "aether:ext:notify",
  "aether:ext:run_tool",
]);

interface SandboxMessage {
  type?: unknown;
  extensionId?: unknown;
  payload?: unknown;
  requestId?: unknown;
}

interface SandboxHtmlHostProps {
  extensionId: string;
  name: string;
  version: string;
  html: string;
  transport?: AetherTransport;
  onClose?: () => void;
}

/**
 * Isolated sandbox_html renderer for third-party / Store extension UIs.
 * Security invariants:
 * - Uses `<iframe sandbox="allow-scripts">` WITHOUT `allow-same-origin` so parent DOM and cookies are unreachable.
 * - `session_token` is never present in the renderer and never sent over postMessage.
 * - Only allowlisted message types from `iframeRef.current.contentWindow` are handled.
 */
export function SandboxHtmlHost({
  extensionId,
  name,
  version,
  html,
  transport,
  onClose,
}: SandboxHtmlHostProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [bridgeStatus, setBridgeStatus] = useState<string>("Oczekiwanie na sandbox…");
  const [lastNotice, setLastNotice] = useState<string | null>(null);

  useEffect(() => {
    const onMessage = (event: MessageEvent<SandboxMessage>) => {
      const targetWindow = iframeRef.current?.contentWindow;
      if (!targetWindow || event.source !== targetWindow) {
        return;
      }
      const data = event.data;
      if (!data || typeof data !== "object") {
        return;
      }
      const msgType = typeof data.type === "string" ? data.type : "";
      if (!ALLOWED_MESSAGE_TYPES.has(msgType)) {
        return;
      }
      if (data.extensionId !== undefined && data.extensionId !== extensionId) {
        return;
      }

      if (msgType === "aether:ext:ready") {
        setBridgeStatus("Połączono z izolowaną ramką (bez dostępu do session_token)");
        return;
      }
      if (msgType === "aether:ext:ping") {
        targetWindow.postMessage({ type: "aether:host:pong", extensionId }, "*");
        return;
      }
      if (msgType === "aether:ext:notify") {
        const payload = data.payload as { message?: unknown } | undefined;
        if (payload && typeof payload.message === "string" && payload.message.trim()) {
          setLastNotice(payload.message.trim().slice(0, 200));
        }
        return;
      }
      if (msgType === "aether:ext:run_tool" && transport?.runExtensionTool) {
        const payload = data.payload as { tool?: unknown; args?: unknown } | undefined;
        const tool = typeof payload?.tool === "string" ? payload.tool : "";
        const args =
          payload?.args && typeof payload.args === "object" && !Array.isArray(payload.args)
            ? (payload.args as Record<string, unknown>)
            : {};
        if (!tool) {
          return;
        }
        void transport
          .runExtensionTool(extensionId, tool, args)
          .then((res) => {
            targetWindow.postMessage(
              { type: "aether:host:tool_result", requestId: data.requestId ?? null, ok: true, result: res.result },
              "*"
            );
          })
          .catch((err: unknown) => {
            const message = err instanceof Error ? err.message : "Błąd narzędzia";
            targetWindow.postMessage(
              { type: "aether:host:tool_result", requestId: data.requestId ?? null, ok: false, error: message },
              "*"
            );
          });
      }
    };

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [extensionId, transport]);

  return (
    <section
      data-testid={`sandbox-html-host-${extensionId}`}
      aria-label={`Izolowany widok rozszerzenia ${name}`}
      className="aether-card space-y-3 bg-surface p-4"
    >
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-semibold text-fg">
            {name} <span className="text-xs font-normal text-muted">v{version}</span>
          </h3>
          <p data-testid="sandbox-bridge-status" className="text-[11px] text-muted">
            {bridgeStatus}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="rounded-full border border-edge-strong bg-elevated px-2 py-0.5 text-[10px] font-medium text-accent-text">
            sandbox_html
          </span>
          {onClose && (
            <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
              Zamknij
            </button>
          )}
        </div>
      </header>

      {lastNotice && (
        <p
          data-testid="sandbox-last-notice"
          role="status"
          className="rounded-lg border border-edge bg-elevated px-3 py-1.5 text-xs text-fg"
        >
          {lastNotice}
        </p>
      )}

      <iframe
        ref={iframeRef}
        title={`${name} (sandbox)`}
        data-testid={`sandbox-iframe-${extensionId}`}
        sandbox="allow-scripts"
        srcDoc={html}
        referrerPolicy="no-referrer"
        className="h-[340px] w-full rounded-xl border border-edge bg-canvas"
      />
    </section>
  );
}
