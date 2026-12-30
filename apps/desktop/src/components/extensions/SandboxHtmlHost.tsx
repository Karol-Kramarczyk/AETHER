import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import type { XPSource } from "../../types/system";
import { PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";

const ALLOWED_MESSAGE_TYPES = new Set([
  "aether:ext:ready",
  "aether:ext:ping",
  "aether:ext:notify",
  "aether:ext:run_tool",
  "aether:ext:load_state",
  "aether:ext:save_state",
  "aether:ext:send_to_chat",
  "aether:ext:export_file",
  "aether:ext:award_xp",
]);

const HIGH_RISK_TOOLS = new Set(["terminate_process", "kill_process"]);
const SAFE_EXPORT_EXT = /\.(md|html|svg|txt|json)$/i;

interface SandboxMessage {
  type?: unknown;
  extensionId?: unknown;
  payload?: unknown;
  requestId?: unknown;
}

interface PendingToolConsent {
  requestId: unknown;
  tool: string;
  args: Record<string, unknown>;
  risk: "R2" | "R3";
}

interface SandboxHtmlHostProps {
  extensionId: string;
  name: string;
  version: string;
  html: string;
  transport?: AetherTransport;
  onSendToChat?: (prompt: string) => void;
  onXPAwarded?: (source: XPSource) => void;
  onClose?: () => void;
}

/**
 * Isolated sandbox_html renderer for third-party / Store extension UIs.
 * Security invariants:
 * - Uses `<iframe sandbox="allow-scripts">` WITHOUT `allow-same-origin` so parent DOM and cookies are unreachable.
 * - `session_token` is never present in the renderer and never sent over postMessage.
 * - Only allowlisted message types from `iframeRef.current.contentWindow` are handled.
 * - High-risk tools (R2/R3) require explicit user confirmation inside a host modal outside the iframe.
 */
export function SandboxHtmlHost({
  extensionId,
  name,
  version,
  html,
  transport,
  onSendToChat,
  onXPAwarded,
  onClose,
}: SandboxHtmlHostProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [bridgeStatus, setBridgeStatus] = useState<string>("Oczekiwanie na sandbox…");
  const [lastNotice, setLastNotice] = useState<string | null>(null);
  const [pendingConsent, setPendingConsent] = useState<PendingToolConsent | null>(null);
  const [consentBusy, setConsentBusy] = useState(false);

  const postToFrame = (msg: Record<string, unknown>) => {
    iframeRef.current?.contentWindow?.postMessage(msg, "*");
  };

  const executeHostTool = (
    tool: string,
    args: Record<string, unknown>,
    requestId: unknown,
    confirmedRisk?: "R2" | "R3"
  ) => {
    if (!transport?.runExtensionTool) {
      return;
    }
    void transport
      .runExtensionTool(extensionId, tool, args, confirmedRisk)
      .then((res) => {
        postToFrame({
          type: "aether:host:tool_result",
          requestId: requestId ?? null,
          ok: true,
          result: res.result,
        });
      })
      .catch((err: unknown) => {
        const message = err instanceof Error ? err.message : "Błąd narzędzia";
        postToFrame({
          type: "aether:host:tool_result",
          requestId: requestId ?? null,
          ok: false,
          error: message,
        });
      });
  };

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
      if (msgType === "aether:ext:load_state" && transport?.getExtensionState) {
        void transport
          .getExtensionState(extensionId)
          .then((res) => {
            targetWindow.postMessage({ type: "aether:host:state_loaded", extensionId, state: res.state }, "*");
          })
          .catch(() => undefined);
        return;
      }
      if (msgType === "aether:ext:save_state" && transport?.saveExtensionState) {
        const payload = data.payload as { state?: unknown } | undefined;
        if (payload?.state && typeof payload.state === "object" && !Array.isArray(payload.state)) {
          void transport.saveExtensionState(extensionId, payload.state as Record<string, unknown>).catch(() => undefined);
        }
        return;
      }
      if (msgType === "aether:ext:send_to_chat") {
        const payload = data.payload as { prompt?: unknown } | undefined;
        if (payload && typeof payload.prompt === "string" && payload.prompt.trim()) {
          const clean = payload.prompt.trim().slice(0, 1000);
          onSendToChat?.(clean);
          setLastNotice("Przekazano zapytanie do czatu AETHER.");
        }
        return;
      }
      if (msgType === "aether:ext:export_file") {
        const payload = data.payload as { filename?: unknown; mime?: unknown; content?: unknown } | undefined;
        const filename = typeof payload?.filename === "string" ? payload.filename.replace(/[^a-zA-Z0-9._-]/g, "_") : "";
        const content = typeof payload?.content === "string" ? payload.content : "";
        const mime = typeof payload?.mime === "string" ? payload.mime : "text/plain";
        if (!filename || !SAFE_EXPORT_EXT.test(filename) || !content) {
          return;
        }
        try {
          const blob = new Blob([content], { type: mime });
          const url = URL.createObjectURL(blob);
          const a = document.createElement("a");
          a.href = url;
          a.download = filename;
          a.click();
          window.setTimeout(() => URL.revokeObjectURL(url), 1000);
          setLastNotice(`Wyeksportowano plik: ${filename}`);
        } catch {
          setLastNotice("Nie udało się zapisać pliku.");
        }
        return;
      }
      if (msgType === "aether:ext:award_xp") {
        const payload = data.payload as { source?: unknown } | undefined;
        const src = payload?.source;
        if (src === "blitz" || src === "focus" || src === "mode") {
          onXPAwarded?.(src);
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
        if (HIGH_RISK_TOOLS.has(tool)) {
          setPendingConsent({ requestId: data.requestId ?? null, tool, args, risk: "R3" });
          return;
        }
        executeHostTool(tool, args, data.requestId ?? null);
      }
    };

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [extensionId, onSendToChat, onXPAwarded, transport]);

  const confirmPendingTool = () => {
    if (!pendingConsent) return;
    setConsentBusy(true);
    const { tool, args, requestId, risk } = pendingConsent;
    setPendingConsent(null);
    setConsentBusy(false);
    executeHostTool(tool, args, requestId, risk);
  };

  const rejectPendingTool = () => {
    if (!pendingConsent) return;
    postToFrame({
      type: "aether:host:tool_result",
      requestId: pendingConsent.requestId ?? null,
      ok: false,
      error: "Użytkownik odrzucił zgodę R3.",
    });
    setPendingConsent(null);
  };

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

      {pendingConsent && (
        <div
          role="alertdialog"
          aria-modal="true"
          data-testid="sandbox-tool-consent-modal"
          className="aether-float aether-tile-enter space-y-2.5 rounded-xl p-3.5 text-xs"
        >
          <p className="font-semibold text-danger-text">
            Wymagane potwierdzenie {pendingConsent.risk}: {pendingConsent.tool}
          </p>
          <p className="text-muted">
            Rozszerzenie „{name}” prosi o zakończenie procesu{" "}
            <strong className="text-fg">
              {String(pendingConsent.args.process_name ?? "")} (PID {String(pendingConsent.args.pid ?? "?")})
            </strong>
            . Krytyczne procesy systemowe Windows są dodatkowo chronione twardą blokadą R4.
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              data-testid="sandbox-tool-consent-confirm"
              disabled={consentBusy}
              onClick={confirmPendingTool}
              className={PRIMARY_BUTTON}
            >
              Zatwierdź ({pendingConsent.risk})
            </button>
            <button
              type="button"
              data-testid="sandbox-tool-consent-cancel"
              onClick={rejectPendingTool}
              className={SECONDARY_BUTTON}
            >
              Odrzuć
            </button>
          </div>
        </div>
      )}

      <iframe
        ref={iframeRef}
        title={`${name} (sandbox)`}
        data-testid={`sandbox-iframe-${extensionId}`}
        sandbox="allow-scripts"
        srcDoc={html}
        referrerPolicy="no-referrer"
        className="h-[480px] w-full rounded-xl border border-edge bg-canvas"
      />
    </section>
  );
}
