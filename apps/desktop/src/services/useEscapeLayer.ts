import { useEffect, useRef } from "react";

/** Higher layers go first: one press of Esc removes exactly one of them. */
export const ESC = { palette: 10, menu: 20, speech: 30, recording: 40 } as const;

/** Return `true` to let the same key press reach other handlers as well. */
type Close = () => boolean | void;
interface Layer {
  priority: number;
  close: { current: Close };
}

const layers: Layer[] = [];

function closeTop(e: KeyboardEvent, from: number, to: number): void {
  if (e.key !== "Escape" || e.defaultPrevented) {
    return;
  }
  // Of two equal layers the newer one is on top.
  const top = layers.reduce<Layer | null>((best, layer) => (!best || layer.priority >= best.priority ? layer : best), null);
  if (!top || top.priority < from || top.priority > to) {
    return;
  }
  e.preventDefault();
  if (top.close.current() !== true) {
    e.stopImmediatePropagation();
  }
}

// Sound comes before every other handler; the rest lets a focused list (e.g. "/" hints) use Esc first.
const onCapture = (e: KeyboardEvent) => closeTop(e, ESC.speech, Infinity);
const onBubble = (e: KeyboardEvent) => closeTop(e, 0, ESC.speech - 1);

export function useEscapeLayer(active: boolean, priority: number, close: Close): void {
  const closeRef = useRef(close);
  closeRef.current = close;
  useEffect(() => {
    if (!active) {
      return;
    }
    const layer = { priority, close: closeRef };
    if (layers.push(layer) === 1) {
      window.addEventListener("keydown", onCapture, true);
      window.addEventListener("keydown", onBubble);
    }
    return () => {
      layers.splice(layers.indexOf(layer), 1);
      if (layers.length === 0) {
        window.removeEventListener("keydown", onCapture, true);
        window.removeEventListener("keydown", onBubble);
      }
    };
  }, [active, priority]);
}
