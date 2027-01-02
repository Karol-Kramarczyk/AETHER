import ts from "typescript";
import { describe, expect, it } from "vitest";
import dictionary from "./en.json";

const SOURCES = import.meta.glob<string>("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
// Extra words for the search in settings and names of units; they are matched, never shown.
// The presentation and its trigger keep both languages side by side.
const NOT_SHOWN = /searchIndex\.ts$|instantAnswer\.ts$|\/demo\/|demoTrigger\.ts$/;
// Polish letters, or a small word that English does not have.
const POLISH = /[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]|\p{L} (?:i|w|na|bez|od|oraz|lub|albo|dla) \p{L}/u;
const english = dictionary as Record<string, string>;

function texts(name: string, code: string): string[] {
  const found: string[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isJsxText(node) || ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      found.push(node.text);
    } else if (ts.isTemplateExpression(node)) {
      found.push(node.head.text + node.templateSpans.map((span, at) => `{${at}}${span.literal.text}`).join(""));
    }
    ts.forEachChild(node, visit);
  };
  visit(ts.createSourceFile(name, code, ts.ScriptTarget.Latest, true, name.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS));
  return found.map((text) => text.replace(/\s+/g, " ").trim());
}

describe("English dictionary", () => {
  it("covers every Polish text of the interface", () => {
    const missing = Object.entries(SOURCES)
      .filter(([name]) => !/\.test\.|\/test\//.test(name) && !NOT_SHOWN.test(name))
      .flatMap(([name, code]) =>
        texts(name, code)
          .filter((text) => POLISH.test(text) && !(text in english))
          .map((text) => `${name}: ${text}`)
      );
    expect(missing).toEqual([]);
  });

  it("keeps the same changing values", () => {
    const values = (text: string) => [...new Set(text.match(/\{\d\}/g) ?? [])].sort().join();
    const broken = Object.entries(english).filter(([polish, text]) => values(polish) !== values(text));
    expect(broken).toEqual([]);
  });
});
