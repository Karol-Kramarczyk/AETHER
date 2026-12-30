/**
 * Interface language. Polish is the language of the source, so in Polish nothing extra is loaded. English is a
 * separate chunk that translates texts as they appear in the document (see `i18n/english.ts`).
 */
export type UiLanguage = "pl" | "en";

let language: UiLanguage = "pl";
let english: { translate: (text: string) => string; stop: () => void } | null = null;
const listeners = new Set<() => void>();

export const getLanguage = (): UiLanguage => language;

/** Words of the user in the quotation marks of the current language. */
export const quoted = (text: string): string => (language === "en" ? `"${text}"` : `„${text}”`);

/** For texts that never reach the document: prompts, searches, spoken sentences. */
export const t = (text: string): string => (english ? english.translate(text) : text);

export function onLanguageChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Before the backend answers: the language of the browser, as in `aether.core.language`. */
export const browserLanguage = (): UiLanguage =>
  navigator.language.toLowerCase().startsWith("pl") ? "pl" : "en";

export async function setLanguage(next: UiLanguage): Promise<void> {
  if (next === language) {
    return;
  }
  language = next;
  document.documentElement.lang = next;
  if (next === "en") {
    const { startEnglish } = await import("../i18n/english");
    if (language !== "en" || english) {
      return;
    }
    english = startEnglish();
  } else {
    english?.stop();
    english = null;
  }
  listeners.forEach((listener) => listener());
}
