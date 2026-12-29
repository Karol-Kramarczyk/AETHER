import { useState } from "react";
import type { StepStatus, TaskRecord, TaskStatus } from "../types/system";
import { SpeakerIcon } from "./icons";
import {
  SANDBOX_EPHEMERAL_SCRIPT_TOOL,
  SandboxScriptApproval,
} from "./SandboxScriptApproval";

interface TaskTileProps {
  task: TaskRecord;
  pausing: boolean;
  resuming: boolean;
  cancelling: boolean;
  decidingApproval: boolean;
  onPause: (taskId: string) => void;
  onResume: (taskId: string) => void;
  onCancel: (taskId: string) => void;
  onApprove: (approvalId: string) => void;
  onDeny: (approvalId: string) => void;
  onSpeak?: (text: string) => void;
}

const TASK_STATUS_LABEL: Record<TaskStatus, string> = {
  pending: "Oczekuje",
  planning: "Planowanie",
  running: "Wykonywanie",
  waiting_for_approval: "Oczekuje na zgodę",
  paused: "Wstrzymane",
  completed: "Zakończone",
  failed: "Nieudane",
  cancelled: "Anulowane",
};

const TASK_STATUS_STYLE: Record<TaskStatus, string> = {
  pending: "bg-white/10 text-[#F2F2F5]/80",
  planning: "bg-accent-soft/20 text-accent-text",
  running: "bg-accent-soft/25 text-accent-pale",
  waiting_for_approval: "bg-[#E5A93C]/20 text-[#F2C97D]",
  paused: "bg-[#7AA7E8]/20 text-[#A7C7F5]",
  completed: "bg-[#5AC89A]/20 text-[#7FDAB3]",
  failed: "bg-[#E05A6D]/20 text-[#F4A6B0]",
  cancelled: "bg-white/10 text-[#F2F2F5]/65",
};

const STEP_STATUS_LABEL: Record<StepStatus, string> = {
  pending: "oczekuje",
  ready: "gotowy",
  running: "wykonywany",
  waiting_for_approval: "czeka na zgodę",
  completed: "zweryfikowany",
  failed: "błąd",
  skipped: "pominięty",
  cancelled: "anulowany",
};

function stepSymbol(status: StepStatus): string {
  switch (status) {
    case "completed":
      return "✓";
    case "running":
      return "●";
    case "ready":
      return "◉";
    case "waiting_for_approval":
      return "?";
    case "failed":
      return "✕";
    case "skipped":
      return "↷";
    case "cancelled":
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
      return "text-accent-text font-medium";
    case "ready":
      return "text-[#F2F2F5]/90";
    case "waiting_for_approval":
      return "text-[#F2C97D] font-medium";
    case "failed":
      return "text-[#F4A6B0]";
    case "cancelled":
    case "skipped":
      return "text-[#F2F2F5]/45";
    default:
      return "text-[#F2F2F5]/65";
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
  pausing,
  resuming,
  cancelling,
  decidingApproval,
  onPause,
  onResume,
  onCancel,
  onApprove,
  onDeny,
  onSpeak,
}: TaskTileProps) {
  const [expanded, setExpanded] = useState(false);

  const canPause = task.status === "running" || task.status === "waiting_for_approval";
  const canResume = task.status === "paused";
  const canCancel =
    task.status === "pending" ||
    task.status === "planning" ||
    task.status === "running" ||
    task.status === "waiting_for_approval" ||
    task.status === "paused";

  const totalSteps = task.progress.total_steps;
  const completedSteps = task.progress.completed_steps;
  const progressPercent = totalSteps > 0 ? Math.round((completedSteps / totalSteps) * 100) : 0;

  const resultSummary =
    task.result && typeof task.result.summary === "string" && task.result.summary.trim().length > 0
      ? task.result.summary
      : null;
  const resultStdout =
    task.result && typeof task.result.stdout === "string" && task.result.stdout.trim().length > 0
      ? task.result.stdout
      : null;
  const resultStderr =
    task.result && typeof task.result.stderr === "string" && task.result.stderr.trim().length > 0
      ? task.result.stderr
      : null;
  const resultContent =
    task.result && typeof task.result.content === "string" && task.result.content.trim().length > 0
      ? task.result.content
      : null;
  const resultPreview = resultStdout ?? resultContent;
  const dryRunSteps =
    task.result?.dry_run === true && Array.isArray(task.result.step_summaries)
      ? task.result.step_summaries.map(String)
      : [];
  const resultTruncated = Boolean(
    task.result &&
      (task.result.truncated === true ||
        task.result.stdout_truncated === true ||
        task.result.stderr_truncated === true)
  );
  const hasResultDisplay = Boolean(resultSummary || resultPreview || resultStderr);

  return (
    <section
      aria-label="Aktualne zadanie AETHER"
      data-testid="main-task-tile"
      className="aether-tile-enter aether-tactical-panel aether-chamfer w-full max-w-xl border border-white/15 bg-[#13151B] p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-accent-soft">
            Bieżące zadanie
          </p>
          <h2 className="mt-0.5 text-base font-semibold text-[#F2F2F5]">{task.title}</h2>
          <p className="mt-1 truncate text-xs text-[#F2F2F5]/60">
            Polecenie: <span className="text-[#F2F2F5]/85">„{task.command}”</span>
          </p>
        </div>

        <span
          data-testid="task-status-badge"
          className={`shrink-0 rounded-[2px] border border-white/10 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] ${TASK_STATUS_STYLE[task.status]}`}
        >
          {TASK_STATUS_LABEL[task.status]}
        </span>
      </div>

      {task.current_step && (
        <div className="mt-3 rounded-[3px] border border-accent/40 border-l-2 border-l-accent-soft bg-[#0A0B0E] px-3 py-2 text-xs">
          <div>
            <span className="font-mono text-[11px] tabular-nums text-[#F2F2F5]/55">
              {task.status === "paused"
                ? `Następny krok po wznowieniu (${task.current_step.step_index + 1}/${totalSteps}): `
                : `Aktualny krok (${task.current_step.step_index + 1}/${totalSteps}): `}
            </span>
            <span className="font-medium text-accent-text">{task.current_step.title}</span>
          </div>
          {task.current_step.intent && (
            <p className="mt-0.5 text-[11px] text-[#F2F2F5]/55">{task.current_step.intent}</p>
          )}
        </div>
      )}

      {task.steps.length > 0 && (
        <div className="mt-4 space-y-2">
          <ul className="space-y-1.5 text-xs">
            {task.steps.map((step) => (
              <li key={step.id} className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2.5">
                  <span className={`w-3.5 shrink-0 font-mono text-center ${stepTextColor(step.status)}`}>
                    {stepSymbol(step.status)}
                  </span>
                  <span className="shrink-0 text-[#F2F2F5]/45 tabular-nums">{step.step_index + 1}.</span>
                  <span className={stepTextColor(step.status)}>{step.title}</span>
                </div>
                <span className="shrink-0 font-mono text-[10px] uppercase tracking-[0.08em] text-[#F2F2F5]/45">
                  {step.result?.dry_run === true
                    ? "tylko podgląd"
                    : step.repair?.attempted && step.status === "completed"
                    ? "naprawiono · zweryfikowany"
                    : STEP_STATUS_LABEL[step.status]}
                </span>
              </li>
            ))}
          </ul>

          <div className="pt-2">
            <div className="mb-1.5 flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.12em] tabular-nums text-[#F2F2F5]/60">
              <span data-testid="task-progress-text">
                Postęp: {completedSteps} z {totalSteps} kroków
              </span>
              <span>
                {task.status === "paused" && task.paused_at
                  ? `Wstrzymano: ${formatTimestamp(task.paused_at)}`
                  : `Start: ${formatTimestamp(task.started_at ?? task.created_at)}`}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-[1px] border border-white/10 bg-[#0A0B0E]">
              <div
                className="h-full bg-gradient-to-r from-accent to-accent-soft transition-all duration-300"
                style={{ width: `${progressPercent}%` }}
              />
            </div>
          </div>
        </div>
      )}

      {task.status === "waiting_for_approval" &&
        task.pending_approval &&
        (task.pending_approval.tool_name === SANDBOX_EPHEMERAL_SCRIPT_TOOL ? (
          <SandboxScriptApproval
            key={task.pending_approval.id}
            approval={task.pending_approval}
            stepContextLabel={
              task.current_step
                ? `Krok ${task.current_step.step_index + 1} z ${totalSteps}`
                : null
            }
            decidingApproval={decidingApproval}
            onApprove={onApprove}
            onDeny={onDeny}
          />
        ) : (
          <div
            data-testid="approval-prompt"
            className="mt-4 space-y-2.5 rounded-[3px] border border-[#E5A93C]/55 border-l-2 border-l-[#E5A93C] bg-[#E5A93C]/10 p-3.5 text-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F2C97D]">
                Wymagana zgoda użytkownika
                {task.current_step
                  ? ` · Krok ${task.current_step.step_index + 1} z ${totalSteps}`
                  : ""}
              </span>
              <span className="rounded-[2px] border border-[#E5A93C]/50 bg-[#E5A93C]/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-[0.14em] text-[#F7DC9E]">
                Poziom {task.pending_approval.risk_level}
              </span>
            </div>

            <dl className="space-y-1 text-[#F2F2F5]/85">
              <div>
                <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
                  Operacja:{" "}
                </dt>
                <dd className="inline font-medium">
                  {task.pending_approval.operation_summary} ({task.pending_approval.tool_name})
                </dd>
              </div>
              <div>
                <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
                  Zasoby:{" "}
                </dt>
                <dd className="inline break-all font-mono text-[11px] text-accent-text">
                  {task.pending_approval.target_resources.join(", ")}
                </dd>
              </div>
              <div>
                <dt className="inline font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
                  Skutek:{" "}
                </dt>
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
                data-testid="approve-button"
                disabled={decidingApproval}
                onClick={() => onApprove(task.pending_approval!.id)}
                className="aether-cut-sm bg-accent px-3.5 py-1.5 font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-on-accent transition hover:bg-accent-soft disabled:opacity-50"
              >
                {decidingApproval ? "Przetwarzanie..." : "Zatwierdź"}
              </button>
              <button
                type="button"
                data-testid="deny-button"
                disabled={decidingApproval}
                onClick={() => onDeny(task.pending_approval!.id)}
                className="aether-cut-sm border border-[#E05A6D]/55 bg-[#0A0B0E] px-3.5 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/20 disabled:opacity-50"
              >
                Odrzuć
              </button>
            </div>
          </div>
        ))}

      {hasResultDisplay && (
        <div
          data-testid="task-result-summary"
          className="mt-4 space-y-2 rounded-[3px] border border-[#5AC89A]/35 border-l-2 border-l-[#5AC89A] bg-[#5AC89A]/10 px-3 py-2.5 text-xs text-[#BFEFD9]"
        >
          {resultSummary && <p>{resultSummary}</p>}
          {resultSummary && onSpeak && !canCancel && (
            <button
              type="button"
              data-testid="task-speak-btn"
              aria-label="Przeczytaj wynik na głos"
              title="Przeczytaj na głos"
              onClick={() => onSpeak(resultSummary)}
              className="text-[#F2F2F5]/60 transition hover:text-white"
            >
              <SpeakerIcon />
            </button>
          )}
          {dryRunSteps.length > 0 && (
            <ol data-testid="task-dry-run" className="list-decimal space-y-0.5 pl-5">
              {dryRunSteps.map((line, index) => (
                <li key={index}>{line}</li>
              ))}
            </ol>
          )}
          {resultPreview && (
            <pre
              data-testid="task-result-preview"
              className="max-h-40 overflow-auto whitespace-pre-wrap rounded-[2px] border border-white/10 bg-[#0A0B0E] p-2.5 font-mono text-[11px] text-[#F2F2F5]/90"
            >
              {resultPreview}
            </pre>
          )}
          {resultStderr && (
            <div className="space-y-1">
              <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#F4A6B0]">
                stderr
              </p>
              <pre
                data-testid="task-result-stderr"
                className="max-h-32 overflow-auto rounded-[2px] border border-[#E05A6D]/40 bg-[#0A0B0E] p-2.5 font-mono text-[11px] text-[#F4A6B0]"
              >
                {resultStderr}
              </pre>
            </div>
          )}
          {resultTruncated && (
            <p className="text-[11px] text-[#F2C97D]">
              Wyjście skryptu zostało przycięte do limitu bufora sandboxa.
            </p>
          )}
        </div>
      )}

      {task.error && (
        <div
          role="alert"
          data-testid="task-error-banner"
          className="mt-4 rounded-[3px] border border-[#E05A6D]/45 border-l-2 border-l-[#E05A6D] bg-[#E05A6D]/12 px-3 py-2.5 text-xs text-[#F4A6B0]"
        >
          {task.error}
        </div>
      )}

      {task.error_report && (
        <div
          data-testid="task-error-report"
          className="mt-3 space-y-2 rounded-[3px] border border-[#E05A6D]/40 bg-[#0A0B0E] p-3.5 text-xs text-[#F2F2F5]/85"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11px] font-semibold text-[#F4A6B0]">
              Raport błędu · Krok {task.error_report.step_index + 1}: {task.error_report.step_title}
            </span>
            <span className="font-mono text-[10px] uppercase tracking-[0.1em] text-[#F2F2F5]/55">
              Stan systemu zmieniony:{" "}
              <strong className="text-[#F2F2F5]">
                {task.error_report.system_state_changed ? "Tak" : "Nie"}
              </strong>
            </span>
          </div>

          {task.error_report.tool_name && (
            <p className="text-[11px] text-[#F2F2F5]/65">
              Narzędzie: <code className="text-accent-text">{task.error_report.tool_name}</code>
            </p>
          )}

          {task.error_report.repair_attempts.length > 0 ? (
            <div>
              <p className="font-mono text-[11px] font-medium text-[#F2C97D]">
                Wykonane próby samonaprawy ({task.error_report.repair_attempts.length}/1):
              </p>
              <ul className="mt-0.5 list-disc pl-4 text-[11px] text-[#F2F2F5]/75">
                {task.error_report.repair_attempts.map((attempt, idx) => (
                  <li key={idx}>{attempt}</li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="text-[11px] text-[#F2F2F5]/55">
              Samonaprawa: nie podjęto (brak bezpiecznej ścieżki lub blokada polityki).
            </p>
          )}

          {task.error_report.reverification_result && (
            <p className="text-[11px] text-[#F2F2F5]/75">
              Weryfikacja: {task.error_report.reverification_result}
            </p>
          )}

          {task.error_report.suggested_solutions.length > 0 && (
            <div>
              <p className="text-[11px] font-medium text-[#F2F2F5]/70">Proponowane rozwiązania:</p>
              <ul className="mt-0.5 list-disc pl-4 text-[11px] text-[#F2F2F5]/70">
                {task.error_report.suggested_solutions.map((sol, idx) => (
                  <li key={idx}>{sol}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-3">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/85 transition hover:border-accent-soft/70 hover:text-[#F2F2F5]"
        >
          {expanded ? "Zwiń szczegóły" : "Szczegóły"}
        </button>

        <div className="flex flex-wrap items-center gap-2">
          {canPause && (
            <button
              type="button"
              data-testid="pause-task-btn"
              disabled={pausing || cancelling}
              onClick={() => onPause(task.id)}
              className="aether-cut-sm border border-[#7AA7E8]/55 bg-[#7AA7E8]/15 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#A7C7F5] transition hover:bg-[#7AA7E8]/25 disabled:opacity-50"
            >
              {pausing ? "Wstrzymywanie..." : "Pauza"}
            </button>
          )}

          {canResume && (
            <button
              type="button"
              data-testid="resume-task-btn"
              disabled={resuming || cancelling}
              onClick={() => onResume(task.id)}
              className="aether-cut-sm bg-accent px-3 py-1.5 font-mono text-[10px] font-bold uppercase tracking-[0.12em] text-on-accent transition hover:bg-accent-soft disabled:opacity-50"
            >
              {resuming ? "Wznawianie..." : "Wznów"}
            </button>
          )}

          {canCancel && (
            <button
              type="button"
              data-testid="cancel-task-btn"
              disabled={cancelling || pausing || resuming}
              onClick={() => onCancel(task.id)}
              className="aether-cut-sm border border-[#E05A6D]/55 bg-[#E05A6D]/15 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-50"
            >
              {cancelling ? "Zatrzymywanie..." : "Zatrzymaj"}
            </button>
          )}
        </div>
      </div>

      {expanded && (
        <div className="mt-3 space-y-2.5 border-t border-white/10 pt-3 text-xs">
          <div className="grid grid-cols-2 gap-2 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-[#F2F2F5]/75">
            <div>
              <span className="block font-mono text-[10px] uppercase tracking-[0.12em] text-[#F2F2F5]/45">
                ID zadania
              </span>
              <code className="font-mono text-[11px] text-[#F2F2F5]">{task.id}</code>
            </div>
            <div>
              <span className="block font-mono text-[10px] uppercase tracking-[0.12em] text-[#F2F2F5]/45">
                Zakończono
              </span>
              <span className="font-mono text-[11px] tabular-nums text-[#F2F2F5]">
                {formatTimestamp(task.completed_at)}
              </span>
            </div>
          </div>

          {task.steps.map((step) => (
            <div
              key={step.id}
              className="space-y-1.5 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-[#F2F2F5]">
                  {step.step_index + 1}. {step.title}
                </span>
                <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-[#F2F2F5]/50">
                  {step.status}
                </span>
              </div>
              <p className="text-[#F2F2F5]/65">
                <strong className="text-[#F2F2F5]/80">Zamiar:</strong> {step.intent || step.description}
              </p>
              {step.tool_name && (
                <p className="text-[11px] text-[#F2F2F5]/60">
                  <strong className="text-[#F2F2F5]/80">Wykonanie:</strong>{" "}
                  <code className="text-accent-text">{step.tool_name}</code>
                </p>
              )}
              {step.success_condition && (
                <p className="text-[11px] text-[#F2F2F5]/60">
                  <strong className="text-[#F2F2F5]/80">Warunek sukcesu:</strong> {step.success_condition}
                </p>
              )}
              {step.verification && (
                <p
                  className={`text-[11px] ${
                    step.verification.verified ? "text-[#7FDAB3]" : "text-[#F4A6B0]"
                  }`}
                >
                  <strong>Weryfikacja:</strong> {step.verification.details}
                </p>
              )}
              {step.repair?.attempted && (
                <p className="text-[11px] text-[#F2C97D]">
                  <strong>Samonaprawa ({step.repair.attempts_count}/1):</strong>{" "}
                  {step.repair.actions.join("; ")}
                </p>
              )}
              {step.result && (
                <pre className="mt-1 overflow-x-auto rounded-[2px] border border-white/10 bg-[#13151B] p-2 font-mono text-[11px] text-accent-text">
                  {JSON.stringify(step.result, null, 2)}
                </pre>
              )}
              {step.error && <p className="text-[#F4A6B0]">{step.error}</p>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
