import { beforeEach, describe, expect, it } from "vitest";
import { frameWith, handAt, palmAt } from "./testing";
import { palmFacesCamera, WristHudTracker } from "./wristTracker";

describe("palmFacesCamera", () => {
  const picture = { width: 1000, height: 500 };
  it.each(["Left", "Right"] as const)("tells the palm of the %s hand from its back", (side) => {
    expect(palmFacesCamera(palmAt(500, 300, { side }), picture)).toBe(true);
    expect(palmFacesCamera(palmAt(500, 300, { side, facing: false }), picture)).toBe(false);
  });

  it("agrees with MediaPipe on a real photo of a right palm", () => {
    // Wrist, index and little finger knuckles measured with the app's own detector.
    const hand = handAt(480, 200);
    hand.landmarks[5] = [0.55, 0.43];
    hand.landmarks[9] = [0.55, 0.39];
    hand.landmarks[17] = [0.53, 0.35];
    expect(palmFacesCamera(hand, { width: 1280, height: 720 })).toBe(true);
  });
});

describe("WristHudTracker", () => {
  let tracker: WristHudTracker;
  const options = { enabled: true, mirror: false, scene: { width: 1000, height: 500 } };
  const hold = (hand: ReturnType<typeof palmAt>, from: number, to: number, extra = {}) => {
    let shown = null;
    for (let t = from; t <= to; t += 50) {
      shown = tracker.update(frameWith(hand), { ...options, ...extra }, t);
    }
    return shown;
  };
  beforeEach(() => {
    tracker = new WristHudTracker();
  });

  it("appears at the wrist after a short hold at either side, never in the middle", () => {
    expect(hold(palmAt(100, 300), 0, 200)).toBeNull();
    expect(hold(palmAt(100, 300), 250, 300)).toMatchObject({ x: 100, y: 300 });
    tracker.reset();
    expect(hold(palmAt(900, 300), 1000, 1500)).toMatchObject({ x: 900 });
    tracker.reset();
    expect(hold(palmAt(500, 300), 2000, 5000)).toBeNull();
  });

  it("follows the mirrored side of the scene", () => {
    expect(hold(palmAt(100, 300), 0, 500, { mirror: true })).toMatchObject({ x: 900 });
  });

  it("stays hidden for the back of the hand, a lowered hand or a closed one, and when switched off", () => {
    expect(hold(palmAt(100, 300, { facing: false }), 0, 1000)).toBeNull();
    const lowered = palmAt(100, 200);
    lowered.landmarks = lowered.landmarks.map(([x, y]) => [0.2 - x, 0.8 - y]); // turned upside down
    expect(hold(lowered, 0, 1000)).toBeNull();
    expect(hold({ ...palmAt(100, 300), open_palm: false }, 0, 1000)).toBeNull();
    expect(hold(palmAt(100, 300), 0, 1000, { enabled: false })).toBeNull();
  });

  it("survives a lost frame but hides soon after the hand is turned or gone", () => {
    hold(palmAt(100, 300), 0, 500);
    expect(tracker.update(frameWith(), options, 600)).not.toBeNull();
    expect(tracker.update(frameWith(palmAt(100, 300, { facing: false })), options, 900)).toBeNull();
  });

  it("holds still while the other hand aims at it", () => {
    hold(palmAt(100, 300), 0, 500);
    expect(hold(palmAt(130, 340), 550, 900, { frozen: true })).toMatchObject({ x: 100, y: 300 });
    expect(hold(palmAt(130, 340), 950, 2000)!.x).toBeCloseTo(130, 0);
  });
});
