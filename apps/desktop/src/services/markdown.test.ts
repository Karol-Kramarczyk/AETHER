import { describe, expect, it } from "vitest";
import { parseInline, parseMarkdown, safeHref, textStats } from "./markdown";

describe("Markdown parser", () => {
  it("reads headings with unique ids, lists, tasks, tables, quotes and code", () => {
    const blocks = parseMarkdown(
      [
        "# Żółty plan",
        "## Żółty plan",
        "- [x] gotowe",
        "- [ ] **ważne**",
        "  - zagnieżdżone",
        "",
        "3. trzeci",
        "",
        "| a | b |",
        "|---|---|",
        "| 1 | 2 |",
        "",
        "> cytat",
        "",
        "```js",
        "# to nie nagłówek",
        "```",
        "---",
      ].join("\r\n")
    );
    expect(blocks.map((block) => block.type)).toEqual([
      "heading", "heading", "list", "list", "table", "quote", "code", "rule",
    ]);
    expect(blocks[0]).toMatchObject({ level: 1, id: "md-żółty-plan" });
    expect(blocks[1]).toMatchObject({ level: 2, id: "md-żółty-plan-1" });
    expect(blocks[2]).toMatchObject({ items: [{ checked: true }, { checked: false, nested: [{ type: "list" }] }] });
    expect(blocks[3]).toMatchObject({ ordered: true, start: 3 });
    expect(blocks[4]).toMatchObject({ rows: [[[{ text: "1" }], [{ text: "2" }]]] });
    expect(blocks[6]).toMatchObject({ language: "js", text: "# to nie nagłówek" });
  });

  it("keeps only web and mail addresses in links", () => {
    expect(safeHref("https://example.org")).toBe("https://example.org");
    expect(safeHref("mailto:a@example.org")).toBe("mailto:a@example.org");
    for (const href of ["javascript:alert(1)", "data:text/html,x", "file:///C:/", "\\\\host\\share"]) {
      expect(safeHref(href)).toBeNull();
    }
    expect(parseInline("[x](javascript:alert)")).toEqual([
      { type: "link", href: null, children: [{ type: "text", text: "x" }] },
    ]);
  });

  it("finishes on unclosed and deeply nested markup", () => {
    expect(parseMarkdown("```\nbez końca")).toEqual([{ type: "code", language: "", text: "bez końca" }]);
    expect(parseMarkdown(">".repeat(200) + " x")).toHaveLength(1);
    expect(parseInline("**a")).toEqual([{ type: "text", text: "**a" }]);
    expect(parseMarkdown("")).toEqual([]);
  });

  it("counts words, characters and reading time", () => {
    expect(textStats("")).toEqual({ words: 0, characters: 0, minutes: 0 });
    expect(textStats("Zażółć gęślą jaźń 😀")).toEqual({ words: 3, characters: 19, minutes: 1 });
    expect(textStats("słowo ".repeat(1000)).minutes).toBe(5);
  });
});
