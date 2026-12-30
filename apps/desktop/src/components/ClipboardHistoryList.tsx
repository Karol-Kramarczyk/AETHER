import { useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { ClipboardActionType, ClipboardHistoryResponse, TaskRecord } from "../types/system";

const AI_ACTIONS: Array<[ClipboardActionType, string]> = [
  ["fix", "Popraw"],
  ["shorten", "Skróć"],
  ["translate", "Przetłumacz"],
  ["explain", "Wyjaśnij"],
];
const SMALL_BUTTON = "rounded-md bg-tint/8 px-2 py-1 text-[11px] hover:bg-tint/16 disabled:opacity-40";

/** Recently copied texts. A click copies one back; AI actions ask for R2 consent as usual. */
export function ClipboardHistoryList({
  transport,
  onTask,
  onCopied,
  onOpenSettings,
}: {
  transport: AetherTransport;
  onTask: (task: TaskRecord) => void;
  onCopied?: () => void;
  onOpenSettings?: () => void;
}) {
  const [history, setHistory] = useState<ClipboardHistoryResponse | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const attempt = async (action: () => Promise<void>, fallback: string) => {
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    }
  };

  useEffect(() => {
    let cancelled = false;
    transport.getClipboardHistory!().then(
      (next) => !cancelled && setHistory(next),
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać historii schowka."))
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);

  return (
    <div data-testid="clipboard-history" className="space-y-2 text-xs">
      {history && !history.enabled && (
        <p className="leading-relaxed text-muted">
          Historia schowka jest wyłączona. Włączysz ją w Ustawienia → Ogólne i Orb.{" "}
          {onOpenSettings && (
            <button type="button" onClick={onOpenSettings} className="text-accent-text hover:underline">
              Otwórz ustawienia
            </button>
          )}
        </p>
      )}
      {history?.enabled && history.entries.length === 0 && (
        <p className="text-muted">Historia jest pusta. Hasła i klucze nigdy do niej nie trafiają.</p>
      )}
      <ul className="space-y-1.5">
        {history?.entries.map((entry) => (
          <li key={entry.id} className="rounded-lg bg-tint/4 p-2">
            <button
              type="button"
              title="Kopiuj z powrotem do schowka"
              onClick={() =>
                void attempt(async () => {
                  await transport.copyFromClipboardHistory!(entry.id);
                  setCopiedId(entry.id);
                  onCopied?.();
                }, "Nie udało się skopiować tekstu.")
              }
              className="block w-full text-left hover:text-fg"
            >
              <span className="line-clamp-2 break-all">{entry.preview}</span>
              <span className="text-[11px] text-muted tabular-nums">
                {copiedId === entry.id
                  ? "Skopiowano"
                  : `${entry.chars} zn.${entry.source ? ` · ${entry.source}` : ""} · ${new Date(
                      entry.at * 1000
                    ).toLocaleTimeString("pl-PL", { timeStyle: "short" })}`}
              </span>
            </button>
            {transport.startClipboardAction && (
              <div className="mt-1.5 flex flex-wrap gap-1">
                {AI_ACTIONS.map(([action, label]) => (
                  <button
                    key={action}
                    type="button"
                    title="Gemini, po zgodzie R2"
                    onClick={() =>
                      void attempt(
                        async () => onTask(await transport.startClipboardAction!(action, undefined, entry.id)),
                        "Nie udało się uruchomić akcji."
                      )
                    }
                    className={SMALL_BUTTON}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
      {history?.enabled && history.entries.length > 0 && (
        <button
          type="button"
          onClick={() =>
            void attempt(
              async () => setHistory(await transport.clearClipboardHistory!()),
              "Nie udało się wyczyścić historii."
            )
          }
          className={SMALL_BUTTON}
        >
          Wyczyść historię
        </button>
      )}
      {error && (
        <p role="alert" className="text-danger-text">
          {error}
        </p>
      )}
    </div>
  );
}
