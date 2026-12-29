import { Fragment, useCallback, useDeferredValue, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { parseMarkdown, textStats, type Block, type Inline } from "../../services/markdown";
import { FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "../settings/ui";
import { Notice } from "./pluginInfo";
import { usePluginTool, type PluginPanelProps } from "./usePluginTool";

interface Document {
  id: number;
  title: string;
  updated_at: number;
}

const MAX_CHARS = 40_000;
const HEADING_SIZE = ["text-lg", "text-base", "text-sm", "text-[13px]", "text-xs", "text-xs"];

function Text({ parts }: { parts: Inline[] }): ReactNode {
  return parts.map((part, index) => {
    switch (part.type) {
      case "text":
        return <Fragment key={index}>{part.text}</Fragment>;
      case "code":
        return (
          <code key={index} className="rounded bg-white/10 px-1 font-mono text-[11px]">
            {part.text}
          </code>
        );
      case "strong":
        return (
          <strong key={index}>
            <Text parts={part.children} />
          </strong>
        );
      case "em":
        return (
          <em key={index}>
            <Text parts={part.children} />
          </em>
        );
      case "del":
        return (
          <del key={index}>
            <Text parts={part.children} />
          </del>
        );
      case "link":
        // Not a real anchor: following it would replace the whole AETHER window.
        return (
          <span key={index} title={part.href ?? "Adres pominięty"} className={part.href ? "text-accent-text underline" : ""}>
            <Text parts={part.children} />
          </span>
        );
      case "image":
        return (
          <span key={index} className="text-[#F2F2F5]/55">
            [obraz: {part.alt || "bez opisu"}]
          </span>
        );
    }
  });
}

export function MarkdownView({ blocks }: { blocks: Block[] }): ReactNode {
  return blocks.map((block, index) => {
    switch (block.type) {
      case "heading": {
        const Tag = `h${block.level}` as "h1";
        return (
          <Tag key={index} id={block.id} className={`pt-1 font-semibold ${HEADING_SIZE[block.level - 1]}`}>
            <Text parts={block.children} />
          </Tag>
        );
      }
      case "paragraph":
        return (
          <p key={index} className="leading-relaxed">
            <Text parts={block.children} />
          </p>
        );
      case "code":
        return (
          <pre key={index} className="overflow-x-auto rounded-lg bg-black/40 p-2.5 font-mono text-[11px]">
            {block.text}
          </pre>
        );
      case "quote":
        return (
          <blockquote key={index} className="space-y-2 border-l-2 border-accent-soft pl-3 text-[#F2F2F5]/75">
            <MarkdownView blocks={block.children} />
          </blockquote>
        );
      case "list": {
        const Tag = block.ordered ? "ol" : "ul";
        return (
          <Tag
            key={index}
            {...(block.ordered ? { start: block.start } : {})}
            className={`space-y-1 pl-5 ${block.ordered ? "list-decimal" : "list-disc"}`}
          >
            {block.items.map((item, at) => (
              <li key={at}>
                {item.checked !== undefined && (item.checked ? "☑ " : "☐ ")}
                <Text parts={item.children} />
                {item.nested && <MarkdownView blocks={item.nested} />}
              </li>
            ))}
          </Tag>
        );
      }
      case "table":
        return (
          <div key={index} className="overflow-x-auto">
            <table className="text-left">
              <thead>
                <tr>
                  {block.head.map((cell, at) => (
                    <th key={at} className="border-b border-white/20 px-2 py-1">
                      <Text parts={cell} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {block.rows.map((row, line) => (
                  <tr key={line}>
                    {row.map((cell, at) => (
                      <td key={at} className="border-b border-white/8 px-2 py-1">
                        <Text parts={cell} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      case "rule":
        return <hr key={index} className="border-white/15" />;
    }
  });
}

const EMPTY: { id?: number; title: string; content: string } = { title: "", content: "" };

export function MarkdownPanel(props: PluginPanelProps) {
  const { run, busy, error } = usePluginTool(props);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [trash, setTrash] = useState(false);
  const [draft, setDraft] = useState(EMPTY);
  const [saved, setSaved] = useState(EMPTY);
  const [message, setMessage] = useState<string | null>(null);
  const previewRef = useRef<HTMLDivElement | null>(null);

  const blocks = useMemo(() => parseMarkdown(draft.content), [draft.content]);
  const shown = useDeferredValue(blocks);
  const stats = useMemo(() => textStats(draft.content), [draft.content]);
  const headings = shown.filter((block) => block.type === "heading");
  const changed = draft.content !== saved.content || draft.title !== saved.title;

  const load = useCallback(async () => {
    const found = await run<{ documents: Document[] }>("list", { trash });
    if (found) {
      setDocuments(found.documents);
    }
  }, [run, trash]);
  useEffect(() => void load(), [load]);

  const save = async () => {
    const result = await run<{ id: number; title: string; summary: string }>("save", {
      title: draft.title,
      content: draft.content,
      ...(draft.id ? { doc_id: draft.id } : {}),
    });
    if (result) {
      const next = { ...draft, id: result.id, title: result.title };
      setDraft(next);
      setSaved(next);
      setMessage(result.summary);
      await load();
    }
    return result?.id;
  };
  /** Unsaved text is kept before anything else replaces it. */
  const leave = async (next: () => Promise<void> | void) => {
    if (changed && draft.content.trim() && !(await save())) {
      return;
    }
    await next();
  };
  const open = (id: number) =>
    leave(async () => {
      const found = await run<{ id: number; title: string; content: string }>("open", { doc_id: id });
      if (found) {
        const next = { id: found.id, title: found.title, content: found.content };
        setDraft(next);
        setSaved(next);
        setMessage(null);
      }
    });
  const act = async (tool: string, args: Record<string, unknown>) => {
    const result = await run<{ summary: string; path?: string }>(tool, args);
    if (result) {
      setMessage(result.path ? `${result.summary} ${result.path}` : result.summary);
      await load();
    }
    return result !== null;
  };

  return (
    <div data-testid="markdown-panel" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Dokument"
          value={trash ? "" : (draft.id ?? "")}
          onChange={(e) => {
            const id = Number(e.target.value);
            if (trash && id) {
              void act("trash", { doc_id: id, restore: true });
            } else {
              void (id ? open(id) : leave(() => { setDraft(EMPTY); setSaved(EMPTY); }));
            }
          }}
          className={`${FIELD} min-w-40 flex-1`}
        >
          <option value="">{trash ? "Wybierz dokument do przywrócenia" : "Nowy dokument"}</option>
          {documents.map((item) => (
            <option key={item.id} value={item.id}>
              {item.title}
            </option>
          ))}
        </select>
        <button type="button" aria-pressed={trash} onClick={() => setTrash(!trash)} className={SECONDARY_BUTTON}>
          {trash ? "Wróć do dokumentów" : "Kosz"}
        </button>
        {draft.id !== undefined && !trash && (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void (changed ? save() : Promise.resolve(draft.id)).then((id) => id !== undefined && act("export", { doc_id: id }))
              }
              className={SECONDARY_BUTTON}
            >
              Eksport .md
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void act("trash", { doc_id: draft.id }).then((done) => {
                  if (done) {
                    setDraft(EMPTY);
                    setSaved(EMPTY);
                  }
                })
              }
              className={SECONDARY_BUTTON}
            >
              Do kosza
            </button>
          </>
        )}
        <button type="button" disabled={busy || !changed || !draft.content.trim()} onClick={() => void save()} className={PRIMARY_BUTTON}>
          Zapisz
        </button>
      </div>
      <input
        aria-label="Tytuł dokumentu"
        maxLength={120}
        placeholder="Tytuł"
        value={draft.title}
        onChange={(e) => setDraft({ ...draft, title: e.target.value })}
        className={`${FIELD} w-full`}
      />
      <div className="grid gap-3 md:grid-cols-2">
        <textarea
          aria-label="Treść Markdown"
          spellCheck={false}
          maxLength={MAX_CHARS}
          value={draft.content}
          placeholder="# Zacznij pisać…"
          onChange={(e) => setDraft({ ...draft, content: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === "s" && e.ctrlKey) {
              e.preventDefault();
              void save();
            }
          }}
          className={`${FIELD} h-96 resize-none font-mono leading-relaxed`}
        />
        <div
          ref={previewRef}
          data-testid="markdown-preview"
          aria-label="Podgląd"
          className="h-96 space-y-2.5 overflow-y-auto rounded-lg border border-white/8 bg-white/3 p-3 break-words select-text"
        >
          <MarkdownView blocks={shown} />
        </div>
      </div>
      <p className="text-[#F2F2F5]/55 tabular-nums">
        {stats.words} słów · {stats.characters} znaków · {stats.minutes} min czytania{changed && draft.content && " · niezapisane"}
      </p>
      {headings.length > 1 && (
        <nav aria-label="Spis treści" className="space-y-0.5">
          <p className="text-[#F2F2F5]/55">Spis treści</p>
          {headings.map((heading) => (
            <button
              key={heading.id}
              type="button"
              style={{ paddingLeft: `${(heading.level - 1) * 12}px` }}
              onClick={() => previewRef.current?.querySelector(`#${CSS.escape(heading.id)}`)?.scrollIntoView({ block: "start" })}
              className="block text-left text-[#F2F2F5]/80 hover:text-white"
            >
              {heading.text}
            </button>
          ))}
        </nav>
      )}
      {error ? <Notice>{error}</Notice> : message && <Notice tone="info">{message}</Notice>}
    </div>
  );
}
