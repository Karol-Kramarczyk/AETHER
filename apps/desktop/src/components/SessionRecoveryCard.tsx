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
      className="aether-tile-enter w-full max-w-xl rounded-2xl border border-[#9275E8]/40 bg-[#191A20] p-4 text-xs shadow-lg"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[#C5B4FA]">
            Poprzednia sesja · Wznowienie zadania
          </p>
          <h2 className="mt-1 text-sm font-semibold text-[#F2F2F5]">
            Czy chcesz wznowić ostatnie przerwane zadanie „{task.title}”?
          </h2>
          <p className="mt-0.5 text-[#F2F2F5]/65">
            Postęp: {task.progress.completed_steps} z {task.progress.total_steps} kroków · Polecenie: „
            {task.command}”
          </p>
        </div>
      </div>

      {environmentCheck && (
        <div className="mt-3 space-y-1 rounded-xl bg-[#101114] p-3 text-[11px] text-[#F2F2F5]/75">
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            <span>
              Gałąź Git:{" "}
              <strong className="text-[#F2F2F5]">
                {environmentCheck.git_branch ?? "brak repozytorium"}
              </strong>
            </span>
            <span>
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
          className="rounded-lg bg-[#9275E8] px-3.5 py-1.5 text-xs font-semibold text-[#101114] transition hover:bg-[#A68EF0] disabled:opacity-50"
        >
          {busy ? "Weryfikacja..." : "Wznów zadanie"}
        </button>
        <button
          type="button"
          data-testid="recovery-dismiss-btn"
          disabled={busy}
          onClick={() => onDismiss(task.id)}
          className="rounded-lg border border-white/10 bg-[#101114] px-3.5 py-1.5 text-xs font-medium text-[#F2F2F5]/80 transition hover:border-[#E05A6D]/50 hover:text-[#F4A6B0] disabled:opacity-50"
        >
          Nie wznawiaj
        </button>
      </div>
    </section>
  );
}
