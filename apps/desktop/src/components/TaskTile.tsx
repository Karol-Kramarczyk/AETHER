import { useState } from "react";
import type { StepStatus, TaskRecord, TaskStatus } from "../types/system";

interface TaskTileProps {
  task: TaskRecord;
  cancelling: boolean;
  decidingApproval: boolean;
  onCancel: (taskId: string) => void;
  onApprove: (approvalId: string) => void;
  onDeny: (approvalId: string) => void;
}

const TASK_STATUS_LABEL: Record<TaskStatus, string> = {
  pending: "Oczekuje",
  planning: "Planowanie",
  running: "Wykonywanie",
  waiting_for_approval: "Oczekuje na zgodę",
  completed: "Zakończone",
  failed: "Nieudane",
  cancelled: "Anulowane",
};

const TASK_STATUS_STYLE: Record<TaskStatus, string> = {
  pending: "bg-white/10 text-[#F2F2F5]/80",
  planning: "bg-[#9275E8]/20 text-[#C5B4FA]",
  running: "bg-[#9275E8]/25 text-[#D4C7FC]",
  waiting_for_approval: "bg-[#E5A93C]/20 text-[#F2C97D]",
  completed: "bg-[#5AC89A]/20 text-[#7FDAB3]",
  failed: "bg-[#E05A6D]/20 text-[#F4A6B0]",
  cancelled: "bg-white/10 text-[#F2F2F5]/65",
};

function stepSymbol(status: StepStatus): string {
  switch (status) {
    case "completed":
      return "✓";
    case "running":
      return "●";
    case "waiting_for_approval":
      return "?";
    case "failed":
      return "✕";
    case "cancelled":
    case "skipped":
      return "–";
    default:
      return "○";
  }
}

function stepTextColor(status: StepStatus): string {
  switch (status) {
    case "completed":
      return "text-[#7FDAB3]";
    case "running":
      return "text-[#C5B4FA] font-medium";
    case "waiting_for_approval":
      return "text-[#F2C97D] font-medium";
    case "failed":
      return "text-[#F4A6B0]";
    case "cancelled":
    case "skipped":
      return "text-[#F2F2F5]/45";
    default:
      return "text-[#F2F2F5]/75";
  }
}

export function formatTimestamp(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleTimeString("pl-PL", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function TaskTile({
  task,
  cancelling,
  decidingApproval,
  onCancel,
  onApprove,
  onDeny,
}: TaskTileProps) {
  const [expanded, setExpanded] = useState(false);

  const isActive =
    task.status === "pending" ||
    task.status === "planning" ||
    task.status === "running" ||
    task.status === "waiting_for_approval";

  const totalSteps = task.progress.total_steps;
  const completedSteps = task.progress.completed_steps;
  const progressPercent = totalSteps > 0 ? Math.round((completedSteps / totalSteps) * 100) : 0;

  const resultSummary =
    task.result && typeof task.result.summary === "string" ? task.result.summary : null;
  const resultPreview =
    task.result && typeof task.result.stdout === "string" && task.result.stdout.trim().length > 0
      ? task.result.stdout
      : task.result && typeof task.result.content === "string" && task.result.content.trim().length > 0
        ? task.result.content
        : null;

  return (
    <section
      aria-label="Aktualne zadanie AETHER"
      data-testid="main-task-tile"
      className="aether-tile-enter w-full max-w-xl rounded-2xl border border-white/10 bg-[#191A20] p-5 shadow-xl"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] uppercase tracking-wider text-[#F2F2F5]/45">
            Bieżące zadanie
          </p>
          <h2 className="mt-0.5 text-base font-semibold text-[#F2F2F5]">{task.title}</h2>
          <p className="mt-1 truncate text-xs text-[#F2F2F5]/60">
            Polecenie: <span className="text-[#F2F2F5]/85">„{task.command}”</span>
          </p>
        </div>

        <span
          data-testid="task-status-badge"
          className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-medium ${TASK_STATUS_STYLE[task.status]}`}
        >
          {TASK_STATUS_LABEL[task.status]}
        </span>
      </div>

      {task.current_step && (
        <div className="mt-3 rounded-xl border border-[#9275E8]/25 bg-[#101114] px-3 py-2 text-xs">
          <span className="text-[#F2F2F5]/50">Aktualny krok: </span>
          <span className="font-medium text-[#C5B4FA]">{task.current_step.title}</span>
        </div>
      )}

      {task.steps.length > 0 && (
        <div className="mt-4 space-y-2">
          <ul className="space-y-1.5 text-xs">
            {task.steps.map((step) => (
              <li key={step.id} className="flex items-start gap-2.5">
                <span className={`w-3.5 shrink-0 text-center ${stepTextColor(step.status)}`}>
                  {stepSymbol(step.status)}
                </span>
                <span className={stepTextColor(step.status)}>{step.title}</span>
              </li>
            ))}
          </ul>

          <div className="pt-2">
            <div className="mb-1 flex items-center justify-between text-[11px] text-[#F2F2F5]/60">
              <span>
                Postęp: {completedSteps} z {totalSteps} kroków
              </span>
              <span>Start: {formatTimestamp(task.started_at ?? task.created_at)}</span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#101114]">
              <div
                className="h-full rounded-full bg-[#9275E8] transition-all duration-300"
                style={{ width: `${progressPercent}%` }}
              />
            </div>
          </div>
        </div>
      )}

      {task.status === "waiting_for_approval" && task.pending_approval && (
        <div
          data-testid="approval-prompt"
          className="mt-4 space-y-2.5 rounded-xl border border-[#E5A93C]/45 bg-[#E5A93C]/10 p-3.5 text-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-[#F2C97D]">
              Wymagana zgoda użytkownika
            </span>
            <span className="rounded-full bg-[#E5A93C]/25 px-2 py-0.5 text-[11px] font-semibold text-[#F7DC9E]">
              Poziom {task.pending_approval.risk_level}
            </span>
          </div>

          <dl className="space-y-1 text-[#F2F2F5]/85">
            <div>
              <dt className="inline text-[#F2F2F5]/55">Operacja: </dt>
              <dd className="inline font-medium">
                {task.pending_approval.operation_summary} ({task.pending_approval.tool_name})
              </dd>
            </div>
            <div>
              <dt className="inline text-[#F2F2F5]/55">Zasoby: </dt>
              <dd className="inline break-all font-mono text-[11px]">
                {task.pending_approval.target_resources.join(", ")}
              </dd>
            </div>
            <div>
              <dt className="inline text-[#F2F2F5]/55">Skutek: </dt>
              <dd className="inline">{task.pending_approval.expected_effect}</dd>
            </div>
            <div className="flex flex-wrap gap-4 pt-0.5 text-[11px] text-[#F2F2F5]/70">
              <span>
                Odwracalność:{" "}
                <strong className="text-[#F2F2F5]">
                  {task.pending_approval.reversible ? "Odwracalne" : "Nieodwracalne"}
                </strong>
              </span>
              <span>
                Dane zewnętrzne:{" "}
                <strong className="text-[#F2F2F5]">
                  {task.pending_approval.sends_data_externally
                    ? "Wysyła poza komputer"
                    : "Wyłącznie lokalnie"}
                </strong>
              </span>
            </div>
          </dl>

          <div className="flex flex-wrap gap-2 pt-1">
            <button
              type="button"
              disabled={decidingApproval}
              onClick={() => onApprove(task.pending_approval!.id)}
              className="rounded-lg bg-[#9275E8] px-3.5 py-1.5 text-xs font-semibold text-[#101114] transition hover:bg-[#A68EF0] disabled:opacity-50"
            >
              {decidingApproval ? "Przetwarzanie..." : "Zatwierdź"}
            </button>
            <button
              type="button"
              disabled={decidingApproval}
              onClick={() => onDeny(task.pending_approval!.id)}
              className="rounded-lg border border-[#E05A6D]/45 bg-[#101114] px-3.5 py-1.5 text-xs font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/15 disabled:opacity-50"
            >
              Odrzuć
            </button>
          </div>
        </div>
      )}

      {resultSummary && (
        <div
          data-testid="task-result-summary"
          className="mt-4 space-y-2 rounded-xl border border-[#5AC89A]/25 bg-[#5AC89A]/10 px-3 py-2.5 text-xs text-[#BFEFD9]"
        >
          <p>{resultSummary}</p>
          {resultPreview && (
            <pre
              data-testid="task-result-preview"
              className="max-h-40 overflow-auto rounded-lg bg-[#101114]/90 p-2.5 font-mono text-[11px] text-[#F2F2F5]/90"
            >
              {resultPreview}
            </pre>
          )}
        </div>
      )}

      {task.error && (
        <div
          role="alert"
          data-testid="task-error-banner"
          className="mt-4 rounded-xl border border-[#E05A6D]/30 bg-[#E05A6D]/10 px-3 py-2.5 text-xs text-[#F4A6B0]"
        >
          {task.error}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-3">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="rounded-lg border border-white/10 bg-[#101114] px-3 py-1.5 text-xs font-medium text-[#F2F2F5]/85 transition hover:border-[#9275E8]/50 hover:text-[#F2F2F5]"
        >
          {expanded ? "Zwiń szczegóły" : "Szczegóły"}
        </button>

        {isActive && (
          <button
            type="button"
            disabled={cancelling}
            onClick={() => onCancel(task.id)}
            className="rounded-lg border border-[#E05A6D]/40 bg-[#E05A6D]/15 px-3 py-1.5 text-xs font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-50"
          >
            {cancelling ? "Zatrzymywanie..." : "Zatrzymaj"}
          </button>
        )}
      </div>

      {expanded && (
        <div className="mt-3 space-y-2.5 border-t border-white/10 pt-3 text-xs">
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-[#101114] p-3 text-[#F2F2F5]/75">
            <div>
              <span className="block text-[#F2F2F5]/45">ID zadania</span>
              <code className="text-[11px] text-[#F2F2F5]">{task.id}</code>
            </div>
            <div>
              <span className="block text-[#F2F2F5]/45">Zakończono</span>
              <span className="text-[#F2F2F5]">{formatTimestamp(task.completed_at)}</span>
            </div>
          </div>

          {task.steps.map((step) => (
            <div key={step.id} className="rounded-xl bg-[#101114] p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-[#F2F2F5]">
                  {step.step_index + 1}. {step.title}
                </span>
                <span className="text-[11px] uppercase text-[#F2F2F5]/50">{step.status}</span>
              </div>
              <p className="mt-1 text-[#F2F2F5]/60">{step.description}</p>
              {step.result && (
                <pre className="mt-2 overflow-x-auto rounded-lg bg-[#191A20] p-2 text-[11px] text-[#C5B4FA]">
                  {JSON.stringify(step.result, null, 2)}
                </pre>
              )}
              {step.error && <p className="mt-1 text-[#F4A6B0]">{step.error}</p>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
