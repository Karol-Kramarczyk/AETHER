import { beforeEach, describe, expect, it, vi } from "vitest";
import { ArStore, dockOffset, timerView } from "./store";
import { createDefaultRegistry } from "./windows";

describe("AetherSpaceWindowRegistry", () => {
  it("lists the built-in windows and refuses duplicates", () => {
    const registry = createDefaultRegistry();
    expect(registry.list().map(({ id }) => id)).toEqual([
      "hud",
      "board",
      "timer",
      "system",
      "card",
      "calculator",
      "tasks",
      "model",
    ]);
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
    ["hud", "board", "timer", "system", "card"].forEach((id) => store.open(id));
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

  it("arranges windows above the dock when they fit there", () => {
    store.setBounds({ width: 1280, height: 806 });
    ["board", "calculator", "model", "tasks"].forEach((id) => store.open(id));
    store.arrange();
    for (const { id, y, height } of store.getState().windows) {
      expect(y + height, id).toBeLessThanOrEqual(806 - dockOffset(806) - 76);
    }
  });

  it("draws strokes in the chosen ink, undoes and clears them", () => {
    store.beginStroke([0.1, 0.1]);
    store.extendStroke([0.2, 0.2]);
    store.setInk("#7B3FE4");
    store.setBrush(11);
    store.beginStroke([0.5, 0.5]);
    expect(store.getState().strokes).toEqual([
      { color: "#FFFFFF", width: 5, points: [[0.1, 0.1], [0.2, 0.2]] },
      { color: "#7B3FE4", width: 11, points: [[0.5, 0.5]] },
    ]);
    store.undoStroke();
    expect(store.getState().strokes).toHaveLength(1);
    store.clearStrokes();
    expect(store.getState().strokes).toHaveLength(0);
    store.undoStroke(); // clearing can be undone, too
    expect(store.getState().strokes).toHaveLength(1);
  });

  it("rubs out part of a line as one undo step", () => {
    const size = { width: 1000, height: 1000 };
    store.beginStroke([0.1, 0.5]);
    for (let x = 0.2; x < 0.95; x += 0.1) {
      store.extendStroke([x, 0.5]);
    }
    const whole = store.getState().strokes;
    store.beginErase();
    store.erase([0.9, 0.9], size); // misses
    expect(store.getState().strokes).toBe(whole);
    store.erase([0.45, 0.5], size);
    store.erase([0.55, 0.5], size);
    const pieces = store.getState().strokes;
    expect(pieces).toHaveLength(2);
    expect(pieces[0].points[pieces[0].points.length - 1][0]).toBeCloseTo(0.4);
    expect(pieces[1].points[0][0]).toBeCloseTo(0.6);
    store.undoStroke();
    expect(store.getState().strokes).toBe(whole);
  });

  it("minimizes to a pill and restores the same window", () => {
    store.open("timer");
    store.moveTo("timer", 300, 200);
    store.toggleTimer(0);
    store.minimize("timer");
    expect(win("timer")).toMatchObject({ minimized: true, x: 300, y: 200 });
    store.toggle("timer"); // the dock restores rather than closes it
    expect(win("timer")).toMatchObject({ minimized: false, x: 300, y: 200 });
    expect(store.getState().timer.runningSince).toBe(0);
  });

  it("applies presets, keeping the other windows as pills", () => {
    store.open("card");
    store.applyPreset("focus");
    const shown = () => store.getState().windows.filter((w) => !w.minimized).map((w) => w.id);
    expect(shown()).toEqual(["hud", "timer"]);
    expect(win("card").minimized).toBe(true);

    store.applyPreset("sketch");
    expect(shown()).toEqual(["board"]);
    expect(win("board")).toMatchObject({ x: 12, y: 64, width: 1176 });
    expect(win("board").y + win("board").height).toBeLessThan(800 - dockOffset(800) - 76);

    store.applyPreset("all");
    expect(shown()).toHaveLength(8);
    store.minimize("hud");
    store.applyPreset("reset");
    expect(shown()).toHaveLength(8);
    expect(store.getState().windows).toHaveLength(8);
  });

  it("snaps a dragged window to the scene edge and to its neighbour", () => {
    store.open("hud"); // 380 wide
    store.moveTo("hud", 12, 64);
    store.open("system");
    store.dragTo("system", 12 + 380 + 14 + 7, 64 + 9);
    expect(win("system")).toMatchObject({ x: 406, y: 64 });
    store.dragTo("system", 500, 300);
    expect(win("system")).toMatchObject({ x: 500, y: 300 });
  });

  it("lets a thrown window glide, bounce off the edge and stop; a slow release does not move it", () => {
    vi.useFakeTimers();
    store.open("hud");
    store.moveTo("hud", 200, 100);
    store.fling("hud", 200, 0);
    expect(store.stepFlings(16)).toBe(false);
    expect(win("hud").x).toBe(200);

    store.fling("hud", 1000, 0);
    store.stepFlings(100);
    expect(win("hud").x).toBe(300);
    for (let i = 0; i < 200 && store.stepFlings(16); i += 1);
    expect(store.stepFlings(16)).toBe(false);
    expect(win("hud").x).toBeGreaterThan(400);

    store.moveTo("hud", 700, 100);
    store.fling("hud", 3000, 0);
    const path: number[] = [];
    for (let i = 0; i < 200 && store.stepFlings(16); i += 1) {
      path.push(win("hud").x);
    }
    expect(Math.max(...path)).toBe(1200 - 12 - 380);
    expect(path[path.length - 1]).toBeLessThan(1200 - 12 - 380);

    store.fling("hud", -2000, 0);
    store.grab("hud");
    expect(store.stepFlings(16)).toBe(false);
    vi.useRealTimers();
  });

  it("pushes windows off to the sides and brings them back unchanged", () => {
    store.setScattered(true);
    expect(store.getState().scattered).toBe(false); // nothing to push
    store.open("hud");
    store.moveTo("hud", 100, 100);
    store.open("timer");
    store.moveTo("timer", 700, 200);
    const before = store.getState().windows;
    store.setScattered(true);
    expect(win("hud").x + win("hud").width + store.scatterOffset(win("hud"))).toBe(44);
    expect(win("timer").x + store.scatterOffset(win("timer"))).toBe(1200 - 44);
    store.setScattered(false);
    expect(store.getState().windows).toBe(before);
    expect(store.scatterOffset(win("hud"))).toBe(0);
  });

  it("raises the dock 64–76 px on a normal scene and less on a low one", () => {
    expect(dockOffset(726)).toBeGreaterThanOrEqual(64);
    expect(dockOffset(1400)).toBeLessThanOrEqual(76);
    expect(dockOffset(400)).toBeLessThan(64);
  });

  it("keeps a task list", () => {
    store.addTask("  Kupić kable ");
    store.addTask("   ");
    store.addTask("Zadzwonić");
    const [first, second] = store.getState().tasks;
    expect(first).toMatchObject({ text: "Kupić kable", done: false });
    store.toggleTask(first.id);
    store.removeDoneTasks();
    expect(store.getState().tasks).toEqual([second]);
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
    const write = vi.spyOn(Storage.prototype, "setItem");
    store.open("board");
    store.setNote("tajne");
    expect(write).not.toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
    write.mockRestore();
  });
});
