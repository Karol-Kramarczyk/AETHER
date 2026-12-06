import type {
  DiagnosticsResponse,
  HealthResponse,
  StatusResponse,
  TaskRecord,
  TaskStatus,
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
  cancelTask(taskId: string): Promise<TaskRecord>;
}

async function requestJson<T>(
  url: string,
  options: {
    method: "GET" | "POST";
    protectedEndpoint: boolean;
    body?: unknown;
  }
): Promise<T> {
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
    let detail = `HTTP ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) {
        detail = payload.detail;
      }
    } catch {
      // Preserve generic HTTP status when error body is not JSON.
    }
    throw new ApiClientError(detail, response.status);
  }

  return (await response.json()) as T;
}

/**
 * Stage 2 HTTP transport routed through the local Node/Vite proxy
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

  cancelTask: async (taskId: string) => {
    const data = await requestJson<{ task: TaskRecord }>(
      `/api/v1/tasks/${encodeURIComponent(taskId)}/cancel`,
      { method: "POST", protectedEndpoint: true }
    );
    return data.task;
  },
};
