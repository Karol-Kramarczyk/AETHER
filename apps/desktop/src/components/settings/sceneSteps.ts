import type { SceneStep } from "../../types/system";

type Args = Record<string, unknown>;

/** One entry of the "add step" list. The backend checks each of them; steps above R1 ask for consent. */
export interface StepKind {
  id: string;
  label: string;
  tool: string;
  matches: (args: Args) => boolean;
  /** Fixed choices; without them the value is typed. */
  options?: Array<[value: string, label: string]>;
  input?: { type: "number" | "text"; min?: number; max?: number; placeholder?: string };
  read: (args: Args) => string;
  write: (value: string, previous: Args) => Args;
  initial: string;
}

const always = () => true;
const text = (value: unknown) => (value === undefined || value === null ? "" : String(value));

export const STEP_KINDS: StepKind[] = [
  {
    id: "app",
    label: "Otwórz program",
    tool: "windows.launch_app",
    matches: always,
    options: [
      ["code", "VS Code"],
      ["browser", "Przeglądarka"],
      ["explorer", "Eksplorator plików"],
      ["notepad", "Notatnik"],
      ["calc", "Kalkulator"],
      ["wt", "Terminal"],
    ],
    read: (args) => text(args.app_id),
    write: (value) => ({ app_id: value }),
    initial: "code",
  },
  {
    id: "url",
    label: "Otwórz stronę",
    tool: "computer.open_url",
    matches: always,
    input: { type: "text", placeholder: "https://…" },
    read: (args) => text(args.url),
    write: (value) => ({ url: value.trim() }),
    initial: "",
  },
  {
    id: "volume",
    label: "Ustaw głośność (%)",
    tool: "windows.audio",
    matches: (args) => args.action === "set" && !args.app_name,
    input: { type: "number", min: 0, max: 100 },
    read: (args) => text(args.volume),
    write: (value) => ({ action: "set", volume: Number(value) }),
    initial: "30",
  },
  {
    id: "mute",
    label: "Wyciszenie",
    tool: "windows.audio",
    matches: (args) => (args.action === "mute" || args.action === "unmute") && !args.app_name,
    options: [
      ["mute", "Wycisz dźwięk"],
      ["unmute", "Przywróć dźwięk"],
    ],
    read: (args) => text(args.action),
    write: (value) => ({ action: value }),
    initial: "mute",
  },
  {
    id: "media",
    label: "Multimedia",
    tool: "computer.media",
    matches: (args) => ["play_pause", "stop", "next", "previous"].includes(text(args.action)),
    options: [
      ["stop", "Zatrzymaj odtwarzanie"],
      ["play_pause", "Odtwórz / pauza"],
      ["next", "Następny utwór"],
      ["previous", "Poprzedni utwór"],
    ],
    read: (args) => text(args.action),
    write: (value) => ({ action: value }),
    initial: "stop",
  },
  {
    id: "window",
    label: "Ustaw aktywne okno",
    tool: "windows.windows",
    matches: (args) => args.action === "snap" && args.title === "aktywne okno" && !args.monitor_index,
    options: [
      ["left", "Po lewej"],
      ["right", "Po prawej"],
      ["maximize", "Na cały ekran"],
      ["center", "Na środku"],
    ],
    read: (args) => text(args.snap_position),
    write: (value) => ({ action: "snap", title: "aktywne okno", snap_position: value }),
    initial: "right",
  },
  {
    id: "layout",
    label: "Przywróć układ okien",
    tool: "windows.workspaces",
    matches: (args) => args.action === "restore_layout",
    input: { type: "text", placeholder: "Nazwa układu" },
    read: (args) => text(args.name),
    write: (value) => ({ action: "restore_layout", name: value }),
    initial: "",
  },
  {
    id: "app-volume",
    label: "Głośność przeglądarki (%)",
    tool: "windows.audio_mixer",
    matches: (args) => args.action === "set_app_volume" && args.app === "przeglądarka",
    input: { type: "number", min: 0, max: 100 },
    read: (args) => text(args.percent),
    write: (value) => ({ action: "set_app_volume", app: "przeglądarka", percent: Number(value) }),
    initial: "20",
  },
  {
    id: "background",
    label: "Dźwięk w tle",
    tool: "windows.audio_mixer",
    matches: (args) => args.action === "mute_background" || args.action === "unmute_background",
    options: [
      ["mute_background", "Wycisz przeglądarki i odtwarzacze"],
      ["unmute_background", "Przywróć dźwięk w tle"],
    ],
    read: (args) => text(args.action),
    write: (value) => ({ action: value }),
    initial: "mute_background",
  },
  {
    id: "output",
    label: "Wyjście dźwięku",
    tool: "windows.audio_routing",
    matches: (args) => args.action === "set_default_output",
    input: { type: "text", placeholder: "np. słuchawki" },
    read: (args) => text(args.device),
    write: (value) => ({ action: "set_default_output", device: value }),
    initial: "słuchawki",
  },
  {
    id: "microphone",
    label: "Mikrofon",
    tool: "windows.audio_routing",
    matches: (args) => args.action === "mic_mute" || args.action === "mic_unmute",
    options: [
      ["mic_mute", "Wycisz mikrofon"],
      ["mic_unmute", "Włącz mikrofon"],
    ],
    read: (args) => text(args.action),
    write: (value) => ({ action: value }),
    initial: "mic_mute",
  },
  {
    id: "power",
    label: "Plan zasilania (R2)",
    tool: "windows.system_controls",
    matches: (args) => args.action === "power_plan",
    options: [
      ["balanced", "Zrównoważony"],
      ["high_performance", "Wydajność"],
      ["power_saver", "Oszczędzanie"],
    ],
    read: (args) => text(args.plan),
    write: (value) => ({ action: "power_plan", plan: value }),
    initial: "balanced",
  },
  {
    id: "display",
    label: "Wygaś ekran",
    tool: "windows.system_controls",
    matches: (args) => args.action === "display_off",
    read: () => "",
    write: () => ({ action: "display_off", delay_seconds: 1 }),
    initial: "",
  },
  {
    id: "environment",
    label: "Otoczenie AETHER-a",
    tool: "aether.environment",
    matches: always,
    options: [
      ["dnd_on", "Włącz „Nie przeszkadzać”"],
      ["dnd_off", "Wyłącz „Nie przeszkadzać”"],
      ["ambience_start", "Włącz dźwięki skupienia"],
      ["ambience_stop", "Wyłącz dźwięki skupienia"],
    ],
    read: (args) => text(args.action),
    write: (value) => ({ action: value }),
    initial: "dnd_on",
  },
  {
    id: "timer",
    label: "Przypomnij za (min)",
    tool: "reminders.manage",
    matches: (args) => args.action === "create" && typeof args.in_seconds === "number",
    input: { type: "number", min: 1, max: 1440 },
    read: (args) => text(Math.round(Number(args.in_seconds) / 60)),
    write: (value, previous) => ({
      action: "create",
      text: previous.text ?? "Czas na przerwę",
      in_seconds: Math.max(1, Number(value)) * 60,
    }),
    initial: "25",
  },
  {
    id: "pause",
    label: "Wstrzymaj nasłuch",
    tool: "voice.pause_listening",
    matches: always,
    read: () => "",
    write: () => ({}),
    initial: "",
  },
];

export function kindOf(step: SceneStep): StepKind | null {
  return STEP_KINDS.find((kind) => kind.tool === step.tool && kind.matches(step.args)) ?? null;
}

export function newStep(kind: StepKind): SceneStep {
  return { tool: kind.tool, args: kind.write(kind.initial, {}) };
}

export function describeStep(step: SceneStep): string {
  const kind = kindOf(step);
  if (!kind) {
    return step.tool;
  }
  const value = kind.read(step.args);
  const shown = kind.options?.find(([id]) => id === value)?.[1] ?? value;
  return shown ? `${kind.label}: ${shown}` : kind.label;
}
