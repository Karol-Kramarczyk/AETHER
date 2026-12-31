import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import appSource from "./App.tsx?raw";
import orbSource from "./components/FloatingGlassOrb.tsx?raw";
import { AppHeader } from "./components/AppHeader";
import { FloatingGlassOrb, type FloatingGlassOrbProps } from "./components/FloatingGlassOrb";
import { AuditView } from "./components/operations/AuditView";
import { HudView } from "./components/operations/HudView";
import { VaultView } from "./components/operations/VaultView";
import { AWAY_MS, LINGER_MS, SAFE_ZONE_PX, SLIDE_MS, watchAttention } from "./components/orbital/dismiss";
import { RemindersPanel } from "./components/RemindersPanel";
import type { AetherTransport } from "./services/apiClient";
import { parseSlash, suggestSlash } from "./services/slashCommands";
import type { NativeOrbAttention } from "./services/tauriBridge";
import type { AuditData, HudData, ReminderItem, VaultNote } from "./types/system";
// The bars are loaded on demand; here they are already in memory, so fake clocks do not wait for them.
import "./components/orbital/OrbitalContextBars";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(0);
});

const now = () => Date.now() / 1000;
const timer = (over: Partial<ReminderItem> = {}): ReminderItem => ({
  id: "t1", kind: "timer", text: "nauka", created_at: now() - 60, due_at: now() + 540, status: "active", late: false,
  total_seconds: 600, paused_left: null, cycle: null, ...over,
});

const attention = (over: Partial<NativeOrbAttention> = {}): NativeOrbAttention => ({
  x: 500, y: 500, distance: 0, button_down: false, external: true, foreground_changes: 3, last_input: 100, ...over,
});

/** Feeds samples 100 ms apart, the first ones after the moment in which the bar settles. */
function follow(samples: Array<Partial<NativeOrbAttention>>): number {
  let state = watchAttention(null, attention(samples[0]), 0).state;
  for (let index = 1; index < samples.length; index += 1) {
    const next = watchAttention(state, attention(samples[index]), 700 + index * 100);
    if (next.dismiss) {
      return index;
    }
    state = next.state;
  }
  return -1;
}

describe("Smart Dismiss", () => {
  const far = SAFE_ZONE_PX + 40;

  it("closes when the pointer clearly goes away, not when it only crosses the edge", () => {
    expect(follow([{}, { distance: 90 }, { distance: 90 }, { distance: 90 }, { distance: 90 }])).toBe(-1);
    expect(follow([{}, { distance: far, x: 700 }, { distance: 20, x: 560 }, { distance: far, x: 700 }, { distance: 0 }])).toBe(-1);
    expect(follow([{}, { distance: far, x: 700 }, { distance: far, x: 710 }, { distance: far, x: 720 }])).toBe(1 + AWAY_MS / 100);
  });

  it("waits for a pointer that was far away from the beginning, until it travels", () => {
    const resting = { distance: 900, x: 1500 };
    expect(follow([resting, resting, resting, resting, resting])).toBe(-1);
    expect(follow([resting, { distance: 890, x: 1490 }, { distance: 880, x: 1480 }, { distance: 880, x: 1480 }])).toBe(-1);
    expect(follow([resting, { distance: 700, x: 1300 }, { distance: 650, x: 1250 }, { distance: 600, x: 1200 }])).toBe(3);
  });

  it("closes after a click elsewhere, a change of the window and typing in another program", () => {
    expect(follow([{ distance: 50 }, { distance: 50, button_down: true }])).toBe(1);
    expect(follow([{}, { button_down: true }, {}])).toBe(-1);
    expect(follow([{ distance: 50 }, { distance: 50, foreground_changes: 4 }])).toBe(1);
    const typing = [100, 130, 160, 190].map((last_input) => ({ distance: 50, last_input }));
    expect(follow(typing)).toBe(2);
    expect(follow(typing.map((item) => ({ ...item, external: false })))).toBe(-1);
  });

  it("forgives the focus change and the key that opened the bar", () => {
    const first = watchAttention(null, attention({ distance: 50 }), 0).state;
    const settled = watchAttention(first, attention({ distance: 50, foreground_changes: 5, last_input: 140 }), 100);
    expect(settled.dismiss).toBe(false);
    expect(watchAttention(settled.state, attention({ distance: 50, foreground_changes: 5, last_input: 140 }), 900).dismiss).toBe(false);
  });
});

describe("bars beside the Orb", () => {
  beforeEach(() => void vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date", "requestAnimationFrame", "cancelAnimationFrame", "performance"] }));

  const settle = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
  const bar = () => screen.queryByTestId("orbital-bar");
  const setOrbitalAudio = vi.fn().mockResolvedValue({ result: {} });
  const transport = {
    getOrbitalAudio: vi.fn().mockResolvedValue({ volume: 70, muted: false, microphone_muted: false }),
    setOrbitalAudio,
    getOrbitalTelemetry: vi.fn().mockResolvedValue({ cpu_percent: 21, ram_percent: 64, gpu_temperature_c: 48 }),
    toggleMicrophone: vi.fn().mockResolvedValue({ muted: true }),
    getOrbWidget: vi.fn().mockResolvedValue({ media: { title: "Lofi", artist: "Radio", playing: true } }),
    controlMedia: vi.fn().mockResolvedValue({}),
  } as unknown as AetherTransport;
  const show = (over: Partial<FloatingGlassOrbProps> = {}) => {
    const props: FloatingGlassOrbProps = {
      state: "idle", label: "Gotowy", currentTask: null, transport, orbital: [],
      onSubmitCommand: vi.fn(), onExpandFullPanel: vi.fn(), onTriggerKillSwitch: vi.fn(), ...over,
    };
    const view = render(<FloatingGlassOrb {...props} />);
    return (next: Partial<FloatingGlassOrbProps>) => view.rerender(<FloatingGlassOrb {...props} {...next} />);
  };
  const volume = { key: "a:audio", widget: { kind: "audio", program: "Spotify", volume: 40, muted: false } } as const;

  it("shows only the Orb during ordinary conversation and for results older than the Orb", async () => {
    const update = show({ orbital: [volume] });
    await settle(500);
    expect(bar()).toBeNull();
    update({ orbital: [volume], replyText: "Stolicą Francji jest Paryż." });
    await settle(500);
    expect(bar()).toBeNull();
    expect(screen.queryByTestId("floating-orb-side")).toBeNull();
  });

  it("slides the volume out, lets it be changed and goes away after five quiet seconds", async () => {
    const update = show();
    update({ orbital: [volume] });
    await settle(50);
    await settle(50);
    expect(bar()).toHaveAttribute("data-kind", "audio");
    expect(bar()).toHaveTextContent("Spotify");
    expect(bar()).toHaveTextContent("40%");
    expect(within(bar()!).getByTestId("orbital-fill").style.transform).toBe("scaleX(0.4)");
    fireEvent.change(screen.getByRole("slider"), { target: { value: "55" } });
    fireEvent.change(screen.getByRole("slider"), { target: { value: "60" } });
    await settle(200);
    expect(setOrbitalAudio.mock.calls).toEqual([[{ program: "Spotify", volume: 60 }]]);
    await settle(LINGER_MS - 400);
    expect(bar()).toHaveAttribute("data-closing", "false");
    await settle(500);
    await settle(SLIDE_MS);
    expect(bar()).toBeNull();
    // The same result does not come back.
    update({ orbital: [{ ...volume }] });
    await settle(500);
    expect(bar()).toBeNull();
  });

  it("stays while the pointer rests on it (Hover Lock)", async () => {
    const update = show();
    update({ orbital: [volume] });
    await settle(50);
    fireEvent.pointerEnter(bar()!);
    await settle(LINGER_MS * 3);
    expect(bar()).toHaveAttribute("data-closing", "false");
    fireEvent.pointerLeave(bar()!);
    await settle(LINGER_MS + 10);
    await settle(SLIDE_MS + 10);
    expect(bar()).toBeNull();
  });

  it("follows the steps of a task and then its result", async () => {
    const update = show();
    const step = (at: number) => ({ key: "b:task_progress", widget: { kind: "task_progress", label: `Krok ${at}`, step: at, total: 3 } }) as const;
    update({ orbital: [step(1)] });
    await settle(LINGER_MS * 2);
    expect(bar()).toHaveTextContent("Krok 1");
    update({ orbital: [step(2)] });
    await settle(50);
    expect(bar()).toHaveTextContent("Krok 2");
    expect(bar()).toHaveTextContent("2/3");
    update({ orbital: [] });
    await settle(LINGER_MS + 10);
    await settle(SLIDE_MS + 10);
    expect(bar()).toBeNull();
  });

  it("shows the timer, the music and the load of the computer", async () => {
    const onPauseTimer = vi.fn();
    const update = show();
    const base = { timers: [timer()], onPauseTimer, onCancelTimer: vi.fn() };
    update({ ...base, orbital: [{ key: "c:timer", widget: { kind: "timer", timer_id: "t1" } }] });
    await settle(50);
    expect(bar()).toHaveTextContent("nauka");
    expect(bar()).toHaveTextContent("09:00");
    fireEvent.click(screen.getByRole("button", { name: "Wstrzymaj timer" }));
    expect(onPauseTimer).toHaveBeenCalledWith("t1", true);
    update({ ...base, orbital: [{ key: "d:media", widget: { kind: "media" } }] });
    await settle(50);
    expect(bar()).toHaveTextContent("Lofi");
    update({ ...base, orbital: [{ key: "alert:1", widget: { kind: "telemetry" } }] });
    await settle(50);
    expect(bar()).toHaveTextContent("48°C");
  });

  it("asks where the pointer is only while a bar is out, and gives the window back its size", async () => {
    let sample = attention();
    const invoke = vi.fn(async (command: string) =>
      command === "get_orb_attention" ? sample : command === "get_orb_placement" ? { opens_left: false, opens_up: false } : null
    );
    window.__TAURI_INTERNALS__ = { invoke } as never;
    try {
      const update = show();
      await settle(1000);
      const asked = () => invoke.mock.calls.filter(([command]) => command === "get_orb_attention").length;
      const sizes = () => invoke.mock.calls.filter(([command]) => command === "set_orb_panel").map((call) => (call as unknown[])[1]);
      expect(asked()).toBe(0);
      const room = () => screen.getByTestId("floating-glass-orb-container").dataset.room;
      // Until the window has grown, a bar would slide out behind its edge.
      expect(room()).toBe("false");
      update({ orbital: [volume] });
      await settle(800);
      expect(room()).toBe("true");
      expect(asked()).toBeGreaterThan(5);
      expect(sizes().at(-1)).toEqual({ panelHeight: 1, focus: false });
      sample = attention({ x: 900, distance: 320 });
      await settle(500);
      await settle(SLIDE_MS);
      expect(bar()).toBeNull();
      expect(sizes().at(-1)).toEqual({ panelHeight: 0, focus: false });
      expect(room()).toBe("false");
      const before = asked();
      await settle(1000);
      expect(asked()).toBe(before);
    } finally {
      delete window.__TAURI_INTERNALS__;
    }
  });
});

describe("timers", () => {
  const header = (timers: ReminderItem[], onOpenTimers = vi.fn()) => (
    <AppHeader view="assistant" dnd={null} eyesEnabled timers={timers} onOpenTimers={onOpenTimers} onNavigate={vi.fn()} onOpenPalette={vi.fn()} onFloatingOrb={vi.fn()} />
  );

  it("counts down in the header only while something runs", () => {
    vi.useFakeTimers();
    const open = vi.fn();
    const { rerender } = render(header([], open));
    expect(screen.queryByTestId("header-timer-pill")).toBeNull();
    const running = [timer(), timer({ id: "t2", due_at: now() + 5000 })];
    rerender(header(running, open));
    expect(screen.getByTestId("header-timer-pill")).toHaveTextContent("nauka09:00+1");
    act(() => void vi.advanceTimersByTime(2000));
    expect(screen.getByTestId("header-timer-pill")).toHaveTextContent("08:58");
    fireEvent.click(screen.getByTestId("header-timer-pill"));
    expect(open).toHaveBeenCalled();
  });

  it("lists paused timers and the phase of a Pomodoro", () => {
    const onPause = vi.fn();
    const paused = timer({ id: "p", text: "Pomodoro", kind: "pomodoro", paused_left: 300, cycle: { phase: "work", round: 2, rounds: 4 } });
    render(<RemindersPanel reminders={{ now: now(), active: [timer()], paused: [paused], due: [] }} onRemove={vi.fn()} onPause={onPause} />);
    expect(screen.getByText("Praca 2/4")).toBeInTheDocument();
    expect(screen.getByText("05:00")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Wznów: Pomodoro" }));
    expect(onPause).toHaveBeenCalledWith("p", false);
  });

  it.each([
    ["/timer 25m nauka", "ustaw timer na 25 min: nauka"],
    ["/timer pomodoro", "pomodoro"],
    ["/timer pomodoro 50/10 dnd", "pomodoro 50/10 dnd"],
    ["/timer list", "ile zostało czasu"],
    ["/timer cancel", "anuluj timer"],
    ["/timer cancel nauka", "anuluj timer nauka"],
    ["/briefing", "zrób briefing"],
  ])("%s", (typed, command) => expect(parseSlash(typed)).toEqual({ type: "command", command }));

  it("reads the notes and the panels", () => {
    expect(parseSlash("/note")).toEqual({ type: "note", mode: "open", text: "" });
    expect(parseSlash("/note dodaj git rebase\n--onto")).toEqual({ type: "note", mode: "add", text: "git rebase\n--onto" });
    expect(parseSlash("/note kup mleko")).toEqual({ type: "note", mode: "add", text: "kup mleko" });
    expect(parseSlash("/note constructor")).toEqual({ type: "note", mode: "add", text: "constructor" });
    expect(parseSlash("/note szukaj docker")).toEqual({ type: "note", mode: "search", text: "docker" });
    expect(parseSlash("/note dodaj")?.type).toBe("error");
    expect(parseSlash("/timer pomodoro kiedyś")?.type).toBe("error");
    expect([parseSlash("/hud"), parseSlash("/audit")]).toEqual([{ type: "hud" }, { type: "audit" }]);
    expect(suggestSlash("/timer p", { scenes: [], plugins: [] }).map((item) => item.value)).toContain("/timer pomodoro");
  });
});

describe("panels", () => {
  it("are loaded on demand", () => {
    for (const name of ["operations/HudView", "operations/AuditView", "operations/VaultView"]) {
      expect(appSource).toContain(`import("./components/${name}")`);
      expect(appSource).not.toMatch(new RegExp(`^import (?!type).*${name}`, "m"));
    }
    expect(orbSource).toContain('import("./orbital/OrbitalContextBars")');
    expect(orbSource).not.toMatch(/^import (?!type).*OrbitalContextBars/m);
  });

  it("HUD asks only while it is open and draws the last minute", async () => {
    vi.useFakeTimers();
    let at = 1000;
    const read = (): HudData => ({
      at: (at += 2),
      load: { cpu_percent: 20, ram_percent: 61, ram_used_gb: 9.8, ram_total_gb: 16, gpu_temperature_c: null, disk_free_gb: 100 },
      processes: [{ name: "chrome.exe", pid: 4, cpu_percent: 12.5, ram_mb: 900 }],
      ports: [{ port: 5173, process: "node.exe", pid: 9 }],
      microphone: { muted: false, device: "USB" } as HudData["microphone"],
      timers: [timer()],
    });
    const getHud = vi.fn(async () => read());
    const toggle = vi.fn().mockResolvedValue(undefined);
    const view = render(<HudView transport={{ getHud } as unknown as AetherTransport} onToggleMicrophone={toggle} />);
    await act(async () => void (await vi.advanceTimersByTimeAsync(100_000)));
    expect(screen.getAllByTestId("hud-chart")).toHaveLength(3);
    expect(screen.getByText("61%")).toBeInTheDocument();
    expect(screen.getByText("chrome.exe")).toBeInTheDocument();
    expect(screen.getByText("5173")).toBeInTheDocument();
    // 60 s of measurements every 2 s, however long the panel stays open.
    expect(screen.getAllByTestId("hud-line")[0].getAttribute("d")!.match(/[ML]/g)).toHaveLength(31);
    expect(screen.getAllByTestId("hud-line")[2].getAttribute("d")).toBe("");
    fireEvent.click(screen.getByTestId("mic-mute-btn"));
    expect(toggle).toHaveBeenCalled();
    await act(async () => void (await vi.advanceTimersByTimeAsync(10)));
    view.unmount();
    const asked = getHud.mock.calls.length;
    await vi.advanceTimersByTimeAsync(10_000);
    expect(getHud).toHaveBeenCalledTimes(asked);
  });

  it("audit filters by risk, counts secrets without showing them and undoes through a tool", async () => {
    const data: AuditData = {
      events: [{ id: 1, tool_name: "windows.dev_ops", risk_level: "R4", decision: "blocked_r4", reason: "Proces krytyczny", created_at: "2026-12-30T20:00:00Z" }],
      levels: { R0: 5, R1: 4, R2: 3, R3: 2, R4: 1 }, blocked_r4: 1, masked_secrets: 7,
      undo: [{ id: "layout", risk: "R1", target: "3" }, { id: "files", risk: "R2", target: "Pobrane" }],
    };
    const getAudit = vi.fn().mockResolvedValue(data);
    const undoOperation = vi.fn(async (id: string) => (id === "layout" ? { result: { summary: "Cofnięto zmianę układu." } } : { task: { id: "zgoda" } }));
    const onTask = vi.fn();
    render(<AuditView transport={{ getAudit, undoOperation } as unknown as AetherTransport} onTask={onTask} />);
    expect(await screen.findByText("Zablokowane na stałe")).toBeInTheDocument();
    expect(screen.getByTestId("audit-masked")).toHaveTextContent("7");
    fireEvent.click(screen.getByRole("button", { name: /^R4/ }));
    await waitFor(() => expect(getAudit).toHaveBeenLastCalledWith("R4"));
    const [layout, files] = screen.getAllByRole("button", { name: "Cofnij" });
    fireEvent.click(layout);
    expect(await screen.findByRole("status")).toHaveTextContent("Cofnięto zmianę układu.");
    fireEvent.click(files);
    await waitFor(() => expect(onTask).toHaveBeenCalledWith({ id: "zgoda" }));
  });

  it("the vault searches, copies with one click and asks before deleting", async () => {
    const note: VaultNote = { id: 3, kind: "snippet", title: "ffmpeg", content: "ffmpeg -i a.mp4 a.wav", tags: ["audio"], pinned: false, updated_at: 1 };
    const getVault = vi.fn().mockResolvedValue([note]);
    const deleteVaultNote = vi.fn().mockResolvedValue({ task: { id: "zgoda" } });
    const saveVaultNote = vi.fn().mockResolvedValue({ result: { summary: "Zapisano w skarbcu: ffmpeg." } });
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const onTask = vi.fn();
    render(<VaultView transport={{ getVault, deleteVaultNote, saveVaultNote } as unknown as AetherTransport} initialQuery="ffmpeg" onTask={onTask} />);
    fireEvent.click(await screen.findByRole("button", { name: "Kopiuj: ffmpeg" }));
    expect(getVault).toHaveBeenCalledWith("ffmpeg");
    expect(writeText).toHaveBeenCalledWith(note.content);
    expect(await screen.findByText("Skopiowano")).toBeInTheDocument();
    // Pinning keeps the title and the tags.
    fireEvent.click(screen.getByRole("button", { name: "Przypnij" }));
    await waitFor(() => expect(saveVaultNote).toHaveBeenCalledWith({ content: note.content, title: "ffmpeg", tags: "audio", note_id: 3, pinned: true }));
    fireEvent.click(screen.getByRole("button", { name: "Usuń (zgoda R2)" }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith({ id: "zgoda" }));
  });
});
