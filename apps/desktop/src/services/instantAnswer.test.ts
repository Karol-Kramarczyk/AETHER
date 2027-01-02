import { describe, expect, it } from "vitest";
import { instantAnswers } from "./instantAnswer";
import source from "./instantAnswer.ts?raw";
import colorSource from "./color.ts?raw";

const first = (text: string, language?: "pl" | "en") => instantAnswers(text, language)[0]?.value ?? null;

describe("instant answers: arithmetic", () => {
  it.each([
    ["220 * 190", "41800"],
    ["(1080 / 9) * 16", "1920"],
    ["15% of 240", "36"],
    ["15% z 240", "36"],
    ["1920 x 1080", "2073600"],
    ["12 ÷ 4 − 1 =", "2"],
    ["2 + 3 * 4", "14"],
    ["10 - 4 - 3", "3"],
    ["2 ^ 3 ^ 2", "512"],
    ["-2 ^ 2", "-4"],
    ["2 ^ -1", "0.5"],
    ["10 % 3", "1"],
    ["17 % (2 + 3)", "2"],
    ["200 + 10%", "220"],
    ["200 - 10%", "180"],
    ["50%", "0.5"],
    ["10% + 5%", "0.15"],
    ["200 * 10%", "20"],
    ["0.1 + 0.2", "0.3"],
    ["1.1 * 10", "11"],
    ["-(3 - 5)", "2"],
    ["1/3", "0.333333333333"],
    ["9007199254740991 - 1", "9007199254740990"],
    ["2 ^ 100", "1.26765060023e30"],
    ["5 - 5", "0"],
    [".5 * 4", "2"],
  ])("%s = %s", (text, value) => expect(first(text)).toBe(value));

  it("reads a decimal comma and, in English, groups of thousands", () => {
    expect(first("2,5 * 3")).toBe("7,5");
    expect(first("1,5 cm to mm")).toBe("15 mm");
    expect(first("1,234 * 2", "en")).toBe("2468");
    expect(first("1,234,567.5 * 2", "en")).toBe("2469135");
    expect(first("1,234 * 2", "pl")).toBe("2,468");
  });

  it.each([
    "", "42", "-5", "hello", "2 +", "(2 + 3", "2 + 3)", "2 3", "1 / 0", "0 / 0", "5 of 10", "1..2 + 1", "* 5", "()", "x x x",
    "2024-12-31", "31/12/2026", "123-456-789", "17:30", "alert(1)", "constructor", "1 + window", "2 + 2 kawy", "/timer 5",
    "co to jest 2+2", `${"1+".repeat(150)}1`,
  ])("leaves %j to the ordinary search", (text) => expect(instantAnswers(text)).toEqual([]));

  it("never runs what was typed as code", () => {
    for (const code of [source, colorSource]) {
      expect(code).not.toMatch(/\beval\b|\bFunction\s*\(|\bimport\s*\(|setTimeout|innerHTML/);
    }
  });
});

describe("instant answers: units", () => {
  it.each([
    ["17 mm to in", "0.66929134 in"],
    ["4096 mb to gb", "4 GB"],
    ["75 c to f", "167 °F"],
    ["-40 °C na °F", "-40 °F"],
    ["0 K to C", "-273.15 °C"],
    ["5 in to cm", "12.7 cm"],
    ["10 cm in in", "3.9370079 in"],
    ["6 ft to m", "1.8288 m"],
    ["27 cali na cm", "68.58 cm"],
    ["2.5km to m", "2500 m"],
    ["1 lb to g", "453.59237 g"],
    ["80 kg w funtach", null],
    ["80 kg w lb", "176.36981 lb"],
    ["2 TB -> gb", "2048 GB"],
    ["512 b to kb", "0.5 KB"],
    ["90 min to h", "1.5 h"],
    ["1.5 h na s", "5400 s"],
    ["(2 + 3) m to ft", "16.404199 ft"],
    ["5 kg to m", null],
    ["-1 K to C", null],
    ["5 parsec to m", null],
  ])("%s → %s", (text, value) => expect(first(text)).toBe(value));
});

describe("instant answers: colors", () => {
  it("converts between HEX, RGB and HSL and shows the color", () => {
    expect(instantAnswers("#7B3FE4")).toEqual([
      { id: "color-RGB", value: "rgb(123, 63, 228)", hint: "HEX → RGB", swatch: "#7B3FE4" },
      { id: "color-HSL", value: "hsl(262, 75%, 57%)", hint: "HEX → HSL", swatch: "#7B3FE4" },
    ]);
    expect(instantAnswers("rgb(146, 117, 232)").map((item) => item.value)).toEqual(["#9275E8", "hsl(255, 71%, 68%)"]);
    expect(first("hsl(0, 100%, 50%)")).toBe("#FF0000");
    expect(first("hsl(120 100% 25%)")).toBe("#008000");
    expect(first("#fff")).toBe("rgb(255, 255, 255)");
    expect(first("RGB(0 0 0)")).toBe("#000000");
  });

  it.each(["#12", "#12345", "#ggg", "rgb(256, 0, 0)", "rgb(1, 2)", "hsl(400, 10%, 10%)", "hsl(10, 101%, 10%)", "#1 priorytet"])(
    "%s is not a color",
    (text) => expect(instantAnswers(text)).toEqual([])
  );
});
