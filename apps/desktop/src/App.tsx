import { useCallback, useEffect, useState } from "react";
import { ActivityView } from "./components/ActivityView";
import { AetherOrb } from "./components/AetherOrb";
import { CommandInput } from "./components/CommandInput";
import { SettingsView } from "./components/SettingsView";
import { TaskTile } from "./components/TaskTile";
import { ApiClientError, httpTransport, type AetherTransport } from "./services/apiClient";
import type {
  AppView,
  DiagnosticsResponse,
  OrbState,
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
  if (task.status === "completed") {
    return "completed";
  }
  if (task.status === "failed") {
    return "error";
  }
  return "idle";
}

function getOrbLabel(orbState: OrbState, backendOnline: boolean, task: TaskRecord | null): string {
  if (!backendOnline) {
    return "Brak połączenia z backendem";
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
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [cancelling, setCancelling] = useState<boolean>(false);
  const [commandError, setCommandError] = useState<string | null>(null);
  const [commandHistory, setCommandHistory] = useState<string[]>([]);

  const [activityTasks, setActivityTasks] = useState<TaskRecord[]>([]);
  const [activityFilter, setActivityFilter] = useState<TaskStatus | "all">("all");
  const [activityLoading, setActivityLoading] = useState<boolean>(false);
  const [activityError, setActivityError] = useState<string | null>(null);

  const [statusData, setStatusData] = useState<StatusResponse | null>(null);
  const [diagnosticsData, setDiagnosticsData] = useState<DiagnosticsResponse | null>(null);
  const [settingsLoading, setSettingsLoading] = useState<boolean>(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);

  const refreshCore = useCallback(async () => {
    setOrbState("thinking");
    setConnectionError(null);
    try {
      await transport.getHealth();
      const [status, latestTask] = await Promise.all([
        transport.getStatus(),
        transport.getCurrentTask(),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setCurrentTask(latestTask);
      setOrbState(isTaskActive(latestTask) ? mapTaskToOrbState(latestTask, true) : "idle");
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
        const tasks = await transport.listTasks(filter === "all" ? undefined : filter);
        setActivityTasks(tasks);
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
      const [status, diagnostics] = await Promise.all([
        transport.getStatus(),
        transport.getDiagnostics(),
      ]);
      setBackendOnline(true);
      setStatusData(status);
      setDiagnosticsData(diagnostics);
    } catch (err) {
      setSettingsError(
        err instanceof ApiClientError ? err.message : "Nie udało się pobrać diagnostyki systemu."
      );
    } finally {
      setSettingsLoading(false);
    }
  }, [transport]);

  useEffect(() => {
    void refreshCore();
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
            err instanceof ApiClientError ? err.message : "Utracono połączenie podczas śledzenia zadania."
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
    setSubmitting(true);
    setCommandError(null);
    setOrbState("planning");
    try {
      const task = await transport.createTask(command);
      setCommandHistory((prev) => [command, ...prev.filter((item) => item !== command)].slice(0, 15));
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

  const orbLabel = getOrbLabel(orbState, backendOnline, currentTask);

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

      <main className="flex flex-1 flex-col items-center justify-center px-4 py-8">
        {view === "assistant" && (
          <div className="flex w-full max-w-2xl flex-col items-center gap-7">
            <AetherOrb state={orbState} label={orbLabel} />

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
              disabled={!backendOnline || isTaskActive(currentTask)}
              submitting={submitting}
              commandHistory={commandHistory}
              errorMessage={commandError}
            />

            {currentTask && (
              <TaskTile
                task={currentTask}
                cancelling={cancelling}
                onCancel={(id) => void handleCancelTask(id)}
              />
            )}
          </div>
        )}

        {view === "activity" && (
          <ActivityView
            tasks={activityTasks}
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
            loading={settingsLoading}
            errorMessage={settingsError}
            onRefresh={() => void loadSettings()}
          />
        )}
      </main>
    </div>
  );
}
