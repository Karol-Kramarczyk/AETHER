import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityView } from "./components/ActivityView";
import { AetherOrb } from "./components/AetherOrb";
import { AssistantResponseCard } from "./components/AssistantResponseCard";
import { CommandInput } from "./components/CommandInput";
import { HeavyBrainConsentCard } from "./components/HeavyBrainConsentCard";
import { OrbHudStage } from "./components/OrbHudStage";
import { PluginFactoryCard } from "./components/PluginFactoryCard";
import { SessionRecoveryCard } from "./components/SessionRecoveryCard";
import { SettingsView } from "./components/SettingsView";
import { TaskTile } from "./components/TaskTile";
import { VisionObservationCard } from "./components/VisionObservationCard";
import { VoiceSessionBar } from "./components/VoiceSessionBar";
import { ApiClientError, httpTransport, type AetherTransport } from "./services/apiClient";
import type {
  AIStatusResponse,
  AppView,
  CloudAIConfigUpdatePayload,
  CloudAITestResult,
  CommandRouteOptions,
  CommandRouteResponse,
  ConversationMessage,
  DiagnosticsResponse,
  HeavyBrainPromptInfo,
  HeavyBrainStatus,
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

function cancelBrowserSpeech(): void {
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
  voiceId?: string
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
    window.speechSynthesis.speak(utterance);
  } catch {
    // Ignore browser speech synthesis failures when audio output is unavailable.
  }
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
  cloudStreaming: boolean,
  voiceStatus: VoiceStatusResponse | null
): string {
  if (!backendOnline) {
    return "Brak połączenia z backendem";
  }
  if (streamingAI) {
    return cloudStreaming
      ? "Chmura (Gemini) generuje odpowiedź..."
      : "Lokalny model generuje odpowiedź...";
  }
  if (orbState === "listening" && voiceStatus?.session_active) {
    if (voiceStatus.speaking || voiceStatus.state === "speaking") {
      return "Mówię...";
    }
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

function extractAstIssues(astValidation: Record<string, unknown> | null): string[] {
  if (!astValidation || !Array.isArray(astValidation.issues)) {
    return [];
  }
  return astValidation.issues
    .map((item) => {
      if (typeof item === "string") {
        return item;
      }
      if (item && typeof item === "object") {
        const rec = item as Record<string, unknown>;
        const msg = typeof rec.message === "string" ? rec.message : "";
        const code = typeof rec.code === "string" ? rec.code : "";
        if (code && msg) {
          return `[${code}] ${msg}`;
        }
        return msg || code;
      }
      return "";
    })
    .filter((line) => line.length > 0);
}

interface HeavyBrainHudNotice {
  kind: "info" | "warning" | "error";
  title: string;
  message: string;
  issues?: string[];
  localSecurityNotice?: string;
  retryCommand?: string | null;
}

export default function App({ transport = httpTransport, pollIntervalMs = 250 }: AppProps) {
  const [view, setView] = useState<AppView>("assistant");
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
  const [heavyBrainStatus, setHeavyBrainStatus] = useState<HeavyBrainStatus | null>(null);
  const [heavyBrainEnabled, setHeavyBrainEnabled] = useState<boolean>(false);
  const [heavyBrainPrompt, setHeavyBrainPrompt] = useState<HeavyBrainPromptInfo | null>(null);
  const [heavyBrainPendingCommand, setHeavyBrainPendingCommand] = useState<string | null>(null);
  const [heavyBrainBusy, setHeavyBrainBusy] = useState<boolean>(false);
  const [heavyBrainNotice, setHeavyBrainNotice] = useState<HeavyBrainHudNotice | null>(null);
  const [permissionsStatus, setPermissionsStatus] = useState<PermissionsStatusResponse | null>(null);
  const [registeredTools, setRegisteredTools] = useState<RegisteredToolInfo[]>([]);
  const [updatingPermissions, setUpdatingPermissions] = useState<boolean>(false);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [streamingAI, setStreamingAI] = useState<boolean>(false);
  const [streamingText, setStreamingText] = useState<string>("");
  const [streamModel, setStreamModel] = useState<string | null>(null);
  const [streamProvider, setStreamProvider] = useState<string | null>(null);
  const [streamIsCloud, setStreamIsCloud] = useState<boolean>(false);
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
  const [savingModel, setSavingModel] = useState<boolean>(false);
  const [updatingCloud, setUpdatingCloud] = useState<boolean>(false);
  const [testingCloud, setTestingCloud] = useState<boolean>(false);
  const [cloudTestResult, setCloudTestResult] = useState<CloudAITestResult | null>(null);
  const [voiceStatus, setVoiceStatus] = useState<VoiceStatusResponse | null>(null);
  const [voiceBusy, setVoiceBusy] = useState<boolean>(false);
  const [updatingVoice, setUpdatingVoice] = useState<boolean>(false);
  const [voiceFeedback, setVoiceFeedback] = useState<string | null>(null);
  const [visionStatus, setVisionStatus] = useState<VisionStatusResponse | null>(null);
  const [visionResult, setVisionResult] = useState<VisionAnalysisResponse | null>(null);
  const [visionBusy, setVisionBusy] = useState<boolean>(false);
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

  const voiceStatusRef = useRef<VoiceStatusResponse | null>(null);
  voiceStatusRef.current = voiceStatus;
  const browserRecognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const browserSttSupported = getBrowserSpeechRecognitionCtor() !== null;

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

  const fetchOptionalHeavyBrainStatus = useCallback(async (): Promise<HeavyBrainStatus | null> => {
    if (typeof transport.getHeavyBrainStatus !== "function") {
      return null;
    }
    return safeOptional(transport.getHeavyBrainStatus());
  }, [safeOptional, transport]);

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
        heavyBrain,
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
        fetchOptionalHeavyBrainStatus(),
        fetchOptionalPluginCandidates(),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setCurrentTask(latestTask);
      setAIStatus(aiState);
      setHeavyBrainStatus(heavyBrain);
      if (heavyBrain && !heavyBrain.api_key_configured) {
        setHeavyBrainEnabled(false);
      }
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
  }, [fetchOptionalHeavyBrainStatus, fetchOptionalPluginCandidates, safeOptional, transport]);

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
        heavyBrain,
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
        fetchOptionalHeavyBrainStatus(),
        loadPlaybooks(),
        loadPluginCandidates(),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setDiagnosticsData(diagnostics);
      setAIStatus(aiState);
      setHeavyBrainStatus(heavyBrain);
      if (heavyBrain && !heavyBrain.api_key_configured) {
        setHeavyBrainEnabled(false);
      }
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
    fetchOptionalHeavyBrainStatus,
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
    }
  }, [view, activityFilter, loadActivity, loadSettings]);

  const isHeavyBrainKeyConfigured = Boolean(
    heavyBrainStatus ? heavyBrainStatus.api_key_configured : aiStatus?.cloud?.api_key_configured
  );

  const handleSubmitCommand = async (command: string, routeOptions?: CommandRouteOptions) => {
    setCommandError(null);
    setHeavyBrainNotice(null);
    setHeavyBrainPrompt(null);
    setHeavyBrainPendingCommand(null);
    setCommandHistory((prev) => [command, ...prev.filter((item) => item !== command)].slice(0, 15));

    // Routing is decided by the backend planner/AI Engine (single source of truth).
    setSubmitting(true);
    const useHeavyBrain = routeOptions?.heavyBrainRequested ?? heavyBrainEnabled;
    const useForceLocal = routeOptions?.forceLocal ?? false;

    let routeResponse: CommandRouteResponse;
    try {
      if (useHeavyBrain || useForceLocal) {
        routeResponse = await transport.routeCommand(command, {
          ...(useHeavyBrain ? { heavyBrainRequested: true } : {}),
          ...(useForceLocal ? { forceLocal: true } : {}),
        });
      } else {
        routeResponse = await transport.routeCommand(command);
      }
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się przetworzyć polecenia."
      );
      setOrbState(backendOnline ? "idle" : "error");
      setSubmitting(false);
      return;
    }

    if (
      routeResponse.action === "heavy_brain_consent_required" ||
      routeResponse.action === "heavy_brain_unavailable" ||
      routeResponse.heavy_brain
    ) {
      const fallbackStatus =
        routeResponse.action === "heavy_brain_unavailable"
          ? "missing_api_key"
          : "consent_required";
      const promptInfo: HeavyBrainPromptInfo = routeResponse.heavy_brain ?? {
        status: fallbackStatus,
        risk_level: heavyBrainStatus?.risk_level ?? "R2",
        sends_data_externally: true,
        api_key_configured: fallbackStatus === "consent_required",
        cloud_enabled: Boolean(heavyBrainStatus?.cloud_enabled ?? aiStatus?.cloud?.enabled),
        target_provider: heavyBrainStatus?.target_provider ?? "gemini",
        target_model:
          heavyBrainStatus?.target_model ??
          aiStatus?.cloud?.selected_model ??
          "gemini-2.5-flash",
        reason:
          routeResponse.message ??
          routeResponse.reason ??
          "Zadanie wymaga decyzji użytkownika przed użyciem Heavy Brain.",
        category: useHeavyBrain ? "user_requested" : "multi_step_plan",
        sanitized_preview: "",
        redacted: false,
        secrets_redacted_count: 0,
        data_summary: "Zsanetyzowane polecenie użytkownika.",
        settings_hint:
          fallbackStatus === "missing_api_key"
            ? "Przejdź do Settings → Cloud AI (Gemini), aby dodać klucz API."
            : undefined,
      };
      setHeavyBrainPrompt(promptInfo);
      setHeavyBrainPendingCommand(command);
      setOrbState(promptInfo.status === "consent_required" ? "awaiting_approval" : "idle");
      setSubmitting(false);
      return;
    }

    const route = routeResponse.route ?? "chat";

    if (route === "task") {
      // Deterministic task path (also gives honest unsupported feedback if AI is unavailable).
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

    // Stage 3 / Phase 2 AI conversation streaming path (local Ollama or optional Gemini cloud).
    setStreamingAI(true);
    setStreamingText("");
    setStreamWarning(null);
    const activeIsCloud = Boolean(aiStatus?.cloud_active || aiStatus?.active_provider === "gemini");
    setStreamProvider(activeIsCloud ? "gemini" : aiStatus?.provider ?? "ollama");
    setStreamIsCloud(activeIsCloud);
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
    let eventProvider: string | undefined;
    let eventIsCloud: boolean | undefined;
    let completedReplyText = "";

    try {
      await transport.streamAIChat(
        command,
        (ev) => {
          if (ev.event === "meta") {
            provisionalUserMsgId = ev.data.user_message.id;
            setStreamModel(ev.data.model);
            setStreamWarning(ev.data.warning);
            if (ev.data.provider !== undefined) {
              eventProvider = ev.data.provider;
              setStreamProvider(ev.data.provider);
            }
            if (ev.data.is_cloud !== undefined) {
              eventIsCloud = ev.data.is_cloud;
              setStreamIsCloud(ev.data.is_cloud);
            }
            setMessages((prev) => [...prev, ev.data.user_message]);
          } else if (ev.event === "token") {
            if (ev.data.provider !== undefined) {
              eventProvider = ev.data.provider;
              setStreamProvider(ev.data.provider);
            }
            if (ev.data.is_cloud !== undefined) {
              eventIsCloud = ev.data.is_cloud;
              setStreamIsCloud(ev.data.is_cloud);
            }
            setStreamingText((prev) => prev + ev.data.delta);
          } else if (ev.event === "done") {
            streamCompleted = true;
            completedReplyText = ev.data.assistant_message.content;
            setStreamModel(ev.data.model);
            const resolvedProvider = ev.data.provider ?? eventProvider ?? ev.data.assistant_message.provider;
            const resolvedIsCloud = ev.data.is_cloud ?? eventIsCloud ?? ev.data.assistant_message.is_cloud;
            if (resolvedProvider !== undefined) {
              setStreamProvider(resolvedProvider);
            }
            if (resolvedIsCloud !== undefined) {
              setStreamIsCloud(Boolean(resolvedIsCloud));
            }
            const enrichedAssistantMsg: ConversationMessage = {
              ...ev.data.assistant_message,
              ...(resolvedProvider !== undefined ? { provider: resolvedProvider } : {}),
              ...(resolvedIsCloud !== undefined ? { is_cloud: Boolean(resolvedIsCloud) } : {}),
            };
            setMessages((prev) => [...prev, enrichedAssistantMsg]);
            setStreamingText("");
          } else if (ev.event === "error") {
            hadStreamError = true;
            setCommandError(ev.data.detail);
            setOrbState("error");
          }
        },
        controller.signal
      );

      if (!streamCompleted) {
        if (provisionalUserMsgId) {
          const rollbackId = provisionalUserMsgId;
          setMessages((prev) => prev.filter((m) => m.id !== rollbackId));
        }
        setStreamingText("");
      } else if (completedReplyText.trim() && voiceStatusRef.current?.session_active) {
        try {
          const speakResp = await transport.speakVoice({ text: completedReplyText });
          setVoiceStatus(speakResp.status);
          if (speakResp.fallback_to_browser_tts && !speakResp.interrupted) {
            speakWithBrowserTts(
              speakResp.text,
              speakResp.speech_rate,
              speakResp.volume,
              speakResp.voice_id
            );
          }
        } catch {
          // Keep completed chat response visible even if TTS fails.
        }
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
          : "Nie udało się uzyskać odpowiedzi od lokalnego modelu AI.";
      setCommandError(msg);
      setOrbState("error");
    } finally {
      streamAbortRef.current = null;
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

  const handleClearConversation = async () => {
    try {
      await transport.clearCurrentConversation();
      setMessages([]);
      setStreamingText("");
      setStreamModel(null);
      setStreamProvider(null);
      setStreamIsCloud(false);
      setStreamWarning(null);
      setChatDismissed(false);
      setChatSessionKey(null);
      setOrbState("idle");
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się wyczyścić kontekstu."
      );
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

  const handleSaveModel = async (model: string) => {
    setSavingModel(true);
    setSettingsError(null);
    try {
      const updated = await transport.updateAIConfig(model);
      setAIStatus(updated);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się zapisać modelu."
      );
    } finally {
      setSavingModel(false);
    }
  };

  const handleUpdateCloudConfig = async (
    payload: CloudAIConfigUpdatePayload
  ): Promise<boolean> => {
    setUpdatingCloud(true);
    setSettingsError(null);
    if (payload.api_key !== undefined || payload.clear_api_key || payload.enabled !== undefined) {
      setCloudTestResult(null);
    }
    try {
      const updated = await transport.updateCloudAiConfig(payload);
      setAIStatus(updated);
      const refreshedHeavyBrain = await fetchOptionalHeavyBrainStatus();
      if (refreshedHeavyBrain) {
        setHeavyBrainStatus(refreshedHeavyBrain);
        if (!refreshedHeavyBrain.api_key_configured) {
          setHeavyBrainEnabled(false);
        }
      } else if (updated.cloud && !updated.cloud.api_key_configured) {
        setHeavyBrainEnabled(false);
      }
      return true;
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się zaktualizować konfiguracji providera chmurowego."
      );
      return false;
    } finally {
      setUpdatingCloud(false);
    }
  };

  const handleTestCloudConnection = async () => {
    setTestingCloud(true);
    setSettingsError(null);
    setCloudTestResult(null);
    try {
      const result = await transport.testCloudAiConnection();
      setCloudTestResult(result);
      try {
        const [refreshed, refreshedHeavyBrain] = await Promise.all([
          transport.getAIStatus(),
          fetchOptionalHeavyBrainStatus(),
        ]);
        setAIStatus(refreshed);
        if (refreshedHeavyBrain) {
          setHeavyBrainStatus(refreshedHeavyBrain);
        }
      } catch {
        // Keep test result visible even if secondary status refresh fails.
      }
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się przetestować połączenia z Google Gemini.";
      setCloudTestResult({
        ok: false,
        provider: "gemini",
        model: aiStatus?.cloud?.selected_model ?? "gemini-2.5-flash",
        message: msg,
        models: [],
      });
    } finally {
      setTestingCloud(false);
    }
  };

  const handleToggleHeavyBrain = () => {
    setHeavyBrainNotice(null);
    if (heavyBrainEnabled) {
      setHeavyBrainEnabled(false);
      if (heavyBrainPrompt?.status === "missing_api_key" && !heavyBrainPendingCommand) {
        setHeavyBrainPrompt(null);
      }
      return;
    }

    if (!isHeavyBrainKeyConfigured) {
      setHeavyBrainPendingCommand(null);
      setHeavyBrainPrompt({
        status: "missing_api_key",
        risk_level: heavyBrainStatus?.risk_level ?? "R2",
        sends_data_externally: true,
        api_key_configured: false,
        cloud_enabled: Boolean(heavyBrainStatus?.cloud_enabled ?? aiStatus?.cloud?.enabled),
        target_provider: heavyBrainStatus?.target_provider ?? "gemini",
        target_model:
          heavyBrainStatus?.target_model ??
          aiStatus?.cloud?.selected_model ??
          "gemini-2.5-flash",
        reason: "Tryb Heavy Brain wymaga skonfigurowanego klucza Google Gemini API.",
        category: "user_requested",
        sanitized_preview: "",
        redacted: false,
        secrets_redacted_count: 0,
        data_summary: "Brak danych do wysłania — skonfiguruj klucz Gemini API w Settings.",
        settings_hint:
          "Przejdź do Settings → Cloud AI (Gemini), aby dodać klucz API i włączyć eskalację Heavy Brain.",
      });
      return;
    }

    if (heavyBrainPrompt?.status === "missing_api_key" && !heavyBrainPendingCommand) {
      setHeavyBrainPrompt(null);
    }
    setHeavyBrainEnabled(true);
  };

  const handleApproveHeavyBrain = async (consentId: string) => {
    if (!consentId || typeof transport.executeHeavyBrain !== "function") {
      setHeavyBrainPrompt(null);
      setHeavyBrainPendingCommand(null);
      setHeavyBrainNotice({
        kind: "error",
        title: "Heavy Brain niedostępny",
        message: "Backend nie udostępnia obecnie punktu wykonania Heavy Brain.",
      });
      setOrbState("idle");
      return;
    }

    setHeavyBrainBusy(true);
    setHeavyBrainNotice(null);
    setCommandError(null);
    setOrbState("planning");
    try {
      const result = await transport.executeHeavyBrain(consentId, true);
      setHeavyBrainPrompt(null);
      setHeavyBrainPendingCommand(null);

      if (result.status === "completed" && result.task) {
        setAssistantPanelMode("task");
        setCurrentTask(result.task);
        setOrbState(mapTaskToOrbState(result.task, true));
      } else if (result.status === "ast_rejected") {
        setHeavyBrainNotice({
          kind: "warning",
          title: "Kod z Gemini odrzucony przez lokalny walidator AST",
          message: result.message,
          issues: extractAstIssues(result.ast_validation),
          localSecurityNotice: result.local_security_notice,
        });
        setOrbState("idle");
      } else if (result.status === "denied") {
        setHeavyBrainNotice({
          kind: "info",
          title: "Wysłanie do Gemini anulowane",
          message: result.message,
          localSecurityNotice: result.local_security_notice,
        });
        setOrbState("idle");
      } else {
        setHeavyBrainNotice({
          kind: "error",
          title: "Heavy Brain nie mógł przygotować zadania",
          message: result.message,
          localSecurityNotice: result.local_security_notice,
        });
        setOrbState("idle");
      }
    } catch (err) {
      setHeavyBrainPrompt(null);
      setHeavyBrainPendingCommand(null);
      setHeavyBrainNotice({
        kind: "error",
        title: "Błąd eskalacji Heavy Brain",
        message:
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się wykonać żądania Heavy Brain.",
      });
      setOrbState(backendOnline ? "idle" : "error");
    } finally {
      setHeavyBrainBusy(false);
    }
  };

  const handleDenyHeavyBrain = async (consentId: string) => {
    const pendingCmd = heavyBrainPendingCommand;
    setHeavyBrainBusy(true);
    setHeavyBrainNotice(null);
    setCommandError(null);
    try {
      let message = "Anulowano wysłanie do Gemini API. Dane pozostały lokalnie.";
      let localSecurityNotice = "Żadne dane nie zostały wysłane poza 127.0.0.1.";
      if (consentId && typeof transport.executeHeavyBrain === "function") {
        const res = await transport.executeHeavyBrain(consentId, false);
        message = res.message || message;
        localSecurityNotice = res.local_security_notice || localSecurityNotice;
      }
      setHeavyBrainPrompt(null);
      setHeavyBrainPendingCommand(null);
      setHeavyBrainNotice({
        kind: "info",
        title: "Pozostano w trybie lokalnym",
        message,
        localSecurityNotice,
        retryCommand: pendingCmd,
      });
      setOrbState("idle");
    } catch (err) {
      setHeavyBrainPrompt(null);
      setHeavyBrainPendingCommand(null);
      setHeavyBrainNotice({
        kind: "warning",
        title: "Anulowano lokalnie",
        message:
          err instanceof ApiClientError
            ? err.message
            : "Nie udało się zarejestrować odmowy, ale żadne dane nie zostały wysłane.",
        retryCommand: pendingCmd,
      });
      setOrbState("idle");
    } finally {
      setHeavyBrainBusy(false);
    }
  };

  const handleOpenHeavyBrainSettings = () => {
    setHeavyBrainPrompt(null);
    setHeavyBrainNotice(null);
    setView("settings");
  };

  const handleContinueLocalFromHeavyBrain = () => {
    const pendingCmd = heavyBrainPendingCommand;
    setHeavyBrainPrompt(null);
    setHeavyBrainPendingCommand(null);
    setHeavyBrainNotice(null);
    setHeavyBrainEnabled(false);
    if (pendingCmd) {
      void handleSubmitCommand(pendingCmd, { heavyBrainRequested: false, forceLocal: true });
    } else {
      setOrbState("idle");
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
                await submitCommandRef.current(transcript);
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
      startBrowserRecognitionIfAvailable(selectedVoice?.language ?? "pl-PL");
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
    cancelBrowserSpeech();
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
  }, [stopBrowserRecognition, transport]);

  const handleToggleVoiceSession = useCallback(() => {
    if (voiceStatusRef.current?.session_active) {
      void handleStopVoiceSession();
    } else {
      void handleStartVoiceSession();
    }
  }, [handleStartVoiceSession, handleStopVoiceSession]);

  const handleInterruptVoice = useCallback(async () => {
    setVoiceBusy(true);
    cancelBrowserSpeech();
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
  }, [transport]);

  const handleUpdateVoiceSettings = useCallback(
    async (payload: VoiceSettingsUpdatePayload) => {
      setUpdatingVoice(true);
      setSettingsError(null);
      setVoiceFeedback(null);
      if (payload.voice_enabled === false) {
        stopBrowserRecognition();
        cancelBrowserSpeech();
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
    [stopBrowserRecognition, transport]
  );

  const handleTestVoiceSpeak = useCallback(async () => {
    setUpdatingVoice(true);
    setSettingsError(null);
    setVoiceFeedback(null);
    try {
      const resp = await transport.speakVoice({
        text: "Cześć, tutaj AETHER. System głosowy jest gotowy do pracy.",
      });
      setVoiceStatus(resp.status);
      if (resp.fallback_to_browser_tts && !resp.interrupted) {
        speakWithBrowserTts(resp.text, resp.speech_rate, resp.volume, resp.voice_id);
      }
      setVoiceFeedback(
        resp.fallback_to_browser_tts
          ? `Przekazano próbkę głosu (${resp.voice_id}, ${resp.speech_rate.toFixed(1)}x) do syntezy przeglądarkowej.`
          : `Odtworzono próbkę głosu (${resp.voice_id}, ${resp.speech_rate.toFixed(1)}x).`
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
  }, [transport]);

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

  const isCloudActive = Boolean(
    aiStatus?.cloud_active || aiStatus?.active_provider === "gemini"
  );
  const cloudNotice = aiStatus?.cloud_notice ?? aiStatus?.cloud?.warning ?? null;
  const voiceSessionActive = Boolean(voiceStatus?.session_active);
  const voiceDisabled =
    !backendOnline || (voiceStatus !== null && !voiceStatus.settings.voice_enabled);
  const effectiveOrbState: OrbState =
    voiceSessionActive && orbState === "idle" && !streamingAI && !isTaskActive(currentTask)
      ? "listening"
      : orbState;
  const orbLabel = getOrbLabel(
    effectiveOrbState,
    backendOnline,
    currentTask,
    streamingAI,
    streamIsCloud || isCloudActive,
    voiceStatus
  );
  const hasChatContent = messages.length > 0 || streamingAI;
  const showTaskInHud = assistantPanelMode === "task" && currentTask !== null;
  const showChatInHud = assistantPanelMode === "chat" && hasChatContent && !chatDismissed;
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

  return (
    <div className="aether-grid-bg flex min-h-screen flex-col bg-[#0A0B0E] text-[#F2F2F5]">
      <header className="border-b border-white/10 bg-[#0A0B0E]/95 px-4 py-3 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-4xl items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <span
              className={`h-2 w-2 rotate-45 ${
                backendOnline
                  ? "bg-[#9275E8] shadow-[0_0_8px_#7B3FE4]"
                  : "bg-[#E05A6D] shadow-[0_0_8px_#E05A6D]"
              }`}
            />
            <span className="font-mono text-xs font-bold tracking-[0.26em] text-[#F2F2F5]/90">
              AETHER
            </span>
            {isCloudActive && (
              <span
                data-testid="cloud-active-indicator"
                className="inline-flex items-center gap-1.5 rounded-[2px] border border-[#E5A93C]/50 bg-[#E5A93C]/15 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2C97D]"
              >
                <span className="h-1.5 w-1.5 rotate-45 bg-[#E5A93C]" />
                Chmura · Google Gemini
              </span>
            )}
          </div>

          <nav aria-label="Główna nawigacja" className="flex items-center gap-1.5">
            {(
              [
                { id: "assistant", label: "Assistant" },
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
                    ? "border border-[#9275E8]/70 bg-[#7B3FE4]/25 text-[#F2F2F5] shadow-[0_0_18px_-6px_rgba(123,63,228,0.85)]"
                    : "border border-transparent text-[#F2F2F5]/60 hover:border-white/15 hover:bg-[#13151B] hover:text-[#F2F2F5]"
                }`}
              >
                {tab.label}
              </button>
            ))}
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

      <main className="flex flex-1 flex-col items-center justify-center px-4 py-8">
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
                  heavyBrainActive={
                    heavyBrainEnabled || heavyBrainPrompt?.status === "consent_required"
                  }
                />
              }
              heavyBrainEnabled={heavyBrainEnabled}
              heavyBrainAvailable={isHeavyBrainKeyConfigured}
              heavyBrainModel={
                heavyBrainStatus?.target_model ??
                aiStatus?.cloud?.selected_model ??
                "gemini-2.5-flash"
              }
              heavyBrainDisabled={!backendOnline || heavyBrainBusy}
              onToggleHeavyBrain={handleToggleHeavyBrain}
              heavyBrainTile={
                heavyBrainPrompt ? (
                  <HeavyBrainConsentCard
                    prompt={heavyBrainPrompt}
                    busy={heavyBrainBusy}
                    hasPendingCommand={Boolean(heavyBrainPendingCommand)}
                    onApprove={(consentId) => void handleApproveHeavyBrain(consentId)}
                    onDeny={(consentId) => void handleDenyHeavyBrain(consentId)}
                    onOpenSettings={handleOpenHeavyBrainSettings}
                    onContinueLocal={handleContinueLocalFromHeavyBrain}
                    onDismiss={() => {
                      setHeavyBrainPrompt(null);
                      setHeavyBrainPendingCommand(null);
                      setOrbState("idle");
                    }}
                  />
                ) : null
              }
              pluginFactoryTile={
                pendingPluginCandidates.length > 0 ? (
                  <PluginFactoryCard
                    variant="hud"
                    candidatesData={pluginCandidatesData}
                    generating={generatingPlugin}
                    actionCandidateId={pluginFactoryActionId}
                    heavyBrainAvailable={isHeavyBrainKeyConfigured}
                    errorMessage={pluginFactoryError}
                    onInstall={handleInstallPluginCandidate}
                    onReject={handleRejectPluginCandidate}
                    onOpenSettings={() => setView("settings")}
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
                    activeProvider={streamProvider}
                    isCloudResponse={streamIsCloud}
                    streamWarning={streamWarning}
                    onClear={() => void handleClearConversation()}
                    onStopStream={() => {
                      streamAbortRef.current?.abort();
                    }}
                    onDismiss={() => setChatDismissed(true)}
                  />
                ) : null
              }
            />

            {heavyBrainNotice && (
              <div
                data-testid="heavy-brain-notice"
                data-notice-kind={heavyBrainNotice.kind}
                className={`aether-tile-enter aether-tactical-panel aether-chamfer-sm w-full max-w-xl border bg-[#13151B] px-4 py-3 text-xs text-[#F2F2F5] ${
                  heavyBrainNotice.kind === "warning"
                    ? "border-[#E5A93C]/55"
                    : heavyBrainNotice.kind === "error"
                      ? "border-[#E05A6D]/55"
                      : "border-[#7B3FE4]/60"
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <p
                      className={`font-mono text-[11px] font-semibold uppercase tracking-[0.12em] ${
                        heavyBrainNotice.kind === "warning"
                          ? "text-[#F7DC9E]"
                          : heavyBrainNotice.kind === "error"
                            ? "text-[#F4A6B0]"
                            : "text-[#C5B4FA]"
                      }`}
                    >
                      {heavyBrainNotice.title}
                    </p>
                    <p className="leading-relaxed text-[#F2F2F5]/85">{heavyBrainNotice.message}</p>
                  </div>
                  <button
                    type="button"
                    aria-label="Zamknij powiadomienie Heavy Brain"
                    onClick={() => setHeavyBrainNotice(null)}
                    className="aether-cut-sm shrink-0 border border-white/15 bg-[#0A0B0E] px-2 py-1 font-mono text-[11px] text-[#F2F2F5]/65 hover:border-[#9275E8]/70 hover:text-[#F2F2F5]"
                  >
                    ✕
                  </button>
                </div>

                {heavyBrainNotice.issues && heavyBrainNotice.issues.length > 0 && (
                  <ul
                    data-testid="heavy-brain-ast-issues"
                    className="mt-2.5 space-y-1 rounded-[3px] border border-[#E5A93C]/30 bg-[#0A0B0E] p-2.5 font-mono text-[11px] text-[#F7DC9E]"
                  >
                    {heavyBrainNotice.issues.map((issue, idx) => (
                      <li key={idx}>• {issue}</li>
                    ))}
                  </ul>
                )}

                {heavyBrainNotice.localSecurityNotice && (
                  <p className="mt-2 text-[11px] text-[#F2F2F5]/60">
                    {heavyBrainNotice.localSecurityNotice}
                  </p>
                )}

                {heavyBrainNotice.retryCommand && (
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    <button
                      type="button"
                      data-testid="heavy-brain-run-local-after-deny-button"
                      onClick={() => {
                        const cmd = heavyBrainNotice.retryCommand;
                        setHeavyBrainNotice(null);
                        setHeavyBrainEnabled(false);
                        if (cmd) {
                          void handleSubmitCommand(cmd, {
                            heavyBrainRequested: false,
                            forceLocal: true,
                          });
                        }
                      }}
                      className="aether-cut-sm border border-[#7B3FE4]/60 bg-[#0A0B0E] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#C5B4FA] transition hover:border-[#9275E8] hover:text-[#F2F2F5]"
                    >
                      Wykonaj lokalnie
                    </button>
                  </div>
                )}
              </div>
            )}

            {connectionError && (
              <div
                role="alert"
                className="aether-tactical-panel aether-chamfer-sm flex w-full max-w-xl items-center justify-between gap-3 border border-[#E05A6D]/50 bg-[#13151B] px-4 py-3 text-xs text-[#F4A6B0]"
              >
                <span>{connectionError}</span>
                <button
                  type="button"
                  onClick={() => void refreshCore()}
                  className="aether-cut-sm shrink-0 border border-white/15 bg-[#0A0B0E] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5] hover:border-[#9275E8]/70"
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
              onSubmit={handleSubmitCommand}
              disabled={
                !backendOnline ||
                isTaskActive(currentTask) ||
                currentTask?.status === "paused" ||
                streamingAI ||
                heavyBrainBusy
              }
              submitting={submitting}
              commandHistory={commandHistory}
              errorMessage={commandError}
              cloudActive={isCloudActive}
              cloudNotice={cloudNotice}
              voiceSessionActive={voiceSessionActive}
              voiceBusy={voiceBusy}
              voiceDisabled={voiceDisabled}
              voiceShortcut={voiceStatus?.settings.push_to_talk_shortcut ?? "Ctrl+Shift+Space"}
              onToggleVoiceSession={handleToggleVoiceSession}
              visionBusy={visionBusy}
              visionDisabled={!backendOnline}
              onAnalyzeScreen={() => void handleAnalyzeVision({ mode: "general" })}
            />

            {visionResult && (
              <VisionObservationCard
                result={visionResult}
                busy={visionBusy}
                onAnalyze={(opts) => void handleAnalyzeVision(opts)}
                onDismiss={() => setVisionResult(null)}
              />
            )}

            {((messages.length > 0 && !showChatInHud) ||
              (currentTask !== null && !showTaskInHud)) && (
              <div className="flex flex-wrap items-center justify-center gap-2 text-[11px]">
                {messages.length > 0 && !showChatInHud && (
                  <button
                    type="button"
                    data-testid="reopen-chat-btn"
                    onClick={handleOpenChatHud}
                    className="aether-cut-sm border border-[#7B3FE4]/55 bg-[#13151B] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] tabular-nums text-[#C5B4FA] transition hover:border-[#9275E8] hover:text-[#F2F2F5]"
                  >
                    Pokaż rozmowę ({messages.length})
                  </button>
                )}
                {currentTask !== null && !showTaskInHud && (
                  <button
                    type="button"
                    data-testid="reopen-task-btn"
                    onClick={() => setAssistantPanelMode("task")}
                    className="aether-cut-sm border border-white/15 bg-[#13151B] px-3 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/80 transition hover:border-[#9275E8]/70 hover:text-[#F2F2F5]"
                  >
                    Pokaż ostatnie zadanie
                  </button>
                )}
              </div>
            )}

            {backendOnline && aiStatus && !aiStatus.ready && !isCloudActive && (
              <p className="w-full max-w-xl px-1 text-center font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/50">
                Lokalne AI: {aiStatus.status_message}
              </p>
            )}
          </div>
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
            status={statusData}
            diagnostics={diagnosticsData}
            aiStatus={aiStatus}
            voiceStatus={voiceStatus}
            visionStatus={visionStatus}
            pluginsData={pluginsData}
            pluginCandidatesData={pluginCandidatesData}
            permissionsStatus={permissionsStatus}
            registeredTools={registeredTools}
            memoryData={memoryData}
            playbooksData={playbooksData}
            loading={settingsLoading}
            savingModel={savingModel}
            updatingCloud={updatingCloud}
            testingCloud={testingCloud}
            cloudTestResult={cloudTestResult}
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
            onSaveModel={handleSaveModel}
            onUpdateCloudConfig={handleUpdateCloudConfig}
            onTestCloudConnection={handleTestCloudConnection}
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
      </main>
    </div>
  );
}
