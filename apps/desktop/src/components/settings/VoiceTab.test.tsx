import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../../services/apiClient";
import type { SupertonicState, TTSOverview, VoiceStatusResponse } from "../../types/system";
import { TtsEnginesCard } from "./TtsEnginesCard";
import { VoiceTab } from "./VoiceTab";

afterEach(cleanup);

function status(chosen: string, engine: string, played: string): VoiceStatusResponse {
  return {
    settings: { voice_enabled: true, default_voice_id: chosen, speech_rate: 1, volume: 1, push_to_talk_shortcut: "" },
    voices: ["supertonic:M1", "supertonic:M5", "gemini:Charon"].map((id) => ({ id, name: id, online: id.startsWith("gemini") })),
    tts_engine: { name: "", available: true, reason: null },
    stt_engine: { name: "", available: true, reason: null },
    last_engine: engine,
    last_voice_id: played,
  } as unknown as VoiceStatusResponse;
}

const tab = (voiceStatus: VoiceStatusResponse, onUpdate = vi.fn()) => (
  <VoiceTab voiceStatus={voiceStatus} updating={false} speaking={false} feedback={null} onUpdate={onUpdate} onTestSpeak={vi.fn()} />
);

describe("voice tab", () => {
  it("names the engine that was really heard and marks a substitute", () => {
    const { rerender } = render(tab(status("supertonic:M1", "supertonic", "supertonic:M1")));
    expect(screen.getByTestId("voice-heard-engine")).toHaveTextContent(/^Czyta: Supertonic 3 · M1$/);
    rerender(tab(status("gemini:Charon", "supertonic", "supertonic:M1")));
    expect(screen.getByTestId("voice-heard-engine")).toHaveTextContent(/^Czyta zastępczo: Supertonic 3 · M1$/);
    expect(screen.getByTestId("voice-default-select")).toHaveValue("gemini:Charon");
  });

  it("switches the voice and its character", () => {
    const onUpdate = vi.fn();
    render(tab(status("supertonic:M1", "supertonic", "supertonic:M1"), onUpdate));
    expect(screen.getByTestId("voice-effect-aether_ai")).toBeChecked();
    fireEvent.click(screen.getByTestId("voice-effect-natural"));
    fireEvent.change(screen.getByTestId("voice-default-select"), { target: { value: "supertonic:M5" } });
    expect(onUpdate.mock.calls).toEqual([[{ voice_effect: "natural" }], [{ default_voice_id: "supertonic:M5" }]]);
  });
});

describe("Supertonic download", () => {
  const overview = (supertonic: Partial<SupertonicState>): TTSOverview => ({
    engines: [],
    gemini: { key_configured: false, model: null, models: [] },
    elevenlabs: { key_configured: false, voice_id: null, voice_count: 0 },
    piper: { installed: false, voices: [] },
    supertonic: { installed: true, ready: false, size_mb: 400, downloading: false, percent: null, error: null, ...supertonic },
    message: null,
  });
  const show = (first: Partial<SupertonicState>, download = vi.fn()) =>
    render(
      <TtsEnginesCard
        transport={{ getTTS: vi.fn().mockResolvedValue(overview(first)), downloadSupertonic: download } as unknown as AetherTransport}
        onVoicesChanged={vi.fn()}
      />
    );

  it("downloads only after a click and shows the progress", async () => {
    const download = vi.fn().mockResolvedValue(overview({ downloading: true, percent: 40 }));
    show({}, download);
    const button = await screen.findByRole("button", { name: "Pobierz darmowy głos Supertonic 3 (~400 MB)" });
    expect(download).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(await screen.findByRole("progressbar")).toHaveAttribute("aria-valuenow", "40");
    expect(screen.getByTestId("supertonic-download")).toBeDisabled();
  });

  it("disappears when the model is ready", async () => {
    show({ ready: true });
    await act(async () => undefined);
    expect(screen.getByTestId("tts-engines-card")).toBeInTheDocument();
    expect(screen.queryByTestId("supertonic-download-card")).not.toBeInTheDocument();
  });
});
