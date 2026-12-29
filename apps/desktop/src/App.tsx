import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ArContext } from "./aetherspace/registry";
import type { ArStore } from "./aetherspace/store";
import { ActivityView } from "./components/ActivityView";
import { AetherOrb } from "./components/AetherOrb";
import { AssistantResponseCard } from "./components/AssistantResponseCard";
import { ClipboardHistoryList } from "./components/ClipboardHistoryList";
import { ClipboardQuickActionsBar } from "./components/ClipboardQuickActionsBar";
import { CommandInput } from "./components/CommandInput";
import { CommandPalette, type PaletteView } from "./components/CommandPalette";
import { ConversationHistory } from "./components/ConversationHistory";
import { DocumentPanel } from "./components/DocumentPanel";
import { FloatingGlassOrb, type OrbPanel } from "./components/FloatingGlassOrb";
import { StopIcon } from "./components/icons";
import { NotificationBell } from "./components/NotificationBell";
import { NotificationsPanel } from "./components/NotificationsPanel";
import { OrbHudStage } from "./components/OrbHudStage";
import { OrbRings } from "./components/OrbRings";
import { OrbWidgetPanel, OrbWidgetPill } from "./components/OrbWidget";
import { PluginFactoryCard } from "./components/PluginFactoryCard";
import { RegionPanel } from "./components/RegionPanel";
import { DueReminders, RemindersPanel, SystemAlerts } from "./components/RemindersPanel";
import { SessionRecoveryCard } from "./components/SessionRecoveryCard";
import type { SettingsTabId } from "./components/settings/SettingsSidebar";
import { SmartChips } from "./components/SmartChips";
import { TaskTile } from "./components/TaskTile";
import { VisionObservationCard } from "./components/VisionObservationCard";
import { VoiceNotePanel } from "./components/VoiceNotePanel";
import { VoiceSessionBar } from "./components/VoiceSessionBar";
import { ApiClientError, httpTransport, type AetherTransport } from "./services/apiClient";
import { DOCUMENT_EXTENSIONS, documentFileError, readFileAsBase64 } from "./services/documentFile";
import { findByName, parseSlash, VOICE_EFFECTS, type SlashAction } from "./services/slashCommands";
import {
  hideNativeToTray,
  isTauriRuntime,
  onNativeEvent,
  resetNativeOrbPosition,
  setNativeAutostart,
  setNativeCommandBarShortcut,
  setNativeOrbWindowMode,
  yieldFocusForVision,
} from "./services/tauriBridge";
import { useReminders } from "./services/useReminders";
import type {
  AetherSpaceSettings,
  AetherSpaceStatus,
  AIStatusResponse,
  AIUsageResponse,
  AppView,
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
  OrbState,
  PermissionsStatusResponse,
  PlaybookListResponse,
  PluginCandidateListResponse,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  PluginRecord,
  RegisteredToolInfo,
  ReminderItem,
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
  busy: "reading" | "asking" | null;
  answer: string | null;
  error: string | null;
}

const MAX_SPOKEN_CHARS = 4000;
const VOICE_POLL_MS = 800;

function hasDraggedFiles(e: DragEvent): boolean {
  return Array.from(e.dataTransfer?.types ?? []).includes("Files");
}

// The camera space and Settings are large and rarely needed at start.
const AetherSpace = lazy(() => import("./aetherspace/LazyAetherSpace"));
const SettingsView = lazy(async () => ({ default: (await import("./components/SettingsView")).SettingsView }));
const STEERING_POLL_MS = 500;
const NO_REMINDERS: ReminderItem[] = [];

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
function standbyErrorText(raw: string): string {
  try {
    const detail = (JSON.parse(raw.slice(raw.indexOf("{"))) as { detail?: unknown }).detail;
    if (typeof detail === "string") {
      return detail;
    }
  } catch {
    // Not a backend answer: fall through to the general message.
  }
  return "Nie udało się przełączyć trybu uśpienia.";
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

export default function App({ transport = httpTransport, pollIntervalMs = 250 }: AppProps) {
  const [view, setView] = useState<AppView>("assistant");
  const viewRef = useRef(view);
  viewRef.current = view;
  const [settingsTab, setSettingsTab] = useState<SettingsTabId>("general");
  const [aiUsage, setAIUsage] = useState<AIUsageResponse | null>(null);
  // The backend may already be reading a reply that is still streaming.
  const [spokenStream, setSpokenStream] = useState<boolean>(false);
  const [browserSpeaking, setBrowserSpeaking] = useState<boolean>(false);
  const [documentSession, setDocumentSession] = useState<DocumentSession | null>(null);
  const [dropActive, setDropActive] = useState<boolean>(false);
  const documentInputRef = useRef<HTMLInputElement | null>(null);
  const documentSeqRef = useRef<number>(0);
  const [backendOnline, setBackendOnline] = useState<boolean>(false);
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
  const [chatSessionKey, setChatSessionKey] = useState<string | null>(null);
  const chatSessionSeqRef = useRef<number>(0);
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
  const [historyOpen, setHistoryOpen] = useState<boolean>(false);
  const [palette, setPalette] = useState<PaletteView | null>(null);
  const [commandNotice, setCommandNotice] = useState<string | null>(null);
  const [orbPanelRequest, setOrbPanelRequest] = useState<{ panel: OrbPanel; seq: number } | null>(null);
  const [screenRegion, setScreenRegion] = useState<ScreenRegion | null>(null);
  const [voiceNoteKey, setVoiceNoteKey] = useState<string | null>(null);
  const [noteRecording, setNoteRecording] = useState<boolean>(false);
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
  }, []);

  const speakText = useCallback(
    async (text: string) => {
      const resp = await transport.speakVoice({
        text: text.slice(0, MAX_SPOKEN_CHARS),
        wait: false,
      });
      setVoiceStatus(resp.status);
      if (resp.fallback_to_browser_tts && !resp.interrupted) {
        speakWithBrowserTts(
          resp.text,
          resp.speech_rate,
          resp.volume,
          resp.voice_id,
          setBrowserSpeaking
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
        // The written reply stays visible; the engine error is shown in Settings → Głos i Audio.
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
        setChatSessionKey((prev) => prev ?? `chat-${conv.conversation.id || "restored"}`);
        setOrbState("idle");
      } else {
        setOrbState("idle");
      }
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
    } else if (view === "settings") {
      void loadSettings();
      if (typeof transport.getDesktopSettings === "function") {
        void safeOptional(transport.getDesktopSettings()).then((ds) => {
          if (ds) {
            setDesktopSettings(ds);
          }
        });
      }
      if (transport.getAetherSpaceStatus) {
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
        setNativeCommandBarShortcut(ds.command_bar_shortcut).catch((err: Error) =>
          setCommandError(err.message)
        );
      }
      if (windowMode === "floating" && !ds.floating_orb_always_on_top) {
        void setNativeOrbWindowMode(true, false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [backendOnline, desktopSettings, safeOptional, transport, windowMode]);

  const accent = desktopSettings?.accent ?? "violet";
  useLayoutEffect(() => {
    document.documentElement.dataset.accent = accent;
  }, [accent]);

  useLayoutEffect(() => {
    document.documentElement.classList.toggle("aether-floating", windowMode === "floating");
    return () => document.documentElement.classList.remove("aether-floating");
  }, [windowMode]);

  const resetAfterKillSwitch = useCallback(() => {
    streamAbortRef.current?.abort();
    stopBrowserRecognition();
    stopLocalSpeech();
    setVoiceStatus((prev) => (prev ? { ...prev, speaking: false, state: "idle" } : prev));
    setHandSteeringStatus((prev) => (prev ? { ...prev, running: false, active_mode: null } : prev));
    setStreamingAI(false);
    setSubmitting(false);
    setCommandError(null);
    // The backend has already thrown the recording away.
    setVoiceNoteKey(null);
  }, [stopBrowserRecognition, stopLocalSpeech]);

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
          setCommandError(standbyErrorText(error));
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
        if (payload.autostart_enabled !== undefined) {
          await setNativeAutostart(payload.autostart_enabled);
        }
        const previousShortcut = desktopSettings?.command_bar_shortcut;
        if (payload.command_bar_shortcut) {
          await setNativeCommandBarShortcut(payload.command_bar_shortcut);
        }
        try {
          setDesktopSettings(await transport.updateDesktopSettings(payload));
        } catch (err) {
          if (payload.command_bar_shortcut && previousShortcut) {
            await setNativeCommandBarShortcut(previousShortcut).catch(() => undefined);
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
    [desktopSettings?.command_bar_shortcut, transport]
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

  /** Everything except commands that simply stand for an ordinary sentence. */
  const runSlashAction = async (action: Exclude<SlashAction, { type: "command" }>) => {
    switch (action.type) {
      case "error":
        setCommandError(action.message);
        return;
      case "clip":
        if (windowModeRef.current === "floating") {
          setOrbPanelRequest((prev) => ({ panel: "clipboard", seq: (prev?.seq ?? 0) + 1 }));
        } else {
          setPalette({ kind: "clipboard" });
        }
        return;
      case "space":
        await openAetherSpace();
        return;
      case "ocr":
        await handleReadScreenText();
        return;
      case "voice-note":
        await handleVoiceNote();
        return;
      case "ask-docs":
        await handleAskFiles(action.question);
        return;
      case "new":
        await handleNewConversation();
        return;
      case "export": {
        const id = messages.length > 0 ? (await transport.listConversations?.())?.current_id : null;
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

  /** `direct` continues the conversation without looking for a command in the text. */
  const handleSubmitCommand = async (typed: string, fromVoice = false, direct = false) => {
    let command = typed;
    setCommandError(null);
    setCommandNotice(null);
    lastCommandSpokenRef.current = fromVoice;
    setCommandHistory((prev) => [typed, ...prev.filter((item) => item !== typed)].slice(0, 15));

    const slash = fromVoice || direct ? null : parseSlash(typed);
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
    setChatSessionKey((prev) => {
      if (prev && assistantPanelMode === "chat" && !chatDismissed) {
        return prev;
      }
      chatSessionSeqRef.current += 1;
      return `chat-session-${chatSessionSeqRef.current}`;
    });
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
        speak
      );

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
        await speakReplyIfWanted(completedReplyText);
      }
      setOrbState(hadStreamError ? "error" : "idle");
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
    setStreamingText("");
    setStreamModel(null);
    setStreamWarning(null);
    setChatDismissed(false);
    setChatSessionKey(null);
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

  const handleOpenDocument = async (file: File) => {
    closeDocument();
    const seq = documentSeqRef.current;
    const session: DocumentSession = {
      key: `document-${seq}`,
      filename: file.name,
      document: null,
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

  const openDocumentRef = useRef(handleOpenDocument);
  openDocumentRef.current = handleOpenDocument;
  useEffect(() => {
    const onDragOver = (e: DragEvent) => {
      if (hasDraggedFiles(e)) {
        e.preventDefault();
        if (e.dataTransfer) {
          e.dataTransfer.dropEffect = "copy";
        }
        setDropActive(true);
      }
    };
    const onDragLeave = (e: DragEvent) => {
      if (!e.relatedTarget) {
        setDropActive(false);
      }
    };
    const onDrop = (e: DragEvent) => {
      if (!hasDraggedFiles(e)) {
        return;
      }
      // Without this WebView2 would navigate to the dropped file.
      e.preventDefault();
      setDropActive(false);
      const file = e.dataTransfer?.files[0];
      if (file) {
        void openDocumentRef.current(file);
      }
    };
    window.addEventListener("dragover", onDragOver);
    window.addEventListener("dragleave", onDragLeave);
    window.addEventListener("drop", onDrop);
    return () => {
      window.removeEventListener("dragover", onDragOver);
      window.removeEventListener("dragleave", onDragLeave);
      window.removeEventListener("drop", onDrop);
    };
  }, []);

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

  const speaking =
    browserSpeaking || Boolean(voiceStatus?.speaking || voiceStatus?.state === "speaking");

  // Esc silences speech first; only the next Esc closes panels.
  useEffect(() => {
    if (!speaking && !spokenStream) {
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        if (viewRef.current !== "aetherspace") {
          e.stopImmediatePropagation(); // in AetherSpace the same key also has to stop the camera
        }
        void handleInterruptVoice();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [handleInterruptVoice, speaking, spokenStream]);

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
  useEffect(() => {
    if (!followVoice) {
      return;
    }
    let cancelled = false;
    const timer = window.setInterval(async () => {
      const next = await safeOptional(transport.getVoiceStatus());
      if (!cancelled && next && !updatingVoiceRef.current) {
        setVoiceStatus(next);
      }
    }, VOICE_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [followVoice, safeOptional, transport]);

  // Each new utterance goes through the normal router, so R0–R4 apply exactly as for typed text.
  const transcriptSeq = voiceStatus?.transcript_seq;
  const handledTranscriptRef = useRef<number | null>(null);
  const commandBusy =
    submitting || streamingAI || isTaskActive(currentTask) || currentTask?.status === "paused";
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
        `Usłyszałem „${transcript}”, ale poprzednie polecenie jeszcze trwa. Powtórz po jego zakończeniu.`
      );
    } else {
      void submitCommandRef.current(transcript, true);
    }
  }, [transcriptSeq]);

  const { reminders, removeReminder, dismissAlert } = useReminders(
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
  const dueReminders = reminders?.due ?? [];
  const systemAlerts = reminders?.alerts ?? [];

  const runningTaskIdRef = useRef<string | null>(null);
  useEffect(() => {
    const finished =
      currentTask?.status === "completed" && runningTaskIdRef.current === currentTask.id;
    runningTaskIdRef.current = isTaskActive(currentTask) ? (currentTask?.id ?? null) : null;
    if (finished && typeof currentTask?.result?.summary === "string") {
      void speakReplyIfWanted(currentTask.result.summary);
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
    setChatSessionKey(`chat-${opened.conversation.id}`);
    setAssistantPanelMode("chat");
    setHistoryOpen(false);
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
      const resp = await speakText("Cześć, tutaj AETHER. System głosowy jest gotowy do pracy.");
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

  // Global Push-to-Talk shortcut (Ctrl+Shift+Space), ignoring password inputs.
  useEffect(() => {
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
      if (!backendOnline || voiceBusy) {
        return;
      }
      if (voiceStatusRef.current && !voiceStatusRef.current.settings.voice_enabled) {
        return;
      }
      event.preventDefault();
      handleToggleVoiceSession();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [backendOnline, voiceBusy, handleToggleVoiceSession]);

  const voiceSessionActive = Boolean(voiceStatus?.session_active);
  const voiceDisabled =
    !backendOnline || (voiceStatus !== null && !voiceStatus.settings.voice_enabled);
  const effectiveOrbState: OrbState =
    speaking &&
    (orbState === "idle" || orbState === "completed") &&
    !streamingAI &&
    !isTaskActive(currentTask)
      ? "speaking"
      : voiceSessionActive && orbState === "idle" && !streamingAI && !isTaskActive(currentTask)
      ? "listening"
      : orbState;
  const orbLabel = getOrbLabel(
    effectiveOrbState,
    backendOnline,
    currentTask,
    streamingAI,
    voiceStatus
  );
  const hasChatContent = messages.length > 0 || streamingAI;
  const showTaskInHud = assistantPanelMode === "task" && currentTask !== null;
  const showChatInHud = assistantPanelMode === "chat" && hasChatContent && !chatDismissed;
  const floatingOrbState: OrbState =
    submitting && effectiveOrbState === "idle" ? "thinking" : effectiveOrbState;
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
    setChatSessionKey((prev) => {
      if (prev) {
        return prev;
      }
      chatSessionSeqRef.current += 1;
      return `chat-session-${chatSessionSeqRef.current}`;
    });
  };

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
    }
    if (!(await yieldFocusForVision())) {
      setCommandError(VISION_FOCUS_ERROR);
      return;
    }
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
    if (!(await yieldFocusForVision())) {
      setCommandError(VISION_FOCUS_ERROR);
      return;
    }
    try {
      const { cancelled, text } = await transport.copyRegionText();
      if (!cancelled) {
        const line = text.replace(/\s+/g, " ").trim();
        setCommandNotice(`Skopiowano ${text.length} znaków: ${line.length > 80 ? `${line.slice(0, 80)}…` : line}`);
      }
    } catch (err) {
      setCommandError(err instanceof ApiClientError ? err.message : "Nie udało się odczytać tekstu z ekranu.");
    }
    if (windowModeRef.current === "floating") {
      setOrbPanelRequest((prev) => ({ panel: "bar", seq: (prev?.seq ?? 0) + 1 }));
    }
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
  const chatReply = !streamingAI && lastMessage?.role === "assistant" ? lastMessage : null;
  const smartChips = chatReply && (
    <SmartChips
      key={chatReply.id}
      reply={chatReply.content}
      question={messages[messages.length - 2]?.role === "user" ? messages[messages.length - 2].content : null}
      transport={transport}
      busy={commandBusy}
      onAsk={(prompt) => void handleSubmitCommand(prompt, false, true)}
      onSpeak={voiceDisabled ? undefined : handleSpeak}
    />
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

  const orbRings = (size: number) => (
    <OrbRings
      transport={transport}
      audioActive={backendOnline && (speaking || voiceSessionActive)}
      reminders={reminders?.active ?? NO_REMINDERS}
      size={size}
    />
  );
  // Do Not Disturb hides the bubbles; they come back when it ends and are listed under the bell.
  const notices =
    !dnd?.active && (dueReminders.length > 0 || systemAlerts.length > 0) ? (
      <div className="space-y-1.5">
        {dueReminders.length > 0 && (
          <DueReminders due={dueReminders} onDismiss={(id) => void removeReminder(id)} />
        )}
        {systemAlerts.length > 0 && (
          <SystemAlerts alerts={systemAlerts} onDismiss={(id) => void dismissAlert(id)} />
        )}
      </div>
    ) : null;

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

  const openAetherSpace = async () => {
    if (windowModeRef.current === "floating") {
      await handleToggleWindowMode("full");
    }
    setView("aetherspace");
  };

  const openSettingsTab = (tab: SettingsTabId) => {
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

  const widgetOn = Boolean(desktopSettings?.orb_widget_enabled && transport.getOrbWidget);

  if (windowMode === "floating") {
    return (
      <main className="flex min-h-screen items-center justify-center text-[#F2F2F5]">
        {documentInput}
        <FloatingGlassOrb
          state={floatingOrbState}
          label={floatingOrbState === "thinking" && submitting ? "Analizuję polecenie…" : orbLabel}
          currentTask={showTaskInHud || isTaskActive(currentTask) ? currentTask : null}
          disabled={!backendOnline || streamingAI || isTaskActive(currentTask)}
          submitting={submitting}
          decidingApproval={decidingApproval}
          replyText={floatingReply}
          errorMessage={commandError ?? connectionError}
          noticeMessage={commandNotice}
          transport={transport}
          rings={orbRings(98)}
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
                  <OrbWidgetPill transport={transport} reminders={reminders?.active ?? NO_REMINDERS} onOpen={open} />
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
              <RemindersPanel reminders={reminders} onRemove={(id) => void removeReminder(id)} />
            ) : null
          }
          timerCount={reminders?.active.length ?? 0}
          noticePanel={notices}
          noticeKey={(notices && [...dueReminders, ...systemAlerts].map((item) => item.id).join()) || null}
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
          autoSpeak={autoSpeak}
          onToggleAutoSpeak={
            voiceStatus && !voiceDisabled
              ? () => void handleUpdateVoiceSettings({ auto_speak_replies: !autoSpeak })
              : undefined
          }
          onStopSpeaking={() => void handleInterruptVoice()}
          onSpeak={voiceDisabled ? undefined : handleSpeak}
          onNewConversation={() => void handleNewConversation()}
          onAttachFile={attachFile}
          onSubmitCommand={(command) => handleSubmitCommand(command)}
          onExpandFullPanel={() => void handleToggleWindowMode("full")}
          onOpenAetherSpace={() => void openAetherSpace()}
          onTriggerKillSwitch={() => void handleTriggerKillSwitch()}
          onToggleListening={handleToggleVoiceSession}
          onDescribeScreen={() => void handleDescribeScreen()}
          onHideToTray={isTauriRuntime() ? () => void hideNativeToTray() : undefined}
          onCancelTask={(id) => void handleCancelTask(id)}
          onApprove={(approvalId) => void handleApproveFromOrb(approvalId)}
          onDeny={(approvalId) => void handleDecideApproval(approvalId, false)}
        />
      </main>
    );
  }

  return (
    <div
      className={`flex flex-col bg-[#0A0B0E] text-[#F2F2F5] ${
        view === "settings" || view === "aetherspace" ? "h-screen overflow-hidden" : "aether-backdrop min-h-screen"
      }`}
    >
      {documentInput}
      {dropActive && (
        <div
          data-testid="document-drop-overlay"
          className="pointer-events-none fixed inset-3 z-50 flex items-center justify-center rounded-2xl border border-dashed border-accent-soft bg-black/70 text-sm"
        >
          Upuść plik, aby zapytać o jego treść
        </div>
      )}
      <header className="border-b border-white/10 bg-[#0A0B0E]/95 px-4 py-3 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-4xl items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <span
              className={`h-2 w-2 rotate-45 ${
                backendOnline
                  ? "bg-accent-soft shadow-[0_0_8px_var(--color-accent)]"
                  : "bg-[#E05A6D] shadow-[0_0_8px_#E05A6D]"
              }`}
            />
            <span className="font-mono text-xs font-bold tracking-[0.26em] text-[#F2F2F5]/90">
              AETHER
            </span>
            {backendOnline && aiStatus && (
              <button
                type="button"
                data-testid="gemini-hud-indicator"
                onClick={() => openSettingsTab("ai")}
                title="Ustawienia Gemini API — narzędzia i uprawnienia R0–R4 działają lokalnie"
                className={`inline-flex items-center gap-1.5 rounded-[2px] border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] transition ${
                  isGeminiReady
                    ? "border-[#5AC89A]/45 bg-[#5AC89A]/12 text-[#BFEFD9] hover:border-[#5AC89A]/75"
                    : "border-[#E5A93C]/50 bg-[#E5A93C]/12 text-[#F2C97D] hover:border-[#E5A93C]/80"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rotate-45 ${
                    isGeminiReady ? "bg-[#5AC89A]" : "bg-[#E5A93C]"
                  }`}
                />
                {isGeminiReady
                  ? `Gemini · ${aiStatus.selected_model}`
                  : "Gemini · Brak klucza"}
              </button>
            )}
            <span
              data-testid="local-security-hud-badge"
              className="hidden items-center gap-1 rounded-[2px] border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-accent-text sm:inline-flex"
            >
              R0–R4 · Lokalnie
            </span>
            <button
              type="button"
              data-testid="enter-floating-orb-btn"
              onClick={() => void handleToggleWindowMode("floating")}
              title="Przełącz w tryb pływającej kropli szkła (Floating Orb)"
              className="hidden items-center gap-1 rounded-[2px] border border-white/15 bg-[#13151B] px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/75 transition hover:border-accent-soft/70 hover:text-[#F2F2F5] sm:inline-flex"
            >
              Floating Orb
            </button>
          </div>

          <nav aria-label="Główna nawigacja" className="flex items-center gap-1.5">
            {(
              [
                { id: "assistant", label: "Assistant" },
                { id: "aetherspace", label: "AetherSpace" },
                { id: "activity", label: "Activity" },
                { id: "settings", label: "Settings" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setView(tab.id)}
                aria-current={view === tab.id ? "page" : undefined}
                className={`aether-cut-sm px-3.5 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] transition ${
                  view === tab.id
                    ? "border border-accent-soft/70 bg-accent/25 text-[#F2F2F5] shadow-[0_0_18px_-6px_color-mix(in_srgb,_var(--color-accent)_85%,_transparent)]"
                    : "border border-transparent text-[#F2F2F5]/60 hover:border-white/15 hover:bg-[#13151B] hover:text-[#F2F2F5]"
                }`}
              >
                {tab.label}
              </button>
            ))}
            {transport.getNotifications && backendOnline && (
              <NotificationBell transport={transport} unread={unread} dnd={dnd} onChange={handleNotifications} />
            )}
          </nav>
        </div>
      </header>

      {permissionsStatus?.trusted_session && (
        <div
          data-testid="trusted-session-banner"
          className="border-b border-[#5AC89A]/35 bg-[#5AC89A]/10 px-4 py-2 text-xs text-[#BFEFD9]"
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
              className="aether-cut-sm border border-[#5AC89A]/50 bg-[#0A0B0E] px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5] hover:border-[#E05A6D]/70"
            >
              Zakończ sesję zaufaną
            </button>
          </div>
        </div>
      )}

      {notices && <div className="mx-auto w-full max-w-4xl px-4 pt-3">{notices}</div>}

      {palette && (
        <CommandPalette
          transport={transport}
          initialView={palette}
          busy={commandBusy}
          onClose={closePalette}
          onNavigate={(next) => (next === "aetherspace" ? void openAetherSpace() : setView(next))}
          onOpenSettings={openSettingsTab}
          onOpenHistory={() => {
            setView("assistant");
            setHistoryOpen(true);
          }}
          onNewConversation={() => {
            setView("assistant");
            void handleNewConversation();
          }}
          onOpenConversation={(opened) => {
            setView("assistant");
            handleOpenConversation(opened);
          }}
          onSearchMemory={(query) => {
            openSettingsTab("memory");
            void handleFilterMemory(undefined, query);
          }}
          onCaptureRegion={captureRegion}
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
        />
      )}

      <main
        className={
          view === "settings" || view === "aetherspace"
            ? "flex min-h-0 flex-1"
            : "flex flex-1 flex-col items-center justify-center px-4 py-8"
        }
      >
        <Suspense fallback={<p role="status">Wczytuję…</p>}>
        {view === "assistant" && (
          <div className="flex w-full max-w-6xl flex-col items-center gap-6">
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
              orb={
                <AetherOrb
                  state={effectiveOrbState}
                  label={orbLabel}
                  rings={orbRings(150)}
                />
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
              taskId={showTaskInHud && currentTask ? currentTask.id : null}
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
              chatKey={showChatInHud ? chatSessionKey : null}
              chatTile={
                showChatInHud ? (
                  <AssistantResponseCard
                    messages={messages}
                    streamingText={streamingText}
                    streaming={streamingAI}
                    aiStatus={aiStatus}
                    activeModel={streamModel}
                    streamWarning={streamWarning}
                    onClear={() => void handleNewConversation()}
                    onSpeak={voiceDisabled ? undefined : handleSpeak}
                    onStopStream={() => {
                      streamAbortRef.current?.abort();
                    }}
                    onDismiss={() => setChatDismissed(true)}
                    chips={smartChips}
                  />
                ) : null
              }
            />

            {connectionError && (
              <div
                role="alert"
                className="aether-tactical-panel aether-chamfer-sm flex w-full max-w-xl items-center justify-between gap-3 border border-[#E05A6D]/50 bg-[#13151B] px-4 py-3 text-xs text-[#F4A6B0]"
              >
                <span>{connectionError}</span>
                <button
                  type="button"
                  onClick={() => void refreshCore()}
                  className="aether-cut-sm shrink-0 border border-white/15 bg-[#0A0B0E] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5] hover:border-accent-soft/70"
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

            <CommandInput
              onSubmit={(command) => handleSubmitCommand(command)}
              onAttachFile={attachFile}
              searchFiles={searchFiles}
              onToggleSearchFiles={transport.askKnowledge ? () => setSearchFiles((prev) => !prev) : undefined}
              disabled={
                !backendOnline ||
                isTaskActive(currentTask) ||
                currentTask?.status === "paused" ||
                streamingAI
              }
              submitting={submitting}
              commandHistory={commandHistory}
              errorMessage={commandError}
              noticeMessage={commandNotice}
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

            {speaking && !voiceSessionActive && (
              <button
                type="button"
                data-testid="stop-speaking-btn"
                title="Przerwij czytanie (Esc)"
                onClick={() => void handleInterruptVoice()}
                className="flex items-center gap-1.5 rounded-lg border border-white/15 bg-[#13151B] px-3 py-1.5 text-xs hover:border-white/30"
              >
                <StopIcon /> Przerwij czytanie
              </button>
            )}

            {voiceNotePanel && <div className="w-full max-w-xl">{voiceNotePanel}</div>}

            {regionPanel && <div className="w-full max-w-xl">{regionPanel}</div>}

            {documentPanel && <div className="w-full max-w-xl">{documentPanel}</div>}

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

            {(reminders?.active.length ?? 0) > 0 && (
              <div className="w-full max-w-xl rounded-xl border border-white/10 bg-[#111217] p-4">
                <RemindersPanel reminders={reminders} onRemove={(id) => void removeReminder(id)} />
              </div>
            )}

            {historyOpen ? (
              <ConversationHistory
                transport={transport}
                busy={streamingAI || submitting}
                onOpened={handleOpenConversation}
                onCurrentDeleted={() => {
                  setMessages([]);
                  resetChatView();
                }}
                onClose={() => setHistoryOpen(false)}
              />
            ) : (
              backendOnline &&
              transport.listConversations && (
                <button
                  type="button"
                  data-testid="open-history-btn"
                  onClick={() => setHistoryOpen(true)}
                  className="text-xs text-[#F2F2F5]/55 transition hover:text-white"
                >
                  Historia rozmów
                </button>
              )
            )}

            {((messages.length > 0 && !showChatInHud) ||
              (currentTask !== null && !showTaskInHud)) && (
              <div className="flex flex-wrap items-center justify-center gap-2 text-[11px]">
                {messages.length > 0 && !showChatInHud && (
                  <button
                    type="button"
                    data-testid="reopen-chat-btn"
                    onClick={handleOpenChatHud}
                    className="aether-cut-sm border border-accent/55 bg-[#13151B] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] tabular-nums text-accent-text transition hover:border-accent-soft hover:text-[#F2F2F5]"
                  >
                    Pokaż rozmowę ({messages.length})
                  </button>
                )}
                {currentTask !== null && !showTaskInHud && (
                  <button
                    type="button"
                    data-testid="reopen-task-btn"
                    onClick={() => setAssistantPanelMode("task")}
                    className="aether-cut-sm border border-white/15 bg-[#13151B] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/80 transition hover:border-accent-soft/70 hover:text-[#F2F2F5]"
                  >
                    Pokaż ostatnie zadanie
                  </button>
                )}
              </div>
            )}

            {backendOnline && aiStatus && !isGeminiReady && (
              <p className="w-full max-w-xl px-1 text-center font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2C97D]/75">
                Gemini API: {aiStatus.status_message}
              </p>
            )}
          </div>
        )}

        {view === "aetherspace" && (
          <AetherSpace
            transport={transport}
            storeRef={arStoreRef}
            context={arContext}
            onTriggerKillSwitch={() => void handleTriggerKillSwitch()}
          />
        )}

        {view === "activity" && (
          <ActivityView
            tasks={activityTasks}
            securityEvents={securityEvents}
            loading={activityLoading}
            errorMessage={activityError}
            activeFilter={activityFilter}
            onFilterChange={setActivityFilter}
            onRefresh={() => void loadActivity(activityFilter)}
          />
        )}

        {view === "settings" && (
          <SettingsView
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
            onOpenAetherSpace={() => void openAetherSpace()}
            onUpdateVoiceSettings={handleUpdateVoiceSettings}
            onTestVoiceSpeak={handleTestVoiceSpeak}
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
  );
}
