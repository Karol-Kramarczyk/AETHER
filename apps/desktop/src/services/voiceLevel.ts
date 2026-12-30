/** Loudness (0–1) of speech or the microphone, shared so that the ring and the eyes need one stream. */
const listeners = new Set<(level: number) => void>();

export function publishVoiceLevel(level: number): void {
  listeners.forEach((listener) => listener(level));
}

export function onVoiceLevel(listener: (level: number) => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
