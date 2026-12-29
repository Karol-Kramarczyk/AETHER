/**
 * State of the AetherSpace scene: window layout, view options and the content of every window.
 *
 * It lives in memory only (never in localStorage) and outside React, so that dragging a window
 * re-renders the scene rather than the whole app, and the content survives leaving the view.
 */

import { useSyncExternalStore } from "react";
import { eraseAt, type BoardPoint, type BoardTool, type InkColor, type Stroke } from "./board";
import { EMPTY_CALCULATOR, pressKey, type CalculatorKey, type CalculatorState } from "./calculator";
import type { Mesh } from "./mesh";
import type { ModelPose } from "./modelRenderer";
import type { ArSize, AetherSpaceWindowRegistry } from "./registry";

export interface ArWindowState {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  /** Stacking order: the highest value is on top. */
  z: number;
  /** Shown only as a pill; the content stays mounted. */
  minimized: boolean;
}

export interface ArOptions {
  /** Darkening of the camera picture, in percent. */
  dimmer: number;
  /** Stretch the comfortable part of the picture over the whole scene. */
  comfortZone: boolean;
  wristHud: boolean;
  clickSound: boolean;
}
export const MAX_DIMMER = 85;

export interface ArTask {
  id: number;
  text: string;
  done: boolean;
}

export interface ArModel extends ModelPose {
  name: string;
  mesh: Mesh;
}

export type PresetId = "focus" | "system" | "sketch" | "all" | "reset";
export const PRESETS: Array<{ id: PresetId; label: string; windows?: string[] }> = [
  { id: "focus", label: "Focus", windows: ["hud", "timer"] },
  { id: "system", label: "System", windows: ["system", "card", "hud"] },
  { id: "sketch", label: "Szkicownik", windows: ["board"] },
  { id: "all", label: "Wszystko" },
  { id: "reset", label: "Reset układu" },
];

export type TimerMode = "focus" | "break" | "stopwatch";
export const TIMER_MINUTES: Record<TimerMode, number | null> = {
  focus: 25,
  break: 5,
  stopwatch: null,
};

export interface TimerState {
  mode: TimerMode;
  elapsedMs: number;
  /** Epoch milliseconds of the last start; null while paused. */
  runningSince: number | null;
}

export interface ArState {
  windows: ArWindowState[];
  dockOpen: boolean;
  /** Windows are pushed off to the sides to uncover the camera; their positions are kept. */
  scattered: boolean;
  options: ArOptions;
  strokes: Stroke[];
  /** Earlier drawings, for undo; the most recent one is last. */
  strokeHistory: Stroke[][];
  tool: BoardTool;
  ink: InkColor;
  brush: number;
  note: string;
  timer: TimerState;
  calculator: CalculatorState;
  tasks: ArTask[];
  taskNote: string;
  model: ArModel | null;
}

/** Space kept free around windows; the top one belongs to the toolbar. */
const INSET = { top: 64, bottom: 12, side: 12 };
const GAP = 14;
const DOCK_HEIGHT = 76;
/** Distance of the dock from the bottom edge: comfortable to reach, yet smaller on low scenes. */
export const dockOffset = (sceneHeight: number) => Math.round(clamp(sceneHeight * 0.1, 36, 72));
const SNAP_RANGE = 12;
/** Part of a pushed-off window that still shows. */
const PEEK = 44;
const UNDO_LIMIT = 50;

const FLING_MIN_SPEED = 450; // px/s; slower releases just put the window down
const FLING_MAX_SPEED = 3000;
const FLING_DECAY_MS = 220;
const FLING_STOP_SPEED = 25;
const BOUNCE = 0.35;

interface Fling {
  x: number;
  y: number;
  vx: number;
  vy: number;
}

const clamp = (value: number, min: number, max: number) =>
  Math.min(Math.max(value, min), Math.max(min, max));

export class ArStore {
  private state: ArState = {
    windows: [],
    dockOpen: true,
    scattered: false,
    options: { dimmer: 0, comfortZone: true, wristHud: true, clickSound: false },
    strokes: [],
    strokeHistory: [],
    tool: "pen",
    ink: "#FFFFFF",
    brush: 5,
    note: "",
    timer: { mode: "focus", elapsedMs: 0, runningSince: null },
    calculator: EMPTY_CALCULATOR,
    tasks: [],
    taskNote: "",
    model: null,
  };
  private flings = new Map<string, Fling>();
  private flingLoop: number | null = null;
  /** The drawing before the current eraser stroke, until it erases something. */
  private beforeErase: Stroke[] | null = null;
  private nextTaskId = 1;
  private listeners = new Set<() => void>();
  private bounds: ArSize = { width: 1120, height: 730 };

  constructor(private readonly registry: AetherSpaceWindowRegistry) {}

  getState = (): ArState => this.state;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  private set(patch: Partial<ArState>): void {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach((listener) => listener());
  }

  setOption<K extends keyof ArOptions>(key: K, value: ArOptions[K]): void {
    this.set({ options: { ...this.state.options, [key]: value } });
  }

  // --- windows ---------------------------------------------------------------------------------

  getBounds = (): ArSize => this.bounds;

  setBounds(bounds: ArSize): void {
    if (bounds.width <= 0 || bounds.height <= 0) {
      return;
    }
    this.bounds = bounds;
    this.set({ windows: this.state.windows.map((win) => this.fit(win)) });
  }

  private fit(win: ArWindowState): ArWindowState {
    const min = this.registry.get(win.id)?.minSize ?? { width: 0, height: 0 };
    const maxWidth = this.bounds.width - 2 * INSET.side;
    const maxHeight = this.bounds.height - INSET.top - INSET.bottom;
    const width = Math.round(clamp(win.width, Math.min(min.width, maxWidth), maxWidth));
    const height = Math.round(clamp(win.height, Math.min(min.height, maxHeight), maxHeight));
    return {
      ...win,
      width,
      height,
      x: Math.round(clamp(win.x, INSET.side, this.bounds.width - INSET.side - width)),
      y: Math.round(clamp(win.y, INSET.top, this.bounds.height - INSET.bottom - height)),
    };
  }

  private topZ(): number {
    return Math.max(0, ...this.state.windows.map((win) => win.z));
  }

  private update(id: string, change: (win: ArWindowState) => ArWindowState): void {
    this.set({
      windows: this.state.windows.map((win) => (win.id === id ? this.fit(change(win)) : win)),
    });
  }

  isOpen(id: string): boolean {
    return this.state.windows.some((win) => win.id === id);
  }

  /** Open a window, bring an open one back to the front, or restore a minimized one. */
  open(id: string, center?: { x: number; y: number }): void {
    const definition = this.registry.get(id);
    if (!definition) {
      return;
    }
    this.set({ scattered: false });
    if (this.isOpen(id)) {
      this.update(id, (win) => ({ ...win, minimized: false, z: this.topZ() + 1 }));
      return;
    }
    const step = this.state.windows.length * 36;
    const { width, height } = definition.defaultSize;
    this.set({
      windows: [
        ...this.state.windows,
        this.fit({
          id,
          x: center ? center.x - width / 2 : INSET.side + 24 + step,
          y: center ? center.y - height / 2 : INSET.top + 12 + step,
          width,
          height,
          z: this.topZ() + 1,
          minimized: false,
        }),
      ],
    });
  }

  close(id: string): void {
    this.flings.delete(id);
    this.set({ windows: this.state.windows.filter((win) => win.id !== id) });
  }

  minimize(id: string): void {
    this.flings.delete(id);
    this.update(id, (win) => ({ ...win, minimized: true }));
  }

  /** Dock button: close a visible window, otherwise show it. */
  toggle(id: string): void {
    if (this.visibleWindows().some((win) => win.id === id)) {
      this.close(id);
    } else {
      this.open(id);
    }
  }

  private visibleWindows(): ArWindowState[] {
    return this.state.windows.filter((win) => !win.minimized);
  }

  focus(id: string): void {
    const top = this.topZ();
    if (this.state.windows.some((win) => win.id === id && win.z < top)) {
      this.update(id, (win) => ({ ...win, z: top + 1 }));
    }
  }

  /** Take hold of a window: it comes to the front and stops gliding. */
  grab(id: string): void {
    this.flings.delete(id);
    this.focus(id);
  }

  /** Move a held window, sticking to the scene edges and neighbouring windows. */
  dragTo(id: string, x: number, y: number): void {
    const win = this.state.windows.find((other) => other.id === id);
    if (!win) {
      return;
    }
    const others = this.visibleWindows().filter((other) => other.id !== id);
    const xs = [INSET.side, this.bounds.width - INSET.side - win.width];
    const ys = [INSET.top, this.bounds.height - INSET.bottom - win.height];
    for (const other of others) {
      const besides = y < other.y + other.height && other.y < y + win.height;
      const stacked = x < other.x + other.width && other.x < x + win.width;
      if (besides && !stacked) {
        xs.push(other.x - GAP - win.width, other.x + other.width + GAP);
        ys.push(other.y);
      } else if (stacked && !besides) {
        ys.push(other.y - GAP - win.height, other.y + other.height + GAP);
        xs.push(other.x);
      }
    }
    const snap = (value: number, candidates: number[]) => {
      const nearest = candidates.reduce((a, b) => (Math.abs(b - value) < Math.abs(a - value) ? b : a));
      return Math.abs(nearest - value) <= SNAP_RANGE ? nearest : value;
    };
    this.moveTo(id, snap(x, xs), snap(y, ys));
  }

  /** Let go of a window moving at the given speed (px/s). */
  fling(id: string, vx: number, vy: number): void {
    const win = this.state.windows.find((other) => other.id === id);
    const speed = Math.hypot(vx, vy);
    if (!win || speed < FLING_MIN_SPEED) {
      return;
    }
    const limit = Math.min(1, FLING_MAX_SPEED / speed);
    this.flings.set(id, { x: win.x, y: win.y, vx: vx * limit, vy: vy * limit });
    if (this.flingLoop === null) {
      let last = performance.now();
      const tick = () => {
        const now = performance.now();
        const moving = this.stepFlings(Math.min(50, now - last));
        last = now;
        this.flingLoop = moving ? requestAnimationFrame(tick) : null;
      };
      this.flingLoop = requestAnimationFrame(tick);
    }
  }

  /** Advance gliding windows; false once they have all stopped. */
  stepFlings(ms: number): boolean {
    for (const [id, fling] of this.flings) {
      fling.x += (fling.vx * ms) / 1000;
      fling.y += (fling.vy * ms) / 1000;
      this.moveTo(id, fling.x, fling.y);
      const placed = this.state.windows.find((win) => win.id === id)!;
      if (Math.abs(placed.x - fling.x) > 1) {
        fling.x = placed.x;
        fling.vx *= -BOUNCE;
      }
      if (Math.abs(placed.y - fling.y) > 1) {
        fling.y = placed.y;
        fling.vy *= -BOUNCE;
      }
      const decay = Math.exp(-ms / FLING_DECAY_MS);
      fling.vx *= decay;
      fling.vy *= decay;
      if (Math.hypot(fling.vx, fling.vy) < FLING_STOP_SPEED) {
        this.flings.delete(id);
      }
    }
    return this.flings.size > 0;
  }

  setScattered(scattered: boolean): void {
    if (scattered !== this.state.scattered && (!scattered || this.visibleWindows().length > 0)) {
      this.flings.clear();
      this.set({ scattered });
    }
  }

  /** How far a window is shifted sideways while the windows are pushed off. */
  scatterOffset(win: ArWindowState): number {
    if (!this.state.scattered) {
      return 0;
    }
    return win.x + win.width / 2 < this.bounds.width / 2
      ? PEEK - win.x - win.width
      : this.bounds.width - PEEK - win.x;
  }

  moveTo(id: string, x: number, y: number): void {
    this.update(id, (win) => ({ ...win, x, y }));
  }

  resizeTo(id: string, width: number, height: number): void {
    this.update(id, (win) => ({ ...win, width, height }));
  }

  /** Resize around the window centre (two-handed pinch). */
  scaleFrom(origin: ArWindowState, factor: number): void {
    const width = origin.width * factor;
    const height = origin.height * factor;
    this.update(origin.id, (win) => ({
      ...win,
      width,
      height,
      x: origin.x + (origin.width - width) / 2,
      y: origin.y + (origin.height - height) / 2,
    }));
  }

  applyPreset(id: PresetId): void {
    const preset = PRESETS.find((other) => other.id === id)!;
    const shown =
      id === "reset"
        ? this.state.windows.map((win) => win.id)
        : (preset.windows ?? this.registry.list().map((definition) => definition.id));
    this.flings.clear();
    shown.forEach((windowId) => this.open(windowId));
    this.set({
      windows: this.state.windows.map((win) => ({ ...win, minimized: !shown.includes(win.id) })),
    });
    this.arrange();
    if (id === "sketch") {
      this.moveTo("board", 0, 0);
      this.resizeTo("board", Infinity, this.heightAboveDock());
    }
  }

  private heightAboveDock(): number {
    return this.bounds.height - INSET.top - dockOffset(this.bounds.height) - DOCK_HEIGHT - GAP;
  }

  /** Tile the visible windows in an even grid at (up to) their default sizes. */
  arrange(): void {
    const tiled = this.visibleWindows().sort((a, b) => a.z - b.z);
    if (tiled.length === 0) {
      return;
    }
    const definitions = tiled.map((win) => this.registry.get(win.id)!);
    const minWidth = Math.max(...definitions.map(({ minSize }) => minSize.width));
    const minHeight = Math.max(...definitions.map(({ minSize }) => minSize.height));
    const width = this.bounds.width - 2 * INSET.side;
    const cell = (space: number, count: number) => (space - (count - 1) * GAP) / count;
    const preferred = Math.ceil(Math.sqrt(tiled.length));

    // Reaching below the dock hides controls, so it has to spare the windows a lot of overlap.
    let best = { columns: preferred, height: 0, missing: Infinity };
    for (const [height, penalty] of [
      [this.heightAboveDock(), 0],
      [this.bounds.height - INSET.top - INSET.bottom, 0.15],
    ]) {
      for (let columns = 1; columns <= tiled.length; columns += 1) {
        const missing =
          Math.max(0, 1 - cell(width, columns) / minWidth) +
          Math.max(0, 1 - cell(height, Math.ceil(tiled.length / columns)) / minHeight) +
          Math.abs(columns - preferred) * 0.001 +
          penalty;
        if (missing < best.missing) {
          best = { columns, height, missing };
        }
      }
    }
    const { columns, height } = best;
    const cellWidth = cell(width, columns);
    const cellHeight = cell(height, Math.ceil(tiled.length / columns));
    const placed = new Map(
      tiled.map((win, index) => {
        const size = definitions[index].defaultSize;
        const target = { width: Math.min(size.width, cellWidth), height: Math.min(size.height, cellHeight) };
        const x = INSET.side + (index % columns) * (cellWidth + GAP) + (cellWidth - target.width) / 2;
        const y = INSET.top + Math.floor(index / columns) * (cellHeight + GAP);
        return [win.id, this.fit({ ...win, ...target, x, y })];
      })
    );
    this.set({
      scattered: false,
      windows: this.state.windows.map((win) => placed.get(win.id) ?? win),
    });
  }

  setDockOpen(dockOpen: boolean): void {
    this.set({ dockOpen });
  }

  // --- whiteboard and note -----------------------------------------------------------------------

  setInk(ink: InkColor): void {
    // Picking a colour means wanting to draw with it.
    this.set({ ink, tool: "pen" });
  }

  setBrush(brush: number): void {
    this.set({ brush });
  }

  setTool(tool: BoardTool): void {
    this.set({ tool });
  }

  private setStrokes(strokes: Stroke[], undoTo: Stroke[]): void {
    this.set({
      strokes,
      strokeHistory: [...this.state.strokeHistory, undoTo].slice(-UNDO_LIMIT),
    });
  }

  beginStroke(point: BoardPoint): void {
    const { strokes, ink, brush } = this.state;
    this.setStrokes([...strokes, { color: ink, width: brush, points: [point] }], strokes);
  }

  extendStroke(point: BoardPoint): void {
    const last = this.state.strokes[this.state.strokes.length - 1];
    if (last) {
      this.set({
        strokes: [
          ...this.state.strokes.slice(0, -1),
          { ...last, points: [...last.points, point] },
        ],
      });
    }
  }

  beginErase(): void {
    this.beforeErase = this.state.strokes;
  }

  erase(point: BoardPoint, size: ArSize): void {
    const strokes = eraseAt(this.state.strokes, point, size);
    if (strokes === this.state.strokes) {
      return;
    }
    if (this.beforeErase) {
      this.setStrokes(strokes, this.beforeErase); // one undo step per eraser stroke
      this.beforeErase = null;
    } else {
      this.set({ strokes });
    }
  }

  undoStroke(): void {
    const { strokeHistory } = this.state;
    if (strokeHistory.length > 0) {
      this.set({
        strokes: strokeHistory[strokeHistory.length - 1],
        strokeHistory: strokeHistory.slice(0, -1),
      });
    }
  }

  clearStrokes(): void {
    if (this.state.strokes.length > 0) {
      this.setStrokes([], this.state.strokes);
    }
  }

  setNote(note: string): void {
    this.set({ note });
  }

  // --- calculator, tasks and 3D model --------------------------------------------------------------

  pressCalculator(key: CalculatorKey): void {
    this.set({ calculator: pressKey(this.state.calculator, key) });
  }

  addTask(text: string): void {
    const trimmed = text.trim();
    if (trimmed) {
      this.set({ tasks: [...this.state.tasks, { id: this.nextTaskId, text: trimmed, done: false }] });
      this.nextTaskId += 1;
    }
  }

  toggleTask(id: number): void {
    this.set({
      tasks: this.state.tasks.map((task) => (task.id === id ? { ...task, done: !task.done } : task)),
    });
  }

  removeDoneTasks(): void {
    this.set({ tasks: this.state.tasks.filter((task) => !task.done) });
  }

  setTaskNote(taskNote: string): void {
    this.set({ taskNote });
  }

  setModel(model: { name: string; mesh: Mesh } | null): void {
    this.set({ model: model && { ...model, yaw: 0.6, pitch: 0.4, zoom: 1 } });
  }

  poseModel(pose: Partial<ModelPose>): void {
    const { model } = this.state;
    if (model) {
      const next = { ...model, ...pose };
      this.set({
        model: {
          ...next,
          pitch: clamp(next.pitch, -Math.PI / 2, Math.PI / 2),
          zoom: clamp(next.zoom, 0.3, 6),
        },
      });
    }
  }

  // --- timer -------------------------------------------------------------------------------------

  setTimerMode(mode: TimerMode): void {
    this.set({ timer: { mode, elapsedMs: 0, runningSince: null } });
  }

  toggleTimer(now = Date.now()): void {
    const { timer } = this.state;
    if (timer.runningSince === null) {
      const finished = timerView(timer, now).finished;
      this.set({ timer: { ...timer, elapsedMs: finished ? 0 : timer.elapsedMs, runningSince: now } });
    } else {
      this.set({
        timer: { ...timer, elapsedMs: timer.elapsedMs + now - timer.runningSince, runningSince: null },
      });
    }
  }

  resetTimer(): void {
    this.setTimerMode(this.state.timer.mode);
  }
}

export interface TimerView {
  /** Remaining time for a countdown, elapsed time for the stopwatch. */
  shownMs: number;
  progress: number;
  finished: boolean;
  running: boolean;
}

export function timerView(timer: TimerState, now: number): TimerView {
  const elapsed = timer.elapsedMs + (timer.runningSince === null ? 0 : now - timer.runningSince);
  const minutes = TIMER_MINUTES[timer.mode];
  if (minutes === null) {
    return { shownMs: elapsed, progress: 0, finished: false, running: timer.runningSince !== null };
  }
  const total = minutes * 60_000;
  const finished = elapsed >= total;
  return {
    shownMs: Math.max(0, total - elapsed),
    progress: Math.min(1, elapsed / total),
    finished,
    running: timer.runningSince !== null && !finished,
  };
}

export function useArState(store: ArStore): ArState {
  return useSyncExternalStore(store.subscribe, store.getState);
}
