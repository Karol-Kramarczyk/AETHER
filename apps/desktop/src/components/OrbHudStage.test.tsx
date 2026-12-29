import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AetherOrb } from "./AetherOrb";
import { OrbHudStage } from "./OrbHudStage";

describe("OrbHudStage", () => {
  it("renders idle state with only central Orb and no SVG connectors", () => {
    render(<OrbHudStage orb={<div data-testid="mock-orb">Orb</div>} />);

    const stage = screen.getByTestId("orb-hud-stage");
    expect(stage).toHaveAttribute("data-hud-slot", "idle");
    expect(stage).toHaveAttribute("data-task-slot", "none");
    expect(stage).toHaveAttribute("data-chat-slot", "none");
    expect(within(stage).getByTestId("mock-orb")).toBeInTheDocument();
    expect(screen.queryByTestId("orb-task-connector")).not.toBeInTheDocument();
    expect(screen.queryByTestId("orb-chat-connector")).not.toBeInTheDocument();
    expect(screen.queryByTestId("orb-hud-plugin-factory-slot")).not.toBeInTheDocument();
  });

  it("renders chat bubble inside a HUD slot around the Orb with a single accent SVG connector and two end points", () => {
    render(
      <OrbHudStage
        orb={<div data-testid="mock-orb">Orb</div>}
        chatKey="chat-1"
        initialChatSlot="top-left"
        chatTile={<div data-testid="mock-chat-bubble">Cześć z lokalnego modelu!</div>}
      />
    );

    const stage = screen.getByTestId("orb-hud-stage");
    expect(stage).toHaveAttribute("data-hud-slot", "top-left");
    expect(stage).toHaveAttribute("data-chat-slot", "top-left");
    expect(stage).toHaveAttribute("data-task-slot", "none");

    const chatSlot = within(stage).getByTestId("orb-hud-chat-slot");
    expect(chatSlot).toHaveAttribute("data-slot", "top-left");
    expect(within(chatSlot).getByTestId("mock-chat-bubble")).toBeInTheDocument();

    const connector = within(stage).getByTestId("orb-chat-connector");
    expect(connector).toHaveAttribute("data-slot", "top-left");
    const paths = connector.querySelectorAll("path");
    expect(paths).toHaveLength(1);
    expect(paths[0]).toHaveAttribute("stroke", "var(--color-accent-soft)");
    // One dot at each end of the connector.
    expect(connector.querySelectorAll("circle")).toHaveLength(2);
    expect(screen.queryByTestId("orb-task-connector")).not.toBeInTheDocument();
  });

  it("places task tile and chat bubble on non-overlapping opposite wings when both are active", () => {
    render(
      <OrbHudStage
        orb={<div data-testid="mock-orb">Orb</div>}
        taskId="task-1"
        initialSlot="top-right"
        taskTile={<div data-testid="mock-task-tile">Zadanie</div>}
        chatKey="chat-1"
        initialChatSlot="bottom-right"
        chatTile={<div data-testid="mock-chat-bubble">Rozmowa</div>}
      />
    );

    const stage = screen.getByTestId("orb-hud-stage");
    const taskSlot = stage.getAttribute("data-task-slot");
    const chatSlot = stage.getAttribute("data-chat-slot");

    expect(taskSlot).toBe("top-right");
    // Because both requested the right wing, chat must resolve to an opposite (left) wing slot.
    expect(["top-left", "bottom-left"]).toContain(chatSlot);

    const taskConnector = within(stage).getByTestId("orb-task-connector");
    const chatConnector = within(stage).getByTestId("orb-chat-connector");
    expect(taskConnector.querySelector("path")).toHaveAttribute("stroke", "var(--color-accent-soft)");
    expect(chatConnector.querySelector("path")).toHaveAttribute("stroke", "var(--color-accent-soft)");

    expect(within(stage).getByTestId("mock-task-tile")).toBeInTheDocument();
    expect(within(stage).getByTestId("mock-chat-bubble")).toBeInTheDocument();
  });

  it("keeps chat slot stable across streaming content updates for the same chatKey", () => {
    const { rerender } = render(
      <OrbHudStage
        orb={<div data-testid="mock-orb">Orb</div>}
        chatKey="chat-stream-1"
        chatTile={<div data-testid="mock-chat-bubble">Token 1</div>}
      />
    );

    const initialSlot = screen.getByTestId("orb-hud-stage").getAttribute("data-chat-slot");
    expect(["top-left", "top-right", "bottom-left", "bottom-right"]).toContain(initialSlot);

    rerender(
      <OrbHudStage
        orb={<div data-testid="mock-orb">Orb</div>}
        chatKey="chat-stream-1"
        chatTile={<div data-testid="mock-chat-bubble">Token 1 Token 2</div>}
      />
    );

    expect(screen.getByTestId("orb-hud-stage").getAttribute("data-chat-slot")).toBe(initialSlot);
    expect(screen.getByTestId("mock-chat-bubble")).toHaveTextContent("Token 1 Token 2");
  });

  it("docks pluginFactoryTile only when provided", () => {
    render(
      <OrbHudStage
        orb={<div data-testid="mock-orb">Orb</div>}
        pluginFactoryTile={<div data-testid="mock-factory-card">Pending Plugin</div>}
      />
    );

    const factorySlot = screen.getByTestId("orb-hud-plugin-factory-slot");
    expect(within(factorySlot).getByTestId("mock-factory-card")).toBeInTheDocument();
  });
});

describe("AetherOrb glass sphere", () => {
  it("exposes its state and label, and spins only while actively working", () => {
    const { container, rerender } = render(<AetherOrb state="idle" label="Gotowy" />);

    const cases = [
      { state: "idle", label: "Gotowy", spins: false },
      { state: "listening", label: "Nasłuchuję...", spins: true },
      { state: "thinking", label: "Analizowanie...", spins: true },
      { state: "error", label: "Błąd systemu", spins: false },
    ] as const;

    for (const { state, label, spins } of cases) {
      rerender(<AetherOrb state={state} label={label} />);
      expect(container.querySelector(`[data-orb-state='${state}']`)).toBeInTheDocument();
      expect(screen.getByRole("img")).toHaveAccessibleName(`Kula AETHER — stan: ${label}`);
      expect(screen.getByTestId("orb-status-label")).toHaveTextContent(label);
      expect(container.querySelectorAll(".animate-spin")).toHaveLength(spins ? 1 : 0);
    }
  });
});
