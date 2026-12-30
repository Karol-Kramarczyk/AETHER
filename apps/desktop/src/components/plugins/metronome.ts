import type { PluginConfig } from "../../types/system";

export const METERS = ["2/4", "3/4", "4/4", "6/8"] as const;
export type Meter = (typeof METERS)[number];
export const MIN_BPM = 30;
export const MAX_BPM = 240;
const TAP_RESET_MS = 2100;
const MAX_TAPS = 8;

export const clampBpm = (bpm: number) =>
  Math.min(MAX_BPM, Math.max(MIN_BPM, Math.round(Number.isFinite(bpm) ? bpm : MIN_BPM)));

export const beatsIn = (meter: Meter) => Number(meter[0]);

/** Adds a tap and returns the kept taps with the tempo they give (at least two taps needed). */
export function addTap(taps: number[], now: number): { taps: number[]; bpm: number | null } {
  const last = taps[taps.length - 1];
  const kept = last !== undefined && now - last > TAP_RESET_MS ? [now] : [...taps, now].slice(-MAX_TAPS);
  const span = now - kept[0];
  return { taps: kept, bpm: kept.length > 1 && span > 0 ? clampBpm((60000 * (kept.length - 1)) / span) : null };
}

export function savedRhythm(config: PluginConfig): { bpm: number; meter: Meter } {
  const meter = METERS.find((item) => item === config.values.meter) ?? "4/4";
  return { bpm: clampBpm(Number(config.values.bpm)), meter };
}

const TICK_MS = 25;
const AHEAD_SECONDS = 0.12;
/** Browsers run timers of a hidden window only once a second. */
const HIDDEN_AHEAD_SECONDS = 1.5;

/** Plays clicks on the audio clock, so that a busy window cannot make the rhythm drift. */
export class MetronomeEngine {
  bpm = 100;
  meter: Meter = "4/4";
  accent = true;
  volume = 0.6;
  private context: AudioContext | null = null;
  private timer: number | undefined;
  private nextTime = 0;
  private beat = 0;
  private queue: Array<{ time: number; beat: number }> = [];

  get running() {
    return this.context !== null;
  }

  start() {
    if (this.context) {
      return;
    }
    this.context = new AudioContext();
    this.beat = 0;
    this.nextTime = this.context.currentTime + 0.08;
    this.schedule();
    this.timer = window.setInterval(() => this.schedule(), TICK_MS);
  }

  stop() {
    window.clearInterval(this.timer);
    this.queue = [];
    void this.context?.close();
    this.context = null;
  }

  /** Beat that is sounding now, or `null` before the first one. */
  currentBeat(): number | null {
    const now = this.context?.currentTime ?? 0;
    while (this.queue.length > 1 && this.queue[1].time <= now) {
      this.queue.shift();
    }
    return this.queue[0] && this.queue[0].time <= now ? this.queue[0].beat : null;
  }

  private schedule() {
    const context = this.context;
    if (!context) {
      return;
    }
    const until = context.currentTime + (document.hidden ? HIDDEN_AHEAD_SECONDS : AHEAD_SECONDS);
    // After sleep or a long stall continue from now instead of playing the missed beats at once.
    this.nextTime = Math.max(this.nextTime, context.currentTime);
    while (this.nextTime < until) {
      this.beat %= beatsIn(this.meter);
      this.click(context, this.nextTime, this.accent && this.beat === 0);
      this.queue.push({ time: this.nextTime, beat: this.beat });
      this.beat += 1;
      this.nextTime += 60 / this.bpm;
    }
  }

  private click(context: AudioContext, time: number, accented: boolean) {
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    oscillator.frequency.value = accented ? 1600 : 1000;
    gain.gain.setValueAtTime(Math.max(0.0001, this.volume * (accented ? 1 : 0.7)), time);
    gain.gain.exponentialRampToValueAtTime(0.0001, time + 0.05);
    oscillator.connect(gain).connect(context.destination);
    oscillator.start(time);
    oscillator.stop(time + 0.06);
  }
}
