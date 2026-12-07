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
      className="space-y-3 rounded-2xl border border-white/10 bg-[#191A20] p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[#F2F2F5]/50">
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
            className="shrink-0 rounded-lg border border-[#9275E8]/45 bg-[#9275E8]/15 px-3 py-1.5 text-xs font-medium text-[#F2F2F5] transition hover:bg-[#9275E8]/25 disabled:opacity-50"
          >
            {loading ? "Ładowanie..." : "Odśwież playbooki"}
          </button>
        )}
      </div>

      {errorMessage && (
        <p
          role="alert"
          data-testid="playbooks-error-banner"
          className="rounded-xl border border-[#E05A6D]/35 bg-[#E05A6D]/10 px-3 py-2 text-[11px] text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {isInitialLoading ? (
        <div
          data-testid="playbooks-loading-state"
          className="rounded-xl bg-[#101114] p-3 text-center text-[#F2F2F5]/55"
        >
          Ładowanie zapisanych playbooków...
        </div>
      ) : playbooks.length === 0 ? (
        <div
          data-testid="playbooks-empty-state"
          className="rounded-xl bg-[#101114] p-3 text-center text-[#F2F2F5]/50"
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
                className="space-y-2 rounded-xl border border-white/10 bg-[#101114] p-3"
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
                        className="rounded-full bg-[#5AC89A]/20 px-2 py-0.5 text-[10px] font-medium text-[#7FDAB3]"
                      >
                        Sukcesy: {playbook.success_count}
                      </span>
                      {hasAvoidErrors && (
                        <span
                          data-testid={`playbook-avoid-badge-${playbook.id}`}
                          className="rounded-full bg-[#E5A93C]/20 px-2 py-0.5 text-[10px] font-medium text-[#F2C97D]"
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
                    className="shrink-0 rounded-lg border border-[#E05A6D]/40 bg-[#E05A6D]/10 px-2.5 py-1 text-[11px] font-medium text-[#F4A6B0] transition hover:bg-[#E05A6D]/20 disabled:opacity-45"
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
                    className="rounded-lg border border-[#E5A93C]/30 bg-[#E5A93C]/10 px-2.5 py-1.5 text-[11px] text-[#F2C97D]"
                  >
                    <span className="font-semibold">Unikaj błędów: </span>
                    {playbook.avoid_errors}
                  </div>
                )}

                <p
                  data-testid={`playbook-meta-${playbook.id}`}
                  className="text-[10px] text-[#F2F2F5]/45"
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
