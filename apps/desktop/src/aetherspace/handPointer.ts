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
/** How close to a dock or menu button the cursor starts to be pulled in. */
const MAGNET_RANGE = 16;
/** Spreading both hands: total change of distance and the least movement of each hand (of width). */
const SPREAD_DISTANCE = 0.2;
const SPREAD_EACH = 0.05;
/** A hand that jumps further than this share of the scene width is a different hand. */
const SAME_HAND_RANGE = 0.3;
const INDEX_TIP = 8;
const HOVER_ATTRIBUTE = "data-hand-hover";
const ACTIONABLE = "button:not(:disabled), input:not(:disabled), textarea:not(:disabled)";
const GRABBABLE = `${ACTIONABLE}, [data-ar-handle]`;
/** Everything that is not the empty scene: windows, bars, menus and controls. */
const OCCUPIED = "[data-ar-window], [data-ar-ui], button, input, textarea";

export const isSceneBackground = (target: Element, scene: Element) =>
  scene.contains(target) && !target.closest(OCCUPIED);

/** Part of the scene that is comfortable to reach without the hand leaving the picture. */
export const COMFORT_ZONE = { left: 0.08, right: 0.92, top: 0.06, bottom: 0.86 };

/** Stretch the comfortable zone over the whole scene, so its edges are easy to reach. */
export function mapComfortZone(point: Point, scene: { width: number; height: number }): Point {
  const stretch = (value: number, size: number, from: number, to: number) =>
    Math.min(1, Math.max(0, (value / size - from) / (to - from))) * size;
  return {
    x: stretch(point.x, scene.width, COMFORT_ZONE.left, COMFORT_ZONE.right),
    y: stretch(point.y, scene.height, COMFORT_ZONE.top, COMFORT_ZONE.bottom),
  };
}

/** Pull a point into a nearby target; the pull grows smoothly, so the cursor never jumps. */
export function magnetize(point: Point, targets: Array<Pick<DOMRect, "left" | "right" | "top" | "bottom">>): Point {
  let best: { to: Point; distance: number } | null = null;
  for (const { left, right, top, bottom } of targets) {
    const inside = (value: number, from: number, to: number) => {
      const inset = Math.min(6, (to - from) / 2);
      return Math.min(Math.max(value, from + inset), to - inset);
    };
    const distance = Math.hypot(
      Math.max(left - point.x, 0, point.x - right),
      Math.max(top - point.y, 0, point.y - bottom)
    );
    if (distance < (best?.distance ?? MAGNET_RANGE)) {
      best = { to: { x: inside(point.x, left, right), y: inside(point.y, top, bottom) }, distance };
    }
  }
  if (!best) {
    return point;
  }
  const strength = Math.min(1, 2 * (1 - best.distance / MAGNET_RANGE));
  return {
    x: point.x + strength * (best.to.x - point.x),
    y: point.y + strength * (best.to.y - point.y),
  };
}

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
}

interface TrackedPointer {
  id: number;
  filterX: OneEuroFilter;
  filterY: OneEuroFilter;
  position: Point;
  /** The position after the magnetic pull of nearby buttons. */
  shown: Point;
  seenAt: number;
  pinched: boolean;
  target: Element | null;
  hover: Element | null;
  lastHover: { element: Element; at: number } | null;
}

type Pair =
  | { kind: "scale"; startDistance: number; scale: (factor: number) => void }
  | { kind: "spread"; left: TrackedPointer; right: TrackedPointer; leftX: number; rightX: number };

interface HandPointerOptions {
  scene: HTMLElement;
  /**
   * Both hands pinched the same window (`content`: both on its zoomable content); returns a
   * function receiving the scale factor.
   */
  onPinchPair: (windowId: string, content: boolean) => ((factor: number) => void) | null;
  /** Both hands, holding nothing, were pulled apart (true) or brought together (false). */
  onSpread: (apart: boolean) => void;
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
  private pair: Pair | null = null;

  constructor(private readonly options: HandPointerOptions) {}

  update(frame: AetherSpaceFrame, mirror: boolean, nowMs: number, comfortZone = false): HandCursor[] {
    const rect = this.options.scene.getBoundingClientRect();
    const matched = new Set<TrackedPointer>();
    for (const hand of frame.hands) {
      const tip = toScene(hand.landmarks[INDEX_TIP], frame, rect, mirror);
      const raw = comfortZone ? mapComfortZone(tip, rect) : tip;
      // MediaPipe's order and left/right labels flicker, so hands are followed by position.
      const pointer = this.nearest(raw, matched, rect.width * SAME_HAND_RANGE) ?? this.addPointer();
      matched.add(pointer);
      pointer.position = {
        x: pointer.filterX.next(raw.x, nowMs),
        y: pointer.filterY.next(raw.y, nowMs),
      };
      pointer.seenAt = nowMs;
      const client = { x: rect.left + pointer.position.x, y: rect.top + pointer.position.y };
      if (!pointer.pinched || pointer.target?.closest("[data-ar-magnet]")) {
        Object.assign(client, magnetize(client, this.magnets()));
      }
      pointer.shown = { x: client.x - rect.left, y: client.y - rect.top };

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
    }

    this.pointers
      .filter((pointer) => nowMs - pointer.seenAt > LOST_AFTER_MS)
      .forEach((pointer) => this.drop(pointer));
    return this.pointers.map(({ shown, pinched }) => ({ ...shown, pinched }));
  }

  private magnets(): DOMRect[] {
    return [...this.options.scene.querySelectorAll("[data-ar-magnet]:not(:disabled)")].map((element) =>
      (element.querySelector("[data-ar-magnet-core]") ?? element).getBoundingClientRect()
    );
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
      shown: { x: 0, y: 0 },
      seenAt: 0,
      pinched: false,
      target: null,
      hover: null,
      lastHover: null,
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
    if (this.pair?.kind === "scale") {
      this.pair.scale(this.pinchDistance() / this.pair.startDistance);
    } else if (this.pair) {
      this.trackSpread(this.pair);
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
          new MouseEvent("click", {
            bubbles: true,
            cancelable: true,
            detail: HAND_CLICK_DETAIL,
            clientX: client.x,
            clientY: client.y,
          })
        );
      }
    }
  }

  private pinchDistance(): number {
    const [a, b] = this.pointers.filter((pointer) => pointer.pinched);
    return a && b ? Math.max(1, Math.hypot(a.position.x - b.position.x, a.position.y - b.position.y)) : 1;
  }

  /** Decide what two simultaneous pinches mean; false leaves each hand to act on its own. */
  private startPair(): boolean {
    const pressed = this.pointers.filter((pointer) => pointer.pinched);
    if (pressed.length !== 2 || pressed.some((pointer) => !pointer.target)) {
      return false;
    }
    const targets = pressed.map((pointer) => pointer.target!);
    const [first, second] = targets.map((target) =>
      target.closest("[data-ar-window]")?.getAttribute("data-ar-window")
    );
    let pair: Pair | null = null;
    if (first && first === second) {
      const content = targets.every((target) => target.closest("[data-ar-zoom]"));
      const scale = this.options.onPinchPair(first, content);
      pair = scale && { kind: "scale", startDistance: this.pinchDistance(), scale };
    } else if (targets.every((target) => this.holdsNothing(target))) {
      const [left, right] = [...pressed].sort((a, b) => a.position.x - b.position.x);
      pair = { kind: "spread", left, right, leftX: left.position.x, rightX: right.position.x };
    }
    if (!pair) {
      return false;
    }
    pressed.forEach((pointer) => {
      firePointer("pointercancel", pointer.target!, pointer.id, pointer.position);
    });
    this.pair = pair;
    return true;
  }

  /** The empty scene or the passive body of a window: a pinch there does nothing by itself. */
  private holdsNothing(target: Element): boolean {
    return (
      isSceneBackground(target, this.options.scene) ||
      (target.closest("[data-ar-window]") !== null &&
        !target.closest(`${GRABBABLE}, [data-ar-canvas]`))
    );
  }

  private trackSpread(pair: Extract<Pair, { kind: "spread" }>): void {
    const { width } = this.options.scene.getBoundingClientRect();
    const outward = [pair.leftX - pair.left.position.x, pair.right.position.x - pair.rightX].map(
      (distance) => distance / width
    );
    const total = outward[0] + outward[1];
    const apart = total > 0;
    if (
      Math.abs(total) >= SPREAD_DISTANCE &&
      outward.every((distance) => (apart ? distance : -distance) >= SPREAD_EACH)
    ) {
      // Measured anew from here, so the same pinch can also undo it.
      pair.leftX = pair.left.position.x;
      pair.rightX = pair.right.position.x;
      this.options.onSpread(apart);
    }
  }
}
