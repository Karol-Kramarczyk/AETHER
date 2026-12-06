import { useState } from "react";
import type { TaskRecord, TaskStatus } from "../types/system";
import { formatTimestamp } from "./TaskTile";

interface ActivityViewProps {
  tasks: TaskRecord[];
  loading: boolean;
  errorMessage: string | null;
  activeFilter: TaskStatus | "all";
  onFilterChange: (filter: TaskStatus | "all") => void;
  onRefresh: () => void;
}

const FILTERS: Array<{ key: TaskStatus | "all"; label: string }> = [
  { key: "all", label: "Wszystkie" },
  { key: "completed", label: "Wykonane" },
  { key: "failed", label: "Nieudane" },
  { key: "cancelled", label: "Anulowane" },
];

const STATUS_BADGE: Record<TaskStatus, string> = {
  pending: "bg-white/10 text-[#F2F2F5]/80",
  planning: "bg-[#9275E8]/20 text-[#C5B4FA]",
  running: "bg-[#9275E8]/25 text-[#D4C7FC]",
  waiting_for_approval: "bg-[#E5A93C]/20 text-[#F2C97D]",
  completed: "bg-[#5AC89A]/20 text-[#7FDAB3]",
  failed: "bg-[#E05A6D]/20 text-[#F4A6B0]",
  cancelled: "bg-white/10 text-[#F2F2F5]/65",
};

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
  loading,
  errorMessage,
  activeFilter,
  onFilterChange,
  onRefresh,
}: ActivityViewProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <section aria-label="Historia aktywności" className="w-full max-w-2xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/10 bg-[#191A20] p-4">
        <div>
          <h1 className="text-base font-semibold text-[#F2F2F5]">Activity Center</h1>
          <p className="text-xs text-[#F2F2F5]/55">
            Historia zadań zapisana lokalnie w SQLite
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

      <div className="flex flex-wrap gap-2">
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

      {errorMessage && (
        <p
          role="alert"
          className="rounded-xl border border-[#E05A6D]/30 bg-[#E05A6D]/10 px-4 py-3 text-xs text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {!loading && tasks.length === 0 && !errorMessage && (
        <div className="rounded-2xl border border-white/10 bg-[#191A20] p-6 text-center text-xs text-[#F2F2F5]/55">
          Brak zapisanych zadań dla wybranego filtra.
        </div>
      )}

      <ul className="space-y-2.5">
        {tasks.map((task) => {
          const isOpen = expandedId === task.id;
          const summary =
            task.result && typeof task.result.summary === "string" ? task.result.summary : null;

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
    </section>
  );
}
