import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { FloatingGlassOrb, type FloatingGlassOrbProps } from "./FloatingGlassOrb";

function renderOrb(overrides: Partial<FloatingGlassOrbProps> = {}) {
  const props: FloatingGlassOrbProps = {
    state: "idle",
    label: "Gotowy",
    currentTask: null,
    onSubmitCommand: vi.fn(),
    onExpandFullPanel: vi.fn(),
    onTriggerKillSwitch: vi.fn(),
    ...overrides,
  };
  const view = render(<FloatingGlassOrb {...props} />);
  return {
    props,
    update: (next: Partial<FloatingGlassOrbProps>) =>
      view.rerender(<FloatingGlassOrb {...props} {...next} />),
  };
}

const orb = () => screen.getByTestId("floating-glass-orb");
const popover = () => screen.queryByTestId("floating-orb-popover");

function press(x = 50) {
  fireEvent.pointerDown(orb(), { pointerId: 1, clientX: 50, clientY: 50 });
  if (x !== 50) {
    fireEvent.pointerMove(orb(), { pointerId: 1, clientX: x, clientY: 50 });
  }
  fireEvent.pointerUp(orb(), { pointerId: 1, clientX: x, clientY: 50 });
}

beforeAll(() => {
  // jsdom has no PointerEvent, so without this clientX and pointerId would be undefined.
  if (typeof window.PointerEvent === "undefined") {
    class TestPointerEvent extends MouseEvent {
      readonly pointerId: number;
      constructor(type: string, init: PointerEventInit = {}) {
        super(type, init);
        this.pointerId = init.pointerId ?? 0;
      }
    }
    Object.defineProperty(window, "PointerEvent", { value: TestPointerEvent, configurable: true });
  }
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete window.__TAURI_INTERNALS__;
});

describe("FloatingGlassOrb interactions", () => {
  it("treats a small jitter as a click but a real move as a drag", () => {
    renderOrb();
    press(90);
    expect(popover()).not.toBeInTheDocument();
    press(53);
    expect(popover()).toBeInTheDocument();
  });

  it("toggles the command bar on separate clicks and ignores the second half of a double click", () => {
    const now = vi.spyOn(performance, "now");
    renderOrb();
    now.mockReturnValue(1000);
    press();
    now.mockReturnValue(1100);
    press();
    expect(popover()).toBeInTheDocument();
    now.mockReturnValue(3000);
    press();
    expect(popover()).not.toBeInTheDocument();
  });

  it("opens the full panel on a native double click even without a dblclick event", () => {
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      disconnect() {}
    });
    window.__TAURI_INTERNALS__ = { invoke: vi.fn().mockResolvedValue(null) };
    const now = vi.spyOn(performance, "now");
    const { props } = renderOrb();
    now.mockReturnValue(1000);
    press();
    expect(props.onExpandFullPanel).not.toHaveBeenCalled();
    now.mockReturnValue(1200);
    press();
    expect(props.onExpandFullPanel).toHaveBeenCalledTimes(1);
  });

  it("collapses on Esc and when the window loses focus", () => {
    renderOrb();
    press();
    expect(screen.getByTestId("floating-command-input")).toHaveFocus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(popover()).not.toBeInTheDocument();

    fireEvent.contextMenu(orb());
    expect(screen.getByTestId("floating-orb-menu")).toBeInTheDocument();
    fireEvent.blur(window);
    expect(popover()).not.toBeInTheDocument();
  });

  it("toggles the command bar from the global shortcut signal", () => {
    const { update } = renderOrb();
    update({ commandBarSignal: 1 });
    expect(popover()).toBeInTheDocument();
    update({ commandBarSignal: 2 });
    expect(popover()).not.toBeInTheDocument();
  });

  it("runs context menu actions and collapses", () => {
    const onDescribeScreen = vi.fn();
    renderOrb({ onDescribeScreen });
    fireEvent.contextMenu(orb());
    expect(screen.getByRole("menuitem", { name: "Akcje ze schowka" })).toBeDisabled();
    fireEvent.click(screen.getByRole("menuitem", { name: /Opisz ekran/ }));
    expect(onDescribeScreen).toHaveBeenCalledTimes(1);
    expect(popover()).not.toBeInTheDocument();
  });

  it("dims only while resting and not hovered", () => {
    const { update } = renderOrb();
    const sphere = screen.getByTestId("floating-orb-sphere");
    expect(sphere).toHaveStyle({ opacity: "0.78" });
    fireEvent.pointerEnter(orb());
    expect(sphere).toHaveStyle({ opacity: "1" });
    fireEvent.pointerLeave(orb());
    update({ state: "thinking" });
    expect(sphere).toHaveStyle({ opacity: "1" });
  });
});
