import { isTauriRuntime, tauriApiRequest } from "./tauriBridge";
import type {
  AIChatStreamEvent,
  AIStatusResponse,
  ApprovalRequestRecord,
  ClipboardActionType,
  ClipboardMonitorResponse,
  ClipboardQuickActionResponse,
  CommandRouteRequest,
  CommandRouteResponse,
  ConversationResponse,
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  DiagnosticsResponse,
  EnvironmentResumeCheck,
  GeminiAIConfigUpdatePayload,
  GeminiAITestResult,
  HealthResponse,
  HoloDeskSettingsUpdatePayload,
  HoloDeskStatusResponse,
  KillSwitchResponse,
  MemoryCategory,
  MemoryEntryRecord,
  MemoryListResponse,
  PermissionsStatusResponse,
  PlaybookCreatePayload,
  PlaybookDeleteResponse,
  PlaybookItem,
  PlaybookListResponse,
  PluginCandidate,
  PluginCandidateInstallResponse,
  PluginCandidateListResponse,
  PluginCandidateRejectResponse,
  PluginFactoryGeneratePayload,
  PluginListResponse,
  PluginRecord,
  RegisteredToolInfo,
  SecurityEventRecord,
  SessionRecoveryResponse,
  StatusResponse,
  TaskRecord,
  TaskStatus,
  TrustedSessionRecord,
  VisionAnalysisResponse,
  VisionAnalyzePayload,
  VisionStatusResponse,
  VoiceSettingsUpdatePayload,
  VoiceSpeakPayload,
  VoiceSpeakResponse,
  VoiceStatusResponse,
  VoiceUtterancePayload,
  VoiceUtteranceResponse,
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
    signal?: AbortSignal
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
  executeClipboardQuickAction?(
    action: ClipboardActionType,
    text?: string
  ): Promise<ClipboardQuickActionResponse>;
  getHoloDeskStatus?(): Promise<HoloDeskStatusResponse>;
  updateHoloDeskSettings?(payload: HoloDeskSettingsUpdatePayload): Promise<HoloDeskStatusResponse>;
  startHoloDesk?(): Promise<HoloDeskStatusResponse>;
  stopHoloDesk?(): Promise<HoloDeskStatusResponse>;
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

  streamAIChat: async (message, onEvent, signal) => {
    let response: Response;
    try {
      response = await fetch("/api/v1/ai/chat/stream", {
        method: "POST",
        headers: {
          Accept: "text/event-stream",
          "Content-Type": "application/json",
          "X-Aether-UI": "1",
        },
        body: JSON.stringify({ message, task_kind: "chat" }),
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
    let buffer = "";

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
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? "";
      for (const part of parts) {
        const parsed = parseSseBlock(part);
        if (parsed) {
          onEvent(parsed);
        }
      }
    }

    if (buffer.trim()) {
      const trailing = parseSseBlock(buffer.trim());
      if (trailing) {
        onEvent(trailing);
      }
    }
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

  executeClipboardQuickAction: (action, text) =>
    requestJson<ClipboardQuickActionResponse>("/api/v1/system/clipboard/quick-action", {
      method: "POST",
      protectedEndpoint: true,
      body: text !== undefined ? { action, text } : { action },
    }),

  getHoloDeskStatus: () =>
    requestJson<HoloDeskStatusResponse>("/api/v1/holodesk/status", {
      method: "GET",
      protectedEndpoint: true,
    }),

  updateHoloDeskSettings: (payload) =>
    requestJson<HoloDeskStatusResponse>("/api/v1/holodesk/settings", {
      method: "POST",
      protectedEndpoint: true,
      body: payload,
    }),

  startHoloDesk: () =>
    requestJson<HoloDeskStatusResponse>("/api/v1/holodesk/start", {
      method: "POST",
      protectedEndpoint: true,
    }),

  stopHoloDesk: () =>
    requestJson<HoloDeskStatusResponse>("/api/v1/holodesk/stop", {
      method: "POST",
      protectedEndpoint: true,
    }),
};
