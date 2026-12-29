import { useCallback, useEffect, useState } from "react";
import { DANGER_BUTTON, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

type Grade = "again" | "hard" | "good" | "easy";

interface Overview {
  decks: Array<{ name: string; cards: number; due: number; new: number; mature: number }>;
  due: number;
  cards: number;
  streak_days: number;
  today: number;
  remembered_percent: number | null;
}

interface Card {
  id: number;
  deck: string;
  front: string;
  back: string;
}

interface StudyCard extends Card {
  next_days: Record<Grade, number>;
}

const GRADES: Array<{ id: Grade; label: string }> = [
  { id: "again", label: "Znowu" },
  { id: "hard", label: "Trudne" },
  { id: "good", label: "Dobrze" },
  { id: "easy", label: "Łatwo" },
];

function nextLabel(days: number): string {
  if (days < 1) {
    const minutes = Math.max(1, Math.round(days * 1440));
    return minutes < 60 ? `${minutes} min` : `${Math.round(minutes / 60)} godz`;
  }
  return Math.round(days) === 1 ? "1 dzień" : `${Math.round(days)} dni`;
}

function Study({ props, deck, onEnd }: { props: PluginPanelProps; deck: string; onEnd: () => void }) {
  const { run, busy, error } = usePluginTool(props);
  const [state, setState] = useState<{ card: StudyCard | null; left: number } | null>(null);
  const [turned, setTurned] = useState(false);

  const next = useCallback(async () => {
    const found = await run<{ card: StudyCard | null; left: number }>("study", deck ? { deck } : {});
    if (found) {
      setTurned(false);
      setState(found);
    }
  }, [deck, run]);
  useEffect(() => void next(), [next]);

  const card = state?.card;
  const grade = async (id: Grade) => {
    if (card && !busy && (await run("review", { card_id: card.id, grade: id }))) {
      await next();
    }
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))) {
        return;
      }
      if (!turned && e.key === " ") {
        e.preventDefault();
        setTurned(true);
      } else if (turned && GRADES[Number(e.key) - 1]) {
        void grade(GRADES[Number(e.key) - 1].id);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  return (
    <div data-testid="flashcard-study" className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-[#F2F2F5]/60 tabular-nums">{state ? `Zostało: ${state.left}` : ""}</span>
        <button type="button" onClick={onEnd} className={SECONDARY_BUTTON}>
          Zakończ naukę
        </button>
      </div>
      {error && <Notice>{error}</Notice>}
      {state && !card && <Notice tone="info">Na teraz to wszystko. Wróć, gdy pojawią się kolejne powtórki.</Notice>}
      {card && (
        <>
          <div className="flex min-h-40 flex-col items-center justify-center gap-4 rounded-xl bg-white/5 p-6 text-center">
            <p className="text-base font-medium whitespace-pre-wrap select-text">{card.front}</p>
            {turned && (
              <p data-testid="flashcard-back" className="w-full border-t border-white/10 pt-4 text-base whitespace-pre-wrap select-text">
                {card.back}
              </p>
            )}
          </div>
          {turned ? (
            <div className="grid grid-cols-4 gap-2">
              {GRADES.map((item, index) => (
                <button
                  key={item.id}
                  type="button"
                  disabled={busy}
                  title={`Klawisz ${index + 1}`}
                  onClick={() => void grade(item.id)}
                  className={SECONDARY_BUTTON}
                >
                  {item.label}
                  <span className="block text-[11px] font-normal text-[#F2F2F5]/55">{nextLabel(card.next_days[item.id])}</span>
                </button>
              ))}
            </div>
          ) : (
            <button type="button" onClick={() => setTurned(true)} className={`${PRIMARY_BUTTON} w-full`}>
              Pokaż odpowiedź
            </button>
          )}
        </>
      )}
    </div>
  );
}

const EMPTY = { deck: "", front: "", back: "" };

export function FlashcardsPanel({
  initialTool,
  initialQuery = "",
  ...props
}: PluginPanelProps & { initialTool?: string; initialQuery?: string }) {
  const { run, busy, error } = usePluginTool(props);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [studying, setStudying] = useState<string | null>(initialTool === "study" ? "" : null);
  const [draft, setDraft] = useState<typeof EMPTY & { id?: number }>(EMPTY);
  const [importing, setImporting] = useState<{ text: string; format: string } | null>(null);
  const [query, setQuery] = useState(initialQuery);
  const [cards, setCards] = useState<Card[]>([]);
  const [message, setMessage] = useState<string | null>(null);
  const [removed, setRemoved] = useState<Omit<Card, "id"> | null>(null);

  const load = useCallback(async () => {
    const next = await run<Overview>("overview");
    if (next) {
      setOverview(next);
    }
  }, [run]);
  const search = useCallback(async () => {
    const found = query.trim() ? await run<{ cards: Card[] }>("search", { query }) : { cards: [] };
    if (found) {
      setCards(found.cards);
    }
  }, [query, run]);
  useEffect(() => void (studying === null && load()), [load, studying]);
  useEffect(() => {
    const timer = window.setTimeout(() => void search(), 200);
    return () => window.clearTimeout(timer);
  }, [search]);

  const change = async (tool: string, args: Record<string, unknown>) => {
    setMessage(null);
    setRemoved(null);
    const result = await run<{ summary: string; removed?: Omit<Card, "id"> }>(tool, args);
    if (result) {
      setMessage(result.summary);
      setRemoved(result.removed ?? null);
      await Promise.all([load(), search()]);
    }
    return result !== null;
  };

  if (studying !== null) {
    return <Study props={props} deck={studying} onEnd={() => setStudying(null)} />;
  }
  const decks = overview?.decks ?? [];
  return (
    <div data-testid="flashcards-panel" className="space-y-4">
      {overview && overview.cards > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" disabled={overview.due === 0} onClick={() => setStudying("")} className={PRIMARY_BUTTON}>
              {overview.due > 0 ? `Ucz się (${overview.due})` : "Nic do powtórki"}
            </button>
            <span className="text-[#F2F2F5]/60 tabular-nums">
              Dziś {overview.today} · passa {overview.streak_days} dni
              {overview.remembered_percent !== null && ` · pamiętane ${overview.remembered_percent}%`}
            </span>
          </div>
          <ul className="divide-y divide-white/6">
            {decks.map((deck) => (
              <li key={deck.name} className="flex items-center justify-between gap-3 py-2">
                <span className="min-w-0">
                  <span className="font-medium">{deck.name}</span>
                  <span className="block text-[11px] text-[#F2F2F5]/55 tabular-nums">
                    fiszki {deck.cards} · nowe {deck.new} · utrwalone {deck.mature}
                  </span>
                </span>
                <button
                  type="button"
                  disabled={deck.due === 0}
                  aria-label={`Ucz się: ${deck.name}`}
                  onClick={() => setStudying(deck.name)}
                  className={SECONDARY_BUTTON}
                >
                  {deck.due > 0 ? `Powtórz ${deck.due}` : "Gotowe"}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          const { id, ...rest } = draft;
          void change("save", { ...rest, ...(id ? { card_id: id } : {}) }).then(
            (saved) => saved && setDraft({ ...EMPTY, deck: draft.deck })
          );
        }}
      >
        <div className="grid gap-2 sm:grid-cols-2">
          <textarea
            aria-label="Pytanie"
            required
            rows={2}
            maxLength={2000}
            placeholder="Pytanie"
            value={draft.front}
            onChange={(e) => setDraft({ ...draft, front: e.target.value })}
            className={FIELD}
          />
          <textarea
            aria-label="Odpowiedź"
            required
            rows={2}
            maxLength={2000}
            placeholder="Odpowiedź"
            value={draft.back}
            onChange={(e) => setDraft({ ...draft, back: e.target.value })}
            className={FIELD}
          />
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            aria-label="Talia"
            list="flashcard-decks"
            maxLength={60}
            placeholder="Talia"
            value={draft.deck}
            onChange={(e) => setDraft({ ...draft, deck: e.target.value })}
            className={`${FIELD} min-w-32 flex-1`}
          />
          <datalist id="flashcard-decks">
            {decks.map((deck) => (
              <option key={deck.name} value={deck.name} />
            ))}
          </datalist>
          {draft.id !== undefined && (
            <button type="button" onClick={() => setDraft(EMPTY)} className={SECONDARY_BUTTON}>
              Anuluj
            </button>
          )}
          <button
            type="button"
            aria-expanded={importing !== null}
            onClick={() => setImporting(importing ? null : { text: "", format: "csv" })}
            className={SECONDARY_BUTTON}
          >
            Import
          </button>
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            {draft.id !== undefined ? "Zapisz zmiany" : "Dodaj fiszkę"}
          </button>
        </div>
      </form>
      {importing && (
        <form
          className="space-y-2 rounded-lg bg-white/4 p-3"
          onSubmit={(e) => {
            e.preventDefault();
            void change("import_cards", { ...importing, deck: draft.deck }).then((done) => done && setImporting(null));
          }}
        >
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Format importu"
              value={importing.format}
              onChange={(e) => setImporting({ ...importing, format: e.target.value })}
              className={FIELD}
            >
              <option value="csv">CSV: pytanie;odpowiedź</option>
              <option value="markdown">Markdown: pytanie :: odpowiedź</option>
            </select>
            <input
              type="file"
              aria-label="Plik z fiszkami"
              accept=".csv,.md,.txt"
              onChange={(e) => {
                const file = e.target.files?.[0];
                void file?.text().then((text) =>
                  setImporting({ text, format: file.name.toLowerCase().endsWith(".md") ? "markdown" : "csv" })
                );
              }}
              className="min-w-0 flex-1"
            />
          </div>
          <textarea
            aria-label="Treść importu"
            required
            rows={5}
            value={importing.text}
            onChange={(e) => setImporting({ ...importing, text: e.target.value })}
            className={`${FIELD} w-full font-mono`}
          />
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            Importuj do talii
          </button>
        </form>
      )}
      {error && <Notice>{error}</Notice>}
      {message && !error && (
        <div className="flex items-center gap-2">
          <Notice tone="info">{message}</Notice>
          {removed && (
            <button type="button" onClick={() => void change("save", { ...removed })} className={SECONDARY_BUTTON}>
              Cofnij
            </button>
          )}
        </div>
      )}
      <input
        type="search"
        aria-label="Szukaj fiszek"
        placeholder="Szukaj fiszek…"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        className={`${FIELD} w-full`}
      />
      <ul className="space-y-1.5">
        {cards.map((card) => (
          <li key={card.id} data-testid="flashcard-row" className="flex items-center gap-2 rounded-lg bg-white/4 px-3 py-2">
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{card.front}</span>
              <span className="block truncate text-[#F2F2F5]/60">
                {card.back} · {card.deck}
              </span>
            </span>
            <button type="button" onClick={() => setDraft(card)} className={SECONDARY_BUTTON}>
              Edytuj
            </button>
            <button
              type="button"
              disabled={busy}
              aria-label={`Usuń fiszkę: ${card.front}`}
              onClick={() => void change("remove", { card_id: card.id })}
              className={DANGER_BUTTON}
            >
              Usuń
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
