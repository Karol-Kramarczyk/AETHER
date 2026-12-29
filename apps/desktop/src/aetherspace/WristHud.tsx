import { useEffect, useState, type Ref } from "react";
import { MicOffIcon, StopIcon } from "../components/icons";
import type { ArContext } from "./registry";

const BUTTON =
  "aether-ar-target flex h-13 items-center gap-1.5 rounded-xl px-3 text-xs font-medium transition disabled:opacity-40";

interface WristHudProps {
  ref: Ref<HTMLDivElement>;
  context: Pick<ArContext, "statusLabel" | "microphoneOn" | "onMuteMicrophone">;
  onStopCamera: () => void;
}

/** Small menu next to a raised palm. The caller moves it, so that following a hand is cheap. */
export function WristHud({ ref, context, onStopCamera }: WristHudProps) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 5000);
    return () => window.clearInterval(id);
  }, []);
  return (
    <div
      ref={ref}
      role="group"
      aria-label="Wrist HUD"
      data-ar-ui=""
      data-testid="ar-wrist-hud"
      className="aether-ar-glass invisible absolute top-0 left-0 flex items-center gap-1.5 rounded-2xl border border-white/12 p-1.5 whitespace-nowrap"
    >
      <p className="px-2.5 leading-tight">
        <time className="block text-lg tabular-nums">
          {now.toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" })}
        </time>
        <span className="block max-w-24 truncate text-[11px] text-white/65">{context.statusLabel}</span>
      </p>
      <button
        type="button"
        data-ar-magnet=""
        disabled={!context.microphoneOn}
        onClick={context.onMuteMicrophone}
        className={`${BUTTON} bg-white/8 hover:bg-white/15`}
      >
        <MicOffIcon /> {context.microphoneOn ? "Wycisz" : "Wyciszony"}
      </button>
      <button
        type="button"
        data-ar-magnet=""
        title="Wyłącz kamerę"
        onClick={onStopCamera}
        className={`${BUTTON} bg-[#E05A6D]/25 text-[#F9C3CA] hover:bg-[#E05A6D]/40`}
      >
        <StopIcon /> Stop
      </button>
    </div>
  );
}
