import { useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import type { XPSource } from "../../types/system";
import type { HostActionPreview, OrbEyeStyle, OrbSkin, TaskRecord } from "../../types/system";
import { getLanguage, onLanguageChange, t } from "../../services/i18n";
import { isTauriRuntime } from "../../services/tauriBridge";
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
  "aether:ext:host_action",
]);

/** Which extension may ask for what; the backend checks its manifest and the consent once more. */
const HOST_ACTIONS: Record<string, readonly string[]> = {
  "ultra-orb-forge": ["orb_style"],
  "ultra-command-center": ["metrics", "run_steps"],
  "ultra-second-brain": ["knowledge_graph"],
  "ultra-macro-studio": ["run_steps"],
  "cfop-trainer": ["cfop_data", "camera"],
  "room-sentinel": ["room_sentinel"],
  "page-watcher": ["page_watcher"],
};
/** Reading the load, changing the colours of the Orb and the extension's own times need no question. */
const SILENT_ACTIONS = new Set(["metrics", "orb_style", "cfop_data"]);
const PAGE_WATCHER_R2_OPS = new Set(["add", "start", "resume_rule", "probe"]);
/** Only turning a camera on or adding/starting page monitoring needs R2 consent; reads and pauses stay silent. */
const isSilent = (action: string, args: Record<string, unknown>) =>
  SILENT_ACTIONS.has(action) ||
  (action === "camera" && args.op !== "start") ||
  (action === "room_sentinel" && (args.request as { op?: unknown } | undefined)?.op !== "start") ||
  (action === "page_watcher" && !PAGE_WATCHER_R2_OPS.has(String((args.request as { op?: unknown } | undefined)?.op ?? "")));

/** Controlled with the space bar, so its page gets the keyboard as soon as it opens. */
const KEYBOARD_EXTENSIONS = new Set(["cfop-trainer"]);

/** The same policy as `extension_frame.rs` sends in the desktop app: inline code only, no network. */
const FRAME_CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; worker-src blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'";

function withPolicy(html: string): string {
  const meta = `<meta http-equiv="Content-Security-Policy" content="${FRAME_CSP}">`;
  return /<head[^>]*>/i.test(html) ? html.replace(/<head[^>]*>/i, (head) => head + meta) : meta + html;
}

const HIGH_RISK_TOOLS = new Set(["terminate_process", "kill_process"]);
const SAFE_EXPORT_EXT = /\.(md|html|svg|txt|json|csv)$/i;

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

interface PendingHostAction {
  requestId: unknown;
  action: string;
  args: Record<string, unknown>;
  preview: HostActionPreview;
}

export interface OrbStyle {
  skin: OrbSkin;
  eyes: OrbEyeStyle;
}

interface SandboxHtmlHostProps {
  extensionId: string;
  name: string;
  version: string;
  html: string;
  transport?: AetherTransport;
  onSendToChat?: (prompt: string) => void;
  onXPAwarded?: (source: XPSource) => void;
  onTaskStarted?: (task: TaskRecord) => void;
  orbStyle?: OrbStyle;
  onOrbStyle?: (style: OrbStyle) => void;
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
  onTaskStarted,
  orbStyle,
  onOrbStyle,
  onClose,
}: SandboxHtmlHostProps) {
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const [bridgeStatus, setBridgeStatus] = useState<string>("Oczekiwanie na sandbox…");
  const [lastNotice, setLastNotice] = useState<string | null>(null);
  const [pendingConsent, setPendingConsent] = useState<PendingToolConsent | null>(null);
  const [consentBusy, setConsentBusy] = useState(false);
  const [pendingAction, setPendingAction] = useState<PendingHostAction | null>(null);
  // One question at a time; a page cannot stack them until the user clicks through.
  const askingRef = useRef(false);
  const cameraUsedRef = useRef(false);
  const latest = useRef({ orbStyle, onOrbStyle, onTaskStarted });
  latest.current = { orbStyle, onOrbStyle, onTaskStarted };

  const postToFrame = (msg: Record<string, unknown>) => {
    iframeRef.current?.contentWindow?.postMessage(msg, "*");
  };

  const answerAction = (requestId: unknown, answer: { result: unknown } | { error: string }) =>
    postToFrame({ type: "aether:host:action_result", requestId: requestId ?? null, ok: "result" in answer, ...answer });

  // The page shows these itself, so the translation of the document would not reach them.
  const failAction = (requestId: unknown, err: unknown) =>
    answerAction(requestId, { error: t(err instanceof Error ? err.message : "Akcja się nie powiodła.") });

  const runHostAction = async (
    requestId: unknown,
    action: string,
    args: Record<string, unknown>,
    confirmedRisk?: "R2" | "R3"
  ) => {
    try {
      if (action === "camera" && args.op === "start") {
        cameraUsedRef.current = true;
      }
      const { result, task } = await transport!.runHostAction!(extensionId, action, args, confirmedRisk);
      if (action === "camera" || action === "room_sentinel") {
        for (const key of ["error", "notice", "webhook_error"]) {
          if (typeof result[key] === "string") {
            result[key] = t(result[key]);
          }
        }
      }
      if (action === "orb_style") {
        latest.current.onOrbStyle?.(result as unknown as OrbStyle);
      }
      if (typeof result.sound === "string") {
        const { ambientAudio } = await import("../../services/ambientAudio");
        if (result.sound === "stop") {
          ambientAudio.stop();
        } else {
          ambientAudio.start(result.sound as "rain" | "brown" | "pink" | "drone");
        }
      }
      answerAction(requestId, { result });
      if (task) {
        latest.current.onTaskStarted?.(task);
      }
    } catch (err) {
      failAction(requestId, err);
    }
  };

  /** AETHER first says what would happen; only then can the user agree. */
  const askForAction = async (requestId: unknown, action: string, args: Record<string, unknown>) => {
    if (askingRef.current) {
      answerAction(requestId, { error: t("Najpierw odpowiedz na poprzednie pytanie.") });
      return;
    }
    askingRef.current = true;
    try {
      const preview = await transport!.previewHostAction!(extensionId, action, args);
      if (preview.risk === "R0") {
        // The backend remembers the consent given before.
        askingRef.current = false;
        void runHostAction(requestId, action, args);
        return;
      }
      setPendingAction({ requestId, action, args, preview });
    } catch (err) {
      askingRef.current = false;
      failAction(requestId, err);
    }
  };

  const decideAction = (agreed: boolean) => {
    const pending = pendingAction!;
    setPendingAction(null);
    askingRef.current = false;
    if (agreed) {
      void runHostAction(pending.requestId, pending.action, pending.args, pending.preview.risk === "R3" ? "R3" : "R2");
    } else {
      answerAction(pending.requestId, { error: t("Nie wyrażono zgody.") });
    }
  };

  const sendInit = async () => {
    const saved = await transport?.getExtensionState?.(extensionId).catch(() => null);
    postToFrame({
      type: "aether:host:init",
      extensionId,
      lang: getLanguage(),
      theme: document.documentElement.dataset.theme ?? "",
      state: saved?.state ?? {},
      orb: latest.current.orbStyle,
    });
  };
  const initRef = useRef(sendInit);
  initRef.current = sendInit;
  const actionsRef = useRef({ runHostAction, askForAction });
  actionsRef.current = { runHostAction, askForAction };
  const connectedRef = useRef(false);

  // A page that is being removed cannot turn its camera off any more.
  useEffect(
    () => () => {
      if (cameraUsedRef.current) {
        cameraUsedRef.current = false;
        void transport?.runHostAction?.(extensionId, "camera", { op: "stop" }).catch(() => undefined);
      }
    },
    [extensionId, transport]
  );
  useEffect(
    () =>
      onLanguageChange(() => {
        if (connectedRef.current) {
          void initRef.current();
        }
      }),
    []
  );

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
        if (!connectedRef.current && KEYBOARD_EXTENSIONS.has(extensionId)) {
          iframeRef.current?.focus();
        }
        connectedRef.current = true;
        void initRef.current();
        return;
      }
      if (msgType === "aether:ext:host_action") {
        const payload = data.payload as { action?: unknown; args?: unknown } | undefined;
        const action = typeof payload?.action === "string" ? payload.action : "";
        const args =
          payload?.args && typeof payload.args === "object" && !Array.isArray(payload.args)
            ? (payload.args as Record<string, unknown>)
            : {};
        if (!HOST_ACTIONS[extensionId]?.includes(action) || !transport?.runHostAction || !transport.previewHostAction) {
          return;
        }
        if (isSilent(action, args)) {
          void actionsRef.current.runHostAction(data.requestId ?? null, action, args);
        } else {
          void actionsRef.current.askForAction(data.requestId ?? null, action, args);
        }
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
        <div className="aether-scrim fixed inset-0 z-50 flex items-center justify-center p-4">
        <div
          role="alertdialog"
          aria-modal="true"
          data-testid="sandbox-tool-consent-modal"
          className="aether-float aether-panel-enter w-full max-w-md space-y-2.5 rounded-xl p-5 text-xs"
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
        </div>
      )}

      {pendingAction && (
        <div className="aether-scrim fixed inset-0 z-50 flex items-center justify-center p-4">
        <div
          role="alertdialog"
          aria-modal="true"
          aria-label={`Zgoda ${pendingAction.preview.risk}`}
          data-testid="host-action-consent"
          className="aether-float aether-panel-enter w-full max-w-md space-y-3 rounded-xl p-5 text-xs"
        >
          <p className={`font-semibold ${pendingAction.preview.risk === "R3" ? "text-danger-text" : "text-warn-text"}`}>
            Zgoda {pendingAction.preview.risk}: {name}
          </p>
          {pendingAction.action === "knowledge_graph" ? (
            <p className="leading-relaxed text-muted">
              Rozszerzenie odczyta początki Twoich notatek, karteczki i rozmów, aby narysować powiązania. Zostają na tym
              komputerze, a treści wyglądające na hasła są pomijane.
            </p>
          ) : pendingAction.action === "camera" ? (
            <p className="leading-relaxed text-muted">
              Rozszerzenie chce włączyć kamerę, aby pokazać podgląd i wykrywać dłonie. Obraz zostaje na tym komputerze i
              nie jest zapisywany. Zapytamy tylko raz; zgodę cofniesz, wyłączając to rozszerzenie. Ctrl+Alt+F9 zawsze
              wyłącza kamerę od razu.
            </p>
          ) : (
            <>
              <p className="text-muted">Po zatwierdzeniu AETHER wykona:</p>
              <ol data-testid="host-action-steps" className="max-h-56 list-decimal space-y-1 overflow-y-auto pl-5">
                {pendingAction.preview.steps.map((step, index) => (
                  <li key={index}>
                    <span className="break-words">{step.title}</span>{" "}
                    <span className="text-[10px] text-muted">{step.risk}</span>
                  </li>
                ))}
              </ol>
              {pendingAction.action === "room_sentinel" && (
                <p className="leading-relaxed text-muted">
                  Obraz z tej kamery będzie sprawdzany w tle, także po zamknięciu tego widoku. Zostaje w pamięci tego
                  komputera. Monitoring kończy przycisk Stop, wyłączenie AETHER albo Ctrl+Alt+F9.
                </p>
              )}
              {pendingAction.preview.risk === "R3" && (
                <p className="text-warn-text">
                  Zamknięcie programu może skasować niezapisaną pracę, więc o każdy zapytamy jeszcze osobno.
                </p>
              )}
            </>
          )}
          <div className="flex gap-2">
            <button type="button" data-testid="host-action-confirm" onClick={() => decideAction(true)} className={PRIMARY_BUTTON}>
              Zatwierdź ({pendingAction.preview.risk})
            </button>
            <button type="button" data-testid="host-action-cancel" onClick={() => decideAction(false)} className={SECONDARY_BUTTON}>
              Odrzuć
            </button>
          </div>
        </div>
        </div>
      )}

      <iframe
        ref={iframeRef}
        title={`${name} (sandbox)`}
        data-testid={`sandbox-iframe-${extensionId}`}
        sandbox="allow-scripts"
        {...(isTauriRuntime()
          ? { src: `http://aether-ext.localhost/${extensionId}` }
          : { srcDoc: withPolicy(html) })}
        referrerPolicy="no-referrer"
        className={`w-full ${HOST_ACTIONS[extensionId] ? "h-[clamp(480px,72vh,780px)]" : "h-[480px]"} rounded-xl border border-edge bg-canvas`}
      />
    </section>
  );
}
