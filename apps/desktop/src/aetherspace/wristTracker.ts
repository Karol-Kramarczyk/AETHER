/** Decides when a raised palm at the side of the picture should show the wrist menu. */

import type { AetherSpaceFrame, TrackedHand } from "../types/system";
import { toScene, type Point } from "./handPointer";
import type { ArSize } from "./registry";

/** Share of the scene width, on each side, where the wrist menu may appear. */
export const WRIST_ZONE = 0.22;
/** Once shown it may drift a little further in, so it does not flicker at the border. */
const WRIST_ZONE_KEEP = 0.27;
export const WRIST_SHOW_MS = 250;
export const WRIST_HIDE_MS = 300;
const FOLLOW = 0.25;

/**
 * True when the inside of the hand points at the camera. On an unmirrored picture the index finger
 * of a right hand is then clockwise from the little finger; seen from the back it is the opposite.
 */
export function palmFacesCamera(hand: TrackedHand, picture: ArSize): boolean {
  const from = (index: number) => ({
    x: (hand.landmarks[index][0] - hand.landmarks[0][0]) * picture.width,
    y: (hand.landmarks[index][1] - hand.landmarks[0][1]) * picture.height,
  });
  const [index, middle, little] = [from(5), from(9), from(17)];
  const turn = (index.x * little.y - index.y * little.x) / (middle.x ** 2 + middle.y ** 2 || 1);
  // Close to zero the hand is seen from the side.
  return hand.side === "Right" ? turn < -0.2 : hand.side === "Left" && turn > 0.2;
}

const isRaised = ({ landmarks }: TrackedHand) =>
  landmarks[9][1] < landmarks[0][1] && landmarks[12][1] < landmarks[9][1];

interface WristOptions {
  enabled: boolean;
  mirror: boolean;
  scene: ArSize;
  /** The other hand is aiming at the menu, so it must hold still. */
  frozen?: boolean;
}

export class WristHudTracker {
  private since: number | null = null;
  private seenAt = 0;
  private position: Point | null = null;

  /** Wrist position on the scene while the menu should be visible, otherwise null. */
  update(frame: AetherSpaceFrame, options: WristOptions, nowMs: number): Point | null {
    const { enabled, mirror, scene, frozen } = options;
    if (!enabled) {
      this.reset();
      return null;
    }
    const zone = (this.position ? WRIST_ZONE_KEEP : WRIST_ZONE) * scene.width;
    const hand = frame.hands.find((candidate) => {
      const { x } = toScene(candidate.landmarks[9], frame, scene, mirror);
      return (
        candidate.open_palm &&
        (x < zone || x > scene.width - zone) &&
        isRaised(candidate) &&
        palmFacesCamera(candidate, frame)
      );
    });
    if (!hand) {
      if (!this.position || nowMs - this.seenAt > WRIST_HIDE_MS) {
        this.reset();
      }
      return this.position;
    }
    this.seenAt = nowMs;
    this.since ??= nowMs;
    if (nowMs - this.since < WRIST_SHOW_MS) {
      return null;
    }
    const wrist = toScene(hand.landmarks[0], frame, scene, mirror);
    if (!this.position) {
      this.position = wrist;
    } else if (!frozen) {
      this.position = {
        x: this.position.x + FOLLOW * (wrist.x - this.position.x),
        y: this.position.y + FOLLOW * (wrist.y - this.position.y),
      };
    }
    return this.position;
  }

  reset(): void {
    this.since = null;
    this.position = null;
  }
}
