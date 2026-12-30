import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiClientError, type AetherTransport } from "../services/apiClient";
import type { Scene, TaskRecord, TTSOverview, VoiceStatusResponse, XttsStatus } from "../types/system";
import { ConversationHistory } from "./ConversationHistory";
import { UndoPill } from "./UndoPill";
import { FloatingGlassOrb } from "./FloatingGlassOrb";
import { noticePills, remainingLabel, RemindersPanel } from "./RemindersPanel";
import { AutomationTab } from "./settings/AutomationTab";
import { ComputerControlCard } from "./settings/ComputerControlCard";
import { PermissionsTab } from "./settings/PermissionsTab";
import { StandbyCard } from "./settings/StandbyCard";
import { TtsEnginesCard } from "./settings/TtsEnginesCard";
import { XttsCard } from "./settings/XttsCard";
import { PillList } from "./MicroPill";
import { TaskTile } from "./TaskTile";

const asTransport = (methods: Partial<AetherTransport>) => methods as AetherTransport;

const voice = (standby: Partial<NonNullable<VoiceStatusResponse["standby"]>> = {}) =>
  ({
    settings: { voice_enabled: true, standby_autostart: false },
    standby: {
      enabled: false,
      listening: false,
      testing: false,
      available: true,
      reason: null,
      last_phrase: null,
      last_matched: null,
      last_heard_at: null,
      ...standby,
    },
  }) as unknown as VoiceStatusResponse;

describe("StandbyCard", () => {
  const setup = (methods: Partial<AetherTransport>, status = voice()) => {
    const onUpdate = vi.fn();
    const onVoiceStatus = vi.fn();
    render(
      <StandbyCard
        transport={asTransport(methods)}
        voiceStatus={status}
        locked={false}
        onUpdate={onUpdate}
        onVoiceStatus={onVoiceStatus}
      />
    );
    return { onUpdate, onVoiceStatus };
  };

  it("switches the session mode in the backend and keeps autostart as a separate setting", async () => {
    const next = voice({ enabled: true, listening: true });
    const setStandby = vi.fn().mockResolvedValue(next);
    const { onUpdate, onVoiceStatus } = setup({ setStandby });
    expect(screen.getByTestId("standby-autostart-toggle")).not.toBeChecked();
    fireEvent.click(screen.getByTestId("standby-toggle"));
    await waitFor(() => expect(onVoiceStatus).toHaveBeenCalledWith(next));
    expect(setStandby).toHaveBeenCalledWith(true);
    expect(onUpdate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("standby-autostart-toggle"));
    expect(onUpdate).toHaveBeenCalledWith({ standby_autostart: true });
  });

  it("shows what the wake test heard, and errors from the microphone", async () => {
    const testStandby = vi
      .fn()
      .mockResolvedValueOnce({ heard: "Ej, eter", matched: true, message: "Wybudzanie zadziała." })
      .mockRejectedValueOnce(new ApiClientError("Mikrofon jest zajęty.", 400));
    setup({ setStandby: vi.fn(), testStandby, getVoiceStatus: vi.fn().mockResolvedValue(voice()) });
    fireEvent.click(screen.getByTestId("standby-test-btn"));
    expect(await screen.findByTestId("standby-last-phrase")).toHaveTextContent("„Ej, eter” — wybudza");
    await waitFor(() => expect(screen.getByTestId("standby-test-btn")).toBeEnabled());
    fireEvent.click(screen.getByTestId("standby-test-btn"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Mikrofon jest zajęty.");
  });

  it("cannot be turned on without local speech recognition", () => {
    setup({ setStandby: vi.fn() }, voice({ available: false, reason: "Brak modelu." }));
    expect(screen.getByTestId("standby-toggle")).toBeDisabled();
    expect(screen.getByText("Brak modelu.")).toBeInTheDocument();
  });
});

describe("TtsEnginesCard", () => {
  const overview = (changes: Partial<TTSOverview> = {}): TTSOverview => ({
    engines: [
      { id: "sapi5", name: "Windows SAPI5", privacy: "offline", ready: true, detail: "Gotowy." },
      { id: "gemini", name: "Gemini TTS", privacy: "cloud", ready: false, detail: "Wybierz model." },
    ],
    gemini: { key_configured: true, model: null, models: [] },
    elevenlabs: { key_configured: false, voice_id: null, voice_count: 0 },
    piper: {
      installed: true,
      voices: [
        { id: "gosia", name: "Gosia", installed: false, size_mb: 60, downloading: false, percent: null, error: null },
      ],
    },
    message: null,
    ...changes,
  });

  it("labels privacy, finds Gemini models on request and never downloads Piper by itself", async () => {
    const found = overview({ gemini: { key_configured: true, model: "m-tts", models: ["m-tts", "n-tts"] } });
    const methods = {
      getTTS: vi.fn().mockResolvedValue(overview()),
      findGeminiTTSModels: vi.fn().mockResolvedValue(found),
      updateTTS: vi.fn().mockResolvedValue(found),
      downloadPiperVoice: vi.fn().mockResolvedValue(found),
    };
    const onVoicesChanged = vi.fn();
    render(<TtsEnginesCard transport={asTransport(methods)} onVoicesChanged={onVoicesChanged} />);
    expect(await screen.findByTestId("tts-engine-sapi5")).toHaveTextContent("100% offline");
    expect(screen.getByTestId("tts-engine-gemini")).toHaveTextContent("Wysyła czytany tekst do chmury");
    expect(methods.findGeminiTTSModels).not.toHaveBeenCalled();
    expect(methods.downloadPiperVoice).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Sprawdź dostępne modele TTS" }));
    fireEvent.change(await screen.findByTestId("gemini-tts-model"), { target: { value: "n-tts" } });
    await waitFor(() => expect(methods.updateTTS).toHaveBeenCalledWith({ gemini_tts_model: "n-tts" }));
    await waitFor(() => expect(screen.getByTestId("piper-download-gosia")).toBeEnabled());
    fireEvent.click(screen.getByTestId("piper-download-gosia"));
    await waitFor(() => expect(methods.downloadPiperVoice).toHaveBeenCalledWith("gosia"));
    expect(onVoicesChanged).toHaveBeenCalled();
  });

  it("sends the ElevenLabs key once and clears the field", async () => {
    const updateTTS = vi.fn().mockResolvedValue(
      overview({ elevenlabs: { key_configured: true, voice_id: "v1", voice_count: 0 } })
    );
    render(
      <TtsEnginesCard
        transport={asTransport({ getTTS: vi.fn().mockResolvedValue(overview()), updateTTS })}
        onVoicesChanged={vi.fn()}
      />
    );
    const key = await screen.findByLabelText<HTMLInputElement>("Klucz API ElevenLabs");
    expect(key.type).toBe("password");
    fireEvent.change(key, { target: { value: "test-key" } });
    fireEvent.change(screen.getByLabelText("Voice ID ElevenLabs"), { target: { value: "v1" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz" }));
    await waitFor(() => expect(key.value).toBe(""));
    expect(updateTTS).toHaveBeenCalledWith({ elevenlabs_api_key: "test-key", elevenlabs_voice_id: "v1" });
    expect(key.placeholder).toBe("Klucz zapisany");
    expect(window.localStorage.length).toBe(0);
  });
});

describe("XttsCard", () => {
  const clone = (changes: Partial<XttsStatus> = {}): XttsStatus => ({
    url: "http://127.0.0.1:8770",
    language: "pl",
    voice: "custom_ref.wav",
    voices: ["custom_ref.wav", "druga.wav"],
    online: true,
    device: "cuda",
    model_loaded: true,
    ...changes,
  });

  const setup = async (state: XttsStatus) => {
    const updateXtts = vi.fn(async (changes: Partial<XttsStatus>) => ({ ...state, ...changes }));
    const speakVoice = vi.fn().mockResolvedValue({ status: voice() });
    const getTTS = vi.fn();
    const onVoiceStatus = vi.fn();
    const methods = { getXtts: vi.fn().mockResolvedValue(state), updateXtts, speakVoice, getTTS };
    render(<XttsCard transport={asTransport(methods)} onVoiceStatus={onVoiceStatus} />);
    await waitFor(() => expect(screen.getByLabelText("Adres serwera")).toBeEnabled());
    return { updateXtts, speakVoice, getTTS, onVoiceStatus };
  };

  it("shows the state, saves the sample and speaks with the clone without asking cloud engines", async () => {
    const { updateXtts, speakVoice, getTTS, onVoiceStatus } = await setup(clone());
    expect(screen.getByRole("heading")).toHaveTextContent("Lokalny klon (XTTS-v2 — offline)");
    expect(screen.getByTestId("xtts-badge")).toHaveTextContent("online · cuda · model gotowy");
    fireEvent.change(screen.getByLabelText("Próbka głosu"), { target: { value: "druga.wav" } });
    await waitFor(() => expect(updateXtts).toHaveBeenCalledWith({ voice: "druga.wav" }));
    const button = screen.getByRole("button", { name: "Powiedz testowe zdanie" });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    await waitFor(() => expect(onVoiceStatus).toHaveBeenCalled());
    expect(speakVoice).toHaveBeenCalledWith(
      expect.objectContaining({ voice_id: "xtts_local:clone", wait: false })
    );
    expect(getTTS).not.toHaveBeenCalled();
  });

  it("says that the server is off and shows why an address was refused", async () => {
    const { updateXtts } = await setup(clone({ online: false, device: null, model_loaded: false }));
    expect(screen.getByTestId("xtts-badge")).toHaveTextContent("wyłączony");
    fireEvent.click(screen.getByRole("button", { name: "Powiedz testowe zdanie" }));
    expect(await screen.findByRole("status")).toHaveTextContent("zapasowy głos lokalny");
    updateXtts.mockRejectedValueOnce(new ApiClientError("Adres musi wskazywać ten komputer", 422));
    fireEvent.change(screen.getByLabelText("Adres serwera"), { target: { value: "http://example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz i sprawdź" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ten komputer");
  });
});

describe("computer control settings", () => {
  const settings = { available: true, dry_run: false, files_root: null };

  it("saves Dry Run and explains a refused directory", async () => {
    const updateComputerSettings = vi
      .fn()
      .mockResolvedValueOnce({ ...settings, dry_run: true })
      .mockRejectedValueOnce(new ApiClientError("To katalog systemowy.", 422));
    render(
      <ComputerControlCard
        transport={asTransport({
          getComputerSettings: vi.fn().mockResolvedValue(settings),
          updateComputerSettings,
        })}
      />
    );
    const toggle = screen.getByRole("switch", { name: "Tylko podgląd planu (Dry Run)" });
    await waitFor(() => expect(toggle).toBeEnabled());
    fireEvent.click(toggle);
    await waitFor(() => expect(toggle).toBeChecked());
    fireEvent.change(screen.getByLabelText("Katalog do operacji na plikach"), {
      target: { value: "C:\\Windows" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("To katalog systemowy.");
    expect(updateComputerSettings).toHaveBeenLastCalledWith({ files_root: "C:\\Windows" });
  });

  it("adds mouse and typing to a trusted session only when ticked", async () => {
    const onStart = vi.fn();
    render(
      <PermissionsTab
        transport={asTransport({ getComputerSettings: vi.fn().mockResolvedValue(settings) })}
        permissions={null}
        tools={[]}
        updating={false}
        onToggleR1AutoAllow={vi.fn()}
        onStartTrustedSession={onStart}
        onRevokeTrustedSession={vi.fn()}
      />
    );
    await waitFor(() => expect(screen.getByTestId("computer-dry-run-toggle")).toBeEnabled());
    const start = screen.getByRole("button", { name: "Uruchom sesję zaufaną" });
    fireEvent.click(start);
    expect(onStart.mock.calls[0][1]).not.toContain("computer.mouse");
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(start);
    expect(onStart.mock.calls[1][1]).toEqual(expect.arrayContaining(["computer.mouse", "computer.type_text"]));
  });
});

describe("AutomationTab", () => {
  const scene: Scene = {
    id: "s1",
    name: "Cisza",
    steps: [
      { tool: "computer.media", args: { action: "stop" } },
      { tool: "windows.audio", args: { action: "mute" } },
    ],
  };
  const setup = (methods: Partial<AetherTransport>) => {
    const onTaskStarted = vi.fn();
    render(
      <AutomationTab
        transport={asTransport({ getScenes: vi.fn().mockResolvedValue([scene]), ...methods })}
        reminders={null}
        onRemoveReminder={vi.fn()}
        onTaskStarted={onTaskStarted}
      />
    );
    return onTaskStarted;
  };

  it("describes a scene and runs it as a task", async () => {
    const task = { id: "t" } as TaskRecord;
    const runScene = vi.fn().mockResolvedValue(task);
    const onTaskStarted = setup({ runScene });
    expect(await screen.findByTestId("scene-row")).toHaveTextContent(
      "Multimedia: Zatrzymaj odtwarzanie → Wyciszenie: Wycisz dźwięk"
    );
    fireEvent.click(screen.getByRole("button", { name: "Uruchom: Cisza" }));
    await waitFor(() => expect(onTaskStarted).toHaveBeenCalledWith(task));
    expect(runScene).toHaveBeenCalledWith("s1");
  });

  it("builds a new scene from the list of safe steps", async () => {
    const saveScene = vi.fn().mockResolvedValue([scene]);
    setup({ saveScene });
    fireEvent.click(await screen.findByRole("button", { name: "Nowa scena" }));
    const editor = within(screen.getByTestId("scene-editor"));
    expect(editor.getByRole("button", { name: "Zapisz scenę" })).toBeDisabled();
    fireEvent.change(editor.getByLabelText("Nazwa sceny"), { target: { value: "Skupienie" } });
    for (const kind of ["volume", "timer", "app"]) {
      fireEvent.change(editor.getByLabelText("Dodaj krok"), { target: { value: kind } });
    }
    fireEvent.change(editor.getByLabelText("Krok 1: Ustaw głośność (%)"), { target: { value: "15" } });
    fireEvent.change(editor.getByLabelText("Krok 2: Przypomnij za (min)"), { target: { value: "50" } });
    fireEvent.click(editor.getByRole("button", { name: "Krok 3: przesuń wyżej" }));
    fireEvent.click(editor.getByRole("button", { name: "Zapisz scenę" }));
    await waitFor(() => expect(screen.queryByTestId("scene-editor")).not.toBeInTheDocument());
    expect(saveScene).toHaveBeenCalledWith({
      name: "Skupienie",
      steps: [
        { tool: "windows.audio", args: { action: "set", volume: 15 } },
        { tool: "windows.launch_app", args: { app_id: "code" } },
        { tool: "reminders.manage", args: { action: "create", text: "Czas na przerwę", in_seconds: 3000 } },
      ],
    });
  });

  it("keeps the editor open when the backend refuses the scene", async () => {
    setup({ saveScene: vi.fn().mockRejectedValue(new ApiClientError("Krok 1: niedozwolony.", 422)) });
    fireEvent.click(await screen.findByRole("button", { name: "Edytuj: Cisza" }));
    fireEvent.click(screen.getByRole("button", { name: "Zapisz scenę" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Krok 1: niedozwolony.");
    expect(screen.getByTestId("scene-editor")).toBeInTheDocument();
  });
});

describe("reminders", () => {
  const item = { id: "r", kind: "timer" as const, text: "Czas minął", created_at: 0, status: "active", late: false };

  it.each([
    [59.2, "01:00"],
    [-3, "00:00"],
    [3725, "1:02:05"],
  ])("formats %s seconds as %s", (seconds, label) => {
    expect(remainingLabel(seconds)).toBe(label);
  });

  it("counts down and lets the user cancel or confirm", () => {
    const onRemove = vi.fn();
    const due_at = Date.now() / 1000 + 90;
    const { rerender } = render(
      <RemindersPanel reminders={{ now: 0, active: [{ ...item, due_at }], due: [] }} onRemove={onRemove} />
    );
    expect(screen.getByText(/^01:(30|29)$/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Anuluj: Timer" }));
    rerender(<PillList items={noticePills([{ ...item, due_at: 0, late: true }], [], onRemove, vi.fn(), vi.fn())} />);
    expect(screen.getByTestId("micro-pill-list")).toHaveTextContent("Koniec czasu: Czas minął (termin minął o");
    fireEvent.click(screen.getByRole("button", { name: "Potwierdź: Czas minął" }));
    expect(onRemove).toHaveBeenCalledTimes(2);
  });
});

describe("ConversationHistory", () => {
  it("searches, exports, pins and deletes at once with a few seconds to undo", async () => {
    const list = {
      current_id: "c1",
      conversations: [{ id: "c1", title: "Fizyka", created_at: "", updated_at: "2026-12-29T10:00:00Z", message_count: 4 }],
    };
    const methods = {
      listConversations: vi.fn().mockResolvedValue(list),
      exportConversation: vi.fn().mockResolvedValue({ path: "D:/rozmowy/fizyka.md", filename: "fizyka.md" }),
      deleteConversation: vi.fn().mockResolvedValue({ deleted: true }),
      restoreConversation: vi.fn().mockResolvedValue({ restored: true }),
      openConversation: vi.fn().mockResolvedValue({ messages: [] }),
      pinConversation: vi.fn().mockResolvedValue({ pinned: true }),
    };
    const onCurrentDeleted = vi.fn();
    const onCurrentRestored = vi.fn();
    render(
      <>
        <ConversationHistory
          transport={asTransport(methods)}
          busy={false}
          onOpened={vi.fn()}
          onCurrentDeleted={onCurrentDeleted}
          onCurrentRestored={onCurrentRestored}
        />
        <UndoPill />
      </>
    );
    fireEvent.click(await screen.findByRole("button", { name: "Eksportuj jako .md: Fizyka" }));
    expect(await screen.findByText("Zapisano: D:/rozmowy/fizyka.md")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "newton" } });
    await waitFor(() => expect(methods.listConversations).toHaveBeenLastCalledWith("newton"));
    fireEvent.click(screen.getByRole("button", { name: "Przypnij: Fizyka" }));
    expect(methods.pinConversation).toHaveBeenCalledWith("c1", true);
    fireEvent.click(screen.getByRole("button", { name: "Usuń: Fizyka" }));
    await waitFor(() => expect(onCurrentDeleted).toHaveBeenCalled());
    expect(methods.deleteConversation).toHaveBeenCalledWith("c1");
    expect(screen.getByTestId("undo-pill")).toHaveTextContent("Usunięto rozmowę: Fizyka");
    fireEvent.click(screen.getByRole("button", { name: "Cofnij" }));
    await waitFor(() => expect(onCurrentRestored).toHaveBeenCalled());
    expect(methods.restoreConversation).toHaveBeenCalledWith("c1");
    await waitFor(() => expect(screen.queryByTestId("undo-pill")).not.toBeInTheDocument());
  });
});

describe("Orb and TaskTile", () => {
  const orbProps = {
    state: "idle" as const,
    label: "Gotowy",
    currentTask: null,
    onSubmitCommand: vi.fn(),
    onExpandFullPanel: vi.fn(),
    onTriggerKillSwitch: vi.fn(),
  };

  it("toggles standby and opens timers from the Orb menu", () => {
    const onToggleStandby = vi.fn();
    render(
      <FloatingGlassOrb
        {...orbProps}
        standby
        onToggleStandby={onToggleStandby}
        timersPanel={<p>Lista timerów</p>}
        timerCount={2}
      />
    );
    fireEvent.contextMenu(screen.getByTestId("floating-glass-orb"));
    fireEvent.click(screen.getByRole("menuitem", { name: /Timery i przypomnienia 2/ }));
    expect(screen.getByText("Lista timerów")).toBeInTheDocument();
    fireEvent.contextMenu(screen.getByTestId("floating-glass-orb"));
    const standby = screen.getByRole("menuitemcheckbox", { name: /Tryb uśpienia/ });
    expect(standby).toBeChecked();
    fireEvent.click(standby);
    expect(onToggleStandby).toHaveBeenCalledTimes(1);
  });

  it("shows one micro-pill when a reminder fires, without opening a panel", () => {
    const { rerender } = render(<FloatingGlassOrb {...orbProps} />);
    expect(screen.queryByTestId("floating-orb-popover")).not.toBeInTheDocument();
    rerender(<FloatingGlassOrb {...orbProps} notices={[{ id: "r1", tone: "info", text: "Koniec czasu" }]} />);
    expect(screen.getByTestId("micro-pill")).toHaveTextContent("Koniec czasu");
    expect(screen.queryByTestId("floating-orb-popover")).not.toBeInTheDocument();
  });

  it("lists what a Dry Run would have done", () => {
    const task = {
      id: "t",
      title: "Plan",
      command: "x",
      status: "completed",
      steps: [],
      current_step: null,
      progress: { completed_steps: 2, total_steps: 2 },
      result: { summary: "Podgląd planu.", dry_run: true, step_summaries: ["Otwórz Notatnik", "Wpisz tekst"] },
    } as unknown as TaskRecord;
    const noop = vi.fn();
    render(
      <TaskTile
        task={task}
        pausing={false}
        resuming={false}
        cancelling={false}
        decidingApproval={false}
        onPause={noop}
        onResume={noop}
        onCancel={noop}
        onApprove={noop}
        onDeny={noop}
      />
    );
    expect(within(screen.getByTestId("task-dry-run")).getAllByRole("listitem")).toHaveLength(2);
  });
});
