/** Ultra-subtle Web Audio API optical glass UI sounds (zero audio files, respects DND & hidden window). */

export type GlassSoundKind = "openBar" | "boop" | "routineDone" | "clickAction";

let sharedCtx: AudioContext | null = null;

function getCtx(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor =
    window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  sharedCtx ??= new Ctor();
  if (sharedCtx.state === "suspended") {
    void sharedCtx.resume().catch(() => undefined);
  }
  return sharedCtx;
}

function playTone(
  ctx: AudioContext,
  startFreq: number,
  endFreq: number,
  durationSec: number,
  peakGain: number,
  offsetSec = 0
): void {
  const now = ctx.currentTime + offsetSec;
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = "sine";
  osc.frequency.setValueAtTime(startFreq, now);
  osc.frequency.exponentialRampToValueAtTime(endFreq, now + durationSec);
  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.linearRampToValueAtTime(peakGain, now + 0.008);
  gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);
  osc.connect(gain).connect(ctx.destination);
  osc.start(now);
  osc.stop(now + durationSec + 0.01);
}

export function playGlassSound(kind: GlassSoundKind, options?: { enabled?: boolean; quiet?: boolean }): void {
  if (options?.enabled === false || options?.quiet === true) {
    return;
  }
  if (typeof document !== "undefined" && document.hidden) {
    return;
  }
  const ctx = getCtx();
  if (!ctx) return;
  try {
    if (kind === "openBar") {
      playTone(ctx, 520, 780, 0.055, 0.028);
    } else if (kind === "boop") {
      playTone(ctx, 640, 960, 0.065, 0.032);
    } else if (kind === "routineDone") {
      playTone(ctx, 587.3, 587.3, 0.075, 0.028, 0);
      playTone(ctx, 880, 880, 0.11, 0.03, 0.075);
    } else {
      playTone(ctx, 1180, 720, 0.032, 0.02);
    }
  } catch {
    // Ignore audio synthesis errors in headless/restricted environments
  }
}
