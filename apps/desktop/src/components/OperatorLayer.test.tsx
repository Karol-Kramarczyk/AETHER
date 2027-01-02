import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { startEnglish } from "../i18n/english";
import type { AetherTransport } from "../services/apiClient";
import { pressed, shortcutOwner } from "../services/shortcuts";
import { parseSlash } from "../services/slashCommands";
import type {
  CustomPromptResponse, DesktopSettings, MicrophoneState, Scene, TaskRecord, VoiceSettings, WatchersResponse,
} from "../types/system";
import { CommandInput } from "./CommandInput";
import { FloatingGlassOrb } from "./FloatingGlassOrb";
import { QuickContextBubble, type QuickContextView } from "./QuickContextBubble";
import { CustomPromptCard } from "./settings/CustomPromptCard";
import { describeStep, kindOf } from "./settings/sceneSteps";
import { ShortcutsCard } from "./settings/ShortcutsCard";
import { SpeechTextCard } from "./settings/SpeechTextCard";
import { WatchersCard } from "./settings/WatchersCard";

const asTransport = (methods: Partial<AetherTransport>) => methods as AetherTransport;
const mic = (muted: boolean): MicrophoneState => ({
  muted, hardware: true, device: "HyperX", message: muted ? "Mikrofon wyciszony." : "Mikrofon aktywny.", note: null,
});
const noop = () => undefined;

let stop: (() => void) | undefined;
afterEach(() => {
  stop?.();
  stop = undefined;
  expect(localStorage).toHaveLength(0);
  expect(sessionStorage).toHaveLength(0);
});

describe("microphone switch", () => {
  const bar = (state: MicrophoneState, onToggle = vi.fn()) => (
    <CommandInput
      onSubmit={noop} disabled submitting={false} commandHistory={[]} errorMessage={null}
      microphone={state} microphoneShortcut="Ctrl+Shift+M" onToggleMicrophone={onToggle}
    />
  );

  it("is one click away in the command bar, also while AETHER is busy, and shows the muted state", () => {
    const onToggle = vi.fn();
    const view = render(bar(mic(false), onToggle));
    const button = screen.getByRole("button", { name: "Wycisz mikrofon (Ctrl+Shift+M)" });
    expect(button).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByTestId("mic-muted-mark")).not.toBeInTheDocument();
    fireEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);
    view.rerender(bar(mic(true), onToggle));
    expect(screen.getByRole("button", { name: "Włącz mikrofon (Ctrl+Shift+M)" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("mic-muted-mark")).toHaveTextContent("MIC MUTED");
  });

  it("is translated", async () => {
    render(bar(mic(true)));
    stop = startEnglish().stop;
    await waitFor(() => expect(screen.getByTestId("mic-mute-btn")).toHaveAccessibleName("Unmute the microphone (Ctrl+Shift+M)"));
  });

  it("is on the floating Orb with a mark on its edge and a short notice", () => {
    const onToggle = vi.fn();
    const onQuickContext = vi.fn();
    const orb = (state: MicrophoneState, notice: string | null = null) => (
      <FloatingGlassOrb
        state="idle" label="Gotowy" currentTask={null} onSubmitCommand={noop} onExpandFullPanel={noop} onTriggerKillSwitch={noop}
        microphone={state} microphoneNotice={notice} onToggleMicrophone={onToggle} onQuickContext={onQuickContext}
      />
    );
    const view = render(orb(mic(false)));
    const sphere = within(screen.getByTestId("floating-orb-sphere"));
    fireEvent.click(sphere.getByTestId("mic-mute-btn"));
    expect(onToggle).toHaveBeenCalledTimes(1);
    view.rerender(orb(mic(true), "Mikrofon wyciszony."));
    expect(sphere.getByTestId("orb-mic-notice")).toHaveTextContent("Mikrofon wyciszony.");
    view.rerender(orb(mic(true)));
    expect(sphere.getByTestId("mic-muted-mark")).toBeInTheDocument();
    fireEvent.click(sphere.getByTestId("orb-quick-context-btn"));
    expect(onQuickContext).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("quick-command-bar")).not.toBeInTheDocument();
  });

  it("is understood as /mute and /wycisz", () => {
    expect(parseSlash("/mute")).toEqual({ type: "mute" });
    expect(parseSlash("/wycisz")).toEqual({ type: "mute" });
    expect(parseSlash("/mute on")).toEqual({ type: "mute", muted: true });
    expect(parseSlash("/WYCISZ off")).toEqual({ type: "mute", muted: false });
    expect(parseSlash("/mute jutro")).toMatchObject({ type: "error" });
  });
});

describe("global shortcuts", () => {
  const settings = {
    command_bar_shortcut: "Alt+P", mic_shortcut: "Ctrl+Shift+M", scene_shortcut: "Ctrl+Alt+N", context_shortcut: "disabled",
  } as DesktopSettings;

  it("know what already uses the keys", () => {
    expect(shortcutOwner("Ctrl+Alt+F9", "scene_shortcut", settings)).toBe("Kill-Switch");
    expect(shortcutOwner("Ctrl+Shift+Space", "mic_shortcut", settings)).toBe("Push-to-Talk");
    expect(shortcutOwner("Ctrl+Shift+M", "scene_shortcut", settings)).toBe("Wyciszenie mikrofonu");
    expect(shortcutOwner("Ctrl+Alt+N", "context_shortcut", settings)).toBe("Scena");
    expect(shortcutOwner("Ctrl+Alt+N", "scene_shortcut", settings)).toBeNull();
    expect(shortcutOwner("disabled", "scene_shortcut", settings)).toBeNull();
  });

  it("match the exact keys only", () => {
    const event = (init: KeyboardEventInit) => new KeyboardEvent("keydown", init);
    expect(pressed(event({ code: "KeyM", ctrlKey: true, shiftKey: true }), "Ctrl+Shift+M")).toBe(true);
    expect(pressed(event({ code: "KeyM", ctrlKey: true, shiftKey: true, altKey: true }), "Ctrl+Shift+M")).toBe(false);
    expect(pressed(event({ code: "KeyP", altKey: true }), "Alt+P")).toBe(true);
    expect(pressed(event({ code: "F8" }), "F8")).toBe(true);
    expect(pressed(event({ code: "F8" }), "disabled")).toBe(false);
  });

  it("are chosen in Settings, without the taken ones, together with the scene", async () => {
    const scenes = [{ id: "s1", name: "Tryb Nocny", steps: [] }] as Scene[];
    const setSceneShortcut = vi.fn().mockResolvedValue({ scenes, shortcut_scene: "s1" });
    const onUpdate = vi.fn();
    render(
      <ShortcutsCard
        transport={asTransport({ getSceneShortcut: vi.fn().mockResolvedValue({ scenes, shortcut_scene: null }), setSceneShortcut })}
        settings={settings} busy={false} onUpdate={onUpdate}
      />
    );
    const select = screen.getByTestId<HTMLSelectElement>("context_shortcut-select");
    const taken = [...select.options].filter((option) => option.disabled).map((option) => option.value);
    expect(taken).toEqual(["Ctrl+Shift+M", "Ctrl+Alt+N"]);
    fireEvent.change(select, { target: { value: "F8" } });
    expect(onUpdate).toHaveBeenCalledWith({ context_shortcut: "F8" });
    expect(screen.getByTestId("scene_shortcut-altgr")).toHaveTextContent("„ń”");
    fireEvent.change(await screen.findByTestId("shortcut-scene-select"), { target: { value: "s1" } });
    await waitFor(() => expect(screen.getByTestId("shortcut-scene-select")).toHaveValue("s1"));
    expect(setSceneShortcut).toHaveBeenCalledWith("s1");
  });
});

describe("own prompt", () => {
  const view = (changes: Partial<CustomPromptResponse> = {}): CustomPromptResponse => ({
    instructions: "Krótko.", max_length: 1500, file_path: "C:\\AETHER\\custom_prompt.txt", file_exists: false, file_chars: 0,
    file_problem: null, preview: "Zasady R0–R4", ...changes,
  });

  it("is edited, saved in the backend and previewed", async () => {
    const saveCustomPrompt = vi.fn().mockResolvedValue(view({ instructions: "W punktach.", preview: "Zasady R0–R4 W punktach." }));
    const openCustomPromptFile = vi.fn().mockResolvedValue(view({ file_exists: true }));
    render(<CustomPromptCard transport={asTransport({ getCustomPrompt: vi.fn().mockResolvedValue(view()), saveCustomPrompt, openCustomPromptFile })} />);
    const input = await screen.findByTestId<HTMLTextAreaElement>("custom-instructions-input");
    await waitFor(() => expect(input).toHaveValue("Krótko."));
    expect(input.maxLength).toBe(1500);
    expect(screen.getByTestId("custom-instructions-save")).toBeDisabled();
    fireEvent.change(input, { target: { value: "W punktach." } });
    fireEvent.click(screen.getByTestId("custom-instructions-save"));
    await waitFor(() => expect(screen.getByTestId("custom-prompt-preview")).toHaveTextContent("Zasady R0–R4 W punktach."));
    expect(saveCustomPrompt).toHaveBeenCalledWith("W punktach.");
    fireEvent.click(screen.getByTestId("custom-prompt-open"));
    expect(await screen.findByText("Wczytano znaków: 0")).toBeInTheDocument();
  });
});

describe("reading aloud", () => {
  const settings = (changes: Partial<VoiceSettings> = {}) => ({ normalize_speech: true, mic_sounds: true, pronunciation_map: {}, ...changes }) as VoiceSettings;

  it("has a switch for numbers, one for the sound of muting, and a pronunciation map", () => {
    const onUpdate = vi.fn();
    render(<SpeechTextCard settings={settings({ pronunciation_map: { AETHER: "eter" } })} locked={false} onUpdate={onUpdate} />);
    fireEvent.click(screen.getByTestId("voice-normalize-toggle"));
    expect(onUpdate).toHaveBeenLastCalledWith({ normalize_speech: false });
    fireEvent.click(screen.getByTestId("voice-mic-sounds-toggle"));
    expect(onUpdate).toHaveBeenLastCalledWith({ mic_sounds: false });
    fireEvent.change(screen.getByLabelText("Zapis"), { target: { value: " GPU " } });
    fireEvent.change(screen.getByLabelText("Wymowa"), { target: { value: "dżi pi ju" } });
    fireEvent.click(screen.getByText("Dodaj wymowę"));
    expect(onUpdate).toHaveBeenLastCalledWith({ pronunciation_map: { AETHER: "eter", GPU: "dżi pi ju" } });
    fireEvent.click(screen.getByLabelText("Usuń wymowę: AETHER"));
    expect(onUpdate).toHaveBeenLastCalledWith({ pronunciation_map: {} });
  });
});

describe("local watchers", () => {
  const state = (changes: Partial<WatchersResponse["config"]> = {}): WatchersResponse => ({
    config: {
      resources: false, cpu_percent: 90, cpu_seconds: 60, ram_percent: 90, gpu_temperature_c: 82, disk_free_gb: 15,
      breaks: false, break_minutes: 60, ...changes,
    },
    processes: [{ id: "p1", name: "blender", seconds: 5 }],
  });

  it("start switched off; limits appear when turned on and a watched process can be left", async () => {
    const saveWatchers = vi.fn(async (config: WatchersResponse["config"]) => state(config));
    const stopWatching = vi.fn().mockResolvedValue({ ...state(), processes: [] });
    render(<WatchersCard transport={asTransport({ getWatchers: vi.fn().mockResolvedValue(state()), saveWatchers, stopWatching })} />);
    const toggle = await screen.findByTestId("watcher-resources-toggle");
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    const cpu = await screen.findByLabelText("Procesor powyżej (%)");
    fireEvent.change(cpu, { target: { value: "20" } });
    fireEvent.blur(cpu);
    expect(cpu).toHaveValue(90);
    fireEvent.change(cpu, { target: { value: "80" } });
    fireEvent.blur(cpu);
    await waitFor(() => expect(saveWatchers).toHaveBeenLastCalledWith(expect.objectContaining({ resources: true, cpu_percent: 80 })));
    await waitFor(() => expect(screen.getByLabelText("Przestań obserwować: blender")).toBeEnabled());
    fireEvent.click(screen.getByLabelText("Przestań obserwować: blender"));
    await waitFor(() => expect(screen.queryByText("blender")).not.toBeInTheDocument());
  });
});

describe("starter scenes", () => {
  it("have a readable name for every step", () => {
    const steps: Array<[string, Record<string, unknown>]> = [
      ["windows.workspaces", { action: "restore_layout", name: "Programowanie" }],
      ["windows.audio_mixer", { action: "set_app_volume", app: "przeglądarka", percent: 20 }],
      ["windows.audio_mixer", { action: "mute_background" }],
      ["windows.audio_routing", { action: "set_default_output", device: "słuchawki" }],
      ["windows.audio_routing", { action: "mic_mute" }],
      ["windows.system_controls", { action: "power_plan", plan: "high_performance" }],
      ["windows.system_controls", { action: "display_off", delay_seconds: 1 }],
      ["aether.environment", { action: "dnd_on" }],
      ["aether.environment", { action: "ambience_start" }],
    ];
    expect(steps.filter(([tool, args]) => !kindOf({ tool, args }))).toEqual([]);
    expect(describeStep({ tool: "windows.system_controls", args: { action: "power_plan", plan: "balanced" } })).toBe(
      "Plan zasilania (R2): Zrównoważony"
    );
  });
});

describe("quick clipboard actions by the Orb", () => {
  const result = {
    kind: "error" as const, title: "Wykryto błąd", detail: "ZeroDivisionError · main.py:12", preview: "Traceback …", char_count: 90, ai_ready: true,
  };
  const actions = { onAction: noop, onApprove: noop, onDeny: noop, onBack: noop, onOpen: noop, onClose: noop };
  const show = (view: QuickContextView, more: Partial<typeof actions> = {}, current: TaskRecord | null = null) => (
    <QuickContextBubble view={view} task={current} deciding={false} {...actions} {...more} />
  );

  it("offers five actions on the text and starts only the chosen one", () => {
    const onAction = vi.fn();
    const view = render(show({ busy: false, result, error: null }, { onAction }));
    const names = within(screen.getByRole("group", { name: "Akcje na schowku" })).getAllByRole("button").map((item) => item.firstChild?.textContent);
    expect(names).toEqual(["Przetłumacz (PL ↔ EN)", "Popraw styl i gramatykę", "Skróć (TL;DR)", "Wyjaśnij prosto", "Zapisz do /note"]);
    expect(screen.getByTestId("quick-context-preview")).toHaveTextContent("Traceback");
    expect(screen.getByTestId("quick-context-translate")).toHaveFocus();
    expect(onAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("quick-context-shorten"));
    expect(onAction).toHaveBeenCalledExactlyOnceWith("shorten");
    // Without a Gemini key the local action still works.
    view.rerender(show({ busy: false, result: { ...result, ai_ready: false }, error: null }, { onAction }));
    expect(screen.getByTestId("quick-context-fix")).toBeDisabled();
    expect(screen.getByTestId("quick-context-note")).toBeEnabled();
    expect(screen.getByTestId("quick-context")).toHaveTextContent("klucza Google Gemini");
  });

  it("copies the answer with one click, opens it on request and tells about a refusal", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { clipboard: { writeText } }));
    const [onOpen, onBack] = [vi.fn(), vi.fn()];
    const chosen = { busy: false, result, error: null, action: "translate" as const };
    const task = (changes: object) => ({ id: "t", ...changes }) as unknown as TaskRecord;
    const view = render(show(chosen, { onOpen, onBack }, task({ status: "completed", result: { content: "Good morning" } })));
    fireEvent.click(screen.getByRole("button", { name: "Kopiuj" }));
    expect(writeText).toHaveBeenCalledWith("Good morning");
    expect(await screen.findByRole("button", { name: "Skopiowano" })).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("quick-context-open"));
    expect(onOpen).toHaveBeenCalledTimes(1);
    view.rerender(show(chosen, { onOpen, onBack }, task({ status: "cancelled" })));
    expect(screen.getByRole("alert")).toHaveTextContent("Tekst nie został wysłany");
    fireEvent.click(screen.getByTestId("quick-context-back"));
    expect(onBack).toHaveBeenCalledTimes(1);
    vi.unstubAllGlobals();
  });

  it("asks for consent before the answer", () => {
    const onApprove = vi.fn();
    const task = (changes: object) => ({ id: "t", status: "waiting_for_approval", ...changes }) as unknown as TaskRecord;
    const approval = {
      id: "a", risk_level: "R2", tool_name: "clipboard.ai", operation_summary: "Analiza", expected_effect: "Analiza",
      target_resources: [], reversible: true, sends_data_externally: true,
    };
    const bubble = (current: TaskRecord | null) => show({ busy: false, result, error: null, action: "explain" }, { onApprove }, current);
    const view = render(bubble(task({ pending_approval: approval })));
    expect(screen.queryByTestId("quick-context-answer")).not.toBeInTheDocument();
    expect(screen.getByTestId("consent-rows")).toHaveTextContent("Wysyła dane poza komputer");
    fireEvent.click(screen.getByText("Zatwierdź"));
    expect(onApprove).toHaveBeenCalledWith("a");
    act(() => view.rerender(bubble(task({ status: "completed", result: { content: "Dzielenie przez zero." } }))));
    expect(screen.getByTestId("quick-context-answer")).toHaveTextContent("Dzielenie przez zero.");
  });
});
