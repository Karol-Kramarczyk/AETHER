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
      className="aether-card space-y-3 border border-edge bg-surface p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[11px] font-semibold tabular-nums text-accent-soft">
            Playbooks · Pamięć Proceduralna ({totalCount})
          </h2>
          <p className="mt-1 text-fg/70">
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
            className="rounded-lg shrink-0 border border-accent/60 bg-accent/20 px-3 py-1.5 text-[11px] font-semibold text-accent-pale transition hover:bg-accent/35 disabled:opacity-50"
          >
            {loading ? "Ładowanie..." : "Odśwież playbooki"}
          </button>
        )}
      </div>

      {errorMessage && (
        <p
          role="alert"
          data-testid="playbooks-error-banner"
          className="rounded-lg border border-danger/45 bg-danger/12 px-3 py-2 text-[11px] text-danger-text"
        >
          {errorMessage}
        </p>
      )}

      {isInitialLoading ? (
        <div
          data-testid="playbooks-loading-state"
          className="rounded-lg border border-edge bg-canvas p-3 text-center text-muted"
        >
          Ładowanie zapisanych playbooków...
        </div>
      ) : playbooks.length === 0 ? (
        <div
          data-testid="playbooks-empty-state"
          className="rounded-lg border border-edge bg-canvas p-3 text-center text-muted"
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
                className="space-y-2 rounded-lg border border-edge bg-canvas p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span
                        data-testid={`playbook-trigger-${playbook.id}`}
                        className="font-medium text-fg"
                      >
                        {playbook.trigger_pattern}
                      </span>
                      <span
                        data-testid={`playbook-success-count-${playbook.id}`}
                        className="rounded-lg border border-ok/40 bg-ok/15 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-ok-text"
                      >
                        Sukcesy: {playbook.success_count}
                      </span>
                      {hasAvoidErrors && (
                        <span
                          data-testid={`playbook-avoid-badge-${playbook.id}`}
                          className="rounded-lg border border-warn/45 bg-warn/15 px-2 py-0.5 text-[11px] font-semibold text-warn-text"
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
                    className="rounded-lg shrink-0 border border-danger/50 bg-danger/12 px-2.5 py-1 text-[11px] font-semibold text-danger-text transition hover:bg-danger/25 disabled:opacity-45"
                  >
                    {isDeleting ? "Usuwanie..." : "Usuń"}
                  </button>
                </div>

                {playbook.steps.length > 0 && (
                  <ol
                    data-testid={`playbook-steps-${playbook.id}`}
                    className="list-decimal space-y-1 pl-5 text-fg/80"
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
                    className="rounded-lg border border-warn/35 bg-warn/10 px-2.5 py-1.5 text-[11px] text-warn-text"
                  >
                    <span className="text-[11px] font-semibold ">
                      Unikaj błędów:{" "}
                    </span>
                    {playbook.avoid_errors}
                  </div>
                )}

                <p
                  data-testid={`playbook-meta-${playbook.id}`}
                  className="text-[11px] tabular-nums text-muted"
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
