import { act, render, renderHook, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { OrbState, ReminderItem } from "../types/system";
import { AetherBrandMark } from "./AetherBrandMark";
import { BLOCKED_MS, isFocusTime, ORB_VISUALS, resolveOrbVisual, SUCCESS_MS, useOrbVisual } from "./orbVisual";

const wait = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

describe("which look of the Orb wins", () => {
  it("keeps the agreed order", () => {
    expect(ORB_VISUALS).toEqual([
      "muted", "blocked", "consent", "listening", "thinking", "speaking", "success", "music", "focus", "sleep", "idle",
    ]);
  });

  it("shows the next most important look when the one above it ends", () => {
    const resting = { focus: true, music: true, sleep: true };
    expect(resolveOrbVisual({ state: "awaiting_approval", reaction: "blocked", muted: true, ...resting })).toBe("muted");
    expect(resolveOrbVisual({ state: "awaiting_approval", reaction: "blocked", ...resting })).toBe("blocked");
    expect(resolveOrbVisual({ state: "awaiting_approval", reaction: "success", ...resting })).toBe("consent");
    expect(resolveOrbVisual({ state: "listening", reaction: "success", ...resting })).toBe("listening");
    expect(resolveOrbVisual({ state: "executing", reaction: "success", ...resting })).toBe("thinking");
    expect(resolveOrbVisual({ state: "speaking", reaction: "success", ...resting })).toBe("speaking");
    expect(resolveOrbVisual({ state: "completed", reaction: "success", ...resting })).toBe("success");
    expect(resolveOrbVisual({ state: "completed", ...resting })).toBe("music");
    expect(resolveOrbVisual({ state: "idle", focus: true, sleep: true })).toBe("focus");
    expect(resolveOrbVisual({ state: "idle", sleep: true })).toBe("sleep");
    expect(resolveOrbVisual({ state: "idle" })).toBe("idle");
  });

  it.each<[OrbState, string]>([
    ["planning", "thinking"],
    ["thinking", "thinking"],
    ["executing", "thinking"],
    ["sleeping", "sleep"],
    // Without a reaction the end of work, a pause and an old error look like rest.
    ["completed", "idle"],
    ["paused", "idle"],
    ["error", "idle"],
  ])("reads %s as %s", (state, look) => expect(resolveOrbVisual({ state })).toBe(look));
});

describe("short reactions", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());

  type Props = Parameters<typeof useOrbVisual>[0];
  const orb = (initialProps: Props) => renderHook((props: Props) => useOrbVisual(props), { initialProps });

  it("last 1.6 s after an error and 1.2 s after finished work, then give way", () => {
    expect([BLOCKED_MS, SUCCESS_MS]).toEqual([1600, 1200]);
    const { result, rerender } = orb({ state: "executing" });
    rerender({ state: "error" });
    expect(result.current).toBe("blocked");
    wait(BLOCKED_MS - 1);
    expect(result.current).toBe("blocked");
    wait(1);
    expect(result.current).toBe("idle");

    rerender({ state: "executing" });
    rerender({ state: "completed", focus: true });
    expect(result.current).toBe("success");
    wait(SUCCESS_MS);
    expect(result.current).toBe("focus");
  });

  it("answer a refused command without any task, once for each message", () => {
    const { result, rerender } = orb({ state: "idle", errorMessage: null });
    rerender({ state: "idle", errorMessage: "Zablokowano operację R4." });
    expect(result.current).toBe("blocked");
    wait(BLOCKED_MS);
    rerender({ state: "idle", errorMessage: "Zablokowano operację R4.", music: true });
    expect(result.current).toBe("music");
    rerender({ state: "idle", errorMessage: "Brak połączenia." });
    expect(result.current).toBe("blocked");
  });

  it("skip what was already there and a finished task that only comes back after speech", () => {
    expect(orb({ state: "completed" }).result.current).toBe("idle");
    expect(orb({ state: "error", errorMessage: "Stary błąd" }).result.current).toBe("idle");
    const { result, rerender } = orb({ state: "speaking" });
    rerender({ state: "completed" });
    expect(result.current).toBe("idle");
  });

  it("wait behind a muted microphone and never hide a question for consent", () => {
    const { result, rerender } = orb({ state: "executing", muted: true });
    rerender({ state: "error", muted: true });
    expect(result.current).toBe("muted");
    wait(BLOCKED_MS);
    rerender({ state: "completed" });
    expect(result.current).toBe("success");
    rerender({ state: "awaiting_approval" });
    expect(result.current).toBe("consent");
  });
});

describe("time of focus", () => {
  const timer = (over: Partial<ReminderItem>) => ({ id: "t", kind: "timer", text: "", ...over }) as ReminderItem;

  it("is the work phase of a pomodoro or a focus session, not a break or another timer", () => {
    expect(isFocusTime([])).toBe(false);
    expect(isFocusTime([timer({ kind: "pomodoro", cycle: { phase: "work", round: 1, rounds: 4 } })])).toBe(true);
    expect(isFocusTime([timer({ kind: "pomodoro", cycle: { phase: "break", round: 1, rounds: 4 } })])).toBe(false);
    expect(isFocusTime([timer({ text: "Skupienie" })])).toBe(true);
    expect(isFocusTime([timer({ text: "Skupienie: raport" })])).toBe(true);
    expect(isFocusTime([timer({ text: "Skupienie na herbacie" }), timer({ text: "Herbata" })])).toBe(false);
  });
});

describe("the small mark", () => {
  it("draws every look: one comet while thinking and at most one sign over the corner", () => {
    const { container, rerender } = render(<AetherBrandMark size={64} />);
    for (const look of ORB_VISUALS) {
      rerender(<AetherBrandMark size={64} state={look} />);
      expect(screen.getByTestId("aether-brand-mark")).toHaveAttribute("data-brand-state", look);
      expect(screen.queryAllByTestId("brand-comet")).toHaveLength(look === "thinking" ? 1 : 0);
      expect(screen.queryAllByTestId("brand-badge")).toHaveLength(["music", "consent", "focus"].includes(look) ? 1 : 0);
      expect(container.querySelector("ellipse")).toBeNull();
    }
  });

  it("has no sign in the size of text, where it could not be read", () => {
    render(<AetherBrandMark size={18} state="consent" />);
    expect(screen.queryByTestId("brand-badge")).not.toBeInTheDocument();
  });
});
