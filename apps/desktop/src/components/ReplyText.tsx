import { Fragment, useEffect, useState } from "react";

const FENCE = /```([\w+#.-]*)\n?([\s\S]*?)(?:```|$)/g;
/** Inline code or a source such as `src/app.py:42`. */
const INLINE = /`([^`\n]+)`|((?:[\w.-]+[\\/])*[\w.-]+\.[a-z]\w{0,5}:\d+(?:-\d+)?)(?!\w)/gi;
const CHIP = "rounded-md border border-edge bg-tint/6 px-1.5 py-px font-mono text-[0.9em] break-all text-accent-text";

function Prose({ text }: { text: string }) {
  const parts = [];
  let from = 0;
  for (const match of text.matchAll(INLINE)) {
    parts.push(
      text.slice(from, match.index),
      <code key={match.index} className={CHIP}>
        {match[1] ?? match[2]}
      </code>
    );
    from = match.index + match[0].length;
  }
  return <p className="whitespace-pre-wrap">{parts.length === 0 ? text : [...parts, text.slice(from)]}</p>;
}

const LONG_CODE_LINES = 25;
const COPIED_MS = 1500;

function CodeBlock({ language, code }: { language: string; code: string }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState<boolean | null>(null);
  useEffect(() => {
    if (copied === null) {
      return;
    }
    const timer = window.setTimeout(() => setCopied(null), COPIED_MS);
    return () => window.clearTimeout(timer);
  }, [copied]);
  const lines = code.split("\n");
  const long = lines.length > LONG_CODE_LINES;
  return (
    <div data-testid="code-block" className="aether-card overflow-hidden border border-edge bg-surface">
      <div className="flex items-center gap-2 border-b border-edge px-3.5 py-1.5 text-[11px] text-muted select-none">
        <span>{language || "kod"}</span>
        <span className="tabular-nums">
          {lines.length} {lines.length === 1 ? "linia" : [2, 3, 4].includes(lines.length % 10) && ![12, 13, 14].includes(lines.length % 100) ? "linie" : "linii"}
        </span>
        <button
          type="button"
          aria-label="Kopiuj kod"
          onClick={() => void navigator.clipboard.writeText(code).then(() => setCopied(true), () => setCopied(false))}
          className="ml-auto min-w-12 rounded-md px-1.5 py-0.5 text-right hover:text-fg"
        >
          {copied === null ? "Kopiuj" : copied ? <span className="text-ok-text">✓</span> : <span className="text-warn-text">Nie udało się</span>}
        </button>
      </div>
      <pre className="overflow-x-auto p-3.5 font-mono text-xs leading-relaxed">
        <code>{long && !open ? lines.slice(0, LONG_CODE_LINES).join("\n") : code}</code>
      </pre>
      {long && (
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="w-full border-t border-edge py-1.5 text-[11px] text-muted hover:bg-tint/5 hover:text-fg"
        >
          {open ? "Zwiń" : `Rozwiń (${lines.length} linii)`}
        </button>
      )}
    </div>
  );
}

/** A reply as plain text; only code blocks and `file:line` sources get a glass container. */
export function ReplyText({ text }: { text: string }) {
  const blocks = [];
  let from = 0;
  const prose = (part: string) => part.trim() && <Prose text={part.replace(/^\n+|\n+$/g, "")} />;
  for (const match of text.matchAll(FENCE)) {
    blocks.push(
      <Fragment key={match.index}>
        {prose(text.slice(from, match.index))}
        <CodeBlock language={match[1]} code={match[2].replace(/\n$/, "")} />
      </Fragment>
    );
    from = match.index + match[0].length;
  }
  return (
    <div className="space-y-3 leading-relaxed break-words select-text">
      {blocks}
      {prose(text.slice(from))}
    </div>
  );
}
