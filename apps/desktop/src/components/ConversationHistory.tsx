import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import type { ConversationListResponse, ConversationResponse } from "../types/system";
import { FIELD, SECONDARY_BUTTON } from "./settings/ui";

const SEARCH_DELAY_MS = 250;
const ACTION =
  "rounded-md px-2 py-1 text-[11px] text-[#F2F2F5]/65 transition hover:bg-white/8 hover:text-white disabled:opacity-40";

interface ConversationHistoryProps {
  transport: AetherTransport;
  /** A reply is still streaming, so the current conversation must not change. */
  busy: boolean;
  onOpened: (conversation: ConversationResponse) => void;
  onCurrentDeleted: () => void;
  onClose: () => void;
}

export function ConversationHistory({
  transport,
  busy,
  onOpened,
  onCurrentDeleted,
  onClose,
}: ConversationHistoryProps) {
  const [query, setQuery] = useState("");
  const [data, setData] = useState<ConversationListResponse | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (text: string, isStale: () => boolean = () => false) => {
      try {
        const next = await transport.listConversations!(text.trim());
        if (!isStale()) {
          setData(next);
          setError(null);
        }
      } catch (err) {
        if (!isStale()) {
          setError(errorText(err, "Nie udało się odczytać historii rozmów."));
        }
      }
    },
    [transport]
  );

  useEffect(() => {
    let stale = false;
    const timer = window.setTimeout(() => void load(query, () => stale), query ? SEARCH_DELAY_MS : 0);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [load, query]);

  const run = async (action: () => Promise<void>, fallback: string) => {
    setError(null);
    setMessage(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    }
  };

  return (
    <section
      aria-label="Historia rozmów"
      data-testid="conversation-history"
      className="w-full max-w-xl space-y-3 rounded-xl border border-white/10 bg-[#111217] p-4 text-xs text-[#F2F2F5]"
    >
      <div className="flex items-center gap-2">
        <input
          type="search"
          autoFocus
          aria-label="Szukaj w rozmowach"
          placeholder="Szukaj w rozmowach…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className={`${FIELD} min-w-0 flex-1`}
        />
        <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
          Zamknij
        </button>
      </div>
      {data?.conversations.length === 0 && (
        <p className="text-[#F2F2F5]/60">
          {query.trim() ? "Nic nie znaleziono." : "Nie masz jeszcze zapisanych rozmów."}
        </p>
      )}
      <ul className="max-h-80 divide-y divide-white/6 overflow-y-auto">
        {data?.conversations.map((item) => {
          const current = item.id === data.current_id;
          return (
            <li key={item.id} className="flex items-center gap-2 py-2">
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void run(
                    async () => onOpened(await transport.openConversation!(item.id)),
                    "Nie udało się otworzyć rozmowy."
                  )
                }
                className="min-w-0 flex-1 text-left transition hover:text-white disabled:opacity-60"
              >
                <span className="block truncate font-medium">{item.title}</span>
                <span className="text-[11px] text-[#F2F2F5]/50 tabular-nums">
                  {new Date(item.updated_at).toLocaleString("pl-PL", {
                    dateStyle: "short",
                    timeStyle: "short",
                  })}{" "}
                  · {item.message_count} wiad.{current && " · bieżąca"}
                </span>
              </button>
              <button
                type="button"
                aria-label={`Eksportuj jako .md: ${item.title}`}
                onClick={() =>
                  void run(async () => {
                    const saved = await transport.exportConversation!(item.id);
                    setMessage(`Zapisano: ${saved.path}`);
                  }, "Nie udało się zapisać pliku.")
                }
                className={ACTION}
              >
                Eksportuj jako .md
              </button>
              <button
                type="button"
                disabled={busy && current}
                aria-label={
                  confirmDelete === item.id ? `Potwierdź usunięcie: ${item.title}` : `Usuń: ${item.title}`
                }
                onBlur={() => setConfirmDelete(null)}
                onClick={() => {
                  if (confirmDelete !== item.id) {
                    setConfirmDelete(item.id);
                    return;
                  }
                  setConfirmDelete(null);
                  void run(async () => {
                    await transport.deleteConversation!(item.id);
                    if (current) {
                      onCurrentDeleted();
                    }
                    await load(query);
                  }, "Nie udało się usunąć rozmowy.");
                }}
                className={`${ACTION} ${confirmDelete === item.id ? "bg-[#E05A6D]/20 text-[#F4A6B0]" : ""}`}
              >
                {confirmDelete === item.id ? "Na pewno?" : "Usuń"}
              </button>
            </li>
          );
        })}
      </ul>
      {message && <p className="break-all text-[#7FDAB3]">{message}</p>}
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
    </section>
  );
}
