import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../../services/apiClient";
import type { VoiceStatusResponse } from "../../types/system";
import { MicrophoneCard } from "./MicrophoneCard";
import { StandbyCard } from "./StandbyCard";

type Reading = { level: number; silent: boolean; clipping?: boolean };

const status = (over: Record<string, unknown> = {}) =>
  ({
    settings: { voice_enabled: true, input_device: "", wake_word_sensitivity: 0.55, wake_alias_enabled: true },
    standby: { enabled: false, listening: false, available: true, reason: null, last_phrase: null, last_matched: false },
    audio_input_reason: null,
    ...over,
  }) as unknown as VoiceStatusResponse;
const transport = (methods: object) => methods as AetherTransport;

afterEach(cleanup);

describe("MicrophoneCard", () => {
  it("lists the microphones and saves the chosen one", async () => {
    const onUpdate = vi.fn();
    const api = transport({ getInputDevices: vi.fn().mockResolvedValue({ devices: [{ name: "FIFINE K669" }, { name: "Realtek" }] }) });
    render(<MicrophoneCard transport={api} voiceStatus={status()} locked={false} onUpdate={onUpdate} />);
    expect(await screen.findByRole("option", { name: "FIFINE K669" })).toBeInTheDocument();
    fireEvent.change(screen.getByTestId("mic-device-select"), { target: { value: "FIFINE K669" } });
    expect(onUpdate).toHaveBeenCalledWith({ input_device: "FIFINE K669" });
  });

  it("opens the microphone only for the preview and says when it gives no signal", async () => {
    let send: (reading: Reading) => void = () => undefined;
    let signal: AbortSignal | undefined;
    const streamInputLevel = vi.fn((onReading: (reading: Reading) => void, abort: AbortSignal) => {
      send = onReading;
      signal = abort;
      return new Promise<void>(() => undefined);
    });
    const api = transport({ getInputDevices: vi.fn().mockResolvedValue({ devices: [{ name: "Realtek" }] }), streamInputLevel });
    render(<MicrophoneCard transport={api} voiceStatus={status()} locked={false} />);
    expect(streamInputLevel).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("mic-meter-btn"));
    act(() => send({ level: 0.5, silent: false }));
    expect(screen.getByTestId("mic-level-bar").style.transform).toBe("scaleX(0.5)");
    expect(screen.queryByTestId("mic-problem")).not.toBeInTheDocument();
    act(() => send({ level: 0, silent: true }));
    expect(screen.getByTestId("mic-problem")).toHaveTextContent("nie daje sygnału");
    expect(screen.queryByTestId("mic-clipping")).not.toBeInTheDocument();
    act(() => send({ level: 1, silent: false, clipping: true }));
    act(() => send({ level: 0.4, silent: false, clipping: false }));
    expect(screen.getByTestId("mic-clipping")).toHaveTextContent("przesterowany");
    fireEvent.click(screen.getByTestId("mic-meter-btn"));
    expect(signal?.aborted).toBe(true);
  });

  it("explains a missing microphone", async () => {
    const api = transport({ getInputDevices: vi.fn().mockResolvedValue({ devices: [] }) });
    render(<MicrophoneCard transport={api} voiceStatus={status()} locked={false} />);
    expect(await screen.findByTestId("mic-problem")).toHaveTextContent("Windows nie widzi żadnego mikrofonu");
  });
});

describe("StandbyCard", () => {
  it("shows what the wake test heard and lets the sensitivity be changed", async () => {
    const testStandby = vi.fn().mockResolvedValue({ heard: "hej eter", matched: true, message: "Działa: rozpoznano wybudzenie.", transcript: "Hej AETHER, otwórz notatnik.", language: "pl" });
    const onUpdate = vi.fn();
    const api = transport({ setStandby: vi.fn(), testStandby, getVoiceStatus: vi.fn().mockResolvedValue(status()) });
    render(<StandbyCard transport={api} voiceStatus={status()} locked={false} onUpdate={onUpdate} onVoiceStatus={vi.fn()} />);
    fireEvent.click(screen.getByTestId("standby-test-btn"));
    expect(await screen.findByTestId("standby-test-result")).toHaveTextContent("Działa");
    expect(screen.getByTestId("standby-last-phrase")).toHaveTextContent("hej eter");
    expect(screen.getByTestId("standby-test-transcript")).toHaveTextContent("Rozpoznany tekst (polski): „Hej AETHER, otwórz notatnik.”");
    fireEvent.change(screen.getByTestId("voice-wake-sensitivity-slider"), { target: { value: "70" } });
    await waitFor(() => expect(onUpdate).toHaveBeenCalledWith({ wake_word_sensitivity: 0.7 }));
  });

  it("cannot be tested without a microphone and says why", () => {
    const standby = { enabled: false, listening: false, available: false, reason: "Brak mikrofonu.", last_phrase: null, last_matched: false };
    render(
      <StandbyCard
        transport={transport({ setStandby: vi.fn(), testStandby: vi.fn() })}
        voiceStatus={status({ standby })}
        locked={false}
        onVoiceStatus={vi.fn()}
      />
    );
    expect(screen.getByTestId("standby-test-btn")).toBeDisabled();
    expect(screen.getByText("Brak mikrofonu.")).toBeInTheDocument();
  });
});
