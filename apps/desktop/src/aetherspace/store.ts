/**
 * State of the AetherSpace scene: window layout, whiteboard, notes and timer.
 *
 * It lives in memory only (never in localStorage) and outside React, so that dragging a window
 * re-renders the scene rather than the whole app, and the content survives leaving the view.
 */

import { useSyncExternalStore } from "react";
import type { ArSize, AetherSpaceWindowRegistry } from "./registry";

export interface ArWindowState {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
  /** Stacking order: the highest value is on top. */
  z: number;
}

export const INK_COLORS = [
  { value: "#FFFFFF", label: "Biały" },
  { value: "#7B3FE4", label: "Fioletowy" },
  { value: "#7FE3C0", label: "Miętowy" },
] as const;
export type InkColor = (typeof INK_COLORS)[number]["value"];

export interface Stroke {
  color: InkColor;
  /** Positions relative to the canvas (0..1), so the drawing scales with its window. */
  points: Array<[number, number]>;
}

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
  strokes: Stroke[];
  ink: InkColor;
  note: string;
  timer: TimerState;
}

/** Space kept free for the toolbar (top) and the dock (bottom), so title bars stay reachable. */
const INSET = { top: 64, bottom: 84, side: 12 };
const GAP = 14;

const clamp = (value: number, min: number, max: number) =>
  Math.min(Math.max(value, min), Math.max(min, max));

export class ArStore {
  private state: ArState = {
    windows: [],
    dockOpen: true,
    strokes: [],
    ink: "#FFFFFF",
    note: "",
    timer: { mode: "focus", elapsedMs: 0, runningSince: null },
  };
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

  // --- windows ---------------------------------------------------------------------------------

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

  open(id: string): void {
    const definition = this.registry.get(id);
    if (!definition) {
      return;
    }
    if (this.isOpen(id)) {
      this.focus(id);
      return;
    }
    const step = this.state.windows.length * 36;
    const { width, height } = definition.defaultSize;
    this.set({
      windows: [
        ...this.state.windows,
        this.fit({
          id,
          x: INSET.side + 24 + step,
          y: INSET.top + 12 + step,
          width,
          height,
          z: this.topZ() + 1,
        }),
      ],
    });
  }

  close(id: string): void {
    this.set({ windows: this.state.windows.filter((win) => win.id !== id) });
  }

  toggle(id: string): void {
    if (this.isOpen(id)) {
      this.close(id);
    } else {
      this.open(id);
    }
  }

  focus(id: string): void {
    const top = this.topZ();
    if (this.state.windows.some((win) => win.id === id && win.z < top)) {
      this.update(id, (win) => ({ ...win, z: top + 1 }));
    }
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

  /** Tile the open windows in an even grid at (up to) their default sizes. */
  arrange(): void {
    const count = this.state.windows.length;
    if (count === 0) {
      return;
    }
    const columns = Math.ceil(Math.sqrt(count));
    const rows = Math.ceil(count / columns);
    const cellWidth = (this.bounds.width - 2 * INSET.side - (columns - 1) * GAP) / columns;
    const cellHeight =
      (this.bounds.height - INSET.top - INSET.bottom - (rows - 1) * GAP) / rows;
    const ordered = [...this.state.windows].sort((a, b) => a.z - b.z);
    this.set({
      windows: ordered.map((win, index) => {
        const size = this.registry.get(win.id)?.defaultSize ?? win;
        return this.fit({
          ...win,
          x: INSET.side + (index % columns) * (cellWidth + GAP),
          y: INSET.top + Math.floor(index / columns) * (cellHeight + GAP),
          width: Math.min(size.width, cellWidth),
          height: Math.min(size.height, cellHeight),
        });
      }),
    });
  }

  setDockOpen(dockOpen: boolean): void {
    this.set({ dockOpen });
  }

  // --- whiteboard and note -----------------------------------------------------------------------

  setInk(ink: InkColor): void {
    this.set({ ink });
  }

  beginStroke(point: [number, number]): void {
    this.set({ strokes: [...this.state.strokes, { color: this.state.ink, points: [point] }] });
  }

  extendStroke(point: [number, number]): void {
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

  undoStroke(): void {
    this.set({ strokes: this.state.strokes.slice(0, -1) });
  }

  clearStrokes(): void {
    this.set({ strokes: [] });
  }

  setNote(note: string): void {
    this.set({ note });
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
