import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppHeader } from "./components/AppHeader";
import { SpeechRecognitionCard } from "./components/settings/SpeechRecognitionCard";
import { VoiceSessionBar } from "./components/VoiceSessionBar";
import type { AetherTransport } from "./services/apiClient";
import { setLanguage } from "./services/i18n";
import type { SttStatus, VoiceStatusResponse } from "./types/system";

afterEach(async () => {
  cleanup();
  await setLanguage("pl");
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(0);
});

const header = (personaMode?: "protocol" | "concise" | "natural") => (
  <AppHeader
    view="assistant"
    dnd={null}
    eyesEnabled
    personaMode={personaMode}
    onSelectPersonaMode={vi.fn()}
    onNavigate={vi.fn()}
    onOpenPalette={vi.fn()}
    onFloatingOrb={vi.fn()}
  />
);

describe("the mode in the header", () => {
  it("shows the real manner of answers, Protocol by default", async () => {
    const { rerender } = render(header());
    const select = screen.getByTestId("persona-switcher");
    expect(select).toHaveDisplayValue("Protokół");
    await setLanguage("en");
    expect([...select.querySelectorAll("option")].map((item) => item.textContent)).toEqual(["Protocol", "Concise", "Natural"]);
    rerender(header("concise"));
    expect(select).toHaveDisplayValue("Concise");
  });

  it("keeps room for its arrow and never lets the tools slide over it", () => {
    render(header("concise"));
    const select = screen.getByTestId("persona-switcher");
    expect(select).toHaveClass("appearance-none", "pr-7", "whitespace-nowrap");
    expect(select.parentElement).toHaveClass("relative", "shrink-0");
    expect(select.parentElement!.querySelector("svg")).toHaveClass("pointer-events-none", "right-2.5");
    // The first column is never narrower than what it holds.
    expect(select.closest("header")!.className).toContain("grid-cols-[minmax(max-content,1fr)_auto_minmax(max-content,1fr)]");
  });
});

describe("the last utterance", () => {
  const status = { session_active: true, state: "listening", audio_input_available: true, last_transcript: "Open YouTube" };
  const bar = <VoiceSessionBar voiceStatus={status as unknown as VoiceStatusResponse} busy={false} browserSttSupported onInterrupt={vi.fn()} onStopSession={vi.fn()} />;

  it.each([["pl", "Ostatnia wypowiedź: „Open YouTube”"], ["en", 'Last utterance: "Open YouTube"']] as const)(
    "has the quotation marks of the interface (%s)",
    async (language, text) => {
      await setLanguage(language);
      render(bar);
      expect((await screen.findByTestId("voice-last-transcript")).textContent).toContain(text.split(": ")[1]);
      await vi.waitFor(() => expect(screen.getByTestId("voice-last-transcript")).toHaveTextContent(text));
    }
  );
});

describe("speech recognition settings", () => {
  const stt: SttStatus = {
    engine: "faster-whisper", model: "small", compute_type: "int8", beam_size: 5, installed: true, ready: true, size_mb: 486,
    downloading: false, percent: null, error: null, language: "auto", last_language: null, sample_rate: 48000,
  };
  const show = (over: Partial<SttStatus>, props: { onUpdate?: () => void; downloadSpeechModel?: () => Promise<VoiceStatusResponse> } = {}) =>
    render(
      <SpeechRecognitionCard
        transport={{ downloadSpeechModel: props.downloadSpeechModel, getVoiceStatus: vi.fn() } as unknown as AetherTransport}
        voiceStatus={{ settings: {}, stt: { ...stt, ...over } } as unknown as VoiceStatusResponse}
        locked={false}
        onUpdate={props.onUpdate}
        onVoiceStatus={vi.fn()}
      />
    );

  it("names the engine, the model and the sample rate, and saves the language", () => {
    const onUpdate = vi.fn();
    show({}, { onUpdate });
    expect(screen.getByTestId("stt-details")).toHaveTextContent("faster-whisper · small · int8 · beam 5");
    expect(screen.getByTestId("stt-details")).toHaveTextContent("48000 Hz → 16000 Hz");
    const select = screen.getByTestId("stt-language-select");
    expect(select).toHaveValue("app");
    expect([...select.querySelectorAll("option")].map((item) => item.value)).toEqual(["app", "pl", "en", "auto"]);
    fireEvent.change(select, { target: { value: "pl" } });
    expect(onUpdate).toHaveBeenCalledWith({ stt_language: "pl" });
    expect(screen.queryByTestId("stt-download-card")).not.toBeInTheDocument();
  });

  it("offers the missing model and shows how much is downloaded", () => {
    const downloadSpeechModel = vi.fn().mockResolvedValue({} as VoiceStatusResponse);
    show({ ready: false }, { downloadSpeechModel });
    fireEvent.click(screen.getByRole("button", { name: "Pobierz model mowy (~486 MB)" }));
    expect(downloadSpeechModel).toHaveBeenCalled();
    cleanup();
    show({ ready: false, downloading: true, percent: 42 }, { downloadSpeechModel });
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "42");
  });

  it("shows wake and command models and toggles two-stage fast wake STT", () => {
    const onUpdate = vi.fn();
    show({ wake_model: "tiny", wake_beam_size: 1, wake_ready: true, fast_wake_stt: true }, { onUpdate });
    expect(screen.getByTestId("stt-wake-model")).toHaveTextContent("faster-whisper · tiny · int8 · beam 1");
    expect(screen.getByTestId("stt-command-model")).toHaveTextContent("faster-whisper · small · int8 · beam 5");
    const toggle = screen.getByTestId("fast-wake-stt-toggle");
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    expect(onUpdate).toHaveBeenCalledWith({ fast_wake_stt: false });
  });
});
