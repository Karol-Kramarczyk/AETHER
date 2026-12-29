/**
 * Turns tracked hands into pointers that work only inside the AetherSpace scene.
 *
 * A pinch is replayed as the same pointer events a mouse produces, dispatched to the element under
 * the fingertip, so windows need a single code path. Events never leave the scene element: the
 * Windows cursor, the rest of the app and approval buttons are out of reach.
 */

import type { AetherSpaceFrame } from "../types/system";

export interface Point {
  x: number;
  y: number;
}

/** `MouseEvent.detail` of clicks made by hand, for actions that must be confirmed with a mouse. */
export const HAND_CLICK_DETAIL = 77;

/** The DOM types only know mouse, pen and touch; events made here say "hand". */
export const isHandEvent = (event: { pointerType: string }) => event.pointerType === "hand";

const PINCH_ON = 0.28;
const PINCH_OFF = 0.42;
const LOST_AFTER_MS = 250;
const HOVER_GRACE_MS = 250;
const PALM_HOLD_MS = 800;
const PALM_MOVE_LIMIT_PX = 60;
/** A hand that jumps further than this share of the scene width is a different hand. */
const SAME_HAND_RANGE = 0.3;
const PALM_CENTER = 9;
const INDEX_TIP = 8;
const HOVER_ATTRIBUTE = "data-hand-hover";
const ACTIONABLE = "button:not(:disabled), input:not(:disabled), textarea:not(:disabled)";

/** One-Euro filter: steady when the hand is still, without lag when it moves fast. */
export class OneEuroFilter {
  private value: number | null = null;
  private speed = 0;
  private lastMs = 0;

  constructor(
    private readonly minCutoff = 1.3,
    private readonly beta = 0.012
  ) {}

  next(input: number, nowMs: number): number {
    if (this.value === null) {
      this.value = input;
      this.lastMs = nowMs;
      return input;
    }
    const dt = Math.max(0.001, (nowMs - this.lastMs) / 1000);
    this.lastMs = nowMs;
    const alpha = (cutoff: number) => 1 / (1 + 1 / (2 * Math.PI * cutoff * dt));
    this.speed += alpha(1) * ((input - this.value) / dt - this.speed);
    this.value += alpha(this.minCutoff + this.beta * Math.abs(this.speed)) * (input - this.value);
    return this.value;
  }
}

/** Map a normalized picture point to scene pixels (the preview covers the scene, cropping edges). */
export function toScene(
  [px, py]: [number, number],
  picture: { width: number; height: number },
  scene: { width: number; height: number },
  mirror: boolean
): Point {
  const scale = Math.max(scene.width / picture.width, scene.height / picture.height);
  const x = (px - 0.5) * picture.width * scale;
  return {
    x: scene.width / 2 + (mirror ? -x : x),
    y: scene.height / 2 + (py - 0.5) * picture.height * scale,
  };
}

export interface HandCursor extends Point {
  pinched: boolean;
  /** Progress (0..1) of the open-palm hold. */
  hold: number;
}

interface TrackedPointer {
  id: number;
  filterX: OneEuroFilter;
  filterY: OneEuroFilter;
  position: Point;
  seenAt: number;
  pinched: boolean;
  target: Element | null;
  hover: Element | null;
  lastHover: { element: Element; at: number } | null;
  palmSince: number | null;
  palmAt: Point;
  palmDone: boolean;
}

interface HandPointerOptions {
  scene: HTMLElement;
  onPalmHold: () => void;
  /** Both hands pinched the same window; returns a function receiving the scale factor. */
  onPinchPair: (windowId: string) => ((factor: number) => void) | null;
}

function firePointer(type: string, target: Element, pointerId: number, at: Point): void {
  target.dispatchEvent(
    new PointerEvent(type, {
      bubbles: true,
      cancelable: true,
      pointerId,
      pointerType: "hand",
      button: 0,
      buttons: type === "pointerdown" || type === "pointermove" ? 1 : 0,
      clientX: at.x,
      clientY: at.y,
    })
  );
}

export class HandPointerController {
  private pointers: TrackedPointer[] = [];
  private pair: { startDistance: number; scale: (factor: number) => void } | null = null;

  constructor(private readonly options: HandPointerOptions) {}

  update(frame: AetherSpaceFrame, mirror: boolean, nowMs: number): HandCursor[] {
    const rect = this.options.scene.getBoundingClientRect();
    const matched = new Set<TrackedPointer>();
    for (const hand of frame.hands) {
      const place = (index: number) => toScene(hand.landmarks[index], frame, rect, mirror);
      const raw = place(INDEX_TIP);
      // MediaPipe's order and left/right labels flicker, so hands are followed by position.
      const pointer = this.nearest(raw, matched, rect.width * SAME_HAND_RANGE) ?? this.addPointer();
      matched.add(pointer);
      pointer.position = {
        x: pointer.filterX.next(raw.x, nowMs),
        y: pointer.filterY.next(raw.y, nowMs),
      };
      pointer.seenAt = nowMs;
      const client = { x: rect.left + pointer.position.x, y: rect.top + pointer.position.y };

      // Between the two thresholds, and for a closed fist, the previous state is kept.
      const pinched = pointer.pinched
        ? hand.pinch === null || hand.pinch < PINCH_OFF
        : hand.pinch !== null && hand.pinch < PINCH_ON;
      if (pinched && !pointer.pinched) {
        this.press(pointer, client, nowMs);
      } else if (!pinched && pointer.pinched) {
        this.release(pointer, client);
      } else if (pinched) {
        this.drag(pointer, client);
      } else {
        this.hover(pointer, client, nowMs);
      }
      this.trackPalm(pointer, hand.open_palm && !pinched, place(PALM_CENTER), nowMs);
    }

    this.pointers
      .filter((pointer) => nowMs - pointer.seenAt > LOST_AFTER_MS)
      .forEach((pointer) => this.drop(pointer));
    return this.pointers.map((pointer) => ({
      ...pointer.position,
      pinched: pointer.pinched,
      hold:
        pointer.palmSince === null || pointer.palmDone
          ? 0
          : Math.min(1, (nowMs - pointer.palmSince) / PALM_HOLD_MS),
    }));
  }

  /** Release everything, e.g. when the camera goes off in the middle of a drag. */
  reset(): void {
    [...this.pointers].forEach((pointer) => this.drop(pointer));
  }

  private nearest(at: Point, taken: Set<TrackedPointer>, range: number): TrackedPointer | null {
    let best: TrackedPointer | null = null;
    let bestDistance = range;
    for (const pointer of this.pointers) {
      const distance = Math.hypot(at.x - pointer.position.x, at.y - pointer.position.y);
      if (!taken.has(pointer) && distance <= bestDistance) {
        best = pointer;
        bestDistance = distance;
      }
    }
    return best;
  }

  private addPointer(): TrackedPointer {
    const id = this.pointers.some((pointer) => pointer.id === 101) ? 102 : 101;
    const pointer: TrackedPointer = {
      id,
      filterX: new OneEuroFilter(),
      filterY: new OneEuroFilter(),
      position: { x: 0, y: 0 },
      seenAt: 0,
      pinched: false,
      target: null,
      hover: null,
      lastHover: null,
      palmSince: null,
      palmAt: { x: 0, y: 0 },
      palmDone: false,
    };
    this.pointers.push(pointer);
    return pointer;
  }

  private drop(pointer: TrackedPointer): void {
    if (pointer.target) {
      firePointer("pointercancel", pointer.target, pointer.id, pointer.position);
    }
    this.setHover(pointer, null);
    this.pointers = this.pointers.filter((other) => other !== pointer);
    this.pair = null;
  }

  private elementAt(client: Point): Element | null {
    const element = document.elementFromPoint(client.x, client.y);
    return element && this.options.scene.contains(element) ? element : null;
  }

  private setHover(pointer: TrackedPointer, element: Element | null): void {
    const previous = pointer.hover;
    if (previous === element) {
      return;
    }
    pointer.hover = element;
    if (previous && !this.pointers.some((other) => other.hover === previous)) {
      previous.removeAttribute(HOVER_ATTRIBUTE);
    }
    element?.setAttribute(HOVER_ATTRIBUTE, "");
  }

  private hover(pointer: TrackedPointer, client: Point, nowMs: number): void {
    const element =
      this.elementAt(client)?.closest(`${ACTIONABLE}, [data-ar-handle], [data-ar-window]`) ?? null;
    this.setHover(pointer, element);
    if (element?.matches(ACTIONABLE)) {
      pointer.lastHover = { element, at: nowMs };
    }
  }

  private press(pointer: TrackedPointer, client: Point, nowMs: number): void {
    pointer.pinched = true;
    let target = this.elementAt(client);
    // Closing the fingers pulls the fingertip off small buttons: honour the one just left.
    const recent = pointer.lastHover;
    if (
      recent &&
      nowMs - recent.at < HOVER_GRACE_MS &&
      recent.element.isConnected &&
      !target?.closest(`${ACTIONABLE}, [data-ar-handle], [data-ar-canvas]`)
    ) {
      target = recent.element;
    }
    pointer.target = target;
    if (this.startPair()) {
      return;
    }
    if (target) {
      firePointer("pointerdown", target, pointer.id, client);
    }
  }

  private drag(pointer: TrackedPointer, client: Point): void {
    if (this.pair) {
      this.pair.scale(this.pinchDistance() / this.pair.startDistance);
    } else if (pointer.target) {
      firePointer("pointermove", pointer.target, pointer.id, client);
    }
  }

  private release(pointer: TrackedPointer, client: Point): void {
    pointer.pinched = false;
    const target = pointer.target;
    pointer.target = null;
    if (this.pair) {
      // The other hand must pinch again, so the window does not jump to it.
      this.pair = null;
      this.pointers.forEach((other) => {
        other.target = null;
      });
      return;
    }
    if (!target) {
      return;
    }
    firePointer("pointerup", target, pointer.id, client);
    const button = target.closest<HTMLElement>(ACTIONABLE);
    const under = this.elementAt(client)?.closest(ACTIONABLE);
    const slipped = !under && pointer.lastHover?.element === button;
    if (button && (under === button || slipped)) {
      if (button.matches("input, textarea")) {
        button.focus();
      } else {
        button.dispatchEvent(
          new MouseEvent("click", { bubbles: true, cancelable: true, detail: HAND_CLICK_DETAIL })
        );
      }
    }
  }

  private pinchDistance(): number {
    const [a, b] = this.pointers.filter((pointer) => pointer.pinched);
    return a && b ? Math.max(1, Math.hypot(a.position.x - b.position.x, a.position.y - b.position.y)) : 1;
  }

  private startPair(): boolean {
    const pressed = this.pointers.filter((pointer) => pointer.pinched);
    if (pressed.length !== 2 || pressed.some((p) => p.target?.closest("[data-ar-canvas]"))) {
      return false;
    }
    const [first, second] = pressed.map((pointer) =>
      pointer.target?.closest("[data-ar-window]")?.getAttribute("data-ar-window")
    );
    const scale = first && first === second ? this.options.onPinchPair(first) : null;
    if (!scale) {
      return false;
    }
    pressed.forEach((pointer) => {
      if (pointer.target) {
        firePointer("pointercancel", pointer.target, pointer.id, pointer.position);
      }
    });
    this.pair = { startDistance: this.pinchDistance(), scale };
    return true;
  }

  private trackPalm(pointer: TrackedPointer, open: boolean, at: Point, nowMs: number): void {
    if (!open) {
      pointer.palmSince = null;
      pointer.palmDone = false;
      return;
    }
    const moved = Math.hypot(at.x - pointer.palmAt.x, at.y - pointer.palmAt.y);
    if (pointer.palmSince === null || moved > PALM_MOVE_LIMIT_PX) {
      pointer.palmSince = nowMs;
      pointer.palmAt = at;
    } else if (!pointer.palmDone && nowMs - pointer.palmSince >= PALM_HOLD_MS) {
      pointer.palmDone = true;
      this.options.onPalmHold();
    }
  }
}
