import { beforeEach, describe, expect, it, vi } from "vitest";
import { ArStore, timerView } from "./store";
import { createDefaultRegistry } from "./windows";

describe("AetherSpaceWindowRegistry", () => {
  it("lists the five built-in windows and refuses duplicates", () => {
    const registry = createDefaultRegistry();
    expect(registry.list().map(({ id }) => id)).toEqual(["hud", "board", "timer", "system", "card"]);
    expect(() => registry.register(registry.get("hud")!)).toThrow(/już zarejestrowane/);
    expect(registry.get("missing")).toBeUndefined();
  });
});

describe("ArStore", () => {
  let store: ArStore;
  const win = (id: string) => store.getState().windows.find((w) => w.id === id)!;

  beforeEach(() => {
    store = new ArStore(createDefaultRegistry());
    store.setBounds({ width: 1200, height: 800 });
  });

  it("opens each window once, focuses, moves, resizes and closes it", () => {
    store.open("hud");
    store.open("timer");
    store.open("unknown");
    expect(store.getState().windows).toHaveLength(2);
    expect(win("timer").z).toBeGreaterThan(win("hud").z);

    store.open("hud"); // already open: comes to the front instead
    expect(store.getState().windows).toHaveLength(2);
    expect(win("hud").z).toBeGreaterThan(win("timer").z);

    store.moveTo("hud", 300, 200);
    store.resizeTo("hud", 500, 420);
    expect(win("hud")).toMatchObject({ x: 300, y: 200, width: 500, height: 420 });

    store.close("hud");
    expect(store.isOpen("hud")).toBe(false);
  });

  it("keeps windows on the scene and above their minimum size", () => {
    store.open("hud");
    store.moveTo("hud", 9999, -500);
    store.resizeTo("hud", 10, 10);
    expect(win("hud")).toMatchObject({ width: 300, height: 280, y: 64 });
    expect(win("hud").x + win("hud").width).toBeLessThanOrEqual(1200);

    store.setBounds({ width: 700, height: 600 });
    expect(win("hud").x + win("hud").width).toBeLessThanOrEqual(700);
  });

  it("arranges all windows without overlaps", () => {
    store.setBounds({ width: 1120, height: 726 });
    createDefaultRegistry().list().forEach(({ id }) => store.open(id));
    store.arrange();
    const windows = store.getState().windows;
    windows.forEach((a, i) =>
      windows.slice(i + 1).forEach((b) => {
        const apart =
          a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;
        expect(apart, `${a.id} / ${b.id}`).toBe(true);
      })
    );
  });

  it("draws strokes in the chosen ink, undoes and clears them", () => {
    store.beginStroke([0.1, 0.1]);
    store.extendStroke([0.2, 0.2]);
    store.setInk("#7B3FE4");
    store.beginStroke([0.5, 0.5]);
    expect(store.getState().strokes).toEqual([
      { color: "#FFFFFF", points: [[0.1, 0.1], [0.2, 0.2]] },
      { color: "#7B3FE4", points: [[0.5, 0.5]] },
    ]);
    store.undoStroke();
    expect(store.getState().strokes).toHaveLength(1);
    store.clearStrokes();
    expect(store.getState().strokes).toHaveLength(0);
  });

  it("runs, pauses, finishes and resets the timer", () => {
    const minute = 60_000;
    store.toggleTimer(0);
    expect(timerView(store.getState().timer, 10 * minute)).toMatchObject({ shownMs: 15 * minute, running: true });
    store.toggleTimer(10 * minute);
    expect(timerView(store.getState().timer, 99 * minute)).toMatchObject({ shownMs: 15 * minute, running: false });
    store.toggleTimer(100 * minute);
    expect(timerView(store.getState().timer, 115 * minute)).toMatchObject({ shownMs: 0, finished: true });
    store.resetTimer();
    expect(timerView(store.getState().timer, 0)).toMatchObject({ shownMs: 25 * minute, finished: false });
  });

  it("never writes to browser storage", () => {
    const write = vi.spyOn(window.localStorage, "setItem");
    store.open("board");
    store.setNote("tajne");
    expect(write).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
  });
});
