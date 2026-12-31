import { describe, expect, it } from "vitest";
import { findByName, parseSlash, parseTimer, suggestSlash } from "./slashCommands";

const context = {
  scenes: ["Tryb nauki", "Praca"],
  plugins: [{ id: "git-pulse", name: "Git Pulse", tools: [{ name: "pulse", title: "Stan repozytoriów" }] }],
};

describe("parseTimer", () => {
  it.each([
    ["10m herbata", 600, "herbata"],
    ["1h30m", 5400, ""],
    ["1 godz 5 min zupa na 2 osoby", 3900, "zupa na 2 osoby"],
    ["5:30 jajka", 330, "jajka"],
    ["25", 1500, ""],
    ["1,5h", 5400, ""],
    ["90 s", 90, ""],
  ])("reads %s", (text, seconds, label) => {
    expect(parseTimer(text)).toEqual({ seconds, label });
  });

  it.each(["", "herbata", "0", "0m", "25h", "10mleko"])("refuses %s", (text) => {
    expect(parseTimer(text)).toBeNull();
  });
});

describe("parseSlash", () => {
  it("ignores ordinary text", () => {
    expect(parseSlash("ile to 5/2")).toBeNull();
  });

  it("turns timers and the report into sentences for the ordinary router", () => {
    expect(parseSlash("/timer 1h30m")).toEqual({ type: "command", command: "ustaw timer na 1 godz 30 min" });
    expect(parseSlash("/timer 10m herbata")).toEqual({
      type: "command",
      command: "ustaw timer na 10 min: herbata",
    });
    expect(parseSlash(" /BRIEF ")).toEqual({ type: "command", command: "szybki raport" });
  });

  it("reads voice, style, scene and plugin arguments, also with Polish letters and shortened", () => {
    expect(parseSlash("/voice Radio")).toEqual({ type: "voice", effect: "radio" });
    expect(parseSlash("/style krótki")).toEqual({ type: "style", style: "short" });
    expect(parseSlash("/style szczeg")).toEqual({ type: "style", style: "detailed" });
    expect(parseSlash("/run Tryb nauki")).toEqual({ type: "run", name: "Tryb nauki" });
    expect(parseSlash("/plugin git-pulse pulse")).toEqual({ type: "plugin", id: "git-pulse", tool: "pulse" });
    expect(parseSlash("/plugin git-pulse")).toEqual({ type: "plugin", id: "git-pulse" });
  });

  it.each(["/timer", "/voice", "/voice ork", "/style", "/run", "/plugin", "/nieznana", "/"])(
    "explains what is wrong with %s",
    (text) => {
      expect(parseSlash(text)?.type).toBe("error");
    }
  );
});

describe("suggestSlash", () => {
  it("parses new Stage 2 slash commands (/pick, /note, /rubberduck, /roast-code, /decide, /persona)", () => {
    expect(parseSlash("/pick")).toEqual({ type: "pick" });
    expect(parseSlash("/karteczka kup mleko")).toEqual({ type: "scratchpad", text: "kup mleko" });
    expect(parseSlash("/rubberduck pętla się nie kończy")).toEqual({
      type: "rubberduck",
      text: "pętla się nie kończy",
    });
    expect(parseSlash("/roast-code const x = 1;")).toEqual({
      type: "roast-code",
      code: "const x = 1;",
    });
    expect(parseSlash("/decide React | Vue | Svelte")).toEqual({
      type: "decide",
      options: ["React", "Vue", "Svelte"],
    });
    expect(parseSlash("/persona senior")).toEqual({ type: "persona", persona: "senior_dev" });
    expect(parseSlash("/decide tylko jedna")?.type).toBe("error");
    expect(parseSlash("/persona nieznana")?.type).toBe("error");
  });

  it("lists all commands and narrows them down", () => {
    expect(suggestSlash("/", context)).toHaveLength(29);
    expect(suggestSlash("/cle", context)).toEqual([{ value: "/clear", hint: "Wyczyść czat z widoku", complete: true }]);
    expect(suggestSlash("/s", context).map((item) => item.value)).toEqual(["/space", "/style"]);
    expect(suggestSlash("/persona s", context)[0]).toMatchObject({ value: "/persona senior", complete: true });
    expect(suggestSlash("zwykły tekst", context)).toEqual([]);
  });

  it("completes effects, scenes, plugins and their actions", () => {
    expect(suggestSlash("/voice ro", context)[0]).toMatchObject({ value: "/voice robot", complete: true });
    expect(suggestSlash("/run nauk", context).map((item) => item.value)).toEqual(["/run Tryb nauki"]);
    expect(suggestSlash("/plugin git", context)[0].value).toBe("/plugin git-pulse");
    expect(suggestSlash("/plugin git-pulse ", context)[0].value).toBe("/plugin git-pulse pulse");
    expect(suggestSlash("/timer 10m ", context)).toEqual([]);
  });

  it("finds a name exactly before a longer one", () => {
    const items = [{ name: "Praca zdalna" }, { name: "Praca" }];
    expect(findByName(items, "praca")).toBe(items[1]);
    expect(findByName(items, "zdal")).toBe(items[0]);
    expect(findByName(items, "sen")).toBeUndefined();
  });
});
