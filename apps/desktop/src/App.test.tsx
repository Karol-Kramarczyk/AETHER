import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { ApiClientError, type AetherTransport } from "./services/apiClient";
import type {
  AIStatusResponse,
  DiagnosticsResponse,
  StatusResponse,
  TaskRecord,
} from "./types/system";

const MOCK_STATUS: StatusResponse = {
  status: "online",
  orb_state: "idle",
  version: "0.1.0",
  host: "127.0.0.1",
  port: 8765,
  session_id: "sess-123",
  uptime_seconds: 1.5,
  database: {
    db_path: "C:\\Users\\Test\\AppData\\Local\\AETHER\\data\\aether.db",
    exists: true,
    sqlite_version: "3.50.4",
    schema_version: 3,
    session_count: 1,
    event_count: 2,
    task_count: 1,
    message_count: 0,
  },
  recent_events: [],
};

const MOCK_DIAGNOSTICS: DiagnosticsResponse = {
  collected_at: "2026-12-06T15:00:00Z",
  platform: { system: "Windows", release: "11", machine: "AMD64" },
  readiness: { core_backend: true, local_ai: false },
  database: MOCK_STATUS.database,
  tools: [
    { name: "python", available: true, version: "3.13.17 (64bit)", path: "python.exe", details: null },
    { name: "ollama", available: false, version: null, path: null, details: "Not installed" },
  ],
};

const MOCK_AI_OFFLINE: AIStatusResponse = {
  provider: "ollama",
  provider_available: false,
  base_url: "http://127.0.0.1:11434",
  configured_model: "qwen2.5:3b",
  model_available: false,
  ready: false,
  status_message: "Usługa Ollama nie jest uruchomiona lub nie jest zainstalowana na tym komputerze.",
  routing_warning: null,
  capabilities: { streaming: true, local: true, requires_network: false },
  cloud_enabled: false,
  installed_models: [],
  recommended_models: [
    {
      name: "qwen2.5:3b",
      license: "Qwen Research License (niekomercyjna)",
      approx_size: "~1.9 GB (Q4_K_M)",
      notes: "Zalecany",
    },
  ],
};

const MOCK_AI_READY: AIStatusResponse = {
  ...MOCK_AI_OFFLINE,
  provider_available: true,
  model_available: true,
  ready: true,
  status_message: "Lokalny model 'qwen2.5:3b' jest gotowy.",
  installed_models: [
    {
      name: "qwen2.5:3b",
      size_bytes: 1_900_000_000,
      parameter_size: "3B",
      quantization: "Q4_K_M",
      family: "qwen2",
    },
  ],
};

const RUNNING_TASK: TaskRecord = {
  id: "task-1",
  session_id: "sess-123",
  command: "Uruchom diagnostykę systemu",
  title: "Diagnostyka systemu AETHER",
  task_type: "system_diagnostics",
  status: "running",
  current_step_index: 1,
  current_step: {
    id: "step-2",
    task_id: "task-1",
    step_index: 1,
    title: "Zebranie diagnostyki środowiska lokalnego",
    description: "Wykrycie narzędzi",
    action_type: "environment_diagnostics",
    status: "running",
    result: null,
    error: null,
    started_at: "2026-12-06T16:00:01Z",
    completed_at: null,
  },
  steps: [
    {
      id: "step-1",
      task_id: "task-1",
      step_index: 0,
      title: "Kontrola dostępności backendu i bazy SQLite",
      description: "Check",
      action_type: "backend_health_check",
      status: "completed",
      result: { database_exists: true },
      error: null,
      started_at: "2026-12-06T16:00:00Z",
      completed_at: "2026-12-06T16:00:01Z",
    },
    {
      id: "step-2",
      task_id: "task-1",
      step_index: 1,
      title: "Zebranie diagnostyki środowiska lokalnego",
      description: "Wykrycie narzędzi",
      action_type: "environment_diagnostics",
      status: "running",
      result: null,
      error: null,
      started_at: "2026-12-06T16:00:01Z",
      completed_at: null,
    },
  ],
  progress: { completed_steps: 1, total_steps: 2 },
  created_at: "2026-12-06T16:00:00Z",
  started_at: "2026-12-06T16:00:00Z",
  completed_at: null,
  result: null,
  error: null,
};

const COMPLETED_TASK: TaskRecord = {
  ...RUNNING_TASK,
  status: "completed",
  current_step_index: null,
  current_step: null,
  steps: RUNNING_TASK.steps.map((s) => ({ ...s, status: "completed" })),
  progress: { completed_steps: 2, total_steps: 2 },
  completed_at: "2026-12-06T16:00:02Z",
  result: { summary: "Diagnostyka zakończona pomyślnie." },
};

function makeTransport(overrides: Partial<AetherTransport> = {}): AetherTransport {
  return {
    getHealth: vi.fn().mockResolvedValue({ status: "ok", service: "aether-backend", version: "0.1.0" }),
    getStatus: vi.fn().mockResolvedValue(MOCK_STATUS),
    getDiagnostics: vi.fn().mockResolvedValue(MOCK_DIAGNOSTICS),
    createTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    getCurrentTask: vi.fn().mockResolvedValue(null),
    listTasks: vi.fn().mockResolvedValue([COMPLETED_TASK]),
    getTask: vi.fn().mockResolvedValue(COMPLETED_TASK),
    cancelTask: vi.fn().mockResolvedValue({
      ...RUNNING_TASK,
      status: "cancelled",
      error: "Zadanie zostało zatrzymane przez użytkownika.",
    }),
    getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_OFFLINE),
    updateAIConfig: vi.fn().mockResolvedValue({ ...MOCK_AI_READY, configured_model: "qwen2.5:1.5b" }),
    getCurrentConversation: vi.fn().mockResolvedValue({
      conversation: { id: "default", title: "Rozmowa AETHER", created_at: "", updated_at: "" },
      messages: [],
    }),
    clearCurrentConversation: vi.fn().mockResolvedValue({
      conversation: { id: "default", title: "Rozmowa AETHER", created_at: "", updated_at: "" },
      messages: [],
    }),
    streamAIChat: vi.fn().mockResolvedValue(undefined),
    routeCommand: vi.fn().mockResolvedValue({ route: "task", reason: "test" }),
    ...overrides,
  };
}

describe("AETHER Stage 3 App", () => {
  it("submits deterministic diagnostics task even when Ollama is offline", async () => {
    const transport = makeTransport();
    render(<App transport={transport} pollIntervalMs={50} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("main-task-tile")).toBeInTheDocument();
    });
    expect(screen.getByTestId("task-status-badge")).toHaveTextContent("Zakończone");
  });

  it("streams local AI chat response when Ollama and model are ready", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "AI online" }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "m1",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T17:00:00Z",
            },
            model: "qwen2.5:3b",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({ event: "token", data: { delta: "Cześć!", model: "qwen2.5:3b" } });
        onEvent({
          event: "done",
          data: {
            conversation_id: "default",
            assistant_message: {
              id: "m2",
              conversation_id: "default",
              role: "assistant",
              content: "Cześć!",
              model: "qwen2.5:3b",
              created_at: "2026-12-06T17:00:01Z",
            },
            model: "qwen2.5:3b",
            eval_count: 5,
          },
        });
      }),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Cześć, kim jesteś?" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(transport.routeCommand).toHaveBeenCalledWith("Cześć, kim jesteś?");
      expect(screen.getByTestId("ai-conversation-card")).toBeInTheDocument();
      expect(screen.getByText("Cześć!")).toBeInTheDocument();
    });
  });

  it("aborts streaming cleanly and removes provisional message", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "AI online" }),
      streamAIChat: vi.fn().mockImplementation(
        (message, onEvent, signal?: AbortSignal) =>
          new Promise<void>((resolve) => {
            onEvent({
              event: "meta",
              data: {
                conversation_id: "default",
                user_message: {
                  id: "m-abort",
                  conversation_id: "default",
                  role: "user",
                  content: message,
                  model: null,
                  created_at: "2026-12-06T17:00:00Z",
                },
                model: "qwen2.5:3b",
                fits_vram: true,
                warning: null,
              },
            });
            onEvent({ event: "token", data: { delta: "Część odpowiedzi...", model: "qwen2.5:3b" } });
            signal?.addEventListener("abort", () => resolve(), { once: true });
          })
      ),
    });

    render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Opowiedz długą historię" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Zatrzymaj" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Zatrzymaj" }));

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("Opowiedz długą historię")).not.toBeInTheDocument();
  });

  it("surfaces mid-stream AI error and rolls back provisional message", async () => {
    const transport = makeTransport({
      getAIStatus: vi.fn().mockResolvedValue(MOCK_AI_READY),
      routeCommand: vi.fn().mockResolvedValue({ route: "chat", reason: "AI online" }),
      streamAIChat: vi.fn().mockImplementation(async (message, onEvent) => {
        onEvent({
          event: "meta",
          data: {
            conversation_id: "default",
            user_message: {
              id: "m-err",
              conversation_id: "default",
              role: "user",
              content: message,
              model: null,
              created_at: "2026-12-06T17:00:00Z",
            },
            model: "qwen2.5:3b",
            fits_vram: true,
            warning: null,
          },
        });
        onEvent({
          event: "error",
          data: { detail: "Lokalny model zwrócił pustą odpowiedź" },
        });
      }),
    });

    const { container } = render(<App transport={transport} />);
    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Test błędu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Lokalny model zwrócił pustą odpowiedź");
    });
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
    expect(screen.queryByText("Test błędu")).not.toBeInTheDocument();
  });

  it("allows updating configured local model in Settings view", async () => {
    const transport = makeTransport();
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    const modelInput = await screen.findByLabelText("Aktywny model lokalny");
    fireEvent.change(modelInput, { target: { value: "qwen2.5:1.5b" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz model" }));

    await waitFor(() => {
      expect(transport.updateAIConfig).toHaveBeenCalledWith("qwen2.5:1.5b");
    });
  });

  it("shows error Orb state when backend is offline", async () => {
    const transport = makeTransport({
      getHealth: vi.fn().mockRejectedValue(new ApiClientError("Brak połączenia z lokalnym backendem AETHER.")),
    });

    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Brak połączenia z backendem");
    });
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
  });
});
