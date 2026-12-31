import { useState } from "react";
import type { StepStatus, TaskRecord, TaskStatus } from "../types/system";
import { ConsentRows } from "./ConsentRows";
import { SpeakerIcon } from "./icons";
import { DANGER_BUTTON, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./settings/ui";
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
  pending: "bg-tint/10 text-fg/80",
  planning: "bg-accent-soft/20 text-accent-text",
  running: "bg-accent-soft/25 text-accent-pale",
  waiting_for_approval: "bg-warn/20 text-warn-text",
  paused: "bg-info/20 text-info-text",
  completed: "bg-ok/20 text-ok-text",
  failed: "bg-danger/20 text-danger-text",
  cancelled: "bg-tint/10 text-muted",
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
      return "text-ok-text";
    case "running":
      return "text-accent-text font-medium";
    case "ready":
      return "text-fg/90";
    case "waiting_for_approval":
      return "text-warn-text font-medium";
    case "failed":
      return "text-danger-text";
    case "cancelled":
    case "skipped":
      return "text-muted";
    default:
      return "text-muted";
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
      className="aether-tile-enter aether-card w-full bg-surface p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-base font-semibold text-fg">{task.title}</h2>
          <p className="mt-1 truncate text-xs text-muted">
            Polecenie: <span className="text-fg/85">„{task.command}”</span>
          </p>
        </div>

        <span
          data-testid="task-status-badge"
          className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-medium ${TASK_STATUS_STYLE[task.status]}`}
        >
          {TASK_STATUS_LABEL[task.status]}
        </span>
      </div>

      {task.current_step && (
        <div className="mt-3 text-xs">
          <div>
            <span className="font-mono text-[11px] tabular-nums text-muted">
              {task.status === "paused"
                ? `Następny krok po wznowieniu (${task.current_step.step_index + 1}/${totalSteps}): `
                : `Aktualny krok (${task.current_step.step_index + 1}/${totalSteps}): `}
            </span>
            <span className="font-medium text-accent-text">{task.current_step.title}</span>
          </div>
          {task.current_step.intent && (
            <p className="mt-0.5 text-[11px] text-muted">{task.current_step.intent}</p>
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
                  <span className="shrink-0 text-muted tabular-nums">{step.step_index + 1}.</span>
                  <span className={stepTextColor(step.status)}>{step.title}</span>
                </div>
                <span className="shrink-0 text-[11px] text-muted">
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
            <div className="mb-1.5 flex items-center justify-between text-[11px] tabular-nums text-muted">
              <span data-testid="task-progress-text">
                {`Postęp: ${completedSteps} z ${totalSteps} kroków`}
              </span>
              <span>
                {task.status === "paused" && task.paused_at
                  ? `Wstrzymano: ${formatTimestamp(task.paused_at)}`
                  : `Start: ${formatTimestamp(task.started_at ?? task.created_at)}`}
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-lg border border-edge bg-canvas">
              <div
                className="h-full origin-left bg-gradient-to-r from-accent to-accent-soft transition-transform"
                style={{ transform: `scaleX(${progressPercent / 100})` }}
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
          <div key={task.pending_approval.id} data-testid="approval-prompt" className="aether-panel-enter mt-4 space-y-4 rounded-xl bg-warn/8 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium text-warn-text">
                Potrzebna Twoja zgoda
                {task.current_step ? ` · Krok ${task.current_step.step_index + 1} z ${totalSteps}` : ""}
              </span>
              <span className="rounded-full bg-warn/15 px-2.5 py-0.5 text-[11px] font-medium text-warn-text">
                Poziom {task.pending_approval.risk_level}
              </span>
            </div>

            <ConsentRows approval={task.pending_approval} />

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                data-testid="approve-button"
                disabled={decidingApproval}
                onClick={() => onApprove(task.pending_approval!.id)}
                className={PRIMARY_BUTTON}
              >
                {decidingApproval ? "Przetwarzanie..." : "Zatwierdź"}
              </button>
              <button
                type="button"
                data-testid="deny-button"
                disabled={decidingApproval}
                onClick={() => onDeny(task.pending_approval!.id)}
                className={SECONDARY_BUTTON}
              >
                Odrzuć
              </button>
            </div>
          </div>
        ))}

      {hasResultDisplay && (
        <div
          data-testid="task-result-summary"
          className="mt-4 space-y-2 border-t border-edge pt-4 text-xs text-fg/90"
        >
          {resultSummary && <p>{resultSummary}</p>}
          {resultSummary && onSpeak && !canCancel && (
            <button
              type="button"
              data-testid="task-speak-btn"
              aria-label="Przeczytaj wynik na głos"
              title="Przeczytaj na głos"
              onClick={() => onSpeak(resultSummary)}
              className="text-muted transition hover:text-fg"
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
              className="max-h-40 overflow-auto whitespace-pre-wrap rounded-lg border border-edge bg-canvas p-2.5 font-mono text-[11px] text-fg/90"
            >
              {resultPreview}
            </pre>
          )}
          {resultStderr && (
            <div className="space-y-1">
              <p className="text-[11px] font-semibold text-danger-text">
                stderr
              </p>
              <pre
                data-testid="task-result-stderr"
                className="max-h-32 overflow-auto rounded-lg border border-danger/40 bg-canvas p-2.5 font-mono text-[11px] text-danger-text"
              >
                {resultStderr}
              </pre>
            </div>
          )}
          {resultTruncated && (
            <p className="text-[11px] text-warn-text">
              Wyjście skryptu zostało przycięte do limitu bufora sandboxa.
            </p>
          )}
        </div>
      )}

      {task.error && (
        <div
          role="alert"
          data-testid="task-error-banner"
          className="mt-4 rounded-lg bg-danger/10 px-3 py-2.5 text-xs text-danger-text"
        >
          {task.error}
        </div>
      )}

      {task.error_report && (
        <div
          data-testid="task-error-report"
          className="mt-3 space-y-2 rounded-lg border border-edge p-3.5 text-xs text-fg/85"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono text-[11px] font-semibold text-danger-text">
              Raport błędu · Krok {task.error_report.step_index + 1}: {task.error_report.step_title}
            </span>
            <span className="text-[11px] text-muted">
              Stan systemu zmieniony:{" "}
              <strong className="text-fg">
                {task.error_report.system_state_changed ? "Tak" : "Nie"}
              </strong>
            </span>
          </div>

          {task.error_report.tool_name && (
            <p className="text-[11px] text-muted">
              Narzędzie: <code className="text-accent-text">{task.error_report.tool_name}</code>
            </p>
          )}

          {task.error_report.repair_attempts.length > 0 ? (
            <div>
              <p className="font-mono text-[11px] font-medium text-warn-text">
                Wykonane próby samonaprawy ({task.error_report.repair_attempts.length}/1):
              </p>
              <ul className="mt-0.5 list-disc pl-4 text-[11px] text-fg/75">
                {task.error_report.repair_attempts.map((attempt, idx) => (
                  <li key={idx}>{attempt}</li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="text-[11px] text-muted">
              Samonaprawa: nie podjęto (brak bezpiecznej ścieżki lub blokada polityki).
            </p>
          )}

          {task.error_report.reverification_result && (
            <p className="text-[11px] text-fg/75">
              Weryfikacja: {task.error_report.reverification_result}
            </p>
          )}

          {task.error_report.suggested_solutions.length > 0 && (
            <div>
              <p className="text-[11px] font-medium text-fg/70">Proponowane rozwiązania:</p>
              <ul className="mt-0.5 list-disc pl-4 text-[11px] text-fg/70">
                {task.error_report.suggested_solutions.map((sol, idx) => (
                  <li key={idx}>{sol}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-edge pt-3">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          className="text-xs text-muted hover:text-fg"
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
              className={SECONDARY_BUTTON}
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
              className={PRIMARY_BUTTON}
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
              className={DANGER_BUTTON}
            >
              {cancelling ? "Zatrzymywanie..." : "Zatrzymaj"}
            </button>
          )}
        </div>
      </div>

      {expanded && (
        <div className="mt-3 space-y-2.5 border-t border-edge pt-3 text-xs">
          <div className="grid grid-cols-2 gap-2 rounded-lg border border-edge bg-canvas p-3 text-fg/75">
            <div>
              <span className="block text-[11px] text-muted">
                ID zadania
              </span>
              <code className="font-mono text-[11px] text-fg">{task.id}</code>
            </div>
            <div>
              <span className="block text-[11px] text-muted">
                Zakończono
              </span>
              <span className="font-mono text-[11px] tabular-nums text-fg">
                {formatTimestamp(task.completed_at)}
              </span>
            </div>
          </div>

          {task.steps.map((step) => (
            <div
              key={step.id}
              className="space-y-1.5 rounded-lg border border-edge bg-canvas p-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-fg">
                  {step.step_index + 1}. {step.title}
                </span>
                <span className="text-[11px] text-muted">
                  {step.status}
                </span>
              </div>
              <p className="text-muted">
                <strong className="text-fg/80">Zamiar:</strong> {step.intent || step.description}
              </p>
              {step.tool_name && (
                <p className="text-[11px] text-muted">
                  <strong className="text-fg/80">Wykonanie:</strong>{" "}
                  <code className="text-accent-text">{step.tool_name}</code>
                </p>
              )}
              {step.success_condition && (
                <p className="text-[11px] text-muted">
                  <strong className="text-fg/80">Warunek sukcesu:</strong> {step.success_condition}
                </p>
              )}
              {step.verification && (
                <p
                  className={`text-[11px] ${
                    step.verification.verified ? "text-ok-text" : "text-danger-text"
                  }`}
                >
                  <strong>Weryfikacja:</strong> {step.verification.details}
                </p>
              )}
              {step.repair?.attempted && (
                <p className="text-[11px] text-warn-text">
                  <strong>Samonaprawa ({step.repair.attempts_count}/1):</strong>{" "}
                  {step.repair.actions.join("; ")}
                </p>
              )}
              {step.result && (
                <pre className="mt-1 overflow-x-auto rounded-lg border border-edge bg-surface p-2 font-mono text-[11px] text-accent-text">
                  {JSON.stringify(step.result, null, 2)}
                </pre>
              )}
              {step.error && <p className="text-danger-text">{step.error}</p>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
