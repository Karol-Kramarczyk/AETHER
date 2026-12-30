import { useEffect, useRef } from "react";
import { onNativeEvent } from "../../services/tauriBridge";

/** Esc and the Kill-Switch silence a panel that plays its own sound. */
export function useStopAudio(active: boolean, stop: () => void) {
  const stopRef = useRef(stop);
  stopRef.current = stop;
  useEffect(() => {
    if (!active) {
      return;
    }
    const silence = () => stopRef.current();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" || (e.key === "F9" && e.ctrlKey && e.altKey)) {
        silence();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    const unsubscribe = onNativeEvent("aether://kill-switch", silence);
    return () => {
      window.removeEventListener("keydown", onKeyDown, true);
      unsubscribe();
    };
  }, [active]);
}
