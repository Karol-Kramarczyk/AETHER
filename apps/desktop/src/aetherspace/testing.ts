import { vi } from "vitest";
import type { AetherSpaceFrame, AetherSpaceStatus, HandSteeringStatus, TrackedHand } from "../types/system";

/** jsdom has neither PointerEvent nor a canvas. */
export function installPointerSupport(): void {
  class TestPointerEvent extends MouseEvent {
    readonly pointerId: number;
    readonly pointerType: string;
    constructor(type: string, init: PointerEventInit = {}) {
      super(type, init);
      this.pointerId = init.pointerId ?? 0;
      this.pointerType = init.pointerType ?? "mouse";
    }
  }
  vi.stubGlobal("PointerEvent", TestPointerEvent);
  HTMLCanvasElement.prototype.getContext = () => null;
}

export function pointAt(element: Element | null): void {
  document.elementFromPoint = () => element;
}

/**
 * A hand of 100 px whose cursor (the middle between thumb and index tips) and palm are at the given
 * scene position (scene 1000x500). `pinch` sets the gap between the two tips.
 */
export function handAt(x: number, y: number, extra: Partial<TrackedHand> = {}): TrackedHand {
  const pinch = extra.pinch === undefined ? 1 : extra.pinch;
  const landmarks = Array.from({ length: 21 }, () => [x / 1000, y / 500] as [number, number]);
  const gap = (pinch ?? 0) * 100;
  landmarks[0] = [x / 1000, (y + 50) / 500];
  landmarks[9] = [x / 1000, (y - 50) / 500];
  landmarks[4] = [(x - gap / 2) / 1000, y / 500];
  landmarks[8] = [(x + gap / 2) / 1000, y / 500];
  return { side: "Right", landmarks, open_palm: false, ...extra, pinch };
}

/**
 * An upright open hand with its wrist at the given scene position. A right hand shows its palm when
 * the index finger is on the right of the (unmirrored) picture; `facing: false` turns it around.
 */
export function palmAt(
  x: number,
  y: number,
  { side = "Right", facing = true }: { side?: "Left" | "Right"; facing?: boolean } = {}
): TrackedHand {
  const thumbwards = (side === "Right") === facing ? 1 : -1;
  const hand = handAt(x, y, { side, open_palm: true });
  const put = (index: number, dx: number, dy: number) => {
    hand.landmarks[index] = [(x + dx * thumbwards) / 1000, (y + dy) / 500];
  };
  put(0, 0, 0);
  put(4, 45, -90);
  put(5, 25, -80);
  put(9, 5, -85);
  put(17, -35, -70);
  put(8, 30, -150);
  put(12, 5, -160);
  return hand;
}

export const frameWith = (...hands: TrackedHand[]): AetherSpaceFrame => ({
  seq: 1,
  width: 1000,
  height: 500,
  jpeg: "QUJD",
  hands,
});

const FEATURE = {
  running: false,
  active_mode: null,
  availability_reason: null,
  error: null,
  notice: null,
  cameras: [{ index: 0, name: "Kamera domyślna (0)", available: true }],
};

export const SPACE_OFF: AetherSpaceStatus = {
  ...FEATURE,
  settings: { camera_index: 0, mirror: true, show_skeleton: true, preview_size: "960x540", preview_fps: 30 },
};
export const SPACE_ON: AetherSpaceStatus = { ...SPACE_OFF, running: true, active_mode: "aether_space" };

export const STEERING_OFF: HandSteeringStatus = {
  ...FEATURE,
  settings: {
    camera_index: 0,
    sensitivity: 0.5,
    smoothing: 0.6,
    deadzone: 0.03,
    cursor_enabled: false,
    bindings: {
      open_palm: "pause_resume_task",
      pinch: "scroll",
      swipe_left: "pause_listening",
      swipe_right: "show_orb",
      thumbs_up: "none",
      thumbs_down: "deny_approval",
    },
  },
  last_gesture: null,
  orb_requests: 0,
};
export const STEERING_ON: HandSteeringStatus = {
  ...STEERING_OFF,
  running: true,
  active_mode: "hand_steering",
};
