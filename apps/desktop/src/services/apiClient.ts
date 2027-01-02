import { isTauriRuntime, tauriApiRequest, tauriApiStream } from "./tauriBridge";
import type {
  AuditData,
  HudData,
  MachineLoad,
  OrbitalAudio,
  RiskLevelId,
  ToolRun,
  VaultNote,
  VaultNoteInput,
  AutostartStatus,
  HostActionPreview,
  HostActionResult,
  SentinelDetection,
  LanguageChoice,
  LanguageStatus,
  AetherSpaceFrameResponse,
  AetherSpaceSettings,
  AetherSpaceStatus,
  AIChatStreamEvent,
  AIStatusResponse,
  ApprovalRequestRecord,
  ChatModeId,
  ClipboardActionType,
  ClipboardHistoryResponse,
  ClipboardMonitorResponse,
  ComputerSettings,
  ConversationListResponse,
  CommandRouteRequest,
  CommandRouteResponse,
  ConversationResponse,
  CustomPromptResponse,
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  DiagnosticsResponse,
  EnvironmentResumeCheck,
  GeminiAIConfigUpdatePayload,
  GeminiAITestResult,
  HealthResponse,
  HandSteeringSettingsUpdate,
  HandSteeringStatus,
  KillSwitchResponse,
  LiveSnapshot,
  OpenedReference,
  MemoryCategory,
  MemoryEntryRecord,
  MemoryListResponse,
  PageWatcherAlert,
  PermissionsStatusResponse,
  PlaybookCreatePayload,
  PlaybookDeleteResponse,
  PlaybookItem,
  PlaybookListResponse,
  PluginCandidate,
  PluginCandidateInstallResponse,
  PluginCandidateListResponse,
  PluginCandidateRejectResponse,
  PluginConfig,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  PluginRecord,
  PluginRunResponse,
  RegionAnalysisResponse,
  RegisteredToolInfo,
  RemindersResponse,
  RoutineInput,
  RoutinesResponse,
  MicrophoneState,
  QuickContextResult,
  UpdateCheckResult,
  Scene,
  SceneShortcut,
  SceneStep,
  ScreenPickImage,
  ScreenRegion,
  SecurityEventRecord,
  SessionRecoveryResponse,
  InputDevice,
  InputLevel,
  StandbyTestResult,
  StatusResponse,
  SystemMetrics,
  TTSConfigPayload,
  TTSOverview,
  TaskRecord,
  TaskStatus,
  TrustedSessionRecord,
  VisionAnalysisResponse,
  VisionAnalyzePayload,
  VisionMode,
  VisionStatusResponse,
  AIUsageResponse,
  BackupCounts,
  ContextRule,
  DndStatus,
  DocumentAction,
  DocumentAnswer,
  ExtractedDocument,
  KnowledgeStatus,
  LocalAnswer,
  MediaAction,
  NotificationsResponse,
  OrbWidgetData,
  SearchResult,
  UsageStats,
  VoiceLevel,
  WatcherConfig,
  WatchersResponse,
  VoiceNote,
  VoiceSettingsUpdatePayload,
  VoiceSpeakPayload,
  VoiceSpeakResponse,
  VoiceStatusResponse,
  VoiceUtterancePayload,
  VoiceUtteranceResponse,
  Workspace,
  XPStats,
  XPSource,
  XttsConfigPayload,
  XttsStatus,
  ExtensionCatalogResponse,
  ExtensionInstallPreview,
  ExtensionSandboxUIResponse,
  ExtensionSourceRecord,
  InstalledExtensionRecord,
  InstalledExtensionsResponse,
} from "../types/system";

export class ApiClientError extends Error {
  readonly statusCode: number | null;

  constructor(message: string, statusCode: number | null = null) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
  }
}

export interface AetherTransport {
  getHealth(): Promise<HealthResponse>;
  getStatus(): Promise<StatusResponse>;
  getDiagnostics(): Promise<DiagnosticsResponse>;
  createTask(command: string): Promise<TaskRecord>;
  getCurrentTask(): Promise<TaskRecord | null>;
  listTasks(statusFilter?: TaskStatus): Promise<TaskRecord[]>;
  getTask(taskId: string): Promise<TaskRecord>;
  pauseTask(taskId: string): Promise<TaskRecord>;
  resumeTask(taskId: string): Promise<TaskRecord>;
  cancelTask(taskId: string): Promise<TaskRecord>;
  getAIStatus(): Promise<AIStatusResponse>;
  updateAIConfig(payload: GeminiAIConfigUpdatePayload): Promise<AIStatusResponse>;
  testAIConnection(): Promise<GeminiAITestResult>;
  getCurrentConversation(): Promise<ConversationResponse>;
  clearCurrentConversation(): Promise<ConversationResponse>;
  streamAIChat(
    message: string,
    onEvent: (event: AIChatStreamEvent) => void,
    signal?: AbortSignal,
    /** Let the backend read the reply aloud, sentence by sentence, while it streams. */
    speak?: boolean,
    chatMode?: ChatModeId | null
  ): Promise<void>;
  routeCommand(command: string): Promise<CommandRouteResponse>;
  listTools(): Promise<RegisteredToolInfo[]>;
  getPermissionsStatus(): Promise<PermissionsStatusResponse>;
  updatePermissionPolicy(r1AutoAllow: boolean): Promise<PermissionsStatusResponse>;
  decideApproval(
    approvalId: string,
    approved: boolean,
    reason?: string
  ): Promise<ApprovalRequestRecord>;
  startTrustedSession(
    durationMinutes: number,
    allowedTools: string[]
  ): Promise<TrustedSessionRecord>;
  revokeTrustedSession(): Promise<PermissionsStatusResponse>;
  listSecurityEvents(): Promise<SecurityEventRecord[]>;
  listMemories(category?: MemoryCategory, query?: string): Promise<MemoryListResponse>;
  createMemory(payload: {
    category: MemoryCategory;
    key: string;
    title: string;
    content: string;
    source?: string;
    confirmed?: boolean;
  }): Promise<MemoryEntryRecord>;
  updateMemory(
    entryId: string,
    payload: { title?: string; content?: string; confirmed?: boolean }
  ): Promise<MemoryEntryRecord>;
  deleteMemory(entryId: string): Promise<void>;
  clearMemoryCategory(category: MemoryCategory): Promise<{ category: string; deleted_count: number }>;
  refreshMemory(): Promise<{ system: MemoryEntryRecord; project: MemoryEntryRecord }>;
  getPlaybooks?(): Promise<PlaybookListResponse>;
  createPlaybook?(payload: PlaybookCreatePayload): Promise<PlaybookItem>;
  deletePlaybook?(playbookId: string): Promise<PlaybookDeleteResponse>;
  getSessionRecovery(): Promise<SessionRecoveryResponse>;
  resumeRecoveredTask(taskId: string): Promise<{ task: TaskRecord; environment_check: EnvironmentResumeCheck }>;
  dismissRecoveredTask(taskId: string): Promise<TaskRecord>;
  getVoiceStatus(): Promise<VoiceStatusResponse>;
  updateVoiceSettings(payload: VoiceSettingsUpdatePayload): Promise<VoiceStatusResponse>;
  startVoiceSession(): Promise<VoiceStatusResponse>;
  stopVoiceSession(): Promise<VoiceStatusResponse>;
  interruptVoice(): Promise<VoiceStatusResponse>;
  /** Ends the session and keeps the microphone closed (wake word included) until the user resumes it. */
  pauseListening?(): Promise<VoiceStatusResponse>;
  getAIUsage?(): Promise<AIUsageResponse>;
  extractDocument?(filename: string, contentBase64: string): Promise<ExtractedDocument>;
  /** Sends document text to Gemini; call only after the user has explicitly consented. */
  askDocument?(
    documentId: string,
    action: DocumentAction,
    question?: string
  ): Promise<DocumentAnswer>;
  forgetDocument?(documentId: string): Promise<{ removed: boolean }>;
  speakVoice(payload: VoiceSpeakPayload): Promise<VoiceSpeakResponse>;
  submitVoiceUtterance(payload: VoiceUtterancePayload): Promise<VoiceUtteranceResponse>;
  getVisionStatus(): Promise<VisionStatusResponse>;
  analyzeVision(payload: VisionAnalyzePayload): Promise<VisionAnalysisResponse>;
  listPlugins(): Promise<PluginListResponse>;
  refreshPlugins(): Promise<PluginListResponse>;
  validatePlugin(pluginId: string): Promise<PluginRecord>;
  testPlugin(pluginId: string): Promise<PluginRecord>;
  acceptPlugin(pluginId: string): Promise<PluginRecord>;
  enablePlugin(pluginId: string): Promise<PluginRecord>;
  disablePlugin(pluginId: string): Promise<PluginRecord>;
  revokePlugin(pluginId: string): Promise<PluginRecord>;
  getPluginCandidates?(): Promise<PluginCandidateListResponse>;
  generatePluginCandidate?(payload: PluginFactoryGeneratePayload): Promise<PluginCandidate>;
  installPluginCandidate?(candidateId: string): Promise<PluginCandidateInstallResponse>;
  rejectPluginCandidate?(candidateId: string): Promise<PluginCandidateRejectResponse>;
  triggerKillSwitch?(): Promise<KillSwitchResponse>;
  getDesktopSettings?(): Promise<DesktopSettings>;
  updateDesktopSettings?(payload: DesktopSettingsUpdatePayload): Promise<DesktopSettings>;
  monitorClipboard?(): Promise<ClipboardMonitorResponse>;
  /** Starts a task; the text leaves the computer only after consent on the TaskTile. */
  startClipboardAction?(
    action: ClipboardActionType,
    text?: string,
    historyId?: string
  ): Promise<TaskRecord>;
  /** Kept only in backend memory; texts that look like secrets never get there. */
  getClipboardHistory?(): Promise<ClipboardHistoryResponse>;
  clearClipboardHistory?(): Promise<ClipboardHistoryResponse>;
  copyFromClipboardHistory?(id: string): Promise<unknown>;
  /** Shows the marking overlay and waits for the user; `null` means they cancelled. */
  pickScreenRegion?(): Promise<ScreenRegion | null>;
  /** `ocr_only` stays on this computer; other modes start a task that asks for R2 consent. */
  analyzeScreenRegion?(ref: string, mode: VisionMode): Promise<RegionAnalysisResponse>;
  /** Loudness of speech or the microphone, about 16 times a second; ends when both are quiet. */
  streamVoiceLevel?(onLevel: (level: VoiceLevel) => void, signal: AbortSignal): Promise<void>;
  runPluginTool?(
    pluginId: string,
    tool: string,
    args?: Record<string, unknown>
  ): Promise<PluginRunResponse>;
  getPluginConfig?(pluginId: string): Promise<PluginConfig>;
  savePluginConfig?(pluginId: string, values: Record<string, unknown>): Promise<PluginConfig>;
  dismissAlert?(id: string): Promise<RemindersResponse>;
  getWorkspaces?(): Promise<Workspace[]>;
  /** Saves the windows that are open right now; with an id it replaces that layout. */
  saveWorkspace?(
    payload: { name: string; volume: boolean; preferences: boolean },
    id?: string
  ): Promise<Workspace[]>;
  deleteWorkspace?(id: string): Promise<Workspace[]>;
  runWorkspace?(id: string): Promise<TaskRecord>;
  /** `null` flips the current state. */
  setStandby?(enabled: boolean | null): Promise<VoiceStatusResponse>;
  testStandby?(): Promise<StandbyTestResult>;
  getInputDevices?(): Promise<{ devices: InputDevice[] }>;
  /** Microphone level for Settings; the microphone is released when `signal` aborts. */
  streamInputLevel?(onLevel: (level: InputLevel) => void, signal: AbortSignal): Promise<void>;
  getTTS?(): Promise<TTSOverview>;
  getXtts?(): Promise<XttsStatus>;
  updateXtts?(payload: XttsConfigPayload): Promise<XttsStatus>;
  updateTTS?(payload: TTSConfigPayload): Promise<TTSOverview>;
  findGeminiTTSModels?(): Promise<TTSOverview>;
  findElevenLabsVoices?(): Promise<TTSOverview>;
  downloadPiperVoice?(voice: string): Promise<TTSOverview>;
  downloadSupertonic?(): Promise<TTSOverview>;
  downloadSpeechModel?(): Promise<VoiceStatusResponse>;
  getLiveSnapshot?(): Promise<LiveSnapshot>;
  /** Opens one of the fixed pages; there is no way to pass an address. */
  openReference?(target: "wikipedia_python", lang: "pl" | "en"): Promise<OpenedReference>;
  getComputerSettings?(): Promise<ComputerSettings>;
  updateComputerSettings?(payload: {
    dry_run?: boolean;
    files_root?: string;
  }): Promise<ComputerSettings>;
  getReminders?(): Promise<RemindersResponse>;
  /** Cancels an active reminder or dismisses one that has fired. */
  removeReminder?(id: string): Promise<RemindersResponse>;
  pauseReminder?(id: string): Promise<RemindersResponse>;
  resumeReminder?(id: string): Promise<RemindersResponse>;
  getHud?(): Promise<HudData>;
  getAudit?(risk?: RiskLevelId): Promise<AuditData>;
  undoOperation?(id: "files" | "layout"): Promise<ToolRun>;
  getVault?(query?: string): Promise<VaultNote[]>;
  saveVaultNote?(note: VaultNoteInput): Promise<ToolRun>;
  deleteVaultNote?(id: number): Promise<ToolRun>;
  exportVault?(folder: string): Promise<ToolRun>;
  getOrbitalTelemetry?(): Promise<MachineLoad>;
  getOrbitalAudio?(): Promise<OrbitalAudio>;
  setOrbitalAudio?(change: { program?: string; volume?: number; muted?: boolean }): Promise<ToolRun>;
  /** One mute for Windows and AETHER. */
  getMicrophone?(): Promise<MicrophoneState>;
  toggleMicrophone?(): Promise<MicrophoneState>;
  muteMicrophone?(muted: boolean): Promise<MicrophoneState>;
  getCustomPrompt?(): Promise<CustomPromptResponse>;
  saveCustomPrompt?(instructions: string): Promise<CustomPromptResponse>;
  openCustomPromptFile?(): Promise<CustomPromptResponse>;
  getWatchers?(): Promise<WatchersResponse>;
  saveWatchers?(config: WatcherConfig): Promise<WatchersResponse>;
  stopWatching?(id: string): Promise<WatchersResponse>;
  getSceneShortcut?(): Promise<SceneShortcut>;
  setSceneShortcut?(sceneId: string | null): Promise<SceneShortcut>;
  runSceneShortcut?(): Promise<TaskRecord>;
  /** Reads the clipboard in the backend and gives a local verdict; Gemini answers in a task after consent. */
  quickContext?(): Promise<QuickContextResult>;
  /** Saves the text from the clipboard in the vault of notes, without AI. */
  saveClipboardNote?(): Promise<ToolRun>;
  /** Asks GitHub for the newest release; only after a click. */
  checkForUpdates?(): Promise<UpdateCheckResult>;
  /** Opens the installer found by the last check in the browser. */
  openUpdatePage?(): Promise<ToolRun>;
  getScenes?(): Promise<Scene[]>;
  saveScene?(scene: { id?: string; name: string; steps: SceneStep[] }): Promise<Scene[]>;
  deleteScene?(id: string): Promise<Scene[]>;
  runScene?(id: string): Promise<TaskRecord>;
  listConversations?(query?: string): Promise<ConversationListResponse>;
  /** Starts an empty conversation and keeps the previous one in history. */
  startConversation?(): Promise<ConversationResponse>;
  openConversation?(id: string): Promise<ConversationResponse>;
  deleteConversation?(id: string): Promise<{ deleted: boolean }>;
  /** Only the latest deletion, for a short while. */
  restoreConversation?(id: string): Promise<{ restored: boolean }>;
  pinConversation?(id: string, pinned: boolean): Promise<{ pinned: boolean }>;
  exportConversation?(id: string): Promise<{ path: string; filename: string }>;
  getSystemMetrics?(): Promise<SystemMetrics>;
  getAetherSpaceStatus?(): Promise<AetherSpaceStatus>;
  updateAetherSpaceSettings?(payload: Partial<AetherSpaceSettings>): Promise<AetherSpaceStatus>;
  startAetherSpace?(): Promise<AetherSpaceStatus>;
  stopAetherSpace?(): Promise<AetherSpaceStatus>;
  /** Waits for a preview frame newer than `after`. */
  getAetherSpaceFrame?(after: number): Promise<AetherSpaceFrameResponse>;
  getHandSteeringStatus?(): Promise<HandSteeringStatus>;
  updateHandSteeringSettings?(payload: HandSteeringSettingsUpdate): Promise<HandSteeringStatus>;
  startHandSteering?(): Promise<HandSteeringStatus>;
  stopHandSteering?(): Promise<HandSteeringStatus>;
  getRoutines?(): Promise<RoutinesResponse>;
  saveRoutine?(routine: RoutineInput, id?: string): Promise<RoutinesResponse>;
  deleteRoutine?(id: string): Promise<RoutinesResponse>;
  /** Only the latest deletion can be undone. */
  restoreRoutine?(id: string): Promise<RoutinesResponse>;
  routineAction?(id: string, action: "pause" | "resume" | "run-now"): Promise<RoutinesResponse>;
  setGreeting?(enabled: boolean): Promise<RoutinesResponse>;
  /** Speaks at most once a day and only when the user turned the greeting on. */
  greet?(): Promise<{ text: string | null }>;
  getKnowledge?(): Promise<KnowledgeStatus>;
  setKnowledgeFolders?(folders: string[]): Promise<KnowledgeStatus>;
  refreshKnowledge?(): Promise<KnowledgeStatus>;
  /** Fragments are chosen locally; the returned task waits for R2 consent before Gemini sees them. */
  askKnowledge?(question: string): Promise<TaskRecord>;
  getNotifications?(): Promise<NotificationsResponse>;
  readNotifications?(): Promise<NotificationsResponse>;
  clearNotifications?(): Promise<NotificationsResponse>;
  setDnd?(enabled: boolean): Promise<DndStatus>;
  getContextRules?(): Promise<ContextRule[]>;
  saveContextRules?(rules: ContextRule[]): Promise<ContextRule[]>;
  getOrbWidget?(): Promise<OrbWidgetData>;
  controlMedia?(action: MediaAction): Promise<PluginRunResponse>;
  /** Opens the overlay of region capture and puts the recognized text on the clipboard, all offline. */
  copyRegionText?(): Promise<{ cancelled: boolean; text: string; copied: boolean }>;
  getVoiceNote?(): Promise<VoiceNote>;
  startVoiceNote?(): Promise<VoiceNote>;
  stopVoiceNote?(): Promise<VoiceNote>;
  discardVoiceNote?(): Promise<VoiceNote>;
  readDocumentImage?(documentId: string): Promise<{ text: string }>;
  getLocalModels?(): Promise<string[]>;
  compareWithLocal?(question: string): Promise<LocalAnswer>;
  searchEverything?(query: string): Promise<SearchResult[]>;
  getUsageStats?(): Promise<UsageStats>;
  exportBackup?(): Promise<{ path: string; counts: BackupCounts }>;
  previewBackup?(content: string): Promise<BackupCounts>;
  importBackup?(content: string): Promise<{ added: BackupCounts; skipped: number }>;
  getExtensionCatalog?(params?: {
    query?: string;
    category?: string;
    checkRemote?: boolean;
  }): Promise<ExtensionCatalogResponse>;
  getInstalledExtensions?(): Promise<InstalledExtensionsResponse>;
  previewExtensionInstall?(extensionId: string): Promise<{ stage: "preview"; preview: ExtensionInstallPreview }>;
  confirmExtensionInstall?(payload: {
    extension_id: string;
    consent_level: "R2" | "R3";
    accept_python_deps?: boolean;
  }): Promise<{ stage: "installed"; extension: InstalledExtensionRecord }>;
  toggleExtension?(extensionId: string, enabled: boolean): Promise<{ extension: InstalledExtensionRecord }>;
  updateExtension?(
    extensionId: string,
    payload: { consent_level: "R2" | "R3"; accept_python_deps?: boolean }
  ): Promise<{ extension: InstalledExtensionRecord }>;
  uninstallExtension?(
    extensionId: string,
    keepData?: boolean
  ): Promise<{ id: string; uninstalled: boolean; keep_data: boolean }>;
  listExtensionSources?(): Promise<{ sources: ExtensionSourceRecord[] }>;
  addExtensionSource?(name: string, url: string): Promise<{ source: ExtensionSourceRecord }>;
  removeExtensionSource?(sourceId: string): Promise<{ id: string; removed: boolean }>;
  getExtensionSandboxUI?(extensionId: string): Promise<ExtensionSandboxUIResponse>;
  getExtensionState?(extensionId: string): Promise<{ id: string; state: Record<string, unknown> }>;
  saveExtensionState?(
    extensionId: string,
    state: Record<string, unknown>
  ): Promise<{ id: string; state: Record<string, unknown> }>;
  runExtensionTool?(
    extensionId: string,
    tool: string,
    args?: Record<string, unknown>,
    confirmedRisk?: "R2" | "R3"
  ): Promise<{ id: string; tool: string; result: Record<string, unknown> }>;
  getScratchpad?(): Promise<{ content: string }>;
  saveScratchpad?(content: string): Promise<{ content: string; saved: boolean }>;
  pickScreenImage?(): Promise<ScreenPickImage>;
  captureDesktopImage?(): Promise<ScreenPickImage>;
  getXPStats?(): Promise<XPStats>;
  awardXP?(source: XPSource): Promise<XPStats>;
  unlockExtension?(extensionId: string): Promise<XPStats>;
  previewHostAction?(extensionId: string, action: string, args: Record<string, unknown>): Promise<HostActionPreview>;
  runHostAction?(
    extensionId: string,
    action: string,
    args: Record<string, unknown>,
    confirmedRisk?: "R2" | "R3"
  ): Promise<HostActionResult>;
  waitForSentinelAlert?(shownId: number): Promise<{ watching: boolean; alert: SentinelDetection | null }>;
  closeSentinelAlert?(alertId: number): Promise<unknown>;
  waitForPageWatcherAlert?(shownId: number): Promise<{ watching: boolean; alert: PageWatcherAlert | null }>;
  closePageWatcherAlert?(alertId: number): Promise<unknown>;
  openPageWatcherAlert?(alertId: number): Promise<{ result?: unknown; task?: TaskRecord }>;
  getAutostart?(): Promise<AutostartStatus>;
  repairAutostart?(): Promise<AutostartStatus & { removed: string[] }>;
  getLanguage?(): Promise<LanguageStatus>;
  setLanguage?(choice: LanguageChoice): Promise<LanguageStatus>;
}

async function parseErrorDetail(response: Response): Promise<string> {
  let detail = `HTTP ${response.status}`;
  try {
    const payload = (await response.json()) as { detail?: string };
    if (payload.detail) {
      detail = payload.detail;
    }
  } catch {
    // Preserve generic HTTP status when response body is not JSON.
  }
  return detail;
}

async function requestJson<T>(
  url: string,
  options: {
    method: "GET" | "POST" | "PUT" | "DELETE";
    protectedEndpoint: boolean;
    body?: unknown;
  }
): Promise<T> {
  if (isTauriRuntime()) {
    let proxyResp: { status: number; body: string };
    try {
      proxyResp = await tauriApiRequest(options.method, url, options.body);
    } catch {
      throw new ApiClientError("Brak połączenia z lokalnym backendem AETHER.");
    }
    if (proxyResp.status < 200 || proxyResp.status >= 300) {
      let detail = `HTTP ${proxyResp.status}`;
      try {
        const parsed = JSON.parse(proxyResp.body) as { detail?: string };
        if (parsed.detail) {
          detail = parsed.detail;
        }
      } catch {
        // Preserve HTTP status detail
      }
      throw new ApiClientError(detail, proxyResp.status);
    }
    return JSON.parse(proxyResp.body) as T;
  }

  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (options.protectedEndpoint) {
    headers["X-Aether-UI"] = "1";
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method: options.method,
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      credentials: "omit",
    });
  } catch {
    throw new ApiClientError("Brak połączenia z lokalnym backendem AETHER.");
  }

  if (!response.ok) {
    throw new ApiClientError(await parseErrorDetail(response), response.status);
  }

  return (await response.json()) as T;
}

/** Shorthand for protected JSON endpoints. */
function send<T>(method: "GET" | "POST" | "PUT" | "DELETE", url: string, body?: unknown): Promise<T> {
  return requestJson<T>(url, { method, protectedEndpoint: true, body });
}

function parseSseBlock(block: string): AIChatStreamEvent | null {
  let eventName = "";
  const dataLines: string[] = [];
  for (const rawLine of block.split(/\r?\n/)) {
    if (rawLine.startsWith("event:")) {
      eventName = rawLine.slice(6).trim();
    } else if (rawLine.startsWith("data:")) {
      dataLines.push(rawLine.slice(5).trim());
    }
  }
  if (!eventName || dataLines.length === 0) {
    return null;
  }
  const parsed = JSON.parse(dataLines.join("\n")) as unknown;
  return { event: eventName, data: parsed } as AIChatStreamEvent;
}

/** Buffers raw SSE text into blank-line separated frames; shared by the fetch and Tauri transports. */
function createSseFrameReader(onEvent: (event: AIChatStreamEvent) => void) {
  let buffer = "";
  const emit = (block: string) => {
    const parsed = parseSseBlock(block);
    if (parsed) {
      onEvent(parsed);
    }
  };
  return {
    push(text: string) {
      buffer += text;
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? "";
      parts.forEach(emit);
    },
    flush() {
      const trailing = buffer.trim();
      buffer = "";
      if (trailing) {
        emit(trailing);
      }
    },
  };
}

export function getPlaybooks(): Promise<PlaybookListResponse> {
  return requestJson<PlaybookListResponse>("/api/v1/memory/playbooks", {
    method: "GET",
    protectedEndpoint: true,
  });
}

export function createPlaybook(payload: PlaybookCreatePayload): Promise<PlaybookItem> {
  return requestJson<PlaybookItem>("/api/v1/memory/playbooks", {
    method: "POST",
    protectedEndpoint: true,
    body: payload,
  });
}

export function deletePlaybook(playbookId: string): Promise<PlaybookDeleteResponse> {
  return requestJson<PlaybookDeleteResponse>(
    `/api/v1/memory/playbooks/${encodeURIComponent(playbookId)}`,
    {
      method: "DELETE",
      protectedEndpoint: true,
    }
  );
}

export function getPluginCandidates(): Promise<PluginCandidateListResponse> {
  return requestJson<PluginCandidateListResponse>("/api/v1/plugins/factory/candidates", {
    method: "GET",
    protectedEndpoint: true,
  });
}

export function generatePluginCandidate(
  payload: PluginFactoryGeneratePayload
): Promise<PluginCandidate> {
  return requestJson<PluginCandidate>("/api/v1/plugins/factory/generate", {
    method: "POST",
    protectedEndpoint: true,
    body: payload,
  });
}

export function installPluginCandidate(
  candidateId: string
): Promise<PluginCandidateInstallResponse> {
  return requestJson<PluginCandidateInstallResponse>(
    `/api/v1/plugins/factory/candidates/${encodeURIComponent(candidateId)}/install`,
    {
      method: "POST",
      protectedEndpoint: true,
    }
  );
}

export function rejectPluginCandidate(
  candidateId: string
): Promise<PluginCandidateRejectResponse> {
  return requestJson<PluginCandidateRejectResponse>(
    `/api/v1/plugins/factory/candidates/${encodeURIComponent(candidateId)}/reject`,
    {
      method: "POST",
      protectedEndpoint: true,
    }
  );
}

/** Server-sent JSON objects of one kind, without event names. */
async function streamJson<T>(
  path: string,
  body: unknown,
  onItem: (item: T) => void,
  signal: AbortSignal
): Promise<void> {
  let buffer = "";
  const push = (text: string) => {
    buffer += text;
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (line.startsWith("data:")) {
        onItem(JSON.parse(line.slice(5)) as T);
      }
    }
  };
  if (isTauriRuntime()) {
    return tauriApiStream(path, body, push, signal);
  }
  const response = await fetch(path, {
    method: "POST",
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
      "X-Aether-UI": "1",
    },
    body: JSON.stringify(body),
    credentials: "omit",
    signal,
  });
  if (!response.ok || !response.body) {
    throw new ApiClientError(await parseErrorDetail(response), response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  for (let part = await reader.read(); !part.done; part = await reader.read()) {
    push(decoder.decode(part.value, { stream: true }));
  }
}

/**
 * Stage 3 HTTP transport routed through the local Node/Vite proxy
 * (or future Tauri IPC host) with zero secrets in browser memory.
 */
export const httpTransport: AetherTransport = {
  getHealth: () =>
    requestJson<HealthResponse>("/health", { method: "GET", protectedEndpoint: false }),

  getStatus: () =>
    requestJson<StatusResponse>("/api/v1/status", { method: "GET", protectedEndpoint: true }),

  getDiagnostics: () =>
    requestJson<DiagnosticsResponse>("/api/v1/diagnostics", {
      method: "GET",
      protectedEndpoint: true,
    }),

  createTask: async (command: string) => {
    const data = await requestJson<{ task: TaskRecord }>("/api/v1/tasks", {
      method: "POST",
      protectedEndpoint: true,
      body: { command },
    });
    return data.task;
  },

  getCurrentTask: async () => {
    const data = await requestJson<{ task: TaskRecord | null }>("/api/v1/tasks/current", {
      method: "GET",
      protectedEndpoint: true,
    });
    return data.task;
  },

  listTasks: async (statusFilter?: TaskStatus) => {
    const query = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
    const data = await requestJson<{ tasks: TaskRecord[] }>(`/api/v1/tasks${query}`, {
      method: "GET",
      protectedEndpoint: true,
    });
    return data.tasks;
  },

  getTask: async (taskId: string) => {
    const data = await requestJson<{ task: TaskRecord }>(
      `/api/v1/tasks/${encodeURIComponent(taskId)}`,
      { method: "GET", protectedEndpoint: true }
    );
    return data.task;
  },

  pauseTask: async (taskId: string) => {
    const data = await requestJson<{ task: TaskRecord }>(
      `/api/v1/tasks/${encodeURIComponent(taskId)}/pause`,
      { method: "POST", protectedEndpoint: true }
    );
    return data.task;
  },

  resumeTask: async (taskId: string) => {
    const data = await requestJson<{ task: TaskRecord }>(
      `/api/v1/tasks/${encodeURIComponent(taskId)}/resume`,
      { method: "POST", protectedEndpoint: true }
    );
    return data.task;
  },

  cancelTask: async (taskId: string) => {
    const data = await requestJson<{ task: TaskRecord }>(
      `/api/v1/tasks/${encodeURIComponent(taskId)}/cancel`,
      { method: "POST", protectedEndpoint: true }
    );
    return data.task;
  },

  getAIStatus: () =>
    requestJson<AIStatusResponse>("/api/v1/ai/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updateAIConfig: (payload: GeminiAIConfigUpdatePayload) =>
    requestJson<AIStatusResponse>("/api/v1/ai/config", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  testAIConnection: () =>
    requestJson<GeminiAITestResult>("/api/v1/ai/test", {
      method: "POST",
      protectedEndpoint: true,
    }),

  getCurrentConversation: () =>
    requestJson<ConversationResponse>("/api/v1/ai/conversations/current", {
      method: "GET",
      protectedEndpoint: true,
    }),

  clearCurrentConversation: () =>
    requestJson<ConversationResponse>("/api/v1/ai/conversations/current", {
      method: "DELETE",
      protectedEndpoint: true,
    }),

  streamAIChat: async (message, onEvent, signal, speak = false, chatMode = null) => {
    const payload = { message, task_kind: "chat", speak, ...(chatMode ? { chat_mode: chatMode } : {}) };
    const frames = createSseFrameReader(onEvent);

    if (isTauriRuntime()) {
      try {
        await tauriApiStream(
          "/api/v1/ai/chat/stream",
          payload,
          frames.push,
          signal
        );
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        throw new ApiClientError(
          err instanceof Error ? err.message : "Brak połączenia z lokalnym backendem AETHER."
        );
      }
      frames.flush();
      return;
    }

    let response: Response;
    try {
      response = await fetch("/api/v1/ai/chat/stream", {
        method: "POST",
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          "X-Aether-UI": "1",
        },
        body: JSON.stringify(payload),
        credentials: "omit",
        signal,
      });
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        return;
      }
      throw new ApiClientError("Brak połączenia z lokalnym backendem AETHER.");
    }

    if (!response.ok) {
      throw new ApiClientError(await parseErrorDetail(response), response.status);
    }
    if (!response.body) {
      throw new ApiClientError("Backend nie zwrócił strumienia odpowiedzi.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();

    while (true) {
      let chunk: ReadableStreamReadResult<Uint8Array>;
      try {
        chunk = await reader.read();
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          return;
        }
        throw new ApiClientError("Przerwano strumień odpowiedzi lokalnego AI.");
      }
      const { value, done } = chunk;
      if (done) {
        break;
      }
      frames.push(decoder.decode(value, { stream: true }));
    }

    frames.flush();
  },

  routeCommand: (command: string) => {
    const body: CommandRouteRequest = { command };
    return requestJson<CommandRouteResponse>("/api/v1/commands/route", {
      method: "POST",
      protectedEndpoint: true,
      body,
    });
  },

  listTools: async () => {
    const data = await requestJson<{ tools: RegisteredToolInfo[] }>("/api/v1/tools", {
      method: "GET",
      protectedEndpoint: true,
    });
    return data.tools;
  },

  getPermissionsStatus: () =>
    requestJson<PermissionsStatusResponse>("/api/v1/permissions/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updatePermissionPolicy: (r1AutoAllow: boolean) =>
    requestJson<PermissionsStatusResponse>("/api/v1/permissions/policy", {
      method: "POST",
      protectedEndpoint: true,
      body: { r1_auto_allow: r1AutoAllow },
    }),

  decideApproval: async (approvalId: string, approved: boolean, reason?: string) => {
    const data = await requestJson<{ approval: ApprovalRequestRecord }>(
      `/api/v1/permissions/approvals/${encodeURIComponent(approvalId)}/decide`,
      {
        method: "POST",
        protectedEndpoint: true,
        body: { approved, reason: reason ?? null },
      }
    );
    return data.approval;
  },

  startTrustedSession: async (durationMinutes: number, allowedTools: string[]) => {
    const data = await requestJson<{ trusted_session: TrustedSessionRecord }>(
      "/api/v1/permissions/trusted-session",
      {
        method: "POST",
        protectedEndpoint: true,
        body: { duration_minutes: durationMinutes, allowed_tools: allowedTools },
      }
    );
    return data.trusted_session;
  },

  revokeTrustedSession: async () => {
    const data = await requestJson<{ status: PermissionsStatusResponse }>(
      "/api/v1/permissions/trusted-session",
      {
        method: "DELETE",
        protectedEndpoint: true,
      }
    );
    return data.status;
  },

  listSecurityEvents: async () => {
    const data = await requestJson<{ events: SecurityEventRecord[] }>("/api/v1/permissions/events", {
      method: "GET",
      protectedEndpoint: true,
    });
    return data.events;
  },

  listMemories: (category?: MemoryCategory, query?: string) => {
    const params = new URLSearchParams();
    if (category) {
      params.set("category", category);
    }
    if (query && query.trim()) {
      params.set("query", query.trim());
    }
    const qs = params.toString();
    return requestJson<MemoryListResponse>(`/api/v1/memory${qs ? `?${qs}` : ""}`, {
      method: "GET",
      protectedEndpoint: true,
    });
  },

  createMemory: async (payload) => {
    const data = await requestJson<{ entry: MemoryEntryRecord }>("/api/v1/memory", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    });
    return data.entry;
  },

  updateMemory: async (entryId, payload) => {
    const data = await requestJson<{ entry: MemoryEntryRecord }>(
      `/api/v1/memory/${encodeURIComponent(entryId)}`,
      {
        method: "PUT",
        protectedEndpoint: true,
        body: payload,
      }
    );
    return data.entry;
  },

  deleteMemory: async (entryId) => {
    await requestJson<{ deleted: boolean }>(
      `/api/v1/memory/${encodeURIComponent(entryId)}`,
      {
        method: "DELETE",
        protectedEndpoint: true,
      }
    );
  },

  clearMemoryCategory: (category) =>
    requestJson<{ category: string; deleted_count: number }>(
      `/api/v1/memory?category=${encodeURIComponent(category)}`,
      {
        method: "DELETE",
        protectedEndpoint: true,
      }
    ),

  refreshMemory: () =>
    requestJson<{ system: MemoryEntryRecord; project: MemoryEntryRecord }>(
      "/api/v1/memory/refresh",
      {
        method: "POST",
        protectedEndpoint: true,
      }
    ),

  getPlaybooks,
  createPlaybook,
  deletePlaybook,

  getSessionRecovery: () =>
    requestJson<SessionRecoveryResponse>("/api/v1/memory/recovery", {
      method: "GET",
      protectedEndpoint: true,
    }),

  resumeRecoveredTask: (taskId) =>
    requestJson<{ task: TaskRecord; environment_check: EnvironmentResumeCheck }>(
      `/api/v1/memory/recovery/${encodeURIComponent(taskId)}/resume`,
      {
        method: "POST",
        protectedEndpoint: true,
      }
    ),

  dismissRecoveredTask: async (taskId) => {
    const data = await requestJson<{ task: TaskRecord }>(
      `/api/v1/memory/recovery/${encodeURIComponent(taskId)}/dismiss`,
      {
        method: "POST",
        protectedEndpoint: true,
      }
    );
    return data.task;
  },

  getVoiceStatus: () =>
    requestJson<VoiceStatusResponse>("/api/v1/voice/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updateVoiceSettings: (payload) =>
    requestJson<VoiceStatusResponse>("/api/v1/voice/settings", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  startVoiceSession: () =>
    requestJson<VoiceStatusResponse>("/api/v1/voice/session/start", {
      method: "POST",
      protectedEndpoint: true,
    }),

  pauseListening: () =>
    requestJson<VoiceStatusResponse>("/api/v1/voice/pause-listening", {
      method: "POST",
      protectedEndpoint: true,
    }),
  stopVoiceSession: () =>
    requestJson<VoiceStatusResponse>("/api/v1/voice/session/stop", {
      method: "POST",
      protectedEndpoint: true,
    }),

  interruptVoice: () =>
    requestJson<VoiceStatusResponse>("/api/v1/voice/interrupt", {
      method: "POST",
      protectedEndpoint: true,
    }),

  speakVoice: (payload) =>
    requestJson<VoiceSpeakResponse>("/api/v1/voice/speak", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  getAIUsage: () =>
    requestJson<AIUsageResponse>("/api/v1/ai/usage", {
      method: "GET",
      protectedEndpoint: true,
    }),

  extractDocument: (filename, contentBase64) =>
    requestJson<ExtractedDocument>("/api/v1/documents/extract", {
      method: "POST",
      protectedEndpoint: true,
      body: { filename, content_base64: contentBase64 },
    }),

  askDocument: (documentId, action, question) =>
    requestJson<DocumentAnswer>(`/api/v1/documents/${encodeURIComponent(documentId)}/ask`, {
      method: "POST",
      protectedEndpoint: true,
      body: { action, question: question ?? null, consent_cloud: true },
    }),

  forgetDocument: (documentId) =>
    requestJson<{ removed: boolean }>(`/api/v1/documents/${encodeURIComponent(documentId)}`, {
      method: "DELETE",
      protectedEndpoint: true,
    }),

  submitVoiceUtterance: (payload) =>
    requestJson<VoiceUtteranceResponse>("/api/v1/voice/utterance", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  getVisionStatus: () =>
    requestJson<VisionStatusResponse>("/api/v1/vision/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  analyzeVision: (payload) =>
    requestJson<VisionAnalysisResponse>("/api/v1/vision/analyze", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  listPlugins: () =>
    requestJson<PluginListResponse>("/api/v1/plugins", {
      method: "GET",
      protectedEndpoint: true,
    }),

  refreshPlugins: () =>
    requestJson<PluginListResponse>("/api/v1/plugins/refresh", {
      method: "POST",
      protectedEndpoint: true,
    }),

  validatePlugin: (pluginId) =>
    requestJson<PluginRecord>(`/api/v1/plugins/${encodeURIComponent(pluginId)}/validate`, {
      method: "POST",
      protectedEndpoint: true,
    }),

  testPlugin: (pluginId) =>
    requestJson<PluginRecord>(`/api/v1/plugins/${encodeURIComponent(pluginId)}/test`, {
      method: "POST",
      protectedEndpoint: true,
    }),

  acceptPlugin: (pluginId) =>
    requestJson<PluginRecord>(`/api/v1/plugins/${encodeURIComponent(pluginId)}/accept`, {
      method: "POST",
      protectedEndpoint: true,
    }),

  enablePlugin: (pluginId) =>
    requestJson<PluginRecord>(`/api/v1/plugins/${encodeURIComponent(pluginId)}/enable`, {
      method: "POST",
      protectedEndpoint: true,
    }),

  disablePlugin: (pluginId) =>
    requestJson<PluginRecord>(`/api/v1/plugins/${encodeURIComponent(pluginId)}/disable`, {
      method: "POST",
      protectedEndpoint: true,
    }),

  revokePlugin: (pluginId) =>
    requestJson<PluginRecord>(`/api/v1/plugins/${encodeURIComponent(pluginId)}/revoke`, {
      method: "POST",
      protectedEndpoint: true,
    }),

  getPluginCandidates,
  generatePluginCandidate,
  installPluginCandidate,
  rejectPluginCandidate,

  triggerKillSwitch: () =>
    requestJson<KillSwitchResponse>("/api/v1/system/kill-switch", {
      method: "POST",
      protectedEndpoint: true,
    }),

  getDesktopSettings: () =>
    requestJson<DesktopSettings>("/api/v1/system/desktop-settings", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updateDesktopSettings: (payload) =>
    requestJson<DesktopSettings>("/api/v1/system/desktop-settings", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  monitorClipboard: () =>
    requestJson<ClipboardMonitorResponse>("/api/v1/system/clipboard/monitor", {
      method: "GET",
      protectedEndpoint: true,
    }),

  startClipboardAction: async (action, text, historyId) =>
    (
      await send<{ task: TaskRecord }>(
        "POST",
        "/api/v1/system/clipboard/quick-action",
        { action, text, history_id: historyId }
      )
    ).task,

  getClipboardHistory: () => send("GET", "/api/v1/system/clipboard/history"),
  clearClipboardHistory: () => send("DELETE", "/api/v1/system/clipboard/history"),
  copyFromClipboardHistory: (id) =>
    send("POST", `/api/v1/system/clipboard/history/${encodeURIComponent(id)}/copy`),

  pickScreenRegion: async () =>
    (await send<{ region: ScreenRegion | null }>("POST", "/api/v1/vision/region")).region,
  analyzeScreenRegion: (ref, mode) => send("POST", "/api/v1/vision/region/analyze", { ref, mode }),

  streamVoiceLevel: (onLevel, signal) => streamJson("/api/v1/voice/level/stream", {}, onLevel, signal),

  runPluginTool: (pluginId, tool, args = {}) =>
    send("POST", `/api/v1/plugins/${encodeURIComponent(pluginId)}/run`, { tool, args }),
  getPluginConfig: (pluginId) =>
    send("GET", `/api/v1/plugins/${encodeURIComponent(pluginId)}/config`),
  savePluginConfig: (pluginId, values) =>
    send("PUT", `/api/v1/plugins/${encodeURIComponent(pluginId)}/config`, values),

  dismissAlert: (id) => send("DELETE", `/api/v1/alerts/${encodeURIComponent(id)}`),

  getWorkspaces: async () =>
    (await send<{ workspaces: Workspace[] }>("GET", "/api/v1/workspaces")).workspaces,
  saveWorkspace: async (payload, id) =>
    (
      await send<{ workspaces: Workspace[] }>(
        id ? "PUT" : "POST",
        id ? `/api/v1/workspaces/${encodeURIComponent(id)}` : "/api/v1/workspaces",
        payload
      )
    ).workspaces,
  deleteWorkspace: async (id) =>
    (
      await send<{ workspaces: Workspace[] }>(
        "DELETE",
        `/api/v1/workspaces/${encodeURIComponent(id)}`
      )
    ).workspaces,
  runWorkspace: async (id) =>
    (await send<{ task: TaskRecord }>("POST", `/api/v1/workspaces/${encodeURIComponent(id)}/run`))
      .task,

  getInputDevices: () => send("GET", "/api/v1/voice/input-devices"),
  streamInputLevel: (onLevel, signal) => streamJson("/api/v1/voice/input-level/stream", {}, onLevel, signal),
  setStandby: (enabled) => send("POST", "/api/v1/voice/standby", { enabled }),
  testStandby: () => send("POST", "/api/v1/voice/standby/test"),

  getTTS: () => send("GET", "/api/v1/voice/tts"),
  getXtts: () => send("GET", "/api/v1/voice/tts/xtts"),
  updateXtts: (payload) => send("POST", "/api/v1/voice/tts/xtts", payload),
  updateTTS: (payload) => send("POST", "/api/v1/voice/tts/config", payload),
  findGeminiTTSModels: () => send("POST", "/api/v1/voice/tts/gemini/models"),
  findElevenLabsVoices: () => send("POST", "/api/v1/voice/tts/elevenlabs/voices"),
  downloadPiperVoice: (voice) => send("POST", "/api/v1/voice/tts/piper/download", { voice }),
  downloadSpeechModel: () => send("POST", "/api/v1/voice/stt/download"),
  downloadSupertonic: () => send("POST", "/api/v1/voice/tts/supertonic/download"),
  getLiveSnapshot: () => send("POST", "/api/demo/live-snapshot"),
  openReference: (target, lang) => send("POST", "/api/demo/open-reference", { target, lang }),

  getComputerSettings: () => send("GET", "/api/v1/computer/settings"),
  updateComputerSettings: (payload) => send("POST", "/api/v1/computer/settings", payload),

  getReminders: () => send("GET", "/api/v1/reminders"),
  removeReminder: (id) => send("DELETE", `/api/v1/reminders/${encodeURIComponent(id)}`),
  pauseReminder: (id) => send("POST", `/api/v1/reminders/${encodeURIComponent(id)}/pause`),
  resumeReminder: (id) => send("POST", `/api/v1/reminders/${encodeURIComponent(id)}/resume`),
  getHud: () => send("GET", "/api/v1/system/hud"),
  getAudit: (risk) => send("GET", `/api/v1/system/audit${risk ? `?risk=${risk}` : ""}`),
  undoOperation: (id) => send("POST", "/api/v1/system/audit/undo", { id }),
  getVault: async (query = "") =>
    (await send<{ notes: VaultNote[] }>("GET", `/api/v1/vault${query ? `?q=${encodeURIComponent(query)}` : ""}`)).notes,
  saveVaultNote: (note) => send("POST", "/api/v1/vault", note),
  deleteVaultNote: (id) => send("DELETE", `/api/v1/vault/${id}`),
  exportVault: (folder) => send("POST", "/api/v1/vault/export", { folder }),
  getOrbitalTelemetry: () => send("GET", "/api/v1/orbital/telemetry"),
  getOrbitalAudio: () => send("GET", "/api/v1/orbital/audio"),
  setOrbitalAudio: (change) => send("POST", "/api/v1/orbital/audio", change),

  getMicrophone: () => send("GET", "/api/v1/voice/mic/state"),
  toggleMicrophone: () => send("POST", "/api/v1/voice/mic/toggle"),
  muteMicrophone: (muted) => send("POST", "/api/v1/voice/mic/mute", { muted }),
  getCustomPrompt: () => send("GET", "/api/v1/ai/custom-prompt"),
  saveCustomPrompt: (instructions) => send("PUT", "/api/v1/ai/custom-prompt", { instructions }),
  openCustomPromptFile: () => send("POST", "/api/v1/ai/custom-prompt/open"),
  getWatchers: () => send("GET", "/api/v1/watchers"),
  saveWatchers: (config) => send("PUT", "/api/v1/watchers", config),
  stopWatching: (id) => send("DELETE", `/api/v1/watchers/processes/${encodeURIComponent(id)}`),
  getSceneShortcut: () => send("GET", "/api/v1/scenes"),
  setSceneShortcut: (sceneId) => send("PUT", "/api/v1/scene-shortcut", { scene_id: sceneId }),
  runSceneShortcut: async () => (await send<{ task: TaskRecord }>("POST", "/api/v1/scene-shortcut/run")).task,
  quickContext: () => send("POST", "/api/v1/system/quick-context"),
  saveClipboardNote: () => send("POST", "/api/v1/system/quick-context/note"),
  checkForUpdates: () => send("POST", "/api/v1/system/update-check"),
  openUpdatePage: () => send("POST", "/api/v1/system/update-check/open"),

  getScenes: async () => (await send<{ scenes: Scene[] }>("GET", "/api/v1/scenes")).scenes,
  saveScene: async ({ id, name, steps }) =>
    (
      await send<{ scenes: Scene[] }>(
        id ? "PUT" : "POST",
        id ? `/api/v1/scenes/${encodeURIComponent(id)}` : "/api/v1/scenes",
        { name, steps }
      )
    ).scenes,
  deleteScene: async (id) =>
    (await send<{ scenes: Scene[] }>("DELETE", `/api/v1/scenes/${encodeURIComponent(id)}`)).scenes,
  runScene: async (id) =>
    (await send<{ task: TaskRecord }>("POST", `/api/v1/scenes/${encodeURIComponent(id)}/run`)).task,

  listConversations: (query) =>
    send(
      "GET",
      `/api/v1/ai/conversations${query ? `?query=${encodeURIComponent(query)}` : ""}`
    ),
  startConversation: () => send("POST", "/api/v1/ai/conversations"),
  openConversation: (id) =>
    send("POST", `/api/v1/ai/conversations/${encodeURIComponent(id)}/open`),
  deleteConversation: (id) => send("DELETE", `/api/v1/ai/conversations/${encodeURIComponent(id)}`),
  restoreConversation: (id) => send("POST", `/api/v1/ai/conversations/${encodeURIComponent(id)}/restore`),
  pinConversation: (id, pinned) => send("PUT", `/api/v1/ai/conversations/${encodeURIComponent(id)}/pin`, { pinned }),
  exportConversation: (id) =>
    send("POST", `/api/v1/ai/conversations/${encodeURIComponent(id)}/export`),

  getSystemMetrics: () =>
    requestJson<SystemMetrics>("/api/v1/system/metrics", {
      method: "GET",
      protectedEndpoint: true,
    }),

  getAetherSpaceStatus: () =>
    requestJson<AetherSpaceStatus>("/api/v1/aether-space/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updateAetherSpaceSettings: (payload) =>
    requestJson<AetherSpaceStatus>("/api/v1/aether-space/settings", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  startAetherSpace: () =>
    requestJson<AetherSpaceStatus>("/api/v1/aether-space/start", {
      method: "POST",
      protectedEndpoint: true,
    }),

  stopAetherSpace: () =>
    requestJson<AetherSpaceStatus>("/api/v1/aether-space/stop", {
      method: "POST",
      protectedEndpoint: true,
    }),

  getAetherSpaceFrame: (after) =>
    requestJson<AetherSpaceFrameResponse>(`/api/v1/aether-space/frame?after=${after}`, {
      method: "GET",
      protectedEndpoint: true,
    }),

  getHandSteeringStatus: () =>
    requestJson<HandSteeringStatus>("/api/v1/hand-steering/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updateHandSteeringSettings: (payload) =>
    requestJson<HandSteeringStatus>("/api/v1/hand-steering/settings", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  startHandSteering: () =>
    requestJson<HandSteeringStatus>("/api/v1/hand-steering/start", {
      method: "POST",
      protectedEndpoint: true,
    }),

  stopHandSteering: () =>
    requestJson<HandSteeringStatus>("/api/v1/hand-steering/stop", {
      method: "POST",
      protectedEndpoint: true,
    }),

  getRoutines: () => send("GET", "/api/v1/routines"),
  saveRoutine: (routine, id) => send(id ? "PUT" : "POST", `/api/v1/routines${id ? `/${encodeURIComponent(id)}` : ""}`, routine),
  deleteRoutine: (id) => send("DELETE", `/api/v1/routines/${encodeURIComponent(id)}`),
  restoreRoutine: (id) => send("POST", `/api/v1/routines/${encodeURIComponent(id)}/restore`),
  routineAction: (id, action) => send("POST", `/api/v1/routines/${encodeURIComponent(id)}/${action}`),
  setGreeting: (enabled) => send("PUT", "/api/v1/routines/settings/greeting", { enabled }),
  greet: () => send("POST", "/api/v1/routines/settings/greet"),

  getKnowledge: () => send("GET", "/api/v1/knowledge"),
  setKnowledgeFolders: (folders) => send("PUT", "/api/v1/knowledge/folders", { folders }),
  refreshKnowledge: () => send("POST", "/api/v1/knowledge/refresh"),
  askKnowledge: async (question) =>
    (await send<{ task: TaskRecord }>("POST", "/api/v1/knowledge/ask", { question })).task,

  getNotifications: () => send("GET", "/api/v1/notifications"),
  readNotifications: () => send("POST", "/api/v1/notifications/read"),
  clearNotifications: () => send("DELETE", "/api/v1/notifications"),
  setDnd: (enabled) => send("PUT", "/api/v1/notifications/dnd", { enabled }),
  getContextRules: async () => (await send<{ rules: ContextRule[] }>("GET", "/api/v1/context-rules")).rules,
  saveContextRules: async (rules) =>
    (await send<{ rules: ContextRule[] }>("PUT", "/api/v1/context-rules", { rules })).rules,

  getOrbWidget: () => send("GET", "/api/v1/system/widget"),
  controlMedia: (action) => send("POST", "/api/v1/system/media", { action }),
  copyRegionText: () => send("POST", "/api/v1/vision/region/clipboard"),

  getVoiceNote: () => send("GET", "/api/v1/voice/note"),
  startVoiceNote: () => send("POST", "/api/v1/voice/note/start"),
  stopVoiceNote: () => send("POST", "/api/v1/voice/note/stop"),
  discardVoiceNote: () => send("DELETE", "/api/v1/voice/note"),

  readDocumentImage: (documentId) =>
    send("POST", `/api/v1/documents/${encodeURIComponent(documentId)}/ocr`),
  getLocalModels: async () => (await send<{ models: string[] }>("GET", "/api/v1/ai/local")).models,
  compareWithLocal: (question) => send("POST", "/api/v1/ai/local/compare", { question }),
  searchEverything: async (query) =>
    (await send<{ results: SearchResult[] }>("GET", `/api/v1/search?q=${encodeURIComponent(query)}`)).results,
  getUsageStats: () => send("GET", "/api/v1/system/usage-stats"),

  exportBackup: () => send("POST", "/api/v1/backup/export"),
  previewBackup: async (content) =>
    (await send<{ counts: BackupCounts }>("POST", "/api/v1/backup/preview", { content })).counts,
  importBackup: (content) => send("POST", "/api/v1/backup/import", { content }),

  getExtensionCatalog: (params) => {
    const search = new URLSearchParams();
    if (params?.query) search.set("query", params.query);
    if (params?.category && params.category !== "all") search.set("category", params.category);
    if (params?.checkRemote) search.set("check_remote", "true");
    const qs = search.toString();
    return send("GET", `/api/extensions/catalog${qs ? `?${qs}` : ""}`);
  },
  getInstalledExtensions: () => send("GET", "/api/extensions/installed"),
  previewExtensionInstall: (extensionId) =>
    send("POST", "/api/extensions/install", { extension_id: extensionId, action: "preview" }),
  confirmExtensionInstall: (payload) =>
    send("POST", "/api/extensions/install", {
      extension_id: payload.extension_id,
      action: "confirm",
      consent_level: payload.consent_level,
      accept_python_deps: Boolean(payload.accept_python_deps),
    }),
  toggleExtension: (extensionId, enabled) =>
    send("POST", `/api/extensions/${encodeURIComponent(extensionId)}/toggle`, { enabled }),
  updateExtension: (extensionId, payload) =>
    send("POST", `/api/extensions/${encodeURIComponent(extensionId)}/update`, {
      consent_level: payload.consent_level,
      accept_python_deps: Boolean(payload.accept_python_deps),
    }),
  uninstallExtension: (extensionId, keepData = false) =>
    send("DELETE", `/api/extensions/${encodeURIComponent(extensionId)}?keep_data=${keepData ? "true" : "false"}`),
  listExtensionSources: () => send("GET", "/api/extensions/sources"),
  addExtensionSource: (name, url) => send("POST", "/api/extensions/sources", { name, url }),
  removeExtensionSource: (sourceId) =>
    send("DELETE", `/api/extensions/sources/${encodeURIComponent(sourceId)}`),
  getExtensionSandboxUI: (extensionId) =>
    send("GET", `/api/extensions/${encodeURIComponent(extensionId)}/ui`),
  getExtensionState: (extensionId) =>
    send("GET", `/api/extensions/${encodeURIComponent(extensionId)}/state`),
  saveExtensionState: (extensionId, state) =>
    send("PUT", `/api/extensions/${encodeURIComponent(extensionId)}/state`, { state }),
  runExtensionTool: (extensionId, tool, args = {}, confirmedRisk) =>
    send("POST", `/api/extensions/${encodeURIComponent(extensionId)}/run`, {
      tool,
      args,
      ...(confirmedRisk ? { confirmed_risk: confirmedRisk } : {}),
    }),
  getScratchpad: () => send("GET", "/api/v1/scratchpad"),
  saveScratchpad: (content) => send("PUT", "/api/v1/scratchpad", { content }),
  pickScreenImage: () => send("POST", "/api/v1/vision/pick-image"),
  captureDesktopImage: () => send("POST", "/api/v1/vision/desktop-image"),
  getXPStats: () => send("GET", "/api/v1/system/xp"),
  awardXP: (source) => send("POST", "/api/v1/system/xp/award", { source }),
  unlockExtension: (extensionId) => send("POST", `/api/extensions/${encodeURIComponent(extensionId)}/unlock`),
  previewHostAction: (extensionId, action, args) =>
    send("POST", `/api/extensions/${encodeURIComponent(extensionId)}/host-action`, { action, args, preview: true }),
  runHostAction: (extensionId, action, args, confirmedRisk) =>
    send("POST", `/api/extensions/${encodeURIComponent(extensionId)}/host-action`, {
      action,
      args,
      ...(confirmedRisk ? { confirmed_risk: confirmedRisk } : {}),
    }),
  waitForSentinelAlert: (shownId) => send("GET", `/api/extensions/room-sentinel/alert?shown=${shownId}`),
  closeSentinelAlert: (alertId) => send("POST", `/api/extensions/room-sentinel/alert/${alertId}/close`),
  waitForPageWatcherAlert: (shownId) => send("GET", `/api/extensions/page-watcher/alert?shown=${shownId}`),
  closePageWatcherAlert: (alertId) => send("POST", `/api/extensions/page-watcher/alert/${alertId}/close`),
  openPageWatcherAlert: (alertId) => send("POST", `/api/extensions/page-watcher/alert/${alertId}/open`),
  getAutostart: () => send("GET", "/api/v1/system/autostart"),
  repairAutostart: () => send("POST", "/api/v1/system/autostart/repair", { confirmed_risk: "R2" }),
  getLanguage: () => send("GET", "/api/v1/system/language"),
  setLanguage: (choice) => send("PUT", "/api/v1/system/language", { choice }),
};
