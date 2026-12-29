import { useRef, type PointerEvent } from "react";
import { isHandEvent } from "./handPointer";

const SPEED_WINDOW_MS = 120;
/** Holding still for this long before letting go means the thing was put down, not thrown. */
const STILL_MS = 70;

interface DragOptions {
  onStart?: (e: PointerEvent<HTMLElement>) => void;
  /** Distance from the starting point. */
  onMove: (dx: number, dy: number, e: PointerEvent<HTMLElement>) => void;
  /** Speed at the moment of letting go, in px/s. Not called when the drag is cancelled. */
  onEnd?: (vx: number, vy: number) => void;
}

/** Pointer drag that works the same for the mouse and for a pinching hand. */
export function usePointerDrag({ onStart, onMove, onEnd }: DragOptions) {
  const drag = useRef<{ id: number; samples: Array<{ x: number; y: number; t: number }> } | null>(null);
  const origin = useRef({ x: 0, y: 0 });
  return {
    onPointerDown: (e: PointerEvent<HTMLElement>) => {
      if (e.button !== 0 || drag.current) {
        return;
      }
      origin.current = { x: e.clientX, y: e.clientY };
      drag.current = { id: e.pointerId, samples: [{ ...origin.current, t: performance.now() }] };
      if (!isHandEvent(e)) {
        e.currentTarget.setPointerCapture?.(e.pointerId);
      }
      onStart?.(e);
    },
    onPointerMove: (e: PointerEvent<HTMLElement>) => {
      if (drag.current?.id !== e.pointerId) {
        return;
      }
      const now = performance.now();
      drag.current.samples = [
        ...drag.current.samples.filter(({ t }) => now - t <= SPEED_WINDOW_MS),
        { x: e.clientX, y: e.clientY, t: now },
      ];
      onMove(e.clientX - origin.current.x, e.clientY - origin.current.y, e);
    },
    onPointerUp: (e: PointerEvent<HTMLElement>) => {
      if (drag.current?.id !== e.pointerId) {
        return;
      }
      const { samples } = drag.current;
      drag.current = null;
      const [first, last] = [samples[0], samples[samples.length - 1]];
      const seconds = (last.t - first.t) / 1000;
      const thrown = seconds > 0.01 && performance.now() - last.t < STILL_MS;
      onEnd?.(thrown ? (last.x - first.x) / seconds : 0, thrown ? (last.y - first.y) / seconds : 0);
    },
    onPointerCancel: (e: PointerEvent<HTMLElement>) => {
      if (drag.current?.id === e.pointerId) {
        drag.current = null;
      }
    },
  };
}
