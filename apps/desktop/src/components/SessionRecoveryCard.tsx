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
      className="aether-tile-enter aether-tactical-panel aether-chamfer-sm w-full max-w-xl border border-accent/60 bg-[#13151B] p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.16em] text-accent-soft">
            Poprzednia sesja · Wznowienie zadania
          </p>
          <h2 className="mt-1 text-sm font-semibold text-[#F2F2F5]">
            Czy chcesz wznowić ostatnie przerwane zadanie „{task.title}”?
          </h2>
          <p className="mt-0.5 text-[#F2F2F5]/65">
            <span className="font-mono tabular-nums">
              Postęp: {task.progress.completed_steps} z {task.progress.total_steps} kroków
            </span>{" "}
            · Polecenie: „{task.command}”
          </p>
        </div>
      </div>

      {environmentCheck && (
        <div className="mt-3 space-y-1 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-[11px] text-[#F2F2F5]/75">
          <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] uppercase tracking-[0.08em]">
            <span>
              Gałąź Git:{" "}
              <strong className="text-accent-text">
                {environmentCheck.git_branch ?? "brak repozytorium"}
              </strong>
            </span>
            <span className="tabular-nums">
              Niezatwierdzone pliki:{" "}
              <strong className="text-[#F2F2F5]">{environmentCheck.git_dirty_files_count}</strong>
            </span>
            <span>
              Środowisko:{" "}
              <strong
                className={
                  environmentCheck.ready_to_resume ? "text-[#7FDAB3]" : "text-[#F4A6B0]"
                }
              >
                {environmentCheck.ready_to_resume ? "Zweryfikowane" : "Wymaga uwagi"}
              </strong>
            </span>
          </div>
          {environmentCheck.warnings.length > 0 && (
            <ul className="list-disc pl-4 text-[#F2C97D]">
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
          className="aether-cut-sm bg-accent px-3.5 py-1.5 font-mono text-[11px] font-bold uppercase tracking-[0.12em] text-on-accent transition hover:bg-accent-soft disabled:opacity-50"
        >
          {busy ? "Weryfikacja..." : "Wznów zadanie"}
        </button>
        <button
          type="button"
          data-testid="recovery-dismiss-btn"
          disabled={busy}
          onClick={() => onDismiss(task.id)}
          className="aether-cut-sm border border-white/15 bg-[#0A0B0E] px-3.5 py-1.5 font-mono text-[11px] font-semibold uppercase tracking-[0.12em] text-[#F2F2F5]/80 transition hover:border-[#E05A6D]/60 hover:text-[#F4A6B0] disabled:opacity-50"
        >
          Nie wznawiaj
        </button>
      </div>
    </section>
  );
}
