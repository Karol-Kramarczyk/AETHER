import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../services/apiClient";
import type { AetherSpaceFrameResponse } from "../types/system";
import { AetherSpaceView } from "./AetherSpaceView";
import { HAND_CLICK_DETAIL } from "./handPointer";
import type { ArContext } from "./registry";
import { ArStore } from "./store";
import { frameWith, installPointerSupport, SPACE_OFF, SPACE_ON } from "./testing";
import { createDefaultRegistry } from "./windows";

const CONTEXT: Omit<ArContext, "transport" | "cameraOn"> = {
  backendOnline: true,
  statusLabel: "Gotowy",
  busy: false,
  awaitingApproval: false,
  lastReply: "Ostatnia odpowiedź.",
  errorMessage: null,
  model: "gemini-3.5-flash-lite",
  geminiReady: true,
  listening: false,
  voiceDisabled: false,
  microphoneOn: false,
  document: null,
  onSubmitCommand: vi.fn(),
  onToggleListening: vi.fn(),
  onSummarizeDocument: vi.fn(),
  onCloseDocument: vi.fn(),
};

function setup(context: Partial<typeof CONTEXT> = {}) {
  let answer: (response: AetherSpaceFrameResponse) => void = () => undefined;
  const transport = {
    getAetherSpaceStatus: vi.fn().mockResolvedValue(SPACE_OFF),
    startAetherSpace: vi.fn().mockResolvedValue(SPACE_ON),
    stopAetherSpace: vi.fn().mockResolvedValue(SPACE_OFF),
    updateAetherSpaceSettings: vi.fn().mockResolvedValue(SPACE_OFF),
    getAetherSpaceFrame: vi.fn(
      () => new Promise<AetherSpaceFrameResponse>((resolve) => (answer = resolve))
    ),
    createMemory: vi.fn().mockResolvedValue({}),
  };
  const registry = createDefaultRegistry();
  const store = new ArStore(registry);
  const onTriggerKillSwitch = vi.fn();
  const view = render(
    <AetherSpaceView
      transport={transport as unknown as AetherTransport}
      store={store}
      registry={registry}
      context={{ ...CONTEXT, ...context }}
      onTriggerKillSwitch={onTriggerKillSwitch}
    />
  );
  const scene = screen.getByTestId("aetherspace-scene");
  return {
    ...view,
    transport,
    store,
    scene,
    onTriggerKillSwitch,
    deliver: (response: AetherSpaceFrameResponse) => act(async () => answer(response)),
    startCamera: async () => {
      fireEvent.click(screen.getByTestId("aetherspace-start-btn"));
      await waitFor(() => expect(scene).toHaveAttribute("data-camera", "on"));
    },
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  installPointerSupport();
});
afterEach(() => vi.unstubAllGlobals());

describe("AetherSpace camera", () => {
  it("is off by default and starts only after a click", async () => {
    const { transport, scene, startCamera, deliver } = setup();
    await waitFor(() => expect(transport.getAetherSpaceStatus).toHaveBeenCalled());
    expect(scene).toHaveAttribute("data-camera", "off");
    expect(transport.startAetherSpace).not.toHaveBeenCalled();

    await startCamera();
    await deliver({ running: true, error: null, frame: frameWith() });
    expect(screen.getByTestId("aetherspace-picture")).toHaveAttribute("src", "data:image/jpeg;base64,QUJD");
    expect(transport.getAetherSpaceFrame).toHaveBeenLastCalledWith(1);
  });

  it.each<[string, (view: ReturnType<typeof setup>) => void]>([
    ["Esc", () => fireEvent.keyDown(window, { key: "Escape" })],
    ["the toolbar", () => fireEvent.click(screen.getByRole("button", { name: "Wyłącz kamerę" }))],
    ["STOP", () => fireEvent.click(screen.getByTestId("aetherspace-stop-btn"))],
    ["leaving the view", ({ unmount }) => unmount()],
  ])("is released by %s", async (_name, leave) => {
    const view = setup();
    await view.startCamera();
    await view.deliver({ running: true, error: null, frame: frameWith() });
    await act(async () => leave(view));
    expect(view.transport.stopAetherSpace).toHaveBeenCalledTimes(1);
    if (screen.queryByTestId("aetherspace-scene")) {
      expect(view.scene).toHaveAttribute("data-camera", "off");
      expect(screen.getByTestId("aetherspace-picture")).not.toHaveAttribute("src");
    }
  });

  it("is released when the view is left while it is still opening", async () => {
    const { transport, unmount } = setup();
    let opened: (status: typeof SPACE_ON) => void = () => undefined;
    transport.startAetherSpace.mockReturnValue(new Promise((resolve) => (opened = resolve)));
    fireEvent.click(screen.getByTestId("aetherspace-start-btn"));
    unmount();
    await act(async () => opened(SPACE_ON));
    expect(transport.stopAetherSpace).toHaveBeenCalledTimes(2); // at once, and after it has opened
    expect(transport.getAetherSpaceFrame).not.toHaveBeenCalled();
  });

  it("STOP also triggers the Kill-Switch", async () => {
    const { onTriggerKillSwitch } = setup();
    fireEvent.click(screen.getByTestId("aetherspace-stop-btn"));
    expect(onTriggerKillSwitch).toHaveBeenCalledTimes(1);
  });

  it("shows why the camera ended and which mode it was taken from", async () => {
    const { transport, startCamera, deliver, scene } = setup();
    const notice = "Wyłączono Hand Steering — kamerę przejął AetherSpace.";
    transport.startAetherSpace.mockResolvedValue({ ...SPACE_ON, notice });
    await startCamera();
    expect(screen.getByText(notice)).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByText(notice)).not.toBeInTheDocument());
    await startCamera();
    await deliver({ running: false, error: "Kamera przestała odpowiadać.", frame: null });
    expect(scene).toHaveAttribute("data-camera", "off");
    expect(screen.getByRole("alert")).toHaveTextContent("Kamera przestała odpowiadać.");
  });
});

describe("AetherSpace windows with the mouse", () => {
  it("opens all five from the dock, moves, resizes and closes them", () => {
    const { store } = setup();
    store.setBounds({ width: 1200, height: 800 });
    for (const id of ["board", "timer", "system", "card", "hud"]) {
      fireEvent.click(screen.getByTestId(`ar-dock-${id}`));
      expect(screen.getByTestId(`ar-window-${id}`)).toBeInTheDocument();
    }
    const hud = () => store.getState().windows.find((win) => win.id === "hud")!;
    const drag = (testId: string, dx: number, dy: number) => {
      const element = screen.getByTestId(testId);
      fireEvent.pointerDown(element, { pointerId: 1, button: 0, clientX: 10, clientY: 10 });
      fireEvent.pointerMove(element, { pointerId: 1, clientX: 10 + dx, clientY: 10 + dy });
      fireEvent.pointerUp(element, { pointerId: 1 });
      fireEvent.pointerMove(element, { pointerId: 1, clientX: 900, clientY: 900 });
    };
    const before = hud();
    drag("ar-move-hud", 40, 25);
    expect(hud()).toMatchObject({ x: before.x + 40, y: before.y + 25 });
    drag("ar-resize-hud", 30, 20);
    expect(hud()).toMatchObject({ width: before.width + 30, height: before.height + 20 });

    expect(screen.getByTestId("ar-hud-reply")).toHaveTextContent("Ostatnia odpowiedź.");
    fireEvent.click(screen.getByRole("button", { name: "Zamknij okno AETHER" }));
    expect(screen.queryByTestId("ar-window-hud")).not.toBeInTheDocument();
  });

  it("draws on the board and saves the text note as unconfirmed memory", async () => {
    const { store, transport } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-board"));
    const canvas = screen.getByTestId("ar-board-canvas");
    fireEvent.click(screen.getByRole("button", { name: "Kolor: Miętowy" }));
    fireEvent.pointerDown(canvas, { pointerId: 1, button: 0, clientX: 0, clientY: 0 });
    fireEvent.pointerMove(canvas, { pointerId: 1, clientX: 0, clientY: 0 });
    fireEvent.pointerUp(canvas, { pointerId: 1 });
    fireEvent.pointerMove(canvas, { pointerId: 1, clientX: 5, clientY: 5 });
    expect(store.getState().strokes).toMatchObject([{ color: "#7FE3C0", points: [[0, 0], [0, 0]] }]);

    fireEvent.change(screen.getByLabelText("Notatka tekstowa"), { target: { value: "Kupić kable" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz" }));
    await screen.findByText(/Zapisano/);
    expect(transport.createMemory).toHaveBeenCalledWith(
      expect.objectContaining({ content: "Kupić kable", confirmed: false })
    );
  });

  it("does not accept a hand gesture as consent to send a document", () => {
    const onSummarizeDocument = vi.fn();
    setup({
      onSummarizeDocument,
      document: { filename: "umowa.pdf", preview: "Treść", busy: false, answer: null, error: null },
    });
    fireEvent.click(screen.getByTestId("ar-dock-card"));
    const button = within(screen.getByTestId("ar-window-card")).getByRole("button", { name: "Streść" });
    fireEvent.click(button, { detail: HAND_CLICK_DETAIL });
    expect(onSummarizeDocument).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("kliknij „Streść” myszą");
    fireEvent.click(button, { detail: 1 });
    expect(onSummarizeDocument).toHaveBeenCalledTimes(1);
  });

  it("only announces a pending approval, without a way to grant it", () => {
    setup({ awaitingApproval: true });
    fireEvent.click(screen.getByTestId("ar-dock-hud"));
    expect(screen.getByTestId("ar-window-hud")).toHaveTextContent("Zadanie czeka na zgodę");
    expect(screen.queryByRole("button", { name: /Zatwierdź/ })).not.toBeInTheDocument();
  });
});
