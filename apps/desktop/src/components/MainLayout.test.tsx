import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PluginRecord } from "../types/system";
import { AppHeader } from "./AppHeader";
import { NavRail } from "./NavRail";
import { OrbDock } from "./OrbDock";

const plugin = (id: string, enabled = false) => ({ id, enabled }) as PluginRecord;

describe("NavRail", () => {
  const status = { label: "XTTS CUDA", tone: "ok" as const, title: "Lokalny klon" };

  it("counts the catalogue without the older samples and names the enabled ones in the tooltip", () => {
    const onNavigate = vi.fn();
    const plugins = [plugin("git-pulse", true), plugin("qr-barcode-lab"), plugin("text-utils")];
    const { rerender } = render(<NavRail view="assistant" plugins={plugins} status={status} onNavigate={onNavigate} />);
    expect(screen.getByTestId("plugins-badge")).toHaveTextContent(/^2$/);
    const tab = screen.getByRole("button", { name: "Wtyczki" });
    expect(tab).toHaveAttribute("title", "Dostępne wtyczki: 2 (i starsze: 1) · włączone: 1");
    fireEvent.click(tab);
    expect(onNavigate).toHaveBeenCalledWith("plugins");
    expect(screen.getByRole("button", { name: "Czat" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByTestId("rail-status")).toHaveTextContent("XTTS CUDA");
    rerender(<NavRail view="plugins" plugins={null} status={status} onNavigate={onNavigate} />);
    expect(screen.queryByTestId("plugins-badge")).not.toBeInTheDocument();
  });

  it("shows installed and enabled extension counts when store summary is provided", () => {
    const onNavigate = vi.fn();
    render(
      <NavRail
        view="assistant"
        plugins={[plugin("git-pulse", true)]}
        installedExtensionsCount={3}
        enabledExtensionsCount={2}
        status={status}
        onNavigate={onNavigate}
      />
    );
    expect(screen.getByTestId("plugins-badge")).toHaveTextContent(/^3$/);
    expect(screen.getByRole("button", { name: "Wtyczki" })).toHaveAttribute(
      "title",
      "Zainstalowane rozszerzenia: 3 · włączone: 3"
    );
  });
});

describe("AppHeader", () => {
  it("switches the eyes and Do Not Disturb, and offers the Orb only when it has no column", () => {
    const run = { onNavigate: vi.fn(), onOpenPalette: vi.fn(), onFloatingOrb: vi.fn(), onToggleEyes: vi.fn(), onToggleDnd: vi.fn() };
    const dnd = { active: true, manual: true, rule: null };
    const { rerender } = render(<AppHeader view="assistant" dnd={dnd} eyesEnabled {...run} />);
    expect(screen.getByTestId("workspace-title")).toHaveTextContent("AETHER Czat");
    fireEvent.click(screen.getByRole("button", { name: "Oczy Orba", pressed: true }));
    fireEvent.click(screen.getByRole("button", { name: "Nie przeszkadzać", pressed: true }));
    expect(run.onToggleEyes).toHaveBeenCalledTimes(1);
    expect(run.onToggleDnd).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("orb-dock-toggle")).not.toBeInTheDocument();
    const onToggleOrb = vi.fn();
    rerender(<AppHeader view="assistant" dnd={dnd} eyesEnabled {...run} onToggleOrb={onToggleOrb} />);
    fireEvent.click(screen.getByTestId("orb-dock-toggle"));
    expect(onToggleOrb).toHaveBeenCalledTimes(1);
  });
});

describe("OrbDock", () => {
  afterEach(() => void vi.useRealTimers());
  const base = { side: "right" as const, state: "idle" as const, label: "Gotowy", rings: () => null, eyes: {}, pills: [], onCancelTimer: vi.fn(), playing: null, bar: { history: [], actions: [], onSubmit: vi.fn() }, onOpenChat: vi.fn() };

  it("counts down the nearest timer in a pill that can cancel it", () => {
    vi.useFakeTimers({ now: 1_000_000_000 });
    const now = Date.now() / 1000;
    const timer = { id: "t", kind: "timer" as const, text: "Herbata", created_at: now, due_at: now + 90, status: "active", late: false };
    const onCancelTimer = vi.fn();
    const { rerender } = render(<OrbDock {...base} timers={[timer]} onCancelTimer={onCancelTimer} />);
    expect(screen.getByTestId("micro-pill")).toHaveTextContent("Herbata01:30");
    act(() => void vi.advanceTimersByTime(1000));
    expect(screen.getByTestId("micro-pill")).toHaveTextContent("Herbata01:29");
    fireEvent.click(screen.getByRole("button", { name: "Anuluj odliczanie: Herbata" }));
    expect(onCancelTimer).toHaveBeenCalledWith("t");
    // A reminder for tomorrow is not news yet.
    rerender(<OrbDock {...base} timers={[{ ...timer, due_at: now + 86_400 }]} />);
    expect(screen.queryByTestId("micro-pill")).not.toBeInTheDocument();
  });

  it("runs quick actions, mirrors its pills on the left and closes as a drawer with Esc or a click outside", () => {
    const run = vi.fn();
    const onClose = vi.fn();
    const pills = [{ id: "a", tone: "info" as const, text: "Trening" }];
    const view = (props: Partial<Parameters<typeof OrbDock>[0]>) => (
      <OrbDock {...base} pills={pills} bar={{ ...base.bar, actions: [{ label: "Tekst z ekranu", icon: null, run }, { label: "Ukryta", icon: null, run, hidden: true }] }} {...props} />
    );
    const { rerender } = render(view({}));
    expect(screen.getByTestId("micro-pill")).toHaveClass("aether-slide-right");
    fireEvent.click(screen.getByTestId("dock-orb"));
    fireEvent.click(within(screen.getByRole("toolbar")).getByRole("button"));
    expect(run).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("orb-dock-bar")).not.toBeInTheDocument();
    expect(screen.queryByTestId("orb-dock-scrim")).not.toBeInTheDocument();
    rerender(view({ side: "left", onClose }));
    expect(screen.getByTestId("orb-dock")).toHaveAttribute("data-side", "left");
    expect(screen.getByTestId("micro-pill")).toHaveClass("aether-slide-left");
    fireEvent.click(screen.getByTestId("orb-dock-scrim"));
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
