import { useCallback, useEffect, useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

export interface NoteItem {
  id: number;
  content: string;
  tags: string[];
  pinned: boolean;
  updated: string;
  in_trash: boolean;
}

const SEARCH_DELAY_MS = 200;
const ACTION = "rounded-md px-2 py-1 text-[11px] text-[#F2F2F5]/65 hover:bg-white/8 hover:text-white disabled:opacity-40";

export function NotesPanel({ initialQuery = "", ...props }: PluginPanelProps & { initialQuery?: string }) {
  const { run, busy, error } = usePluginTool(props);
  const [query, setQuery] = useState(initialQuery);
  const [tag, setTag] = useState("");
  const [trash, setTrash] = useState(false);
  const [notes, setNotes] = useState<NoteItem[] | null>(null);
  const [draft, setDraft] = useState<{ id?: number; content: string; tags: string }>({ content: "", tags: "" });
  const [message, setMessage] = useState<string | null>(null);

  const search = useCallback(
    () => run<{ notes: NoteItem[] }>("search", { query, tag, trash }),
    [query, run, tag, trash]
  );
  const reload = async () => {
    const found = await search();
    if (found) {
      setNotes(found.notes);
    }
  };

  useEffect(() => {
    let stale = false;
    const timer = window.setTimeout(
      () => void search().then((found) => !stale && found && setNotes(found.notes)),
      query ? SEARCH_DELAY_MS : 0
    );
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [query, search]);

  const change = async (tool: string, args: Record<string, unknown>) => {
    setMessage(null);
    const result = await run<{ summary: string }>(tool, args);
    if (result) {
      setMessage(result.summary);
      await reload();
    }
    return result !== null;
  };

  const save = async () => {
    const saved = await change("save", {
      content: draft.content,
      tags: draft.tags,
      ...(draft.id ? { note_id: draft.id } : {}),
    });
    if (saved) {
      setDraft({ content: "", tags: "" });
    }
  };

  return (
    <div data-testid="notes-panel" className="space-y-4">
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <textarea
          aria-label="Treść notatki"
          required
          rows={3}
          maxLength={20000}
          value={draft.content}
          placeholder="Nowa notatka…"
          onChange={(e) => setDraft({ ...draft, content: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === "Enter" && e.ctrlKey) {
              e.currentTarget.form?.requestSubmit();
            }
          }}
          className={`${FIELD} w-full`}
        />
        <div className="flex flex-wrap gap-2">
          <input
            aria-label="Tagi"
            value={draft.tags}
            placeholder="Tagi po przecinku"
            onChange={(e) => setDraft({ ...draft, tags: e.target.value })}
            className={`${FIELD} min-w-32 flex-1`}
          />
          {draft.id && (
            <button type="button" onClick={() => setDraft({ content: "", tags: "" })} className={SECONDARY_BUTTON}>
              Anuluj
            </button>
          )}
          <button type="submit" disabled={busy} className={PRIMARY_BUTTON}>
            {draft.id ? "Zapisz zmiany" : "Dodaj notatkę"}
          </button>
        </div>
      </form>
      {error ? <Notice>{error}</Notice> : message && <Notice tone="info">{message}</Notice>}
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="Szukaj w notatkach"
          placeholder="Szukaj w notatkach…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className={`${FIELD} min-w-32 flex-1`}
        />
        {tag && (
          <button type="button" aria-label={`Usuń filtr: ${tag}`} onClick={() => setTag("")} className={SECONDARY_BUTTON}>
            #{tag} ×
          </button>
        )}
        <button type="button" aria-pressed={trash} onClick={() => setTrash(!trash)} className={SECONDARY_BUTTON}>
          {trash ? "Wróć do notatek" : "Kosz"}
        </button>
        <button type="button" disabled={busy} onClick={() => void change("export", {})} className={SECONDARY_BUTTON}>
          Eksport .md
        </button>
      </div>
      {notes?.length === 0 && <p className="text-[#F2F2F5]/60">{trash ? "Kosz jest pusty." : "Brak notatek."}</p>}
      <ul className="space-y-2">
        {notes?.map((note) => (
          <li key={note.id} data-testid="note-row" className="rounded-lg bg-white/4 p-3">
            <p className="max-h-40 overflow-y-auto leading-relaxed break-words whitespace-pre-wrap select-text">
              {note.content}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-1">
              {note.tags.map((item) => (
                <button key={item} type="button" onClick={() => setTag(item)} className="text-[11px] text-accent-text hover:underline">
                  #{item}
                </button>
              ))}
              <span className="mr-auto text-[11px] text-[#F2F2F5]/45 tabular-nums">
                {note.updated.replace("T", " ")}
                {note.pinned && " · przypięta"}
              </span>
              {note.in_trash ? (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void change("trash", { note_id: note.id, restore: true })}
                  className={ACTION}
                >
                  Przywróć
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void change("pin", { note_id: note.id, pinned: !note.pinned })}
                    className={ACTION}
                  >
                    {note.pinned ? "Odepnij" : "Przypnij"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setDraft({ id: note.id, content: note.content, tags: note.tags.join(", ") })}
                    className={ACTION}
                  >
                    Edytuj
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void change("trash", { note_id: note.id })}
                    className={ACTION}
                  >
                    Do kosza
                  </button>
                </>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
