/** Plays notes of the keyboard with the Web Audio API. Nothing is recorded or loaded from the network. */
export class ChordPlayer {
  private context: AudioContext | null = null;

  /** Each step is a group of MIDI notes that sound together. */
  play(steps: number[][], stepSeconds: number): void {
    this.stop();
    const context = new AudioContext();
    this.context = context;
    const start = context.currentTime + 0.05;
    steps.forEach((notes, index) =>
      notes.forEach((midi) => {
        const at = start + index * stepSeconds;
        const oscillator = context.createOscillator();
        const gain = context.createGain();
        oscillator.type = "triangle";
        oscillator.frequency.value = 440 * 2 ** ((midi - 69) / 12);
        gain.gain.setValueAtTime(0.0001, at);
        gain.gain.exponentialRampToValueAtTime(0.5 / Math.max(3, notes.length), at + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, at + stepSeconds * 1.25);
        oscillator.connect(gain).connect(context.destination);
        oscillator.start(at);
        oscillator.stop(at + stepSeconds * 1.3);
      })
    );
  }

  stop(): void {
    void this.context?.close();
    this.context = null;
  }
}
