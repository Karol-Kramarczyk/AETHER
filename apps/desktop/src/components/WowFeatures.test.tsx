import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../services/apiClient";
import type { PluginRecord, ReminderItem, TaskRecord, VoiceLevel, VoiceStatusResponse } from "../types/system";
import { ClipboardHistoryList } from "./ClipboardHistoryList";
import { CommandInput } from "./CommandInput";
import { CommandPalette, type CommandPaletteProps } from "./CommandPalette";
import { FloatingGlassOrb } from "./FloatingGlassOrb";
import { countdownShare, OrbRings } from "./OrbRings";
import { PluginSettingsCard } from "./PluginSettingsCard";
import { RegionPanel } from "./RegionPanel";
import { VoiceTab } from "./settings/VoiceTab";
import { WorkspacesCard } from "./settings/WorkspacesCard";

const asTransport = (methods: Partial<AetherTransport>) => methods as AetherTransport;
const task = { id: "t1", title: "Zadanie" } as TaskRecord;

const plugin = (id: string, overrides: Partial<PluginRecord> = {}): PluginRecord => ({
  id,
  schema_version: "1.0",
  name: id,
  version: "1.0.0",
  description: "",
  author: "AETHER",
  entrypoint: "plugin.py",
  capabilities: [],
  permissions: { filesystem: { read: [], write: [] }, network: false, admin: false },
  risk_level: "R0",
  tools: [],
  status: "disabled",
  sha256: "a".repeat(64),
  accepted: false,
  enabled: false,
  ...overrides,
});

describe("CommandPalette", () => {
  const setup = (methods: Partial<AetherTransport> = {}, props: Partial<CommandPaletteProps> = {}) => {
    const callbacks = {
      onClose: vi.fn(),
      onNavigate: vi.fn(),
      onOpenSettings: vi.fn(),
      onOpenHistory: vi.fn(),
      onNewConversation: vi.fn(),
      onOpenConversation: vi.fn(),
      onSearchMemory: vi.fn(),
      onCaptureRegion: vi.fn(),
      onTask: vi.fn(),
      onSubmitCommand: vi.fn(),
    };
    const transport = asTransport({
      listPlugins: vi.fn().mockResolvedValue({
        plugins: [plugin("git-pulse", { name: "Git Pulse", enabled: true }), plugin("dev-ports", { name: "Porty" })],
        isolation_notice: "",
      }),
      getScenes: vi.fn().mockResolvedValue([{ id: "s1", name: "Tryb nauki", steps: [] }]),
      runScene: vi.fn().mockResolvedValue(task),
      listMemories: vi.fn().mockResolvedValue({ entries: [], counts: {}, matching_tasks: [] }),
      runPluginTool: vi.fn().mockResolvedValue({ result: { summary: "ok" } }),
      ...methods,
    });
    render(<CommandPalette transport={transport} busy={false} {...callbacks} {...props} />);
    return { ...callbacks, transport };
  };
  const input = () => screen.getByTestId("palette-input");
  const type = (value: string) => fireEvent.change(input(), { target: { value } });
  const selected = () => screen.getByRole("option", { selected: true });

  it("opens a settings tab with the keyboard only, ignoring Polish letters", async () => {
    const { onOpenSettings, onClose } = setup();
    type("glos i au");
    expect(selected()).toHaveTextContent("Ustawienia → Głos i Audio");
    fireEvent.keyDown(input(), { key: "Enter" });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(onOpenSettings).toHaveBeenCalledWith("voice");
  });

  it("puts the result of a calculation first and copies it with Enter instead of asking the AI", async () => {
    const onCopyAnswer = vi.fn().mockResolvedValue(undefined);
    const { onSubmitCommand, onClose } = setup({}, { onCopyAnswer });
    type("(1080 / 9) * 16");
    expect(screen.getAllByRole("option")[0]).toHaveTextContent("1920");
    expect(selected()).toHaveTextContent("1920");
    type("#7B3FE4");
    expect(screen.getAllByTestId("color-swatch")[0]).toHaveStyle({ backgroundColor: "#7b3fe4" });
    expect(screen.getAllByRole("option").slice(0, 3).map((row) => row.textContent).join(" ")).toMatch(/rgb\(123, 63, 228\).*hsl\(/i);
    type("17 mm to in");
    fireEvent.keyDown(input(), { key: "Enter" });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(onCopyAnswer).toHaveBeenCalledWith(expect.stringMatching(/^0[.,]669/));
    expect(onSubmitCommand).not.toHaveBeenCalled();
  });

  it("runs a scene and offers only enabled plugins", async () => {
    const { onTask } = setup();
    expect(await screen.findByRole("option", { name: /Git Pulse/ })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Porty/ })).not.toBeInTheDocument();
    type("nauki");
    fireEvent.click(await screen.findByRole("option", { name: /Tryb nauki/ }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(task));
  });

  it("searches conversations and memory, and sends anything else as a command", async () => {
    const opened = { conversation: { id: "c1" }, messages: [] };
    const { onOpenConversation, onSubmitCommand } = setup({
      searchEverything: vi.fn().mockResolvedValue([
        { kind: "conversation", id: "c1", title: "Plan ogrodu", detail: "…posadzić pomidory…" },
        { kind: "document", id: "ogrod.md:4", title: "ogrod.md:4", detail: "grządki", path: "C:\\Dom\\ogrod.md", line: 4 },
      ]),
      openConversation: vi.fn().mockResolvedValue(opened),
    });
    type("ogrod");
    expect(await screen.findByRole("option", { name: /ogrod\.md:4/ })).toBeInTheDocument();
    expect(screen.getByText("Moje pliki")).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: /Plan ogrodu/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("option", { name: /Wyślij do AETHER/ }));
    await waitFor(() => expect(onSubmitCommand).toHaveBeenCalledWith("ogrod"));
    fireEvent.click(screen.getByRole("option", { name: /Plan ogrodu/ }));
    await waitFor(() => expect(onOpenConversation).toHaveBeenCalledWith(opened));
  });

  it("completes slash commands and closes with Esc", async () => {
    const { onSubmitCommand, onClose } = setup();
    type("/bri");
    fireEvent.keyDown(input(), { key: "Enter" });
    await waitFor(() => expect(onSubmitCommand).toHaveBeenCalledWith("/brief"));
    onClose.mockClear();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("opens a plugin inside, goes back with Esc, and explains a disabled one", async () => {
    const { onClose } = setup({}, { initialView: { kind: "plugin", id: "git-pulse" } });
    expect(await screen.findByTestId("plugin-panel-git-pulse")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(input()).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("does not run a disabled plugin", async () => {
    const { transport } = setup({}, { initialView: { kind: "plugin", id: "dev-ports" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("jest wyłączona");
    expect(transport.runPluginTool).not.toHaveBeenCalled();
  });
});

describe("slash commands in the command field and the Orb", () => {
  it("completes with the keyboard and leaves the history on arrows for ordinary text", async () => {
    const onSubmit = vi.fn();
    render(<CommandInput onSubmit={onSubmit} disabled={false} submitting={false} commandHistory={["stare"]} errorMessage={null} />);
    const input = screen.getByLabelText("Polecenie dla AETHER");
    fireEvent.change(input, { target: { value: "/vo" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(input).toHaveValue("/voice ");
    expect(onSubmit).not.toHaveBeenCalled();
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSubmit).toHaveBeenCalledWith("/voice naturalny");
    await waitFor(() => expect(input).toHaveValue(""));
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(input).toHaveValue("stare");
  });

  it("works in the Orb bar, and the menu offers OCR and the clipboard history", () => {
    const onSubmitCommand = vi.fn();
    const onReadScreenText = vi.fn();
    const props = {
      state: "idle" as const,
      label: "Gotowy",
      currentTask: null,
      onSubmitCommand,
      onReadScreenText,
      onExpandFullPanel: vi.fn(),
      onTriggerKillSwitch: vi.fn(),
      clipboardHistoryPanel: <p>Moja historia</p>,
    };
    const { rerender } = render(<FloatingGlassOrb {...props} commandBarSignal={1} />);
    const input = screen.getByTestId("quick-command-input");
    fireEvent.change(input, { target: { value: "/pic" } });
    fireEvent.click(within(screen.getByTestId("slash-suggestions")).getByRole("option"));
    expect(onSubmitCommand).toHaveBeenCalledWith("/pick");
    fireEvent.contextMenu(screen.getByTestId("floating-glass-orb"));
    fireEvent.click(screen.getByRole("menuitem", { name: /Offline OCR/ }));
    expect(onReadScreenText).toHaveBeenCalled();
    rerender(<FloatingGlassOrb {...props} commandBarSignal={1} panelRequest={{ panel: "clipboard", seq: 1 }} />);
    expect(screen.getByText("Moja historia")).toBeInTheDocument();
  });

  it("shows the whole report on the Orb tile", () => {
    const report = {
      ...task,
      status: "completed",
      steps: [{ tool_name: "system.brief" }],
      progress: { completed_steps: 1, total_steps: 1 },
      result: { summary: "Wszystko w porządku.", content: "Komputer: CPU 5%" },
    } as unknown as TaskRecord;
    render(
      <FloatingGlassOrb
        state="completed"
        label="Gotowe"
        currentTask={report}
        panelRequest={{ panel: "details", seq: 1 }}
        onSubmitCommand={vi.fn()}
        onExpandFullPanel={vi.fn()}
        onTriggerKillSwitch={vi.fn()}
      />
    );
    expect(screen.getByTestId("floating-orb-task-content")).toHaveTextContent("Komputer: CPU 5%");
  });
});

describe("Plugin Hub", () => {
  const passed = { passed: true, sha256: "a".repeat(64), issues: [] };
  const records = [
    plugin("git-pulse", { name: "Git Pulse", category: "dev", enabled: true, accepted: true, status: "enabled" }),
    plugin("weather-openmeteo", {
      name: "Pogoda",
      category: "network",
      permissions: {
        filesystem: { read: [], write: [] },
        network: true,
        admin: false,
        host_services: ["weather.forecast"],
      },
    }),
  ];
  const setup = (plugins: PluginRecord[]) => {
    const calls = {
      onRefresh: vi.fn(),
      onValidate: vi.fn(),
      onTest: vi.fn(),
      onAccept: vi.fn(),
      onEnable: vi.fn(),
      onDisable: vi.fn(),
      onRevoke: vi.fn(),
      onPrepare: vi.fn(),
      onAcceptAndEnable: vi.fn(),
    };
    const card = (next: PluginRecord[], busy = false) => (
      <PluginSettingsCard pluginsData={{ plugins: next, isolation_notice: "" }} busy={busy} {...calls} />
    );
    const { rerender } = render(card(plugins));
    return { ...calls, update: (next: PluginRecord[], busy?: boolean) => rerender(card(next, busy)) };
  };

  it("filters by category, activity and text", () => {
    setup(records);
    const names = () => screen.queryAllByRole("heading", { level: 3 }).map((item) => item.textContent);
    fireEvent.click(screen.getByRole("button", { name: "Sieć" }));
    expect(names()).toEqual(["Pogoda"]);
    fireEvent.click(screen.getByRole("button", { name: "Włączone" }));
    expect(names()).toEqual(["Git Pulse"]);
    fireEvent.click(screen.getByRole("button", { name: "Wszystkie" }));
    fireEvent.change(screen.getByLabelText("Szukaj wtyczek"), { target: { value: "POGODA" } });
    expect(names()).toEqual(["Pogoda"]);
  });

  it("enables only after checks and an explicit agreement to the listed permissions", () => {
    const { onPrepare, onAcceptAndEnable, onEnable, update } = setup(records);
    fireEvent.click(screen.getByTestId("plugin-toggle-weather-openmeteo"));
    expect(onPrepare).toHaveBeenCalledWith("weather-openmeteo");
    expect(screen.queryByTestId("plugin-accept-enable-btn-weather-openmeteo")).not.toBeInTheDocument();
    update([
      records[0],
      { ...records[1], status: "tested", validation: passed, test_report: { ...passed, duration_ms: 5, checks: [] } },
    ]);
    const guide = screen.getByTestId("plugin-guide-weather-openmeteo");
    expect(guide).toHaveTextContent("współrzędne do Open-Meteo");
    expect(onAcceptAndEnable).not.toHaveBeenCalled();
    fireEvent.click(within(guide).getByRole("button", { name: "Akceptuję i włączam" }));
    expect(onAcceptAndEnable).toHaveBeenCalledWith("weather-openmeteo");
    expect(onEnable).not.toHaveBeenCalled();
  });

  it("does not offer acceptance when the checks failed", () => {
    const { update } = setup([records[1]]);
    fireEvent.click(screen.getByTestId("plugin-toggle-weather-openmeteo"));
    update([{ ...records[1], status: "rejected", validation: { ...passed, passed: false } }]);
    expect(screen.getByTestId("plugin-guide-weather-openmeteo")).toHaveTextContent("nie przeszła sprawdzenia");
    expect(screen.queryByRole("button", { name: "Akceptuję i włączam" })).not.toBeInTheDocument();
  });
});

describe("Orb rings", () => {
  const item = (due_at: number, created_at: number) => ({ id: `${due_at}`, due_at, created_at }) as ReminderItem;
  const media = (reduced: boolean) =>
    vi.stubGlobal("matchMedia", () => ({ matches: reduced, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  afterEach(() => vi.unstubAllGlobals());

  it("follows the nearest countdown and ignores far reminders", () => {
    expect(countdownShare([], 50)).toBeNull();
    expect(countdownShare([item(200, 0), item(100, 0)], 25)).toBe(0.75);
    expect(countdownShare([item(100_000, 0)], 50)).toBeNull();
    expect(countdownShare([item(40, 0)], 50)).toBeNull();
  });

  it("moves with the real level and closes the stream when it goes quiet or unmounts", async () => {
    media(false);
    let send: (level: VoiceLevel) => void = () => undefined;
    let signal: AbortSignal | undefined;
    const streamVoiceLevel = vi.fn((onLevel: (level: VoiceLevel) => void, abort: AbortSignal) => {
      send = onLevel;
      signal = abort;
      return new Promise<void>((resolve) => abort.addEventListener("abort", () => resolve()));
    });
    const transport = asTransport({ streamVoiceLevel });
    const { rerender } = render(<OrbRings transport={transport} audioActive reminders={[]} size={98} />);
    act(() => send({ state: "speaking", level: 1 }));
    await waitFor(() => expect(screen.getByTestId("orb-audio-ring").style.transform).toBe("scale(1.150)"));
    act(() => send({ state: "speaking", level: 0 }));
    await waitFor(() => expect(screen.getByTestId("orb-audio-ring").style.transform).toBe("scale(1.020)"), { timeout: 4000 });
    rerender(<OrbRings transport={transport} audioActive={false} reminders={[]} size={98} />);
    expect(signal?.aborted).toBe(true);
    expect(screen.queryByTestId("orb-audio-ring")).not.toBeInTheDocument();
    await act(async () => undefined);
    expect(streamVoiceLevel).toHaveBeenCalledTimes(1);
  });

  it("stays still with reduced motion and opens no stream", () => {
    media(true);
    const streamVoiceLevel = vi.fn();
    render(<OrbRings transport={asTransport({ streamVoiceLevel })} audioActive reminders={[]} size={98} />);
    expect(screen.getByTestId("orb-audio-ring")).toHaveAttribute("data-live", "false");
    expect(streamVoiceLevel).not.toHaveBeenCalled();
  });

  it("disappears while the window is hidden", () => {
    media(false);
    const streamVoiceLevel = vi.fn(() => new Promise<void>(() => undefined));
    render(<OrbRings transport={asTransport({ streamVoiceLevel })} audioActive reminders={[]} size={98} />);
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.queryByTestId("orb-audio-ring")).not.toBeInTheDocument();
    hidden.mockRestore();
  });
});

describe("clipboard history", () => {
  const entries = [{ id: "e1", preview: "ważny tekst", chars: 11, source: "notepad.exe", at: 1_790_000_000 }];

  it("copies back with a click and sends to Gemini only through a consent task", async () => {
    const copyFromClipboardHistory = vi.fn().mockResolvedValue({});
    const startClipboardAction = vi.fn().mockResolvedValue(task);
    const onTask = vi.fn();
    render(
      <ClipboardHistoryList
        transport={asTransport({
          getClipboardHistory: vi.fn().mockResolvedValue({ enabled: true, entries }),
          copyFromClipboardHistory,
          startClipboardAction,
        })}
        onTask={onTask}
      />
    );
    fireEvent.click(await screen.findByText("ważny tekst"));
    expect(await screen.findByText("Skopiowano")).toBeInTheDocument();
    expect(copyFromClipboardHistory).toHaveBeenCalledWith("e1");
    expect(startClipboardAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Skróć" }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(task));
    expect(startClipboardAction).toHaveBeenCalledWith("shorten", undefined, "e1");
    expect(window.localStorage).toHaveLength(0);
  });

  it("says where to turn it on", async () => {
    render(
      <ClipboardHistoryList
        transport={asTransport({ getClipboardHistory: vi.fn().mockResolvedValue({ enabled: false, entries: [] }) })}
        onTask={vi.fn()}
      />
    );
    expect(await screen.findByText(/Historia schowka jest wyłączona/)).toBeInTheDocument();
  });
});

describe("screen region", () => {
  it("reads the text locally and starts a consent task for Gemini", async () => {
    const analyzeScreenRegion = vi
      .fn()
      .mockResolvedValueOnce({ result: { ocr_text: "Błąd 404", warning: null } })
      .mockResolvedValueOnce({ task });
    const onTask = vi.fn();
    render(
      <RegionPanel
        region={{ ref: "f".repeat(32), width: 300, height: 120 }}
        transport={asTransport({ analyzeScreenRegion })}
        onTask={onTask}
        onAgain={vi.fn()}
        onDismiss={vi.fn()}
      />
    );
    expect(analyzeScreenRegion).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Odczytaj tekst lokalnie" }));
    expect(await screen.findByTestId("region-text")).toHaveTextContent("Błąd 404");
    expect(analyzeScreenRegion).toHaveBeenCalledWith("f".repeat(32), "ocr_only");
    expect(onTask).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Opisz w Gemini (R2)" }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(task));
  });
});

describe("voice effect and window layouts", () => {
  it("saves the chosen effect and plays a sample", () => {
    const onUpdate = vi.fn();
    const onTestSpeak = vi.fn();
    const status = {
      settings: { voice_enabled: true, default_voice_id: "x", speech_rate: 1, volume: 1, push_to_talk_shortcut: "" },
      voices: [],
      tts_engine: { name: "", available: true, reason: null },
      stt_engine: { name: "", available: true, reason: null },
    } as unknown as VoiceStatusResponse;
    render(
      <VoiceTab voiceStatus={status} updating={false} speaking={false} feedback={null} onUpdate={onUpdate} onTestSpeak={onTestSpeak} />
    );
    expect(screen.getByTestId("voice-effect-aether_ai")).toBeChecked();
    fireEvent.click(screen.getByTestId("voice-effect-robot"));
    expect(onUpdate).toHaveBeenCalledWith({ voice_effect: "robot" });
    fireEvent.click(screen.getByRole("button", { name: "Testuj charakter" }));
    expect(onTestSpeak).toHaveBeenCalled();
  });

  it("saves and restores a window layout", async () => {
    const saved = [{ id: "w1", name: "Kodowanie", volume: 30, preferences: null, programs: ["VS Code"], window_count: 1 }];
    const saveWorkspace = vi.fn().mockResolvedValue(saved);
    const onTaskStarted = vi.fn();
    render(
      <WorkspacesCard
        transport={asTransport({
          getWorkspaces: vi.fn().mockResolvedValue([]),
          saveWorkspace,
          runWorkspace: vi.fn().mockResolvedValue(task),
        })}
        onTaskStarted={onTaskStarted}
      />
    );
    fireEvent.change(screen.getByLabelText("Nazwa układu"), { target: { value: "Kodowanie" } });
    fireEvent.click(screen.getByLabelText("Zapamiętaj styl odpowiedzi i głos"));
    fireEvent.click(screen.getByRole("button", { name: "Zapisz obecny układ" }));
    expect(await screen.findByTestId("workspace-row")).toHaveTextContent("VS Code · głośność 30%");
    expect(saveWorkspace).toHaveBeenCalledWith({ name: "Kodowanie", volume: true, preferences: false });
    fireEvent.click(screen.getByRole("button", { name: "Przywróć: Kodowanie" }));
    await waitFor(() => expect(onTaskStarted).toHaveBeenCalledWith(task));
  });
});
