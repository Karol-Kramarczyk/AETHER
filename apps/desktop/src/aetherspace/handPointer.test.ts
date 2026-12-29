import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HAND_CLICK_DETAIL, HandPointerController, OneEuroFilter, toScene } from "./handPointer";
import { frameWith, handAt, installPointerSupport, pointAt } from "./testing";

describe("HandPointerController", () => {
  let scene: HTMLElement;
  let outside: HTMLButtonElement;
  let hands: HandPointerController;
  const scale = vi.fn();
  const onPalmHold = vi.fn();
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
    hands = new HandPointerController({ scene, onPalmHold, onPinchPair });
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
    expect(onPinchPair).toHaveBeenCalledWith("hud");
    expect(scale.mock.lastCall![0]).toBeCloseTo(500 / 300, 1);
  });

  it("reports an open palm once per hold, and not while the hand is waving", () => {
    pointAt(scene);
    const palm = (x: number) => frameWith(handAt(x, 100, { open_palm: true }));
    for (let t = 0; t <= 2000; t += 100) {
      hands.update(palm(100), false, t);
    }
    expect(onPalmHold).toHaveBeenCalledTimes(1);
    hands.update(frameWith(handAt(100, 100)), false, 2100);
    for (let i = 0; i < 20; i += 1) {
      hands.update(palm(i % 2 ? 100 : 200), false, 2200 + i * 100);
    }
    expect(onPalmHold).toHaveBeenCalledTimes(1);
  });
});

describe("hand geometry", () => {
  it("mirrors points and accounts for the cropped preview", () => {
    const picture = { width: 1600, height: 900 };
    expect(toScene([0.25, 0.5], picture, { width: 1600, height: 900 }, true)).toEqual({ x: 1200, y: 450 });
    expect(toScene([0.5, 0.5], picture, { width: 500, height: 500 }, false)).toEqual({ x: 250, y: 250 });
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
