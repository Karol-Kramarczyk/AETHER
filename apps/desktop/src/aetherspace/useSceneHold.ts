import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import type { Point } from "./handPointer";

export const HOLD_MS = 550;
export const HOLD_TOLERANCE_PX = 40;

/**
 * Press and hold on the empty scene, by pinch or mouse alike. Returns the point being held (for the
 * loading ring) and the handlers; `begin` must be called only for presses on the background.
 */
export function useSceneHold(onHold: (at: Point) => void) {
  const [holdAt, setHoldAt] = useState<Point | null>(null);
  const press = useRef<{ id: number; x: number; y: number; timer: number } | null>(null);

  const cancel = useCallback(() => {
    if (press.current) {
      window.clearTimeout(press.current.timer);
      press.current = null;
      setHoldAt(null);
    }
  }, []);
  useEffect(() => cancel, [cancel]);

  const begin = (e: PointerEvent, at: Point) => {
    cancel();
    const timer = window.setTimeout(() => {
      cancel();
      onHold(at);
    }, HOLD_MS);
    press.current = { id: e.pointerId, x: e.clientX, y: e.clientY, timer };
    setHoldAt(at);
  };
  const move = (e: PointerEvent) => {
    const start = press.current;
    if (start?.id === e.pointerId && Math.hypot(e.clientX - start.x, e.clientY - start.y) > HOLD_TOLERANCE_PX) {
      cancel();
    }
  };
  const end = (e: PointerEvent) => {
    if (press.current?.id === e.pointerId) {
      cancel();
    }
  };
  return { holdAt, begin, move, end, cancel };
}
