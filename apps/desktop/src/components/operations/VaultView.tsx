import { useCallback, useEffect, useRef, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { TaskRecord, VaultKind, VaultNote } from "../../types/system";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";

const SEARCH_DELAY_MS = 200;
const COPIED_MS = 1500;
const KINDS: Record<VaultKind, string> = { note: "Notatka", checklist: "Lista", snippet: "Kod" };
const FOLDERS = ["Dokumenty", "Pulpit", "Pobrane"];

/** Local notes, checklists and snippets with full-text search. */
export function VaultView({
  transport,
  initialQuery = "",
  onTask,
}: {
  transport: AetherTransport;
  initialQuery?: string;
  onTask: (task: TaskRecord) => void;
}) {
  const [query, setQuery] = useState(initialQuery);
  const [notes, setNotes] = useState<VaultNote[] | null>(null);
  const [draft, setDraft] = useState<{ id?: number; content: string; title: string; tags: string } | null>(null);
  const [folder, setFolder] = useState(FOLDERS[0]);
  const [copied, setCopied] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const asked = useRef(0);

  const load = useCallback(async () => {
    const turn = ++asked.current;
    try {
      const next = await transport.getVault!(query.trim());
      // A slow answer to an earlier query must not replace the newer one.
      if (turn === asked.current) {
        setNotes(next);
      }
    } catch (err) {
      setError(errorText(err, "Nie udało się wczytać skarbca."));
    }
  }, [query, transport]);
  useEffect(() => {
    const timer = window.setTimeout(() => void load(), SEARCH_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [load]);
  useEffect(() => setQuery(initialQuery), [initialQuery]);

  const act = async (run: () => ReturnType<NonNullable<AetherTransport["saveVaultNote"]>>) => {
    setError(null);
    setNotice(null);
    try {
      const { result, task } = await run();
      if (task) {
        onTask(task);
        return false;
      }
      setNotice(typeof result?.summary === "string" ? result.summary : "Gotowe.");
      await load();
      return true;
    } catch (err) {
      setError(errorText(err, "Nie udało się wykonać tej akcji."));
      return false;
    }
  };

  const copy = async (note: VaultNote) => {
    try {
      await navigator.clipboard.writeText(note.content);
      setCopied(note.id);
      window.setTimeout(() => setCopied((prev) => (prev === note.id ? null : prev)), COPIED_MS);
    } catch {
      setError("Nie udało się skopiować notatki.");
    }
  };

  return (
    <div data-testid="vault-view" className="aether-panel-enter min-h-0 w-full flex-1 overflow-y-auto px-5 py-6 text-xs">
      <div className="mx-auto w-full max-w-4xl space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            aria-label="Szukaj w skarbcu"
            placeholder="Szukaj w tytułach, treści i tagach"
            value={query}
            maxLength={200}
            onChange={(e) => setQuery(e.target.value)}
            className={`${FIELD} min-w-48 flex-1`}
          />
          <button type="button" onClick={() => setDraft({ content: "", title: "", tags: "" })} className={PRIMARY_BUTTON}>
            Nowa notatka
          </button>
        </div>

        {draft && (
          <form
            aria-label="Notatka"
            className="aether-card aether-panel-enter space-y-2 bg-surface p-4"
            onSubmit={(e) => {
              e.preventDefault();
              void act(() =>
                transport.saveVaultNote!({ content: draft.content, title: draft.title, tags: draft.tags, ...(draft.id ? { note_id: draft.id } : {}) })
              ).then((saved) => saved && setDraft(null));
            }}
          >
            <textarea
              aria-label="Treść notatki"
              required
              autoFocus
              value={draft.content}
              onChange={(e) => setDraft({ ...draft, content: e.target.value })}
              placeholder="Tekst, lista „- [ ] zadanie” albo fragment kodu"
              className={`${FIELD} min-h-32 w-full resize-y font-mono`}
            />
            <div className="flex flex-wrap gap-2">
              <input aria-label="Tytuł" placeholder="Tytuł (domyślnie pierwszy wiersz)" maxLength={120} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} className={`${FIELD} flex-1`} />
              <input aria-label="Tagi" placeholder="Tagi oddzielone spacją" maxLength={200} value={draft.tags} onChange={(e) => setDraft({ ...draft, tags: e.target.value })} className={`${FIELD} flex-1`} />
              <button type="button" onClick={() => setDraft(null)} className={SECONDARY_BUTTON}>
                Anuluj
              </button>
              <button type="submit" disabled={!draft.content.trim()} className={PRIMARY_BUTTON}>
                Zapisz
              </button>
            </div>
            <p className="text-muted">Klucze i tokeny są przed zapisem zastępowane znacznikiem.</p>
          </form>
        )}

        {notice && (
          <p role="status" className="text-ok-text">
            {notice}
          </p>
        )}
        {error && (
          <p role="alert" className="rounded-lg bg-danger/12 px-3 py-2 text-danger-text">
            {error}
          </p>
        )}

        <ul className="space-y-2.5">
          {(notes ?? []).map((note) => (
            <li key={note.id} data-testid="vault-note" className="aether-card bg-surface p-4">
              <div className="flex items-baseline gap-2">
                <h3 className="min-w-0 truncate text-sm font-medium" data-no-i18n="">
                  {note.title}
                </h3>
                <span className="shrink-0 text-muted">{KINDS[note.kind] ?? note.kind}</span>
                {note.pinned && <span className="shrink-0 text-accent-text">Przypięta</span>}
              </div>
              <pre className={`mt-2 max-h-48 overflow-auto leading-relaxed whitespace-pre-wrap select-text ${note.kind === "note" ? "font-sans" : "rounded-lg bg-canvas p-2.5 font-mono"}`} data-no-i18n="">
                {note.content}
              </pre>
              {note.tags.length > 0 && (
                <p className="mt-2 text-muted" data-no-i18n="">
                  {note.tags.map((tag) => `#${tag}`).join(" ")}
                </p>
              )}
              <div className="mt-3 flex flex-wrap gap-3 text-muted">
                <button type="button" aria-label={`Kopiuj: ${note.title}`} onClick={() => void copy(note)} className="font-medium text-accent-text hover:text-fg">
                  {copied === note.id ? "Skopiowano" : "Kopiuj"}
                </button>
                <button type="button" onClick={() => setDraft({ id: note.id, content: note.content, title: note.title, tags: note.tags.join(" ") })} className="hover:text-fg">
                  Edytuj
                </button>
                <button type="button" onClick={() => void act(() => transport.saveVaultNote!({ content: note.content, title: note.title, tags: note.tags.join(" "), note_id: note.id, pinned: !note.pinned }))} className="hover:text-fg">
                  {note.pinned ? "Odepnij" : "Przypnij"}
                </button>
                <button type="button" onClick={() => void act(() => transport.deleteVaultNote!(note.id))} className="hover:text-danger-text">
                  Usuń (zgoda R2)
                </button>
              </div>
            </li>
          ))}
        </ul>
        {notes?.length === 0 && <p className="text-muted">{query.trim() ? "Brak pasujących notatek." : "Skarbiec jest pusty. Zapisz coś przez /note dodaj."}</p>}

        {Boolean(notes?.length) && (
          <div className="flex items-center gap-2 border-t border-edge pt-4">
            <select aria-label="Folder eksportu" value={folder} onChange={(e) => setFolder(e.target.value)} className={FIELD}>
              {FOLDERS.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
            <button type="button" onClick={() => void act(() => transport.exportVault!(folder))} className={SECONDARY_BUTTON}>
              Eksportuj do Markdown
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
