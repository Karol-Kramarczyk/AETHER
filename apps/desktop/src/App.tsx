import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { ArContext } from "./aetherspace/registry";
import type { ArStore } from "./aetherspace/store";
import type { QuickAction } from "./components/ActionRow";
import { AppHeader } from "./components/AppHeader";
import { AssistantResponseCard } from "./components/AssistantResponseCard";
import { ClipboardQuickActionsBar } from "./components/ClipboardQuickActionsBar";
import { CommandInput } from "./components/CommandInput";
import type { PaletteView } from "./components/CommandPalette";
import type { InstalledSummary } from "./components/extensions/ExtensionsView";
import type { OrbPanel } from "./components/FloatingGlassOrb";
import type { OrbitalRequest } from "./components/orbital/useOrbitalBar";
import type { QuickContextAction, QuickContextView } from "./components/QuickContextBubble";
import { FileDropZone } from "./components/FileDropZone";
import type { HistorySection } from "./components/HistoryView";
import { ClipboardIcon, CommandIcon, GearIcon, MicIcon, PlugIcon, ScanTextIcon, SpeakerIcon, StopIcon } from "./components/icons";
import { NavRail, type RailStatus } from "./components/NavRail";
import { OrbDock } from "./components/OrbDock";
import { PillStack, type PillItem } from "./components/MicroPill";
import { NotificationBell } from "./components/NotificationBell";
import { NotificationsPanel } from "./components/NotificationsPanel";
import { OrbHudStage } from "./components/OrbHudStage";
import { OrbRings } from "./components/OrbRings";
import { isFocusTime, useOrbVisual, type OrbConditions } from "./components/orbVisual";
import { NowPlayingPill, OrbWidgetPanel, PlayingPill } from "./components/OrbWidget";
import { noticePills, RemindersPanel } from "./components/RemindersPanel";
import { SessionRecoveryCard } from "./components/SessionRecoveryCard";
import type { SettingsTabId } from "./components/settings/SettingsSidebar";
import { SmartChips } from "./components/SmartChips";
import { UndoPill } from "./components/UndoPill";
import { VoiceSessionBar } from "./components/VoiceSessionBar";
import { ApiClientError, httpTransport, type AetherTransport } from "./services/apiClient";
import { ENABLE_AETHER_SPACE } from "./config/features";
import {
  DOCUMENT_EXTENSIONS,
  documentFileError,
  readFileAsBase64,
  standardFolderLabel,
  type DropIntent,
  type FolderDropAction,
} from "./services/documentFile";
import type { DemoView } from "./demo/director";
import { demoRequest, parseDemoTrigger, type DemoRequest } from "./services/demoTrigger";
import { createDraft } from "./services/draft";
import {
  findByName,
  parseSlash,
  PERSONA_OPTIONS,
  VOICE_EFFECTS,
  type OrbFeeling,
  type SlashAction,
} from "./services/slashCommands";
import {
  hideNativeToTray,
  isTauriRuntime,
  onNativeEvent,
  resetNativeOrbPosition,
  setNativeLanguage,
  setNativeActionShortcuts,
  setNativeCommandBarShortcut,
  setNativeOrbPanel,
  setNativeOrbWindowMode,
  yieldFocusForVision,
} from "./services/tauriBridge";
import { setLanguage, t } from "./services/i18n";
import { ESC, useEscapeLayer } from "./services/useEscapeLayer";
import { useElapsed, useMedia } from "./services/useDisplay";
import { DEFAULT_MIC_KEYS, pressed } from "./services/shortcuts";
import { useMicrophone } from "./services/useMicrophone";
import { useReminders } from "./services/useReminders";
import type {
  AetherSpaceSettings,
  AetherSpaceStatus,
  AIStatusResponse,
  AIUsageResponse,
  AppView,
  ChatModeId,
  ClipboardActionType,
  CommandRouteResponse,
  ConversationMessage,
  ConversationResponse,
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  DiagnosticsResponse,
  DndStatus,
  DocumentAction,
  ExtractedDocument,
  GeminiAIConfigUpdatePayload,
  GeminiAITestResult,
  HandSteeringSettingsUpdate,
  HandSteeringStatus,
  MemoryCategory,
  MemoryListResponse,
  OrbSkin,
  OrbState,
  PermissionsStatusResponse,
  PersonaMode,
  PlaybookListResponse,
  PluginCandidateListResponse,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  PluginRecord,
  RegisteredToolInfo,
  ReminderItem,
  PageWatcherAlert,
  SentinelDetection,
  ScreenPickImage,
  ScreenRegion,
  SecurityEventRecord,
  SessionRecoveryResponse,
  StatusResponse,
  TaskRecord,
  TaskStatus,
  VisionAnalysisResponse,
  VisionMode,
  VisionStatusResponse,
  VoiceSettingsUpdatePayload,
  VoiceStatusResponse,
  XPStats,
  XPSource,
  XttsStatus,
} from "./types/system";

interface BrowserSpeechRecognitionResult {
  isFinal: boolean;
  0?: { transcript?: string };
}

interface BrowserSpeechRecognitionEvent {
  resultIndex: number;
  results: ArrayLike<BrowserSpeechRecognitionResult>;
}

interface BrowserSpeechRecognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: BrowserSpeechRecognitionEvent) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type BrowserSpeechRecognitionCtor = new () => BrowserSpeechRecognition;

function getBrowserSpeechRecognitionCtor(): BrowserSpeechRecognitionCtor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const win = window as unknown as {
    SpeechRecognition?: BrowserSpeechRecognitionCtor;
    webkitSpeechRecognition?: BrowserSpeechRecognitionCtor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

let activeUtterance: SpeechSynthesisUtterance | null = null;

function cancelBrowserSpeech(): void {
  activeUtterance = null;
  if (typeof window !== "undefined" && "speechSynthesis" in window && window.speechSynthesis) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore browser speech synthesis cancellation failures in headless environments.
    }
  }
}

function speakWithBrowserTts(
  text: string,
  speechRate: number,
  volume: number,
  voiceId?: string,
  onSpeakingChange?: (speaking: boolean) => void
): void {
  if (
    typeof window === "undefined" ||
    !("speechSynthesis" in window) ||
    !window.speechSynthesis ||
    typeof SpeechSynthesisUtterance === "undefined"
  ) {
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = speechRate;
    utterance.volume = volume;
    utterance.lang = voiceId?.toLowerCase().startsWith("en") ? "en-US" : "pl-PL";
    activeUtterance = utterance;
    utterance.onstart = () => {
      if (activeUtterance === utterance) {
        onSpeakingChange?.(true);
      }
    };
    utterance.onend = utterance.onerror = () => {
      // A cancelled utterance reports its end after a newer one has already started.
      if (activeUtterance === utterance) {
        activeUtterance = null;
        onSpeakingChange?.(false);
      }
    };
    window.speechSynthesis.speak(utterance);
  } catch {
    // Ignore browser speech synthesis failures when audio output is unavailable.
  }
}

interface DocumentSession {
  /** Changes with every loaded file; stale responses are dropped by comparing it. */
  key: string;
  filename: string;
  document: ExtractedDocument | null;
  intent?: DropIntent | null;
  busy: "reading" | "asking" | null;
  answer: string | null;
  error: string | null;
}

const MAX_SPOKEN_CHARS = 4000;
const VOICE_POLL_MS = 800;
const VOICE_ACTIVE_POLL_MS = 350;
/** Strict 10-minute inactivity threshold for Orb Z4 sleep state. */
export const ORB_SLEEP_IDLE_MS = 600_000;

function extractDecideVerdictText(text: string): string {
  const matches = [...text.matchAll(/^\s*(?:\*{0,2})(werdykt|verdict)\s*:\s*(.+)$/gim)];
  if (matches.length > 0) {
    const last = matches[matches.length - 1];
    const body = (last[2] ?? "").trim().replace(/^[*_]+|[*_]+$/g, "");
    if (body) {
      return `${last[1][0].toUpperCase()}${last[1].slice(1).toLowerCase()}: ${body}`;
    }
  }
  const lines = text.split("\n").map((line) => line.trim()).filter(Boolean);
  return lines[lines.length - 1] ?? text;
}

// Heavy and secondary views/panels are loaded lazily so AETHER Basic starts with a minimal JS chunk.
const AetherSpace = lazy(() => import("./aetherspace/LazyAetherSpace"));
const SettingsView = lazy(async () => ({ default: (await import("./components/SettingsView")).SettingsView }));
const ExtensionsView = lazy(async () => ({
  default: (await import("./components/extensions/ExtensionsView")).ExtensionsView,
}));
const SentinelWatch = lazy(async () => ({ default: (await import("./components/extensions/SentinelAlert")).SentinelWatch }));
const SentinelAlertCard = lazy(async () => ({
  default: (await import("./components/extensions/SentinelAlert")).SentinelAlertCard,
}));
const PageWatcherWatch = lazy(async () => ({
  default: (await import("./components/extensions/PageWatcherAlert")).PageWatcherWatch,
}));
const PageWatcherAlertCard = lazy(async () => ({
  default: (await import("./components/extensions/PageWatcherAlert")).PageWatcherAlertCard,
}));
const HelpSheet = lazy(() => import("./components/HelpSheet"));
const FloatingGlassOrb = lazy(async () => ({
  default: (await import("./components/FloatingGlassOrb")).FloatingGlassOrb,
}));
const CommandPalette = lazy(async () => ({
  default: (await import("./components/CommandPalette")).CommandPalette,
}));
const PluginFactoryCard = lazy(async () => ({
  default: (await import("./components/PluginFactoryCard")).PluginFactoryCard,
}));
const ActivityView = lazy(async () => ({
  default: (await import("./components/ActivityView")).ActivityView,
}));
const HistoryView = lazy(async () => ({
  default: (await import("./components/HistoryView")).HistoryView,
}));
const ConversationHistory = lazy(async () => ({
  default: (await import("./components/ConversationHistory")).ConversationHistory,
}));
const KnowledgeCard = lazy(async () => ({
  default: (await import("./components/settings/KnowledgeCard")).KnowledgeCard,
}));
const DocumentPanel = lazy(async () => ({
  default: (await import("./components/DocumentPanel")).DocumentPanel,
}));
const RegionPanel = lazy(async () => ({
  default: (await import("./components/RegionPanel")).RegionPanel,
}));
const VoiceNotePanel = lazy(async () => ({
  default: (await import("./components/VoiceNotePanel")).VoiceNotePanel,
}));
const VisionObservationCard = lazy(async () => ({
  default: (await import("./components/VisionObservationCard")).VisionObservationCard,
}));
const ClipboardHistoryList = lazy(async () => ({
  default: (await import("./components/ClipboardHistoryList")).ClipboardHistoryList,
}));
const TaskTile = lazy(async () => ({
  default: (await import("./components/TaskTile")).TaskTile,
}));
const ColorPickerPanel = lazy(async () => ({
  default: (await import("./components/ColorPickerPanel")).ColorPickerPanel,
}));
const ScratchpadPanel = lazy(async () => ({
  default: (await import("./components/ScratchpadPanel")).ScratchpadPanel,
}));
const AmbientAudioPopover = lazy(async () => ({
  default: (await import("./components/AmbientAudioPopover")).AmbientAudioPopover,
}));
const QuickContextBubble = lazy(async () => ({
  default: (await import("./components/QuickContextBubble")).QuickContextBubble,
}));
const HudView = lazy(async () => ({ default: (await import("./components/operations/HudView")).HudView }));
const AuditView = lazy(async () => ({ default: (await import("./components/operations/AuditView")).AuditView }));
const VaultView = lazy(async () => ({ default: (await import("./components/operations/VaultView")).VaultView }));
const DemoStage = lazy(() => import("./demo/DemoStage"));
const STEERING_POLL_MS = 500;
const NO_REMINDERS: ReminderItem[] = [];
const NO_NOTICES: PillItem[] = [];

function greeting(): string {
  const hour = new Date().getHours();
  return hour >= 18 || hour < 5 ? "Dobry wieczór" : "Dzień dobry";
}

interface AppProps {
  transport?: AetherTransport;
  pollIntervalMs?: number;
}

const ACTIVE_TASK_STATUSES = new Set<TaskStatus>([
  "pending",
  "planning",
  "running",
  "waiting_for_approval",
]);

const VISION_FOCUS_ERROR =
  "Nie udało się przywrócić okna sprzed kliknięcia Orba, więc blokada R4 nie mogłaby go sprawdzić. Kliknij okno, które chcesz opisać, i spróbuj ponownie.";

/** The tray reports a failed request as "HTTP 400: {json}". */
function shellErrorText(raw: string, fallback: string): string {
  try {
    const detail = (JSON.parse(raw.slice(raw.indexOf("{"))) as { detail?: unknown }).detail;
    if (typeof detail === "string") {
      return detail;
    }
  } catch {
    // Not a backend answer: fall through to the general message.
  }
  return fallback;
}

function actionShortcuts(settings: Partial<DesktopSettings>) {
  return {
    mic: settings.mic_shortcut ?? DEFAULT_MIC_KEYS,
    scene: settings.scene_shortcut ?? "disabled",
    context: settings.context_shortcut ?? "disabled",
  };
}

function isTaskActive(task: TaskRecord | null): boolean {
  return task !== null && ACTIVE_TASK_STATUSES.has(task.status);
}

function mapTaskToOrbState(task: TaskRecord | null, backendOnline: boolean): OrbState {
  if (!backendOnline) {
    return "error";
  }
  if (!task) {
    return "idle";
  }
  if (task.status === "pending" || task.status === "planning") {
    return "planning";
  }
  if (task.status === "running") {
    return "executing";
  }
  if (task.status === "waiting_for_approval") {
    return "awaiting_approval";
  }
  if (task.status === "paused") {
    return "paused";
  }
  if (task.status === "completed") {
    return "completed";
  }
  if (task.status === "failed") {
    return "error";
  }
  return "idle";
}

function getOrbLabel(
  orbState: OrbState,
  backendOnline: boolean,
  task: TaskRecord | null,
  streamingAI: boolean,
  voiceStatus: VoiceStatusResponse | null
): string {
  if (!backendOnline) {
    return "Brak połączenia z backendem";
  }
  if (streamingAI) {
    return "Gemini API generuje odpowiedź...";
  }
  if (orbState === "speaking") {
    return "Mówię...";
  }
  if (orbState === "listening" && voiceStatus?.session_active) {
    if (voiceStatus.state === "processing") {
      return "Przetwarzanie mowy...";
    }
    return voiceStatus.conversation_mode ? "Nasłuchuję · Tryb rozmowy" : "Nasłuchuję...";
  }
  switch (orbState) {
    case "thinking":
      return "Łączenie z backendem...";
    case "planning":
      return "Planowanie zadania...";
    case "executing":
      return task?.current_step ? task.current_step.title : "Wykonywanie zadania...";
    case "awaiting_approval":
      return "Oczekiwanie na zgodę";
    case "paused":
      return "Zadanie wstrzymane";
    case "completed":
      return "Zadanie ukończone";
    case "error":
      return task?.status === "failed" ? "Zadanie przerwane / nieobsługiwane" : "Błąd systemu";
    default:
      return "Gotowy";
  }
}

/** Below this width the Orb waits behind a button, so the workspace never gets a horizontal scrollbar. */
const NARROW = "(max-width: 899px)";
const XTTS_CHECK_MS = 15_000;
const XTTS_LOADING_CHECK_MS = 2000;
const PROMPT_HISTORY = 50;
/** A longer answer to a command from the Orb opens the conversation instead of a pill. */
const SHORT_REPLY_CHARS = 140;
const REPLY_PILL_MS = 12_000;
const COPIED_PILL_MS = 3000;
const FEELING_MS = 6000;
const BOOP_MS = 700;

const isShortReply = (text: string) => text.trim().length <= SHORT_REPLY_CHARS && !text.includes("```");

export default function App({ transport = httpTransport, pollIntervalMs = 250 }: AppProps) {
  const [view, setView] = useState<AppView>("assistant");
  const viewRef = useRef(view);
  viewRef.current = view;
  const [settingsTab, setSettingsTab] = useState<SettingsTabId>("general");
  const [aiUsage, setAIUsage] = useState<AIUsageResponse | null>(null);
  // The backend may already be reading a reply that is still streaming.
  const [spokenStream, setSpokenStream] = useState<boolean>(false);
  const [browserSpeaking, setBrowserSpeaking] = useState<boolean>(false);
  const [browserSpokenText, setBrowserSpokenText] = useState<string | null>(null);
  const [documentSession, setDocumentSession] = useState<DocumentSession | null>(null);
  const [dropActive, setDropActive] = useState<boolean>(false);
  const documentInputRef = useRef<HTMLInputElement | null>(null);
  const documentSeqRef = useRef<number>(0);
  const [backendOnline, setBackendOnline] = useState<boolean>(false);
  const narrow = useMedia(NARROW);
  const [orbDrawerOpen, setOrbDrawerOpen] = useState(false);
  const [xtts, setXtts] = useState<XttsStatus | null>(null);
  const [orbState, setOrbState] = useState<OrbState>("thinking");
  const [connectionError, setConnectionError] = useState<string | null>(null);

  const [currentTask, setCurrentTask] = useState<TaskRecord | null>(null);
  const [assistantPanelMode, setAssistantPanelMode] = useState<"task" | "chat">("task");
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [pausing, setPausing] = useState<boolean>(false);
  const [resuming, setResuming] = useState<boolean>(false);
  const [cancelling, setCancelling] = useState<boolean>(false);
  const [decidingApproval, setDecidingApproval] = useState<boolean>(false);
  const [commandError, setCommandError] = useState<string | null>(null);
  const [commandHistory, setCommandHistory] = useState<string[]>([]);

  const [aiStatus, setAIStatus] = useState<AIStatusResponse | null>(null);
  const [permissionsStatus, setPermissionsStatus] = useState<PermissionsStatusResponse | null>(null);
  const [registeredTools, setRegisteredTools] = useState<RegisteredToolInfo[]>([]);
  const [updatingPermissions, setUpdatingPermissions] = useState<boolean>(false);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [streamingAI, setStreamingAI] = useState<boolean>(false);
  const [streamingText, setStreamingText] = useState<string>("");
  const [streamModel, setStreamModel] = useState<string | null>(null);
  const [streamWarning, setStreamWarning] = useState<string | null>(null);
  const [chatDismissed, setChatDismissed] = useState<boolean>(false);
  const streamAbortRef = useRef<AbortController | null>(null);

  const [activityTasks, setActivityTasks] = useState<TaskRecord[]>([]);
  const [securityEvents, setSecurityEvents] = useState<SecurityEventRecord[]>([]);
  const [activityFilter, setActivityFilter] = useState<TaskStatus | "all">("all");
  const [activityLoading, setActivityLoading] = useState<boolean>(false);
  const [activityError, setActivityError] = useState<string | null>(null);

  const [statusData, setStatusData] = useState<StatusResponse | null>(null);
  const [diagnosticsData, setDiagnosticsData] = useState<DiagnosticsResponse | null>(null);
  const [memoryData, setMemoryData] = useState<MemoryListResponse | null>(null);
  const [memoryFilter, setMemoryFilter] = useState<{ category?: MemoryCategory; query?: string }>({});
  const [updatingMemory, setUpdatingMemory] = useState<boolean>(false);
  const [playbooksData, setPlaybooksData] = useState<PlaybookListResponse | null>(null);
  const [loadingPlaybooks, setLoadingPlaybooks] = useState<boolean>(false);
  const [updatingPlaybooks, setUpdatingPlaybooks] = useState<boolean>(false);
  const [deletingPlaybookId, setDeletingPlaybookId] = useState<string | null>(null);
  const [playbooksError, setPlaybooksError] = useState<string | null>(null);
  const [sessionRecovery, setSessionRecovery] = useState<SessionRecoveryResponse | null>(null);
  const [handlingRecovery, setHandlingRecovery] = useState<boolean>(false);
  const [settingsLoading, setSettingsLoading] = useState<boolean>(false);
  const [updatingAI, setUpdatingAI] = useState<boolean>(false);
  const [testingAI, setTestingAI] = useState<boolean>(false);
  const [aiTestResult, setAITestResult] = useState<GeminiAITestResult | null>(null);
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusResponse | null>(null);
  const [voiceBusy, setVoiceBusy] = useState<boolean>(false);
  const [updatingVoice, setUpdatingVoice] = useState<boolean>(false);
  const [voiceFeedback, setVoiceFeedback] = useState<string | null>(null);
  const [visionStatus, setVisionStatus] = useState<VisionStatusResponse | null>(null);
  const [visionResult, setVisionResult] = useState<VisionAnalysisResponse | null>(null);
  const [visionBusy, setVisionBusy] = useState<boolean>(false);
  const [windowMode, setWindowMode] = useState<"full" | "floating">(() =>
    typeof window !== "undefined" && window.location.search.includes("mode=floating")
      ? "floating"
      : "full"
  );
  const [desktopSettings, setDesktopSettings] = useState<DesktopSettings | null>(null);
  const [updatingDesktopSettings, setUpdatingDesktopSettings] = useState<boolean>(false);
  const [aetherSpaceStatus, setAetherSpaceStatus] = useState<AetherSpaceStatus | null>(null);
  const [handSteeringStatus, setHandSteeringStatus] = useState<HandSteeringStatus | null>(null);
  const [updatingCamera, setUpdatingCamera] = useState<boolean>(false);
  // Window layout and drawings outlive the AetherSpace view, but are never written to disk.
  const arStoreRef = useRef<ArStore | null>(null);
  // `hash` marks an offer from the system clipboard: only its preview is known here, the backend
  // reads the full text once the user picks an action.
  const [clipboardOffer, setClipboardOffer] = useState<{
    text?: string;
    hash?: string;
    preview: string;
    charCount: number;
  } | null>(null);
  const seenClipboardHashRef = useRef<string | null>(null);
  const [commandBarSignal, setCommandBarSignal] = useState<number>(0);
  const [clipboardBusyAction, setClipboardBusyAction] = useState<ClipboardActionType | null>(null);
  const [clipboardError, setClipboardError] = useState<string | null>(null);
  const [pluginsData, setPluginsData] = useState<PluginListResponse | null>(null);
  const [updatingPlugins, setUpdatingPlugins] = useState<boolean>(false);
  const [pluginCandidatesData, setPluginCandidatesData] =
    useState<PluginCandidateListResponse | null>(null);
  const [loadingPluginCandidates, setLoadingPluginCandidates] = useState<boolean>(false);
  const [generatingPlugin, setGeneratingPlugin] = useState<boolean>(false);
  const [pluginFactoryActionId, setPluginFactoryActionId] = useState<string | null>(null);
  const [pluginFactoryError, setPluginFactoryError] = useState<string | null>(null);
  const [pluginFactoryFeedback, setPluginFactoryFeedback] = useState<string | null>(null);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [palette, setPalette] = useState<PaletteView | null>(null);
  const [commandNotice, setCommandNotice] = useState<string | null>(null);
  const [orbPanelRequest, setOrbPanelRequest] = useState<{ panel: OrbPanel; seq: number } | null>(null);
  const [screenRegion, setScreenRegion] = useState<ScreenRegion | null>(null);
  const [voiceNoteKey, setVoiceNoteKey] = useState<string | null>(null);
  const [noteRecording, setNoteRecording] = useState<boolean>(false);
  const [helpOpen, setHelpOpen] = useState(false);
  // Lives only in this window: nothing about it is sent to the backend or saved.
  const [demo, setDemo] = useState<DemoRequest | null>(null);
  const [demoLive, setDemoLive] = useState(false);
  const [demoOrb, setDemoOrb] = useState<{ state: OrbState; label?: string } | null>(null);
  const [demoSkin, setDemoSkin] = useState<OrbSkin | null>(null);
  const demoMemory = useRef<DemoView | null>(null);
  /** `/clear` emptied the screen, but the conversation in the database is not empty. */
  const viewClearedRef = useRef(false);
  const endDemo = useCallback(() => {
    setDemoLive(false);
    setDemoOrb(null);
    setDemoSkin(null);
  }, []);
  const [pickOpen, setPickOpen] = useState(false);
  const [pickImage, setPickImage] = useState<ScreenPickImage | null>(null);
  const [scratchpadOpen, setScratchpadOpen] = useState(false);
  const [vaultQuery, setVaultQuery] = useState("");
  const [scratchpadAppend, setScratchpadAppend] = useState<string | null>(null);
  const [ambientOpen, setAmbientOpen] = useState(false);
  const [ambientPlaying, setAmbientPlaying] = useState(false);
  const [contextView, setContextView] = useState<QuickContextView | null>(null);
  const [contextTask, setContextTask] = useState<TaskRecord | null>(null);
  const [xpStats, setXpStats] = useState<XPStats | null>(null);
  const [musicPlaying, setMusicPlaying] = useState(false);
  const [sleepyIdle, setSleepyIdle] = useState(false);
  const [coinflip, setCoinflip] = useState(false);
  const [feeling, setFeeling] = useState<OrbFeeling | null>(null);
  const feelingTimerRef = useRef(0);
  const [historySection, setHistorySection] = useState<HistorySection>("conversations");
  const [drafts] = useState(() => ({ composer: createDraft(), quick: createDraft() }));
  const composerRef = useRef<HTMLInputElement | null>(null);
  const [composerFocus, setComposerFocus] = useState(0);
  // A command given at the Orb: a short result stays there as a pill, a longer one opens the conversation.
  const [quickReply, setQuickReply] = useState<{ id: string; text: string; failed?: boolean; notice?: boolean } | null>(null);
  const quickTaskRef = useRef<{ before: string | null } | null>(null);
  const [searchFiles, setSearchFiles] = useState<boolean>(false);
  const [unread, setUnread] = useState<number>(0);
  const [dnd, setDndStatus] = useState<DndStatus | null>(null);
  const dndActiveRef = useRef(false);
  dndActiveRef.current = Boolean(dnd?.active);

  const voiceStatusRef = useRef<VoiceStatusResponse | null>(null);
  voiceStatusRef.current = voiceStatus;
  const browserRecognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const browserSttSupported = getBrowserSpeechRecognitionCtor() !== null;

  const stopLocalSpeech = useCallback(() => {
    cancelBrowserSpeech();
    setBrowserSpeaking(false);
    setBrowserSpokenText(null);
  }, []);

  const speakText = useCallback(
    async (text: string, reply = true) => {
      const resp = await transport.speakVoice({
        text: t(text).slice(0, MAX_SPOKEN_CHARS),
        wait: false,
        reply,
      });
      setVoiceStatus(resp.status);
      if (resp.fallback_to_browser_tts && !resp.interrupted) {
        setBrowserSpokenText(resp.text);
        speakWithBrowserTts(
          resp.text,
          resp.speech_rate,
          resp.volume,
          resp.voice_id,
          (active) => {
            setBrowserSpeaking(active);
            if (!active) {
              setBrowserSpokenText(null);
            }
          }
        );
      }
      return resp;
    },
    [transport]
  );

  const handleSpeak = useCallback(
    (text: string) => {
      setCommandError(null);
      speakText(text).catch((err: unknown) => {
        setCommandError(
          err instanceof ApiClientError ? err.message : "Nie udało się odczytać tekstu na głos."
        );
      });
    },
    [speakText]
  );

  // Commands given by voice get a spoken reply even after a one-shot session has ended.
  const lastCommandSpokenRef = useRef<boolean>(false);
  const wantsSpokenReply = useCallback(() => {
    const status = voiceStatusRef.current;
    return Boolean(
      status?.settings.voice_enabled &&
        (status.session_active ||
          (status.settings.auto_speak_replies && !dndActiveRef.current) ||
          lastCommandSpokenRef.current)
    );
  }, []);
  const speakReplyIfWanted = useCallback(
    async (text: string) => {
      if (!wantsSpokenReply() || !text.trim()) {
        return;
      }
      try {
        await speakText(text);
      } catch {
        // The written reply stays visible; the engine error is shown in Ustawienia → Głos i Audio.
      }
    },
    [speakText, wantsSpokenReply]
  );

  const stopBrowserRecognition = useCallback(() => {
    const recognition = browserRecognitionRef.current;
    if (recognition) {
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      try {
        recognition.stop();
      } catch {
        // Ignore stop errors if recognition already ended.
      }
      browserRecognitionRef.current = null;
    }
  }, []);

  const safeOptional = useCallback(async <T,>(promise: Promise<T>): Promise<T | null> => {
    try {
      return await promise;
    } catch {
      return null;
    }
  }, []);

  const fetchOptionalPluginCandidates =
    useCallback(async (): Promise<PluginCandidateListResponse | null> => {
      if (typeof transport.getPluginCandidates !== "function") {
        return null;
      }
      return safeOptional(transport.getPluginCandidates());
    }, [safeOptional, transport]);

  const startedRef = useRef(false);
  const refreshCore = useCallback(async () => {
    setOrbState("thinking");
    setConnectionError(null);
    try {
      await transport.getHealth();
      const [
        status,
        latestTask,
        aiState,
        conv,
        permStatus,
        recovery,
        voice,
        vision,
        pluginCandidates,
      ] = await Promise.all([
        transport.getStatus(),
        transport.getCurrentTask(),
        transport.getAIStatus(),
        transport.getCurrentConversation(),
        transport.getPermissionsStatus(),
        transport.getSessionRecovery(),
        safeOptional(transport.getVoiceStatus()),
        safeOptional(transport.getVisionStatus()),
        fetchOptionalPluginCandidates(),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setCurrentTask(latestTask);
      setAIStatus(aiState);
      setPermissionsStatus(permStatus);
      setMessages(conv.messages);
      setSessionRecovery(recovery.recoverable_task ? recovery : null);
      setVoiceStatus(voice);
      setVisionStatus(vision);
      if (pluginCandidates) {
        setPluginCandidatesData(pluginCandidates);
      }
      if (latestTask && (isTaskActive(latestTask) || latestTask.status === "paused")) {
        setAssistantPanelMode("task");
        setOrbState(mapTaskToOrbState(latestTask, true));
      } else if (conv.messages.length > 0 && !latestTask) {
        setAssistantPanelMode("chat");
        setChatDismissed(false);
        setOrbState("idle");
      } else {
        if (!startedRef.current) {
          setAssistantPanelMode("chat"); // a task from an earlier session stays behind its button
        }
        setOrbState("idle");
      }
      startedRef.current = true;
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się połączyć z lokalnym backendem AETHER.";
      setBackendOnline(false);
      setStatusData(null);
      setConnectionError(msg);
      setOrbState("error");
    }
  }, [fetchOptionalPluginCandidates, safeOptional, transport]);

  const loadActivity = useCallback(
    async (filter: TaskStatus | "all") => {
      setActivityLoading(true);
      setActivityError(null);
      try {
        const [tasks, events] = await Promise.all([
          transport.listTasks(filter === "all" ? undefined : filter),
          transport.listSecurityEvents(),
        ]);
        setActivityTasks(tasks);
        setSecurityEvents(events);
      } catch (err) {
        setActivityError(
          err instanceof ApiClientError ? err.message : "Nie udało się pobrać historii zadań."
        );
      } finally {
        setActivityLoading(false);
      }
    },
    [transport]
  );

  const loadPlaybooks = useCallback(async () => {
    if (typeof transport.getPlaybooks !== "function") {
      setPlaybooksData({ playbooks: [], total: 0 });
      setPlaybooksError(null);
      return;
    }
    setLoadingPlaybooks(true);
    setPlaybooksError(null);
    try {
      const data = await transport.getPlaybooks();
      setPlaybooksData(data);
    } catch (err) {
      setPlaybooksError(
        err instanceof ApiClientError ? err.message : "Nie udało się pobrać listy playbooków."
      );
    } finally {
      setLoadingPlaybooks(false);
    }
  }, [transport]);

  const loadPluginCandidates = useCallback(async () => {
    if (typeof transport.getPluginCandidates !== "function") {
      setPluginCandidatesData({ candidates: [], total: 0 });
      setPluginFactoryError(null);
      return;
    }
    setLoadingPluginCandidates(true);
    setPluginFactoryError(null);
    try {
      const data = await transport.getPluginCandidates();
      setPluginCandidatesData(data);
    } catch (err) {
      setPluginFactoryError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się pobrać listy kandydatów fabryki pluginów."
      );
    } finally {
      setLoadingPluginCandidates(false);
    }
  }, [transport]);

  const loadAIUsage = useCallback(async () => {
    if (transport.getAIUsage) {
      const usage = await safeOptional(transport.getAIUsage());
      if (usage) {
        setAIUsage(usage);
      }
    }
  }, [safeOptional, transport]);

  const loadSettings = useCallback(async () => {
    setSettingsLoading(true);
    setSettingsError(null);
    try {
      const [
        status,
        diagnostics,
        aiState,
        permStatus,
        tools,
        mem,
        voice,
        vision,
        plugins,
      ] = await Promise.all([
        transport.getStatus(),
        transport.getDiagnostics(),
        transport.getAIStatus(),
        transport.getPermissionsStatus(),
        transport.listTools(),
        transport.listMemories(memoryFilter.category, memoryFilter.query),
        safeOptional(transport.getVoiceStatus()),
        safeOptional(transport.getVisionStatus()),
        safeOptional(transport.listPlugins()),
        loadPlaybooks(),
        loadPluginCandidates(),
        loadAIUsage(),
      ]);
      setBackendOnline(true);
      // The backend answers again: leave "Błąd systemu" from an earlier failed attempt.
      setConnectionError(null);
      if (!startedRef.current) {
        void refreshCore();
      } else {
        setOrbState((prev) => (prev === "error" ? "idle" : prev));
      }
      setStatusData(status);
      setDiagnosticsData(diagnostics);
      setAIStatus(aiState);
      setPermissionsStatus(permStatus);
      setRegisteredTools(tools);
      setMemoryData(mem);
      setVoiceStatus(voice);
      setVisionStatus(vision);
      setPluginsData(plugins);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się pobrać diagnostyki systemu."
      );
    } finally {
      setSettingsLoading(false);
    }
  }, [
    loadAIUsage,
    loadPlaybooks,
    loadPluginCandidates,
    refreshCore,
    safeOptional,
    transport,
    memoryFilter.category,
    memoryFilter.query,
  ]);

  useEffect(() => {
    void refreshCore();
    return () => {
      streamAbortRef.current?.abort();
      stopBrowserRecognition();
      cancelBrowserSpeech();
    };
  }, [refreshCore, stopBrowserRecognition]);

  // Poll only while the current task is active; stop immediately on terminal status.
  const activeTaskId = isTaskActive(currentTask) ? currentTask?.id ?? null : null;
  useEffect(() => {
    if (!activeTaskId) {
      return;
    }

    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const updated = await transport.getTask(activeTaskId);
        if (cancelled) {
          return;
        }
        setCurrentTask(updated);
        setOrbState(mapTaskToOrbState(updated, true));
        if (!isTaskActive(updated)) {
          window.clearInterval(timer);
          void fetchOptionalPluginCandidates().then((candidates) => {
            if (!cancelled && candidates) {
              setPluginCandidatesData(candidates);
            }
          });
        }
      } catch (err) {
        if (!cancelled) {
          setCommandError(
            err instanceof ApiClientError
              ? err.message
              : "Utracono połączenie podczas śledzenia zadania."
          );
          setOrbState("error");
          window.clearInterval(timer);
        }
      }
    }, pollIntervalMs);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeTaskId, fetchOptionalPluginCandidates, pollIntervalMs, transport]);

  useEffect(() => {
    if (view === "activity") {
      void loadActivity(activityFilter);
    } else if (view === "settings" || view === "plugins") {
      void loadSettings();
      if (typeof transport.getDesktopSettings === "function") {
        void safeOptional(transport.getDesktopSettings()).then((ds) => {
          if (ds) {
            setDesktopSettings(ds);
          }
        });
      }
      if (ENABLE_AETHER_SPACE && transport.getAetherSpaceStatus) {
        void safeOptional(transport.getAetherSpaceStatus()).then((next) => {
          if (next) {
            setAetherSpaceStatus(next);
          }
        });
      }
      if (transport.getHandSteeringStatus) {
        void safeOptional(transport.getHandSteeringStatus()).then((next) => {
          if (next) {
            setHandSteeringStatus(next);
          }
        });
      }
    }
  }, [view, activityFilter, loadActivity, loadSettings, safeOptional, transport]);

  const handleToggleWindowMode = useCallback(
    async (nextMode: "full" | "floating") => {
      setWindowMode(nextMode);
      await setNativeOrbWindowMode(
        nextMode === "floating",
        desktopSettings?.floating_orb_always_on_top ?? true
      );
    },
    [desktopSettings?.floating_orb_always_on_top]
  );

  // Outside Settings nothing else loads these, yet the window needs the accent, and the Orb
  // always-on-top, the clipboard opt-in and the saved shortcut.
  useEffect(() => {
    if (
      !backendOnline ||
      desktopSettings ||
      typeof transport.getDesktopSettings !== "function"
    ) {
      return;
    }
    let cancelled = false;
    void safeOptional(transport.getDesktopSettings()).then((ds) => {
      if (!ds || cancelled) {
        return;
      }
      setDesktopSettings(ds);
      if (ds.command_bar_shortcut) {
        setNativeCommandBarShortcut(ds.command_bar_shortcut)
          .then(() => setNativeActionShortcuts(actionShortcuts(ds)))
          .catch((err: Error) => setCommandError(err.message));
      }
      if (windowMode === "floating" && !ds.floating_orb_always_on_top) {
        void setNativeOrbWindowMode(true, false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [backendOnline, desktopSettings, safeOptional, transport, windowMode]);

  const theme = desktopSettings?.theme ?? "obsidian-glass";
  const accent = desktopSettings?.accent ?? "theme";
  const orbSkin = demoSkin ?? desktopSettings?.orb_skin ?? "default";
  const orbEyeStyle = desktopSettings?.orb_eye_style ?? "classic";
  const orbStyle = useMemo(() => ({ skin: orbSkin, eyes: orbEyeStyle }), [orbSkin, orbEyeStyle]);
  useLayoutEffect(() => {
    Object.assign(document.documentElement.dataset, { theme, accent, orbSkin, orbEyes: orbEyeStyle });
  }, [theme, accent, orbSkin, orbEyeStyle]);

  useEffect(() => {
    if (!backendOnline || !transport.getLanguage) {
      return;
    }
    void safeOptional(transport.getLanguage()).then((found) => {
      if (found) {
        void setLanguage(found.language);
        void setNativeLanguage(found.language);
      }
    });
  }, [backendOnline, safeOptional, transport]);

  useEffect(() => {
    const root = document.documentElement;
    const update = () => {
      root.dataset.motion = document.hidden ? "hidden" : document.hasFocus() ? "active" : "background";
    };
    update();
    document.addEventListener("visibilitychange", update);
    window.addEventListener("focus", update);
    window.addEventListener("blur", update);
    return () => {
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("focus", update);
      window.removeEventListener("blur", update);
    };
  }, []);

  useLayoutEffect(() => {
    document.documentElement.classList.toggle("aether-floating", windowMode === "floating");
    return () => document.documentElement.classList.remove("aether-floating");
  }, [windowMode]);

  const resetAfterKillSwitch = useCallback(() => {
    endDemo();
    streamAbortRef.current?.abort();
    stopBrowserRecognition();
    stopLocalSpeech();
    void import("./services/ambientAudio").then((m) => m.ambientAudio.stop()).catch(() => undefined);
    setAmbientPlaying(false);
    setVoiceStatus((prev) => (prev ? { ...prev, speaking: false, state: "idle" } : prev));
    setHandSteeringStatus((prev) => (prev ? { ...prev, running: false, active_mode: null } : prev));
    setStreamingAI(false);
    setSubmitting(false);
    setCommandError(null);
    // The backend has already thrown the recording away.
    setVoiceNoteKey(null);
  }, [endDemo, stopBrowserRecognition, stopLocalSpeech]);

  const handleTriggerKillSwitch = useCallback(async () => {
    resetAfterKillSwitch();
    if (typeof transport.triggerKillSwitch === "function") {
      try {
        await transport.triggerKillSwitch();
      } catch {
        // Still reset local Orb & UI state immediately.
      }
    }
    setOrbState("idle");
    void refreshCore();
  }, [refreshCore, resetAfterKillSwitch, transport]);

  // Native tray menu and global shortcuts. The shell has already performed the native part.
  const windowModeRef = useRef(windowMode);
  windowModeRef.current = windowMode;
  useEffect(() => {
    const unsubscribers = [
      onNativeEvent<"full" | "floating">("aether://window-mode", setWindowMode),
      onNativeEvent<AppView>("aether://navigate", setView),
      onNativeEvent("aether://command-bar", () => {
        void (async () => {
          if (windowModeRef.current !== "floating") {
            await handleToggleWindowMode("floating");
          }
          setCommandBarSignal((prev) => prev + 1);
        })();
      }),
      onNativeEvent("aether://kill-switch", () => {
        resetAfterKillSwitch();
        setOrbState("idle");
        void refreshCore();
      }),
      onNativeEvent("aether://pause-listening", () => {
        stopBrowserRecognition();
        stopLocalSpeech();
        setVoiceStatus((prev) =>
          prev
            ? {
                ...prev,
                session_active: false,
                speaking: false,
                state: "idle",
                live_microphone: false,
                wake_monitor_active: false,
              }
            : prev
        );
      }),
    ];
    return () => unsubscribers.forEach((unsubscribe) => unsubscribe());
  }, [
    handleToggleWindowMode,
    refreshCore,
    resetAfterKillSwitch,
    stopBrowserRecognition,
    stopLocalSpeech,
  ]);

  // Global Kill-Switch shortcut Ctrl+Alt+F9 (mirrors native Tauri global shortcut in web/dev mode).
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.altKey && e.key === "F9") {
        e.preventDefault();
        void handleTriggerKillSwitch();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleTriggerKillSwitch]);

  const openPalette = useCallback(
    async (next: PaletteView) => {
      // The Orb window is too small for the palette.
      if (windowModeRef.current === "floating") {
        await handleToggleWindowMode("full");
      }
      setPalette(next);
    },
    [handleToggleWindowMode]
  );
  const closePalette = useCallback(() => setPalette(null), []);
  const paletteOpen = palette !== null;
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (paletteOpen) {
          closePalette();
        } else {
          void openPalette({ kind: "search" });
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [closePalette, openPalette, paletteOpen]);

  // Opt-in Clipboard Quick Actions listener: NEVER sends text to Gemini until user clicks an action!
  useEffect(() => {
    if (!desktopSettings?.clipboard_quick_actions_enabled) {
      setClipboardOffer(null);
      return;
    }
    const onCopy = () => {
      const selected = window.getSelection?.()?.toString().trim() ?? "";
      if (selected.length > 0) {
        setClipboardOffer({
          text: selected,
          preview: selected.slice(0, 120),
          charCount: selected.length,
        });
        setClipboardError(null);
      }
    };
    document.addEventListener("copy", onCopy);
    return () => document.removeEventListener("copy", onCopy);
  }, [desktopSettings?.clipboard_quick_actions_enabled]);

  // The desktop Orb also notices text copied in other apps. The probe is local (backend on
  // 127.0.0.1), returns only a redacted preview, and requires the same opt-in setting.
  useEffect(() => {
    if (
      windowMode !== "floating" ||
      !isTauriRuntime() ||
      !desktopSettings?.clipboard_quick_actions_enabled ||
      typeof transport.monitorClipboard !== "function"
    ) {
      return;
    }
    const monitorClipboard = transport.monitorClipboard;
    let cancelled = false;
    const probe = async () => {
      const res = await safeOptional(monitorClipboard());
      if (cancelled || !res || (res.sequence_hash ?? null) === seenClipboardHashRef.current) {
        return;
      }
      seenClipboardHashRef.current = res.sequence_hash ?? null;
      setClipboardError(null);
      setClipboardOffer(
        res.has_text && res.sequence_hash
          ? { hash: res.sequence_hash, preview: res.preview ?? "", charCount: res.char_count }
          : null
      );
    };
    void probe();
    const timer = window.setInterval(() => void probe(), 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [desktopSettings?.clipboard_quick_actions_enabled, safeOptional, transport, windowMode]);

  const showTask = useCallback((task: TaskRecord) => {
    setCurrentTask(task);
    setAssistantPanelMode("task");
    setOrbState(mapTaskToOrbState(task, true));
  }, []);

  const refreshVoice = useCallback(async () => {
    const next = await safeOptional(transport.getVoiceStatus());
    if (next) {
      setVoiceStatus(next);
    }
  }, [safeOptional, transport]);

  const handleToggleStandby = useCallback(async () => {
    setCommandError(null);
    try {
      setVoiceStatus(await transport.setStandby!(null));
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się przełączyć trybu uśpienia."
      );
    }
  }, [transport]);

  // The tray switches standby in the backend and then only tells the UI to look again.
  useEffect(
    () =>
      onNativeEvent<string | null>("aether://standby-changed", (error) => {
        if (error) {
          setCommandError(shellErrorText(error, "Nie udało się przełączyć trybu uśpienia."));
        }
        void refreshVoice();
      }),
    [refreshVoice]
  );

  const handleRunClipboardQuickAction = useCallback(
    async (action: ClipboardActionType) => {
      if (!clipboardOffer || !transport.startClipboardAction) {
        return;
      }
      setClipboardBusyAction(action);
      setClipboardError(null);
      try {
        // Never send clipboard content other than what the preview showed.
        if (clipboardOffer.hash && transport.monitorClipboard) {
          const current = await transport.monitorClipboard();
          if (current.sequence_hash !== clipboardOffer.hash) {
            setClipboardError("Zawartość schowka zmieniła się. Sprawdź podgląd i wybierz akcję ponownie.");
            return;
          }
        }
        showTask(await transport.startClipboardAction(action, clipboardOffer.text));
      } catch (err) {
        setClipboardError(
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się wykonać akcji schowka."
        );
      } finally {
        setClipboardBusyAction(null);
      }
    },
    [clipboardOffer, showTask, transport]
  );

  const handleUpdateDesktopSettings = useCallback(
    async (payload: DesktopSettingsUpdatePayload) => {
      if (typeof transport.updateDesktopSettings !== "function") {
        return;
      }
      setUpdatingDesktopSettings(true);
      setSettingsError(null);
      try {
        const previousShortcut = desktopSettings?.command_bar_shortcut;
        const actionsChange = Boolean(payload.mic_shortcut || payload.scene_shortcut || payload.context_shortcut);
        try {
          if (payload.command_bar_shortcut) {
            await setNativeCommandBarShortcut(payload.command_bar_shortcut);
          }
          if (actionsChange) {
            await setNativeActionShortcuts(actionShortcuts({ ...desktopSettings, ...payload }));
          }
          setDesktopSettings(await transport.updateDesktopSettings(payload));
        } catch (err) {
          if (payload.command_bar_shortcut && previousShortcut) {
            await setNativeCommandBarShortcut(previousShortcut).catch(() => undefined);
          }
          if (actionsChange && desktopSettings) {
            await setNativeActionShortcuts(actionShortcuts(desktopSettings)).catch(() => undefined);
          }
          throw err;
        }
      } catch (err) {
        setSettingsError(
          err instanceof Error && err.message ? err.message : "Nie udało się zapisać ustawienia."
        );
      } finally {
        setUpdatingDesktopSettings(false);
      }
    },
    [desktopSettings, transport]
  );

  const runCameraUpdate = useCallback(async (update: () => Promise<void>) => {
    setUpdatingCamera(true);
    setSettingsError(null);
    try {
      await update();
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się zmienić ustawień kamery."
      );
    } finally {
      setUpdatingCamera(false);
    }
  }, []);

  const handleUpdateAetherSpace = useCallback(
    (payload: Partial<AetherSpaceSettings>) =>
      runCameraUpdate(async () => {
        if (transport.updateAetherSpaceSettings) {
          setAetherSpaceStatus(await transport.updateAetherSpaceSettings(payload));
        }
        // The camera choice is shared, so the other card must follow.
        if (payload.camera_index !== undefined && transport.getHandSteeringStatus) {
          setHandSteeringStatus(await transport.getHandSteeringStatus());
        }
      }),
    [runCameraUpdate, transport]
  );

  const handleUpdateHandSteering = useCallback(
    (payload: HandSteeringSettingsUpdate) =>
      runCameraUpdate(async () => {
        if (transport.updateHandSteeringSettings) {
          setHandSteeringStatus(await transport.updateHandSteeringSettings(payload));
        }
      }),
    [runCameraUpdate, transport]
  );

  const handleToggleHandSteering = useCallback(
    (enabled: boolean) =>
      runCameraUpdate(async () => {
        const next = await (enabled ? transport.startHandSteering : transport.stopHandSteering)?.();
        if (next) {
          setHandSteeringStatus(next);
        }
      }),
    [runCameraUpdate, transport]
  );

  // A reloaded window must notice steering that is still running in the backend.
  useEffect(() => {
    if (backendOnline && transport.getHandSteeringStatus) {
      void safeOptional(transport.getHandSteeringStatus()).then((next) => {
        if (next) {
          setHandSteeringStatus((prev) => prev ?? next);
        }
      });
    }
  }, [backendOnline, safeOptional, transport]);

  const steeringRunning = Boolean(handSteeringStatus?.running);
  useEffect(() => {
    if (!steeringRunning || !transport.getHandSteeringStatus) {
      return;
    }
    const getStatus = transport.getHandSteeringStatus;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      const next = await safeOptional(getStatus());
      if (next && !cancelled) {
        setHandSteeringStatus(next);
      }
    }, STEERING_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [safeOptional, steeringRunning, transport]);

  const orbRequests = handSteeringStatus?.orb_requests;
  const handledOrbRequestsRef = useRef<number | undefined>(undefined);
  useEffect(() => {
    const handled = handledOrbRequestsRef.current;
    handledOrbRequestsRef.current = orbRequests;
    if (handled !== undefined && orbRequests !== undefined && orbRequests > handled) {
      void (async () => {
        if (windowModeRef.current !== "floating") {
          await handleToggleWindowMode("floating");
        }
        setCommandBarSignal((prev) => prev + 1);
      })();
    }
  }, [handleToggleWindowMode, orbRequests]);

  const isGeminiKeyConfigured = Boolean(aiStatus?.api_key_configured);
  const isGeminiReady = Boolean(aiStatus?.ready && aiStatus?.api_key_configured);

  const playUiSound = useCallback(
    (kind: "openBar" | "boop" | "routineDone" | "clickAction") => {
      if (desktopSettings?.ui_sounds_enabled === false || dndActiveRef.current) {
        return;
      }
      void import("./services/uiSounds")
        .then((m) => m.playGlassSound(kind, { enabled: desktopSettings?.ui_sounds_enabled !== false, quiet: dndActiveRef.current }))
        .catch(() => undefined);
    },
    [desktopSettings?.ui_sounds_enabled]
  );

  const awardXP = useCallback(
    async (source: XPSource) => {
      if (!transport.awardXP) return;
      try {
        setXpStats(await transport.awardXP(source));
      } catch {
        // Ignore optional XP award failures
      }
    },
    [transport]
  );

  // Sync ambient audio playing state only once the ambient popover/audio is interacted with.
  useEffect(() => {
    if (!ambientOpen && !ambientPlaying) return;
    let unsub: (() => void) | undefined;
    void import("./services/ambientAudio").then(({ ambientAudio }) => {
      setAmbientPlaying(ambientAudio.getState().playing);
      unsub = ambientAudio.subscribe(() => setAmbientPlaying(ambientAudio.getState().playing));
    });
    return () => unsub?.();
  }, [ambientOpen, ambientPlaying]);

  // Esc silences ambient focus audio cleanly.
  useEscapeLayer(ambientPlaying, ESC.speech, () => {
    void import("./services/ambientAudio").then(({ ambientAudio }) => ambientAudio.stop());
    setAmbientPlaying(false);
  });

  // Sleepy Orb (Z4): strictly after 10 minutes (600,000 ms) of total inactivity — never mid-conversation or by clock alone.
  const idleTimerRef = useRef<number>(0);
  const orbBusyForSleep =
    submitting ||
    streamingAI ||
    browserSpeaking ||
    Boolean(voiceStatus?.speaking || voiceStatus?.state === "speaking" || voiceStatus?.session_active) ||
    isTaskActive(currentTask) ||
    currentTask?.status === "paused";
  const orbBusyForSleepRef = useRef(orbBusyForSleep);
  orbBusyForSleepRef.current = orbBusyForSleep;

  const wakeOrbActivity = useCallback(() => {
    setSleepyIdle(false);
    window.clearTimeout(idleTimerRef.current);
    if (!orbBusyForSleepRef.current) {
      idleTimerRef.current = window.setTimeout(() => {
        if (!orbBusyForSleepRef.current) {
          setSleepyIdle(true);
        }
      }, ORB_SLEEP_IDLE_MS);
    }
  }, []);

  useEffect(() => {
    wakeOrbActivity();
    const unsubQuick = drafts.quick.subscribe(wakeOrbActivity);
    const unsubComposer = drafts.composer.subscribe(wakeOrbActivity);
    window.addEventListener("pointerdown", wakeOrbActivity, { passive: true });
    window.addEventListener("keydown", wakeOrbActivity, { passive: true });
    window.addEventListener("input", wakeOrbActivity, { passive: true });
    window.addEventListener("focus", wakeOrbActivity, { passive: true });
    return () => {
      window.clearTimeout(idleTimerRef.current);
      unsubQuick();
      unsubComposer();
      window.removeEventListener("pointerdown", wakeOrbActivity);
      window.removeEventListener("keydown", wakeOrbActivity);
      window.removeEventListener("input", wakeOrbActivity);
      window.removeEventListener("focus", wakeOrbActivity);
    };
  }, [drafts.composer, drafts.quick, wakeOrbActivity]);

  useEffect(() => {
    wakeOrbActivity();
  }, [
    orbBusyForSleep,
    currentTask?.id,
    currentTask?.status,
    voiceStatus?.last_wake_event?.seq,
    voiceStatus?.transcript_seq,
    messages.length,
    wakeOrbActivity,
  ]);

  const showFeeling = (next: OrbFeeling | null) => {
    window.clearTimeout(feelingTimerRef.current);
    setFeeling(next);
    if (next) {
      feelingTimerRef.current = window.setTimeout(() => setFeeling(null), next === "boop" ? BOOP_MS : FEELING_MS);
    }
  };
  const handleBoop = () => {
    playUiSound("boop");
    showFeeling("boop");
  };

  /** Everything except commands that simply stand for an ordinary sentence. */
  const runSlashAction = async (action: Exclude<SlashAction, { type: "command" | "clear" | "mute" }>) => {
    switch (action.type) {
      case "error":
        setCommandError(action.message);
        return;
      case "pick":
        playUiSound("clickAction");
        await handlePickScreen();
        return;
      case "hud":
      case "audit":
        await openFullView(action.type);
        return;
      case "note": {
        if (action.mode === "add" && transport.saveVaultNote) {
          // Straight to the vault, so the text does not stay in the conversation.
          const { result, task } = await transport.saveVaultNote({ content: action.text });
          if (task) {
            showTask(task);
          } else {
            setCommandNotice(typeof result?.summary === "string" ? result.summary : "Zapisano w skarbcu.");
          }
          return;
        }
        setVaultQuery(action.text);
        await openFullView("vault");
        return;
      }
      case "scratchpad":
        playUiSound("clickAction");
        setScratchpadAppend(action.text || null);
        if (windowModeRef.current === "floating") {
          setOrbPanelRequest((prev) => ({ panel: "scratchpad", seq: (prev?.seq ?? 0) + 1 }));
        } else {
          setScratchpadOpen(true);
        }
        return;
      case "rubberduck":
        void awardXP("mode");
        await handleSubmitCommand(action.text, false, true, "rubberduck");
        return;
      case "roast-code":
        void awardXP("mode");
        await handleSubmitCommand(action.code, false, true, "roast_code");
        return;
      case "decide": {
        playUiSound("clickAction");
        setCoinflip(true);
        window.setTimeout(() => setCoinflip(false), 620);
        void awardXP("mode");
        const coinChoice = action.options[Math.floor(Math.random() * action.options.length)];
        const prompt = t(`Porównaj krótko opcje: ${action.options.join(" | ")}. Dla każdej podaj maks. 1 krótką linię +, 1 krótką linię - i 1 główne ryzyko, a na końcu 1-zdaniowy Werdykt (rzut monetą przy remisie: „${coinChoice}”).`);
        if (!isGeminiKeyConfigured) {
          setCommandNotice(
            `Werdykt rzutu monetą Orba (${action.options.join(" vs ")}): ${coinChoice}. Skonfiguruj klucz Gemini, aby otrzymać pełną analizę.`
          );
          return;
        }
        await handleSubmitCommand(prompt, false, true, "decide");
        return;
      }
      case "persona": {
        const updated = await transport.updateAIConfig({ persona: action.persona });
        setAIStatus(updated);
        const label = PERSONA_OPTIONS.find((p) => p.id === action.persona)?.label ?? action.persona;
        setCommandNotice(`Persona odpowiedzi: ${label}.`);
        return;
      }
      case "clip":
        if (windowModeRef.current === "floating") {
          setOrbPanelRequest((prev) => ({ panel: "clipboard", seq: (prev?.seq ?? 0) + 1 }));
        } else {
          setPalette({ kind: "clipboard" });
        }
        return;
      case "space":
        if (ENABLE_AETHER_SPACE) {
          await openAetherSpace();
        } else {
          setCommandNotice("Moduł AetherSpace AR pojawi się w kolejnej aktualizacji.");
        }
        return;
      case "help":
        if (windowModeRef.current === "floating") {
          setOrbPanelRequest((prev) => ({ panel: "help", seq: (prev?.seq ?? 0) + 1 }));
        } else {
          setHelpOpen(true);
        }
        return;
      case "mood":
        showFeeling(action.mood === "idle" ? null : action.mood);
        return;
      case "ocr":
        await handleReadScreenText();
        return;
      case "voice-note":
        await handleVoiceNote();
        return;
      case "routine": {
        const { routines } = (await transport.getRoutines?.()) ?? { routines: [] };
        const match = action.name ? findByName(routines, action.name) : undefined;
        if (action.name && !match) {
          setCommandError(`Nie ma rutyny „${action.name}”. Dostępne: ${routines.map((item) => item.name).join(", ") || "brak"}.`);
          return;
        }
        if (match) {
          await transport.routineAction!(match.id, "run-now");
          playUiSound("routineDone");
        }
        await openPalette({ kind: "routines", id: match?.id });
        return;
      }
      case "ask-docs":
        await handleAskFiles(action.question);
        return;
      case "new":
        await handleNewConversation();
        return;
      case "export": {
        const id = messages.length > 0 || viewClearedRef.current ? (await transport.listConversations?.())?.current_id : null;
        if (!id || !transport.exportConversation) {
          setCommandError("Bieżąca rozmowa jest pusta, więc nie ma czego zapisać.");
          return;
        }
        setCommandNotice(`Zapisano: ${(await transport.exportConversation(id)).path}`);
        return;
      }
      case "voice":
        setVoiceStatus(await transport.updateVoiceSettings({ voice_effect: action.effect }));
        setCommandNotice(
          `Efekt głosu: ${VOICE_EFFECTS.find((item) => item.id === action.effect)?.label}.`
        );
        return;
      case "style":
        setAIStatus(await transport.updateAIConfig({ response_style: action.style }));
        setCommandNotice(
          { short: "Odpowiedzi będą krótkie.", normal: "Odpowiedzi będą zwykłej długości.", detailed: "Odpowiedzi będą szczegółowe." }[
            action.style
          ]
        );
        return;
      case "run": {
        const [scenes, workspaces] = await Promise.all([
          transport.getScenes?.() ?? [],
          transport.getWorkspaces?.() ?? [],
        ]);
        const items = [
          ...scenes.map((item) => ({ name: item.name, run: () => transport.runScene!(item.id) })),
          ...workspaces.map((item) => ({ name: item.name, run: () => transport.runWorkspace!(item.id) })),
        ];
        const match = findByName(items, action.name);
        if (!match) {
          setCommandError(
            `Nie ma sceny ani układu „${action.name}”. Dostępne: ${items.map((item) => item.name).join(", ") || "brak"}.`
          );
          return;
        }
        showTask(await match.run());
        return;
      }
      case "plugin": {
        const { plugins } = await transport.listPlugins();
        const plugin =
          plugins.find((item) => item.id === action.id) ??
          findByName(plugins.map((item) => ({ ...item, name: item.id })), action.id);
        await openPalette({ kind: "plugin", id: plugin?.id ?? action.id, tool: action.tool });
      }
    }
  };

  const startDemo = async (request: DemoRequest) => {
    setQuickReply(null);
    quickTaskRef.current = null;
    setCommandError(null);
    setCommandNotice(null);
    setCommandHistory((prev) => [request.command, ...prev.filter((item) => item !== request.command)].slice(0, PROMPT_HISTORY));
    if (windowModeRef.current === "floating") {
      await handleToggleWindowMode("full");
    }
    setView("assistant");
    setAssistantPanelMode("chat");
    demoMemory.current = null;
    setDemo(request);
    setDemoLive(true);
  };
  const clearDemo = () => {
    endDemo();
    setDemo(null);
    demoMemory.current = null;
  };

  /** `direct` continues the conversation without looking for a command in the text. Returns a finished reply. */
  const handleSubmitCommand = async (
    typed: string,
    fromVoice = false,
    direct = false,
    chatMode: ChatModeId | null = null
  ): Promise<string | void> => {
    const live = fromVoice || direct ? null : parseDemoTrigger(typed);
    if (live) {
      await startDemo(live);
      return;
    }
    const slash = fromVoice || direct ? null : parseSlash(typed);
    if (slash?.type === "clear") {
      clearView();
      return;
    }
    if (slash?.type === "mute") {
      setCommandError(null);
      await setMicrophoneMuted(slash.muted);
      return;
    }
    clearDemo();
    setQuickReply(null);
    quickTaskRef.current = null;
    let command = typed;
    setCommandError(null);
    setCommandNotice(null);
    lastCommandSpokenRef.current = fromVoice;
    setCommandHistory((prev) => [typed, ...prev.filter((item) => item !== typed)].slice(0, PROMPT_HISTORY));

    if (slash?.type === "command") {
      command = slash.command;
    } else if (slash) {
      try {
        await runSlashAction(slash);
      } catch (err) {
        setCommandError(err instanceof ApiClientError ? err.message : "Nie udało się wykonać komendy.");
      }
      return;
    }

    if (searchFiles && !slash && !fromVoice && !direct) {
      try {
        await handleAskFiles(typed);
      } catch (err) {
        setCommandError(err instanceof ApiClientError ? err.message : "Nie udało się przeszukać plików.");
      }
      return;
    }

    // Routing is decided by the backend planner/AI Engine (single source of truth).
    setSubmitting(true);

    let routeResponse: CommandRouteResponse;
    try {
      routeResponse = direct
        ? { route: "chat" }
        : await transport.routeCommand(command);
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się przetworzyć polecenia."
      );
      setOrbState(backendOnline ? "idle" : "error");
      setSubmitting(false);
      return;
    }

    const route = routeResponse.route ?? "chat";

    if (route === "navigate" && routeResponse.view) {
      setSubmitting(false);
      if (routeResponse.view === "aetherspace" && !ENABLE_AETHER_SPACE) {
        setCommandNotice("Moduł AetherSpace AR pojawi się w kolejnej aktualizacji.");
        return;
      }
      if (windowModeRef.current === "floating") {
        await handleToggleWindowMode("full");
      }
      setView(routeResponse.view);
      return;
    }

    if (route === "task") {
      // Tool/task path (all execution, Pydantic validation, and R0–R4 permissions run locally).
      setAssistantPanelMode("task");
      setOrbState("planning");
      try {
        const task = await transport.createTask(command);
        setCurrentTask(task);
        setOrbState(mapTaskToOrbState(task, true));
      } catch (err) {
        const msg =
          err instanceof ApiClientError ? err.message : "Nie udało się utworzyć zadania.";
        setCommandError(msg);
        setOrbState(backendOnline ? "idle" : "error");
      } finally {
        setSubmitting(false);
      }
      return;
    }

    // Nothing to open was named: a short question instead of a guess, without asking the model.
    if (routeResponse.source === "clarify" && routeResponse.reason) {
      setCommandNotice(routeResponse.reason);
      setOrbState("idle");
      setSubmitting(false);
      void speakReplyIfWanted(routeResponse.reason);
      return routeResponse.reason;
    }

    // Surface hard R4/SSRF security rejections directly instead of falling through to chat.
    if (
      routeResponse.source === "llm_rejected" &&
      /R4|SSRF|ZABLOKOWANA/i.test(routeResponse.reason ?? "")
    ) {
      setCommandError(
        routeResponse.reason ?? "Operacja została zablokowana przez lokalną politykę bezpieczeństwa R4."
      );
      setOrbState("idle");
      setSubmitting(false);
      return;
    }

    // Gemini API conversation streaming path.
    setStreamingAI(true);
    setStreamingText("");
    setStreamWarning(null);
    setChatDismissed(false);
    setAssistantPanelMode("chat");
    setOrbState("executing");

    const controller = new AbortController();
    streamAbortRef.current = controller;

    let provisionalUserMsgId: string | null = null;
    let streamCompleted = false;
    let hadStreamError = false;
    let completedReplyText = "";
    let speechHandled = false;
    const speak = wantsSpokenReply();
    setSpokenStream(speak);

    try {
      await transport.streamAIChat(
        command,
        (ev) => {
          if (ev.event === "meta") {
            provisionalUserMsgId = ev.data.user_message.id;
            setStreamModel(ev.data.model);
            setStreamWarning(ev.data.warning);
            setMessages((prev) => [...prev, ev.data.user_message]);
          } else if (ev.event === "token") {
            setStreamingText((prev) => prev + ev.data.delta);
          } else if (ev.event === "done") {
            streamCompleted = true;
            completedReplyText = ev.data.assistant_message.content;
            speechHandled = Boolean(ev.data.speech_handled);
            setStreamModel(ev.data.model);
            setMessages((prev) => [...prev, ev.data.assistant_message]);
            setStreamingText("");
          } else if (ev.event === "error") {
            hadStreamError = true;
            setCommandError(ev.data.detail);
            setOrbState("error");
          }
        },
        controller.signal,
        speak,
        chatMode
      );

      // The model has finished: only the voice may still be busy, and a new command interrupts it.
      setStreamingAI(false);
      setSubmitting(false);
      if (!streamCompleted) {
        if (provisionalUserMsgId) {
          const rollbackId = provisionalUserMsgId;
          setMessages((prev) => prev.filter((m) => m.id !== rollbackId));
        }
        setStreamingText("");
      } else if (speechHandled) {
        // Pick up the "speaking" state, so that the Orb and Stop follow the rest of the reply.
        const status = await safeOptional(transport.getVoiceStatus());
        if (status) {
          setVoiceStatus(status);
        }
      } else {
        const spokenText = chatMode === "decide" ? extractDecideVerdictText(completedReplyText) : completedReplyText;
        await speakReplyIfWanted(spokenText);
      }
      setOrbState(hadStreamError ? "error" : "idle");
      return completedReplyText;
    } catch (err) {
      if (provisionalUserMsgId) {
        const rollbackId = provisionalUserMsgId;
        setMessages((prev) => prev.filter((m) => m.id !== rollbackId));
      }
      setStreamingText("");
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się uzyskać odpowiedzi z Google Gemini API.";
      setCommandError(msg);
      setOrbState("error");
    } finally {
      streamAbortRef.current = null;
      setSpokenStream(false);
      setStreamingAI(false);
      setSubmitting(false);
    }
  };

  const handlePauseTask = async (taskId: string) => {
    setPausing(true);
    setCommandError(null);
    try {
      const updated = await transport.pauseTask(taskId);
      setCurrentTask(updated);
      setOrbState(mapTaskToOrbState(updated, true));
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się wstrzymać zadania."
      );
    } finally {
      setPausing(false);
    }
  };

  const handleResumeTask = async (taskId: string) => {
    setResuming(true);
    setCommandError(null);
    try {
      const updated = await transport.resumeTask(taskId);
      setCurrentTask(updated);
      setOrbState(mapTaskToOrbState(updated, true));
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się wznowić zadania."
      );
    } finally {
      setResuming(false);
    }
  };

  const handleCancelTask = async (taskId: string) => {
    setCancelling(true);
    setCommandError(null);
    try {
      const updated = await transport.cancelTask(taskId);
      setCurrentTask(updated);
      setOrbState(mapTaskToOrbState(updated, true));
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się zatrzymać zadania."
      );
    } finally {
      setCancelling(false);
    }
  };

  const handleDecideApproval = async (approvalId: string, approved: boolean) => {
    setDecidingApproval(true);
    setCommandError(null);
    try {
      await transport.decideApproval(approvalId, approved);
      if (currentTask) {
        const updated = await transport.getTask(currentTask.id);
        setCurrentTask(updated);
        setOrbState(mapTaskToOrbState(updated, true));
      }
      const permStatus = await transport.getPermissionsStatus();
      setPermissionsStatus(permStatus);
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się zapisać decyzji o zgodzie."
      );
    } finally {
      setDecidingApproval(false);
    }
  };

  const handleToggleR1AutoAllow = async (enabled: boolean) => {
    setUpdatingPermissions(true);
    setSettingsError(null);
    try {
      const updated = await transport.updatePermissionPolicy(enabled);
      setPermissionsStatus(updated);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się zaktualizować polityki R1."
      );
    } finally {
      setUpdatingPermissions(false);
    }
  };

  const handleStartTrustedSession = async (durationMinutes: number, allowedTools: string[]) => {
    setUpdatingPermissions(true);
    setSettingsError(null);
    try {
      await transport.startTrustedSession(durationMinutes, allowedTools);
      const updated = await transport.getPermissionsStatus();
      setPermissionsStatus(updated);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się uruchomić sesji zaufanej."
      );
    } finally {
      setUpdatingPermissions(false);
    }
  };

  const handleRevokeTrustedSession = async () => {
    setUpdatingPermissions(true);
    setSettingsError(null);
    try {
      const updated = await transport.revokeTrustedSession();
      setPermissionsStatus(updated);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się zakończyć sesji zaufanej."
      );
    } finally {
      setUpdatingPermissions(false);
    }
  };

  const resetChatView = () => {
    clearDemo();
    viewClearedRef.current = false;
    setStreamingText("");
    setStreamModel(null);
    setStreamWarning(null);
    setChatDismissed(false);
  };

  /** `/clear`: empties the screen only. The conversation, memory, XP and settings stay in the database. */
  const clearView = () => {
    if (speaking) {
      void handleInterruptVoice();
    }
    viewClearedRef.current ||= messages.length > 0;
    const cleared = viewClearedRef.current;
    resetChatView();
    viewClearedRef.current = cleared;
    setMessages([]);
    setCurrentTask((prev) => (isTaskActive(prev) || prev?.status === "paused" ? prev : null)); // it may wait for consent
    setAssistantPanelMode("chat");
    setVisionResult(null);
    setClipboardOffer(null);
    setQuickReply(null);
    quickTaskRef.current = null;
    setCommandError(null);
    setCommandNotice(null);
    setOrbState("idle");
    composerRef.current?.focus();
  };

  const handleClearConversation = async () => {
    try {
      // A new conversation keeps the old one in history; only "Usuń" there deletes it.
      await (transport.startConversation ?? transport.clearCurrentConversation)();
      setMessages([]);
      resetChatView();
      setOrbState("idle");
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się wyczyścić kontekstu."
      );
    }
  };

  const closeDocument = () => {
    documentSeqRef.current += 1;
    const documentId = documentSession?.document?.document_id;
    setDocumentSession(null);
    if (documentId && transport.forgetDocument) {
      void safeOptional(transport.forgetDocument(documentId));
    }
  };

  const handleOpenDocument = async (file: File, intent: DropIntent | null = null) => {
    closeDocument();
    const seq = documentSeqRef.current;
    const session: DocumentSession = {
      key: `document-${seq}`,
      filename: file.name,
      document: null,
      intent,
      busy: null,
      answer: null,
      error: documentFileError(file),
    };
    if (windowModeRef.current === "full" && viewRef.current !== "aetherspace") {
      setView("assistant");
    }
    if (session.error || !transport.extractDocument) {
      setDocumentSession({
        ...session,
        error: session.error ?? "Ten backend nie obsługuje dokumentów.",
      });
      return;
    }
    setDocumentSession({ ...session, busy: "reading" });
    let next: DocumentSession;
    try {
      const document = await transport.extractDocument(file.name, await readFileAsBase64(file));
      next = { ...session, document };
    } catch (err) {
      next = {
        ...session,
        error: err instanceof Error ? err.message : "Nie udało się odczytać pliku.",
      };
    }
    if (documentSeqRef.current === seq) {
      setDocumentSession(next);
    } else if (next.document && transport.forgetDocument) {
      void safeOptional(transport.forgetDocument(next.document.document_id));
    }
  };

  // DocumentPanel calls this only after the user ticked the R2 consent for this very file.
  const handleAskDocument = async (action: DocumentAction, question?: string) => {
    const current = documentSession;
    if (!current?.document || !transport.askDocument) {
      return;
    }
    const seq = documentSeqRef.current;
    lastCommandSpokenRef.current = false;
    setDocumentSession({ ...current, busy: "asking", error: null, answer: null });
    try {
      const { answer } = await transport.askDocument(
        current.document.document_id,
        action,
        question
      );
      if (documentSeqRef.current === seq) {
        setDocumentSession({ ...current, busy: null, error: null, answer });
        await speakReplyIfWanted(answer);
      }
    } catch (err) {
      if (documentSeqRef.current === seq) {
        setDocumentSession({
          ...current,
          busy: null,
          answer: null,
          error: err instanceof Error ? err.message : "Nie udało się zapytać o dokument.",
        });
      }
    }
  };

  const handleResumeRecoveredTask = async (taskId: string) => {
    setHandlingRecovery(true);
    setCommandError(null);
    try {
      const { task } = await transport.resumeRecoveredTask(taskId);
      setSessionRecovery(null);
      setAssistantPanelMode("task");
      setCurrentTask(task);
      setOrbState(mapTaskToOrbState(task, true));
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się wznowić zadania z poprzedniej sesji."
      );
    } finally {
      setHandlingRecovery(false);
    }
  };

  const handleDismissRecoveredTask = async (taskId: string) => {
    setHandlingRecovery(true);
    setCommandError(null);
    try {
      const cancelled = await transport.dismissRecoveredTask(taskId);
      setSessionRecovery(null);
      setCurrentTask(cancelled);
      setOrbState("idle");
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się odrzucić wznowienia zadania."
      );
    } finally {
      setHandlingRecovery(false);
    }
  };

  const handleFilterMemory = async (category?: MemoryCategory, query?: string) => {
    setMemoryFilter({ category, query });
    setUpdatingMemory(true);
    setSettingsError(null);
    try {
      const mem = await transport.listMemories(category, query);
      setMemoryData(mem);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się pobrać pamięci lokalnej."
      );
    } finally {
      setUpdatingMemory(false);
    }
  };

  const handleCreateMemory = async (payload: {
    category: MemoryCategory;
    key: string;
    title: string;
    content: string;
  }) => {
    setUpdatingMemory(true);
    setSettingsError(null);
    try {
      await transport.createMemory(payload);
      setMemoryData(await transport.listMemories(memoryFilter.category, memoryFilter.query));
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się zapisać wpisu pamięci."
      );
    } finally {
      setUpdatingMemory(false);
    }
  };

  const handleUpdateMemory = async (
    entryId: string,
    payload: { title?: string; content?: string; confirmed?: boolean }
  ) => {
    setUpdatingMemory(true);
    setSettingsError(null);
    try {
      await transport.updateMemory(entryId, payload);
      setMemoryData(await transport.listMemories(memoryFilter.category, memoryFilter.query));
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się zaktualizować wpisu pamięci."
      );
    } finally {
      setUpdatingMemory(false);
    }
  };

  const handleDeleteMemory = async (entryId: string) => {
    setUpdatingMemory(true);
    setSettingsError(null);
    try {
      await transport.deleteMemory(entryId);
      setMemoryData(await transport.listMemories(memoryFilter.category, memoryFilter.query));
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się usunąć wpisu pamięci."
      );
    } finally {
      setUpdatingMemory(false);
    }
  };

  const handleClearMemoryCategory = async (category: MemoryCategory) => {
    setUpdatingMemory(true);
    setSettingsError(null);
    try {
      await transport.clearMemoryCategory(category);
      setMemoryData(await transport.listMemories(memoryFilter.category, memoryFilter.query));
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się wyczyścić kategorii pamięci."
      );
    } finally {
      setUpdatingMemory(false);
    }
  };

  const handleRefreshMemoryProbes = async () => {
    setUpdatingMemory(true);
    setSettingsError(null);
    try {
      await transport.refreshMemory();
      setMemoryData(await transport.listMemories(memoryFilter.category, memoryFilter.query));
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się odświeżyć pamięci systemu i projektu."
      );
    } finally {
      setUpdatingMemory(false);
    }
  };

  const handleDeletePlaybook = useCallback(
    async (playbookId: string) => {
      if (typeof transport.deletePlaybook !== "function") {
        setPlaybooksError("Backend nie obsługuje obecnie usuwania playbooków.");
        return;
      }
      const previous = playbooksData;
      setUpdatingPlaybooks(true);
      setDeletingPlaybookId(playbookId);
      setPlaybooksError(null);

      // Optimistically remove the deleted playbook for immediate UI feedback.
      setPlaybooksData((prev) => {
        if (!prev) {
          return prev;
        }
        const remaining = prev.playbooks.filter((item) => item.id !== playbookId);
        return {
          playbooks: remaining,
          total: Math.max(0, remaining.length),
        };
      });

      try {
        await transport.deletePlaybook(playbookId);
        if (typeof transport.getPlaybooks === "function") {
          try {
            const refreshed = await transport.getPlaybooks();
            setPlaybooksData(refreshed);
          } catch {
            // Keep optimistic removal when delete succeeded even if follow-up list refresh fails.
          }
        }
      } catch (err) {
        setPlaybooksData(previous);
        setPlaybooksError(
          err instanceof ApiClientError ? err.message : "Nie udało się usunąć playbooka."
        );
      } finally {
        setUpdatingPlaybooks(false);
        setDeletingPlaybookId(null);
      }
    },
    [playbooksData, transport]
  );

  const handleUpdateAIConfig = async (
    payload: GeminiAIConfigUpdatePayload
  ): Promise<boolean> => {
    setUpdatingAI(true);
    setSettingsError(null);
    if (payload.api_key !== undefined || payload.clear_api_key) {
      setAITestResult(null);
    }
    try {
      const updated = await transport.updateAIConfig(payload);
      setAIStatus(updated);
      return true;
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się zaktualizować konfiguracji Google Gemini API."
      );
      return false;
    } finally {
      setUpdatingAI(false);
    }
  };

  const handleTestAIConnection = async () => {
    setTestingAI(true);
    setSettingsError(null);
    setAITestResult(null);
    try {
      const result = await transport.testAIConnection();
      setAITestResult(result);
      try {
        const refreshed = await transport.getAIStatus();
        setAIStatus(refreshed);
      } catch {
        // Keep test result visible even if secondary status refresh fails.
      }
      void loadAIUsage();
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się przetestować połączenia z Google Gemini API.";
      setAITestResult({
        ok: false,
        provider: "gemini",
        model: aiStatus?.selected_model ?? "gemini-3.5-flash-lite",
        message: msg,
        models: [],
      });
    } finally {
      setTestingAI(false);
    }
  };

  const submitCommandRef = useRef(handleSubmitCommand);
  submitCommandRef.current = handleSubmitCommand;

  const startBrowserRecognitionIfAvailable = useCallback(
    (languageHint: string) => {
      const Ctor = getBrowserSpeechRecognitionCtor();
      if (!Ctor) {
        return;
      }
      stopBrowserRecognition();
      try {
        const recognition = new Ctor();
        recognition.lang = languageHint.toLowerCase().startsWith("en") ? "en-US" : "pl-PL";
        recognition.continuous = true;
        recognition.interimResults = false;
        recognition.onresult = (event) => {
          for (let i = event.resultIndex; i < event.results.length; i += 1) {
            const result = event.results[i];
            const transcript = result?.[0]?.transcript?.trim();
            if (result?.isFinal && transcript) {
              void (async () => {
                try {
                  const res = await transport.submitVoiceUtterance({ transcript });
                  setVoiceStatus(res.status);
                } catch {
                  // Continue routing recognized text even if utterance log call fails.
                }
                await submitCommandRef.current(transcript, true);
              })();
            }
          }
        };
        recognition.onerror = () => {
          // Hardware/permission errors fall back cleanly without crashing the session.
        };
        recognition.onend = () => {
          if (browserRecognitionRef.current === recognition) {
            browserRecognitionRef.current = null;
          }
        };
        browserRecognitionRef.current = recognition;
        recognition.start();
      } catch {
        browserRecognitionRef.current = null;
      }
    },
    [stopBrowserRecognition, transport]
  );

  const handleStartVoiceSession = useCallback(async () => {
    setVoiceBusy(true);
    setCommandError(null);
    try {
      const updated = await transport.startVoiceSession();
      setVoiceStatus(updated);
      const selectedVoice = updated.voices.find(
        (v) => v.id === updated.settings.default_voice_id
      );
      // The backend listens itself when a local microphone and STT are ready.
      if (!updated.live_microphone) {
        startBrowserRecognitionIfAvailable(selectedVoice?.language ?? "pl-PL");
      }
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się rozpocząć sesji głosowej."
      );
    } finally {
      setVoiceBusy(false);
    }
  }, [startBrowserRecognitionIfAvailable, transport]);

  const handleStopVoiceSession = useCallback(async () => {
    setVoiceBusy(true);
    setCommandError(null);
    stopBrowserRecognition();
    stopLocalSpeech();
    try {
      const updated = await transport.stopVoiceSession();
      setVoiceStatus(updated);
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się zakończyć sesji głosowej."
      );
    } finally {
      setVoiceBusy(false);
    }
  }, [stopBrowserRecognition, stopLocalSpeech, transport]);

  const handleMuteMicrophone = useCallback(async () => {
    setCommandError(null);
    stopBrowserRecognition();
    stopLocalSpeech();
    try {
      setVoiceStatus(await (transport.pauseListening ?? transport.stopVoiceSession)());
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się wyciszyć mikrofonu."
      );
    }
  }, [stopBrowserRecognition, stopLocalSpeech, transport]);

  const handleToggleVoiceSession = useCallback(() => {
    if (voiceStatusRef.current?.session_active) {
      void handleStopVoiceSession();
    } else {
      void handleStartVoiceSession();
    }
  }, [handleStartVoiceSession, handleStopVoiceSession]);

  const handleInterruptVoice = useCallback(async () => {
    setVoiceBusy(true);
    stopLocalSpeech();
    try {
      const updated = await transport.interruptVoice();
      setVoiceStatus(updated);
      setVoiceFeedback("Odtwarzanie głosu przerwane.");
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się przerwać odpowiedzi głosowej."
      );
    } finally {
      setVoiceBusy(false);
    }
  }, [stopLocalSpeech, transport]);

  // Leaving the conversation ends the presentation; one press of Esc does the same.
  useEffect(() => {
    if (demoLive && (view !== "assistant" || windowMode === "floating")) {
      endDemo();
    }
  }, [demoLive, endDemo, view, windowMode]);
  useEscapeLayer(demoLive, ESC.recording, endDemo);

  const speaking =
    browserSpeaking || Boolean(voiceStatus?.speaking || voiceStatus?.state === "speaking");

  // Esc silences speech first; only the next Esc closes panels.
  useEscapeLayer(speaking || spokenStream, ESC.speech, () => {
    void handleInterruptVoice();
    return viewRef.current === "aetherspace"; // there the same key also has to stop the camera
  });

  // The microphone, wake word and playback live in the backend; follow them only while in use.
  const updatingVoiceRef = useRef(updatingVoice);
  updatingVoiceRef.current = updatingVoice;
  const followVoice =
    backendOnline &&
    Boolean(
      spokenStream ||
        voiceStatus?.live_microphone ||
        voiceStatus?.wake_monitor_active ||
        voiceStatus?.speaking ||
        voiceStatus?.state === "speaking"
    );
  const activeVoicePolling = Boolean(
    spokenStream || voiceStatus?.session_active || voiceStatus?.speaking || voiceStatus?.state === "speaking"
  );
  useEffect(() => {
    if (!followVoice) {
      return;
    }
    let cancelled = false;
    const timer = window.setInterval(async () => {
      const next = await safeOptional(transport.getVoiceStatus());
      if (!cancelled && next && !updatingVoiceRef.current) {
        if (next.state === "listening" && !next.speaking && browserSpeaking) {
          stopLocalSpeech();
        }
        setVoiceStatus(next);
      }
    }, activeVoicePolling ? VOICE_ACTIVE_POLL_MS : VOICE_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeVoicePolling, browserSpeaking, followVoice, safeOptional, stopLocalSpeech, transport]);

  // Each new utterance goes through the normal router, so R0–R4 apply exactly as for typed text.
  const transcriptSeq = voiceStatus?.transcript_seq;
  const handledTranscriptRef = useRef<number | null>(null);
  const commandBusy =
    demoLive || submitting || streamingAI || isTaskActive(currentTask) || currentTask?.status === "paused";
  // Waiting for the user is not work in progress, so it gets a sentence of its own.
  const waitsForUser = currentTask?.status === "waiting_for_approval" || currentTask?.status === "paused";
  const waitsForUserRef = useRef(waitsForUser);
  waitsForUserRef.current = waitsForUser;
  const commandBusyRef = useRef(commandBusy);
  const voiceNoteSeqRef = useRef(0);
  commandBusyRef.current = commandBusy;
  useEffect(() => {
    if (transcriptSeq === undefined) {
      return;
    }
    const handled = handledTranscriptRef.current;
    handledTranscriptRef.current = transcriptSeq;
    const transcript = voiceStatusRef.current?.last_transcript?.trim();
    if (handled === null || transcriptSeq <= handled || !transcript) {
      return;
    }
    if (commandBusyRef.current) {
      setCommandError(
        waitsForUserRef.current
          ? `Usłyszałem „${transcript}”, ale zadanie czeka na Twoją decyzję. Zatwierdź je, wznów albo anuluj.`
          : `Usłyszałem „${transcript}”, ale poprzednie polecenie jeszcze trwa. Powtórz po jego zakończeniu.`
      );
    } else {
      // Speech is not work: the new command silences it and goes on.
      stopLocalSpeech();
      if (voiceStatusRef.current?.speaking || voiceStatusRef.current?.state === "speaking") {
        void safeOptional(transport.interruptVoice());
      }
      void submitCommandRef.current(transcript, true);
    }
  }, [safeOptional, stopLocalSpeech, transcriptSeq, transport]);

  const {
    microphone,
    notice: microphoneNotice,
    setMuted: setMicrophoneMuted,
  } = useMicrophone(transport, backendOnline, desktopSettings?.mic_shortcut, setCommandError);
  const toggleMicrophone = transport.toggleMicrophone ? () => void setMicrophoneMuted() : undefined;

  // The menu of actions on the clipboard. Reading it is local; nothing starts before the user chooses.
  const runQuickContext = async () => {
    if (!transport.quickContext || contextView?.busy) {
      return;
    }
    setContextTask(null);
    setContextView({ busy: true, result: null, error: null });
    if (windowModeRef.current === "floating") {
      setOrbPanelRequest((prev) => ({ panel: "context", seq: (prev?.seq ?? 0) + 1 }));
    }
    try {
      const result = await transport.quickContext();
      setContextView({ busy: false, result, error: null });
    } catch (err) {
      setContextView({
        busy: false,
        result: null,
        error: err instanceof ApiClientError ? err.message : "Nie udało się odczytać schowka.",
      });
    }
  };
  // The task is the ordinary one, so consent, the audit log and the Kill-Switch work as everywhere.
  const runContextAction = async (action: QuickContextAction) => {
    setContextTask(null);
    setContextView((prev) => prev && { ...prev, busy: true, error: null, action, saved: null });
    const finish = (change: Partial<QuickContextView>) =>
      setContextView((prev) => (prev?.action === action ? { ...prev, busy: false, ...change } : prev));
    try {
      const { task, result } =
        action === "note"
          ? await transport.saveClipboardNote!()
          : { task: await transport.startClipboardAction!(action), result: undefined };
      if (task) {
        setContextTask(task);
        setCurrentTask(task);
      }
      finish({ saved: result ? String(result.summary ?? "Zapisano notatkę.") : null });
    } catch (err) {
      finish({ error: err instanceof ApiClientError ? err.message : "Nie udało się wykonać akcji schowka." });
    }
  };
  const openContextResult = () => {
    if (contextView?.action === "note") {
      void openFullView("vault");
    } else {
      setAssistantPanelMode("task");
      void openFullView("assistant");
    }
    setContextView(null);
  };
  useEffect(() => {
    if (currentTask) {
      setContextTask((prev) => (prev?.id === currentTask.id ? currentTask : prev));
    }
  }, [currentTask]);
  const runShortcutScene = async () => {
    try {
      showTask(await transport.runSceneShortcut!());
    } catch (err) {
      setCommandError(err instanceof ApiClientError ? err.message : "Nie udało się uruchomić sceny.");
    }
  };
  const shortcutRuns = useRef({ runQuickContext, runShortcutScene });
  shortcutRuns.current = { runQuickContext, runShortcutScene };
  const { scene_shortcut: sceneKeys, context_shortcut: contextKeys } = desktopSettings ?? {};
  useEffect(() => {
    const stopContext = onNativeEvent("aether://quick-context", () => void shortcutRuns.current.runQuickContext());
    const stopScene = onNativeEvent<{ task?: TaskRecord; error?: string }>("aether://scene-shortcut", (payload) => {
      if (payload.task) {
        showTask(payload.task);
      } else {
        setCommandError(shellErrorText(payload.error ?? "", "Nie udało się uruchomić sceny."));
      }
    });
    // Without the shell, or when another program owns the keys, they still work inside the window.
    const onKeyDown = (event: KeyboardEvent) => {
      const run = pressed(event, sceneKeys)
        ? shortcutRuns.current.runShortcutScene
        : pressed(event, contextKeys)
          ? shortcutRuns.current.runQuickContext
          : null;
      if (run && !event.repeat) {
        event.preventDefault();
        void run();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      stopContext();
      stopScene();
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [contextKeys, sceneKeys, showTask]);

  const { reminders, removeReminder, pauseReminder, dismissAlert } = useReminders(
    transport,
    backendOnline,
    `${currentTask?.id}:${currentTask?.status}`
  );
  useEffect(() => {
    if (reminders) {
      setUnread(reminders.unread ?? 0);
      setDndStatus(reminders.dnd ?? null);
    }
  }, [reminders]);
  const handleNotifications = useCallback((nextUnread: number, nextDnd: DndStatus) => {
    setUnread(nextUnread);
    setDndStatus(nextDnd);
  }, []);
  // A scene may ask for the focus sounds; what was asked before this window opened is not repeated.
  const ambience = reminders?.ambience;
  const ambienceSeq = useRef<number | null>(null);
  useEffect(() => {
    if (!ambience) {
      return;
    }
    const known = ambienceSeq.current;
    ambienceSeq.current = ambience.seq;
    if (known !== null && ambience.seq > known) {
      void import("./services/ambientAudio").then(({ ambientAudio }) => {
        if (ambience.playing) {
          ambientAudio.start(ambientAudio.getState().preset);
        } else {
          ambientAudio.stop();
        }
        setAmbientPlaying(ambientAudio.getState().playing);
      });
    }
  }, [ambience]);
  const dueReminders = reminders?.due ?? [];
  const systemAlerts = reminders?.alerts ?? [];
  const lastRoutineAt = Math.max(0, ...systemAlerts.filter((item) => item.kind === "routine").map((item) => item.at));
  const heardRoutineAt = useRef(Date.now() / 1000);
  useEffect(() => {
    if (lastRoutineAt > heardRoutineAt.current) {
      heardRoutineAt.current = lastRoutineAt;
      playUiSound("routineDone");
    }
  }, [lastRoutineAt, playUiSound]);

  const runningTaskIdRef = useRef<string | null>(null);
  useEffect(() => {
    const finished =
      currentTask?.status === "completed" && runningTaskIdRef.current === currentTask.id;
    runningTaskIdRef.current = isTaskActive(currentTask) ? (currentTask?.id ?? null) : null;
    if (finished) {
      const spoken =
        typeof currentTask?.result?.spoken_summary === "string" && currentTask.result.spoken_summary.trim()
          ? currentTask.result.spoken_summary
          : typeof currentTask?.result?.summary === "string"
            ? currentTask.result.summary
            : null;
      if (spoken) {
        void speakReplyIfWanted(spoken);
      }
    }
  }, [currentTask, speakReplyIfWanted]);

  const handleNewConversation = async () => {
    streamAbortRef.current?.abort();
    if (speaking) {
      void handleInterruptVoice();
    }
    closeDocument();
    setCommandError(null);
    await handleClearConversation();
    setAssistantPanelMode("chat");
  };

  const handleOpenConversation = (opened: ConversationResponse) => {
    closeDocument();
    setCommandError(null);
    setMessages(opened.messages);
    resetChatView();
    setAssistantPanelMode("chat");
    setView("assistant");
  };

  const handleUpdateVoiceSettings = useCallback(
    async (payload: VoiceSettingsUpdatePayload) => {
      setUpdatingVoice(true);
      setSettingsError(null);
      setVoiceFeedback(null);
      if (payload.voice_enabled === false) {
        stopBrowserRecognition();
        stopLocalSpeech();
      }
      try {
        const updated = await transport.updateVoiceSettings(payload);
        setVoiceStatus(updated);
      } catch (err) {
        setSettingsError(
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się zapisać ustawień głosu."
        );
      } finally {
        setUpdatingVoice(false);
      }
    },
    [stopBrowserRecognition, stopLocalSpeech, transport]
  );

  const handleTestVoiceSpeak = useCallback(async () => {
    setUpdatingVoice(true);
    setSettingsError(null);
    setVoiceFeedback(null);
    try {
      const resp = await speakText("Cześć, tutaj AETHER. System głosowy jest gotowy do pracy.", false);
      setVoiceFeedback(
        resp.fallback_to_browser_tts
          ? `Przekazano próbkę głosu (${resp.voice_id}, ${resp.speech_rate.toFixed(1)}x) do syntezy przeglądarkowej.`
          : `Odtwarzam próbkę głosu (${resp.voice_id}, ${resp.speech_rate.toFixed(1)}x).`
      );
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się uruchomić testu syntezy mowy."
      );
    } finally {
      setUpdatingVoice(false);
    }
  }, [speakText]);

  const handleAnalyzeVision = useCallback(
    async (options?: { mode?: VisionMode; image_base64?: string | null }) => {
      setVisionBusy(true);
      setCommandError(null);
      try {
        const result = await transport.analyzeVision({
          mode: options?.mode ?? "general",
          image_base64: options?.image_base64 ?? null,
          allow_cloud: false,
          save_screenshot: false,
        });
        setVisionResult(result);
        try {
          setVisionStatus(await transport.getVisionStatus());
        } catch {
          // Keep Vision observations visible even if status refresh fails.
        }
      } catch (err) {
        setCommandError(
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się wykonać analizy ekranu Vision."
        );
      } finally {
        setVisionBusy(false);
      }
    },
    [transport]
  );

  const handleRefreshPlugins = useCallback(async () => {
    setUpdatingPlugins(true);
    setSettingsError(null);
    try {
      const [plugins, tools] = await Promise.all([
        transport.refreshPlugins(),
        transport.listTools(),
      ]);
      setPluginsData(plugins);
      setRegisteredTools(tools);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się odświeżyć listy rozszerzeń."
      );
    } finally {
      setUpdatingPlugins(false);
    }
  }, [transport]);

  const runPluginAction = useCallback(
    async (
      action: () => Promise<PluginRecord>,
      refreshToolsAfter: boolean,
      fallbackError: string
    ) => {
      setUpdatingPlugins(true);
      setSettingsError(null);
      try {
        const updatedRecord = await action();
        setPluginsData((prev) => {
          if (!prev) {
            return { plugins: [updatedRecord], isolation_notice: "" };
          }
          const exists = prev.plugins.some((p) => p.id === updatedRecord.id);
          return {
            ...prev,
            plugins: exists
              ? prev.plugins.map((p) => (p.id === updatedRecord.id ? updatedRecord : p))
              : [...prev.plugins, updatedRecord],
          };
        });
        if (refreshToolsAfter) {
          try {
            setRegisteredTools(await transport.listTools());
          } catch {
            // Keep updated plugin record even if secondary tool list refresh fails.
          }
        }
      } catch (err) {
        setSettingsError(err instanceof ApiClientError ? err.message : fallbackError);
      } finally {
        setUpdatingPlugins(false);
      }
    },
    [transport]
  );

  const handlePreparePlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        async () => {
          const checked = await transport.validatePlugin(pluginId);
          return checked.validation?.passed ? transport.testPlugin(pluginId) : checked;
        },
        false,
        "Nie udało się sprawdzić wtyczki."
      ),
    [runPluginAction, transport]
  );

  const handleAcceptAndEnablePlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        async () => {
          await transport.acceptPlugin(pluginId);
          return transport.enablePlugin(pluginId);
        },
        true,
        "Nie udało się włączyć wtyczki."
      ),
    [runPluginAction, transport]
  );

  const handleValidatePlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        () => transport.validatePlugin(pluginId),
        false,
        "Nie udało się zwalidować rozszerzenia."
      ),
    [runPluginAction, transport]
  );

  const handleTestPlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        () => transport.testPlugin(pluginId),
        false,
        "Nie udało się uruchomić testów izolowanych rozszerzenia."
      ),
    [runPluginAction, transport]
  );

  const handleAcceptPlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        () => transport.acceptPlugin(pluginId),
        false,
        "Nie udało się zaakceptować rozszerzenia."
      ),
    [runPluginAction, transport]
  );

  const handleEnablePlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        () => transport.enablePlugin(pluginId),
        true,
        "Nie udało się włączyć rozszerzenia."
      ),
    [runPluginAction, transport]
  );

  const handleDisablePlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        () => transport.disablePlugin(pluginId),
        true,
        "Nie udało się wyłączyć rozszerzenia."
      ),
    [runPluginAction, transport]
  );

  const handleRevokePlugin = useCallback(
    (pluginId: string) =>
      runPluginAction(
        () => transport.revokePlugin(pluginId),
        true,
        "Nie udało się cofnąć akceptacji rozszerzenia."
      ),
    [runPluginAction, transport]
  );

  const handleGeneratePluginCandidate = useCallback(
    async (payload: PluginFactoryGeneratePayload): Promise<boolean> => {
      if (typeof transport.generatePluginCandidate !== "function") {
        setPluginFactoryError("Backend nie obsługuje obecnie fabryki pluginów.");
        return false;
      }
      setGeneratingPlugin(true);
      setPluginFactoryError(null);
      setPluginFactoryFeedback(null);
      try {
        const created = await transport.generatePluginCandidate(payload);
        setPluginCandidatesData((prev) => {
          const existing = prev?.candidates ?? [];
          const nextCandidates = [
            created,
            ...existing.filter((item) => item.candidate_id !== created.candidate_id),
          ];
          return {
            candidates: nextCandidates,
            total: nextCandidates.length,
          };
        });
        if (typeof transport.getPluginCandidates === "function") {
          try {
            setPluginCandidatesData(await transport.getPluginCandidates());
          } catch {
            // Keep newly generated candidate visible even if follow-up list refresh fails.
          }
        }
        if (created.status === "ready_for_approval") {
          setPluginFactoryFeedback(
            `Kandydat "${created.name}" przeszedł walidację AST i testy Pytest (próby: ${created.attempts_used}/${created.max_attempts}) — gotowy do akceptacji.`
          );
        } else if (created.error) {
          setPluginFactoryError(created.error);
        }
        return true;
      } catch (err) {
        setPluginFactoryError(
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się wygenerować kandydata pluginu."
        );
        return false;
      } finally {
        setGeneratingPlugin(false);
      }
    },
    [transport]
  );

  const handleInstallPluginCandidate = useCallback(
    async (candidateId: string) => {
      if (typeof transport.installPluginCandidate !== "function") {
        setPluginFactoryError("Backend nie obsługuje obecnie instalacji kandydatów pluginów.");
        return;
      }
      setPluginFactoryActionId(candidateId);
      setPluginFactoryError(null);
      setPluginFactoryFeedback(null);
      try {
        const result = await transport.installPluginCandidate(candidateId);
        setPluginCandidatesData((prev) => {
          const existing = prev?.candidates ?? [];
          const hasMatch = existing.some((item) => item.candidate_id === candidateId);
          const nextCandidates = hasMatch
            ? existing.map((item) =>
                item.candidate_id === candidateId ? result.candidate : item
              )
            : [result.candidate, ...existing];
          return {
            candidates: nextCandidates,
            total: nextCandidates.length,
          };
        });

        // Refresh candidates and installed plugins registry so the new disabled plugin appears immediately.
        const [refreshedCandidates, refreshedPlugins, refreshedTools] = await Promise.all([
          typeof transport.getPluginCandidates === "function"
            ? safeOptional(transport.getPluginCandidates())
            : Promise.resolve(null),
          safeOptional(
            typeof transport.refreshPlugins === "function"
              ? transport.refreshPlugins()
              : transport.listPlugins()
          ),
          safeOptional(transport.listTools()),
        ]);
        if (refreshedCandidates) {
          setPluginCandidatesData(refreshedCandidates);
        }
        if (refreshedPlugins) {
          setPluginsData(refreshedPlugins);
        }
        if (refreshedTools) {
          setRegisteredTools(refreshedTools);
        }

        setPluginFactoryFeedback(
          `Zainstalowano plugin "${result.plugin_id}" jako domyślnie wyłączony (enabled: false).`
        );
      } catch (err) {
        setPluginFactoryError(
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się zainstalować kandydata pluginu."
        );
      } finally {
        setPluginFactoryActionId(null);
      }
    },
    [safeOptional, transport]
  );

  const handleRejectPluginCandidate = useCallback(
    async (candidateId: string) => {
      if (typeof transport.rejectPluginCandidate !== "function") {
        setPluginFactoryError("Backend nie obsługuje obecnie odrzucania kandydatów pluginów.");
        return;
      }
      setPluginFactoryActionId(candidateId);
      setPluginFactoryError(null);
      setPluginFactoryFeedback(null);
      try {
        await transport.rejectPluginCandidate(candidateId);
        setPluginCandidatesData((prev) => {
          if (!prev) {
            return prev;
          }
          const nextCandidates = prev.candidates.map((item) =>
            item.candidate_id === candidateId ? { ...item, status: "rejected" as const } : item
          );
          return {
            candidates: nextCandidates,
            total: nextCandidates.length,
          };
        });
        if (typeof transport.getPluginCandidates === "function") {
          const refreshed = await safeOptional(transport.getPluginCandidates());
          if (refreshed) {
            setPluginCandidatesData(refreshed);
          }
        }
        setPluginFactoryFeedback("Odrzucono kandydata pluginu.");
      } catch (err) {
        setPluginFactoryError(
          err instanceof ApiClientError ? err.message : "Nie udało się odrzucić kandydata pluginu."
        );
      } finally {
        setPluginFactoryActionId(null);
      }
    },
    [safeOptional, transport]
  );

  // Global Push-to-Talk shortcut (Ctrl+Shift+Space): the shell sends it from any program, the window handles it
  // itself in the browser or when another program took the shortcut. Password inputs are ignored.
  useEffect(() => {
    const toggle = () => {
      if (!backendOnline || voiceBusy || voiceStatusRef.current?.settings.voice_enabled === false) {
        return false;
      }
      handleToggleVoiceSession();
      return true;
    };
    const stopNative = onNativeEvent("aether://push-to-talk", toggle);
    const onKeyDown = (event: KeyboardEvent) => {
      if (!event.ctrlKey || !event.shiftKey) {
        return;
      }
      if (event.code !== "Space" && event.key !== " ") {
        return;
      }
      const activeEl = document.activeElement;
      if (
        activeEl instanceof HTMLInputElement &&
        activeEl.type.toLowerCase() === "password"
      ) {
        return;
      }
      if (toggle()) {
        event.preventDefault();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      stopNative();
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [backendOnline, voiceBusy, handleToggleVoiceSession]);

  const voiceSessionActive = Boolean(voiceStatus?.session_active);
  const voiceDisabled =
    !backendOnline || (voiceStatus !== null && !voiceStatus.settings.voice_enabled);
  const effectiveOrbState: OrbState =
    demoOrb ? demoOrb.state : speaking &&
    (orbState === "idle" || orbState === "completed") &&
    !streamingAI &&
    !isTaskActive(currentTask)
      ? "speaking"
      : voiceSessionActive && orbState === "idle" && !streamingAI && !isTaskActive(currentTask)
      ? "listening"
      : orbState;
  const orbLabel = demoOrb?.label ?? getOrbLabel(
    effectiveOrbState,
    backendOnline,
    currentTask,
    streamingAI,
    voiceStatus
  );
  const voiceInUse = voiceStatus?.voices.find((voice) => voice.id === voiceStatus.settings.default_voice_id);
  const xttsChosen = voiceInUse?.engine === "xtts_local";
  const xttsLoading = xtts?.online === true && !xtts.model_loaded;
  // The voice is always on the list, so only the server itself can tell whether it really speaks.
  useEffect(() => setXtts(null), [backendOnline, transport, xttsChosen]);
  useEffect(() => {
    if (!backendOnline || !xttsChosen || !transport.getXtts) {
      return;
    }
    let current = true;
    const check = () => {
      if (document.hidden) {
        return;
      }
      void safeOptional(transport.getXtts!()).then((next) => {
        if (current) {
          setXtts(next ?? null);
        }
      });
    };
    check();
    const timer = window.setInterval(check, xttsLoading ? XTTS_LOADING_CHECK_MS : XTTS_CHECK_MS);
    document.addEventListener("visibilitychange", check);
    return () => {
      current = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [backendOnline, safeOptional, transport, xttsChosen, xttsLoading]);

  const hasChatContent = messages.length > 0 || streamingAI;
  const showTaskInHud = assistantPanelMode === "task" && currentTask !== null;
  const showChatInHud = assistantPanelMode === "chat" && hasChatContent && !chatDismissed;
  const demoHost = {
    orb: (state: OrbState | null, label?: string) => setDemoOrb(state && { state, label }),
    skin: setDemoSkin,
    sound: playUiSound,
  };
  const demoStage = demo && (
    <DemoStage
      key="demo"
      request={demo}
      live={demoLive}
      memory={demoMemory}
      transport={transport}
      host={demoHost}
      voice={Boolean(voiceStatus?.settings.voice_enabled)}
      orbSide={desktopSettings?.orb_panel_side ?? "right"}
      onEnd={endDemo}
    />
  );
  // The newest message, or the consent waiting for a decision, is what the user wants to see.
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const followedCount = messages.length + (currentTask ? 1 : 0);
  useEffect(() => {
    const el = scrollRef.current;
    if (assistantPanelMode === "task") {
      el?.scrollTo?.({ top: 0 });
      el?.querySelector('[data-testid="approval-prompt"]')?.scrollIntoView?.({ block: "nearest" });
    } else {
      el?.scrollTo?.({ top: el.scrollHeight });
    }
  }, [assistantPanelMode, currentTask?.id, currentTask?.status, followedCount, view]);
  useEffect(() => {
    const el = scrollRef.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 160) {
      el.scrollTop = el.scrollHeight;
    }
  }, [streamingText]);
  const shownOrbState: OrbState =
    submitting && effectiveOrbState === "idle" ? "thinking" : effectiveOrbState;
  // What else decides about the look of the Orb. The presentation plays its own part.
  const orbConditions: OrbConditions = demoOrb
    ? {}
    : {
        muted: Boolean(microphone?.muted),
        focus: Boolean(dnd?.active) || isFocusTime(reminders?.active ?? NO_REMINDERS),
        music: musicPlaying,
        sleep: sleepyIdle,
      };
  const orbError = commandError ?? connectionError;
  const orbLook = useOrbVisual({ ...orbConditions, state: shownOrbState, errorMessage: orbError });
  const lastMessage = messages[messages.length - 1];
  const floatingReply =
    assistantPanelMode === "chat"
      ? streamingText || (!streamingAI && lastMessage?.role === "assistant" ? lastMessage.content : null)
      : null;
  const pendingPluginCandidates = (pluginCandidatesData?.candidates ?? []).filter(
    (candidate) => candidate.status === "ready_for_approval"
  );

  const handleOpenChatHud = () => {
    setChatDismissed(false);
    setAssistantPanelMode("chat");
  };

  useEffect(() => {
    if (composerFocus > 0 && view === "assistant") {
      composerRef.current?.focus();
    }
  }, [composerFocus, view, windowMode]);
  /** The conversation in the full window, with the caret in its command field. */
  const openChat = async () => {
    if (messages.length > 0 && !isTaskActive(currentTask)) {
      handleOpenChatHud();
    }
    await openFullView("assistant");
    setComposerFocus((prev) => prev + 1);
  };
  const handleEditMessage = (text: string) => {
    drafts.composer.set(text);
    setComposerFocus((prev) => prev + 1);
  };

  /** The result of a calculation: copied and confirmed by the Orb, without AI and without another window. */
  const copyAnswer = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setQuickReply({ id: `copied:${Date.now()}`, text: `Skopiowano: ${value}`, notice: true });
    } catch {
      setCommandError("Nie udało się skopiować do schowka.");
    }
  };

  const chatInSight = windowMode === "full" && view === "assistant";
  const chatInSightRef = useRef(chatInSight);
  chatInSightRef.current = chatInSight;
  const handleQuickCommand = async (command: string) => {
    wakeOrbActivity();
    const before = currentTask?.id ?? null;
    const running = handleSubmitCommand(command);
    quickTaskRef.current = { before };
    const reply = await running;
    if (!reply || chatInSightRef.current) {
      return;
    }
    if (windowModeRef.current === "floating") {
      // Work initiated in the Floating Orb stays in the Floating Orb; opening the full window is manual.
      const trimmed = reply.trim();
      setQuickReply({
        id: `reply:${Date.now()}`,
        text: trimmed.length > SHORT_REPLY_CHARS ? `${trimmed.slice(0, SHORT_REPLY_CHARS)}…` : trimmed,
      });
      return;
    }
    if (isShortReply(reply)) {
      setQuickReply({ id: `reply:${Date.now()}`, text: reply.trim() });
    } else {
      setChatDismissed(false);
      setAssistantPanelMode("chat");
      await openFullView("assistant");
    }
  };
  // The same for a tool started from the Orb. Consent and Floating Orb results never yank open the main window.
  useEffect(() => {
    const quick = quickTaskRef.current;
    if (!quick || !currentTask || currentTask.id === quick.before || !["completed", "failed"].includes(currentTask.status)) {
      return;
    }
    quickTaskRef.current = null;
    if (chatInSightRef.current || windowModeRef.current === "floating") {
      return;
    }
    const { summary, content } = currentTask.result ?? {};
    const text = currentTask.error ?? (typeof summary === "string" ? summary : currentTask.title);
    const short = isShortReply(text) && !(typeof content === "string" && content.length > SHORT_REPLY_CHARS);
    if (!short) {
      setAssistantPanelMode("task");
      void openFullViewRef.current("assistant");
    } else {
      setQuickReply({ id: `reply:${currentTask.id}`, text, failed: currentTask.status === "failed" });
    }
  }, [currentTask]);

  const waiting = submitting || (streamingAI && !streamingText);
  const voiceLoading = speaking && xttsChosen && xtts?.online === true && !xtts.model_loaded;
  const waitedSeconds = useElapsed(waiting || voiceLoading);
  const waitPill: PillItem[] =
    waitedSeconds === null
      ? []
      : [{ id: "wait", tone: "busy", text: waiting ? "AETHER myśli" : "Ładuję głos XTTS", detail: `${waitedSeconds} s` }];
  const quickPills: PillItem[] = [
    ...waitPill,
    // A reply is already in the conversation; a confirmation is not.
    ...(quickReply && (!chatInSight || quickReply.notice)
      ? [
          {
            id: quickReply.id,
            tone: quickReply.failed ? ("danger" as const) : ("ok" as const),
            text: quickReply.text,
            whole: true,
            ttl: quickReply.notice ? COPIED_PILL_MS : REPLY_PILL_MS,
            actions: windowMode === "floating" && !quickReply.notice ? [{ label: "Otwórz", run: () => void openChat() }] : undefined,
          },
        ]
      : []),
  ];

  // Sent through the normal router, so the vision tool asks for R2 consent like any other command.
  const handleDescribeScreen = async () => {
    if (!(await yieldFocusForVision())) {
      setCommandError(VISION_FOCUS_ERROR);
      return;
    }
    await handleSubmitCommand("Użyj narzędzia Screen Vision i opisz, co widać teraz na ekranie.");
  };

  const handleCaptureRegion = async () => {
    setCommandError(null);
    setScreenRegion(null);
    if (windowModeRef.current === "full") {
      setView("assistant");
    } else {
      await setNativeOrbPanel(0, false);
    }
    // RegionPicker checks all windows intersecting the selected rectangle against R4 directly.
    await yieldFocusForVision().catch(() => false);
    try {
      setScreenRegion(await transport.pickScreenRegion!());
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się zaznaczyć obszaru ekranu."
      );
    }
  };
  const handleReadScreenText = async () => {
    setCommandError(null);
    if (!transport.copyRegionText) {
      return;
    }
    if (windowModeRef.current === "floating") {
      await setNativeOrbPanel(0, false);
    }
    // Offline OCR uses the snipping overlay and verifies R4 for every window intersecting the chosen box.
    await yieldFocusForVision().catch(() => false);
    try {
      const { cancelled, text } = await transport.copyRegionText();
      if (!cancelled) {
        const line = text.replace(/\s+/g, " ").trim();
        setCommandNotice(`Skopiowano ${text.length} znaków: ${line.length > 80 ? `${line.slice(0, 80)}…` : line}`);
      }
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się odczytać tekstu z zaznaczonego obszaru."
      );
    }
  };

  const handlePickScreen = async () => {
    setCommandError(null);
    if (windowModeRef.current === "floating") {
      await setNativeOrbPanel(0, false);
      if (transport.pickScreenImage) {
        await yieldFocusForVision().catch(() => false);
        try {
          const captured = await transport.pickScreenImage();
          if (captured.cancelled || !captured.image_base64) {
            return;
          }
          setPickImage(captured);
          setOrbPanelRequest((prev) => ({ panel: "pick", seq: (prev?.seq ?? 0) + 1 }));
          return;
        } catch (err) {
          setCommandError(
            err instanceof ApiClientError ? err.message : "Nie udało się przechwycić obszaru ekranu."
          );
          return;
        }
      }
      setOrbPanelRequest((prev) => ({ panel: "pick", seq: (prev?.seq ?? 0) + 1 }));
      return;
    }
    setPickImage(null);
    setView("assistant");
    setPickOpen(true);
  };

  const handleVoiceNote = async () => {
    setCommandError(null);
    if (windowModeRef.current === "full") {
      setView("assistant");
    }
    try {
      await transport.startVoiceNote!();
      voiceNoteSeqRef.current += 1;
      setVoiceNoteKey(`voice-note-${voiceNoteSeqRef.current}`);
    } catch (err) {
      setCommandError(err instanceof ApiClientError ? err.message : "Nie udało się włączyć mikrofonu.");
    }
  };

  const handleAskFiles = async (question: string) => {
    if (transport.askKnowledge) {
      showTask(await transport.askKnowledge(question));
    }
  };

  const captureRegion =
    transport.pickScreenRegion && backendOnline ? () => void handleCaptureRegion() : undefined;
  const regionPanel = screenRegion && (
    <RegionPanel
      key={screenRegion.ref}
      region={screenRegion}
      transport={transport}
      onTask={showTask}
      onAgain={() => void handleCaptureRegion()}
      onDismiss={() => setScreenRegion(null)}
    />
  );

  const readScreenText =
    transport.copyRegionText && backendOnline ? () => void handleReadScreenText() : undefined;
  const voiceNotePanel = voiceNoteKey && (
    <VoiceNotePanel
      key={voiceNoteKey}
      transport={transport}
      onSubmitCommand={(command) => void handleSubmitCommand(command)}
      onSendToChat={(text) => void handleSubmitCommand(text, false, true)}
      onRecording={setNoteRecording}
      onClose={() => setVoiceNoteKey(null)}
    />
  );
  const replyActions = (reply: ConversationMessage, question: string | null, latest: boolean) => (
    <SmartChips
      reply={reply.content}
      question={question}
      latest={latest}
      transport={transport}
      busy={commandBusy}
      onAsk={(prompt) => void handleSubmitCommand(prompt, false, true)}
      onSpeak={voiceDisabled ? undefined : handleSpeak}
    />
  );
  const chatReply = !streamingAI && lastMessage?.role === "assistant" ? lastMessage : null;
  const previous = messages[messages.length - 2];
  const smartChips = chatReply && (
    <div key={chatReply.id}>{replyActions(chatReply, previous?.role === "user" ? previous.content : null, true)}</div>
  );

  const handleClearClipboardHistory = async () => {
    setSettingsError(null);
    try {
      await transport.clearClipboardHistory!();
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się wyczyścić historii schowka."
      );
    }
  };

  const orbRings = (size: number | string) => (
    <OrbRings
      transport={transport}
      audioActive={backendOnline && (speaking || voiceSessionActive || demoOrb?.state === "speaking")}
      reminders={reminders?.active ?? NO_REMINDERS}
      size={size}
    />
  );
  // Do Not Disturb hides the news; it comes back when it ends and is listed under the bell.
  const notices = dnd?.active
    ? NO_NOTICES
    : noticePills(
        dueReminders,
        systemAlerts,
        (id) => void removeReminder(id),
        (id) => void dismissAlert(id),
        (id) => void openPalette({ kind: "routines", id })
      );

  const handleApproveFromOrb = async (approvalId: string) => {
    if (
      currentTask?.pending_approval?.tool_name.startsWith("vision.") &&
      !(await yieldFocusForVision())
    ) {
      setCommandError(VISION_FOCUS_ERROR);
      return;
    }
    await handleDecideApproval(approvalId, true);
  };

  const openFullView = async (next: AppView) => {
    if (windowModeRef.current === "floating") {
      await handleToggleWindowMode("full");
    }
    setView(next);
  };

  const openFullViewRef = useRef(openFullView);
  openFullViewRef.current = openFullView;

  const openAetherSpace = () => openFullView("aetherspace");

  const openSettingsTab = (tab: SettingsTabId) => {
    if (tab === "plugins") {
      setView("plugins");
      return;
    }
    setSettingsTab(tab);
    setView("settings");
  };

  const attachFile = transport.extractDocument
    ? () => documentInputRef.current?.click()
    : undefined;
  const documentInput = (
    <input
      ref={documentInputRef}
      type="file"
      hidden
      data-testid="document-file-input"
      accept={DOCUMENT_EXTENSIONS.join(",")}
      onChange={(e) => {
        const file = e.target.files?.[0];
        e.target.value = "";
        if (file) {
          void handleOpenDocument(file);
        }
      }}
    />
  );
  const documentPanel = documentSession && (
    <DocumentPanel
      key={documentSession.key}
      intent={documentSession.intent}
      filename={documentSession.filename}
      document={documentSession.document}
      busy={documentSession.busy}
      answer={documentSession.answer}
      errorMessage={documentSession.error}
      geminiReady={isGeminiKeyConfigured}
      onAsk={(action, question) => void handleAskDocument(action, question)}
      onSpeak={voiceDisabled ? undefined : handleSpeak}
      onReadImage={
        transport.readDocumentImage && documentSession.document
          ? async () => (await transport.readDocumentImage!(documentSession.document!.document_id)).text
          : undefined
      }
      onDismiss={closeDocument}
    />
  );
  const autoSpeak = Boolean(voiceStatus?.settings.auto_speak_replies);
  const taskSummary = currentTask?.result?.summary;
  const arContext: Omit<ArContext, "transport" | "cameraOn"> = {
    backendOnline,
    statusLabel: orbLabel,
    busy: commandBusy,
    awaitingApproval: currentTask?.status === "waiting_for_approval",
    currentTask,
    lastReply:
      assistantPanelMode === "task" && typeof taskSummary === "string"
        ? taskSummary
        : streamingText || ([...messages].reverse().find((m) => m.role === "assistant")?.content ?? null),
    errorMessage: commandError ?? connectionError,
    model: aiStatus?.selected_model ?? null,
    geminiReady: isGeminiReady,
    listening: voiceSessionActive,
    voiceDisabled: voiceDisabled || voiceBusy,
    microphoneOn: Boolean(voiceStatus?.live_microphone || voiceStatus?.wake_monitor_active),
    document: documentSession && {
      filename: documentSession.filename,
      preview: documentSession.document?.preview ?? null,
      busy: documentSession.busy !== null,
      answer: documentSession.answer,
      error: documentSession.error,
    },
    onSubmitCommand: (command) => void handleSubmitCommand(command),
    onToggleListening: handleToggleVoiceSession,
    onMuteMicrophone: () => void handleMuteMicrophone(),
    onTaskStarted: showTask,
    onSummarizeDocument: () => void handleAskDocument("summarize"),
    onCloseDocument: closeDocument,
  };

  useEffect(() => {
    if (backendOnline) {
      void (transport.greet && safeOptional(transport.greet()));
    }
  }, [backendOnline, safeOptional, transport]);

  // The number next to "Wtyczki" is needed before anyone opens the list.
  const [installedExtSummary, setInstalledExtSummary] = useState<InstalledSummary | null>(null);
  const [sentinelAlert, setSentinelAlert] = useState<SentinelDetection | null>(null);
  const [pageWatcherAlert, setPageWatcherAlert] = useState<PageWatcherAlert | null>(null);
  const [extensionToOpen, setExtensionToOpen] = useState<string | null>(null);
  const extensionOpened = useCallback(() => setExtensionToOpen(null), []);
  const pluginsKnown = pluginsData !== null;
  useEffect(() => {
    if (backendOnline && !pluginsKnown) {
      void safeOptional(transport.listPlugins()).then((plugins) => {
        if (plugins) {
          setPluginsData((prev) => prev ?? plugins);
        }
      });
    }
    if (backendOnline && transport.getInstalledExtensions && installedExtSummary === null) {
      void safeOptional(transport.getInstalledExtensions()).then((res) => {
        if (res) {
          setInstalledExtSummary({
            total: res.total,
            enabled: res.enabled_count,
            enabledIds: res.extensions.filter((item) => item.enabled).map((item) => item.id),
          });
        }
      });
    }
    if (backendOnline && transport.getXPStats && xpStats === null) {
      void safeOptional(transport.getXPStats()).then((res) => {
        if (res) {
          setXpStats(res);
        }
      });
    }
  }, [backendOnline, installedExtSummary, pluginsKnown, safeOptional, transport, xpStats]);

  const openTrainer = installedExtSummary?.enabledIds.includes("cfop-trainer")
    ? () => {
        setExtensionToOpen("cfop-trainer");
        void openFullView("plugins");
      }
    : undefined;

  const sentinelEnabled = Boolean(installedExtSummary?.enabledIds.includes("room-sentinel"));
  const openSentinel = sentinelEnabled
    ? () => {
        setExtensionToOpen("room-sentinel");
        void openFullView("plugins");
      }
    : undefined;
  const sentinelWatch = sentinelEnabled && transport.waitForSentinelAlert && (
    <Suspense fallback={null}>
      <SentinelWatch transport={transport} onAlert={setSentinelAlert} />
    </Suspense>
  );
  const sentinelCard = sentinelAlert && (
    <Suspense fallback={null}>
      <SentinelAlertCard
        alert={sentinelAlert}
        onClose={() => {
          setSentinelAlert(null);
          transport.closeSentinelAlert?.(sentinelAlert.id).catch(() => setSentinelAlert(sentinelAlert));
        }}
      />
    </Suspense>
  );

  const pageWatcherEnabled = Boolean(installedExtSummary?.enabledIds.includes("page-watcher"));
  const openPageWatcher = pageWatcherEnabled
    ? () => {
        setExtensionToOpen("page-watcher");
        void openFullView("plugins");
      }
    : undefined;
  const pageWatcherWatch = pageWatcherEnabled && transport.waitForPageWatcherAlert && (
    <Suspense fallback={null}>
      <PageWatcherWatch transport={transport} onAlert={setPageWatcherAlert} />
    </Suspense>
  );
  const pageWatcherCard = pageWatcherAlert && (
    <Suspense fallback={null}>
      <PageWatcherAlertCard
        alert={pageWatcherAlert}
        onOpen={() => {
          const currentAlert = pageWatcherAlert;
          setPageWatcherAlert(null);
          transport.openPageWatcherAlert?.(currentAlert.id).then(
            (res) => {
              if (res?.task) {
                showTask(res.task);
              }
            },
            () => setPageWatcherAlert(currentAlert)
          );
        }}
        onClose={() => {
          const currentAlert = pageWatcherAlert;
          setPageWatcherAlert(null);
          transport.closePageWatcherAlert?.(currentAlert.id).catch(() => setPageWatcherAlert(currentAlert));
        }}
      />
    </Suspense>
  );
  const activeAlertCard = pageWatcherCard ?? sentinelCard;

  // Bars beside the floating Orb: the last command first, then a warning about the computer.
  const countdowns = [...(reminders?.active ?? NO_REMINDERS), ...(reminders?.paused ?? NO_REMINDERS)];
  const orbital: OrbitalRequest[] = [];
  if (desktopSettings?.orb_context_bars_enabled ?? true) {
    if (currentTask?.orbital_widget) {
      orbital.push({ key: `${currentTask.id}:${currentTask.orbital_widget.kind}`, widget: currentTask.orbital_widget });
    }
    for (const alert of dnd?.active ? [] : systemAlerts) {
      if (alert.orbital_widget) {
        orbital.push({ key: `alert:${alert.id}`, widget: alert.orbital_widget });
      }
    }
  }

  const widgetOn = Boolean(desktopSettings?.orb_widget_enabled && transport.getOrbWidget);

  const eyesEnabled = desktopSettings?.orb_eyes_enabled ?? true;

  const stopOutput = speaking
    ? () => void handleInterruptVoice()
    : streamingAI
      ? () => streamAbortRef.current?.abort()
      : undefined;
  const handleDropFolder = (folderName: string, action: FolderDropAction) => {
    const standard = standardFolderLabel(folderName);
    if (action === "index") {
      setHistorySection("files");
      void openFullView("activity");
      return;
    }
    if (standard) {
      const cmd =
        action === "organize"
          ? `uporządkuj folder ${standard}`
          : `co zajmuje najwięcej miejsca w ${standard}`;
      void (windowModeRef.current === "floating" ? handleQuickCommand(cmd) : handleSubmitCommand(cmd));
      return;
    }
    setCommandNotice(`Rozpoznano folder „${folderName}”. Wskaż go w Ustawienia → Pamięć i Playbooki lub wpisz polecenie.`);
  };

  const dropZone = transport.extractDocument && (
    <FileDropZone
      direct={windowMode === "floating"}
      onActive={setDropActive}
      onFolder={handleDropFolder}
      onFile={(file, intent) => {
        if (intent === "index") {
          setHistorySection("files");
          setView("activity");
        } else {
          void handleOpenDocument(file, intent);
        }
      }}
    />
  );

  const contextPanel = (close?: () => void) =>
    contextView && (
      <Suspense fallback={<p role="status">Wczytuję…</p>}>
        <QuickContextBubble
          view={contextView}
          task={contextTask}
          deciding={decidingApproval}
          onAction={(action) => void runContextAction(action)}
          onApprove={(id) => void handleDecideApproval(id, true)}
          onDeny={(id) => void handleDecideApproval(id, false)}
          onBack={() => void runQuickContext()}
          onOpen={openContextResult}
          onClose={() => {
            setContextView(null);
            close?.();
          }}
        />
      </Suspense>
    );

  if (windowMode === "floating") {
    return (
      <main className="flex min-h-screen items-center justify-center text-fg">
        {documentInput}
        {dropZone}
        {sentinelWatch}
        {pageWatcherWatch}
        <Suspense fallback={null}>
        <FloatingGlassOrb
          state={shownOrbState}
          label={shownOrbState === "thinking" && submitting ? "Analizuję polecenie…" : orbLabel}
          currentTask={showTaskInHud || isTaskActive(currentTask) ? currentTask : null}
          disabled={!backendOnline || streamingAI || isTaskActive(currentTask)}
          submitting={submitting}
          decidingApproval={decidingApproval}
          replyText={floatingReply}
          errorMessage={orbError}
          noticeMessage={commandNotice}
          transport={transport}
          commandHistory={commandHistory}
          draft={drafts.quick}
          onStop={stopOutput}
          waiting={waiting}
          feeling={feeling}
          onBoop={handleBoop}
          onOpenPlugins={() => void openFullView("plugins")}
          orbital={orbital}
          timers={countdowns}
          onPauseTimer={transport.pauseReminder ? (id, paused) => void pauseReminder(id, paused) : undefined}
          onCancelTimer={(id) => void removeReminder(id)}
          onOrbitalTask={showTask}
          helpPanel={
            <Suspense fallback={<p role="status">Wczytuję…</p>}>
              <HelpSheet />
            </Suspense>
          }
          rings={orbRings}
          focus={orbConditions.focus}
          music={orbConditions.music}
          sleepy={sleepyIdle}
          offline={!backendOnline}
          eyesEnabled={eyesEnabled}
          onOpenSettings={() => void openFullView("settings")}
          panelRequest={orbPanelRequest}
          onCaptureRegion={captureRegion}
          onReadScreenText={readScreenText}
          onVoiceNote={transport.startVoiceNote ? () => void handleVoiceNote() : undefined}
          holdOpen={noteRecording}
          notificationsPanel={
            transport.getNotifications ? <NotificationsPanel transport={transport} onChange={handleNotifications} /> : null
          }
          unreadCount={unread}
          widgetEnabled={widgetOn}
          onToggleWidget={
            transport.getOrbWidget
              ? () => void handleUpdateDesktopSettings({ orb_widget_enabled: !widgetOn })
              : undefined
          }
          renderWidgetPill={
            widgetOn
              ? (open) => (
                  <NowPlayingPill
                    transport={transport}
                    onPlaying={setMusicPlaying}
                    onOpen={open}
                    className="absolute bottom-0.5 left-1/2 max-w-[168px] -translate-x-1/2"
                  />
                )
              : null
          }
          widgetPanel={
            widgetOn ? (
              <OrbWidgetPanel
                transport={transport}
                reminders={reminders?.active ?? NO_REMINDERS}
                onDnd={setDndStatus}
                onHide={() => void handleUpdateDesktopSettings({ orb_widget_enabled: false })}
              />
            ) : null
          }
          chips={assistantPanelMode === "chat" ? smartChips : null}
          onOpenPalette={() => void openPalette({ kind: "search" })}
          clipboardHistoryPanel={
            desktopSettings?.clipboard_history_enabled && transport.getClipboardHistory ? (
              <ClipboardHistoryList transport={transport} onTask={showTask} />
            ) : null
          }
          commandBarSignal={commandBarSignal}
          listening={voiceSessionActive}
          voiceDisabled={voiceDisabled || voiceBusy}
          visionDisabled={!backendOnline || submitting || streamingAI || isTaskActive(currentTask)}
          microphone={microphone}
          microphoneShortcut={desktopSettings?.mic_shortcut ?? DEFAULT_MIC_KEYS}
          microphoneNotice={microphoneNotice}
          onToggleMicrophone={toggleMicrophone}
          onQuickContext={transport.quickContext && backendOnline ? () => void runQuickContext() : undefined}
          contextPanel={contextPanel}
          clipboardPanel={
            clipboardOffer ? (
              <ClipboardQuickActionsBar
                preview={clipboardOffer.preview}
                charCount={clipboardOffer.charCount}
                busyAction={clipboardBusyAction}
                errorMessage={clipboardError}
                onRunAction={(action) => void handleRunClipboardQuickAction(action)}
                onDismiss={() => setClipboardOffer(null)}
              />
            ) : null
          }
          timersPanel={
            transport.getReminders ? (
              <RemindersPanel
                reminders={reminders}
                onRemove={(id) => void removeReminder(id)}
                onPause={transport.pauseReminder ? (id, paused) => void pauseReminder(id, paused) : undefined}
              />
            ) : null
          }
          timerCount={reminders?.active.length ?? 0}
          notices={[...quickPills, ...notices]}
          standby={voiceStatus?.standby?.enabled ?? null}
          onToggleStandby={transport.setStandby ? () => void handleToggleStandby() : undefined}
          documentPanel={
            (voiceNotePanel || regionPanel || documentPanel) && (
              <>
                {voiceNotePanel}
                {regionPanel}
                {documentPanel}
              </>
            )
          }
          documentKey={[voiceNoteKey, screenRegion?.ref, documentSession?.key].filter(Boolean).join() || null}
          dropActive={dropActive}
          speaking={speaking}
          liveCaptionsEnabled={desktopSettings?.orb_live_captions_enabled ?? true}
          liveCaptionText={voiceStatus?.current_spoken_text || voiceStatus?.last_spoken_text || browserSpokenText}
          autoSpeak={autoSpeak}
          onToggleAutoSpeak={
            voiceStatus && !voiceDisabled
              ? () => void handleUpdateVoiceSettings({ auto_speak_replies: !autoSpeak })
              : undefined
          }
          onSpeak={voiceDisabled ? undefined : handleSpeak}
          onNewConversation={() => void handleNewConversation()}
          onAttachFile={attachFile}
          onSubmitCommand={(command) => void handleQuickCommand(command)}
          onCopyAnswer={copyAnswer}
          onExpandFullPanel={() => void openChat()}
          onOpenAetherSpace={ENABLE_AETHER_SPACE ? () => void openAetherSpace() : undefined}
          onPickScreen={() => void handlePickScreen()}
          onAskDocs={(question) => void handleAskFiles(question)}
          onOpenHud={() => void openFullView("hud")}
          onOpenAudit={() => void openFullView("audit")}
          onOpenVault={() => void openFullView("vault")}
          onOpenBriefing={() => void handleQuickCommand("/briefing")}
          onOpenAutomation={() => {
            setSettingsTab("automation");
            void openFullView("settings");
          }}
          onOpenTrainer={openTrainer}
          onOpenSentinel={openSentinel}
          onOpenPageWatcher={openPageWatcher}
          alertCard={activeAlertCard}
          pickPanel={
            <Suspense fallback={<p role="status">Wczytuję…</p>}>
              <ColorPickerPanel
                transport={transport}
                initialImage={pickImage}
                compact
                onExpandFull={() => {
                  setPickOpen(true);
                  void openFullView("assistant");
                }}
                onClose={() => {
                  setPickImage(null);
                  setOrbPanelRequest(null);
                }}
              />
            </Suspense>
          }
          scratchpadPanel={
            <Suspense fallback={<p role="status">Wczytuję…</p>}>
              <ScratchpadPanel
                transport={transport}
                initialAppend={scratchpadAppend}
                onSendToChat={(text) => {
                  drafts.quick.set(text);
                  setScratchpadAppend(null);
                  setOrbPanelRequest((prev) => ({ panel: "bar", seq: (prev?.seq ?? 0) + 1 }));
                }}
                onClose={() => {
                  setScratchpadAppend(null);
                  setOrbPanelRequest(null);
                }}
              />
            </Suspense>
          }
          onActivity={wakeOrbActivity}
          onTrustR2Tool={(toolName) => void handleStartTrustedSession(15, [toolName])}
          onTriggerKillSwitch={() => void handleTriggerKillSwitch()}
          onToggleListening={handleToggleVoiceSession}
          onDescribeScreen={() => void handleDescribeScreen()}
          onHideToTray={isTauriRuntime() ? () => void hideNativeToTray() : undefined}
          onCancelTask={(id) => void handleCancelTask(id)}
          onApprove={(approvalId) => void handleApproveFromOrb(approvalId)}
          onDeny={(approvalId) => void handleDecideApproval(approvalId, false)}
        />
        </Suspense>
      </main>
    );
  }

  const hasContent = showTaskInHud || showChatInHud || demo !== null;
  const openTask = () => {
    setAssistantPanelMode("task");
    setView("assistant");
  };
  const taskOnScreen = view === "assistant" && showTaskInHud;
  const ownNews: PillItem[] = [
    ...quickPills,
    // In the conversation these two are shown above the command field.
    ...(commandError && !chatInSight
      ? [{ id: `error:${commandError}`, tone: "danger" as const, urgent: true, text: commandError, whole: true, ttl: REPLY_PILL_MS }]
      : []),
    ...(commandNotice && !commandError && !chatInSight
      ? [{ id: `notice:${commandNotice}`, tone: "ok" as const, text: commandNotice, whole: true, ttl: REPLY_PILL_MS }]
      : []),
  ];
  const mainPills: PillItem[] = [
    ...ownNews,
    ...(currentTask && isTaskActive(currentTask)
      ? [
          {
            id: `task:${currentTask.pending_approval?.id ?? currentTask.id}`,
            tone: currentTask.pending_approval ? ("warn" as const) : ("busy" as const),
            text: currentTask.pending_approval ? `Zgoda: ${currentTask.title}` : currentTask.title,
            detail: currentTask.pending_approval
              ? undefined
              : `${currentTask.progress.completed_steps}/${currentTask.progress.total_steps}`,
            actions: taskOnScreen ? [] : [{ label: "Otwórz", run: openTask }],
          },
          ...notices,
        ]
      : notices),
  ];
  // Without the remarks in brackets, e.g. "Marek (Neural — naturalny)".
  const voiceName = voiceInUse?.name.split(" (")[0] ?? "głos domyślny";
  const railStatus: RailStatus = !backendOnline
    ? { label: "Offline", tone: "danger", title: "Brak połączenia z lokalnym backendem" }
    : !xttsChosen
      ? { label: "Gotowy", tone: "ok", title: `Backend działa · głos: ${voiceName}` }
      : !xtts
        ? { label: "Gotowy", tone: "info", title: "Sprawdzam serwer Twojego klona głosu" }
        : !xtts.online
          ? {
              label: "Zastępczy",
              tone: "warn",
              title: "Serwer XTTS-v2 jest wyłączony, więc czyta zapasowy głos lokalny. Uruchom start_voice_server.ps1",
            }
          : !xtts.model_loaded
            ? { label: "XTTS ładuje się", tone: "info", title: "Serwer klona ładuje model, zwykle do minuty" }
            : {
                label: xtts.device ? `XTTS ${xtts.device.toUpperCase()}` : "XTTS",
                tone: "ok",
                title: `Mówi Twój lokalny klon głosu (XTTS-v2${xtts.device ? `, ${xtts.device.toUpperCase()}` : ""})`,
              };

  // AetherSpace needs the whole window for the camera.
  const dockAllowed = view !== "aetherspace";
  const docked = dockAllowed && !narrow;
  const drawerOpen = dockAllowed && narrow && orbDrawerOpen;
  const side = desktopSettings?.orb_panel_side ?? "right";
  const fromDock = (run: () => void) => () => {
    setOrbDrawerOpen(false);
    run();
  };
  // Without the Orb the news needs room of its own, so what is already on screen is left out.
  const sparePills = taskOnScreen ? [...ownNews, ...notices] : mainPills;
  const orbActions: QuickAction[] = [
    {
      label: "Notatka głosowa",
      icon: <MicIcon />,
      run: fromDock(() => void handleVoiceNote()),
      hidden: !transport.startVoiceNote,
      disabled: voiceDisabled || voiceBusy,
    },
    {
      label: "Color Picker (/pick)",
      icon: <ScanTextIcon />,
      run: fromDock(() => {
        playUiSound("clickAction");
        setView("assistant");
        setPickOpen(true);
      }),
    },
    {
      label: "Karteczka (/karteczka)",
      icon: <ClipboardIcon />,
      run: fromDock(() => {
        playUiSound("clickAction");
        setScratchpadAppend(null);
        setScratchpadOpen((prev) => !prev);
      }),
    },
    {
      label: "Dźwięki skupienia",
      icon: <SpeakerIcon />,
      run: fromDock(() => {
        playUiSound("clickAction");
        setAmbientOpen((prev) => !prev);
      }),
    },
    { label: "Szukaj (Ctrl+K)", icon: <CommandIcon />, run: fromDock(() => void openPalette({ kind: "search" })) },
    { label: "Wtyczki", icon: <PlugIcon />, run: fromDock(() => setView("plugins")) },
    { label: "Ustawienia", icon: <GearIcon />, run: fromDock(() => setView("settings")) },
  ];
  const orbDock = (docked || drawerOpen) && (
    <OrbDock
      side={side}
      state={shownOrbState}
      label={orbLabel}
      rings={orbRings}
      eyes={eyesEnabled ? { feeling } : null}
      conditions={orbConditions}
      errorMessage={orbError}
      offline={!backendOnline}
      coinflip={coinflip}
      pills={mainPills}
      timers={reminders?.active}
      onCancelTimer={(id) => void removeReminder(id)}
      playing={
        speaking && !demoLive ? (
          <PlayingPill
            text={!xttsChosen ? `Czyta: ${voiceName}` : xtts?.online === false ? "Czyta głos zastępczy" : `XTTS-v2 — ${voiceName}`}
            buttonLabel="Przerwij mowę"
            icon={<StopIcon />}
            onButton={() => void handleInterruptVoice()}
            className="max-w-[230px]"
          />
        ) : (
          widgetOn && <NowPlayingPill transport={transport} onPlaying={setMusicPlaying} className="max-w-[230px]" />
        )
      }
      bar={{
        draft: drafts.quick,
        history: commandHistory,
        actions: orbActions,
        disabled: !backendOnline || commandBusy,
        clearOnly: demoLive,
        waiting,
        onStop: stopOutput,
        transport,
        onSubmit: (command) => void handleQuickCommand(command),
        onCopyAnswer: (value) => void copyAnswer(value),
      }}
      onOpenChat={fromDock(() => void openChat())}
      onBoop={handleBoop}
      onBarToggle={(open) => {
        if (open) playUiSound("openBar");
      }}
      onClose={drawerOpen ? () => setOrbDrawerOpen(false) : undefined}
    />
  );

  return (
    <div className="aether-backdrop relative flex h-screen overflow-hidden text-fg">
      {documentInput}
      {dropZone}
      <UndoPill />
      {helpOpen && (
        <Suspense fallback={null}>
          <HelpSheet onClose={() => setHelpOpen(false)} />
        </Suspense>
      )}
      <NavRail
        view={view}
        plugins={pluginsData?.plugins ?? null}
        installedExtensionsCount={installedExtSummary?.total}
        enabledExtensionsCount={installedExtSummary?.enabled}
        status={railStatus}
        onNavigate={(next) => setView(next)}
      />

      <div className={`relative flex min-w-0 flex-1 flex-col ${side === "left" ? "order-last" : ""}`}>
      <AppHeader
        view={view}
        dnd={dnd}
        eyesEnabled={eyesEnabled}
        orbLook={docked || drawerOpen ? undefined : orbLook}
        orbOpen={drawerOpen}
        personaMode={aiStatus?.persona_mode}
        xpStats={xpStats}
        scratchpadOpen={scratchpadOpen}
        ambientOpen={ambientOpen}
        ambientPlaying={ambientPlaying}
        timers={reminders?.active}
        onOpenTimers={() => void openFullView(transport.getHud ? "hud" : "assistant")}
        onSelectPersonaMode={(next: PersonaMode) => {
          playUiSound("clickAction");
          void handleUpdateAIConfig({ persona_mode: next });
        }}
        onToggleScratchpad={() => {
          playUiSound("clickAction");
          setScratchpadAppend(null);
          setScratchpadOpen((prev) => !prev);
        }}
        onToggleAmbient={() => {
          playUiSound("clickAction");
          setAmbientOpen((prev) => !prev);
        }}
        onNavigate={(next) => setView(next)}
        onOpenPalette={() => void openPalette({ kind: "search" })}
        onFloatingOrb={() => void handleToggleWindowMode("floating")}
        onToggleEyes={
          desktopSettings
            ? () => void handleUpdateDesktopSettings({ orb_eyes_enabled: !eyesEnabled })
            : undefined
        }
        onToggleDnd={
          transport.setDnd && backendOnline
            ? () =>
                void safeOptional(transport.setDnd!(!dnd?.manual)).then((next) => {
                  if (next) {
                    setDndStatus(next);
                  }
                })
            : undefined
        }
        onNewChat={view === "assistant" && showChatInHud ? () => void handleNewConversation() : undefined}
        onHideChat={view === "assistant" && showChatInHud ? () => setChatDismissed(true) : undefined}
        onToggleOrb={dockAllowed && narrow ? () => setOrbDrawerOpen((prev) => !prev) : undefined}
        bell={
          transport.getNotifications &&
          backendOnline && (
            <NotificationBell transport={transport} unread={unread} dnd={dnd} onChange={handleNotifications} />
          )
        }
      />

      {permissionsStatus?.trusted_session && (
        <div
          data-testid="trusted-session-banner"
          className="border-b border-ok/35 bg-ok/10 px-4 py-2 text-xs text-ok-text"
        >
          <div className="mx-auto flex w-full max-w-4xl flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11px] tabular-nums">
              Sesja zaufana aktywna ({Math.ceil(permissionsStatus.trusted_session.remaining_seconds / 60)} min) · Narzędzia:{" "}
              <strong>{permissionsStatus.trusted_session.allowed_tools.join(", ")}</strong>
            </span>
            <button
              type="button"
              disabled={updatingPermissions}
              onClick={() => void handleRevokeTrustedSession()}
              className="rounded-lg border border-ok/50 bg-canvas px-2.5 py-1 text-[11px] font-semibold text-fg lit-ring-danger/70"
            >
              Zakończ sesję zaufaną
            </button>
          </div>
        </div>
      )}

      {!orbDock && sparePills.length > 0 && (
        <div className="relative z-20 flex shrink-0 justify-end px-4 pt-3">
          <PillStack items={sparePills} />
        </div>
      )}

      {sentinelWatch}
      {pageWatcherWatch}
      {activeAlertCard && <div className="fixed right-0 bottom-4 z-40">{activeAlertCard}</div>}

      {contextView && (
        <div className="aether-tile-enter absolute top-16 right-4 z-30 w-80 rounded-2xl border border-edge bg-solid p-3">
          {contextPanel()}
        </div>
      )}

      {(scratchpadOpen || ambientOpen) && (
        <Suspense fallback={null}>
          <div className="relative z-20 mx-auto flex w-full max-w-[clamp(42rem,72%,64rem)] flex-col items-end gap-2 px-4 pt-3">
            {scratchpadOpen && (
              <ScratchpadPanel
                transport={transport}
                initialAppend={scratchpadAppend}
                onSendToChat={(text) => {
                  drafts.composer.set(text);
                  setScratchpadAppend(null);
                  setScratchpadOpen(false);
                  setView("assistant");
                  setComposerFocus((prev) => prev + 1);
                }}
                onClose={() => {
                  setScratchpadAppend(null);
                  setScratchpadOpen(false);
                }}
              />
            )}
            {ambientOpen && <AmbientAudioPopover onClose={() => setAmbientOpen(false)} />}
          </div>
        </Suspense>
      )}

      {palette && (
        <Suspense fallback={null}>
        <CommandPalette
          transport={transport}
          initialView={palette}
          busy={commandBusy}
          onClose={closePalette}
          onNavigate={(next) => (next === "aetherspace" ? void openAetherSpace() : setView(next))}
          onOpenSettings={openSettingsTab}
          onOpenHistory={() => {
            setView("activity");
          }}
          onNewConversation={() => {
            setView("assistant");
            void handleNewConversation();
          }}
          onOpenConversation={(opened) => {
            handleOpenConversation(opened);
          }}
          onSearchMemory={(query) => {
            openSettingsTab("memory");
            void handleFilterMemory(undefined, query);
          }}
          onCaptureRegion={captureRegion}
          onOpenTrainer={openTrainer}
          onOpenSentinel={openSentinel}
          onOpenPageWatcher={openPageWatcher}
          onTask={(task) => {
            showTask(task);
            setView("assistant");
          }}
          onSubmitCommand={(command) => {
            if (commandBusy) {
              setCommandError("Poprzednie polecenie jeszcze trwa. Spróbuj, gdy się skończy.");
            } else {
              void handleSubmitCommand(command);
            }
            setView("assistant");
          }}
          onSpeak={handleSpeak}
          onCopyAnswer={copyAnswer}
        />
        </Suspense>
      )}

      <main className="flex min-h-0 flex-1 flex-col">
        <Suspense fallback={<p role="status">Wczytuję…</p>}>
        {view === "assistant" && (
          <>
          <div ref={scrollRef} data-testid="chat-scroll" className="aether-fade-y min-h-0 flex-1 overflow-y-auto px-4">
          <div className={`mx-auto flex w-full max-w-[clamp(42rem,72%,64rem)] flex-col items-center gap-6 py-6 ${hasContent ? "" : "min-h-full justify-center"}`}>
            {sessionRecovery?.recoverable_task && (
              <SessionRecoveryCard
                task={sessionRecovery.recoverable_task}
                environmentCheck={sessionRecovery.environment_check}
                busy={handlingRecovery}
                onResume={(id) => void handleResumeRecoveredTask(id)}
                onDismiss={(id) => void handleDismissRecoveredTask(id)}
              />
            )}

            <OrbHudStage
              greeting={
                <div className="aether-tile-enter space-y-1.5 text-center">
                  <h1 className="text-xl font-semibold tracking-tight">{greeting()}</h1>
                  <p className="text-sm text-muted">W czym mogę dziś pomóc?</p>
                </div>
              }
              pluginFactoryTile={
                pendingPluginCandidates.length > 0 ? (
                  <PluginFactoryCard
                    variant="hud"
                    candidatesData={pluginCandidatesData}
                    generating={generatingPlugin}
                    actionCandidateId={pluginFactoryActionId}
                    geminiConfigured={isGeminiKeyConfigured}
                    errorMessage={pluginFactoryError}
                    onInstall={handleInstallPluginCandidate}
                    onReject={handleRejectPluginCandidate}
                    onOpenSettings={() => openSettingsTab("plugins")}
                  />
                ) : null
              }
              taskTile={
                showTaskInHud && currentTask ? (
                  <TaskTile
                    task={currentTask}
                    pausing={pausing}
                    resuming={resuming}
                    cancelling={cancelling}
                    decidingApproval={decidingApproval}
                    onPause={(id) => void handlePauseTask(id)}
                    onResume={(id) => void handleResumeTask(id)}
                    onCancel={(id) => void handleCancelTask(id)}
                    onApprove={(approvalId) => void handleDecideApproval(approvalId, true)}
                    onDeny={(approvalId) => void handleDecideApproval(approvalId, false)}
                    onSpeak={voiceDisabled ? undefined : handleSpeak}
                  />
                ) : null
              }
              chatTile={
                showChatInHud || demoStage ? (
                  <>
                  {showChatInHud && <AssistantResponseCard
                    messages={messages}
                    streamingText={streamingText}
                    streaming={streamingAI}
                    aiStatus={aiStatus}
                    activeModel={streamModel}
                    streamWarning={streamWarning}
                    renderActions={replyActions}
                    onEdit={handleEditMessage}
                  />}
                  {demoStage && <div className={showChatInHud ? "pt-6" : ""}>{demoStage}</div>}
                  </>
                ) : null
              }
            />

            {connectionError && (
              <div
                role="alert"
                className="flex w-full items-center justify-between gap-3 rounded-xl bg-danger/10 px-4 py-3 text-xs text-danger-text"
              >
                <span>{connectionError}</span>
                <button
                  type="button"
                  onClick={() => void refreshCore()}
                  className="rounded-lg shrink-0 border border-edge bg-canvas px-3 py-1 text-[11px] font-semibold text-fg lit-ring-accent-soft/70"
                >
                  Połącz ponownie
                </button>
              </div>
            )}

            {voiceStatus?.session_active && (
              <VoiceSessionBar
                voiceStatus={voiceStatus}
                busy={voiceBusy}
                browserSttSupported={browserSttSupported}
                onInterrupt={() => void handleInterruptVoice()}
                onStopSession={() => void handleStopVoiceSession()}
              />
            )}

            {voiceNotePanel && <div className="w-full">{voiceNotePanel}</div>}

            {pickOpen && (
              <div className="w-full">
                <ColorPickerPanel
                  transport={transport}
                  initialImage={pickImage}
                  onClose={() => {
                    setPickImage(null);
                    setPickOpen(false);
                  }}
                />
              </div>
            )}

            {regionPanel && <div className="w-full">{regionPanel}</div>}

            {documentPanel && <div className="w-full">{documentPanel}</div>}

            {clipboardOffer && (
              <ClipboardQuickActionsBar
                preview={clipboardOffer.preview}
                charCount={clipboardOffer.charCount}
                busyAction={clipboardBusyAction}
                errorMessage={clipboardError}
                onRunAction={(action) => void handleRunClipboardQuickAction(action)}
                onDismiss={() => setClipboardOffer(null)}
              />
            )}

            {visionResult && (
              <VisionObservationCard
                result={visionResult}
                busy={visionBusy}
                onAnalyze={(opts) => void handleAnalyzeVision(opts)}
                onDismiss={() => setVisionResult(null)}
              />
            )}

            {countdowns.length > 0 && (
              <div className="aether-card w-full bg-surface p-4">
                <RemindersPanel
                reminders={reminders}
                onRemove={(id) => void removeReminder(id)}
                onPause={transport.pauseReminder ? (id, paused) => void pauseReminder(id, paused) : undefined}
              />
              </div>
            )}

            {((messages.length > 0 && !showChatInHud) ||
              (currentTask !== null && !showTaskInHud)) && (
              <div className="flex flex-wrap items-center justify-center gap-2 text-[11px]">
                {messages.length > 0 && !showChatInHud && (
                  <button
                    type="button"
                    data-testid="reopen-chat-btn"
                    onClick={handleOpenChatHud}
                    className="rounded-full border border-edge px-3 py-1 text-muted lit-tint/4 lit-ring-edge-strong hover:text-fg"
                  >
                    Pokaż rozmowę ({messages.length})
                  </button>
                )}
                {currentTask !== null && !showTaskInHud && (
                  <button
                    type="button"
                    data-testid="reopen-task-btn"
                    onClick={() => setAssistantPanelMode("task")}
                    className="rounded-full border border-edge px-3 py-1 text-muted lit-tint/4 lit-ring-edge-strong hover:text-fg"
                  >
                    Pokaż ostatnie zadanie
                  </button>
                )}
              </div>
            )}

          </div>
          </div>
          <div className="shrink-0 px-4 pt-2 pb-3">
          <div className="mx-auto flex w-full max-w-[clamp(42rem,72%,64rem)] flex-col items-center gap-2">
            {speaking && !voiceSessionActive && !demoLive && (
              <button
                type="button"
                data-testid="stop-speaking-btn"
                title="Przerwij czytanie (Esc)"
                onClick={() => void handleInterruptVoice()}
                className="flex items-center gap-1.5 rounded-full border border-edge bg-menu px-3 py-1.5 text-xs lit-tint/4 lit-ring-edge-strong"
              >
                <StopIcon /> Przerwij czytanie
              </button>
            )}

            <CommandInput
              onSubmit={async (command) => void (await handleSubmitCommand(command))}
              onSubmitLive={(command, interactive) => void startDemo(demoRequest(command, interactive ? "interactive" : "full"))}
              onAttachFile={attachFile}
              searchFiles={searchFiles}
              onToggleSearchFiles={transport.askKnowledge ? () => setSearchFiles((prev) => !prev) : undefined}
              disabled={
                !backendOnline ||
                isTaskActive(currentTask) ||
                currentTask?.status === "paused" ||
                streamingAI ||
                demoLive
              }
              submitting={submitting}
              clearOnly={demoLive}
              onStop={demoLive ? endDemo : streamingAI ? () => streamAbortRef.current?.abort() : undefined}
              waiting={waiting}
              draft={drafts.composer}
              inputRef={composerRef}
              showStarters={!hasContent}
              canAskDocs={Boolean(transport.askKnowledge)}
              onReadScreenText={readScreenText}
              onVoiceNote={transport.startVoiceNote ? () => void handleVoiceNote() : undefined}
              onOpenAISettings={() => openSettingsTab("ai")}
              commandHistory={commandHistory}
              errorMessage={commandError}
              noticeMessage={microphoneNotice ?? commandNotice}
              microphone={microphone}
              microphoneShortcut={desktopSettings?.mic_shortcut ?? DEFAULT_MIC_KEYS}
              onToggleMicrophone={toggleMicrophone}
              transport={transport}
              geminiReady={isGeminiReady}
              geminiModel={aiStatus?.selected_model ?? aiStatus?.configured_model ?? null}
              voiceSessionActive={voiceSessionActive}
              voiceBusy={voiceBusy}
              voiceDisabled={voiceDisabled}
              voiceShortcut={voiceStatus?.settings.push_to_talk_shortcut ?? "Ctrl+Shift+Space"}
              onToggleVoiceSession={handleToggleVoiceSession}
              visionBusy={visionBusy}
              visionDisabled={!backendOnline}
              onAnalyzeScreen={() => void handleAnalyzeVision({ mode: "general" })}
            />
          </div>
          </div>
          </>
        )}

        {ENABLE_AETHER_SPACE && view === "aetherspace" && (
          <AetherSpace
            transport={transport}
            storeRef={arStoreRef}
            context={arContext}
            onTriggerKillSwitch={() => void handleTriggerKillSwitch()}
          />
        )}

        {view === "activity" && (
          <HistoryView
            initial={historySection}
            conversations={
              transport.listConversations && (
                <ConversationHistory
                  transport={transport}
                  busy={streamingAI || submitting}
                  onOpened={handleOpenConversation}
                  onCurrentDeleted={() => {
                    setMessages([]);
                    resetChatView();
                  }}
                  onCurrentRestored={(restored) => setMessages(restored.messages)}
                />
              )
            }
            files={transport.getKnowledge && <KnowledgeCard transport={transport} />}
            activity={
                <ActivityView
                  tasks={activityTasks}
                  securityEvents={securityEvents}
                  loading={activityLoading}
                  errorMessage={activityError}
                  activeFilter={activityFilter}
                  onFilterChange={setActivityFilter}
                  onRefresh={() => void loadActivity(activityFilter)}
                />
            }
          />
        )}

        {view === "plugins" && (
          <ExtensionsView
            transport={transport}
            pluginsData={pluginsData}
            pluginCandidatesData={pluginCandidatesData}
            updatingPlugins={updatingPlugins}
            loadingPluginCandidates={loadingPluginCandidates}
            generatingPlugin={generatingPlugin}
            pluginFactoryActionId={pluginFactoryActionId}
            pluginFactoryError={pluginFactoryError}
            pluginFactoryFeedback={pluginFactoryFeedback}
            geminiConfigured={Boolean(aiStatus?.api_key_configured)}
            onTaskStarted={(task) => {
              showTask(task);
              setView("assistant");
            }}
            onSendToChat={(prompt) => {
              drafts.composer.set(prompt);
              setView("assistant");
              setComposerFocus((prev) => prev + 1);
            }}
            onXPAwarded={(source) => void awardXP(source)}
            xpStats={xpStats}
            onXPChanged={setXpStats}
            orbStyle={orbStyle}
            onOrbStyle={({ skin, eyes }) =>
              setDesktopSettings((prev) => prev && { ...prev, orb_skin: skin, orb_eye_style: eyes })
            }
            onOpenSettingsTab={(tabId) => {
              setSettingsTab(tabId);
              setView("settings");
            }}
            onOpenAetherSpace={ENABLE_AETHER_SPACE ? () => void openAetherSpace() : undefined}
            onExtensionsChanged={setInstalledExtSummary}
            openExtensionId={extensionToOpen}
            onExtensionOpened={extensionOpened}
            onPreparePlugin={handlePreparePlugin}
            onAcceptAndEnablePlugin={handleAcceptAndEnablePlugin}
            onRefreshPlugins={handleRefreshPlugins}
            onValidatePlugin={handleValidatePlugin}
            onTestPlugin={handleTestPlugin}
            onAcceptPlugin={handleAcceptPlugin}
            onEnablePlugin={handleEnablePlugin}
            onDisablePlugin={handleDisablePlugin}
            onRevokePlugin={handleRevokePlugin}
            onRefreshPluginCandidates={loadPluginCandidates}
            onGeneratePluginCandidate={handleGeneratePluginCandidate}
            onInstallPluginCandidate={handleInstallPluginCandidate}
            onRejectPluginCandidate={handleRejectPluginCandidate}
          />
        )}

        {view === "hud" && transport.getHud && (
          <HudView transport={transport} onToggleMicrophone={toggleMicrophone && (() => setMicrophoneMuted())} />
        )}

        {view === "audit" && transport.getAudit && (
          <AuditView
            transport={transport}
            onTask={(task) => {
              showTask(task);
              setView("assistant");
            }}
          />
        )}

        {view === "vault" && transport.getVault && (
          <VaultView
            transport={transport}
            initialQuery={vaultQuery}
            onTask={(task) => {
              showTask(task);
              setView("assistant");
            }}
          />
        )}

        {view === "settings" && (
          <SettingsView
            onOpenAudit={transport.getAudit ? () => setView("audit") : undefined}
            transport={transport}
            reminders={reminders}
            onRemoveReminder={(id) => void removeReminder(id)}
            onTaskStarted={(task) => {
              showTask(task);
              setView("assistant");
            }}
            onVoiceStatus={setVoiceStatus}
            onCaptureRegion={captureRegion}
            onClearClipboardHistory={
              transport.clearClipboardHistory ? handleClearClipboardHistory : undefined
            }
            onImported={() => {
              setDesktopSettings(null);
              void loadSettings();
            }}
            onPreparePlugin={handlePreparePlugin}
            onAcceptAndEnablePlugin={handleAcceptAndEnablePlugin}
            onVoicesChanged={refreshVoice}
            activeTab={settingsTab}
            onSelectTab={setSettingsTab}
            aiUsage={aiUsage}
            speaking={speaking}
            onEnterFloatingOrb={() => void handleToggleWindowMode("floating")}
            onResetOrbPosition={
              isTauriRuntime() ? () => void resetNativeOrbPosition() : undefined
            }
            onTriggerKillSwitch={() => void handleTriggerKillSwitch()}
            status={statusData}
            diagnostics={diagnosticsData}
            aiStatus={aiStatus}
            desktopSettings={desktopSettings}
            aetherSpaceStatus={aetherSpaceStatus}
            handSteeringStatus={handSteeringStatus}
            voiceStatus={voiceStatus}
            visionStatus={visionStatus}
            pluginsData={pluginsData}
            pluginCandidatesData={pluginCandidatesData}
            permissionsStatus={permissionsStatus}
            registeredTools={registeredTools}
            memoryData={memoryData}
            playbooksData={playbooksData}
            loading={settingsLoading}
            updatingAI={updatingAI}
            testingAI={testingAI}
            aiTestResult={aiTestResult}
            updatingDesktopSettings={updatingDesktopSettings}
            updatingCamera={updatingCamera}
            updatingVoice={updatingVoice}
            voiceFeedback={voiceFeedback}
            updatingPlugins={updatingPlugins}
            loadingPluginCandidates={loadingPluginCandidates}
            generatingPlugin={generatingPlugin}
            pluginFactoryActionId={pluginFactoryActionId}
            pluginFactoryError={pluginFactoryError}
            pluginFactoryFeedback={pluginFactoryFeedback}
            updatingPermissions={updatingPermissions}
            updatingMemory={updatingMemory}
            loadingPlaybooks={loadingPlaybooks}
            updatingPlaybooks={updatingPlaybooks}
            deletingPlaybookId={deletingPlaybookId}
            playbooksError={playbooksError}
            errorMessage={settingsError}
            onRefresh={() => void loadSettings()}
            onUpdateAIConfig={handleUpdateAIConfig}
            onTestAIConnection={handleTestAIConnection}
            onUpdateDesktopSettings={handleUpdateDesktopSettings}
            onUpdateAetherSpace={handleUpdateAetherSpace}
            onUpdateHandSteering={handleUpdateHandSteering}
            onToggleHandSteering={handleToggleHandSteering}
            onOpenAetherSpace={ENABLE_AETHER_SPACE ? () => void openAetherSpace() : undefined}
            onUpdateVoiceSettings={handleUpdateVoiceSettings}
            onTestVoiceSpeak={handleTestVoiceSpeak}
            onSpeak={handleSpeak}
            onInterruptVoice={handleInterruptVoice}
            onRefreshPlugins={handleRefreshPlugins}
            onValidatePlugin={handleValidatePlugin}
            onTestPlugin={handleTestPlugin}
            onAcceptPlugin={handleAcceptPlugin}
            onEnablePlugin={handleEnablePlugin}
            onDisablePlugin={handleDisablePlugin}
            onRevokePlugin={handleRevokePlugin}
            onRefreshPluginCandidates={loadPluginCandidates}
            onGeneratePluginCandidate={handleGeneratePluginCandidate}
            onInstallPluginCandidate={handleInstallPluginCandidate}
            onRejectPluginCandidate={handleRejectPluginCandidate}
            onToggleR1AutoAllow={handleToggleR1AutoAllow}
            onStartTrustedSession={handleStartTrustedSession}
            onRevokeTrustedSession={handleRevokeTrustedSession}
            onFilterMemory={handleFilterMemory}
            onCreateMemory={handleCreateMemory}
            onUpdateMemory={handleUpdateMemory}
            onDeleteMemory={handleDeleteMemory}
            onClearMemoryCategory={handleClearMemoryCategory}
            onRefreshMemoryProbes={handleRefreshMemoryProbes}
            onRefreshPlaybooks={loadPlaybooks}
            onDeletePlaybook={handleDeletePlaybook}
          />
        )}
        </Suspense>
      </main>
      </div>
      {orbDock}
    </div>
  );
}
