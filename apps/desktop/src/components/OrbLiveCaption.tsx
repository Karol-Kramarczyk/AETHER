import { useEffect, useState } from "react";

const FADE_MS = 420;

export interface OrbLiveCaptionProps {
  speaking: boolean;
  text: string | null;
  enabled: boolean;
  side?: "left" | "right";
  onVisibleChange?: (visible: boolean) => void;
}

/**
 * Lightweight live TTS caption strip next to the Floating Orb.
 * Animates strictly with opacity and transform; unmounts cleanly after fade-out so the native window shrinks back.
 */
export function OrbLiveCaption({
  speaking,
  text,
  enabled,
  side = "right",
  onVisibleChange,
}: OrbLiveCaptionProps) {
  const cleaned = text?.replace(/\s+/g, " ").trim() ?? "";
  const active = enabled && speaking && cleaned.length > 0;
  const [shown, setShown] = useState<string | null>(active ? cleaned : null);
  const [fading, setFading] = useState(false);

  useEffect(() => {
    if (active) {
      setShown(cleaned);
      setFading(false);
      return;
    }
    if (!shown) {
      return;
    }
    setFading(true);
    const timer = window.setTimeout(() => {
      setShown(null);
      setFading(false);
    }, FADE_MS);
    return () => window.clearTimeout(timer);
  }, [active, cleaned, shown]);

  const visible = Boolean(enabled && shown);
  useEffect(() => {
    onVisibleChange?.(visible);
  }, [onVisibleChange, visible]);

  if (!visible || !shown) {
    return null;
  }

  const words = shown.split(" ");
  const leadCount = Math.max(1, Math.min(words.length, Math.ceil(words.length * 0.65)));
  const lead = words.slice(0, leadCount).join(" ");
  const tail = words.slice(leadCount).join(" ");

  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="Napisy na żywo Orba"
      data-testid="orb-live-caption"
      data-fading={fading ? "true" : "false"}
      className={`aether-float aether-slide-${side} pointer-events-none max-w-[244px] rounded-xl px-2.5 py-1.5 text-[11px] leading-snug text-fg transition duration-300 ${
        fading ? "translate-y-1 opacity-0" : "translate-y-0 opacity-100"
      }`}
    >
      <p className="line-clamp-3 break-words">
        <span className="font-medium text-fg">{lead}</span>
        {tail ? <span className="text-muted"> {tail}</span> : null}
      </p>
    </div>
  );
}
