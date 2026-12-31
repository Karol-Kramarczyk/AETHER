import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import { offerUndo } from "../services/undo";
import type { ConversationListResponse, ConversationResponse, ConversationSummary } from "../types/system";
import { PinIcon } from "./icons";
import { FIELD } from "./settings/ui";

const SEARCH_DELAY_MS = 250;
const ACTION =
  "rounded-md px-2 py-1 text-[11px] text-muted transition lit-tint/8 hover:text-fg disabled:opacity-40";

/** Pinned first, then by the day of the latest message. */
export function groupConversations(items: ConversationSummary[], now = new Date()): Array<[string, ConversationSummary[]]> {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1).getTime();
  const groups: Record<string, ConversationSummary[]> = { Przypięte: [], Dzisiaj: [], Wczoraj: [], Starsze: [] };
  for (const item of items) {
    const at = new Date(item.updated_at).getTime();
    groups[item.pinned ? "Przypięte" : at >= today ? "Dzisiaj" : at >= yesterday ? "Wczoraj" : "Starsze"].push(item);
  }
  return Object.entries(groups).filter(([, list]) => list.length > 0);
}

interface ConversationHistoryProps {
  transport: AetherTransport;
  /** A reply is still streaming, so the current conversation must not change. */
  busy: boolean;
  onOpened: (conversation: ConversationResponse) => void;
  onCurrentDeleted: () => void;
  /** The deleted current conversation came back. */
  onCurrentRestored: (conversation: ConversationResponse) => void;
}

export function ConversationHistory({
  transport,
  busy,
  onOpened,
  onCurrentDeleted,
  onCurrentRestored,
}: ConversationHistoryProps) {
  const [query, setQuery] = useState("");
  const [data, setData] = useState<ConversationListResponse | null>(null);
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
      className="space-y-3 text-xs text-fg"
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
      </div>
      {data?.conversations.length === 0 && (
        <p className="text-muted">
          {query.trim() ? "Nic nie znaleziono." : "Nie masz jeszcze zapisanych rozmów."}
        </p>
      )}
      {groupConversations(data?.conversations ?? []).map(([group, items]) => (
      <section key={group} aria-label={group}>
      <h2 className="pt-2 pb-1 text-[11px] font-medium text-muted">{group}</h2>
      <ul className="divide-y divide-edge">
        {items.map((item) => {
          const current = item.id === data?.current_id;
          return (
            <li key={item.id} className="flex items-center gap-2 py-2.5">
              {transport.pinConversation && (
                <button
                  type="button"
                  aria-label={`${item.pinned ? "Odepnij" : "Przypnij"}: ${item.title}`}
                  aria-pressed={Boolean(item.pinned)}
                  data-tip={item.pinned ? "Odepnij" : "Przypnij"}
                  onClick={() =>
                    void run(async () => {
                      await transport.pinConversation!(item.id, !item.pinned);
                      await load(query);
                    }, "Nie udało się przypiąć rozmowy.")
                  }
                  className={`aether-tip rounded-full p-1.5 lit-tint/8 hover:text-fg ${item.pinned ? "text-accent-text" : "text-muted"}`}
                >
                  <PinIcon filled={Boolean(item.pinned)} />
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void run(
                    async () => onOpened(await transport.openConversation!(item.id)),
                    "Nie udało się otworzyć rozmowy."
                  )
                }
                className="min-w-0 flex-1 text-left transition [--press:0.985] hover:text-fg disabled:opacity-60"
              >
                <span className="block truncate font-medium" data-no-i18n>{item.title}</span>
                <span className="text-[11px] text-muted tabular-nums">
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
                aria-label={`Usuń: ${item.title}`}
                onClick={() =>
                  void run(async () => {
                    await transport.deleteConversation!(item.id);
                    if (current) {
                      onCurrentDeleted();
                    }
                    if (transport.restoreConversation) {
                      offerUndo(`Usunięto rozmowę: ${item.title}`, async () => {
                        await transport.restoreConversation!(item.id);
                        if (current) {
                          onCurrentRestored(await transport.openConversation!(item.id));
                        }
                        await load(query);
                      });
                    }
                    await load(query);
                  }, "Nie udało się usunąć rozmowy.")
                }
                className={ACTION}
              >
                Usuń
              </button>
            </li>
          );
        })}
      </ul>
      </section>
      ))}
      {message && <p className="break-all text-ok-text">{message}</p>}
      {error && (
        <p role="alert" className="text-danger-text">
          {error}
        </p>
      )}
    </section>
  );
}
