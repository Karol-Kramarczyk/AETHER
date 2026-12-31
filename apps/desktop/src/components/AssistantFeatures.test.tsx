import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, type AetherTransport } from "../services/apiClient";
import type {
  ContextRule,
  DesktopSettings,
  ExtractedDocument,
  KnowledgeStatus,
  NotificationsResponse,
  OrbWidgetData,
  PluginRecord,
  VoiceNote,
} from "../types/system";
import { DayBars } from "./charts";
import { CommandPalette } from "./CommandPalette";
import { DocumentPanel, type DocumentPanelProps } from "./DocumentPanel";
import { NotificationsPanel } from "./NotificationsPanel";
import { NowPlayingPill, OrbWidgetPanel } from "./OrbWidget";
import { PluginSettingsCard } from "./PluginSettingsCard";
import { BackupCard } from "./settings/BackupCard";
import { ContextRulesCard } from "./settings/ContextRulesCard";
import { GeneralTab } from "./settings/GeneralTab";
import { KnowledgeCard } from "./settings/KnowledgeCard";
import { UsageCard } from "./settings/UsageCard";
import { SmartChips } from "./SmartChips";
import { VoiceNotePanel } from "./VoiceNotePanel";

const asTransport = (methods: Partial<AetherTransport>) => methods as AetherTransport;
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const DND_OFF = { active: false, manual: false, rule: null };
const DND_ON = { active: true, manual: true, rule: null };

afterEach(() => {
  vi.unstubAllGlobals();
  expect(window.localStorage).toHaveLength(0);
  expect(window.sessionStorage).toHaveLength(0);
});

describe("notification center", () => {
  const data: NotificationsResponse = {
    items: [
      { id: 2, kind: "security", text: "Zablokowano akcję R4: okno wrażliwe.", created_at: 1_800_000_000, read: false },
      { id: 1, kind: "timer", text: "Timer: herbata", created_at: 1_799_999_000, read: true },
    ],
    unread: 1,
    dnd: DND_OFF,
  };
  const setup = () => {
    const onChange = vi.fn();
    const transport = asTransport({
      getNotifications: vi.fn().mockResolvedValue(data),
      readNotifications: vi.fn().mockResolvedValue({ ...data, unread: 0, items: data.items.map((item) => ({ ...item, read: true })) }),
      clearNotifications: vi.fn().mockResolvedValue({ ...data, items: [], unread: 0 }),
      setDnd: vi.fn().mockResolvedValue(DND_ON),
    });
    render(<NotificationsPanel transport={transport} onChange={onChange} />);
    return { transport, onChange };
  };

  it("filters by kind, marks as read and clears", async () => {
    const { onChange } = setup();
    expect(await screen.findAllByTestId("notification")).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("Rodzaj powiadomień"), { target: { value: "security" } });
    expect(screen.getAllByTestId("notification")).toHaveLength(1);
    expect(screen.getByTestId("notification")).toHaveAttribute("data-read", "false");
    press("Oznacz jako przeczytane");
    await waitFor(() => expect(screen.getByTestId("notification")).toHaveAttribute("data-read", "true"));
    expect(onChange).toHaveBeenLastCalledWith(0, DND_OFF);
    press("Wyczyść");
    expect(await screen.findByText("Brak powiadomień.")).toBeInTheDocument();
  });

  it("switches Do Not Disturb in the backend", async () => {
    const { transport, onChange } = setup();
    await screen.findAllByTestId("notification");
    fireEvent.click(screen.getByTestId("dnd-toggle"));
    await waitFor(() => expect(onChange).toHaveBeenLastCalledWith(1, DND_ON));
    expect(transport.setDnd).toHaveBeenCalledWith(true);
  });
});

describe("voice note", () => {
  const note = (state: VoiceNote["state"], rest: Partial<VoiceNote> = {}): VoiceNote => ({
    state, seconds: 3.4, max_seconds: 60, text: "", error: null, ...rest,
  });
  const setup = (first: VoiceNote, methods: Partial<AetherTransport> = {}) => {
    const calls = { onSubmitCommand: vi.fn(), onSendToChat: vi.fn(), onRecording: vi.fn(), onClose: vi.fn() };
    const transport = asTransport({
      getVoiceNote: vi.fn().mockResolvedValue(first),
      startVoiceNote: vi.fn(),
      stopVoiceNote: vi.fn().mockResolvedValue(note("ready", { text: "kupić chleb" })),
      discardVoiceNote: vi.fn().mockResolvedValue(note("idle")),
      runPluginTool: vi.fn().mockResolvedValue({ result: { summary: "Zapisano notatkę." } }),
      ...methods,
    });
    render(<VoiceNotePanel transport={transport} {...calls} />);
    return { transport, ...calls };
  };

  it("ends the recording with Esc before any other Esc handler, then saves only on a click", async () => {
    const other = vi.fn();
    window.addEventListener("keydown", other);
    const { transport, onRecording } = setup(note("recording"));
    expect(await screen.findByText("Nagrywam 3 / 60 s")).toBeInTheDocument();
    await waitFor(() => expect(onRecording).toHaveBeenLastCalledWith(true));
    // The panel follows a recording; it never turns the microphone on by itself.
    expect(transport.startVoiceNote).not.toHaveBeenCalled();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(await screen.findByLabelText("Treść notatki głosowej")).toHaveValue("kupić chleb");
    window.removeEventListener("keydown", other);
    expect(other).not.toHaveBeenCalled();
    expect(onRecording).toHaveBeenLastCalledWith(false);
    expect(transport.runPluginTool).not.toHaveBeenCalled();
    press("Zapisz w notatkach");
    expect(await screen.findByText("Zapisano notatkę.")).toBeInTheDocument();
    expect(transport.runPluginTool).toHaveBeenCalledWith("notes-quickpad", "save", { content: "kupić chleb", tags: "głos" });
  });

  it("makes a reminder through the ordinary command and throws the note away", async () => {
    const { transport, onSubmitCommand, onClose } = setup(note("ready", { text: "zadzwonić\ndo domu" }));
    fireEvent.change(await screen.findByLabelText("Termin przypomnienia"), { target: { value: "za 1 godz" } });
    press("Utwórz przypomnienie");
    expect(onSubmitCommand).toHaveBeenCalledWith("przypomnij mi za 1 godz: zadzwonić do domu");
    expect(transport.discardVoiceNote).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
  });

  it("sends the corrected text to the chat", async () => {
    const { onSendToChat } = setup(note("ready", { text: "co to jest fraktal" }));
    fireEvent.change(await screen.findByLabelText("Treść notatki głosowej"), { target: { value: "Co to jest fraktal?" } });
    press("Wyślij do czatu");
    expect(onSendToChat).toHaveBeenCalledWith("Co to jest fraktal?");
  });

  it("says what went wrong and can record again", async () => {
    const { transport } = setup(note("error", { error: "Nie usłyszano mowy." }), {
      startVoiceNote: vi.fn().mockResolvedValue(note("recording", { seconds: 0 })),
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("Nie usłyszano mowy.");
    press("Nagraj ponownie");
    expect(await screen.findByText("Nagrywam 0 / 60 s")).toBeInTheDocument();
    expect(transport.startVoiceNote).toHaveBeenCalledTimes(1);
  });
});

describe("smart chips", () => {
  const setup = (methods: Partial<AetherTransport> = {}, question: string | null = "Co to jest AI?") => {
    const onAsk = vi.fn();
    const onSpeak = vi.fn();
    const transport = asTransport({
      runPluginTool: vi.fn().mockResolvedValue({ result: { summary: "Zapisano notatkę." } }),
      compareWithLocal: vi.fn().mockResolvedValue({ model: "llama3.2", answer: "Lokalnie", seconds: 2.5 }),
      ...methods,
    });
    render(<SmartChips reply="Odpowiedź" question={question} transport={transport} busy={false} onAsk={onAsk} onSpeak={onSpeak} />);
    return { transport, onAsk, onSpeak };
  };

  it("asks, reads and saves only after a click", async () => {
    const { transport, onAsk, onSpeak } = setup();
    expect(onAsk).not.toHaveBeenCalled();
    press("Skróć");
    expect(onAsk).toHaveBeenCalledWith(expect.stringMatching(/^Skróć/));
    press("Przykład kodu");
    expect(onAsk).toHaveBeenLastCalledWith(expect.stringMatching(/kodu/));
    press("Czytaj");
    expect(onSpeak).toHaveBeenCalledWith("Odpowiedź");
    press("Zapisz do notatek");
    expect(await screen.findByText("Zapisano notatkę.")).toBeInTheDocument();
    expect(transport.runPluginTool).toHaveBeenCalledWith("notes-quickpad", "save", { content: "Odpowiedź", tags: "ai" });
    expect(screen.queryByRole("button", { name: "Porównaj z lokalnym" })).not.toBeInTheDocument();
  });

  it("compares with Ollama side by side when a model is installed", async () => {
    const { transport } = setup({ getLocalModels: vi.fn().mockResolvedValue(["llama3.2"]) });
    fireEvent.click(await screen.findByRole("button", { name: "Porównaj z lokalnym" }));
    expect(await screen.findByRole("region", { name: "llama3.2 · lokalnie · 2,5 s" })).toHaveTextContent("Lokalnie");
    expect(screen.getByRole("region", { name: "Gemini" })).toHaveTextContent("Odpowiedź");
    expect(transport.compareWithLocal).toHaveBeenCalledWith("Co to jest AI?");
  });

  it("has no comparison without Ollama", async () => {
    const getLocalModels = vi.fn().mockRejectedValue(new Error("brak"));
    setup({ getLocalModels });
    await waitFor(() => expect(getLocalModels).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: "Porównaj z lokalnym" })).not.toBeInTheDocument();
  });
});

describe("status widget", () => {
  const data: OrbWidgetData = {
    cpu_percent: 12.4, ram_percent: 48, media: { available: true, title: "Utwór", artist: "Zespół", playing: true }, dnd: DND_OFF,
  };
  it("shows a pill only while something plays, and opens the details from it", async () => {
    const onOpen = vi.fn();
    const controlMedia = vi.fn().mockResolvedValue({ ok: true });
    const silent = { ...data, media: { ...data.media, playing: false } };
    const getOrbWidget = vi.fn().mockResolvedValue(silent);
    const quiet = render(<NowPlayingPill transport={asTransport({ getOrbWidget, controlMedia })} onOpen={onOpen} />);
    await waitFor(() => expect(getOrbWidget).toHaveBeenCalled());
    expect(quiet.container).toBeEmptyDOMElement();
    quiet.unmount();

    getOrbWidget.mockResolvedValue(data);
    render(<NowPlayingPill transport={asTransport({ getOrbWidget, controlMedia })} onOpen={onOpen} />);
    expect(await screen.findByTestId("now-playing-pill")).toHaveTextContent("Utwór — Zespół");
    press("Wstrzymaj odtwarzanie");
    await waitFor(() => expect(controlMedia).toHaveBeenCalledWith("play_pause"));
    expect(onOpen).not.toHaveBeenCalled();
    press("Utwór — Zespół");
    expect(onOpen).toHaveBeenCalledTimes(1);
  });

  it("lets the Orb know that something plays, from the same answer, until the pill is gone", async () => {
    const onPlaying = vi.fn();
    const getOrbWidget = vi.fn().mockResolvedValue(data);
    const { unmount } = render(<NowPlayingPill transport={asTransport({ getOrbWidget })} onPlaying={onPlaying} />);
    await screen.findByTestId("now-playing-pill");
    expect(onPlaying).toHaveBeenLastCalledWith(true);
    expect(getOrbWidget).toHaveBeenCalledTimes(1);
    unmount();
    expect(onPlaying).toHaveBeenLastCalledWith(false);
  });

  it("shows the track, controls it and toggles Do Not Disturb", async () => {
    const onDnd = vi.fn();
    const controlMedia = vi.fn().mockResolvedValue({ ok: true });
    const setDnd = vi.fn().mockResolvedValue(DND_ON);
    render(
      <OrbWidgetPanel
        transport={asTransport({ getOrbWidget: vi.fn().mockResolvedValue(data), controlMedia, setDnd })}
        reminders={[]}
        onDnd={onDnd}
      />
    );
    await waitFor(() => expect(screen.getByTestId("now-playing")).toHaveTextContent("Utwór — Zespół"));
    press("Następny");
    await waitFor(() => expect(controlMedia).toHaveBeenCalledWith("next"));
    press("Nie przeszkadzać: wył.");
    await waitFor(() => expect(onDnd).toHaveBeenCalledWith(DND_ON));
    expect(setDnd).toHaveBeenCalledWith(true);
  });
});

describe("SVG statistics", () => {
  const days = [
    { day: "2026-12-28", value: 10 },
    { day: "2026-12-29", value: 0 },
  ];

  it("draws a bar only for days with a value and repeats the data in a table", () => {
    render(<DayBars title="Tokeny" unit="tokenów" days={days} />);
    expect(screen.getAllByTestId("chart-bar")).toHaveLength(1);
    expect(screen.getByRole("status")).toHaveTextContent("razem 10 tokenów");
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(2);
    fireEvent.pointerEnter(screen.getByTestId("chart-bar").parentElement!);
    expect(screen.getByRole("status")).toHaveTextContent("28.12: 10 tokenów");
  });

  it("does not divide by zero and lists the most used tools", async () => {
    const empty = { day: "2026-12-29", requests: 0, tokens: 0, focus_minutes: 0 };
    render(<UsageCard transport={asTransport({
      getUsageStats: vi.fn().mockResolvedValue({ days: [empty], top: [{ name: "plugin.git-pulse", title: "Git Pulse", uses: 7 }] }),
    })} />);
    expect(await screen.findByText("Git Pulse")).toBeInTheDocument();
    expect(screen.queryByTestId("chart-bar")).not.toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain("NaN");
  });
});

describe("settings cards", () => {
  it("adds and removes folders for /ask-docs and shows a refusal", async () => {
    const status = (paths: string[], rest: Partial<KnowledgeStatus> = {}): KnowledgeStatus => ({
      folders: paths.map((path) => ({ path, files: 4, available: true })),
      files: paths.length * 4, chunks: 9, scanned_at: 1, notes: true, indexing: false, done: 0, total: 0, error: null, ...rest,
    });
    const setKnowledgeFolders = vi
      .fn()
      .mockRejectedValueOnce(new ApiClientError("Ten folder jest zablokowany.", 422))
      .mockImplementation(async (paths: string[]) => status(paths));
    render(<KnowledgeCard transport={asTransport({ getKnowledge: vi.fn().mockResolvedValue(status(["C:\\Szkoła"])), setKnowledgeFolders })} />);
    await screen.findByText("C:\\Szkoła");
    const input = screen.getByLabelText("Ścieżka folderu");
    fireEvent.change(input, { target: { value: "C:\\Windows" } });
    press("Dodaj folder");
    expect(await screen.findByRole("alert")).toHaveTextContent("Ten folder jest zablokowany.");
    expect(input).toHaveValue("C:\\Windows");
    fireEvent.change(input, { target: { value: "C:\\Projekty" } });
    press("Dodaj folder");
    fireEvent.click(await screen.findByRole("button", { name: "Usuń folder: C:\\Szkoła" }));
    await waitFor(() => expect(setKnowledgeFolders).toHaveBeenLastCalledWith(["C:\\Projekty"]));
    expect(setKnowledgeFolders).toHaveBeenNthCalledWith(2, ["C:\\Szkoła", "C:\\Projekty"]);
  });

  it("saves window rules only after the button", async () => {
    const saveContextRules = vi.fn().mockImplementation(async (rules: ContextRule[]) => rules);
    render(<ContextRulesCard transport={asTransport({ getContextRules: vi.fn().mockResolvedValue([]), saveContextRules })} />);
    const preset = await screen.findByRole("button", { name: /Gra lub film/ });
    await waitFor(() => expect(preset).toBeEnabled());
    fireEvent.click(preset);
    press(/VS Code/);
    expect(screen.getAllByTestId("context-rule")).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("Reguła 2: styl odpowiedzi"), { target: { value: "detailed" } });
    expect(saveContextRules).not.toHaveBeenCalled();
    press("Zapisz reguły");
    expect(await screen.findByRole("button", { name: "Zapisano" })).toBeInTheDocument();
    expect(saveContextRules).toHaveBeenCalledWith([
      { process: "", title: "", fullscreen: true, dnd: true, response_style: null },
      { process: "Code.exe", title: "", fullscreen: false, dnd: false, response_style: "detailed" },
    ]);
  });

  it("previews a backup before importing it", async () => {
    const onImported = vi.fn();
    const transport = asTransport({
      exportBackup: vi.fn().mockResolvedValue({ path: "C:\\AETHER\\kopia.json", counts: { notes: 2, habits: 0 } }),
      previewBackup: vi.fn().mockResolvedValue({ notes: 2, habits: 1 }),
      importBackup: vi.fn().mockResolvedValue({ added: { notes: 1 }, skipped: 2 }),
    });
    // jsdom has no File.text().
    const file = Object.assign(new File(['{"a":1}'], "kopia.json"), { text: async () => '{"a":1}' });
    render(<BackupCard transport={transport} onImported={onImported} />);
    press("Eksportuj");
    expect(await screen.findByRole("status")).toHaveTextContent("Zapisano C:\\AETHER\\kopia.json (notatki: 2).");
    fireEvent.change(screen.getByLabelText("Plik kopii"), { target: { files: [file] } });
    expect(await screen.findByTestId("backup-preview")).toHaveTextContent("notatki: 2, nawyki: 1");
    expect(transport.importBackup).not.toHaveBeenCalled();
    press("Importuj");
    expect(await screen.findByText("Dodano: notatki: 1. Pominięto: 2.")).toBeInTheDocument();
    expect(transport.importBackup).toHaveBeenCalledWith('{"a":1}');
    expect(onImported).toHaveBeenCalled();
  });

  it("changes the theme, the accent, the widget and the clipboard log privacy in the backend", () => {
    const onUpdate = vi.fn();
    render(
      <GeneralTab
        settings={{ accent: "violet", orb_widget_enabled: false, clipboard_private_log: false } as DesktopSettings}
        busy={false}
        onUpdate={onUpdate}
      />
    );
    expect(screen.getByRole("radio", { name: "Deep Violet" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Obsidian Glass" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "Obsidian Matte" }));
    expect(onUpdate).toHaveBeenLastCalledWith({ theme: "obsidian-matte" });
    fireEvent.click(screen.getByRole("radio", { name: "Emerald" }));
    expect(onUpdate).toHaveBeenLastCalledWith({ accent: "emerald" });
    fireEvent.click(screen.getByTestId("clipboard-private-log-toggle"));
    expect(onUpdate).toHaveBeenLastCalledWith({ clipboard_private_log: true });
    fireEvent.click(screen.getByTestId("orb-widget-toggle"));
    expect(onUpdate).toHaveBeenLastCalledWith({ orb_widget_enabled: true });
    expect(screen.getByTestId("orb-eyes-toggle")).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByTestId("orb-eyes-toggle"));
    expect(onUpdate).toHaveBeenLastCalledWith({ orb_eyes_enabled: false });
    expect(screen.getByRole("radio", { name: "Prawa (domyślna)" })).toBeChecked();
    fireEvent.click(screen.getByRole("radio", { name: "Lewa" }));
    expect(onUpdate).toHaveBeenLastCalledWith({ orb_panel_side: "left" });
  });

  it("finds the three older plugins under their categories", () => {
    const older = (id: string, name: string, category: string) =>
      ({
        id, name, category, version: "1.0.0", description: "", author: "AETHER", capabilities: [], tools: [],
        permissions: { filesystem: { read: [], write: [] }, network: false, admin: false },
        risk_level: "R0", status: "discovered", accepted: false, enabled: false, sha256: "a".repeat(64),
      }) as unknown as PluginRecord;
    const plugins = [
      older("pomodoro-timer", "Pomodoro", "productivity"),
      older("workspace-notes", "Notatki projektu", "productivity"),
      older("text-utils", "Narzędzia tekstu", "dev"),
    ];
    const none = vi.fn();
    render(
      <PluginSettingsCard
        pluginsData={{ plugins, isolation_notice: "" }}
        busy={false}
        onRefresh={none} onValidate={none} onTest={none} onAccept={none} onEnable={none}
        onDisable={none} onRevoke={none} onPrepare={none} onAcceptAndEnable={none}
      />
    );
    const names = () => screen.queryAllByRole("heading", { level: 3 }).map((item) => item.textContent);
    press("Produktywność");
    expect(names()).toEqual(["Pomodoro", "Notatki projektu"]);
    press("Deweloperskie");
    expect(names()).toEqual(["Narzędzia tekstu"]);
  });
});

describe("dropped code and pictures", () => {
  const extracted = (rest: Partial<ExtractedDocument>): ExtractedDocument => ({
    document_id: "d1", filename: "x", char_count: 10, truncated: false, secrets_masked: false, preview: "print(1)", ...rest,
  });
  const setup = (rest: Partial<DocumentPanelProps>) => {
    const onAsk = vi.fn();
    render(
      <DocumentPanel filename="x" document={null} busy={null} answer={null} errorMessage={null} geminiReady onAsk={onAsk} onDismiss={vi.fn()} {...rest} />
    );
    return { onAsk };
  };

  it("offers code actions, locked until consent", () => {
    const { onAsk } = setup({ document: extracted({ kind: "code", secrets_masked: true }) });
    for (const name of ["Wyjaśnij", "Znajdź błędy", "Przerób / uprość", "Streść"]) {
      expect(screen.getByRole("button", { name })).toBeDisabled();
    }
    expect(screen.getByText(/zamaskowano sekrety/)).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("document-consent"));
    press("Znajdź błędy");
    expect(onAsk).toHaveBeenCalledWith("find_bugs");
  });

  it("reads a picture locally without consent, but describes it only after consent", async () => {
    const onReadImage = vi.fn().mockResolvedValue("Paragon 12,50 zł");
    const { onAsk } = setup({ document: extracted({ kind: "image", width: 640, height: 480 }), onReadImage });
    expect(screen.getByText(/Obraz 640 × 480 px · tylko w pamięci/)).toBeInTheDocument();
    press("Odczytaj tekst lokalnie");
    expect(await screen.findByTestId("document-ocr-text")).toHaveTextContent("Paragon 12,50 zł");
    expect(screen.getByRole("button", { name: "Opisz obraz" })).toBeDisabled();
    expect(onAsk).not.toHaveBeenCalled();
  });
});

describe("Deep Search in Ctrl+K", () => {
  const setup = (methods: Partial<AetherTransport>, plugins: unknown[] = []) => {
    const onClose = vi.fn();
    const onSubmitCommand = vi.fn();
    const transport = asTransport({
      listPlugins: vi.fn().mockResolvedValue({ plugins, isolation_notice: "" }),
      listMemories: vi.fn().mockResolvedValue({ entries: [] }),
      runPluginTool: vi.fn().mockResolvedValue({ result: { notes: [], cards: [], decks: [] } }),
      ...methods,
    });
    const none = vi.fn();
    render(
      <CommandPalette
        transport={transport} busy={false} onClose={onClose} onNavigate={none} onOpenSettings={none} onOpenHistory={none}
        onNewConversation={none} onOpenConversation={none} onSearchMemory={none} onTask={none} onSubmitCommand={onSubmitCommand}
      />
    );
    return { transport, onClose, onSubmitCommand };
  };
  const find = (value: string) => fireEvent.change(screen.getByTestId("palette-input"), { target: { value } });

  it("groups results, copies a source line and puts old clipboard text back", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const copyFromClipboardHistory = vi.fn().mockResolvedValue({ copied: true });
    const { transport } = setup({
      copyFromClipboardHistory,
      searchEverything: vi.fn().mockResolvedValue([
        { kind: "document", id: "a:3", title: "plan.md:3", detail: "fraktale", path: "C:\\Szkoła\\plan.md", line: 3 },
        { kind: "clipboard", id: "c9", title: "fraktal ze schowka", detail: "12:00" },
      ]),
    });
    find("fraktal");
    fireEvent.click(await screen.findByRole("option", { name: /plan\.md:3/ }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("C:\\Szkoła\\plan.md:3"));
    fireEvent.click(screen.getByRole("option", { name: /fraktal ze schowka/ }));
    await waitFor(() => expect(copyFromClipboardHistory).toHaveBeenCalledWith("c9"));
    expect(screen.getByText("Moje pliki")).toBeInTheDocument();
    expect(transport.searchEverything).toHaveBeenCalledTimes(1);
  });

  it("opens a found note in its plugin", async () => {
    setup(
      { searchEverything: vi.fn().mockResolvedValue([{ kind: "note", id: "1", title: "Fraktale", detail: "" }]) },
      [{ id: "notes-quickpad", name: "Notatki", description: "", tools: [], permissions: {}, enabled: true }]
    );
    find("frakt");
    fireEvent.click(await screen.findByRole("option", { name: /Fraktale/ }));
    expect(await screen.findByTestId("plugin-panel-notes-quickpad")).toBeInTheDocument();
  });

  it("offers /ocr and /voice-note by ordinary words", async () => {
    const { onSubmitCommand } = setup({ copyRegionText: vi.fn(), startVoiceNote: vi.fn() });
    find("tekst z ekranu");
    fireEvent.click(await screen.findByRole("option", { name: /Kopiuj tekst z ekranu/ }));
    await waitFor(() => expect(onSubmitCommand).toHaveBeenCalledWith("/ocr"));
    find("nagraj");
    fireEvent.click(await screen.findByRole("option", { name: /Notatka głosowa/ }));
    await waitFor(() => expect(onSubmitCommand).toHaveBeenLastCalledWith("/voice-note"));
  });
});
