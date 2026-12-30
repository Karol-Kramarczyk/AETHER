import type { EnvironmentResumeCheck, TaskRecord } from "../types/system";

interface SessionRecoveryCardProps {
  task: TaskRecord;
  environmentCheck: EnvironmentResumeCheck | null;
  busy: boolean;
  onResume: (taskId: string) => void;
  onDismiss: (taskId: string) => void;
}

export function SessionRecoveryCard({
  task,
  environmentCheck,
  busy,
  onResume,
  onDismiss,
}: SessionRecoveryCardProps) {
  return (
    <section
      aria-label="Odzyskiwanie poprzedniej sesji"
      data-testid="session-recovery-prompt"
      className="aether-tile-enter aether-card w-full max-w-xl border border-accent/60 bg-surface p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold text-accent-soft">
            Poprzednia sesja · Wznowienie zadania
          </p>
          <h2 className="mt-1 text-sm font-semibold text-fg">
            Czy chcesz wznowić ostatnie przerwane zadanie „{task.title}”?
          </h2>
          <p className="mt-0.5 text-muted">
            <span className="font-mono tabular-nums">
              Postęp: {task.progress.completed_steps} z {task.progress.total_steps} kroków
            </span>{" "}
            · Polecenie: „{task.command}”
          </p>
        </div>
      </div>

      {environmentCheck && (
        <div className="mt-3 space-y-1 rounded-lg border border-edge bg-canvas p-3 text-[11px] text-fg/75">
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] ">
            <span>
              Gałąź Git:{" "}
              <strong className="text-accent-text">
                {environmentCheck.git_branch ?? "brak repozytorium"}
              </strong>
            </span>
            <span className="tabular-nums">
              Niezatwierdzone pliki:{" "}
              <strong className="text-fg">{environmentCheck.git_dirty_files_count}</strong>
            </span>
            <span>
              Środowisko:{" "}
              <strong
                className={
                  environmentCheck.ready_to_resume ? "text-ok-text" : "text-danger-text"
                }
              >
                {environmentCheck.ready_to_resume ? "Zweryfikowane" : "Wymaga uwagi"}
              </strong>
            </span>
          </div>
          {environmentCheck.warnings.length > 0 && (
            <ul className="list-disc pl-4 text-warn-text">
              {environmentCheck.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          data-testid="recovery-resume-btn"
          disabled={busy || (environmentCheck !== null && !environmentCheck.ready_to_resume)}
          onClick={() => onResume(task.id)}
          className="rounded-lg bg-accent px-3.5 py-1.5 text-[11px] font-semibold text-on-accent transition hover:bg-accent-soft disabled:opacity-50"
        >
          {busy ? "Weryfikacja..." : "Wznów zadanie"}
        </button>
        <button
          type="button"
          data-testid="recovery-dismiss-btn"
          disabled={busy}
          onClick={() => onDismiss(task.id)}
          className="rounded-lg border border-edge bg-canvas px-3.5 py-1.5 text-[11px] font-semibold text-fg/80 transition hover:border-danger/60 hover:text-danger-text disabled:opacity-50"
        >
          Nie wznawiaj
        </button>
      </div>
    </section>
  );
}
