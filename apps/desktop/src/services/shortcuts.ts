import type { DesktopSettings, GlobalShortcut } from "../types/system";

export const KILL_SWITCH_KEYS = "Ctrl+Alt+F9";
export const PUSH_TO_TALK_KEYS = "Ctrl+Shift+Space";
export const DEFAULT_MIC_KEYS: GlobalShortcut = "Ctrl+Shift+M";

export const DEFAULT_COMMAND_BAR_KEYS = "Alt+P";

/** The same list as in the backend and in the shell. */
export const GLOBAL_SHORTCUTS: GlobalShortcut[] = [
  "Ctrl+Shift+M", "Ctrl+Alt+M", "Ctrl+Alt+N", "Ctrl+Alt+E", "Ctrl+Alt+G", "Ctrl+Alt+Q", "Ctrl+Shift+E", "Ctrl+Alt+F8", "F8",
  "disabled",
];

/** On the Polish keyboard Ctrl+Alt is the right Alt, so these keys also write a letter. */
const POLISH_LETTERS: Record<string, string> = { "Ctrl+Alt+N": "ń", "Ctrl+Alt+E": "ę", "Ctrl+Alt+O": "ó", "Ctrl+Alt+A": "ą" };
export const polishLetter = (keys: string): string | undefined => POLISH_LETTERS[keys];

export type ShortcutField = "mic_shortcut" | "scene_shortcut" | "context_shortcut";

/** What already uses the keys, or `null`. The backend and the shell check it again. */
export function shortcutOwner(
  keys: string,
  field: ShortcutField,
  settings: DesktopSettings | null,
  pushToTalk = PUSH_TO_TALK_KEYS
): string | null {
  if (keys === "disabled") {
    return null;
  }
  const owners: Array<[string | undefined, string]> = [
    [KILL_SWITCH_KEYS, "Kill-Switch"],
    [PUSH_TO_TALK_KEYS, "Push-to-Talk"],
    [pushToTalk, "Push-to-Talk"],
    [settings?.command_bar_shortcut ?? DEFAULT_COMMAND_BAR_KEYS, "Pasek poleceń Orba"],
    [field === "mic_shortcut" ? undefined : settings?.mic_shortcut ?? DEFAULT_MIC_KEYS, "Wyciszenie mikrofonu"],
    [field === "scene_shortcut" ? undefined : settings?.scene_shortcut, "Scena"],
    [field === "context_shortcut" ? undefined : settings?.context_shortcut, "Szybkie akcje schowka przy Orbie"],
  ];
  return owners.find(([taken]) => taken?.toLowerCase() === keys.toLowerCase())?.[1] ?? null;
}

/** Is it the given shortcut? Used inside the window when the shell could not register it. */
export function pressed(event: KeyboardEvent, keys: string | undefined): boolean {
  if (!keys || keys === "disabled") {
    return false;
  }
  const parts = keys.split("+");
  const key = parts[parts.length - 1];
  const code = key.length === 1 ? `Key${key}` : key;
  if (keys === "Alt+P") {
    return event.altKey && !event.shiftKey && event.code === "KeyP";
  }
  return (
    event.ctrlKey === parts.includes("Ctrl") &&
    event.shiftKey === parts.includes("Shift") &&
    event.altKey === parts.includes("Alt") &&
    event.code === code
  );
}
