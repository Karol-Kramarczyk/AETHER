import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  HAND_CLICK_DETAIL,
  HandPointerController,
  magnetize,
  mapComfortZone,
  OneEuroFilter,
  PINCH_OFF,
  PINCH_ON,
  pinchGap,
  pinchPoint,
  toScene,
} from "./handPointer";
import { frameWith, handAt, installPointerSupport, pointAt } from "./testing";

describe("HandPointerController", () => {
  let scene: HTMLElement;
  let outside: HTMLButtonElement;
  let hands: HandPointerController;
  const scale = vi.fn();
  const onSpread = vi.fn();
  const onPinchPair = vi.fn(() => scale);
  const at = (selector: string) => scene.querySelector<HTMLElement>(selector)!;

  beforeEach(() => {
    vi.clearAllMocks();
    installPointerSupport();
    document.body.innerHTML = `
      <div id="scene"><section data-ar-window="hud"><div data-ar-handle="move"></div><button>OK</button>
      <div data-ar-canvas></div></section></div><button id="outside">Zatwierdź</button>`;
    scene = document.querySelector("#scene")!;
    outside = document.querySelector("#outside")!;
    scene.getBoundingClientRect = () => ({ left: 0, top: 0, width: 1000, height: 500 }) as DOMRect;
    hands = new HandPointerController({ scene, onSpread, onPinchPair });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    document.body.innerHTML = "";
  });

  /** One frame every 33 ms with the given finger gaps, the hand resting at (100, 100) or moving. */
  const play = (gaps: Array<number | null>, start = 0, place = (_: number): [number, number] => [100, 100]) =>
    gaps.map((pinch, i) => hands.update(frameWith(handAt(...place(i), { pinch })), false, start + i * 33)[0]);

  it("highlights the pointed button and clicks it with a pinch, marked as made by hand", () => {
    const button = at("button");
    const details: number[] = [];
    button.addEventListener("click", (e) => details.push(e.detail));
    pointAt(button);
    hands.update(frameWith(handAt(100, 100)), false, 0);
    expect(button).toHaveAttribute("data-hand-hover");
    play([0.1, 0.1], 33);
    expect(details).toEqual([]);
    play([1, 1], 99);
    expect(details).toEqual([HAND_CLICK_DETAIL]);
  });

  it("keeps the pinch between the two thresholds and for a fist", () => {
    pointAt(at("button"));
    const states = play([0.1, 0.1, 0.35, null, 0.5, 0.5, null, 0.35]).map(({ pinched }) => pinched);
    expect(states).toEqual([false, true, true, true, true, false, false, false]);
  });

  it("does not flicker when the gap jumps around a threshold or for a single bad frame", () => {
    const button = at("button");
    const events: string[] = [];
    ["pointerdown", "pointerup", "click"].forEach((type) => button.addEventListener(type, () => events.push(type)));
    pointAt(button);
    play([0.6, PINCH_ON - 0.02, PINCH_ON + 0.02, PINCH_ON - 0.02, 0.6, 0.1, 0.6]);
    expect(events).toEqual([]);
    play([0.1, 0.1, 0.9, 0.1, PINCH_OFF + 0.02, PINCH_OFF - 0.02, 0.1], 300);
    expect(events).toEqual(["pointerdown"]);
    play([1, 1], 600);
    expect(events).toEqual(["pointerdown", "pointerup", "click"]);
  });

  it("clicks the button aimed at even when closing the fingers drags the hand off it", () => {
    const button = at("button");
    const click = vi.fn();
    button.addEventListener("click", click);
    // A button only 12 px wide; anything beside it is the empty scene.
    document.elementFromPoint = (x) => (Math.abs(x - 100) <= 6 ? button : scene);
    play(Array(10).fill(1));
    const slide = [0, 6, 12, 18, 22, 25, 25, 28, 30];
    const cursors = play([0.9, 0.7, 0.45, 0.2, 0.1, 0.1, 0.3, 0.7, 1], 330, (i) => [100 + slide[i], 100]);
    expect(click).toHaveBeenCalledTimes(1);
    expect(click.mock.calls[0][0].clientX).toBeCloseTo(100, 0);
    expect(cursors.filter(({ pinched }) => pinched).every(({ x }) => Math.abs(x - 100) < 1)).toBe(true);
  });

  it("presses where a moving hand arrived, not where it set off", () => {
    const downs: number[] = [];
    scene.addEventListener("pointerdown", (e) => downs.push(e.clientX));
    pointAt(scene);
    play(Array(10).fill(1));
    play([0.8, 0.6, 0.4, 0.2, 0.1], 330, (i) => [100 + 80 * (i + 1), 100]);
    expect(downs).toHaveLength(1);
    expect(downs[0]).toBeGreaterThan(300);
  });

  it("starts a drag from the anchor without a jump and ends it where the hand is", () => {
    const xs: number[] = [];
    const handle = at("[data-ar-handle]");
    ["pointerdown", "pointermove", "pointerup"].forEach((type) =>
      handle.addEventListener(type, (e) => xs.push((e as PointerEvent).clientX))
    );
    pointAt(handle);
    play(Array(40).fill(0.1), 0, (i) => [100 + 5 * Math.min(i, 30), 100]);
    play([1, 1], 40 * 33, () => [250, 100]);
    expect(xs[0]).toBeCloseTo(100, 0);
    const steps = xs.slice(1).map((x, i) => x - xs[i]);
    expect(Math.max(...steps)).toBeLessThan(15);
    expect(xs.at(-1)).toBeCloseTo(250, -1);
  });

  it("sends drags as pointer events and cancels them when the hand disappears", () => {
    const events: string[] = [];
    const handle = at("[data-ar-handle]");
    ["pointerdown", "pointermove", "pointercancel"].forEach((type) =>
      handle.addEventListener(type, () => events.push(type))
    );
    pointAt(handle);
    play([0.1, 0.1, 0.1], 0, (i) => [i < 2 ? 100 : 150, 100]);
    hands.update(frameWith(), false, 400);
    expect(events).toEqual(["pointerdown", "pointermove", "pointercancel"]);
  });

  it("can never press anything outside the scene", () => {
    const click = vi.fn();
    outside.addEventListener("click", click);
    outside.addEventListener("pointerdown", click);
    pointAt(outside);
    play([1, 0.1, 0.1, 1, 1]);
    expect(click).not.toHaveBeenCalled();
    expect(outside).not.toHaveAttribute("data-hand-hover");
  });

  it("scales a window pinched with both hands", () => {
    pointAt(at("[data-ar-handle]"));
    const pair = (left: number, right: number) =>
      frameWith(handAt(left, 100, { pinch: 0.1 }), handAt(right, 100, { pinch: 0.1 }));
    [0, 33].forEach((t) => hands.update(pair(300, 600), false, t));
    for (let t = 2; t < 40; t += 1) {
      hands.update(pair(200, 700), false, t * 33);
    }
    expect(onPinchPair).toHaveBeenCalledWith("hud", false);
    expect(onSpread).not.toHaveBeenCalled();
    expect(scale.mock.lastCall![0]).toBeCloseTo(500 / 300, 1);
  });

  /** Both hands pinch at the first positions, then glide to the last ones. */
  const pinchBoth = (from: [number, number], to: [number, number], start = 0) => {
    for (let t = 0; t < 40; t += 1) {
      const at = (i: number) => from[i] + (to[i] - from[i]) * Math.min(1, t / 20);
      hands.update(
        frameWith(handAt(at(0), 100, { pinch: 0.1 }), handAt(at(1), 100, { pinch: 0.1 })),
        false,
        start + t * 33
      );
    }
  };

  it("spreads with two empty-handed pinches moving apart and gathers when they come back", () => {
    pointAt(scene);
    pinchBoth([450, 600], [250, 800]);
    expect(onSpread.mock.calls).toEqual([[true]]);
    pinchBoth([250, 800], [450, 600], 1400);
    expect(onSpread.mock.calls).toEqual([[true], [false]]);
    expect(onPinchPair).not.toHaveBeenCalled();
  });

  it("does not spread when only one hand moves, or when a hand holds something", () => {
    pointAt(scene);
    pinchBoth([450, 600], [450, 950]);
    expect(onSpread).not.toHaveBeenCalled();

    hands.reset();
    document.elementFromPoint = (x) => (x < 500 ? at("[data-ar-handle]") : scene);
    pinchBoth([450, 600], [250, 800], 5000);
    expect(onSpread).not.toHaveBeenCalled();
    expect(onPinchPair).not.toHaveBeenCalled();
  });

  it("tells zooming the content of a window apart from resizing it", () => {
    at("[data-ar-canvas]").setAttribute("data-ar-zoom", "");
    pointAt(at("[data-ar-canvas]"));
    pinchBoth([300, 600], [200, 700]);
    expect(onPinchPair).toHaveBeenCalledWith("hud", true);
  });

  it("treats an open palm as a neutral pose", () => {
    pointAt(scene);
    const fired = vi.fn();
    ["pointerdown", "pointerup", "click"].forEach((type) => scene.addEventListener(type, fired));
    for (let t = 0; t <= 3000; t += 100) {
      const [cursor] = hands.update(frameWith(handAt(100, 100, { open_palm: true })), false, t);
      expect(cursor).toEqual({ x: 100, y: 100, pinched: false });
    }
    expect(fired).not.toHaveBeenCalled();
    expect(onSpread).not.toHaveBeenCalled();
  });

  it("pulls the cursor into a dock button that is a few pixels away", () => {
    const button = at("button");
    button.setAttribute("data-ar-magnet", "");
    button.getBoundingClientRect = () => ({ left: 200, right: 260, top: 100, bottom: 160 }) as DOMRect;
    document.elementFromPoint = (x, y) =>
      x >= 200 && x <= 260 && y >= 100 && y <= 160 ? button : scene;
    const [near] = hands.update(frameWith(handAt(194, 130)), false, 0);
    expect(near.x).toBe(206);
    expect(button).toHaveAttribute("data-hand-hover");
    hands.reset();
    expect(hands.update(frameWith(handAt(170, 130)), false, 500)[0].x).toBeCloseTo(170);
  });
});

describe("hand geometry", () => {
  it("puts the cursor in the middle between thumb and index tips, open or closed", () => {
    for (const pinch of [0, 0.3, 1, 1.6]) {
      expect(pinchPoint(handAt(400, 200, { pinch }))[0]).toBeCloseTo(0.4);
      expect(pinchPoint(handAt(400, 200, { pinch }))[1]).toBeCloseTo(0.4);
    }
    const uneven = handAt(400, 200);
    uneven.landmarks[4] = [0.2, 0.6];
    uneven.landmarks[8] = [0.4, 0.2];
    expect(pinchPoint(uneven)[0]).toBeCloseTo(0.3);
    expect(pinchPoint(uneven)[1]).toBeCloseTo(0.4);
  });

  it("measures the gap relative to the hand size, in any direction and at any distance", () => {
    const picture = { width: 1600, height: 900 };
    // Palm length and finger gap in pixels; the gap lies across or along the palm.
    const hand = (palm: number, gap: number, across: boolean) => {
      const result = handAt(0, 0);
      result.landmarks = result.landmarks.map(() => [0.5, 0.5]);
      result.landmarks[9] = [0.5, 0.5 - palm / picture.height];
      result.landmarks[8] = across ? [0.5 + gap / picture.width, 0.5] : [0.5, 0.5 + gap / picture.height];
      return result;
    };
    for (const palm of [60, 200, 500]) {
      expect(pinchGap(hand(palm, palm / 4, true), picture)).toBeCloseTo(0.25);
      expect(pinchGap(hand(palm, palm / 4, false), picture)).toBeCloseTo(0.25);
    }
    // A palm leaning towards the camera looks short, but its width still gives the size.
    const leaning = hand(40, 40, true);
    leaning.landmarks[5] = [0.5 + 80 / picture.width, 0.5];
    leaning.landmarks[17] = [0.5 - 80 / picture.width, 0.5];
    expect(pinchGap(leaning, picture)).toBeCloseTo(0.2);
    expect(pinchGap({ ...leaning, pinch: null }, picture)).toBeNull();
  });

  it("mirrors points and accounts for the cropped preview", () => {
    const picture = { width: 1600, height: 900 };
    expect(toScene([0.25, 0.5], picture, { width: 1600, height: 900 }, true)).toEqual({ x: 1200, y: 450 });
    expect(toScene([0.5, 0.5], picture, { width: 500, height: 500 }, false)).toEqual({ x: 250, y: 250 });
  });

  it("stretches the comfortable zone over the whole scene", () => {
    const scene = { width: 1000, height: 500 };
    const cases = [[80, 30, 0, 0], [920, 430, 1000, 500], [500, 230, 500, 250], [990, 499, 1000, 500]];
    for (const [x, y, toX, toY] of cases) {
      const mapped = mapComfortZone({ x, y }, scene);
      expect(mapped.x).toBeCloseTo(toX);
      expect(mapped.y).toBeCloseTo(toY);
    }
  });

  it("magnetizes smoothly and ignores distant targets", () => {
    const target = { left: 100, right: 160, top: 100, bottom: 160 };
    expect(magnetize({ x: 130, y: 130 }, [target])).toEqual({ x: 130, y: 130 });
    expect(magnetize({ x: 80, y: 130 }, [target])).toEqual({ x: 80, y: 130 });
    expect(magnetize({ x: 84.1, y: 130 }, [target]).x).toBeCloseTo(84.4, 0);
    expect(magnetize({ x: 94, y: 130 }, [target]).x).toBe(106);
  });

  it("removes jitter but follows a fast move", () => {
    const filter = new OneEuroFilter();
    const still = Array.from({ length: 60 }, (_, i) => filter.next(100 + (i % 2 ? 3 : -3), i * 33)).slice(30);
    expect(Math.max(...still) - Math.min(...still)).toBeLessThan(2);
    let value = 0;
    for (let i = 60; i < 70; i += 1) {
      value = filter.next(500, i * 33);
    }
    expect(value).toBeGreaterThan(470);
  });
});
