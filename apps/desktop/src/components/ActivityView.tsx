import { useState } from "react";
import type { SecurityEventRecord, TaskRecord, TaskStatus } from "../types/system";
import { formatTimestamp } from "./TaskTile";

interface ActivityViewProps {
  tasks: TaskRecord[];
  securityEvents: SecurityEventRecord[];
  loading: boolean;
  errorMessage: string | null;
  activeFilter: TaskStatus | "all";
  onFilterChange: (filter: TaskStatus | "all") => void;
  onRefresh: () => void;
}

const FILTERS: Array<{ key: TaskStatus | "all"; label: string }> = [
  { key: "all", label: "Wszystkie" },
  { key: "paused", label: "Wstrzymane" },
  { key: "completed", label: "Wykonane" },
  { key: "failed", label: "Nieudane" },
  { key: "cancelled", label: "Anulowane" },
];

const STATUS_BADGE: Record<TaskStatus, string> = {
  pending: "bg-tint/10 text-fg/80",
  planning: "bg-accent-soft/20 text-accent-text",
  running: "bg-accent-soft/25 text-accent-pale",
  waiting_for_approval: "bg-warn/20 text-warn-text",
  paused: "bg-info/20 text-info-text",
  completed: "bg-ok/20 text-ok-text",
  failed: "bg-danger/20 text-danger-text",
  cancelled: "bg-tint/10 text-muted",
};

function decisionBadgeStyle(decision: string): string {
  if (decision.startsWith("blocked") || decision === "approval_denied") {
    return "bg-danger/20 text-danger-text";
  }
  if (decision === "approval_requested") {
    return "bg-warn/20 text-warn-text";
  }
  if (decision.startsWith("allowed") || decision === "approval_granted") {
    return "bg-ok/20 text-ok-text";
  }
  return "bg-accent-soft/20 text-accent-text";
}

function formatDuration(startedAt: string | null, completedAt: string | null): string {
  if (!startedAt || !completedAt) {
    return "—";
  }
  const startMs = Date.parse(startedAt);
  const endMs = Date.parse(completedAt);
  if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs < startMs) {
    return "—";
  }
  const seconds = (endMs - startMs) / 1000;
  return `${seconds.toFixed(2)} s`;
}

export function ActivityView({
  tasks,
  securityEvents,
  loading,
  errorMessage,
  activeFilter,
  onFilterChange,
  onRefresh,
}: ActivityViewProps) {
  const [section, setSection] = useState<"tasks" | "security">("tasks");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <section aria-label="Historia aktywności" className="w-full space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-1.5 rounded-lg border border-edge bg-surface p-1">
          <button
            type="button"
            onClick={() => setSection("tasks")}
            className={`rounded-lg px-3 py-1 text-[11px] font-semibold tabular-nums transition ${
              section === "tasks"
                ? "bg-accent/30 text-fg"
                : "text-muted hover:text-fg"
            }`}
          >
            Zadania ({tasks.length})
          </button>
          <button
            type="button"
            onClick={() => setSection("security")}
            className={`rounded-lg px-3 py-1 text-[11px] font-semibold tabular-nums transition ${
              section === "security"
                ? "bg-accent/30 text-fg"
                : "text-muted hover:text-fg"
            }`}
          >
            Bezpieczeństwo i zgody ({securityEvents.length})
          </button>
        </div>

        <button type="button" onClick={onRefresh} disabled={loading} className="text-xs text-muted hover:text-fg disabled:opacity-50">
          {loading ? "Ładowanie…" : "Odśwież"}
        </button>

        {section === "tasks" && (
          <div className="flex w-full flex-wrap gap-1.5">
            {FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => onFilterChange(f.key)}
                className={`rounded-lg px-3 py-1 text-[11px] font-semibold transition ${
                  activeFilter === f.key
                    ? "bg-accent text-on-accent"
                    : "border border-edge bg-surface text-fg/75 hover:border-accent-soft/60"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {errorMessage && (
        <p
          role="alert"
          className="rounded-lg border border-danger/45 bg-danger/12 px-4 py-3 text-xs text-danger-text"
        >
          {errorMessage}
        </p>
      )}

      {section === "tasks" && (
        <>
          {!loading && tasks.length === 0 && !errorMessage && (
            <div className="aether-card border border-edge bg-surface p-6 text-center text-xs text-muted">
              Brak zapisanych zadań dla wybranego filtra.
            </div>
          )}

          <ul className="space-y-2.5">
            {tasks.map((task) => {
              const isOpen = expandedId === task.id;
              const summary =
                task.result && typeof task.result.summary === "string"
                  ? task.result.summary
                  : null;

              return (
                <li
                  key={task.id}
                  className="aether-card border border-edge bg-surface p-4 text-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-fg">{task.title}</p>
                      <p className="mt-0.5 truncate text-muted">„{task.command}”</p>
                    </div>
                    <span
                      className={`shrink-0 rounded-lg border border-edge px-2.5 py-0.5 text-[11px] font-semibold ${STATUS_BADGE[task.status]}`}
                    >
                      {task.status}
                    </span>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] tabular-nums text-muted">
                    <div className="flex flex-wrap gap-4">
                      <span>Start: {formatTimestamp(task.started_at ?? task.created_at)}</span>
                      <span>Czas: {formatDuration(task.started_at, task.completed_at)}</span>
                      <span>
                        Kroki: {task.progress.completed_steps}/{task.progress.total_steps}
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => setExpandedId(isOpen ? null : task.id)}
                      className="text-accent-text hover:underline"
                    >
                      {isOpen ? "Ukryj szczegóły" : "Szczegóły"}
                    </button>
                  </div>

                  {isOpen && (
                    <div className="mt-3 space-y-2 border-t border-edge pt-3">
                      {summary && <p className="text-ok-text">{summary}</p>}
                      {task.error && <p className="text-danger-text">{task.error}</p>}
                      {task.steps.length > 0 && (
                        <ul className="space-y-1 text-fg/75">
                          {task.steps.map((s) => (
                            <li key={s.id} className="flex justify-between gap-2">
                              <span>
                                {s.step_index + 1}. {s.title}
                              </span>
                              <span className="text-[11px] text-muted">
                                {s.status}
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}

      {section === "security" && (
        <>
          {!loading && securityEvents.length === 0 && !errorMessage && (
            <div className="aether-card border border-edge bg-surface p-6 text-center text-xs text-muted">
              Brak zarejestrowanych zdarzeń bezpieczeństwa.
            </div>
          )}

          <ul className="space-y-2" data-testid="security-events-list">
            {securityEvents.map((ev) => (
              <li
                key={ev.id}
                className="aether-card border border-edge bg-surface p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-lg border border-edge px-2 py-0.5 text-[11px] font-semibold ${decisionBadgeStyle(ev.decision)}`}
                    >
                      {ev.decision}
                    </span>
                    {ev.risk_level && (
                      <span className="rounded-lg border border-accent/50 bg-canvas px-1.5 py-0.5 text-[11px] font-semibold text-accent-text">
                        {ev.risk_level}
                      </span>
                    )}
                    {ev.tool_name && (
                      <code className="font-mono text-[11px] text-fg/80">{ev.tool_name}</code>
                    )}
                  </div>
                  <span className="font-mono text-[10px] tabular-nums text-muted">
                    {formatTimestamp(ev.created_at)}
                  </span>
                </div>
                <p className="mt-2 text-fg/80">{ev.reason}</p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
