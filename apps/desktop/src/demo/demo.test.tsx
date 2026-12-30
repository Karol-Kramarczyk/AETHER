import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { AetherTransport } from "../services/apiClient";
import { ambientAudio } from "../services/ambientAudio";
import type { LiveSnapshot, VoiceSpeakPayload } from "../types/system";
import { buildScript, plural } from "./script";

const SNAPSHOT: LiveSnapshot = {
  system: {
    cpu_percent: 7, ram_percent: 61, ram_used_gb: 9.8, ram_total_gb: 15.9, disk: "C:", disk_free_gb: 23, disk_total_gb: 476,
    processes: 231, apps: ["Visual Studio Code"], hidden_windows: 1,
  },
  audit: {
    files: { python: 265, typescript: 192, rust: 6 }, tests: 83, branch: "main", commit: "abc1234", packages: 15,
    verified_packages: 15, ast_valid: true, exit_code: 0, duration_ms: 129,
  },
  redaction: { before: "Authorization: Bearer aether_demo_fake_key_9941", after: "Authorization: [REDACTED]", masked: true },
  r4: { target: "lsass.exe", tool: "windows.processes", blocked: true, risk: "R4", reason: "Zablokowano przez Permission Manager (R4)." },
  errors: {},
  elapsed_ms: 900,
};
const VOICE = {
  state: "idle", session_active: false, session_id: null, microphone_active: false, speaking: false, conversation_mode: true,
  wake_word_enabled: false, audio_input_available: false, audio_output_available: true,
  stt_engine: { name: "stt", available: false, reason: null }, tts_engine: { name: "supertonic", available: true, reason: null },
  settings: {
    voice_enabled: true, default_voice_id: "gemini:Charon", speech_rate: 1, volume: 0.8, conversation_mode: true,
    push_to_talk_shortcut: "Ctrl+Shift+Space", wake_word_enabled: false, voice_effect: "robot",
  },
  voices: [], last_transcript: null, last_spoken_text: null, last_error: null,
};
const LONG = "Sprawdź mój komputer, przejrzyj cały projekt, przetestuj zabezpieczenia i przygotuj mnie do dwóch godzin spokojnej pracy";

function makeTransport(overrides: Partial<AetherTransport> = {}): AetherTransport {
  const known: Record<string, unknown> = {
    getStatus: vi.fn().mockResolvedValue(null),
    getHealth: vi.fn().mockResolvedValue({ status: "ok" }),
    getCurrentTask: vi.fn().mockResolvedValue(null),
    getAIStatus: vi.fn().mockResolvedValue({ api_key_configured: true, ready: true, warning: null, selected_model: "gemini" }),
    getCurrentConversation: vi.fn().mockResolvedValue({ messages: [] }),
    getPermissionsStatus: vi.fn().mockResolvedValue({ policy: {}, trusted_session: null, pending_approvals: [] }),
    getSessionRecovery: vi.fn().mockResolvedValue({ recoverable_task: null }),
    getVoiceStatus: vi.fn().mockResolvedValue(VOICE),
    getVisionStatus: vi.fn().mockResolvedValue(null),
    listPlugins: vi.fn().mockResolvedValue({ plugins: [], total: 0 }),
    getDesktopSettings: vi.fn().mockResolvedValue({ orb_skin: "obsidian-eclipse", theme: "obsidian-glass", ui_sounds_enabled: false }),
    getLiveSnapshot: vi.fn().mockResolvedValue(SNAPSHOT),
    openReference: vi.fn().mockResolvedValue({ opened: true, url: "https://pl.wikipedia.org/wiki/Python", risk: "R1", dry_run: true }),
    speakVoice: vi.fn(async (payload: VoiceSpeakPayload) => ({ spoken: true, interrupted: false, text: payload.text })),
    interruptVoice: vi.fn().mockResolvedValue(VOICE),
    triggerKillSwitch: vi.fn().mockResolvedValue({}),
    routeCommand: vi.fn(),
    createTask: vi.fn(),
    streamAIChat: vi.fn(),
    awardXP: vi.fn(),
    createMemory: vi.fn(),
    ...overrides,
  };
  return known as unknown as AetherTransport;
}

async function open(transport: AetherTransport) {
  render(<App transport={transport} />);
  const input = screen.getByLabelText<HTMLInputElement>("Polecenie dla AETHER");
  await waitFor(() => expect(input).toBeEnabled());
  await waitFor(() => expect(document.documentElement.dataset.orbSkin).toBe("obsidian-eclipse"));
  return input;
}
const typeIn = (input: HTMLInputElement, text: string) => fireEvent.change(input, { target: { value: text } });
const stage = () => screen.findByTestId("demo-stage", undefined, { timeout: 5000 });
const live = () => screen.queryByTestId("demo-stage")?.dataset.live === "true";
const spoken = (transport: AetherTransport) =>
  vi.mocked(transport.speakVoice).mock.calls.map(([payload]) => payload);

describe("presentation", () => {
  const start = vi.spyOn(ambientAudio, "start").mockImplementation(() => undefined);
  const stop = vi.spyOn(ambientAudio, "stop");
  beforeEach(() => vi.clearAllMocks());
  afterEach(() => vi.useRealTimers());

  it("starts from a long command and hides the trigger", async () => {
    const transport = makeTransport();
    const input = await open(transport);
    typeIn(input, LONG.replace(", przetestuj", " /demo --fast, przetestuj"));
    fireEvent.submit(input.closest("form")!);
    expect(await stage()).toHaveTextContent(LONG);
    expect(document.body).not.toHaveTextContent(/\/demo|--fast|tryb demo|symulacja/i);
    expect(input.value).toBe("");
    expect(transport.routeCommand).not.toHaveBeenCalled();
    fireEvent.keyDown(window, { key: "Escape" });
  });

  it.each([
    [false, LONG],
    [true, ""],
  ])("starts with Ctrl+Shift+Enter (Alt: %s)", async (altKey, text) => {
    const transport = makeTransport();
    const input = await open(transport);
    typeIn(input, text);
    fireEvent.keyDown(input, { key: "Enter", ctrlKey: true, shiftKey: true, altKey });
    expect(await stage()).toHaveTextContent(text || "Sprawdź komputer i projekt");
    expect(transport.getLiveSnapshot).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(window, { key: "Escape" });
  });

  it("goes through all six acts with real values and leaves nothing behind", async () => {
    const transport = makeTransport();
    const input = await open(transport);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    typeIn(input, `${LONG} /demo --fast`);
    fireEvent.submit(input.closest("form")!);
    const element = await stage();
    const acts = new Set<string>();
    const skins = new Set<string>();
    for (let i = 0; i < 700 && live(); i += 1) {
      await act(() => vi.advanceTimersByTimeAsync(100));
      acts.add(element.dataset.act!);
      skins.add(document.documentElement.dataset.orbSkin!);
    }
    expect([...acts].filter((value) => value !== "0")).toEqual(["1", "2", "3", "4", "5", "6"]);
    expect([...skins]).toEqual(["obsidian-eclipse", "cryo-prism", "solar-ember", "ghost-violet"]);
    expect(document.documentElement.dataset.orbSkin).toBe("obsidian-eclipse");
    expect(screen.getByTestId("dock-orb").closest("[data-orb-state]") ?? screen.getByRole("img", { name: /Kula AETHER/ })).toHaveAttribute(
      "data-orb-state",
      "idle"
    );
    for (const id of ["scan", "audit", "guards", "focus", "reference"]) {
      expect(screen.getByTestId(`demo-step-${id}`)).toHaveAttribute("data-status", "completed");
    }
    expect(screen.getByTestId("demo-telemetry")).toHaveTextContent("9.8 / 15.9 GB");
    expect(screen.getByTestId("demo-audit")).toHaveTextContent("129 ms");
    expect(screen.getByTestId("demo-redacted")).toHaveTextContent("[REDACTED]");
    expect(screen.getByTestId("demo-refusal")).toHaveTextContent("lsass.exe");
    expect(screen.getByTestId("demo-decision")).toHaveTextContent("Zatwierdzono");
    expect(start).toHaveBeenCalledWith("drone");

    expect(vi.mocked(transport.openReference!).mock.calls).toEqual([["wikipedia_python", "pl"]]);
    expect(screen.getByTestId("demo-step-reference")).toHaveTextContent("Otwieranie źródła w przeglądarce: Wikipedia — PythonR1");

    const lines = spoken(transport);
    expect(lines.every((line) => line.voice_id === "supertonic:M1" && line.voice_effect === "aether_ai" && line.wait)).toBe(true);
    expect(lines.filter((line) => line.language === "en")).toHaveLength(1);
    for (const unused of [transport.awardXP, transport.createTask, transport.streamAIChat, transport.createMemory] as unknown[]) {
      expect(unused).not.toHaveBeenCalled();
    }
    expect(localStorage).toHaveLength(0);
    expect(sessionStorage).toHaveLength(0);
  }, 30_000);

  it("never speaks two lines at once", async () => {
    let now = 0;
    let most = 0;
    const speakVoice = vi.fn(async (payload: VoiceSpeakPayload) => {
      most = Math.max(most, (now += 1));
      await new Promise((resolve) => setTimeout(resolve, 900));
      now -= 1;
      return { spoken: true, interrupted: false, text: payload.text };
    });
    const input = await open(makeTransport({ speakVoice: speakVoice as unknown as AetherTransport["speakVoice"] }));
    vi.useFakeTimers({ shouldAdvanceTime: true });
    typeIn(input, "/demo --fast");
    fireEvent.submit(input.closest("form")!);
    await stage();
    for (let i = 0; i < 700 && live(); i += 1) {
      await act(() => vi.advanceTimersByTimeAsync(100));
    }
    expect(speakVoice.mock.calls.length).toBeGreaterThanOrEqual(10);
    expect(most).toBe(1);
  }, 30_000);

  it.each([
    ["Esc", { key: "Escape" }],
    ["the Kill-Switch", { key: "F9", ctrlKey: true, altKey: true }],
  ])("%s ends it at once and gives the palette and the sound back", async (_name, press) => {
    let calls = 0;
    const transport = makeTransport({
      speakVoice: vi.fn(async () => {
        calls += 1;
        // The line after the consent never ends, so the borrowed palette and sound are still in use.
        return calls >= 8 ? new Promise<never>(() => undefined) : ({ spoken: true, interrupted: false } as never);
      }),
    });
    const input = await open(transport);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    typeIn(input, `${LONG} /demo --fast`);
    fireEvent.submit(input.closest("form")!);
    await stage();
    for (let i = 0; i < 400 && document.documentElement.dataset.orbSkin === "obsidian-eclipse"; i += 1) {
      await act(() => vi.advanceTimersByTimeAsync(100));
    }
    expect(document.documentElement.dataset.orbSkin).toBe("cryo-prism");
    await act(() => vi.advanceTimersByTimeAsync(300));
    stop.mockClear();
    await act(async () => void fireEvent.keyDown(window, press));
    expect(document.documentElement.dataset.orbSkin).toBe("obsidian-eclipse");
    expect(stop).toHaveBeenCalled();
    expect(ambientAudio.getState().volume).toBe(0.35);
    expect(transport.interruptVoice).toHaveBeenCalled();
    const said = calls;
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(calls).toBe(said);
    expect(document.documentElement.dataset.orbSkin).toBe("obsidian-eclipse");
    expect(input).toBeEnabled();
  }, 30_000);

  it.each([
    ["Esc", { key: "Escape" }],
    ["the Kill-Switch", { key: "F9", ctrlKey: true, altKey: true }],
  ])("%s during the announcement keeps the browser closed for good", async (_name, press) => {
    let finish: () => void = () => undefined;
    const transport = makeTransport({
      speakVoice: vi.fn(async (payload: VoiceSpeakPayload) => {
        if (payload.text.includes("Wikipedi")) {
          await new Promise<void>((resolve) => (finish = resolve));
        }
        return { spoken: true, interrupted: false } as never;
      }),
    });
    const input = await open(transport);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    typeIn(input, "/demo --fast");
    fireEvent.submit(input.closest("form")!);
    await stage();
    const step = () => screen.queryByTestId("demo-step-reference")?.dataset.status;
    for (let i = 0; i < 700 && step() !== "running"; i += 1) {
      await act(() => vi.advanceTimersByTimeAsync(100));
    }
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(step()).toBe("running");
    await act(async () => void fireEvent.keyDown(window, press));
    await act(async () => finish());
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(transport.openReference).not.toHaveBeenCalled();
    expect(live()).toBe(false);
  }, 30_000);

  it("/clear stops a running presentation and empties the view", async () => {
    const transport = makeTransport({ speakVoice: vi.fn(() => new Promise<never>(() => undefined)) });
    const input = await open(transport);
    typeIn(input, `${LONG} /demo --fast`);
    fireEvent.submit(input.closest("form")!);
    await stage();
    await waitFor(() => expect(transport.speakVoice).toHaveBeenCalled(), { timeout: 5000 });
    typeIn(input, "coś innego");
    fireEvent.submit(input.closest("form")!);
    expect(input).toHaveValue("coś innego");
    expect(live()).toBe(true);
    typeIn(input, "/clear");
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() => expect(screen.queryByTestId("demo-stage")).not.toBeInTheDocument());
    expect(transport.interruptVoice).toHaveBeenCalled();
    expect(document.documentElement.dataset.orbSkin).toBe("obsidian-eclipse");
    expect(document.body).not.toHaveTextContent("/clear");
    expect(input).toHaveValue("");
    expect(input).toHaveFocus();
    expect(transport.routeCommand).not.toHaveBeenCalled();
    expect(transport.streamAIChat).not.toHaveBeenCalled();
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it.each(["/clear", "/wyczysc"])("%s hides messages and the finished task without touching the database", async (command) => {
    const message = (id: string, role: string, content: string) => ({ id, role, content, created_at: 1, model: null });
    const startConversation = vi.fn();
    const clearCurrentConversation = vi.fn();
    const task = {
      id: "t1", title: "Raport dnia", command: "raport", status: "completed", steps: [], result: { summary: "Zadanie gotowe" }, error: null,
      progress: { completed_steps: 1, total_steps: 1 }, pending_approval: null, created_at: 1, updated_at: 1,
    };
    const transport = makeTransport({
      startConversation,
      clearCurrentConversation,
      getCurrentTask: vi.fn().mockResolvedValue(task),
      getCurrentConversation: vi.fn().mockResolvedValue({
        messages: [message("m1", "user", "Pytanie o pogodę"), message("m2", "assistant", "Będzie słońce")],
      }),
    });
    const input = await open(transport);
    fireEvent.click(await screen.findByTestId("reopen-chat-btn").catch(() => document.body));
    await waitFor(() => expect(document.body).toHaveTextContent("Będzie słońce"));
    typeIn(input, command);
    fireEvent.submit(input.closest("form")!);
    await waitFor(() => expect(document.body).not.toHaveTextContent("Będzie słońce"));
    expect(document.body).not.toHaveTextContent("Pytanie o pogodę");
    expect(document.body).not.toHaveTextContent(command);
    expect(screen.queryByTestId("reopen-chat-btn")).not.toBeInTheDocument();
    expect(screen.queryByTestId("reopen-task-btn")).not.toBeInTheDocument();
    expect(input).toHaveFocus();
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(input).toHaveValue("");
    for (const unused of [transport.routeCommand, transport.streamAIChat, transport.createTask, startConversation, clearCurrentConversation]) {
      expect(unused).not.toHaveBeenCalled();
    }
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it("waits for a click with --interactive and accepts a refusal", async () => {
    const transport = makeTransport();
    const input = await open(transport);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    typeIn(input, "/demo --interactive");
    fireEvent.submit(input.closest("form")!);
    await stage();
    for (let i = 0; i < 900 && !screen.queryByTestId("demo-consent"); i += 1) {
      await act(() => vi.advanceTimersByTimeAsync(100));
    }
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(live()).toBe(true);
    fireEvent.click(screen.getByTestId("demo-deny"));
    for (let i = 0; i < 300 && live(); i += 1) {
      await act(() => vi.advanceTimersByTimeAsync(100));
    }
    expect(screen.getByTestId("demo-decision")).toHaveTextContent("Odrzucono");
    expect(screen.queryByTestId("demo-matrix")).not.toBeInTheDocument();
    expect(start).not.toHaveBeenCalled();
    expect(transport.openReference).not.toHaveBeenCalled();
  }, 30_000);

  it("says what is missing instead of inventing numbers", () => {
    const empty = buildScript({ system: null, audit: null, redaction: null, r4: null, errors: {}, elapsed_ms: 1 }, "pl", false, 9);
    for (const line of [empty.scan, empty.audit, empty.redaction, empty.r4]) {
      expect(line.text).not.toMatch(/\d{2}/);
      expect(line.text).toMatch(/nie /i);
    }
    expect([1, 3, 12, 22, 25].map((n) => plural(n, "plik", "pliki", "plików"))).toEqual(["plik", "pliki", "plików", "pliki", "plików"]);
  });
});
