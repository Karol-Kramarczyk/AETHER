import type { ClipboardActionType } from "../types/system";

export interface ClipboardQuickActionsBarProps {
  preview: string;
  charCount: number;
  busyAction: ClipboardActionType | null;
  errorMessage: string | null;
  onRunAction: (action: ClipboardActionType) => void;
  onDismiss: () => void;
}

const QUICK_ACTIONS: ReadonlyArray<{ id: ClipboardActionType; label: string }> = [
  { id: "fix", label: "Popraw tekst" },
  { id: "translate", label: "Przetłumacz (PL ↔ EN)" },
  { id: "explain", label: "Wyjaśnij błąd kodu" },
  { id: "shorten", label: "Streść" },
];

export function ClipboardQuickActionsBar({
  preview,
  charCount,
  busyAction,
  errorMessage,
  onRunAction,
  onDismiss,
}: ClipboardQuickActionsBarProps) {
  return (
    <div
      data-testid="clipboard-quick-actions-bar"
      className="w-full max-w-xl rounded-xl border border-accent-soft/45 bg-elevated p-3 text-xs text-fg"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="text-[11px] font-semibold text-accent-text">
            Schowek ({charCount} zn.)
          </p>
          <p className="mt-0.5 truncate text-[11px] text-muted">
            {preview}
          </p>
        </div>
        <button
          type="button"
          data-testid="clipboard-quick-actions-dismiss"
          onClick={onDismiss}
          aria-label="Ukryj pasek schowka"
          className="rounded px-1.5 py-0.5 text-sm text-muted hover:text-fg"
        >
          ×
        </button>
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
        {QUICK_ACTIONS.map((item) => (
          <button
            key={item.id}
            type="button"
            data-testid={`clipboard-action-${item.id}`}
            disabled={busyAction !== null}
            onClick={() => onRunAction(item.id)}
            className="rounded-lg border border-accent/55 bg-accent/20 px-2.5 py-1 text-[11px] font-semibold text-accent-pale transition hover:bg-accent/35 disabled:opacity-45"
          >
            {busyAction === item.id ? "Przygotowuję…" : item.label}
          </button>
        ))}
        <span className="ml-auto text-[10px] text-muted">
          Przed wysłaniem do Gemini zapytam o zgodę. Sekrety są maskowane.
        </span>
      </div>

      {errorMessage && (
        <p
          data-testid="clipboard-quick-action-error"
          role="alert"
          className="mt-2 rounded border border-danger/45 bg-danger/12 px-2.5 py-1.5 text-[11px] text-danger-text"
        >
          {errorMessage}
        </p>
      )}

    </div>
  );
}
