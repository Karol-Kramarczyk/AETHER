import type { PlaybookListResponse } from "../types/system";
import { formatTimestamp } from "./TaskTile";

interface PlaybookSettingsCardProps {
  playbooksData: PlaybookListResponse | null;
  loading?: boolean;
  busy?: boolean;
  deletingId?: string | null;
  errorMessage?: string | null;
  onRefresh?: () => Promise<void> | void;
  onDelete: (playbookId: string) => Promise<void> | void;
}

export function PlaybookSettingsCard({
  playbooksData,
  loading = false,
  busy = false,
  deletingId = null,
  errorMessage = null,
  onRefresh,
  onDelete,
}: PlaybookSettingsCardProps) {
  const playbooks = playbooksData?.playbooks ?? [];
  const totalCount = playbooksData?.total ?? playbooks.length;
  const isInitialLoading = loading && playbooksData === null;

  return (
    <div
      data-testid="playbooks-settings-card"
      className="aether-tactical-panel aether-chamfer space-y-3 border border-white/15 bg-[#13151B] p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em] tabular-nums text-[#9275E8]">
            Playbooks · Pamięć Proceduralna ({totalCount})
          </h2>
          <p className="mt-1 text-[#F2F2F5]/70">
            Zapisane sekwencje kroków i wnioski z błędów wykorzystywane jako wskazówki dla planera
            (każde narzędzie nadal podlega kontroli uprawnień R0–R4, bez sekretów).
          </p>
        </div>

        {onRefresh && (
          <button
            type="button"
            data-testid="playbooks-refresh-btn"
            disabled={loading || busy}
            onClick={() => void onRefresh()}
            className="aether-cut-sm shrink-0 border border-[#7B3FE4]/60 bg-[#7B3FE4]/20 px-3 py-1.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#D4C7FC] transition hover:bg-[#7B3FE4]/35 disabled:opacity-50"
          >
            {loading ? "Ładowanie..." : "Odśwież playbooki"}
          </button>
        )}
      </div>

      {errorMessage && (
        <p
          role="alert"
          data-testid="playbooks-error-banner"
          className="rounded-[3px] border border-[#E05A6D]/45 bg-[#E05A6D]/12 px-3 py-2 text-[11px] text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {isInitialLoading ? (
        <div
          data-testid="playbooks-loading-state"
          className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-center text-[#F2F2F5]/55"
        >
          Ładowanie zapisanych playbooków...
        </div>
      ) : playbooks.length === 0 ? (
        <div
          data-testid="playbooks-empty-state"
          className="rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3 text-center text-[#F2F2F5]/50"
        >
          Brak zapisanych playbooków. AETHER zapisuje sprawdzone procedury wieloetapowe oraz
          wskazówki po Twoich poprawkach.
        </div>
      ) : (
        <ul className="space-y-2.5" data-testid="playbooks-list">
          {playbooks.map((playbook) => {
            const hasAvoidErrors = playbook.avoid_errors.trim().length > 0;
            const isDeleting = deletingId === playbook.id;

            return (
              <li
                key={playbook.id}
                data-testid={`playbook-item-${playbook.id}`}
                className="space-y-2 rounded-[3px] border border-white/10 bg-[#0A0B0E] p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        data-testid={`playbook-trigger-${playbook.id}`}
                        className="font-medium text-[#F2F2F5]"
                      >
                        {playbook.trigger_pattern}
                      </span>
                      <span
                        data-testid={`playbook-success-count-${playbook.id}`}
                        className="rounded-[2px] border border-[#5AC89A]/40 bg-[#5AC89A]/15 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] tabular-nums text-[#7FDAB3]"
                      >
                        Sukcesy: {playbook.success_count}
                      </span>
                      {hasAvoidErrors && (
                        <span
                          data-testid={`playbook-avoid-badge-${playbook.id}`}
                          className="rounded-[2px] border border-[#E5A93C]/45 bg-[#E5A93C]/15 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-[#F2C97D]"
                        >
                          Unikaj błędów
                        </span>
                      )}
                    </div>
                  </div>

                  <button
                    type="button"
                    data-testid={`playbook-delete-btn-${playbook.id}`}
                    disabled={busy || isDeleting}
                    onClick={() => void onDelete(playbook.id)}
                    className="aether-cut-sm shrink-0 border border-[#E05A6D]/50 bg-[#E05A6D]/12 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#F4A6B0] transition hover:bg-[#E05A6D]/25 disabled:opacity-45"
                  >
                    {isDeleting ? "Usuwanie..." : "Usuń"}
                  </button>
                </div>

                {playbook.steps.length > 0 && (
                  <ol
                    data-testid={`playbook-steps-${playbook.id}`}
                    className="list-decimal space-y-1 pl-5 text-[#F2F2F5]/80"
                  >
                    {playbook.steps.map((step, index) => (
                      <li key={`${playbook.id}-step-${index}`} className="leading-relaxed">
                        {step}
                      </li>
                    ))}
                  </ol>
                )}

                {hasAvoidErrors && (
                  <div
                    data-testid={`playbook-avoid-errors-${playbook.id}`}
                    className="rounded-[3px] border border-[#E5A93C]/35 border-l-2 border-l-[#E5A93C] bg-[#E5A93C]/10 px-2.5 py-1.5 text-[11px] text-[#F2C97D]"
                  >
                    <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.1em]">
                      Unikaj błędów:{" "}
                    </span>
                    {playbook.avoid_errors}
                  </div>
                )}

                <p
                  data-testid={`playbook-meta-${playbook.id}`}
                  className="font-mono text-[10px] uppercase tracking-[0.08em] tabular-nums text-[#F2F2F5]/45"
                >
                  Zaktualizowano: {formatTimestamp(playbook.updated_at)} · ID:{" "}
                  <code>{playbook.id}</code>
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
