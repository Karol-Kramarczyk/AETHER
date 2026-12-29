import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import type { AetherTransport } from "../services/apiClient";
import {
  dragNativeOrb,
  getNativeOrbPlacement,
  isTauriRuntime,
  setNativeOrbPanel,
} from "../services/tauriBridge";
import { useSlashCompletion } from "../services/useSlashCompletion";
import type { OrbState, TaskRecord } from "../types/system";
import { STATE_PALETTES } from "./AetherOrb";
import { MutedIcon, NewChatIcon, PaperclipIcon, SpeakerIcon, StopIcon } from "./icons";
import { SlashSuggestions } from "./SlashSuggestions";

export type OrbPanel = "bar" | "menu" | "clipboard" | "timers" | "notifications" | "widget";

export interface FloatingGlassOrbProps {
  state: OrbState;
  label: string;
  currentTask: TaskRecord | null;
  disabled?: boolean;
  submitting?: boolean;
  decidingApproval?: boolean;
  /** Latest assistant reply (may still be streaming). */
  replyText?: string | null;
  errorMessage?: string | null;
  /** Confirmation of a "/" command, e.g. where a file was saved. */
  noticeMessage?: string | null;
  /** Completes names in "/" commands. */
  transport?: AetherTransport;
  /** Audio and timer rings drawn around the sphere. */
  rings?: ReactNode;
  /** Increment to toggle the command bar (global shortcut). */
  commandBarSignal?: number;
  listening?: boolean;
  voiceDisabled?: boolean;
  visionDisabled?: boolean;
  /** Clipboard quick actions; provided only while there is clipboard text to act on. */
  clipboardPanel?: ReactNode | null;
  /** Recently copied texts; available also when there is nothing new in the clipboard. */
  clipboardHistoryPanel?: ReactNode | null;
  /** A new `seq` opens the given panel. */
  panelRequest?: { panel: OrbPanel; seq: number } | null;
  onCaptureRegion?: () => void;
  /** Copies text from a chosen part of the screen. */
  onReadScreenText?: () => void;
  onVoiceNote?: () => void;
  /** The microphone records a note, so the panel must stay in sight. */
  holdOpen?: boolean;
  notificationsPanel?: ReactNode | null;
  unreadCount?: number;
  /** Status widget: one line under the sphere, given only when the user turned it on. */
  renderWidgetPill?: ((open: () => void) => ReactNode) | null;
  widgetPanel?: ReactNode | null;
  widgetEnabled?: boolean;
  onToggleWidget?: () => void;
  /** Quick follow-ups under the latest reply. */
  chips?: ReactNode;
  onOpenPalette?: () => void;
  /** Running timers and reminders. */
  timersPanel?: ReactNode | null;
  timerCount?: number;
  /** Fired reminders; a new `noticeKey` opens the Orb without taking focus. */
  noticePanel?: ReactNode | null;
  noticeKey?: string | null;
  /** "Hej AETHER" standby; `null` when the backend does not report it. */
  standby?: boolean | null;
  onToggleStandby?: () => void;
  /** Document question panel; opening the bar is triggered by a new `documentKey`. */
  documentPanel?: ReactNode | null;
  documentKey?: string | null;
  /** A file is being dragged over the window. */
  dropActive?: boolean;
  speaking?: boolean;
  autoSpeak?: boolean;
  onToggleAutoSpeak?: () => void;
  onStopSpeaking?: () => void;
  onSpeak?: (text: string) => void;
  onNewConversation?: () => void;
  onAttachFile?: () => void;
  onSubmitCommand: (command: string) => Promise<void> | void;
  onExpandFullPanel: () => void;
  onOpenAetherSpace?: () => void;
  onTriggerKillSwitch: () => void;
  onToggleListening?: () => void;
  onDescribeScreen?: () => void;
  onHideToTray?: () => void;
  onCancelTask?: (taskId: string) => void;
  onApprove?: (approvalId: string) => void;
  onDeny?: (approvalId: string) => void;
}

const ICON_BUTTON_CLASS =
  "rounded-md p-1.5 text-[#F2F2F5]/60 transition hover:bg-white/8 hover:text-white disabled:opacity-35 disabled:hover:bg-transparent";

const DRAG_THRESHOLD_PX = 5;
const DOUBLE_CLICK_MS = 350;

const RESTING_STATES = new Set<OrbState>(["sleeping", "idle", "paused", "completed"]);
const ACTIVE_TASK_STATUSES = ["pending", "planning", "running", "waiting_for_approval", "paused"];
const FINISHED_TASK_STATUSES = ["completed", "failed"];
/** Tools whose full text belongs on the tile, not only the summary. */
const CONTENT_TOOL = /^(knowledge\.ask|clipboard\.ai_action|system\.brief|plugin\..+)$/;

const MENU_ITEM_CLASS =
  "flex w-full items-center justify-between gap-3 rounded-lg px-2.5 py-1.5 text-left text-xs text-[#F2F2F5]/85 transition hover:bg-white/8 hover:text-white disabled:opacity-40 disabled:hover:bg-transparent";

export function FloatingGlassOrb({
  state,
  label,
  currentTask,
  disabled = false,
  submitting = false,
  decidingApproval = false,
  replyText = null,
  errorMessage = null,
  noticeMessage = null,
  transport,
  rings,
  commandBarSignal = 0,
  listening = false,
  voiceDisabled = false,
  visionDisabled = false,
  clipboardPanel = null,
  clipboardHistoryPanel = null,
  panelRequest = null,
  onCaptureRegion,
  onReadScreenText,
  onVoiceNote,
  holdOpen = false,
  notificationsPanel = null,
  unreadCount = 0,
  renderWidgetPill = null,
  widgetPanel = null,
  widgetEnabled = false,
  onToggleWidget,
  chips,
  onOpenPalette,
  timersPanel = null,
  timerCount = 0,
  noticePanel = null,
  noticeKey = null,
  standby = null,
  onToggleStandby,
  documentPanel = null,
  documentKey = null,
  dropActive = false,
  speaking = false,
  autoSpeak = false,
  onToggleAutoSpeak,
  onStopSpeaking,
  onSpeak,
  onNewConversation,
  onAttachFile,
  onSubmitCommand,
  onExpandFullPanel,
  onOpenAetherSpace,
  onTriggerKillSwitch,
  onToggleListening,
  onDescribeScreen,
  onHideToTray,
  onCancelTask,
  onApprove,
  onDeny,
}: FloatingGlassOrbProps) {
  const [panel, setPanel] = useState<OrbPanel | null>(null);
  const [command, setCommand] = useState("");
  const [hovered, setHovered] = useState(false);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [placement, setPlacement] = useState({ opens_left: false, opens_up: false });
  const panelRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const lastClickRef = useRef(Number.NEGATIVE_INFINITY);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);

  const native = isTauriRuntime();
  const palette = STATE_PALETTES[state] ?? STATE_PALETTES.idle;
  const panelOpen = panel !== null;
  const dimmed = RESTING_STATES.has(state) && !hovered && !panelOpen;
  const approval = currentTask?.pending_approval ?? null;
  const isActiveTask = currentTask !== null && ACTIVE_TASK_STATUSES.includes(currentTask.status);
  const taskSummary =
    typeof currentTask?.result?.summary === "string" ? currentTask.result.summary : null;
  const taskContent =
    currentTask?.result?.dry_run === true && Array.isArray(currentTask.result.step_summaries)
      ? currentTask.result.step_summaries.map((line, index) => `${index + 1}. ${String(line)}`).join("\n")
      : currentTask?.steps.some((step) => CONTENT_TOOL.test(step.tool_name ?? "")) &&
          typeof currentTask.result?.content === "string"
        ? currentTask.result.content
        : null;

  // Panels opened by the user take focus; ones that announce an approval or result must not.
  const takeFocusRef = useRef(true);
  const openPanel = useCallback((next: OrbPanel, takeFocus = true) => {
    takeFocusRef.current = takeFocus;
    setPanel(next);
  }, []);
  const closePanel = useCallback(() => setPanel(null), []);

  // Keep the native window exactly as large as the sphere plus the open panel.
  useLayoutEffect(() => {
    if (!native) {
      return;
    }
    const el = panelRef.current;
    if (!panelOpen || !el) {
      void setNativeOrbPanel(0, false);
      return;
    }
    let cancelled = false;
    let lastHeight = 0;
    const fit = (focus: boolean) => {
      // Coarse steps avoid resizing the window on every streamed token.
      const height = Math.ceil((el.offsetHeight + 12) / 24) * 24;
      if (cancelled || (height === lastHeight && !focus)) {
        return;
      }
      lastHeight = height;
      void setNativeOrbPanel(height, focus).then(() => {
        if (focus && !cancelled) {
          inputRef.current?.focus();
        }
      });
    };
    const observer = new ResizeObserver(() => fit(false));
    // Anchor the sphere to the correct corner first, then grow the window away from it.
    void getNativeOrbPlacement().then((next) => {
      if (cancelled) {
        return;
      }
      if (next) {
        setPlacement(next);
      }
      fit(takeFocusRef.current);
      observer.observe(el);
    });
    return () => {
      cancelled = true;
      observer.disconnect();
    };
  }, [native, panelOpen]);

  useEffect(() => {
    if (panel === "bar" && takeFocusRef.current) {
      inputRef.current?.focus();
    }
  }, [panel]);

  // Esc or losing focus (click on the desktop / another app) collapses back to the sphere.
  useEffect(() => {
    if (!panelOpen) {
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        closePanel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    if (!holdOpen) {
      window.addEventListener("blur", closePanel);
    }
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("blur", closePanel);
    };
  }, [closePanel, holdOpen, panelOpen]);

  const handledSignalRef = useRef(0);
  useEffect(() => {
    if (commandBarSignal === handledSignalRef.current) {
      return;
    }
    handledSignalRef.current = commandBarSignal;
    if (panel === "bar") {
      closePanel();
    } else {
      openPanel("bar");
    }
  }, [closePanel, commandBarSignal, openPanel, panel]);

  const requestSeq = panelRequest?.seq ?? 0;
  const requestedPanel = panelRequest?.panel;
  useEffect(() => {
    if (requestSeq > 0 && requestedPanel) {
      openPanel(requestedPanel);
    }
  }, [openPanel, requestSeq, requestedPanel]);

  useEffect(() => {
    if (documentKey) {
      openPanel("bar");
    }
  }, [documentKey, openPanel]);

  useEffect(() => {
    if (noticeKey) {
      takeFocusRef.current = false;
      setPanel((prev) => prev ?? "bar");
    }
  }, [noticeKey]);

  // Surface a new approval request or a finished task even if the bar was closed meanwhile.
  const approvalId = approval?.id ?? null;
  const taskId = currentTask?.id ?? null;
  const taskFinished = currentTask !== null && FINISHED_TASK_STATUSES.includes(currentTask.status);
  const seenApprovalRef = useRef(approvalId);
  const runningTaskRef = useRef<string | null>(null);
  useEffect(() => {
    const newApproval = approvalId !== null && approvalId !== seenApprovalRef.current;
    const justFinished = taskFinished && runningTaskRef.current === taskId;
    seenApprovalRef.current = approvalId;
    runningTaskRef.current = isActiveTask ? taskId : null;
    if (newApproval || justFinished) {
      takeFocusRef.current = false;
      setPanel((prev) => (prev === null || prev === "clipboard" ? "bar" : prev));
    }
  }, [approvalId, isActiveTask, taskFinished, taskId]);

  const handlePointerDown = (e: PointerEvent<HTMLButtonElement>) => {
    if (e.button > 0) {
      return;
    }
    dragRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      originX: offset.x,
      originY: offset.y,
      moved: false,
    };
  };

  const handlePointerMove = (e: PointerEvent<HTMLButtonElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== e.pointerId) {
      return;
    }
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) <= DRAG_THRESHOLD_PX) {
      return;
    }
    if (native) {
      // Windows takes over the pointer from here, so no pointerup follows.
      dragRef.current = null;
      closePanel();
      void dragNativeOrb();
      return;
    }
    drag.moved = true;
    setOffset({ x: drag.originX + dx, y: drag.originY + dy });
  };

  const handlePointerUp = () => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag || drag.moved) {
      return;
    }
    const now = performance.now();
    const secondClick = now - lastClickRef.current < DOUBLE_CLICK_MS;
    lastClickRef.current = now;
    if (secondClick) {
      // The first click resized the native window, which moves the Orb in page coordinates, so
      // WebView2 never reports a dblclick there. In a browser onDoubleClick handles it.
      if (native) {
        onExpandFullPanel();
      }
      return;
    }
    if (panelOpen) {
      if (!holdOpen) {
        closePanel();
      }
    } else {
      openPanel("bar");
    }
  };

  const send = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || disabled || submitting) {
      return;
    }
    setCommand("");
    await onSubmitCommand(trimmed);
  };
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void send(command);
  };
  const slash = useSlashCompletion(command, setCommand, (text) => void send(text), transport);

  const runAndClose = (action?: () => void) => () => {
    closePanel();
    action?.();
  };

  const horizontal = placement.opens_left ? "right" : "left";
  const vertical = placement.opens_up ? "bottom" : "top";

  return (
    <div
      data-testid="floating-glass-orb-container"
      data-orb-state={state}
      style={native ? undefined : { transform: `translate3d(${offset.x}px, ${offset.y}px, 0)` }}
      className={`select-none ${native ? "fixed inset-0" : "relative h-[180px] w-[180px]"}`}
      onPointerDown={(e) => {
        if (e.target === e.currentTarget && !holdOpen) {
          closePanel();
        }
      }}
    >
      <div
        className="pointer-events-none absolute flex h-[180px] w-[180px] items-center justify-center transition-opacity duration-300"
        style={{ [horizontal]: 0, [vertical]: 0, opacity: dimmed ? 0.78 : 1 }}
        data-testid="floating-orb-sphere"
        data-dimmed={dimmed}
      >
        <div
          aria-hidden="true"
          className="absolute inset-2 rounded-full transition-all duration-500"
          style={{
            background: `radial-gradient(circle closest-side, ${palette.glow} 45%, transparent 100%)`,
            opacity: hovered || dropActive || !dimmed ? 1 : 0.7,
          }}
        />
        {rings}
        {palette.active && (
          <div
            aria-hidden="true"
            className="absolute h-[108px] w-[108px] animate-spin rounded-full p-px"
            style={{
              animationDuration: "3.6s",
              background: `conic-gradient(from 0deg, transparent 0deg 215deg, ${palette.ring} 320deg, transparent 360deg)`,
              WebkitMask: "linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0)",
              WebkitMaskComposite: "xor",
              maskComposite: "exclude",
            }}
          />
        )}
        <button
          type="button"
          data-testid="floating-glass-orb"
          aria-label={`Floating Orb AETHER — ${label}`}
          aria-expanded={panelOpen}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerEnter={() => setHovered(true)}
          onPointerLeave={() => setHovered(false)}
          onDoubleClick={onExpandFullPanel}
          onContextMenu={(e) => {
            e.preventDefault();
            openPanel("menu");
          }}
          className={`pointer-events-auto relative h-24 w-24 cursor-pointer touch-none overflow-hidden rounded-full border transition-[border-color,box-shadow] duration-500 focus:outline-none ${
            state === "speaking" ? "aether-orb-speaking" : ""
          }`}
          style={{
            borderColor: dropActive ? "#FFFFFF" : palette.ring,
            background:
              "radial-gradient(circle at 32% 26%, rgba(255,255,255,0.18) 0%, rgba(16,17,24,0.78) 40%, rgba(8,9,13,0.95) 100%)",
            boxShadow:
              "inset 0 1px 1.5px rgba(255,255,255,0.28), inset 0 -12px 24px rgba(0,0,0,0.6)",
          }}
        >
          <span
            aria-hidden="true"
            className="absolute -bottom-2 left-1/2 h-16 w-16 -translate-x-1/2 rounded-full blur-lg transition-all duration-500"
            style={{
              background: `radial-gradient(circle, ${palette.coreTint} 0%, transparent 72%)`,
            }}
          />
          <span
            aria-hidden="true"
            className="absolute top-3 left-4 h-5 w-8 -rotate-24 rounded-full bg-white/25 blur-[3px]"
          />
          <span
            aria-hidden="true"
            className="absolute inset-[2px] rounded-full border border-white/10"
          />
          <span data-testid="floating-orb-state-code" className="sr-only">
            {label}
          </span>
        </button>
        {!panelOpen && renderWidgetPill?.(() => openPanel("widget"))}
        {clipboardPanel && (
          <span
            data-testid="floating-orb-clipboard-dot"
            aria-label="Tekst w schowku"
            role="status"
            className="absolute top-[50px] right-[50px] h-2 w-2 rounded-full border border-black/40 bg-white"
          />
        )}
      </div>

      {panelOpen && (
        <div
          ref={panelRef}
          data-testid="floating-orb-popover"
          className="aether-orb-panel absolute max-h-[328px] w-[330px] space-y-2.5 overflow-y-auto rounded-2xl border border-white/12 bg-[#0C0D12]/88 p-3 text-xs text-[#F2F2F5]"
          style={{ [horizontal]: 42, [vertical]: 148 }}
        >
          {panel === "menu" && (
            <div role="menu" aria-label="Menu Orba" data-testid="floating-orb-menu">
              <button
                type="button"
                role="menuitem"
                disabled={voiceDisabled || !onToggleListening}
                onClick={runAndClose(onToggleListening)}
                className={MENU_ITEM_CLASS}
              >
                {listening ? "Zatrzymaj nasłuch" : "Nasłuch (Push-to-Talk)"}
              </button>
              {onToggleStandby && standby !== null && (
                <button
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={standby}
                  disabled={voiceDisabled}
                  onClick={runAndClose(onToggleStandby)}
                  className={MENU_ITEM_CLASS}
                >
                  Tryb uśpienia («Hej AETHER»)
                  <span className={standby ? "text-[#7FDAB3]" : "opacity-60"}>
                    {standby ? "wł." : "wył."}
                  </span>
                </button>
              )}
              <button
                type="button"
                role="menuitem"
                disabled={visionDisabled || !onDescribeScreen}
                onClick={runAndClose(onDescribeScreen)}
                className={MENU_ITEM_CLASS}
              >
                Opisz ekran <span className="text-[#F2C97D]/80">zgoda R2</span>
              </button>
              {onCaptureRegion && (
                <button
                  type="button"
                  role="menuitem"
                  disabled={visionDisabled}
                  onClick={runAndClose(onCaptureRegion)}
                  className={MENU_ITEM_CLASS}
                >
                  Zaznacz obszar ekranu
                </button>
              )}
              {onReadScreenText && (
                <button
                  type="button"
                  role="menuitem"
                  disabled={visionDisabled}
                  onClick={runAndClose(onReadScreenText)}
                  className={MENU_ITEM_CLASS}
                >
                  Kopiuj tekst z ekranu <span className="opacity-60">/ocr</span>
                </button>
              )}
              {onVoiceNote && (
                <button
                  type="button"
                  role="menuitem"
                  disabled={voiceDisabled}
                  onClick={runAndClose(onVoiceNote)}
                  className={MENU_ITEM_CLASS}
                >
                  Notatka głosowa <span className="opacity-60">do 60 s</span>
                </button>
              )}
              <button
                type="button"
                role="menuitem"
                disabled={!clipboardPanel && !clipboardHistoryPanel}
                onClick={() => openPanel("clipboard")}
                className={MENU_ITEM_CLASS}
              >
                {clipboardHistoryPanel ? "Schowek i historia" : "Akcje ze schowka"}
              </button>
              {timersPanel && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => openPanel("timers")}
                  className={MENU_ITEM_CLASS}
                >
                  Timery i przypomnienia
                  {timerCount > 0 && <span className="tabular-nums opacity-60">{timerCount}</span>}
                </button>
              )}
              {notificationsPanel && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => openPanel("notifications")}
                  className={MENU_ITEM_CLASS}
                >
                  Powiadomienia
                  {unreadCount > 0 && <span className="tabular-nums opacity-60">{unreadCount}</span>}
                </button>
              )}
              {onToggleWidget && (
                <button
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={widgetEnabled}
                  onClick={runAndClose(onToggleWidget)}
                  className={MENU_ITEM_CLASS}
                >
                  Widżet statusu
                  <span className={widgetEnabled ? "text-[#7FDAB3]" : "opacity-60"}>{widgetEnabled ? "wł." : "wył."}</span>
                </button>
              )}
              <button
                type="button"
                role="menuitem"
                onClick={runAndClose(onTriggerKillSwitch)}
                className={`${MENU_ITEM_CLASS} text-[#F4A6B0]`}
              >
                Kill-Switch <span className="opacity-60">Ctrl+Alt+F9</span>
              </button>
              <div className="my-1 h-px bg-white/10" />
              <button
                type="button"
                role="menuitem"
                onClick={runAndClose(onExpandFullPanel)}
                className={MENU_ITEM_CLASS}
              >
                Otwórz pełny panel
              </button>
              {onOpenPalette && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={runAndClose(onOpenPalette)}
                  className={MENU_ITEM_CLASS}
                >
                  Paleta i wtyczki <span className="opacity-60">Ctrl+K</span>
                </button>
              )}
              {onOpenAetherSpace && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={runAndClose(onOpenAetherSpace)}
                  className={MENU_ITEM_CLASS}
                >
                  Otwórz AetherSpace
                </button>
              )}
              <button
                type="button"
                role="menuitem"
                disabled={!onHideToTray}
                onClick={runAndClose(onHideToTray)}
                className={MENU_ITEM_CLASS}
              >
                Ukryj do zasobnika
              </button>
            </div>
          )}

          {noticePanel}

          {panel === "timers" && timersPanel}

          {panel === "notifications" && notificationsPanel}

          {panel === "widget" && widgetPanel}

          {panel === "clipboard" &&
            (clipboardPanel || clipboardHistoryPanel ? (
              <>
                {clipboardPanel}
                {clipboardHistoryPanel}
              </>
            ) : (
              <p className="text-[#F2F2F5]/60">Schowek jest pusty.</p>
            ))}

          {panel === "bar" && (
            <>
              <form onSubmit={handleSubmit}>
                <input
                  ref={inputRef}
                  type="text"
                  data-testid="floating-command-input"
                  aria-label="Szybkie polecenie Floating Orb"
                  value={command}
                  onChange={(e) => setCommand(e.target.value)}
                  onKeyDown={slash.onKeyDown}
                  placeholder="Zapytaj, wydaj polecenie lub wpisz /…"
                  className="w-full bg-transparent px-1 py-0.5 text-[13px] text-[#F2F2F5] placeholder:text-[#F2F2F5]/40 focus:outline-none"
                />
              </form>
              <SlashSuggestions
                suggestions={slash.suggestions}
                selected={slash.selected}
                onChoose={slash.choose}
              />

              <div className="flex items-center gap-0.5" data-testid="floating-orb-toolbar">
                {onAttachFile && (
                  <button
                    type="button"
                    data-testid="floating-attach-btn"
                    aria-label="Zapytaj o plik"
                    title="Zapytaj o plik — możesz też upuścić go na Orba"
                    onClick={onAttachFile}
                    className={ICON_BUTTON_CLASS}
                  >
                    <PaperclipIcon />
                  </button>
                )}
                {onToggleAutoSpeak && (
                  <button
                    type="button"
                    data-testid="floating-auto-speak-btn"
                    aria-label="Czytaj odpowiedzi na głos"
                    aria-pressed={autoSpeak}
                    title={autoSpeak ? "Czytanie odpowiedzi: włączone" : "Czytanie odpowiedzi: wyłączone"}
                    onClick={onToggleAutoSpeak}
                    className={`${ICON_BUTTON_CLASS} ${autoSpeak ? "text-accent-text" : ""}`}
                  >
                    {autoSpeak ? <SpeakerIcon /> : <MutedIcon />}
                  </button>
                )}
                {onNewConversation && (
                  <button
                    type="button"
                    data-testid="floating-new-chat-btn"
                    aria-label="Nowa rozmowa"
                    title="Nowa rozmowa — czyści kontekst"
                    onClick={onNewConversation}
                    className={ICON_BUTTON_CLASS}
                  >
                    <NewChatIcon />
                  </button>
                )}
                {speaking && onStopSpeaking && (
                  <button
                    type="button"
                    data-testid="floating-stop-speaking-btn"
                    title="Przerwij czytanie (Esc)"
                    onClick={onStopSpeaking}
                    className="ml-auto flex items-center gap-1 rounded-md bg-white/10 px-2 py-1 text-[11px] hover:bg-white/18"
                  >
                    <StopIcon /> Stop
                  </button>
                )}
              </div>

              <div className="flex items-center justify-between gap-2 px-1 text-[11px]">
                <span className={`truncate ${palette.text}`}>{label}</span>
                <button
                  type="button"
                  data-testid="floating-kill-switch-btn"
                  onClick={onTriggerKillSwitch}
                  title="Globalny Kill-Switch (Ctrl+Alt+F9)"
                  className="shrink-0 text-[#F4A6B0]/75 transition hover:text-[#F4A6B0]"
                >
                  Kill-Switch
                </button>
              </div>

              {noticeMessage && !errorMessage && (
                <p role="status" className="px-1 text-[11px] break-all text-[#7FDAB3]">
                  {noticeMessage}
                </p>
              )}
              {errorMessage && (
                <p
                  role="alert"
                  className="rounded-lg bg-[#E05A6D]/12 px-2.5 py-1.5 text-[11px] text-[#F4A6B0]"
                >
                  {errorMessage}
                </p>
              )}

              {documentPanel}

              {replyText && (
                <div className="rounded-lg bg-white/5 px-2.5 py-2">
                  <p
                    data-testid="floating-orb-reply"
                    className="max-h-40 overflow-y-auto leading-relaxed whitespace-pre-wrap select-text"
                  >
                    {replyText}
                  </p>
                  {onSpeak && !speaking && (
                    <button
                      type="button"
                      data-testid="floating-speak-reply-btn"
                      aria-label="Przeczytaj odpowiedź na głos"
                      title="Przeczytaj na głos"
                      onClick={() => onSpeak(replyText)}
                      className="mt-1 text-[#F2F2F5]/55 transition hover:text-white"
                    >
                      <SpeakerIcon />
                    </button>
                  )}
                </div>
              )}
              {replyText && chips}

              {currentTask && (
                <div
                  data-testid="floating-orb-task-summary"
                  className="space-y-2 rounded-lg bg-white/5 p-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate font-medium">{currentTask.title}</p>
                    <span className="shrink-0 text-[11px] text-[#F2F2F5]/60 tabular-nums">
                      {currentTask.progress.completed_steps}/{currentTask.progress.total_steps}
                    </span>
                  </div>
                  {currentTask.current_step && (
                    <p className="text-[11px] text-[#F2F2F5]/70">
                      {currentTask.current_step.title}
                    </p>
                  )}
                  {taskSummary && (
                    <p className="max-h-32 overflow-y-auto whitespace-pre-wrap select-text">
                      {taskSummary}
                    </p>
                  )}
                  {taskSummary && taskFinished && onSpeak && !speaking && (
                    <button
                      type="button"
                      data-testid="floating-speak-task-btn"
                      aria-label="Przeczytaj wynik na głos"
                      title="Przeczytaj na głos"
                      onClick={() => onSpeak(taskSummary)}
                      className="block text-[#F2F2F5]/55 transition hover:text-white"
                    >
                      <SpeakerIcon />
                    </button>
                  )}
                  {taskContent && (
                    <p
                      data-testid="floating-orb-task-content"
                      className="max-h-40 overflow-y-auto whitespace-pre-wrap select-text"
                    >
                      {taskContent}
                    </p>
                  )}
                  {currentTask.error && <p className="text-[#F4A6B0]">{currentTask.error}</p>}

                  {approval && onApprove && onDeny && (
                    <div className="space-y-1.5 border-t border-white/10 pt-2">
                      <p className="text-[11px] text-[#F2C97D]">
                        Zgoda {approval.risk_level}: {approval.operation_summary}
                      </p>
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          disabled={decidingApproval}
                          onClick={() => onApprove(approval.id)}
                          className="flex-1 rounded-md bg-white/12 px-2 py-1 text-[11px] font-medium hover:bg-white/20 disabled:opacity-40"
                        >
                          Zatwierdź
                        </button>
                        <button
                          type="button"
                          disabled={decidingApproval}
                          onClick={() => onDeny(approval.id)}
                          className="flex-1 rounded-md bg-[#E05A6D]/20 px-2 py-1 text-[11px] font-medium text-[#F4A6B0] hover:bg-[#E05A6D]/30 disabled:opacity-40"
                        >
                          Odrzuć
                        </button>
                      </div>
                    </div>
                  )}

                  {isActiveTask && onCancelTask && (
                    <button
                      type="button"
                      onClick={() => onCancelTask(currentTask.id)}
                      className="text-[11px] text-[#F4A6B0]/80 hover:text-[#F4A6B0]"
                    >
                      Zatrzymaj zadanie
                    </button>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
