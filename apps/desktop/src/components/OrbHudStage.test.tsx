import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AetherOrb } from "./AetherOrb";
import { OrbHudStage } from "./OrbHudStage";

describe("OrbHudStage", () => {
  it("greets only while there is no task or conversation", () => {
    const { rerender } = render(<OrbHudStage greeting={<p>Dzień dobry</p>} />);
    const stage = screen.getByTestId("orb-hud-stage");
    expect(stage).toHaveAttribute("data-content", "idle");
    expect(within(stage).getByText("Dzień dobry")).toBeInTheDocument();
    expect(stage.querySelector("svg")).toBeNull();

    rerender(<OrbHudStage greeting={<p>Dzień dobry</p>} chatTile={<p>Rozmowa</p>} />);
    expect(stage).toHaveAttribute("data-content", "chat");
    expect(screen.queryByText("Dzień dobry")).not.toBeInTheDocument();
    expect(within(screen.getByTestId("orb-hud-chat-slot")).getByText("Rozmowa")).toBeInTheDocument();

    rerender(<OrbHudStage taskTile={<p>Zadanie</p>} />);
    expect(stage).toHaveAttribute("data-content", "task");
    expect(screen.queryByTestId("orb-hud-chat-slot")).not.toBeInTheDocument();
  });

  it("docks pluginFactoryTile only when provided", () => {
    render(<OrbHudStage pluginFactoryTile={<div data-testid="mock-factory-card">Pending Plugin</div>} />);
    const factorySlot = screen.getByTestId("orb-hud-plugin-factory-slot");
    expect(within(factorySlot).getByTestId("mock-factory-card")).toBeInTheDocument();
  });
});

describe("AetherOrb", () => {
  it("exposes its state and label, and moves only as much as the state needs", () => {
    const { container, rerender } = render(<AetherOrb state="idle" label="Gotowy" />);

    const cases = [
      { state: "idle", label: "Gotowy", motion: "idle" },
      { state: "listening", label: "Nasłuchuję...", motion: "listening" },
      { state: "thinking", label: "Analizowanie...", motion: "working" },
      { state: "speaking", label: "Mówię...", motion: "speaking" },
      { state: "error", label: "Błąd systemu", motion: "still" },
    ] as const;

    for (const { state, label, motion } of cases) {
      rerender(<AetherOrb state={state} label={label} />);
      expect(container.querySelector(`[data-orb-state='${state}']`)).toBeInTheDocument();
      expect(screen.getByRole("img")).toHaveAccessibleName(`Kula AETHER — stan: ${label}`);
      expect(screen.getByTestId("orb-geometry")).toHaveAttribute("data-orb-motion", motion);
    }
  });
});
