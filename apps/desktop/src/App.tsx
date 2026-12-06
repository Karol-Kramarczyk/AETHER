import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityView } from "./components/ActivityView";
import { AetherOrb } from "./components/AetherOrb";
import { AssistantResponseCard } from "./components/AssistantResponseCard";
import { CommandInput } from "./components/CommandInput";
import { OrbHudStage } from "./components/OrbHudStage";
import { SessionRecoveryCard } from "./components/SessionRecoveryCard";
import { SettingsView } from "./components/SettingsView";
import { TaskTile } from "./components/TaskTile";
import { ApiClientError, httpTransport, type AetherTransport } from "./services/apiClient";
import type {
  AIStatusResponse,
  AppView,
  CloudAIConfigUpdatePayload,
  CloudAITestResult,
  ConversationMessage,
  DiagnosticsResponse,
  MemoryCategory,
  MemoryListResponse,
  OrbState,
  PermissionsStatusResponse,
  RegisteredToolInfo,
  SecurityEventRecord,
  SessionRecoveryResponse,
  StatusResponse,
  TaskRecord,
  TaskStatus,
} from "./types/system";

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
  cloudStreaming: boolean
): string {
  if (!backendOnline) {
    return "Brak połączenia z backendem";
  }
  if (streamingAI) {
    return cloudStreaming
      ? "Chmura (Gemini) generuje odpowiedź..."
      : "Lokalny model generuje odpowiedź...";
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
  const [sessionRecovery, setSessionRecovery] = useState<SessionRecoveryResponse | null>(null);
  const [handlingRecovery, setHandlingRecovery] = useState<boolean>(false);
  const [settingsLoading, setSettingsLoading] = useState<boolean>(false);
  const [savingModel, setSavingModel] = useState<boolean>(false);
  const [updatingCloud, setUpdatingCloud] = useState<boolean>(false);
  const [testingCloud, setTestingCloud] = useState<boolean>(false);
  const [cloudTestResult, setCloudTestResult] = useState<CloudAITestResult | null>(null);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  const refreshCore = useCallback(async () => {
    setOrbState("thinking");
    setConnectionError(null);
    try {
      await transport.getHealth();
      const [status, latestTask, aiState, conv, permStatus, recovery] = await Promise.all([
        transport.getStatus(),
        transport.getCurrentTask(),
        transport.getAIStatus(),
        transport.getCurrentConversation(),
        transport.getPermissionsStatus(),
        transport.getSessionRecovery(),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setCurrentTask(latestTask);
      setAIStatus(aiState);
      setPermissionsStatus(permStatus);
      setMessages(conv.messages);
      setSessionRecovery(recovery.recoverable_task ? recovery : null);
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
  }, [transport]);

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

  const loadSettings = useCallback(async () => {
    setSettingsLoading(true);
    setSettingsError(null);
    try {
      const [status, diagnostics, aiState, permStatus, tools, mem] = await Promise.all([
        transport.getStatus(),
        transport.getDiagnostics(),
        transport.getAIStatus(),
        transport.getPermissionsStatus(),
        transport.listTools(),
        transport.listMemories(memoryFilter.category, memoryFilter.query),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setDiagnosticsData(diagnostics);
      setAIStatus(aiState);
      setPermissionsStatus(permStatus);
      setRegisteredTools(tools);
      setMemoryData(mem);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się pobrać diagnostyki systemu."
      );
    } finally {
      setSettingsLoading(false);
    }
  }, [transport, memoryFilter.category, memoryFilter.query]);

  useEffect(() => {
    void refreshCore();
    return () => {
      streamAbortRef.current?.abort();
    };
  }, [refreshCore]);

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
  }, [activeTaskId, pollIntervalMs, transport]);

  useEffect(() => {
    if (view === "activity") {
      void loadActivity(activityFilter);
    } else if (view === "settings") {
      void loadSettings();
    }
  }, [view, activityFilter, loadActivity, loadSettings]);

  const handleSubmitCommand = async (command: string) => {
    setCommandError(null);
    setCommandHistory((prev) => [command, ...prev.filter((item) => item !== command)].slice(0, 15));

    // Routing is decided by the backend planner/AI Engine (single source of truth).
    setSubmitting(true);
    let route: "task" | "chat";
    try {
      route = (await transport.routeCommand(command)).route;
    } catch (err) {
      setCommandError(
        err instanceof ApiClientError ? err.message : "Nie udało się przetworzyć polecenia."
      );
      setOrbState(backendOnline ? "idle" : "error");
      setSubmitting(false);
      return;
    }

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
        const refreshed = await transport.getAIStatus();
        setAIStatus(refreshed);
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

  const isCloudActive = Boolean(
    aiStatus?.cloud_active || aiStatus?.active_provider === "gemini"
  );
  const cloudNotice = aiStatus?.cloud_notice ?? aiStatus?.cloud?.warning ?? null;
  const orbLabel = getOrbLabel(
    orbState,
    backendOnline,
    currentTask,
    streamingAI,
    streamIsCloud || isCloudActive
  );
  const hasChatContent = messages.length > 0 || streamingAI;
  const showTaskInHud = assistantPanelMode === "task" && currentTask !== null;
  const showChatInHud = assistantPanelMode === "chat" && hasChatContent && !chatDismissed;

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
    <div className="flex min-h-screen flex-col bg-[#101114] text-[#F2F2F5]">
      <header className="border-b border-white/10 bg-[#101114]/90 px-4 py-3">
        <div className="mx-auto flex w-full max-w-3xl items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <span
              className={`h-2 w-2 rounded-full ${
                backendOnline ? "bg-[#9275E8]" : "bg-[#E05A6D]"
              }`}
            />
            <span className="text-xs font-semibold tracking-[0.22em] text-[#F2F2F5]/85">
              AETHER
            </span>
            {isCloudActive && (
              <span
                data-testid="cloud-active-indicator"
                className="inline-flex items-center gap-1.5 rounded-full border border-[#E5A93C]/40 bg-[#E5A93C]/15 px-2.5 py-0.5 text-[10px] font-semibold tracking-wide text-[#F2C97D]"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-[#E5A93C]" />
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
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  view === tab.id
                    ? "bg-[#9275E8]/20 text-[#F2F2F5] ring-1 ring-[#9275E8]/50"
                    : "text-[#F2F2F5]/60 hover:bg-[#191A20] hover:text-[#F2F2F5]"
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
          className="border-b border-[#5AC89A]/30 bg-[#5AC89A]/10 px-4 py-2 text-xs text-[#BFEFD9]"
        >
          <div className="mx-auto flex w-full max-w-3xl flex-wrap items-center justify-between gap-2">
            <span>
              Sesja zaufana aktywna ({Math.ceil(permissionsStatus.trusted_session.remaining_seconds / 60)} min) · Narzędzia:{" "}
              <strong>{permissionsStatus.trusted_session.allowed_tools.join(", ")}</strong>
            </span>
            <button
              type="button"
              disabled={updatingPermissions}
              onClick={() => void handleRevokeTrustedSession()}
              className="rounded-md border border-[#5AC89A]/40 bg-[#101114] px-2.5 py-1 text-[11px] font-medium text-[#F2F2F5] hover:border-[#E05A6D]/60"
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
              orb={<AetherOrb state={orbState} label={orbLabel} />}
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

            {connectionError && (
              <div
                role="alert"
                className="flex w-full max-w-xl items-center justify-between gap-3 rounded-xl border border-[#E05A6D]/30 bg-[#191A20] px-4 py-3 text-xs text-[#F4A6B0]"
              >
                <span>{connectionError}</span>
                <button
                  type="button"
                  onClick={() => void refreshCore()}
                  className="shrink-0 rounded-lg border border-white/10 bg-[#101114] px-3 py-1 text-[#F2F2F5] hover:border-[#9275E8]/50"
                >
                  Połącz ponownie
                </button>
              </div>
            )}

            <CommandInput
              onSubmit={handleSubmitCommand}
              disabled={
                !backendOnline ||
                isTaskActive(currentTask) ||
                currentTask?.status === "paused" ||
                streamingAI
              }
              submitting={submitting}
              commandHistory={commandHistory}
              errorMessage={commandError}
              cloudActive={isCloudActive}
              cloudNotice={cloudNotice}
            />

            {((messages.length > 0 && !showChatInHud) ||
              (currentTask !== null && !showTaskInHud)) && (
              <div className="flex flex-wrap items-center justify-center gap-2 text-[11px]">
                {messages.length > 0 && !showChatInHud && (
                  <button
                    type="button"
                    data-testid="reopen-chat-btn"
                    onClick={handleOpenChatHud}
                    className="rounded-lg border border-[#9275E8]/35 bg-[#191A20] px-3 py-1 font-medium text-[#C5B4FA] transition hover:border-[#9275E8]/70 hover:text-[#F2F2F5]"
                  >
                    Pokaż rozmowę ({messages.length})
                  </button>
                )}
                {currentTask !== null && !showTaskInHud && (
                  <button
                    type="button"
                    data-testid="reopen-task-btn"
                    onClick={() => setAssistantPanelMode("task")}
                    className="rounded-lg border border-white/10 bg-[#191A20] px-3 py-1 font-medium text-[#F2F2F5]/75 transition hover:border-[#9275E8]/50 hover:text-[#F2F2F5]"
                  >
                    Pokaż ostatnie zadanie
                  </button>
                )}
              </div>
            )}

            {backendOnline && aiStatus && !aiStatus.ready && !isCloudActive && (
              <p className="w-full max-w-xl px-1 text-center text-[11px] text-[#F2F2F5]/50">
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
            permissionsStatus={permissionsStatus}
            registeredTools={registeredTools}
            memoryData={memoryData}
            loading={settingsLoading}
            savingModel={savingModel}
            updatingCloud={updatingCloud}
            testingCloud={testingCloud}
            cloudTestResult={cloudTestResult}
            updatingPermissions={updatingPermissions}
            updatingMemory={updatingMemory}
            errorMessage={settingsError}
            onRefresh={() => void loadSettings()}
            onSaveModel={handleSaveModel}
            onUpdateCloudConfig={handleUpdateCloudConfig}
            onTestCloudConnection={handleTestCloudConnection}
            onToggleR1AutoAllow={handleToggleR1AutoAllow}
            onStartTrustedSession={handleStartTrustedSession}
            onRevokeTrustedSession={handleRevokeTrustedSession}
            onFilterMemory={handleFilterMemory}
            onCreateMemory={handleCreateMemory}
            onUpdateMemory={handleUpdateMemory}
            onDeleteMemory={handleDeleteMemory}
            onClearMemoryCategory={handleClearMemoryCategory}
            onRefreshMemoryProbes={handleRefreshMemoryProbes}
          />
        )}
      </main>
    </div>
  );
}
