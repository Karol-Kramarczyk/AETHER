import type { MicrophoneState } from "../types/system";
import { MicIcon, MicOffIcon } from "./icons";

/** One click mutes the microphone in Windows and in AETHER at the same time. */
export function MicrophoneButton({
  microphone,
  shortcut,
  onToggle,
  className,
}: {
  microphone: MicrophoneState;
  shortcut?: string;
  onToggle: () => void;
  className: string;
}) {
  const { muted, device, note } = microphone;
  const keys = shortcut && shortcut !== "disabled" ? ` (${shortcut})` : "";
  const action = `${muted ? "Włącz mikrofon" : "Wycisz mikrofon"}${keys}`;
  return (
    <button
      type="button"
      data-testid="mic-mute-btn"
      aria-pressed={muted}
      aria-label={action}
      title={[action, device, note].filter(Boolean).join(" · ")}
      onClick={onToggle}
      className={`${className} ${muted ? "bg-warn/20 text-warn-text" : "text-muted hover:bg-tint/8 hover:text-fg"}`}
    >
      {muted ? <MicOffIcon /> : <MicIcon />}
    </button>
  );
}

export function MicMutedMark({ className = "" }: { className?: string }) {
  return (
    <span
      data-testid="mic-muted-mark"
      className={`rounded-full border border-warn/50 bg-solid px-1.5 py-px font-mono text-[9px] leading-tight tracking-wide whitespace-nowrap text-warn-text ${className}`}
    >
      MIC MUTED
    </span>
  );
}
