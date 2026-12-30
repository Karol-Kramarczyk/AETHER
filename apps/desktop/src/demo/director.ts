/**
 * Runs the six acts. Everything lives in this window: no task, message, memory or XP is created, and one abort signal
 * ends the timers, the voice, the background sound and the borrowed Orb palette at once.
 */
import type { AetherTransport } from "../services/apiClient";
import { ambientAudio } from "../services/ambientAudio";
import type { DemoMode } from "../services/demoTrigger";
import type { UiLanguage } from "../services/i18n";
import { onVoiceLevel } from "../services/voiceLevel";
import type { LiveSnapshot, OrbSkin, OrbState } from "../types/system";
import { buildScript, type DemoScript, type Line, type StepId } from "./script";

export type StepStatus = "pending" | "running" | "completed" | "failed";
export type ConsentPhase = "waiting" | "pressed" | "approved" | "denied";

export type DemoItem =
  | { kind: "text"; text: string; shown: number; language: UiLanguage | null }
  | { kind: "telemetry" }
  | { kind: "audit"; lit: number }
  | { kind: "shield"; masked: boolean }
  | { kind: "refusal" }
  | { kind: "consent"; phase: ConsentPhase }
  | { kind: "matrix"; rows: number };

export interface DemoView {
  act: number;
  script: DemoScript;
  snapshot: LiveSnapshot | null;
  steps: Record<StepId, StepStatus> | null;
  items: DemoItem[];
  /** The voice has really been heard at least once. */
  spoke: boolean;
}

export interface DemoHost {
  orb: (state: OrbState | null, label?: string) => void;
  skin: (skin: OrbSkin | null) => void;
  sound: (kind: "openBar" | "clickAction" | "routineDone") => void;
}

export interface DemoOptions {
  transport: AetherTransport;
  host: DemoHost;
  language: UiLanguage;
  mode: DemoMode;
  /** False keeps the presentation silent, because the voice is switched off in Settings. */
  voice: boolean;
  signal: AbortSignal;
  show: (view: DemoView) => void;
  /** Resolves when the user presses a button on the consent card. */
  decision: () => Promise<boolean>;
}

export const DEMO_VOICE = "supertonic:M1";
export const PALETTES: OrbSkin[] = ["cryo-prism", "solar-ember", "ghost-violet"];
export const MODULE_COUNT = 6;
const CHARS_PER_SECOND = 14;
const AUDIBLE_TIMEOUT_MS = 1800;
const PRESS_MS = 550;
const BACKGROUND_VOLUME = 0.3;

const aborted = () => new DOMException("Demo stopped", "AbortError");

export function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(aborted());
      return;
    }
    const stop = () => {
      window.clearTimeout(timer);
      reject(aborted());
    };
    const timer = window.setTimeout(() => {
      signal.removeEventListener("abort", stop);
      resolve();
    }, ms);
    signal.addEventListener("abort", stop, { once: true });
  });
}

function untilAborted<T>(work: Promise<T>, signal: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    const stop = () => reject(aborted());
    if (signal.aborted) {
      stop();
      return;
    }
    signal.addEventListener("abort", stop, { once: true });
    work.then(resolve, reject).finally(() => signal.removeEventListener("abort", stop));
  });
}

/** Resolves with the first sound of the sentence, so the text starts together with the voice. */
function untilAudible(finished: Promise<unknown>, signal: AbortSignal): Promise<void> {
  const controller = new AbortController();
  const stop = () => controller.abort();
  signal.addEventListener("abort", stop, { once: true });
  let off = () => {};
  const heard = new Promise<void>((resolve) => {
    off = onVoiceLevel((level) => level > 0.03 && resolve());
  });
  return untilAborted(
    Promise.race([heard, finished.then(() => undefined), sleep(AUDIBLE_TIMEOUT_MS, controller.signal).catch(() => undefined)]),
    signal
  ).finally(() => {
    off();
    signal.removeEventListener("abort", stop);
    controller.abort();
  });
}

/** Quiet background sound; puts back whatever the user had playing before. */
function borrowBackground(signal: AbortSignal) {
  const before = ambientAudio.getState();
  let borrowed = false;
  const restore = () => {
    if (!borrowed) {
      return;
    }
    borrowed = false;
    if (!before.playing) {
      ambientAudio.stop();
    }
    ambientAudio.setVolume(before.volume);
    if (ambientAudio.getState().preset !== before.preset) {
      ambientAudio.setPreset(before.preset);
    }
  };
  signal.addEventListener("abort", restore, { once: true });
  const fade = async (from: number, to: number, ms: number) => {
    // Measured with the clock: behind the browser the timers slow down to one a second.
    const started = performance.now();
    for (let share = 0; share < 1; ) {
      await sleep(60, signal);
      share = Math.min(1, (performance.now() - started) / ms);
      ambientAudio.setVolume(from + (to - from) * share);
    }
  };
  return {
    play: async (ms: number) => {
      borrowed = true;
      ambientAudio.setVolume(0);
      ambientAudio.start("drone");
      await fade(0, BACKGROUND_VOLUME, ms * 0.3);
      await sleep(ms * 0.35, signal);
      await fade(BACKGROUND_VOLUME, 0, ms * 0.35);
      restore();
    },
    restore,
  };
}

export async function runDemo({ transport, host, language, mode, voice, signal, show, decision }: DemoOptions): Promise<void> {
  const fast = mode === "fast";
  const pace = fast ? 0.45 : 1;
  const rate = fast ? 1.25 : 1.15;
  const pause = (ms: number) => sleep(ms * pace, signal);

  let view: DemoView = {
    act: 1,
    script: buildScript(null, language, fast),
    snapshot: null,
    steps: null,
    items: [],
    spoke: false,
  };
  const change = (next: Partial<DemoView>) => {
    if (!signal.aborted) {
      view = { ...view, ...next };
      show(view);
    }
  };
  const add = (item: DemoItem): number => {
    change({ items: [...view.items, item] });
    return view.items.length - 1;
  };
  const patch = <K extends DemoItem["kind"]>(at: number, next: Partial<Extract<DemoItem, { kind: K }>>) =>
    change({ items: view.items.map((item, index) => (index === at ? ({ ...item, ...next } as DemoItem) : item)) });
  const step = (id: StepId, status: StepStatus) => view.steps && change({ steps: { ...view.steps, [id]: status } });
  const orb = (state: OrbState | null, label?: string) => !signal.aborted && host.orb(state, label);
  const skin = (next: OrbSkin | null) => !signal.aborted && host.skin(next);
  const sound: DemoHost["sound"] = (kind) => !signal.aborted && host.sound(kind);

  let speaking = false;
  signal.addEventListener(
    "abort",
    () => {
      // A sentence that is still on its way to the backend could start after the first interruption.
      const silence = (left: number) => {
        if (speaking && left > 0) {
          transport.interruptVoice().catch(() => undefined);
          window.setTimeout(() => silence(left - 1), 300);
        }
      };
      silence(4);
    },
    { once: true }
  );

  const speak = async (line: Line): Promise<void> => {
    const text = line.spoken ?? line.text;
    const silent = () => sleep((text.length / CHARS_PER_SECOND / rate) * 1000, signal);
    if (!voice) {
      return silent();
    }
    const payload = {
      text,
      language: line.language ?? language,
      voice_effect: "aether_ai" as const,
      speech_rate: rate,
      wait: true,
    };
    let reply;
    speaking = true;
    try {
      // Without the package that voice does not exist; then the voice chosen in Settings reads.
      reply = await transport
        .speakVoice({ ...payload, voice_id: DEMO_VOICE })
        .catch(() => (signal.aborted ? null : transport.speakVoice(payload)));
    } catch {
      return silent();
    } finally {
      speaking = false;
    }
    if (reply?.interrupted) {
      throw aborted(); // "Przerwij czytanie", the tray or the Kill-Switch
    }
    if (!reply?.spoken) {
      await silent();
    } else if (!view.spoke) {
      change({ spoke: true });
    }
  };

  /** Says one line while its text appears; `cues` run at a share (0–1) of the sentence. */
  const say = async (line: Line, cues: Array<[at: number, run: () => void]> = []): Promise<void> => {
    let done = false;
    const speech = untilAborted(speak(line), signal).finally(() => (done = true));
    speech.catch(() => undefined);
    await untilAudible(speech, signal);
    orb("speaking", view.script.labels.speaking);
    const at = add({ kind: "text", text: line.text, shown: 0, language: line.language ?? null });
    const words = line.text.match(/\S+\s*/g) ?? [];
    const msPerChar = 1000 / (CHARS_PER_SECOND * rate) / 1.15;
    const waiting = [...cues];
    let shown = 0;
    for (const word of words) {
      // Nobody sees the window behind the browser, and its slowed timers would hold the voice back.
      shown = document.hidden ? line.text.length : shown + word.length;
      patch<"text">(at, { shown });
      while (waiting.length > 0 && shown / line.text.length >= waiting[0][0]) {
        waiting.shift()![1]();
      }
      if (document.hidden) {
        break;
      }
      const breath = /[.!?:]\s*$/.test(word) ? 260 : /,\s*$/.test(word) ? 110 : 0;
      const tempo = 0.75 + Math.random() * 0.5;
      await sleep(done ? 18 : word.length * msPerChar * tempo + breath, signal);
    }
    waiting.forEach(([, run]) => run());
    await speech;
  };

  const openReference = async (): Promise<boolean> => {
    if (signal.aborted || !transport.openReference) {
      return false;
    }
    return transport.openReference("wikipedia_python", language).then(
      (reply) => reply.opened,
      () => false
    );
  };

  const background = borrowBackground(signal);
  try {
    // Act 1: the Orb wakes up, and the real measurements start behind the greeting.
    const measured = transport.getLiveSnapshot
      ? transport.getLiveSnapshot().catch(() => null)
      : Promise.resolve(null);
    change({});
    sound("openBar");
    orb("listening", view.script.labels.listening);
    await pause(550);
    orb("thinking", view.script.labels.thinking);
    await pause(650);
    await say(view.script.greeting);
    orb("thinking", view.script.labels.thinking);
    const snapshot = await untilAborted(measured, signal);

    // Act 2: the task and the state of the computer.
    change({
      act: 2,
      snapshot,
      script: buildScript(snapshot, language, fast),
      steps: { scan: "running", audit: "pending", guards: "pending", focus: "pending", reference: "pending" },
    });
    const { script } = view;
    const { labels } = script;
    orb("planning", script.steps[0].title);
    await pause(500);
    await say(script.scan, snapshot?.system ? [[0.25, () => void add({ kind: "telemetry" })]] : []);
    step("scan", snapshot?.system ? "completed" : "failed");

    // Act 3: the audit from the sandbox.
    change({ act: 3 });
    step("audit", "running");
    orb("executing", script.steps[1].title);
    await pause(450);
    let auditAt = -1;
    const light = (lit: number) => () => patch<"audit">(auditAt, { lit });
    await say(
      script.audit,
      snapshot?.audit
        ? [
            [0.12, () => void (auditAt = add({ kind: "audit", lit: 0 }))],
            ...Array.from({ length: MODULE_COUNT }, (_, i): [number, () => void] => [0.28 + i * 0.12, light(i + 1)]),
          ]
        : []
    );
    step("audit", snapshot?.audit ? "completed" : "failed");

    // Act 4: the shield, the R4 wall and one sentence in the other language.
    change({ act: 4 });
    step("guards", "running");
    orb("executing", script.steps[2].title);
    if (snapshot?.redaction) {
      const shieldAt = add({ kind: "shield", masked: false });
      await pause(700);
      await say(script.redaction, [[0.55, () => patch<"shield">(shieldAt, { masked: true })]]);
    } else {
      await say(script.redaction);
    }
    await pause(250);
    if (snapshot?.r4?.blocked) {
      orb("error", labels.blocked);
      add({ kind: "refusal" });
      await pause(700);
    }
    await say(script.r4);
    await say(script.foreign);
    step("guards", snapshot?.redaction?.masked && snapshot.r4?.blocked ? "completed" : "failed");

    // Act 5: a consent for something that only this window does and that undoes itself.
    change({ act: 5 });
    step("focus", "running");
    const consentAt = add({ kind: "consent", phase: "waiting" });
    const asked = decision();
    await say(script.consent);
    orb("awaiting_approval", labels.waiting);
    let approved: boolean;
    if (mode === "interactive") {
      approved = await untilAborted(asked, signal);
    } else {
      const early = await Promise.race([untilAborted(asked, signal), pause(3500).then(() => null)]);
      if (early === null) {
        patch<"consent">(consentAt, { phase: "pressed" });
        await sleep(PRESS_MS, signal);
      }
      approved = early ?? true;
    }
    sound("clickAction");
    patch<"consent">(consentAt, { phase: approved ? "approved" : "denied" });
    if (approved) {
      const music = background.play(fast ? 3200 : 5000);
      music.catch(() => undefined);
      const parade = (async () => {
        for (const palette of PALETTES) {
          skin(palette);
          await sleep(fast ? 1000 : 1650, signal);
        }
      })();
      parade.catch(() => undefined);
      await say(script.approved);
      const matrixAt = add({ kind: "matrix", rows: 0 });
      await say(
        script.matrix,
        script.matrixRows.map((_row, i): [number, () => void] => [0.15 + i * 0.22, () => patch<"matrix">(matrixAt, { rows: i + 1 })])
      );
      await Promise.all([music, parade]);
      step("focus", "completed");

      // The browser covers this window, so its page comes last. `say` throws after Esc or the Kill-Switch,
      // and nothing waits between the sentence and the request, so an interrupted run never opens it later.
      step("reference", "running");
      orb("executing", script.steps[4].title);
      await say(script.reference);
      const opened = await untilAborted(openReference(), signal);
      step("reference", opened ? "completed" : "failed");
      if (!opened) {
        await say(script.referenceFailed);
      }
    } else {
      await say(script.denied);
      step("focus", "completed");
      step("reference", "failed"); // nothing is opened after a refusal
    }

    // Act 6: everything goes back to where it was.
    change({ act: 6 });
    skin(null);
    await say(script.end);
    sound("routineDone");
    orb("completed", labels.progress);
    await pause(900);
  } finally {
    background.restore();
  }
}
