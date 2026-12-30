import { describe, expect, it } from "vitest";
import { DEFAULT_COMMANDS, demoRequest, parseDemoTrigger } from "./demoTrigger";

describe("hidden trigger", () => {
  it.each([
    ["Sprawdź komputer i zrób raport /demo", "Sprawdź komputer i zrób raport", "full"],
    ["Sprawdź komputer /demo --fast i zrób raport", "Sprawdź komputer i zrób raport", "fast"],
    ["/showcase --interactive Sprawdź projekt", "Sprawdź projekt", "interactive"],
    ["Zrób raport /DEMO.", "Zrób raport.", "full"],
    ["Pierwsza linia\nDruga linia /demo --interactive --fast", "Pierwsza linia\nDruga linia", "interactive"],
  ])("cuts the token out of %j", (text, command, mode) => {
    expect(parseDemoTrigger(text)).toEqual({ command, mode });
  });

  it.each(["Otwórz C:/projekty/demo", "https://example.com/demo", "/demografia Polski", "zrób demo", "npm test --fast"])(
    "leaves %j alone",
    (text) => expect(parseDemoTrigger(text)).toBeNull()
  );

  it("gives an ordinary command when only the trigger was typed", () => {
    for (const text of ["/demo", "  /demo --fast ", "/showcase."]) {
      expect(parseDemoTrigger(text)?.command).toBe(DEFAULT_COMMANDS.pl);
    }
    expect(demoRequest("", "full").command).toBe(DEFAULT_COMMANDS.pl);
  });
});
