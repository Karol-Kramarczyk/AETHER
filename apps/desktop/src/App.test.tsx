import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { ApiClientError, type AetherTransport } from "./services/apiClient";
import type { DiagnosticsResponse, StatusResponse, TaskRecord } from "./types/system";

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
    schema_version: 2,
    session_count: 1,
    event_count: 2,
    task_count: 1,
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
    ...overrides,
  };
}

describe("AETHER Stage 2 App", () => {
  it("submits command, blocks empty submission, and renders main TaskTile with details", async () => {
    const transport = makeTransport();
    render(<App transport={transport} pollIntervalMs={50} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const submitButton = screen.getByRole("button", { name: "Wykonaj" });
    expect(submitButton).toBeDisabled();

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "   " } });
    expect(submitButton).toBeDisabled();

    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    expect(submitButton).toBeEnabled();
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByTestId("main-task-tile")).toBeInTheDocument();
    });
    expect(screen.getByTestId("task-status-badge")).toHaveTextContent("Zakończone");
    expect(screen.getByTestId("task-result-summary")).toHaveTextContent(
      "Diagnostyka zakończona pomyślnie."
    );

    fireEvent.click(screen.getByRole("button", { name: "Szczegóły" }));
    expect(screen.getByText(/ID zadania/i)).toBeInTheDocument();
  });

  it("cancels an active task via Zatrzymaj button", async () => {
    const transport = makeTransport({
      createTask: vi.fn().mockResolvedValue(RUNNING_TASK),
      getTask: vi.fn().mockResolvedValue(RUNNING_TASK),
    });

    render(<App transport={transport} pollIntervalMs={500} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "Uruchom diagnostykę systemu" } });
    fireEvent.submit(input.closest("form")!);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Zatrzymaj" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Zatrzymaj" }));

    await waitFor(() => {
      expect(screen.getByTestId("task-status-badge")).toHaveTextContent("Anulowane");
    });
    expect(transport.cancelTask).toHaveBeenCalledWith("task-1");
  });

  it("navigates between Assistant, Activity, and Settings using real backend data", async () => {
    const transport = makeTransport();
    render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Gotowy");
    });

    fireEvent.click(screen.getByRole("button", { name: "Activity" }));
    await waitFor(() => {
      expect(screen.getByText("Activity Center")).toBeInTheDocument();
      expect(screen.getByText("Diagnostyka systemu AETHER")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
    await waitFor(() => {
      expect(screen.getByText("3.13.17 (64bit)")).toBeInTheDocument();
      expect(screen.getByText("127.0.0.1:8765")).toBeInTheDocument();
    });
  });

  it("shows error Orb state and disables command submission when backend is offline", async () => {
    const transport = makeTransport({
      getHealth: vi.fn().mockRejectedValue(new ApiClientError("Brak połączenia z lokalnym backendem AETHER.")),
    });

    const { container } = render(<App transport={transport} />);

    await waitFor(() => {
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent("Brak połączenia z backendem");
    });
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
    expect(screen.getByLabelText("Polecenie dla AETHER")).toBeDisabled();
  });
});
