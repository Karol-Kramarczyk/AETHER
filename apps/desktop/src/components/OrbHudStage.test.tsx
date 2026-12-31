import { fireEvent, render, screen, within } from "@testing-library/react";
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
  it("exposes its state and label, and takes the look of the state", () => {
    const { container, rerender } = render(<AetherOrb state="idle" label="Gotowy" />);

    const cases = [
      { state: "idle", label: "Gotowy", look: "idle" },
      { state: "listening", label: "Nasłuchuję...", look: "listening" },
      { state: "thinking", label: "Analizowanie...", look: "thinking" },
      { state: "speaking", label: "Mówię...", look: "speaking" },
      { state: "awaiting_approval", label: "Czekam na zgodę", look: "consent" },
      { state: "error", label: "Błąd systemu", look: "blocked" },
    ] as const;

    for (const { state, label, look } of cases) {
      rerender(<AetherOrb state={state} label={label} />);
      expect(container.querySelector(`[data-orb-state='${state}']`)).toBeInTheDocument();
      expect(screen.getByRole("img")).toHaveAccessibleName(`Kula AETHER — stan: ${label}`);
      expect(screen.getByTestId("orb-geometry")).toHaveAttribute("data-orb-visual-state", look);
    }
  });

  it("wakes up under the cursor", () => {
    render(<AetherOrb state="idle" label="Gotowy" sleep />);
    const geometry = screen.getByTestId("orb-geometry");
    expect(geometry).toHaveAttribute("data-orb-visual-state", "sleep");
    fireEvent.pointerEnter(screen.getByRole("img").parentElement!);
    expect(geometry).toHaveAttribute("data-orb-visual-state", "idle");
    fireEvent.pointerLeave(screen.getByRole("img").parentElement!);
    expect(geometry).toHaveAttribute("data-orb-visual-state", "sleep");
  });
});
