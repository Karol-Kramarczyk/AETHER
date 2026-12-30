/**
 * Small Markdown parser for the preview. It produces data, never HTML: React then writes every piece as text, so
 * markup or scripts pasted into a document cannot run.
 */

export type Inline =
  | { type: "text" | "code"; text: string }
  | { type: "strong" | "em" | "del"; children: Inline[] }
  | { type: "link"; href: string | null; children: Inline[] }
  | { type: "image"; alt: string };

export interface ListItem {
  children: Inline[];
  /** Task list state, e.g. "- [x] gotowe". */
  checked?: boolean;
  nested?: Block[];
}

export type Block =
  | { type: "heading"; level: number; id: string; text: string; children: Inline[] }
  | { type: "paragraph"; children: Inline[] }
  | { type: "code"; language: string; text: string }
  | { type: "quote"; children: Block[] }
  | { type: "list"; ordered: boolean; start: number; items: ListItem[] }
  | { type: "table"; head: Inline[][]; rows: Inline[][][] }
  | { type: "rule" };

const MAX_DEPTH = 6;
const INLINE =
  /(`+)([\s\S]+?)\1(?!`)|!\[([^\]\n]*)\]\([^)\n]*\)|\[([^\]\n]+)\]\(\s*([^)\s]+)[^)\n]*\)|\*\*([\s\S]+?)\*\*|__([\s\S]+?)__|~~([\s\S]+?)~~|\*([^*\s][^*]*?)\*|\b_([^_\s][^_]*?)_\b/;
const FENCE = /^ {0,3}(```+|~~~+)\s*([^\s`]*)/;
const HEADING = /^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$/;
const RULE = /^ {0,3}([-*_])(\s*\1){2,}\s*$/;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const TABLE_RULE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

/** Only addresses that open a page or a mail window are kept. */
export function safeHref(raw: string): string | null {
  return /^(https?:\/\/|mailto:)/i.test(raw) ? raw : null;
}

export function parseInline(source: string, depth = 0): Inline[] {
  const found: Inline[] = [];
  let rest = source;
  while (rest) {
    const match = depth < MAX_DEPTH ? INLINE.exec(rest) : null;
    if (!match) {
      found.push({ type: "text", text: rest });
      break;
    }
    if (match.index > 0) {
      found.push({ type: "text", text: rest.slice(0, match.index) });
    }
    const [, , code, alt, label, href, strong1, strong2, deleted, em1, em2] = match;
    const inner = (text: string) => parseInline(text, depth + 1);
    if (code !== undefined) {
      found.push({ type: "code", text: code.trim() });
    } else if (alt !== undefined) {
      found.push({ type: "image", alt });
    } else if (label !== undefined) {
      found.push({ type: "link", href: safeHref(href), children: inner(label) });
    } else if (strong1 ?? strong2) {
      found.push({ type: "strong", children: inner((strong1 ?? strong2)!) });
    } else if (deleted) {
      found.push({ type: "del", children: inner(deleted) });
    } else {
      found.push({ type: "em", children: inner((em1 ?? em2)!) });
    }
    rest = rest.slice(match.index + match[0].length);
  }
  return found;
}

export function plainText(children: Inline[]): string {
  return children
    .map((item) => ("children" in item ? plainText(item.children) : item.type === "image" ? item.alt : item.text))
    .join("");
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => parseInline(cell.trim()));

function parseList(lines: string[], from: number, depth: number, ids: Map<string, number>): [Block, number] {
  const first = ITEM.exec(lines[from])!;
  const indent = first[1].length;
  const ordered = /\d/.test(first[2]);
  const items: ListItem[] = [];
  let at = from;
  while (at < lines.length) {
    const match = ITEM.exec(lines[at]);
    if (!match || match[1].length < indent || /\d/.test(match[2]) !== ordered || RULE.test(lines[at])) {
      break;
    }
    at += 1;
    // Everything indented deeper than the marker belongs to this item.
    const nested: string[] = [];
    while (at < lines.length && (/^\s+\S/.test(lines[at]) ? /^\s*/.exec(lines[at])![0].length > indent : false)) {
      nested.push(lines[at].slice(indent + 2));
      at += 1;
    }
    const task = /^\[([ xX])\]\s+(.*)$/.exec(match[3]);
    items.push({
      children: parseInline(task ? task[2] : match[3]),
      ...(task ? { checked: task[1] !== " " } : {}),
      ...(nested.length > 0 && depth < MAX_DEPTH ? { nested: parseBlocks(nested, depth + 1, ids) } : {}),
    });
    if (lines[at] === "" && ITEM.test(lines[at + 1] ?? "")) {
      at += 1;
    }
  }
  return [{ type: "list", ordered, start: ordered ? Number.parseInt(first[2], 10) : 1, items }, at];
}

function parseBlocks(lines: string[], depth: number, ids: Map<string, number>): Block[] {
  const blocks: Block[] = [];
  let at = 0;
  while (at < lines.length) {
    const line = lines[at];
    const fence = FENCE.exec(line);
    const heading = HEADING.exec(line);
    if (!line.trim()) {
      at += 1;
    } else if (fence) {
      const text: string[] = [];
      at += 1;
      while (at < lines.length && !lines[at].trim().startsWith(fence[1])) {
        text.push(lines[at]);
        at += 1;
      }
      at += 1;
      blocks.push({ type: "code", language: fence[2], text: text.join("\n") });
    } else if (heading) {
      const children = parseInline(heading[2]);
      const text = plainText(children);
      const slug = text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "") || "sekcja";
      const seen = ids.get(slug) ?? 0;
      ids.set(slug, seen + 1);
      blocks.push({ type: "heading", level: heading[1].length, id: `md-${slug}${seen ? `-${seen}` : ""}`, text, children });
      at += 1;
    } else if (RULE.test(line)) {
      blocks.push({ type: "rule" });
      at += 1;
    } else if (/^ {0,3}>/.test(line) && depth < MAX_DEPTH) {
      const quoted: string[] = [];
      while (at < lines.length && /^ {0,3}>/.test(lines[at])) {
        quoted.push(lines[at].replace(/^ {0,3}> ?/, ""));
        at += 1;
      }
      blocks.push({ type: "quote", children: parseBlocks(quoted, depth + 1, ids) });
    } else if (ITEM.test(line)) {
      const [list, next] = parseList(lines, at, depth, ids);
      blocks.push(list);
      at = next;
    } else if (line.includes("|") && TABLE_RULE.test(lines[at + 1] ?? "")) {
      const rows: Inline[][][] = [];
      const head = cells(line);
      at += 2;
      while (at < lines.length && lines[at].includes("|")) {
        rows.push(cells(lines[at]));
        at += 1;
      }
      blocks.push({ type: "table", head, rows });
    } else {
      const text = [line.trim()];
      at += 1;
      while (at < lines.length && lines[at].trim() && !FENCE.test(lines[at]) && !HEADING.test(lines[at]) && !RULE.test(lines[at]) && !ITEM.test(lines[at]) && !/^ {0,3}>/.test(lines[at])) {
        text.push(lines[at].trim());
        at += 1;
      }
      blocks.push({ type: "paragraph", children: parseInline(text.join(" ")) });
    }
  }
  return blocks;
}

export function parseMarkdown(source: string): Block[] {
  return parseBlocks(source.replace(/\r\n?/g, "\n").replace(/\t/g, "    ").split("\n"), 0, new Map());
}

export function textStats(source: string): { words: number; characters: number; minutes: number } {
  const words = source.match(/[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*/gu)?.length ?? 0;
  return { words, characters: [...source].length, minutes: words === 0 ? 0 : Math.max(1, Math.round(words / 200)) };
}
