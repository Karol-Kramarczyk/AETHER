import type { ClipboardActionType } from "../types/system";

/** The same names everywhere; the backend uses them in the question about consent. */
export const CLIPBOARD_AI_ACTIONS: ReadonlyArray<{ id: ClipboardActionType; label: string }> = [
  { id: "translate", label: "Przetłumacz (PL ↔ EN)" },
  { id: "fix", label: "Popraw styl i gramatykę" },
  { id: "shorten", label: "Skróć (TL;DR)" },
  { id: "explain", label: "Wyjaśnij prosto" },
];
