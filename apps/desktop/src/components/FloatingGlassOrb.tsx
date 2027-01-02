import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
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
import type { Draft } from "../services/draft";
import type { OrbFeeling } from "../services/slashCommands";
import { useOrbClicks } from "../services/useOrbClicks";
import type { ApprovalRequestRecord, MicrophoneState, OrbState, ReminderItem, TaskRecord } from "../types/system";
import { ENABLE_AETHER_SPACE } from "../config/features";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { OrbGeometry, STATE_PALETTES } from "./AetherOrb";
import { ClipboardIcon, CommandIcon, GearIcon, MicIcon, PlugIcon, ScanTextIcon, SpeakerIcon } from "./icons";
import type { QuickAction } from "./ActionRow";
import { MicMutedMark, MicrophoneButton } from "./MicrophoneButton";
import { MicroPill, PillList, useCurrentPills, type PillItem } from "./MicroPill";
import { OrbLiveCaption } from "./OrbLiveCaption";
import { useOrbVisual, type OrbVisualState } from "./orbVisual";
import { QuickCommandBar } from "./QuickCommandBar";
import { useOrbitalBar, type OrbitalRequest } from "./orbital/useOrbitalBar";

const OrbitalContextBars = lazy(async () => ({
  default: (await import("./orbital/OrbitalContextBars")).OrbitalContextBars,
}));

/** `bar` is the two-row command bar alone; `details` adds the reply, the task and its consent. */
export type OrbPanel =
  | "bar"
  | "details"
  | "help"
  | "menu"
  | "clipboard"
  | "timers"
  | "notifications"
  | "widget"
  | "queue"
  | "context"
  | "pick"
  | "ask-docs"
  | "scratchpad";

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
  /** Earlier commands for ↑/↓. */
  commandHistory?: string[];
  /** Text of the command field, kept by the parent. */
  draft?: Draft;
  /** AETHER writes or speaks and can be stopped. */
  onStop?: () => void;
  waiting?: boolean;
  feeling?: OrbFeeling | null;
  onBoop?: () => void;
  onOpenPlugins?: () => void;
  helpPanel?: ReactNode;
  /** Completes names in "/" commands. */
  transport?: AetherTransport;
  /** Audio and timer rings drawn around the Orb, for its size. */
  rings?: (size: number) => ReactNode;
  /** Increment to toggle the command bar (global shortcut). */
  commandBarSignal?: number;
  listening?: boolean;
  voiceDisabled?: boolean;
  visionDisabled?: boolean;
  /** Mute state shared with Windows; without it the switch is not shown. */
  microphone?: MicrophoneState | null;
  microphoneShortcut?: string;
  /** Shown for two seconds after the microphone was switched. */
  microphoneNotice?: string | null;
  onToggleMicrophone?: () => void;
  /** Reads the clipboard; the menu of actions comes back in `contextPanel`. */
  onQuickContext?: () => void;
  contextPanel?: ((close: () => void) => ReactNode) | null;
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
  /** Now playing: one line under the sphere, given only when the user turned it on. */
  renderWidgetPill?: ((open: () => void) => ReactNode) | null;
  widgetPanel?: ReactNode | null;
  widgetEnabled?: boolean;
  onToggleWidget?: () => void;
  /** Quick follow-ups under the latest reply. */
  chips?: ReactNode;
  onOpenPalette?: () => void;
  /** Bars that may slide out; empty for ordinary conversation and when they are switched off. */
  orbital?: OrbitalRequest[];
  timers?: ReminderItem[];
  onPauseTimer?: (id: string, paused: boolean) => void;
  onCancelTimer?: (id: string) => void;
  onOrbitalTask?: (task: TaskRecord) => void;
  /** Running timers and reminders. */
  timersPanel?: ReactNode | null;
  timerCount?: number;
  /** Fired reminders and warnings, most important first. */
  notices?: PillItem[];
  /** Do Not Disturb or time to work: the Orb keeps out of the way. */
  focus?: boolean;
  /** What the media pill plays. */
  music?: boolean;
  /** Night or a long break from the computer. */
  sleepy?: boolean;
  /** No connection with the backend. */
  offline?: boolean;
  eyesEnabled?: boolean;
  onOpenSettings?: () => void;
  /** "Hej AETHER" standby; `null` when the backend does not report it. */
  standby?: boolean | null;
  onToggleStandby?: () => void;
  /** Document question panel; opening the bar is triggered by a new `documentKey`. */
  documentPanel?: ReactNode | null;
  documentKey?: string | null;
  /** A file is being dragged over the window. */
  dropActive?: boolean;
  speaking?: boolean;
  liveCaptionsEnabled?: boolean;
  liveCaptionText?: string | null;
  autoSpeak?: boolean;
  onToggleAutoSpeak?: () => void;
  onSpeak?: (text: string) => void;
  onNewConversation?: () => void;
  onAttachFile?: () => void;
  onSubmitCommand: (command: string) => Promise<void> | void;
  /** Copies the result of a calculation typed in the command bar. */
  onCopyAnswer?: (value: string) => Promise<void> | void;
  onExpandFullPanel: () => void;
  onOpenAetherSpace?: () => void;
  onPickScreen?: () => void;
  onAskDocs?: (question: string) => void;
  onOpenHud?: () => void;
  onOpenAudit?: () => void;
  onOpenVault?: () => void;
  onOpenBriefing?: () => void;
  onOpenAutomation?: () => void;
  /** Present when the CFOP trainer extension is installed and on. */
  onOpenTrainer?: () => void;
  /** Present when the Room Sentinel extension is installed and on. */
  onOpenSentinel?: () => void;
  /** Present when the Page Watcher extension is installed and on. */
  onOpenPageWatcher?: () => void;
  /** Something that cannot wait, e.g. a person seen by the camera; it takes the place of everything else beside the Orb. */
  alertCard?: ReactNode | null;
  pickPanel?: ReactNode | null;
  scratchpadPanel?: ReactNode | null;
  onActivity?: () => void;
  onTrustR2Tool?: (toolName: string) => void;
  onTriggerKillSwitch: () => void;
  onToggleListening?: () => void;
  onDescribeScreen?: () => void;
  onHideToTray?: () => void;
  onCancelTask?: (taskId: string) => void;
  onApprove?: (approvalId: string) => void;
  onDeny?: (approvalId: string) => void;
}

/** Small round buttons at the lower edge of the Orb. */
const ORB_BUTTON =
  "pointer-events-auto absolute bottom-[33px] flex h-7 w-7 items-center justify-center rounded-full border border-edge bg-solid";
const DRAG_THRESHOLD_PX = 5;
/** Diameter of the drawn hexagon Orb; its cell (the collapsed window) is 180 px wide. */
const SPHERE_PX = 114;
/** Anchored flush beside the flat vertical edge of the hexagon (90 + 57 * 0.797 ≈ 135.4 px). */
const SIDE_OFFSET_PX = 138;
/** How often a resting Orb checks that the screen under it has not changed. */
const SCREEN_CHECK_MS = 5000;
const RESULT_MS = 10_000;
const NOTICE_MS = 8000;
const ERROR_MS = 6000;
const NO_NOTICES: PillItem[] = [];
const NO_HISTORY: string[] = [];
const NO_ORBITAL: OrbitalRequest[] = [];
const NO_TIMERS: ReminderItem[] = [];

/** Work area and scale of the monitor under the Orb. */
function screenSignature(): string {
  const { availLeft = 0, availTop = 0, availWidth, availHeight } = window.screen as Screen & {
    availLeft?: number;
    availTop?: number;
  };
  return [availLeft, availTop, availWidth, availHeight, window.devicePixelRatio].join();
}

/**
 * The shell opens a panel upwards when 340 px do not fit below. On a low screen there may be less room
 * above than that, so the panel has to be lower there.
 */
export function maxPanelHeight(availableHeight: number): number {
  return Math.max(180, Math.min(372, availableHeight - 440));
}

/** Looks in which the Orb fades a little into the desktop. */
const RESTING = new Set<OrbVisualState>(["muted", "focus", "sleep", "idle"]);
const ACTIVE_TASK_STATUSES = ["pending", "planning", "running", "waiting_for_approval", "paused"];
const FINISHED_TASK_STATUSES = ["completed", "failed"];
/** Tools whose full text belongs on the tile, not only the summary. */
const CONTENT_TOOL = /^(knowledge\.ask|clipboard\.ai_action|system\.brief|plugin\..+)$/;

const MENU_ITEM_CLASS =
  "flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] text-fg/85 transition lit-tint/8 hover:text-fg disabled:opacity-40";
const MENU_TILE_CLASS =
  "flex min-w-0 flex-col items-start rounded-lg border border-edge bg-tint/4 px-2.5 py-1.5 text-left text-[11px] text-fg/90 transition lit-tint/10 hover:text-fg disabled:opacity-40";

function compactConsentSummary(approval: ApprovalRequestRecord): string {
  const raw = (approval.expected_effect || approval.operation_summary || "").trim();
  const withoutSources = raw.replace(/\s*Źródła:\s*[\s\S]*$/i, "").replace(/\s*Sources:\s*[\s\S]*$/i, "").trim();
  const base = withoutSources || approval.operation_summary;
  if (approval.sends_data_externally) {
    return /sekret|ukryt|secret|masked/i.test(base) ? base : `${base} · sekrety ukryte`;
  }
  return /lokal|local/i.test(base) ? base : `${base} · wyłącznie lokalnie`;
}

function OrbConsentCard({
  approval,
  completedSteps,
  totalSteps,
  detailsOpen,
  onToggleDetails,
}: {
  approval: ApprovalRequestRecord;
  completedSteps: number;
  totalSteps: number;
  detailsOpen: boolean;
  onToggleDetails: () => void;
}) {
  const targets = approval.target_resources;
  const summary = compactConsentSummary(approval);
  const countLabel =
    targets.length === 1 ? "1 źródło" : targets.length >= 2 && targets.length <= 4 ? `${targets.length} źródła` : `${targets.length} źródeł`;
  return (
    <div key={approval.id} data-testid="orb-consent-card" className="aether-panel-enter space-y-2 rounded-lg bg-warn/8 p-2.5">
      <div className="flex items-start justify-between gap-2">
        <p data-testid="orb-consent-title" className="min-w-0 flex-1 font-medium leading-snug break-words text-fg">
          {approval.operation_summary}
        </p>
        <div className="flex shrink-0 items-center gap-1.5">
          <span className="text-[10px] text-muted tabular-nums">
            {completedSteps}/{totalSteps}
          </span>
          <span className="rounded-full bg-warn/20 px-1.5 py-0.5 text-[10px] font-semibold text-warn-text">
            {approval.risk_level}
          </span>
        </div>
      </div>

      <p data-testid="orb-consent-summary" className="line-clamp-2 text-[11px] leading-snug break-words text-fg/80 [overflow-wrap:anywhere]">
        {summary}
      </p>

      <div>
        <button
          type="button"
          data-testid="orb-consent-details-toggle"
          aria-expanded={detailsOpen}
          onClick={onToggleDetails}
          className="flex w-full items-center justify-between gap-2 rounded-md bg-tint/6 px-2 py-1 text-[11px] text-muted transition hover:text-fg"
        >
          <span className="truncate">
            {targets.length > 0 ? `Szczegóły / Zakres (${countLabel})` : "Szczegóły / Zakres"}
          </span>
          <span aria-hidden="true" className="shrink-0">
            {detailsOpen ? "▴" : "▾"}
          </span>
        </button>
        {detailsOpen && (
          <div
            data-testid="orb-consent-details"
            className="mt-1.5 max-h-24 space-y-1 overflow-y-auto rounded-md border border-edge bg-canvas p-2 text-[11px] text-fg/85"
          >
            <p className="text-[10px] text-muted break-words">
              Narzędzie: <code className="text-accent-text">{approval.tool_name}</code> ·{" "}
              {approval.reversible ? "Odwracalne" : "Nieodwracalne"}
            </p>
            {targets.length > 0 ? (
              <ul className="space-y-0.5 font-mono text-[10px] break-all">
                {targets.map((target, index) => (
                  <li key={index}>{target}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[10px] text-muted">Tylko to polecenie</p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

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
  commandHistory = NO_HISTORY,
  draft,
  onStop,
  waiting = false,
  feeling = null,
  onBoop,
  onOpenPlugins,
  helpPanel = null,
  rings,
  commandBarSignal = 0,
  listening = false,
  voiceDisabled = false,
  visionDisabled = false,
  microphone = null,
  microphoneShortcut,
  microphoneNotice = null,
  onToggleMicrophone,
  onQuickContext,
  contextPanel = null,
  clipboardPanel = null,
  clipboardHistoryPanel = null,
  panelRequest = null,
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
  orbital = NO_ORBITAL,
  timers = NO_TIMERS,
  onPauseTimer,
  onCancelTimer,
  onOrbitalTask,
  timersPanel = null,
  timerCount = 0,
  notices = NO_NOTICES,
  focus = false,
  music = false,
  sleepy = false,
  offline = false,
  eyesEnabled = true,
  onOpenSettings,
  standby = null,
  onToggleStandby,
  documentPanel = null,
  documentKey = null,
  dropActive = false,
  speaking = false,
  liveCaptionsEnabled = true,
  liveCaptionText = null,
  autoSpeak = false,
  onToggleAutoSpeak,
  onSpeak,
  onNewConversation,
  onAttachFile,
  onSubmitCommand,
  onCopyAnswer,
  onExpandFullPanel,
  onOpenAetherSpace,
  onPickScreen,
  onAskDocs,
  onOpenHud,
  onOpenAudit,
  onOpenVault,
  onOpenBriefing,
  onOpenAutomation,
  onOpenTrainer,
  onOpenSentinel,
  onOpenPageWatcher,
  alertCard,
  pickPanel = null,
  scratchpadPanel = null,
  onActivity,
  onTrustR2Tool,
  onTriggerKillSwitch,
  onToggleListening,
  onDescribeScreen,
  onHideToTray,
  onCancelTask,
  onApprove,
  onDeny,
}: FloatingGlassOrbProps) {
  const [panel, setPanel] = useState<OrbPanel | null>(null);
  const [hovered, setHovered] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [finishedId, setFinishedId] = useState<string | null>(null);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [placement, setPlacement] = useState({ opens_left: false, opens_up: false });
  const [screenKey, setScreenKey] = useState(screenSignature);
  /** The native window is already large enough for what stands beside or under the Orb. */
  const [roomMade, setRoomMade] = useState(false);
  const [captionVisible, setCaptionVisible] = useState(false);
  const [consentDetailsOpen, setConsentDetailsOpen] = useState(false);
  const [askDocsQuery, setAskDocsQuery] = useState("");
  const panelRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);

  const native = isTauriRuntime();
  const maxPanel = native ? maxPanelHeight(window.screen.availHeight) : 328;
  const palette = STATE_PALETTES[state] ?? STATE_PALETTES.idle;
  const panelOpen = panel !== null;
  const awake = hovered || panelOpen;
  const look = useOrbVisual({
    state,
    errorMessage,
    muted: Boolean(microphone?.muted),
    focus,
    music,
    sleep: sleepy && !awake,
  });
  const dimmed = RESTING.has(look) && !awake;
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
  const openPanel = useCallback(
    (next: OrbPanel, takeFocus = true) => {
      takeFocusRef.current = takeFocus;
      setPanel(next);
      onActivity?.();
    },
    [onActivity]
  );
  const closePanel = useCallback(() => setPanel(null), []);

  const approvalId = approval?.id ?? null;
  useEffect(() => {
    setConsentDetailsOpen(false);
  }, [approvalId]);
  const taskId = currentTask?.id ?? null;
  const orbitalBar = useOrbitalBar(orbital, { native, hovered });
  // The bar says the same as the pill of its task, also after it slid back.
  const barTask = useRef<{ id: string; kind: string } | null>(null);
  if (orbitalBar.bar) {
    barTask.current = { id: orbitalBar.bar.key.split(":")[0], kind: orbitalBar.bar.widget.kind };
  }
  const barKind = taskId !== null && barTask.current?.id === taskId ? barTask.current.kind : null;
  // Meters do not replace the words of a report, and progress does not replace the result.
  const barTells = barKind !== null && barKind !== "task_progress" && (barKind !== "telemetry" || !orbitalBar.bar);
  const taskFinished = currentTask !== null && FINISHED_TASK_STATUSES.includes(currentTask.status);
  const open = { label: "Otwórz", run: () => openPanel("details") };
  const news: PillItem[] = [];
  if (approval) {
    // Consent itself needs the whole description, so the pill only leads to it.
    news.push({ id: approval.id, tone: "warn", urgent: true, text: `Zgoda ${approval.risk_level}: ${approval.operation_summary}`, actions: [open] });
  }
  news.push(...notices);
  if (errorMessage) {
    news.push({ id: `error:${errorMessage}`, tone: "danger", urgent: true, text: errorMessage, ttl: ERROR_MS, actions: [open] });
  }
  if (noticeMessage && !errorMessage) {
    news.push({ id: `notice:${noticeMessage}`, tone: "ok", text: noticeMessage, ttl: NOTICE_MS });
  }
  if (currentTask && taskFinished && finishedId === taskId && !(barTells && currentTask.status === "completed")) {
    const failed = currentTask.status === "failed";
    news.push({
      id: `done:${currentTask.id}`,
      tone: failed ? "danger" : "ok",
      text: `${failed ? "Nie udało się" : "Gotowe"}: ${!failed && taskSummary && taskSummary.length <= 140 ? taskSummary : currentTask.title}`,
      whole: true,
      ttl: RESULT_MS,
      actions: [open],
    });
  }
  if (currentTask && isActiveTask && !approval && !(barKind === "task_progress" && orbitalBar.bar)) {
    news.push({
      id: `task:${currentTask.id}`,
      tone: currentTask.status === "paused" ? "info" : "busy",
      text: currentTask.title,
      detail: `${currentTask.progress.completed_steps}/${currentTask.progress.total_steps}`,
      actions: [open],
    });
  }
  const pills = useCurrentPills(news);
  const beside = (!panelOpen || panel === "bar") && !dragging;
  const barOpen = beside && !alertCard && orbitalBar.bar !== null;
  const showCaptions = beside && !alertCard && liveCaptionsEnabled && !focus;
  const sideOpen = beside && (Boolean(alertCard) || pills.length > 0 || barOpen || (showCaptions && (captionVisible || (speaking && Boolean(liveCaptionText)))));

  // Keep the native window exactly as large as the sphere plus the open panel.
  useLayoutEffect(() => {
    if (!native) {
      return;
    }
    const el = panelRef.current;
    let cancelled = false;
    if (!panelOpen || !el) {
      if (!sideOpen) {
        setRoomMade(false);
        void setNativeOrbPanel(0, false);
        return;
      }
      // The smallest panel height widens the window beside the sphere without making it taller.
      void getNativeOrbPlacement().then((next) => {
        if (!cancelled) {
          if (next) {
            setPlacement(next);
          }
          void setNativeOrbPanel(1, false).then(() => !cancelled && setRoomMade(true));
        }
      });
      return () => {
        cancelled = true;
      };
    }
    let lastHeight = 0;
    const fit = (focus: boolean) => {
      // Coarse steps avoid resizing the window on every streamed token.
      const height = Math.ceil((el.offsetHeight + 12) / 24) * 24;
      if (cancelled || (height === lastHeight && !focus)) {
        return;
      }
      lastHeight = height;
      void setNativeOrbPanel(height, focus).then(() => {
        if (cancelled) {
          return;
        }
        setRoomMade(true);
        if (focus) {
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
  }, [native, panelOpen, screenKey, sideOpen]);

  // Another monitor, resolution or scale may leave a resting Orb outside the work area.
  useEffect(() => {
    if (!native) {
      return;
    }
    const timer = window.setInterval(() => setScreenKey(screenSignature()), SCREEN_CHECK_MS);
    return () => window.clearInterval(timer);
  }, [native]);

  useEffect(() => {
    if ((panel === "bar" || panel === "details") && takeFocusRef.current) {
      inputRef.current?.focus();
    }
  }, [panel]);

  // Esc or losing focus (click on the desktop / another app) collapses back to the sphere.
    useEffect(() => {
    if (!panelOpen) {
      return;
    }
    if (!holdOpen) {
      window.addEventListener("blur", closePanel);
    }
    return () => window.removeEventListener("blur", closePanel);
  }, [closePanel, holdOpen, panelOpen]);
  useEscapeLayer(panelOpen, ESC.menu, closePanel);

  const handledSignalRef = useRef(0);
  useEffect(() => {
    if (commandBarSignal === handledSignalRef.current) {
      return;
    }
    handledSignalRef.current = commandBarSignal;
    if (panel === "bar" || panel === "details") {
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
      openPanel("details");
    }
  }, [documentKey, openPanel]);

  // A new approval or a task that ended while AETHER was watching it shows up as a micro-pill.
  const seenApprovalRef = useRef(approvalId);
  const runningTaskRef = useRef<string | null>(null);
  useEffect(() => {
    const newApproval = approvalId !== null && approvalId !== seenApprovalRef.current;
    const justFinished = taskFinished && runningTaskRef.current === taskId;
    seenApprovalRef.current = approvalId;
    runningTaskRef.current = isActiveTask ? taskId : null;
    if (justFinished) {
      setFinishedId(taskId);
    }
    if (newApproval || justFinished) {
      takeFocusRef.current = false;
      setPanel((prev) => (prev === "clipboard" ? "details" : prev));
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
      // The window is only as large as the sphere while it moves.
      setDragging(true);
      void dragNativeOrb().finally(() => setDragging(false));
      return;
    }
    drag.moved = true;
    setOffset({ x: drag.originX + dx, y: drag.originY + dy });
  };

  const handlePointerUp = (e: PointerEvent<HTMLButtonElement>) => {
    const drag = dragRef.current;
    dragRef.current = null;
    if (!drag || drag.moved) {
      return;
    }
    click(e.shiftKey);
  };

  const toggleBar = () => {
    if (!panelOpen) {
      openPanel("bar");
    } else if (!holdOpen) {
      closePanel();
    }
  };
  const { click, expand } = useOrbClicks({
    onToggle: toggleBar,
    onExpand: () => {
      closePanel();
      onExpandFullPanel();
    },
    onBoop,
  });

  const runAndClose = (action?: () => void) => () => {
    closePanel();
    action?.();
  };

  const horizontal = placement.opens_left ? "right" : "left";
  const vertical = placement.opens_up ? "bottom" : "top";
  const quickActions: QuickAction[] = [
    { label: "Notatka głosowa", icon: <MicIcon />, run: runAndClose(onVoiceNote), hidden: !onVoiceNote, disabled: voiceDisabled },
    { label: "Tekst z ekranu", icon: <ScanTextIcon />, run: runAndClose(onReadScreenText), hidden: !onReadScreenText, disabled: visionDisabled },
    { label: "Szukaj (Ctrl+K)", icon: <CommandIcon />, run: runAndClose(onOpenPalette), hidden: !onOpenPalette },
    { label: "Wtyczki", icon: <PlugIcon />, run: runAndClose(onOpenPlugins), hidden: !onOpenPlugins },
    { label: "Ustawienia", icon: <GearIcon />, run: runAndClose(onOpenSettings), hidden: !onOpenSettings },
  ];
  const commandBar = (panel === "bar" || panel === "details") && (
    <QuickCommandBar
      draft={draft}
      history={commandHistory}
      actions={quickActions}
      disabled={disabled || submitting}
      waiting={waiting}
      onStop={onStop}
      transport={transport}
      inputRef={inputRef}
      framed={panel === "bar"}
      onCopyAnswer={
        onCopyAnswer &&
        ((value) => {
          // Copied first, while the window still has the focus that Windows asks for.
          void onCopyAnswer(value);
          closePanel();
        })
      }
      onSubmit={(command) => {
        // The answer comes back as a micro-pill or opens the conversation.
        if (panel === "bar") {
          closePanel();
        }
        void onSubmitCommand(command);
      }}
    />
  );

  return (
    <div
      data-testid="floating-glass-orb-container"
      data-orb-state={state}
      data-orb-muted={microphone?.muted ? "true" : undefined}
      data-room={!native || roomMade}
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
        data-orb-light=""
        data-dimmed={dimmed}
      >
        <span
          className={`absolute transition-transform ${dropActive ? "scale-110" : ""}`}
          style={{ width: SPHERE_PX, height: SPHERE_PX }}
        >
          <OrbGeometry look={look} offline={offline} eyes={eyesEnabled ? { hovered, feeling } : null} />
        </span>
        {rings?.(SPHERE_PX)}
        <button
          type="button"
          data-testid="floating-glass-orb"
          aria-label={`Floating Orb AETHER — ${label}`}
          aria-expanded={panelOpen}
          onClick={(e) => {
            // Only the keyboard: pointer presses are handled above to tell a click from a drag.
            if (e.detail === 0 && e.nativeEvent.isTrusted) {
              toggleBar();
            }
          }}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerEnter={() => setHovered(true)}
          onPointerLeave={() => setHovered(false)}
          onDoubleClick={(e) => !e.shiftKey && expand()}
          onContextMenu={(e) => {
            e.preventDefault();
            openPanel("menu");
          }}
          className="pointer-events-auto relative h-24 w-24 cursor-pointer touch-none rounded-full [--press:1]"
        >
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
            className="absolute top-[61px] right-[44px] h-2 w-2 rounded-full border border-canvas bg-fg"
          />
        )}
        {(microphone?.muted || microphoneNotice) && (
          <span className="absolute top-3 left-1/2 flex -translate-x-1/2 flex-col items-center">
            {microphoneNotice ? (
              <span role="status" data-testid="orb-mic-notice" className="rounded-full border border-edge bg-solid px-2 py-0.5 text-[10px] whitespace-nowrap text-fg">
                {microphoneNotice}
              </span>
            ) : (
              <MicMutedMark />
            )}
          </span>
        )}
        {microphone && onToggleMicrophone && (
          <MicrophoneButton
            microphone={microphone}
            shortcut={microphoneShortcut}
            onToggle={onToggleMicrophone}
            className={`${ORB_BUTTON} right-[26px]`}
          />
        )}
        {onQuickContext && (
          <button
            type="button"
            data-testid="orb-quick-context-btn"
            aria-label="Szybkie akcje schowka"
            title="Szybkie akcje schowka: przetłumacz, popraw, skróć, wyjaśnij albo zapisz"
            onClick={onQuickContext}
            className={`${ORB_BUTTON} left-[26px] text-muted hover:text-fg`}
          >
            <ClipboardIcon />
          </button>
        )}
      </div>

      {sideOpen && (
        <div
          data-testid="floating-orb-side"
          className="pointer-events-none absolute top-0 flex h-[180px] w-[246px] flex-col justify-center gap-1.5 overflow-x-clip pr-1"
          style={{
            [horizontal]: SIDE_OFFSET_PX,
            alignItems: placement.opens_left ? "flex-end" : "flex-start",
            ...(placement.opens_up ? { top: "auto", bottom: 0 } : {}),
          }}
        >
          {alertCard}
          {barOpen && (
            <Suspense fallback={null}>
              <OrbitalContextBars
                key={orbitalBar.bar!.key}
                widget={orbitalBar.bar!.widget}
                side={placement.opens_left ? "left" : "right"}
                closing={orbitalBar.closing}
                finished={orbitalBar.finished}
                transport={transport}
                timers={timers}
                onPauseTimer={onPauseTimer}
                onCancelTimer={onCancelTimer}
                onTask={onOrbitalTask}
                onHold={(held) => {
                  orbitalBar.hold(held);
                  if (held) onActivity?.();
                }}
                onUse={() => {
                  orbitalBar.use();
                  onActivity?.();
                }}
              />
            </Suspense>
          )}
          {!alertCard && pills.length > 0 && (
            <MicroPill
              items={pills}
              side={placement.opens_left ? "left" : "right"}
              onMore={() => openPanel("queue")}
            />
          )}
          {showCaptions && (
            <OrbLiveCaption
              speaking={speaking}
              text={liveCaptionText}
              enabled={liveCaptionsEnabled}
              side={placement.opens_left ? "left" : "right"}
              onVisibleChange={setCaptionVisible}
            />
          )}
        </div>
      )}

      {panelOpen && (
        <div
          ref={panelRef}
          data-testid="floating-orb-popover"
          className={`absolute w-[346px] text-xs text-fg ${
            panel === "bar"
              ? ""
              : "aether-orb-panel aether-tile-enter flex flex-col overflow-hidden rounded-2xl border border-edge bg-solid p-3"
          }`}
          style={
            {
              [horizontal]: 42,
              [vertical]: 148,
              maxHeight: panel === "bar" ? undefined : maxPanel,
              // The two rows of the bar take 108 px.
              "--slash-list": `${Math.min(208, maxPanel - 108)}px`,
            } as CSSProperties
          }
        >
          {panel === "bar" ? (
            commandBar
          ) : (
            <>
              <div className="min-h-0 flex-1 space-y-2.5 overflow-y-auto pr-0.5">
                {alertCard}
                {commandBar}

                {panel === "help" && helpPanel}

                {panel === "pick" && pickPanel}

                {panel === "scratchpad" && scratchpadPanel}

                {panel === "ask-docs" && (
                  <div data-testid="orb-ask-docs-panel" className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-medium">Pytanie do plików (/ask-docs)</p>
                      {onAttachFile && (
                        <button
                          type="button"
                          onClick={runAndClose(onAttachFile)}
                          className="shrink-0 rounded-md border border-edge bg-tint/6 px-2 py-1 text-[11px] lit-tint/10"
                        >
                          Wybierz plik
                        </button>
                      )}
                    </div>
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const q = askDocsQuery.trim();
                        if (!q) return;
                        setAskDocsQuery("");
                        onActivity?.();
                        if (onAskDocs) {
                          onAskDocs(q);
                        } else {
                          void onSubmitCommand(`/ask-docs ${q}`);
                        }
                        openPanel("details", false);
                      }}
                      className="flex gap-1.5"
                    >
                      <input
                        type="text"
                        autoFocus
                        data-testid="orb-ask-docs-input"
                        aria-label="Pytanie do Twoich plików"
                        placeholder="O co zapytać Twoje pliki?"
                        value={askDocsQuery}
                        onChange={(e) => {
                          setAskDocsQuery(e.target.value);
                          onActivity?.();
                        }}
                        className="min-w-0 flex-1 rounded-lg border border-edge bg-canvas px-2.5 py-1.5 text-xs placeholder:text-muted focus:outline-none"
                      />
                      <button
                        type="submit"
                        disabled={!askDocsQuery.trim()}
                        className="shrink-0 rounded-lg bg-accent px-2.5 py-1.5 text-[11px] font-medium text-on-accent disabled:opacity-40"
                      >
                        Zapytaj
                      </button>
                    </form>
                  </div>
                )}

                {panel === "menu" && (
                  <div role="menu" aria-label="Menu Orba" data-testid="floating-orb-menu" className="space-y-2.5">
                    <div className="flex flex-wrap items-center gap-1 border-b border-edge pb-2">
                      <button
                        type="button"
                        role="menuitem"
                        disabled={voiceDisabled || !onToggleListening}
                        onClick={runAndClose(onToggleListening)}
                        className="rounded-md border border-edge bg-tint/6 px-2 py-1 text-[11px] lit-tint/10 disabled:opacity-40"
                      >
                        {listening ? "Zatrzymaj nasłuch" : "Nasłuch"}
                      </button>
                      {onToggleStandby && standby !== null && (
                        <button
                          type="button"
                          role="menuitemcheckbox"
                          aria-checked={standby}
                          disabled={voiceDisabled}
                          onClick={runAndClose(onToggleStandby)}
                          className="rounded-md border border-edge bg-tint/6 px-2 py-1 text-[11px] lit-tint/10 disabled:opacity-40"
                        >
                          Hej AETHER{" "}
                          <span className={standby ? "text-ok-text" : "opacity-60"}>{standby ? "wł." : "wył."}</span>
                        </button>
                      )}
                      {onToggleAutoSpeak && (
                        <button
                          type="button"
                          role="menuitemcheckbox"
                          aria-checked={autoSpeak}
                          onClick={runAndClose(onToggleAutoSpeak)}
                          className="rounded-md border border-edge bg-tint/6 px-2 py-1 text-[11px] lit-tint/10"
                        >
                          TTS <span className={autoSpeak ? "text-ok-text" : "opacity-60"}>{autoSpeak ? "wł." : "wył."}</span>
                        </button>
                      )}
                      <button
                        type="button"
                        role="menuitem"
                        onClick={runAndClose(onTriggerKillSwitch)}
                        className="ml-auto rounded-md bg-danger/15 px-2 py-1 text-[11px] font-medium text-danger-text lit-danger/12"
                      >
                        Kill-Switch
                      </button>
                    </div>

                    <section aria-label="Ekran i pliki" className="space-y-1">
                      <p className="px-0.5 text-[10px] font-medium text-muted">Ekran i pliki</p>
                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-ask-docs"
                          onClick={() => openPanel("ask-docs")}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Pytanie do plików</span>
                          <span className="text-[10px] text-muted">/ask-docs</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-ocr"
                          disabled={visionDisabled || !onReadScreenText}
                          onClick={runAndClose(onReadScreenText)}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Offline OCR</span>
                          <span className="text-[10px] text-muted">/ocr</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-pick"
                          disabled={visionDisabled}
                          onClick={runAndClose(onPickScreen ?? (() => void onSubmitCommand("/pick")))}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Color Picker i Linijka</span>
                          <span className="text-[10px] text-muted">/pick</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          disabled={visionDisabled || !onDescribeScreen}
                          onClick={runAndClose(onDescribeScreen)}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Opisz ekran</span>
                          <span className="text-[10px] text-warn-text/80">zgoda R2</span>
                        </button>
                      </div>
                    </section>

                    <section aria-label="System i zasoby" className="space-y-1">
                      <p className="px-0.5 text-[10px] font-medium text-muted">System i zasoby</p>
                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-hud"
                          onClick={runAndClose(onOpenHud ?? (() => void onSubmitCommand("/hud")))}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">HUD zasobów</span>
                          <span className="text-[10px] text-muted">/hud</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-briefing"
                          onClick={runAndClose(onOpenBriefing ?? (() => void onSubmitCommand("/briefing")))}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Raport systemu</span>
                          <span className="text-[10px] text-muted">/briefing</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-audit"
                          onClick={runAndClose(onOpenAudit ?? (() => void onSubmitCommand("/audit")))}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Dziennik i Cofnij</span>
                          <span className="text-[10px] text-muted">/audit</span>
                        </button>
                        {onVoiceNote && (
                          <button
                            type="button"
                            role="menuitem"
                            disabled={voiceDisabled}
                            onClick={runAndClose(onVoiceNote)}
                            className={MENU_TILE_CLASS}
                          >
                            <span className="truncate font-medium">Notatka głosowa</span>
                            <span className="text-[10px] text-muted">do 60 s</span>
                          </button>
                        )}
                      </div>
                    </section>

                    <section aria-label="Produktywność" className="space-y-1">
                      <p className="px-0.5 text-[10px] font-medium text-muted">Produktywność</p>
                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-timer"
                          onClick={() => (timersPanel ? openPanel("timers") : (draft?.set("/timer "), openPanel("bar")))}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">
                            Timer / Pomodoro{timerCount > 0 ? ` (${timerCount})` : ""}
                          </span>
                          <span className="text-[10px] text-muted">/timer</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-note"
                          onClick={runAndClose(onOpenVault ?? (() => void onSubmitCommand("/note")))}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Notatki FTS5</span>
                          <span className="text-[10px] text-muted">/note</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-clip"
                          disabled={!clipboardPanel && !clipboardHistoryPanel}
                          onClick={() => openPanel("clipboard")}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Schowek</span>
                          <span className="text-[10px] text-muted">/clip</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-decide"
                          onClick={() => {
                            draft?.set("/decide ");
                            openPanel("bar");
                          }}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Decyzja</span>
                          <span className="text-[10px] text-muted">/decide</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-rubberduck"
                          onClick={() => {
                            draft?.set("/rubberduck ");
                            openPanel("bar");
                          }}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Rubberduck</span>
                          <span className="text-[10px] text-muted">/rubberduck</span>
                        </button>
                        {onOpenTrainer && (
                          <button
                            type="button"
                            role="menuitem"
                            data-testid="orb-menu-trainer"
                            onClick={runAndClose(onOpenTrainer)}
                            className={MENU_TILE_CLASS}
                          >
                            <span className="truncate font-medium">Trener kostki</span>
                            <span className="text-[10px] text-muted">CFOP 3x3x3</span>
                          </button>
                        )}
                        {onOpenSentinel && (
                          <button
                            type="button"
                            role="menuitem"
                            data-testid="orb-menu-sentinel"
                            onClick={runAndClose(onOpenSentinel)}
                            className={MENU_TILE_CLASS}
                          >
                            <span className="truncate font-medium">Strażnik Korytarza</span>
                            <span className="text-[10px] text-muted">Kamera w telefonie</span>
                          </button>
                        )}
                        {onOpenPageWatcher && (
                          <button
                            type="button"
                            role="menuitem"
                            data-testid="orb-menu-page-watcher"
                            onClick={runAndClose(onOpenPageWatcher)}
                            className={MENU_TILE_CLASS}
                          >
                            <span className="truncate font-medium">Strażnik Stron</span>
                            <span className="text-[10px] text-muted">Dostępność i ceny</span>
                          </button>
                        )}
                        {notificationsPanel && (
                          <button
                            type="button"
                            role="menuitem"
                            onClick={() => openPanel("notifications")}
                            className={MENU_TILE_CLASS}
                          >
                            <span className="truncate font-medium">
                              Powiadomienia{unreadCount > 0 ? ` (${unreadCount})` : ""}
                            </span>
                            <span className="text-[10px] text-muted">dzwonek</span>
                          </button>
                        )}
                      </div>
                    </section>

                    <section aria-label="Automatyzacja i konfiguracja" className="space-y-1">
                      <p className="px-0.5 text-[10px] font-medium text-muted">Automatyzacja i konfiguracja</p>
                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-scenes"
                          onClick={runAndClose(onOpenAutomation ?? onOpenSettings)}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Sceny Operacyjne</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-watchers"
                          onClick={runAndClose(onOpenAutomation ?? onOpenSettings)}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Strażniki</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-store"
                          onClick={runAndClose(onOpenPlugins)}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Sklep .aext</span>
                        </button>
                        <button
                          type="button"
                          role="menuitem"
                          data-testid="orb-menu-settings"
                          onClick={runAndClose(onOpenSettings)}
                          className={MENU_TILE_CLASS}
                        >
                          <span className="truncate font-medium">Ustawienia</span>
                        </button>
                      </div>
                    </section>

                    <div className="border-t border-edge pt-1.5">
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
                      {ENABLE_AETHER_SPACE && onOpenAetherSpace && (
                        <button
                          type="button"
                          role="menuitem"
                          onClick={runAndClose(onOpenAetherSpace)}
                          className={MENU_ITEM_CLASS}
                        >
                          Otwórz AetherSpace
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
                          <span className={widgetEnabled ? "text-ok-text" : "opacity-60"}>
                            {widgetEnabled ? "wł." : "wył."}
                          </span>
                        </button>
                      )}
                      {onNewConversation && (
                        <button
                          type="button"
                          role="menuitem"
                          onClick={runAndClose(onNewConversation)}
                          className={MENU_ITEM_CLASS}
                        >
                          Nowa rozmowa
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
                  </div>
                )}

                {(panel === "queue" || (panel === "details" && notices.length > 0)) && (
                  <PillList items={panel === "queue" ? pills : notices} />
                )}

                {panel === "context" && contextPanel?.(closePanel)}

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
                    <p className="text-muted">Schowek jest pusty.</p>
                  ))}

                {panel === "details" && (
                  <>
                    <div className="flex items-center justify-between gap-2 px-1 text-[11px]">
                      <span className={`min-w-0 flex-1 truncate ${palette.text}`}>{label}</span>
                      <div className="flex shrink-0 items-center gap-2">
                        <button
                          type="button"
                          data-testid="floating-open-full-btn"
                          onClick={runAndClose(onExpandFullPanel)}
                          className="whitespace-nowrap text-muted transition hover:text-fg"
                        >
                          Otwórz
                        </button>
                        <button
                          type="button"
                          data-testid="floating-kill-switch-btn"
                          onClick={onTriggerKillSwitch}
                          title="Globalny Kill-Switch (Ctrl+Alt+F9)"
                          className="whitespace-nowrap text-danger-text/80 transition hover:text-danger-text"
                        >
                          Kill-Switch
                        </button>
                      </div>
                    </div>

                    {noticeMessage && !errorMessage && (
                      <p role="status" className="px-1 text-[11px] break-words text-ok-text [overflow-wrap:anywhere]">
                        {noticeMessage}
                      </p>
                    )}
                    {errorMessage && (
                      <p
                        role="alert"
                        className="rounded-lg bg-danger/12 px-2.5 py-1.5 text-[11px] break-words text-danger-text [overflow-wrap:anywhere]"
                      >
                        {errorMessage}
                      </p>
                    )}

                    {documentPanel}

                    {replyText && (
                      <div className="rounded-lg bg-tint/5 px-2.5 py-2">
                        <p
                          data-testid="floating-orb-reply"
                          className="max-h-40 overflow-y-auto leading-relaxed break-words whitespace-pre-wrap select-text"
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
                            className="mt-1 text-muted transition hover:text-fg"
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
                        className="space-y-2 rounded-lg bg-tint/5 p-2.5"
                      >
                        {approval && onApprove && onDeny ? (
                          <OrbConsentCard
                            approval={approval}
                            completedSteps={currentTask.progress.completed_steps}
                            totalSteps={currentTask.progress.total_steps}
                            detailsOpen={consentDetailsOpen}
                            onToggleDetails={() => setConsentDetailsOpen((prev) => !prev)}
                          />
                        ) : (
                          <>
                            <div className="flex items-center justify-between gap-2">
                              <p className="min-w-0 flex-1 truncate font-medium">{currentTask.title}</p>
                              <span className="shrink-0 text-[11px] text-muted tabular-nums">
                                {currentTask.progress.completed_steps}/{currentTask.progress.total_steps}
                              </span>
                            </div>
                            {currentTask.current_step && currentTask.current_step.title !== currentTask.title && (
                              <p className="text-[11px] break-words text-fg/70">
                                {currentTask.current_step.title}
                              </p>
                            )}
                          </>
                        )}
                        {taskSummary && (
                          <p className="max-h-32 overflow-y-auto break-words whitespace-pre-wrap select-text">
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
                            className="block text-muted transition hover:text-fg"
                          >
                            <SpeakerIcon />
                          </button>
                        )}
                        {taskContent && (
                          <p
                            data-testid="floating-orb-task-content"
                            className="max-h-40 overflow-y-auto break-words whitespace-pre-wrap select-text"
                          >
                            {taskContent}
                          </p>
                        )}
                        {currentTask.error && (
                          <p className="break-words text-danger-text [overflow-wrap:anywhere]">{currentTask.error}</p>
                        )}

                        {isActiveTask && !approval && onCancelTask && (
                          <button
                            type="button"
                            onClick={() => onCancelTask(currentTask.id)}
                            className="text-[11px] text-danger-text/80 hover:text-danger-text"
                          >
                            Zatrzymaj zadanie
                          </button>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>

              {panel === "details" && approval && onApprove && onDeny && (
                <div
                  data-testid="orb-consent-footer"
                  className="mt-2 shrink-0 space-y-1.5 border-t border-edge bg-solid pt-2"
                >
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      data-testid="orb-approve-btn"
                      disabled={decidingApproval}
                      onClick={() => onApprove(approval.id)}
                      className="flex-1 rounded-md bg-accent px-2.5 py-1.5 text-[11px] font-medium text-on-accent transition hover:opacity-90 disabled:opacity-40"
                    >
                      Zatwierdź
                    </button>
                    <button
                      type="button"
                      data-testid="orb-deny-btn"
                      disabled={decidingApproval}
                      onClick={() => onDeny(approval.id)}
                      className="flex-1 rounded-md bg-danger/20 px-2.5 py-1.5 text-[11px] font-medium text-danger-text lit-danger/12 disabled:opacity-40"
                    >
                      Odrzuć
                    </button>
                  </div>
                  {approval.risk_level === "R2" && onTrustR2Tool && (
                    <button
                      type="button"
                      data-testid="orb-trust-r2-btn"
                      disabled={decidingApproval}
                      onClick={() => {
                        onTrustR2Tool(approval.tool_name);
                        onApprove(approval.id);
                      }}
                      className="w-full rounded-md border border-edge bg-tint/4 px-2 py-1 text-[10px] text-muted transition hover:text-fg disabled:opacity-40"
                    >
                      Zatwierdź i zaufaj R2 przez 15 min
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
