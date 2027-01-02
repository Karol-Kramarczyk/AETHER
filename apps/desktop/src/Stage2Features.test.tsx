import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AmbientAudioPopover } from "./components/AmbientAudioPopover";
import { ColorPickerPanel } from "./components/ColorPickerPanel";
import HelpSheet from "./components/HelpSheet";
import { ScratchpadPanel, stripFormatting } from "./components/ScratchpadPanel";
import { AppHeader } from "./components/AppHeader";
import { ambientAudio } from "./services/ambientAudio";
import type { AetherTransport } from "./services/apiClient";

function mockWebAudio() {
  const stop = vi.fn();
  const start = vi.fn();
  const connect = vi.fn().mockReturnThis();
  const disconnect = vi.fn();
  const gainNode = { gain: { value: 0, setValueAtTime: vi.fn(), linearRampToValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() }, connect, disconnect };
  const filterNode = { type: "lowpass", frequency: { value: 0 }, Q: { value: 0 }, connect, disconnect };
  const oscNode = { type: "sine", frequency: { value: 0 }, connect, disconnect, start, stop };
  const bufNode = { buffer: null, loop: false, connect, disconnect, start, stop };
  const createBuffer = vi.fn(() => ({ getChannelData: () => new Float32Array(2048) }));

  class FakeAudioContext {
    sampleRate = 44100;
    state = "running";
    currentTime = 0;
    destination = {};
    resume = vi.fn().mockResolvedValue(undefined);
    createGain = vi.fn(() => gainNode);
    createBiquadFilter = vi.fn(() => filterNode);
    createOscillator = vi.fn(() => oscNode);
    createBufferSource = vi.fn(() => bufNode);
    createBuffer = createBuffer;
  }

  vi.stubGlobal("AudioContext", FakeAudioContext);
  return { start, stop };
}

afterEach(() => {
  ambientAudio.stop();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("Stage 2 Basic Orb features, Personas, XP, and zero localStorage", () => {
  it("ScratchpadPanel loads/saves via SQLite transport, strips formatting, and sends to chat with empty localStorage", async () => {
    const saveScratchpad = vi.fn(async (content: string) => ({ content, saved: true }));
    const transport = {
      getScratchpad: vi.fn(async () => ({ content: "## **Nagłówek**\nTekst `kod`" })),
      saveScratchpad,
    } as unknown as AetherTransport;
    const onSendToChat = vi.fn();

    render(<ScratchpadPanel transport={transport} onSendToChat={onSendToChat} onClose={vi.fn()} />);

    const area = (await screen.findByTestId("scratchpad-textarea")) as HTMLTextAreaElement;
    await waitFor(() => expect(area.value).toContain("Nagłówek"));

    expect(stripFormatting("## **Test** [link](https://a.pl)")).toBe("Test link");

    fireEvent.click(screen.getByTestId("scratchpad-strip-btn"));
    await waitFor(() => expect(area.value).toBe("Nagłówek\nTekst kod"));

    fireEvent.click(screen.getByTestId("scratchpad-send-chat-btn"));
    expect(onSendToChat).toHaveBeenCalledWith("Nagłówek\nTekst kod");
    expect(saveScratchpad).toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
  });

  it("ScratchpadPanel keeps text on Esc and never overwrites a note it could not read", async () => {
    const saveScratchpad = vi.fn(async (content: string) => ({ content, saved: true }));
    const first = render(
      <ScratchpadPanel
        transport={{ getScratchpad: async () => ({ content: "stare" }), saveScratchpad } as unknown as AetherTransport}
        onSendToChat={vi.fn()}
        onClose={vi.fn()}
      />
    );
    const area = screen.getByTestId("scratchpad-textarea");
    await waitFor(() => expect(area).toHaveValue("stare"));
    fireEvent.change(area, { target: { value: "stare i nowe" } });
    first.unmount();
    expect(saveScratchpad).toHaveBeenLastCalledWith("stare i nowe");

    saveScratchpad.mockClear();
    const getScratchpad = vi.fn().mockRejectedValue(new Error("brak połączenia"));
    const second = render(
      <ScratchpadPanel
        transport={{ getScratchpad, saveScratchpad } as unknown as AetherTransport}
        initialAppend="dopisek"
        onSendToChat={vi.fn()}
        onClose={vi.fn()}
      />
    );
    expect(await screen.findByText(/Nie udało się wczytać karteczki/)).toBeInTheDocument();
    expect(screen.getByTestId("scratchpad-save-btn")).toBeDisabled();
    second.unmount();
    expect(saveScratchpad).not.toHaveBeenCalled();
  });

  it("AmbientAudioPopover plays/switches presets using Web Audio API and stops cleanly on Esc", () => {
    const { start, stop } = mockWebAudio();
    const onClose = vi.fn();

    render(<AmbientAudioPopover onClose={onClose} />);
    fireEvent.click(screen.getByTestId("ambient-toggle-btn"));
    expect(start).toHaveBeenCalled();
    expect(screen.getByTestId("ambient-toggle-btn")).toHaveTextContent("Pauza");

    fireEvent.click(screen.getByTestId("ambient-preset-drone"));
    fireEvent.change(screen.getByTestId("ambient-volume-slider"), { target: { value: "60" } });

    fireEvent.keyDown(window, { key: "Escape" });
    expect(stop).toHaveBeenCalled();
    expect(onClose).toHaveBeenCalled();
    expect(window.localStorage.length).toBe(0);
  });

  it("ColorPickerPanel (/pick) samples colors and measures pixel distance (ΔX, ΔY) without a demo board", () => {
    render(
      <ColorPickerPanel
        initialImage={{
          cancelled: false,
          width: 420,
          height: 170,
          image_base64: "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
        }}
        onClose={vi.fn()}
      />
    );
    expect(screen.getByTestId("color-picker-panel")).toBeInTheDocument();
    expect(screen.queryByText("#9275E8")).not.toBeInTheDocument();

    const canvas = screen.getByTestId("pick-canvas");
    vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
      left: 0, top: 0, right: 420, bottom: 170, width: 420, height: 170, x: 0, y: 0, toJSON: () => ({}),
    });
    fireEvent.click(canvas, { clientX: 20, clientY: 20 });
    fireEvent.click(canvas, { clientX: 120, clientY: 70 });

    expect(screen.getByTestId("pick-ruler-readout")).toHaveTextContent("ΔX: 100 px, ΔY: 50 px");

    // A wide preview has empty bands (190 px here): they are not part of the picture.
    vi.spyOn(canvas, "getBoundingClientRect").mockReturnValue({
      left: 0, top: 0, right: 800, bottom: 170, width: 800, height: 170, x: 0, y: 0, toJSON: () => ({}),
    });
    fireEvent.click(canvas, { clientX: 100, clientY: 20 });
    expect(screen.getByTestId("pick-ruler-readout")).toHaveTextContent("ΔX: 100 px, ΔY: 50 px");
    fireEvent.click(canvas, { clientX: 210, clientY: 30 });
    expect(screen.getByTestId("pick-ruler-readout")).toHaveTextContent("Punkt A (20, 30)");
    expect(window.localStorage.length).toBe(0);
  });

  it("AppHeader renders Persona switcher and discreet XP/streak badge, and HelpSheet lists all new commands", () => {
    const onSelectPersonaMode = vi.fn();
    render(
      <AppHeader
        view="assistant"
        dnd={null}
        eyesEnabled
        personaMode="protocol"
        xpStats={{
          xp: 145,
          level: 2,
          next_level_xp: 200,
          level_progress: 45,
          streak_days: 4,
          last_active_day: "2026-12-30",
          counts: { task: 5, routine: 2, focus: 1, blitz: 1, mode: 1 },
        }}
        onSelectPersonaMode={onSelectPersonaMode}
        onNavigate={vi.fn()}
        onOpenPalette={vi.fn()}
        onFloatingOrb={vi.fn()}
      />
    );

    const switcher = screen.getByTestId("persona-switcher") as HTMLSelectElement;
    fireEvent.change(switcher, { target: { value: "concise" } });
    expect(onSelectPersonaMode).toHaveBeenCalledWith("concise");
    expect(screen.getByTestId("xp-streak-badge")).toHaveTextContent("145 XP · 4d");

    render(<HelpSheet />);
    const help = screen.getByTestId("help-sheet");
    expect(help).toHaveTextContent("/pick");
    expect(help).toHaveTextContent("/note");
    expect(help).toHaveTextContent("/rubberduck");
    expect(help).toHaveTextContent("/roast-code");
    expect(help).toHaveTextContent("/decide");
    expect(help).toHaveTextContent("/persona");
    expect(window.localStorage.length).toBe(0);
  });
});
