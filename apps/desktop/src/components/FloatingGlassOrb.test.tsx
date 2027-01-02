import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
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
const bar = () => screen.queryByTestId("quick-command-bar");
const wait = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

function press(x = 50, shiftKey = false) {
  fireEvent.pointerDown(orb(), { pointerId: 1, clientX: 50, clientY: 50 });
  if (x !== 50) {
    fireEvent.pointerMove(orb(), { pointerId: 1, clientX: x, clientY: 50 });
  }
  fireEvent.pointerUp(orb(), { pointerId: 1, clientX: x, clientY: 50, shiftKey });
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

beforeEach(() => void vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete window.__TAURI_INTERNALS__;
});

describe("FloatingGlassOrb interactions", () => {
  it("only wakes the eyes on hover: no bar and no other size", () => {
    renderOrb();
    const size = screen.getByTestId("floating-orb-sphere").className;
    fireEvent.pointerEnter(orb());
    wait(3000);
    expect(bar()).not.toBeInTheDocument();
    expect(popover()).not.toBeInTheDocument();
    expect(screen.getByTestId("floating-orb-sphere").className).toBe(size);
  });

  it("opens the two-row bar with a focused field above five icons, and treats a move over 5 px as a drag", () => {
    const run = vi.fn();
    renderOrb({ onVoiceNote: run, onReadScreenText: run, onOpenPalette: run, onOpenPlugins: run, onOpenSettings: run });
    press(90);
    wait(1000);
    expect(bar()).not.toBeInTheDocument();
    press(53);
    expect(bar()).not.toBeInTheDocument(); // a second click may still come
    wait(240);
    const input = screen.getByTestId("quick-command-input");
    expect(input).toHaveFocus();
    const icons = within(bar()!).getByRole("toolbar");
    expect(input.compareDocumentPosition(icons) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(icons).getAllByRole("button").map((button) => button.getAttribute("aria-label"))).toEqual([
      "Notatka głosowa", "Tekst z ekranu", "Szukaj (Ctrl+K)", "Wtyczki", "Ustawienia",
    ]);
    press();
    wait(240);
    expect(bar()).not.toBeInTheDocument();
  });

  it("opens the full window on a double click without ever showing the bar", () => {
    const { props } = renderOrb();
    press();
    wait(120);
    press();
    fireEvent.doubleClick(orb());
    expect(bar()).not.toBeInTheDocument();
    wait(1000);
    expect(bar()).not.toBeInTheDocument();
    expect(props.onExpandFullPanel).toHaveBeenCalledTimes(1);
  });

  it("is poked by Shift+click and opens nothing", () => {
    const onBoop = vi.fn();
    const { props, update } = renderOrb({ onBoop });
    press(50, true);
    press(50, true);
    wait(1000);
    expect(onBoop).toHaveBeenCalledTimes(2);
    expect(bar()).not.toBeInTheDocument();
    expect(props.onExpandFullPanel).not.toHaveBeenCalled();
    update({ feeling: "boop" });
    expect(screen.getByTestId("orb-eyes")).toHaveAttribute("data-mood", "happy");
    update({ feeling: "surprised" });
    expect(screen.getByTestId("orb-eyes")).toHaveAttribute("data-mood", "surprised");
  });

  it("closes on Esc, on a click outside and when the window loses focus", () => {
    renderOrb();
    for (const close of [
      () => fireEvent.keyDown(window, { key: "Escape" }),
      () => fireEvent.pointerDown(screen.getByTestId("floating-glass-orb-container")),
      () => fireEvent.blur(window),
    ]) {
      press();
      wait(400);
      expect(bar()).toBeInTheDocument();
      close();
      expect(bar()).not.toBeInTheDocument();
      wait(400);
    }
    fireEvent.contextMenu(orb());
    expect(screen.getByTestId("floating-orb-menu")).toBeInTheDocument();
    fireEvent.blur(window);
    expect(popover()).not.toBeInTheDocument();
  });

  it("offers the cube trainer in the menu only when its extension is installed", () => {
    const onOpenTrainer = vi.fn();
    const { update } = renderOrb();
    fireEvent.contextMenu(orb());
    expect(screen.queryByTestId("orb-menu-trainer")).not.toBeInTheDocument();
    update({ onOpenTrainer });
    fireEvent.click(screen.getByTestId("orb-menu-trainer"));
    expect(onOpenTrainer).toHaveBeenCalledTimes(1);
    expect(popover()).not.toBeInTheDocument();
  });

  it("sends the text, closes the bar and turns the button into Stop while AETHER speaks", () => {
    const onStop = vi.fn();
    const { props, update } = renderOrb();
    press();
    wait(240);
    const input = screen.getByTestId("quick-command-input");
    fireEvent.change(input, { target: { value: " Cześć " } });
    fireEvent.submit(input.closest("form")!);
    expect(props.onSubmitCommand).toHaveBeenCalledWith("Cześć");
    expect(bar()).not.toBeInTheDocument();
    update({ onStop });
    wait(400);
    press();
    wait(240);
    fireEvent.click(screen.getByRole("button", { name: "Zatrzymaj" }));
    expect(onStop).toHaveBeenCalledTimes(1);
  });

  it("toggles the command bar from the global shortcut signal", () => {
    const { update } = renderOrb();
    update({ commandBarSignal: 1 });
    expect(popover()).toBeInTheDocument();
    update({ commandBarSignal: 2 });
    expect(popover()).not.toBeInTheDocument();
  });

  it("runs context menu actions and collapses", () => {
    const onReadScreenText = vi.fn();
    renderOrb({ onReadScreenText });
    fireEvent.contextMenu(orb());
    expect(screen.getByRole("menuitem", { name: /Schowek/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("menuitem", { name: /Offline OCR/ }));
    expect(onReadScreenText).toHaveBeenCalledTimes(1);
    expect(popover()).not.toBeInTheDocument();
  });

  it("shows one micro-pill, keeps the rest behind +N and drops an error by itself", () => {
    vi.useFakeTimers();
    try {
      renderOrb({
        errorMessage: "Brak sieci",
        notices: [
          { id: "a", tone: "info", text: "Herbata" },
          { id: "b", tone: "warn", text: "Mało miejsca" },
        ],
      });
      expect(screen.getAllByTestId("micro-pill")).toHaveLength(1);
      expect(screen.getByTestId("micro-pill")).toHaveTextContent("Herbata");
      expect(screen.getByTestId("micro-pill-more")).toHaveTextContent("+2");
      act(() => void vi.advanceTimersByTime(6100));
      expect(screen.getByTestId("micro-pill-more")).toHaveTextContent("+1");
      fireEvent.click(screen.getByTestId("micro-pill-more"));
      expect(screen.getByTestId("micro-pill-list")).toHaveTextContent("Mało miejsca");
      expect(screen.queryByTestId("micro-pill")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("has no eyes when they are switched off", () => {
    const { update } = renderOrb();
    expect(screen.getByTestId("orb-eyes")).toHaveAttribute("data-mood", "calm");
    update({ eyesEnabled: false });
    expect(screen.queryByTestId("orb-eyes")).not.toBeInTheDocument();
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

  it("renders rounded obsidian hexagon geometry across idle, listening, speaking and muted (MIC MUTED) states without storage writes", () => {
    const localSpy = vi.spyOn(Storage.prototype, "setItem");
    const { update } = renderOrb({ state: "idle", label: "Czuwanie" });

    const geom = () => screen.getByTestId("orb-geometry");
    expect(geom()).toHaveAttribute("data-orb-shape", "hexagon");
    expect(geom()).toHaveAttribute("data-orb-visual-state", "idle");
    expect(screen.getByTestId("orb-hex-body")).toBeInTheDocument();
    expect(screen.queryByTestId("orb-mute-slash")).not.toBeInTheDocument();

    update({ state: "listening", label: "Nasłuchiwanie" });
    expect(geom()).toHaveAttribute("data-orb-visual-state", "listening");
    expect(screen.getByTestId("orb-listening-halo")).toBeInTheDocument();

    update({ state: "speaking", label: "Mówienie" });
    expect(geom()).toHaveAttribute("data-orb-visual-state", "speaking");
    expect(screen.getByTestId("orb-speaking-wave")).toBeInTheDocument();

    update({
      state: "idle",
      label: "Wyciszony",
      microphone: { muted: true, hardware: true, device: null, message: "Mikrofon wyciszony.", note: null },
    });
    expect(geom()).toHaveAttribute("data-orb-visual-state", "muted");
    expect(geom()).toHaveAttribute("data-orb-muted", "true");
    expect(screen.getByTestId("orb-mute-slash")).toBeInTheDocument();
    expect(screen.getByText("MIC MUTED")).toBeInTheDocument();

    expect(localSpy).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    localSpy.mockRestore();
  });
});

describe("the seven looks of the floating Orb", () => {
  const MUTED = { muted: true, hardware: true, device: null, message: "Mikrofon wyciszony.", note: null };
  const geometry = () => screen.getByTestId("orb-geometry");
  const look = () => geometry().dataset.orbVisualState;
  const mood = () => screen.getByTestId("orb-eyes").dataset.mood;
  const tone = () => screen.getByTestId("orb-rim").dataset.tone;
  const badges = () => [...geometry().querySelectorAll<HTMLElement>(".orb-badge[data-on]")].map((el) => el.dataset.badge);

  it("T1 thinking: one light on the rim, a glance aside and no atomic rings inside", () => {
    renderOrb({ state: "thinking" });
    expect([look(), mood(), tone(), badges()]).toEqual(["thinking", "think", "violet", []]);
    const strokes = screen.getByTestId("orb-comet").querySelectorAll("path");
    expect(strokes.length).toBeGreaterThan(0);
    // Every stroke of the light runs along the same path as the rim, so the inside of the hexagon stays clean.
    const rim = screen.getByTestId("orb-rim").querySelector("path")!.getAttribute("d");
    strokes.forEach((path) => {
      expect(path).toHaveAttribute("d", rim);
      expect(path).toHaveAttribute("pathLength", "100");
    });
    expect(geometry().querySelectorAll("ellipse:not(.eye-glow)")).toHaveLength(0);
    expect(document.querySelector("[class*=gyro], [data-testid*=gyro]")).toBeNull();
  });

  it("M4 music: sways with happy eyes under a note, and ends the bar before it stops", () => {
    const { update } = renderOrb({ music: true });
    const head = geometry().querySelector<HTMLElement>(".orb-figure")!;
    expect([look(), mood(), badges()]).toEqual(["music", "happy", ["music"]]);
    expect(head).toHaveAttribute("data-swaying");
    update({ music: false });
    expect(look()).toBe("idle");
    expect(head).toHaveAttribute("data-swaying");
    fireEvent(head, Object.assign(new Event("animationiteration", { bubbles: true }), { animationName: "orb-sway" }));
    expect(head).not.toHaveAttribute("data-swaying");
  });

  it("M4 music: sways in Do Not Disturb too, and rests under the half-moon when it stops", () => {
    const { update } = renderOrb({ focus: true, music: true });
    expect([look(), mood(), tone(), badges()]).toEqual(["music", "happy", "violet", ["music"]]);
    expect(geometry().querySelector(".orb-figure")).toHaveAttribute("data-swaying");
    update({ music: false });
    expect([look(), mood(), tone(), badges()]).toEqual(["focus", "calm", "focus", ["focus"]]);
  });

  it("C2 consent: a violet to amber rim and a shield", () => {
    renderOrb({ state: "awaiting_approval" });
    expect([look(), mood(), tone(), badges()]).toEqual(["consent", "calm", "consent", ["consent"]]);
  });

  it("B3 blocked: crossed eyes for 1.6 s after a refused command, then the next look", () => {
    const { update } = renderOrb({ focus: true });
    update({ focus: true, errorMessage: "Zablokowano operację R4." });
    expect([look(), mood(), tone(), badges()]).toEqual(["blocked", "cross", "blocked", []]);
    wait(1600);
    expect(look()).toBe("focus");
  });

  it("S1 success: a green flash and happy eyes for 1.2 s", () => {
    const { update } = renderOrb({ state: "executing" });
    update({ state: "completed" });
    expect([look(), mood(), tone(), badges()]).toEqual(["success", "happy", "success", []]);
    wait(1200);
    expect(look()).toBe("idle");
  });

  it("F3 focus: a half-moon, and nothing that moves", () => {
    renderOrb({ focus: true });
    expect([look(), mood(), tone(), badges()]).toEqual(["focus", "calm", "focus", ["focus"]]);
    expect(geometry().querySelector(".eye-gaze")).not.toHaveAttribute("data-follows");
  });

  it("Z4 sleep: closed eyes and no sign in the corner; the cursor wakes it", () => {
    renderOrb({ sleepy: true });
    expect([look(), mood(), badges()]).toEqual(["sleep", "rest", []]);
    fireEvent.pointerEnter(orb());
    expect(look()).toBe("idle");
  });

  it("shows the most important one when several apply", () => {
    const all = { focus: true, music: true, sleepy: true };
    const { update } = renderOrb({ state: "executing", ...all });
    expect(look()).toBe("thinking");
    update({ state: "awaiting_approval", ...all });
    expect(look()).toBe("consent");
    update({ state: "awaiting_approval", ...all, errorMessage: "Zablokowano operację R4." });
    expect(look()).toBe("blocked");
    update({ state: "awaiting_approval", ...all, errorMessage: "Zablokowano operację R4.", microphone: MUTED });
    expect(look()).toBe("muted");
    expect(badges()).toEqual([]);
    wait(1600);
    update({ state: "idle", ...all });
    expect(look()).toBe("music");
    update({ state: "idle", ...all, music: false });
    expect(look()).toBe("focus");
    update({ state: "idle", ...all, focus: false, music: false });
    expect(look()).toBe("sleep");
  });
});
