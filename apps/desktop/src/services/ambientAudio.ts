/** Pure Web Audio API focus sound generator (zero audio files, zero network, zero GPU load). */

export type AmbientPreset = "rain" | "brown" | "pink" | "drone";

export const AMBIENT_PRESETS: Array<{ id: AmbientPreset; label: string; hint: string }> = [
  { id: "rain", label: "Deszcz", hint: "Filtrowany szum z delikatnym falowaniem" },
  { id: "brown", label: "Szum brązowy", hint: "Głęboki, ciepły szum do skupienia" },
  { id: "pink", label: "Szum różowy", hint: "Zrównoważone pasmo akustyczne" },
  { id: "drone", label: "Ambientowy dron", hint: "Cichy harmoniczny akord 110 Hz" },
];

class AmbientAudioEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private stopFns: Array<() => void> = [];
  private activePreset: AmbientPreset = "rain";
  private playing = false;
  private volume = 0.35;
  private listeners = new Set<() => void>();

  private emit(): void {
    this.listeners.forEach((fn) => fn());
  }

  subscribe(fn: () => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  getState(): { playing: boolean; preset: AmbientPreset; volume: number } {
    return { playing: this.playing, preset: this.activePreset, volume: this.volume };
  }

  private ensureContext(): AudioContext | null {
    const Ctor =
      typeof window !== "undefined"
        ? window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
        : undefined;
    if (!Ctor) return null;
    if (!this.ctx) {
      this.ctx = new Ctor();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = this.volume * 0.35;
      this.masterGain.connect(this.ctx.destination);
    }
    if (this.ctx.state === "suspended") {
      void this.ctx.resume().catch(() => undefined);
    }
    return this.ctx;
  }

  private clearNodes(): void {
    for (const stop of this.stopFns) {
      try {
        stop();
      } catch {
        // Ignore already-stopped Web Audio nodes
      }
    }
    this.stopFns = [];
  }

  private buildNoiseBuffer(ctx: AudioContext, kind: "rain" | "brown" | "pink"): AudioBuffer {
    const seconds = 2;
    const length = Math.max(1024, Math.floor(ctx.sampleRate * seconds));
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const out = buffer.getChannelData(0);
    if (kind === "brown") {
      let last = 0;
      for (let i = 0; i < length; i += 1) {
        const white = Math.random() * 2 - 1;
        last = (last + 0.02 * white) / 1.02;
        out[i] = Math.max(-1, Math.min(1, last * 3.2));
      }
    } else if (kind === "pink") {
      let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
      for (let i = 0; i < length; i += 1) {
        const white = Math.random() * 2 - 1;
        b0 = 0.99886 * b0 + white * 0.0555179;
        b1 = 0.99332 * b1 + white * 0.0750759;
        b2 = 0.96900 * b2 + white * 0.1538520;
        b3 = 0.86650 * b3 + white * 0.3104856;
        b4 = 0.55000 * b4 + white * 0.5329522;
        b5 = -0.7616 * b5 - white * 0.0168980;
        out[i] = Math.max(-1, Math.min(1, (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.11));
        b6 = white * 0.115926;
      }
    } else {
      for (let i = 0; i < length; i += 1) {
        out[i] = (Math.random() * 2 - 1) * 0.6;
      }
    }
    return buffer;
  }

  start(preset?: AmbientPreset): void {
    if (preset) {
      this.activePreset = preset;
    }
    const ctx = this.ensureContext();
    if (!ctx || !this.masterGain) {
      this.playing = false;
      this.emit();
      return;
    }
    this.clearNodes();
    this.masterGain.gain.value = this.volume * 0.35;

    if (this.activePreset === "drone") {
      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.value = 280;
      filter.connect(this.masterGain);
      const freqs = [110, 110.6, 165];
      for (const f of freqs) {
        const osc = ctx.createOscillator();
        const g = ctx.createGain();
        osc.type = f === 165 ? "sine" : "triangle";
        osc.frequency.value = f;
        g.gain.value = 0.18;
        osc.connect(g).connect(filter);
        osc.start();
        this.stopFns.push(() => {
          osc.stop();
          osc.disconnect();
        });
      }
      this.stopFns.push(() => filter.disconnect());
    } else {
      const source = ctx.createBufferSource();
      source.buffer = this.buildNoiseBuffer(ctx, this.activePreset);
      source.loop = true;
      if (this.activePreset === "rain") {
        const filter = ctx.createBiquadFilter();
        filter.type = "bandpass";
        filter.frequency.value = 1100;
        filter.Q.value = 0.65;
        source.connect(filter).connect(this.masterGain);
        this.stopFns.push(() => filter.disconnect());
      } else {
        source.connect(this.masterGain);
      }
      source.start();
      this.stopFns.push(() => {
        source.stop();
        source.disconnect();
      });
    }

    this.playing = true;
    this.emit();
  }

  stop(): void {
    this.clearNodes();
    if (this.playing) {
      this.playing = false;
      this.emit();
    }
  }

  toggle(): void {
    if (this.playing) this.stop();
    else this.start();
  }

  setPreset(preset: AmbientPreset): void {
    this.activePreset = preset;
    if (this.playing) {
      this.start(preset);
    } else {
      this.emit();
    }
  }

  setVolume(next: number): void {
    this.volume = Math.max(0, Math.min(1, next));
    if (this.masterGain) {
      this.masterGain.gain.value = this.volume * 0.35;
    }
    this.emit();
  }
}

export const ambientAudio = new AmbientAudioEngine();
