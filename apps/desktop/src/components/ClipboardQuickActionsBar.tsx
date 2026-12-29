import type { ClipboardActionType } from "../types/system";

export interface ClipboardQuickActionsBarProps {
  preview: string;
  charCount: number;
  busyAction: ClipboardActionType | null;
  resultText: string | null;
  errorMessage: string | null;
  onRunAction: (action: ClipboardActionType) => void;
  onDismiss: () => void;
}

const QUICK_ACTIONS: ReadonlyArray<{ id: ClipboardActionType; label: string }> = [
  { id: "fix", label: "Popraw" },
  { id: "shorten", label: "Skróć" },
  { id: "translate", label: "Przetłumacz" },
  { id: "explain", label: "Wyjaśnij" },
];

export function ClipboardQuickActionsBar({
  preview,
  charCount,
  busyAction,
  resultText,
  errorMessage,
  onRunAction,
  onDismiss,
}: ClipboardQuickActionsBarProps) {
  return (
    <div
      data-testid="clipboard-quick-actions-bar"
      className="w-full max-w-xl rounded-xl border border-[#9275E8]/45 bg-[#191A20]/95 p-3 text-xs text-[#F2F2F5] shadow-[0_14px_36px_rgba(0,0,0,0.65)] backdrop-blur-xl"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-[#C5B4FA]">
            Clipboard Quick Actions ({charCount} zn.)
          </p>
          <p className="mt-0.5 truncate text-[11px] text-[#F2F2F5]/65">
            {preview}
          </p>
        </div>
        <button
          type="button"
          data-testid="clipboard-quick-actions-dismiss"
          onClick={onDismiss}
          aria-label="Ukryj pasek schowka"
          className="rounded px-1.5 py-0.5 text-sm text-[#F2F2F5]/55 hover:text-[#F2F2F5]"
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
            className="aether-cut-sm border border-[#7B3FE4]/55 bg-[#7B3FE4]/20 px-2.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-[#E1D8FE] transition hover:bg-[#7B3FE4]/35 disabled:opacity-45"
          >
            {busyAction === item.id ? "Przetwarzanie..." : item.label}
          </button>
        ))}
        <span className="ml-auto text-[10px] text-[#F2F2F5]/45">
          Wysyłka dopiero po kliknięciu (z maskowaniem sekretów)
        </span>
      </div>

      {errorMessage && (
        <p
          data-testid="clipboard-quick-action-error"
          role="alert"
          className="mt-2 rounded border border-[#E05A6D]/45 bg-[#E05A6D]/12 px-2.5 py-1.5 text-[11px] text-[#F4A6B0]"
        >
          {errorMessage}
        </p>
      )}

      {resultText && (
        <div
          data-testid="clipboard-quick-action-result"
          className="mt-2 max-h-40 overflow-y-auto rounded border border-white/10 bg-[#101114] p-2.5 text-[11px] whitespace-pre-wrap text-[#F2F2F5]/90"
        >
          {resultText}
        </div>
      )}
    </div>
  );
}
