import { ENABLE_AETHER_SPACE } from "../config/features";
import type { PersonaId, PersonaMode, ResponseStyle, VoiceEffect } from "../types/system";
import { fold } from "./text";

/** Expressions of the Orb; `idle` goes back to the ordinary face. */
export type OrbFeeling = "happy" | "thinking" | "surprised" | "sleepy" | "worry" | "boop";
const MOODS: Array<{ id: OrbFeeling | "idle"; label: string }> = [
  { id: "idle", label: "Zwykła mina" },
  { id: "happy", label: "Radość" },
  { id: "thinking", label: "Namysł" },
  { id: "surprised", label: "Zdziwienie" },
  { id: "sleepy", label: "Senność" },
  { id: "worry", label: "Zmartwienie" },
  { id: "boop", label: "Szturchnij Orba" },
];

export type SlashAction =
  /** Sent through the ordinary command router. */
  | { type: "command"; command: string }
  | { type: "clip" | "space" | "new" | "clear" | "export" | "ocr" | "voice-note" | "help" | "pick" }
  /** Without `muted` it switches to the other state. */
  | { type: "mute"; muted?: boolean }
  /** The vault of notes: opens it, saves the text or looks for it. */
  | { type: "note"; mode: "open" | "add" | "search"; text: string }
  | { type: "scratchpad"; text: string }
  | { type: "hud" | "audit" }
  | { type: "rubberduck"; text: string }
  | { type: "roast-code"; code: string }
  | { type: "decide"; options: string[] }
  | { type: "persona"; persona: PersonaId }
  | { type: "mood"; mood: OrbFeeling | "idle" }
  | { type: "ask-docs"; question: string }
  /** Without a name it opens the list. */
  | { type: "routine"; name: string }
  | { type: "voice"; effect: VoiceEffect }
  | { type: "style"; style: ResponseStyle }
  | { type: "run"; name: string }
  | { type: "plugin"; id: string; tool?: string }
  | { type: "error"; message: string };

export interface SlashContext {
  /** Names of scenes and saved window layouts. */
  scenes: string[];
  /** Enabled plugins only. */
  plugins: Array<{ id: string; name: string; tools: Array<{ name: string; title?: string }> }>;
}

export interface SlashSuggestion {
  value: string;
  hint: string;
  /** Ready to run without further arguments. */
  complete: boolean;
}

export const COMMANDS: Array<{ name: string; args?: string; hint: string }> = [
  { name: "timer", args: "<czas> [opis] | pomodoro | list | cancel", hint: "Timer i Pomodoro, np. /timer 25m nauka" },
  { name: "note", args: "[dodaj|szukaj] [tekst]", hint: "Skarbiec Notatek: zapis i wyszukiwanie, lokalnie" },
  { name: "hud", hint: "Zasoby na żywo, procesy, porty, mikrofon i timery" },
  { name: "brief", hint: "Szybki raport dnia" },
  { name: "briefing", hint: "Meldunek: stan komputera, timery, mikrofon, porty i git" },
  { name: "audit", hint: "Centrum Audytu: co zrobiły narzędzia, blokady R4, cofanie" },
  { name: "mute", args: "[on|off]", hint: "Wycisz lub włącz mikrofon w Windows i AETHER-ze" },
  { name: "wycisz", args: "[on|off]", hint: "To samo co /mute" },
  { name: "pick", hint: "Szklany Color Picker (#HEX/RGB/HSL) i linijka w pikselach" },
  { name: "karteczka", args: "[tekst]", hint: "Szybka karteczka (Scratchpad) obok Orba" },
  { name: "rubberduck", args: "<problem>", hint: "Tryb kaczuszki: 2–3 pytania naprowadzające zamiast gotowca" },
  { name: "roast-code", args: "<kod>", hint: "Rzeczowy, lekko sarkastyczny code review z priorytetami" },
  { name: "decide", args: "<opcja 1 | opcja 2>", hint: "Macierz plusów/minusów, ryzyka i werdykt (2–4 opcje)" },
  { name: "persona", args: "<tryb>", hint: "Persona: konkret, nauczyciel, senior, minimal" },
  { name: "clip", hint: "Historia schowka" },
  { name: "clear", hint: "Wyczyść czat z widoku" },
  { name: "ask-docs", args: "<pytanie>", hint: "Zapytaj o swoje pliki i notatki (R2)" },
  { name: "ocr", hint: "Zaznacz obszar i skopiuj tekst, bez sieci" },
  { name: "routine", args: "[nazwa]", hint: "Rutyny: lista albo uruchomienie jednej" },
  ...(ENABLE_AETHER_SPACE ? [{ name: "space", hint: "Otwórz AetherSpace" }] : []),
  { name: "new", hint: "Nowa rozmowa" },
  { name: "export", hint: "Zapisz bieżącą rozmowę jako .md" },
  { name: "voice", args: "<tryb>", hint: "Efekt głosu" },
  { name: "voice-note", hint: "Nagraj notatkę głosową, do 60 s" },
  { name: "style", args: "<styl>", hint: "Długość odpowiedzi" },
  { name: "run", args: "<scena>", hint: "Uruchom scenę lub układ okien" },
  { name: "plugin", args: "<id> [akcja]", hint: "Otwórz wtyczkę" },
  { name: "mood", args: "<mina>", hint: "Mina Orba, np. /mood boop" },
  { name: "help", hint: "Ściąga: skróty, gesty i komendy" },
];

/** The manner of every answer; `protocol` is the default. Shown in the header and in Ustawienia → AI. */
export const PERSONA_MODES: Array<{ value: PersonaMode; label: string }> = [
  { value: "protocol", label: "Protokół" },
  { value: "concise", label: "Rzeczowy" },
  { value: "natural", label: "Standardowy" },
];

export const PERSONA_OPTIONS: Array<{ id: PersonaId; slash: string; label: string }> = [
  { id: "konkret", slash: "konkret", label: "Konkret" },
  { id: "nauczyciel", slash: "nauczyciel", label: "Nauczyciel" },
  { id: "senior_dev", slash: "senior", label: "Senior Dev" },
  { id: "minimal", slash: "minimal", label: "Minimal" },
];

export function parseDecideOptions(raw: string): string[] {
  const cleaned = raw.trim();
  if (!cleaned) return [];
  const splitter = cleaned.includes("|") ? /\s*\|\s*/ : cleaned.includes(";") ? /\s*;\s*/ : /\s+vs\.?\s+/i;
  return cleaned.split(splitter).map((s) => s.trim()).filter(Boolean);
}

export const VOICE_EFFECTS: Array<{ id: VoiceEffect; slash: string; label: string; description: string }> = [
  { id: "aether_ai", slash: "aether", label: "AETHER AI (lekko syntetyczny)", description: "Domyślny. Wyraźny głos z bardzo cichym odbiciem po 12 ms." },
  { id: "natural", slash: "naturalny", label: "Naturalny", description: "Bez zmian, tak jak mówi silnik." },
  { id: "assistant", slash: "asystent", label: "Asystent AI", description: "Lekko cyfrowy, czysty głos z krótkim echem." },
  { id: "robot", slash: "robot", label: "Lekki robot", description: "Metaliczna barwa, słowa pozostają zrozumiałe." },
  { id: "radio", slash: "radio", label: "Radio / Taktyczny", description: "Wąskie pasmo jak z krótkofalówki." },
];

const STYLES: Array<{ id: ResponseStyle; slash: string; label: string }> = [
  { id: "short", slash: "krotki", label: "Krótkie odpowiedzi" },
  { id: "normal", slash: "normalny", label: "Zwykłe odpowiedzi" },
  { id: "detailed", slash: "szczegolowy", label: "Szczegółowe odpowiedzi" },
];

const UNIT_SECONDS: Record<string, number> = { h: 3600, g: 3600, m: 60, s: 1 };
const DURATION_PART = /^(\d{1,4}(?:[.,]\d+)?)\s*(godz\w*|h|min\w*|m|sek\w*|s)(?=[\s\d]|$)\s*/i;
const MAX_TIMER_SECONDS = 24 * 3600;

/** "10m herbata", "1h30m", "5:00 jajka" or a bare number of minutes. */
export function parseTimer(text: string): { seconds: number; label: string } | null {
  let rest = text.trim();
  let seconds = 0;
  const clock = /^(\d{1,3}):([0-5]\d)(?=\s|$)\s*/.exec(rest);
  if (clock) {
    seconds = Number(clock[1]) * 60 + Number(clock[2]);
    rest = rest.slice(clock[0].length);
  } else {
    for (let part = DURATION_PART.exec(rest); part; part = DURATION_PART.exec(rest)) {
      seconds += Number(part[1].replace(",", ".")) * UNIT_SECONDS[part[2][0].toLowerCase()];
      rest = rest.slice(part[0].length);
    }
    const minutes = seconds === 0 ? /^(\d{1,4})(?=\s|$)\s*/.exec(rest) : null;
    if (minutes) {
      seconds = Number(minutes[1]) * 60;
      rest = rest.slice(minutes[0].length);
    }
  }
  seconds = Math.round(seconds);
  return seconds >= 1 && seconds <= MAX_TIMER_SECONDS ? { seconds, label: rest.trim() } : null;
}

function spokenDuration(seconds: number): string {
  const parts: Array<[number, string]> = [
    [Math.floor(seconds / 3600), "godz"],
    [Math.floor((seconds % 3600) / 60), "min"],
    [seconds % 60, "sek"],
  ];
  return parts
    .filter(([amount]) => amount > 0)
    .map(([amount, unit]) => `${amount} ${unit}`)
    .join(" ");
}

const TIMER_LIST = new Set(["list", "lista", "pokaz"]);
const TIMER_CANCEL = new Set(["cancel", "anuluj", "stop"]);
const TIMER_PAUSE = new Set(["pause", "pauza", "wstrzymaj"]);
const TIMER_RESUME = new Set(["resume", "wznow"]);

/** Everything after "/timer", said the way the ordinary router understands it. */
function timerCommand(args: string): SlashAction {
  const [first = "", ...others] = args.split(/\s+/);
  const word = fold(first);
  const rest = others.join(" ");
  if (TIMER_LIST.has(word)) {
    return { type: "command", command: "ile zostało czasu" };
  }
  if (TIMER_CANCEL.has(word)) {
    return { type: "command", command: rest ? `anuluj timer ${rest}` : "anuluj timer" };
  }
  if (TIMER_PAUSE.has(word)) {
    return { type: "command", command: "wstrzymaj timer" };
  }
  if (TIMER_RESUME.has(word)) {
    return { type: "command", command: "wznów timer" };
  }
  if (word === "pomodoro") {
    return /^(?:\d{1,3}\/\d{1,2})?\s*(?:dnd)?$/i.test(rest)
      ? { type: "command", command: `pomodoro ${rest.toLowerCase()}`.trim() }
      : error("Wpisz /timer pomodoro, /timer pomodoro 50/10 albo /timer pomodoro 25/5 dnd.");
  }
  const timer = parseTimer(args);
  if (!timer) {
    return error("Podaj czas od 1 sekundy do 24 godzin, np. /timer 10m herbata.");
  }
  const span = spokenDuration(timer.seconds);
  return { type: "command", command: timer.label ? `ustaw timer na ${span}: ${timer.label}` : `ustaw timer na ${span}` };
}

const NOTE_MODES: Record<string, "add" | "search"> = {
  dodaj: "add", zapisz: "add", add: "add", save: "add",
  szukaj: "search", znajdz: "search", search: "search", find: "search",
};

function noteAction(args: string): SlashAction {
  const [, first, rest] = /^(\S*)\s*([\s\S]*)$/.exec(args)!;
  const mode = Object.hasOwn(NOTE_MODES, fold(first)) ? NOTE_MODES[fold(first)] : undefined;
  if (mode) {
    return rest || mode === "search"
      ? { type: "note", mode, text: rest }
      : error("Podaj treść notatki, np. /note dodaj ffmpeg -i film.mp4 audio.wav");
  }
  return args ? { type: "note", mode: "add", text: args } : { type: "note", mode: "open", text: "" };
}

function error(message: string): SlashAction {
  return { type: "error", message };
}

/** `null` when the text is not a slash command at all. */
export function parseSlash(input: string): SlashAction | null {
  const match = /^\/(\S*)\s*([\s\S]*)$/.exec(input.trim());
  if (!match) {
    return null;
  }
  const name = fold(match[1]);
  const args = match[2].trim();
  switch (name) {
    case "timer":
      return timerCommand(args);
    case "briefing":
      return { type: "command", command: "zrób briefing" };
    case "brief":
      return { type: "command", command: "szybki raport" };
    case "ask-docs":
      return args ? { type: name, question: args } : error("Podaj pytanie, np. /ask-docs kiedy jest sprawdzian z fizyki?");
    case "routine":
      return { type: name, name: args };
    case "space":
      return ENABLE_AETHER_SPACE
        ? { type: "space" }
        : error("Moduł AetherSpace AR pojawi się w kolejnej aktualizacji.");
    case "pick":
    case "clip":
    case "new":
    case "clear":
    case "export":
    case "ocr":
    case "voice-note":
    case "help":
    case "hud":
    case "audit":
      return { type: name };
    case "mute":
    case "wycisz": {
      const state = fold(args);
      if (!state) {
        return { type: "mute" };
      }
      return state === "on" || state === "off"
        ? { type: "mute", muted: state === "on" }
        : error("Wpisz /mute, /mute on albo /mute off.");
    }
    case "wyczysc":
      return { type: "clear" };
    case "note":
      return noteAction(args);
    case "karteczka":
      return { type: "scratchpad", text: args };
    case "rubberduck":
      return args
        ? { type: "rubberduck", text: args }
        : error("Opisz problem po /rubberduck, np. /rubberduck pętla kończy się za wcześnie.");
    case "roast-code":
      return args
        ? { type: "roast-code", code: args }
        : error("Wklej fragment kodu po /roast-code.");
    case "decide": {
      const options = parseDecideOptions(args);
      return options.length >= 2 && options.length <= 4
        ? { type: "decide", options }
        : error("Podaj od 2 do 4 opcji rozdzielonych znakiem |, np. /decide React | Vue | Svelte.");
    }
    case "persona": {
      const found =
        args &&
        PERSONA_OPTIONS.find(
          (item) => item.slash.startsWith(fold(args)) || item.id.startsWith(fold(args)) || fold(item.label).startsWith(fold(args))
        );
      return found
        ? { type: "persona", persona: found.id }
        : error("Wybierz personę: konkret, nauczyciel, senior albo minimal.");
    }
    case "mood": {
      const mood = MOODS.find((item) => item.id === fold(args || "idle"));
      return mood ? { type: "mood", mood: mood.id } : error(`Wybierz minę: ${MOODS.map((item) => item.id).join(", ")}.`);
    }
    case "voice": {
      const effect = args && VOICE_EFFECTS.find((item) => item.slash.startsWith(fold(args)) || item.id === fold(args));
      return effect
        ? { type: "voice", effect: effect.id }
        : error("Wybierz efekt: aether, naturalny, asystent, robot albo radio.");
    }
    case "style": {
      const style = args && STYLES.find((item) => item.slash.startsWith(fold(args)) || item.id === fold(args));
      return style
        ? { type: "style", style: style.id }
        : error("Wybierz styl: krotki, normalny albo szczegolowy.");
    }
    case "run":
      return args ? { type: "run", name: args } : error("Podaj nazwę sceny, np. /run nauka.");
    case "plugin": {
      const [id, tool] = args.split(/\s+/);
      return id
        ? { type: "plugin", id: id.toLowerCase(), ...(tool ? { tool: tool.toLowerCase() } : {}) }
        : error("Podaj wtyczkę, np. /plugin git-pulse.");
    }
    default:
      return error(`Nie znam komendy /${match[1]}. Wpisz /, aby zobaczyć listę.`);
  }
}

/** The one command that also works while a presentation is running. */
export const isClearCommand = (text: string) => parseSlash(text)?.type === "clear";
/** Works at any moment, also while AETHER is answering. */
export const isMuteCommand = (text: string) => parseSlash(text)?.type === "mute";

/** Exact name first, then names starting with the text, then names containing it. */
export function findByName<T extends { name: string }>(items: T[], name: string): T | undefined {
  const wanted = fold(name);
  return (
    items.find((item) => fold(item.name) === wanted) ??
    items.find((item) => fold(item.name).startsWith(wanted)) ??
    items.find((item) => fold(item.name).includes(wanted))
  );
}

function matching(options: Array<[text: string, hint: string]>, typed: string, prefix: string): SlashSuggestion[] {
  const wanted = fold(typed);
  const rank = (text: string) => {
    const value = fold(text);
    return value === wanted ? 0 : value.startsWith(wanted) ? 1 : 2;
  };
  return options
    .filter(([text, hint]) => fold(`${text} ${hint}`).includes(wanted))
    .sort((a, b) => rank(a[0]) - rank(b[0]))
    .map(([text, hint]) => ({ value: `${prefix}${text}`, hint, complete: true }));
}

export function suggestSlash(input: string, context: SlashContext): SlashSuggestion[] {
  const match = /^\/(\S*)(\s+)?([\s\S]*)$/.exec(input);
  if (!match) {
    return [];
  }
  const [, typedName, space, args] = match;
  const name = fold(typedName);
  if (!space) {
    return COMMANDS.filter((item) => item.name.startsWith(name)).map((item) => ({
      value: `/${item.name}`,
      hint: item.args ? `${item.args} — ${item.hint}` : item.hint,
      // Optional arguments are in square brackets.
      complete: !item.args || item.name === "mute" || item.name === "wycisz",
    }));
  }
  if (name === "voice") {
    return matching(VOICE_EFFECTS.map((item) => [item.slash, item.label]), args, "/voice ");
  }
  if (name === "style") {
    return matching(STYLES.map((item) => [item.slash, item.label]), args, "/style ");
  }
  if (name === "persona") {
    return matching(PERSONA_OPTIONS.map((item) => [item.slash, item.label]), args, "/persona ");
  }
  if (name === "mood") {
    return matching(MOODS.map((item) => [item.id, item.label]), args, "/mood ");
  }
  if (name === "mute" || name === "wycisz") {
    return matching([["on", "Wycisz mikrofon"], ["off", "Włącz mikrofon"]], args, `/${name} `);
  }
  if (name === "timer") {
    return matching(
      [["25m nauka", "Timer z nazwą"], ["pomodoro", "Praca 25 min, przerwa 5 min, 4 rundy"], ["list", "Ile zostało czasu"], ["pause", "Wstrzymaj timer"], ["resume", "Wznów timer"], ["cancel", "Anuluj timery"]],
      args,
      "/timer "
    );
  }
  if (name === "note" && !/\s/.test(args)) {
    return matching([["dodaj", "Zapisz tekst w skarbcu"], ["szukaj", "Znajdź notatkę"]], args, "/note ").map((item) => ({ ...item, complete: false }));
  }
  if (name === "run") {
    return matching(context.scenes.map((scene) => [scene, ""]), args, "/run ");
  }
  if (name === "plugin") {
    const withTool = /^(\S+)\s+(\S*)$/.exec(args);
    if (withTool) {
      const plugin = context.plugins.find((item) => item.id === withTool[1].toLowerCase());
      return matching(
        (plugin?.tools ?? []).map((tool) => [tool.name, tool.title ?? ""]),
        withTool[2],
        `/plugin ${withTool[1]} `
      );
    }
    return matching(context.plugins.map((item) => [item.id, item.name]), args, "/plugin ");
  }
  return [];
}
