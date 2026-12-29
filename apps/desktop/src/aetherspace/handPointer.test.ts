import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  HAND_CLICK_DETAIL,
  HandPointerController,
  magnetize,
  mapComfortZone,
  OneEuroFilter,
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

  it("highlights the pointed button and clicks it with a pinch, marked as made by hand", () => {
    const button = at("button");
    const details: number[] = [];
    button.addEventListener("click", (e) => details.push(e.detail));
    pointAt(button);
    hands.update(frameWith(handAt(100, 100)), false, 0);
    expect(button).toHaveAttribute("data-hand-hover");
    hands.update(frameWith(handAt(100, 100, { pinch: 0.1 })), false, 33);
    expect(details).toEqual([]);
    hands.update(frameWith(handAt(100, 100)), false, 66);
    expect(details).toEqual([HAND_CLICK_DETAIL]);
  });

  it("keeps the pinch between the two thresholds and for a fist", () => {
    pointAt(at("button"));
    hands.update(frameWith(handAt(100, 100, { pinch: 0.1 })), false, 0);
    expect(hands.update(frameWith(handAt(100, 100, { pinch: 0.35 })), false, 33)[0].pinched).toBe(true);
    expect(hands.update(frameWith(handAt(100, 100, { pinch: null })), false, 66)[0].pinched).toBe(true);
    expect(hands.update(frameWith(handAt(100, 100, { pinch: 0.5 })), false, 99)[0].pinched).toBe(false);
    expect(hands.update(frameWith(handAt(100, 100, { pinch: null })), false, 132)[0].pinched).toBe(false);
  });

  it("sends drags as pointer events and cancels them when the hand disappears", () => {
    const events: string[] = [];
    const handle = at("[data-ar-handle]");
    ["pointerdown", "pointermove", "pointercancel"].forEach((type) =>
      handle.addEventListener(type, () => events.push(type))
    );
    pointAt(handle);
    hands.update(frameWith(handAt(100, 100, { pinch: 0.1 })), false, 0);
    hands.update(frameWith(handAt(150, 100, { pinch: 0.1 })), false, 33);
    hands.update(frameWith(), false, 400);
    expect(events).toEqual(["pointerdown", "pointermove", "pointercancel"]);
  });

  it("can never press anything outside the scene", () => {
    const click = vi.fn();
    outside.addEventListener("click", click);
    outside.addEventListener("pointerdown", click);
    pointAt(outside);
    [1, 0.1, 1].forEach((pinch, i) => hands.update(frameWith(handAt(100, 100, { pinch })), false, i * 33));
    expect(click).not.toHaveBeenCalled();
    expect(outside).not.toHaveAttribute("data-hand-hover");
  });

  it("scales a window pinched with both hands", () => {
    pointAt(at("[data-ar-handle]"));
    const pair = (left: number, right: number) =>
      frameWith(handAt(left, 100, { pinch: 0.1 }), handAt(right, 100, { pinch: 0.1 }));
    hands.update(pair(300, 600), false, 0);
    for (let t = 1; t < 40; t += 1) {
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
    expect(Math.max(...still) - Math.min(...still)).toBeLessThan(3);
    let value = 0;
    for (let i = 60; i < 70; i += 1) {
      value = filter.next(500, i * 33);
    }
    expect(value).toBeGreaterThan(470);
  });
});
