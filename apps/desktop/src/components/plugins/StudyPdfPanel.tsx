import { useEffect, useState } from "react";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Sources {
  sources: Array<{ id: string; name: string; kind: string }>;
  format: "pdf" | "html";
  folder: string;
}
interface Saved {
  ref: string;
  path: string;
  summary: string;
}

const MAX_CHARS = 20_000;

export function StudyPdfPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [sources, setSources] = useState<Sources | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const [preview, setPreview] = useState<{ image: string | null; summary: string } | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [cut, setCut] = useState(false);

  useEffect(() => void run<Sources>("sources").then((next) => next && setSources(next)), [run]);

  // The picture and the saved file belong to the text they were made from.
  const change = (apply: () => void) => {
    apply();
    setPreview(null);
    setSaved(null);
  };
  const load = async (source: string) => {
    const next = source ? await run<{ title: string; text: string; cut: boolean }>("load", { source }) : null;
    if (next) {
      change(() => {
        setTitle(next.title);
        setText(next.text);
      });
      setCut(next.cut);
    }
  };
  const show = async () => {
    const next = await run<{ image: string | null; summary: string }>("preview", { title, text });
    if (next) {
      setPreview(next);
    }
  };
  const save = async () => {
    const next = await run<Saved>("save", { title, text, name });
    if (next) {
      setSaved(next);
    }
  };
  const label = sources?.format === "html" ? "HTML do druku" : "PDF";

  return (
    <div data-testid="study-pdf-panel" className="space-y-3">
      {sources?.format === "html" && (
        <Notice tone="info">
          Brak biblioteki PDF, więc karta zapisze się jako strona HTML do druku. Otwórz ją i wybierz „Drukuj → Zapisz jako
          PDF”.
        </Notice>
      )}
      {(sources?.sources.length ?? 0) > 0 && (
        <select
          aria-label="Wczytaj dokument"
          value=""
          disabled={busy}
          onChange={(e) => void load(e.target.value)}
          className={`${FIELD} w-full`}
        >
          <option value="">Wczytaj dokument lub notatkę…</option>
          {sources!.sources.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} · {item.kind}
            </option>
          ))}
        </select>
      )}
      <input
        aria-label="Tytuł karty"
        placeholder="Tytuł karty"
        maxLength={100}
        value={title}
        onChange={(e) => change(() => setTitle(e.target.value))}
        className={`${FIELD} w-full`}
      />
      <textarea
        aria-label="Tekst lub Markdown"
        placeholder={"## Nagłówek\n**Pojęcie** – definicja\n- punkt listy"}
        maxLength={MAX_CHARS}
        rows={8}
        value={text}
        onChange={(e) => change(() => setText(e.target.value))}
        className={`${FIELD} w-full resize-y font-mono text-[11px]`}
      />
      {cut && <Notice tone="info">Dokument był za długi. Wczytano pierwsze {MAX_CHARS} znaków.</Notice>}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={busy || !text.trim()} onClick={() => void show()} className={SECONDARY_BUTTON}>
          Podgląd
        </button>
        <input
          aria-label="Nazwa pliku"
          placeholder="Nazwa pliku (domyślnie tytuł)"
          maxLength={80}
          value={name}
          onChange={(e) => setName(e.target.value)}
          className={`${FIELD} min-w-0 flex-1`}
        />
        <button type="button" disabled={busy || !text.trim()} onClick={() => void save()} className={PRIMARY_BUTTON}>
          Zapisz {label}
        </button>
      </div>
      {error && <Notice>{error}</Notice>}
      {saved && (
        <div role="status" className="space-y-2 rounded-lg bg-tint/6 px-3 py-2">
          <p className="break-all">{saved.path}</p>
          <div className="flex gap-2">
            <button type="button" onClick={() => void run("open", { ref: saved.ref })} className={SECONDARY_BUTTON}>
              Otwórz plik
            </button>
            <button
              type="button"
              onClick={() => void run("open", { ref: saved.ref, folder: true })}
              className={SECONDARY_BUTTON}
            >
              Otwórz folder
            </button>
          </div>
        </div>
      )}
      {preview &&
        (preview.image ? (
          <img src={preview.image} alt="Podgląd strony A4" className="mx-auto w-full max-w-lg rounded-md" />
        ) : (
          <p role="status">{preview.summary}</p>
        ))}
      {sources && <p className="text-[11px] break-all text-muted">Folder zapisu: {sources.folder}. Istniejące pliki nie są nadpisywane.</p>}
    </div>
  );
}
