import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SETTINGS_TABS, SettingsSidebar } from "./SettingsSidebar";

describe("SettingsSidebar", () => {
  it("shows all nine categories, marks the active one and reports module health", () => {
    render(
      <SettingsSidebar active="voice" health={{ ai: "warn", voice: "ok" }} onSelect={vi.fn()} />
    );
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      "Ogólne i Orb",
      "AI / Gemini",
      "Głos i Audio",
      "Wzrok i AR",
      "Automatyzacje",
      "Pamięć i Playbooki",
      "Uprawnienia",
      "Wtyczki",
      "Diagnostyka",
    ]);
    expect(tabs.filter((tab) => tab.getAttribute("aria-selected") === "true")).toEqual([
      screen.getByTestId("settings-tab-voice"),
    ]);
    expect(screen.getByTestId("settings-tab-ai").querySelector("[data-health='warn']")).toBeTruthy();
    expect(screen.getByTestId("settings-tab-voice").querySelector("[data-health='ok']")).toBeTruthy();
  });

  it("selects by click and by arrow keys, wrapping around the ends", () => {
    const onSelect = vi.fn();
    render(<SettingsSidebar active="general" health={{}} onSelect={onSelect} />);
    fireEvent.click(screen.getByTestId("settings-tab-plugins"));
    fireEvent.keyDown(screen.getByRole("tablist"), { key: "ArrowDown" });
    fireEvent.keyDown(screen.getByRole("tablist"), { key: "ArrowUp" });
    expect(onSelect.mock.calls.map(([tab]) => tab)).toEqual([
      "plugins",
      "ai",
      SETTINGS_TABS[SETTINGS_TABS.length - 1].id,
    ]);
  });
});
