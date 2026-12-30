import { useSyncExternalStore } from "react";

export interface UndoOffer {
  seq: number;
  text: string;
  run: () => Promise<unknown> | void;
}

/** Lists, palettes and plugin panels offer to undo; the one pill in the main window shows it. */
let offer: UndoOffer | null = null;
const listeners = new Set<() => void>();

function publish(next: UndoOffer | null): void {
  offer = next;
  listeners.forEach((listener) => listener());
}

/** Only for safe R0–R1 changes that were already made and can be put back. */
export function offerUndo(text: string, run: UndoOffer["run"]): void {
  publish({ seq: (offer?.seq ?? 0) + 1, text, run });
}

export function closeUndo(seq: number): void {
  if (offer?.seq === seq) {
    publish(null);
  }
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
export const useUndoOffer = () => useSyncExternalStore(subscribe, () => offer);
