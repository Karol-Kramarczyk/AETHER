/// <reference types="vite/client" />
import rawCss from "./index.css?raw";
import { describe, expect, it } from "vitest";

const css = rawCss.replaceAll("\r\n", "\n");
const sources = import.meta.glob(["./**/*.{ts,tsx}", "!./**/*.test.*"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;

const tokens = (selector: string) => {
  const start = css.lastIndexOf(`\n[${selector}] {`);
  expect(start, selector).toBeGreaterThan(-1);
  const body = css.slice(start, css.indexOf("\n}", start));
  return Object.fromEntries([...body.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2]]));
};
/** Translucent glass as it looks on the page background. */
const over = (colour: string, back: string) => {
  const rgba = colour.match(/^rgba\((\d+), (\d+), (\d+), ([\d.]+)\)$/);
  if (!rgba) {
    return colour;
  }
  const mixed = [1, 2, 3].map((at) => {
    const under = parseInt(back.slice(2 * at - 1, 2 * at + 1), 16);
    return Math.round(Number(rgba[at]) * Number(rgba[4]) + under * (1 - Number(rgba[4])));
  });
  return `#${mixed.map((value) => value.toString(16).padStart(2, "0")).join("")}`;
};

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const value = parseInt(hex.slice(at, at + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
};

const GLASS = tokens('data-theme="obsidian-glass"],\n[data-theme="obsidian-matte"');
const MATTE = tokens('data-theme="obsidian-matte"');

describe("themes", () => {
  for (const theme of ["obsidian-glass", "obsidian-matte"]) {
    for (const accent of ["theme", "violet", "ice", "emerald", "graphite"]) {
      it(`${theme} stays readable with the ${accent} accent`, () => {
        const t: Record<string, string> = { ...GLASS, ...(theme === "obsidian-matte" ? MATTE : {}), ...(accent === "theme" ? {} : tokens(`data-accent="${accent}"`)) };
        for (const back of [t.bg, over(t["glass-bg"], t.bg), over(t["glass-bg-elevated"], t.bg), over(t["glass-bg-solid"], t.bg)]) {
          for (const name of ["text", "text-muted", "accent-text", "accent-pale", "danger-text", "ok-text", "warn-text", "info-text"]) {
            expect(contrast(t[name], back), `${name} on ${back}`).toBeGreaterThanOrEqual(4.5);
          }
          expect(contrast(t.accent, back), `accent on ${back}`).toBeGreaterThanOrEqual(3);
        }
        for (const name of ["accent", "accent-hover", "accent-soft"]) {
          expect(contrast(t["on-accent"], t[name]), `on-accent on ${name}`).toBeGreaterThanOrEqual(4.5);
        }
      });
    }
  }

  it("blurs only small floating layers, lightly, and not at all in the matte theme", () => {
    const rules = [...css.matchAll(/([^{}]+)\{[^{}]*?(?<![\w-])(?:-webkit-)?(?:backdrop-)?filter:\s*([^;]+);/g)];
    const blurred = rules.filter((rule) => rule[2] !== "none").map((rule) => [rule[1].trim().split("\n").pop(), rule[2]]);
    expect(blurred).toEqual([[".aether-float", "var(--glass-blur)"]]);
    expect(GLASS["glass-blur"]).toBe("blur(12px)");
    expect(MATTE["glass-blur"]).toBe("none");
  });

  it("keeps blur filters and fixed colours out of the components", () => {
    for (const [path, source] of Object.entries(sources)) {
      expect(source, path).not.toMatch(/backdrop-blur|\bblur-|\bshadow-(?!none)|-\[#[0-9A-Fa-f]{3,8}\]/);
      expect(source, path).not.toMatch(/\b(?:bg|text|border|divide)-(?:white|black)\b/);
    }
  });

  it("animates only transform and opacity", () => {
    for (const [, body] of css.matchAll(/@keyframes [\w-]+ \{([\s\S]*?)\n\}/g)) {
      const names = [...body.matchAll(/^\s+([\w-]+):/gm)].map((match) => match[1]);
      expect(names.filter((name) => !["transform", "opacity", "scale"].includes(name))).toEqual([]);
    }
  });
});
