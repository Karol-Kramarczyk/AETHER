import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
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

  it("renders chat bubble inside a HUD slot around the Orb with a single #9275E8 tactical SVG connector and reticle nodes", () => {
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
    expect(paths[0]).toHaveAttribute("stroke", "#9275E8");
    // Tactical reticle endpoints (origin + target diamonds) and elbow node
    expect(connector.querySelectorAll("polygon").length).toBeGreaterThanOrEqual(2);
    expect(connector.querySelectorAll("rect").length).toBeGreaterThanOrEqual(1);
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
    expect(taskConnector.querySelector("path")).toHaveAttribute("stroke", "#9275E8");
    expect(chatConnector.querySelector("path")).toHaveAttribute("stroke", "#9275E8");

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

  it("renders chamfered tactical Heavy Brain toggle and docks pluginFactoryTile only when provided", () => {
    const onToggle = vi.fn();
    render(
      <OrbHudStage
        orb={<div data-testid="mock-orb">Orb</div>}
        heavyBrainEnabled={true}
        heavyBrainAvailable={true}
        onToggleHeavyBrain={onToggle}
        pluginFactoryTile={<div data-testid="mock-factory-card">Pending Plugin</div>}
      />
    );

    const toggle = screen.getByTestId("heavy-brain-toggle");
    expect(toggle.className).toContain("aether-cut-sm");
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(toggle).toHaveTextContent("ON");

    const factorySlot = screen.getByTestId("orb-hud-plugin-factory-slot");
    expect(within(factorySlot).getByTestId("mock-factory-card")).toBeInTheDocument();
  });
});

describe("AetherOrb tactical scanner choreography", () => {
  it("renders tactical SVG scanner rings, reticle ticks, and state-reactive telemetry across idle, listening, thinking, Heavy Brain, and error states", () => {
    const { container, rerender } = render(<AetherOrb state="idle" label="Gotowy" />);

    expect(container.querySelector("[data-orb-state='idle']")).toBeInTheDocument();
    expect(container.querySelector("[data-heavy-brain='inactive']")).toBeInTheDocument();
    expect(screen.getByTestId("orb-tactical-svg")).toBeInTheDocument();
    expect(screen.getByTestId("orb-reticle-ticks")).toBeInTheDocument();
    expect(screen.getByTestId("orb-scanner-ring")).toHaveClass("aether-orb-scanner-slow");
    expect(screen.getByTestId("orb-radar-arc")).toBeInTheDocument();
    expect(screen.getByTestId("orb-telemetry-code")).toHaveTextContent("STANDBY");
    expect(screen.queryByTestId("orb-heavy-brain-halo")).not.toBeInTheDocument();
    expect(screen.queryByTestId("orb-error-reticle")).not.toBeInTheDocument();

    // Listening state activates kinetic scanner ring + counter radar arc
    rerender(<AetherOrb state="listening" label="Nasłuchuję..." />);
    expect(container.querySelector("[data-orb-state='listening']")).toBeInTheDocument();
    expect(screen.getByTestId("orb-scanner-ring")).toHaveClass("aether-orb-thinking-ring");
    expect(screen.getByTestId("orb-radar-arc")).toHaveClass("aether-orb-counter-ring");
    expect(screen.getByTestId("orb-telemetry-code")).toHaveTextContent("AUDIO LOCK");

    // Thinking state
    rerender(<AetherOrb state="thinking" label="Analizowanie..." />);
    expect(container.querySelector("[data-orb-state='thinking']")).toBeInTheDocument();
    expect(screen.getByTestId("orb-scanner-ring")).toHaveClass("aether-orb-thinking-ring");
    expect(screen.getByTestId("orb-telemetry-code")).toHaveTextContent("ANALYZING");

    // Heavy Brain overdrive armed on idle
    rerender(<AetherOrb state="idle" label="Gotowy" heavyBrainActive={true} />);
    expect(container.querySelector("[data-heavy-brain='active']")).toBeInTheDocument();
    expect(screen.getByTestId("orb-heavy-brain-halo")).toHaveClass("aether-orb-overdrive");
    expect(screen.getByTestId("orb-scanner-ring")).toHaveClass("aether-orb-thinking-ring");
    expect(screen.getByTestId("orb-telemetry-code")).toHaveTextContent("OVERDRIVE");

    // Error state renders sharp crimson tactical alert reticle
    rerender(<AetherOrb state="error" label="Błąd systemu" />);
    expect(container.querySelector("[data-orb-state='error']")).toBeInTheDocument();
    expect(screen.getByTestId("orb-error-reticle")).toHaveAttribute("stroke", "#E05A6D");
    expect(screen.getByTestId("orb-telemetry-code")).toHaveTextContent("ALERT");
  });
});

