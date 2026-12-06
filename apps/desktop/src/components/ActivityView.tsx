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
  pending: "bg-white/10 text-[#F2F2F5]/80",
  planning: "bg-[#9275E8]/20 text-[#C5B4FA]",
  running: "bg-[#9275E8]/25 text-[#D4C7FC]",
  waiting_for_approval: "bg-[#E5A93C]/20 text-[#F2C97D]",
  paused: "bg-[#7AA7E8]/20 text-[#A7C7F5]",
  completed: "bg-[#5AC89A]/20 text-[#7FDAB3]",
  failed: "bg-[#E05A6D]/20 text-[#F4A6B0]",
  cancelled: "bg-white/10 text-[#F2F2F5]/65",
};

function decisionBadgeStyle(decision: string): string {
  if (decision.startsWith("blocked") || decision === "approval_denied") {
    return "bg-[#E05A6D]/20 text-[#F4A6B0]";
  }
  if (decision === "approval_requested") {
    return "bg-[#E5A93C]/20 text-[#F2C97D]";
  }
  if (decision.startsWith("allowed") || decision === "approval_granted") {
    return "bg-[#5AC89A]/20 text-[#7FDAB3]";
  }
  return "bg-[#9275E8]/20 text-[#C5B4FA]";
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
    <section aria-label="Historia aktywności" className="w-full max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-[#191A20] p-4">
        <div>
          <h1 className="text-base font-semibold text-[#F2F2F5]">Activity Center</h1>
          <p className="text-xs text-[#F2F2F5]/55">
            Historia zadań oraz decyzji Permission Manager (R0–R4) w SQLite
          </p>
        </div>

        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5]/85 transition hover:border-[#9275E8]/60 disabled:opacity-50"
        >
          {loading ? "Ładowanie..." : "Odśwież"}
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-1.5 rounded-xl border border-white/10 bg-[#191A20] p-1">
          <button
            type="button"
            onClick={() => setSection("tasks")}
            className={`rounded-lg px-3 py-1 text-xs font-medium transition ${
              section === "tasks"
                ? "bg-[#9275E8]/25 text-[#F2F2F5]"
                : "text-[#F2F2F5]/60 hover:text-[#F2F2F5]"
            }`}
          >
            Zadania ({tasks.length})
          </button>
          <button
            type="button"
            onClick={() => setSection("security")}
            className={`rounded-lg px-3 py-1 text-xs font-medium transition ${
              section === "security"
                ? "bg-[#9275E8]/25 text-[#F2F2F5]"
                : "text-[#F2F2F5]/60 hover:text-[#F2F2F5]"
            }`}
          >
            Bezpieczeństwo i zgody ({securityEvents.length})
          </button>
        </div>

        {section === "tasks" && (
          <div className="flex flex-wrap gap-1.5">
            {FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => onFilterChange(f.key)}
                className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                  activeFilter === f.key
                    ? "bg-[#9275E8] text-[#101114]"
                    : "border border-white/10 bg-[#191A20] text-[#F2F2F5]/75 hover:border-[#9275E8]/40"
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
          className="rounded-xl border border-[#E05A6D]/30 bg-[#E05A6D]/10 px-4 py-3 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {section === "tasks" && (
        <>
          {!loading && tasks.length === 0 && !errorMessage && (
            <div className="rounded-2xl border border-white/10 bg-[#191A20] p-6 text-center text-xs text-[#F2F2F5]/55">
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
                  className="rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-[#F2F2F5]">{task.title}</p>
                      <p className="mt-0.5 truncate text-[#F2F2F5]/60">„{task.command}”</p>
                    </div>
                    <span
                      className={`shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${STATUS_BADGE[task.status]}`}
                    >
                      {task.status}
                    </span>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#F2F2F5]/55">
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
                      className="text-[#C5B4FA] hover:underline"
                    >
                      {isOpen ? "Ukryj szczegóły" : "Szczegóły"}
                    </button>
                  </div>

                  {isOpen && (
                    <div className="mt-3 space-y-2 border-t border-white/10 pt-3">
                      {summary && <p className="text-[#BFEFD9]">{summary}</p>}
                      {task.error && <p className="text-[#F4A6B0]">{task.error}</p>}
                      {task.steps.length > 0 && (
                        <ul className="space-y-1 text-[#F2F2F5]/75">
                          {task.steps.map((s) => (
                            <li key={s.id} className="flex justify-between gap-2">
                              <span>
                                {s.step_index + 1}. {s.title}
                              </span>
                              <span className="uppercase text-[#F2F2F5]/50">{s.status}</span>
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
            <div className="rounded-2xl border border-white/10 bg-[#191A20] p-6 text-center text-xs text-[#F2F2F5]/55">
              Brak zarejestrowanych zdarzeń bezpieczeństwa.
            </div>
          )}

          <ul className="space-y-2" data-testid="security-events-list">
            {securityEvents.map((ev) => (
              <li
                key={ev.id}
                className="rounded-2xl border border-white/10 bg-[#191A20] p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${decisionBadgeStyle(ev.decision)}`}
                    >
                      {ev.decision}
                    </span>
                    {ev.risk_level && (
                      <span className="rounded bg-[#101114] px-1.5 py-0.5 text-[11px] font-semibold text-[#C5B4FA]">
                        {ev.risk_level}
                      </span>
                    )}
                    {ev.tool_name && (
                      <code className="text-[11px] text-[#F2F2F5]/80">{ev.tool_name}</code>
                    )}
                  </div>
                  <span className="text-[11px] text-[#F2F2F5]/45">
                    {formatTimestamp(ev.created_at)}
                  </span>
                </div>
                <p className="mt-2 text-[#F2F2F5]/80">{ev.reason}</p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
