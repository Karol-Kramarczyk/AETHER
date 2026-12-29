import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AetherTransport } from "../services/apiClient";
import type { AetherSpaceFrameResponse, TaskRecord } from "../types/system";
import { AetherSpaceView } from "./AetherSpaceView";
import { HAND_CLICK_DETAIL } from "./handPointer";
import type { ArContext } from "./registry";
import { ArStore } from "./store";
import {
  frameWith,
  handAt,
  installPointerSupport,
  palmAt,
  pointAt,
  SPACE_OFF,
  SPACE_ON,
} from "./testing";
import { createDefaultRegistry } from "./windows";

const CONTEXT: Omit<ArContext, "transport" | "cameraOn"> = {
  backendOnline: true,
  statusLabel: "Gotowy",
  busy: false,
  awaitingApproval: false,
  currentTask: null,
  onTaskStarted: vi.fn(),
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
  onMuteMicrophone: vi.fn(),
  onSummarizeDocument: vi.fn(),
  onCloseDocument: vi.fn(),
};

function setup(
  context: Partial<typeof CONTEXT> = {},
  store = new ArStore(createDefaultRegistry())
) {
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
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("clipboard card", () => {
  it("only starts a task whose consent waits in Assistant", async () => {
    const task = { id: "t1" } as TaskRecord;
    const { transport } = setup();
    Object.assign(transport, {
      monitorClipboard: vi.fn().mockResolvedValue({
        enabled: true, has_text: true, char_count: 5, preview: "tekst", sequence_hash: "h1",
      }),
      startClipboardAction: vi.fn().mockResolvedValue(task),
    });
    fireEvent.click(screen.getByTestId("ar-dock-card"));
    const card = screen.getByTestId("ar-window-card");
    await within(card).findByText("tekst");
    fireEvent.click(within(card).getByRole("button", { name: "Streść" }));
    await waitFor(() => expect(CONTEXT.onTaskStarted).toHaveBeenCalledWith(task));
    expect(within(card).queryByRole("button", { name: /zatwierdź/i })).not.toBeInTheDocument();
  });
});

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
  it("opens windows from the dock, moves, resizes and closes them", () => {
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
    vi.spyOn(store, "fling").mockImplementation(() => undefined); // gliding has its own tests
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

/** jsdom has no layout, so the scene gets a size where the test depends on it. */
function giveSize(scene: HTMLElement, width = 1000, height = 500) {
  Object.defineProperty(scene, "clientWidth", { value: width });
  Object.defineProperty(scene, "clientHeight", { value: height });
  scene.getBoundingClientRect = () => ({ left: 0, top: 0, width, height }) as DOMRect;
}
const menu = () => screen.queryByTestId("ar-radial-menu");
const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

describe("radial menu", () => {
  const press = (target: Element, x = 500, y = 400) =>
    fireEvent.pointerDown(target, { pointerId: 1, button: 0, clientX: x, clientY: y });

  it("opens after holding the empty scene, with a loading ring meanwhile", async () => {
    vi.useFakeTimers();
    const { scene, store } = setup();
    store.setBounds({ width: 1200, height: 800 });
    press(scene);
    expect(screen.getByTestId("ar-hold-ring")).toBeInTheDocument();
    fireEvent.pointerMove(scene, { pointerId: 1, clientX: 520, clientY: 410 }); // within tolerance
    await pass(500);
    expect(menu()).not.toBeInTheDocument();
    await pass(60);
    expect(menu()).toHaveStyle({ left: `${500 - 216}px`, top: `${400 - 216}px` });
    expect(screen.queryByTestId("ar-hold-ring")).not.toBeInTheDocument();
  });

  it("does not open after a short press, a move, or a press on a window, button or board", async () => {
    vi.useFakeTimers();
    const { scene } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-board"));

    press(scene);
    await pass(400);
    fireEvent.pointerUp(scene, { pointerId: 1 });
    await pass(1000);
    expect(menu()).not.toBeInTheDocument();

    press(scene);
    fireEvent.pointerMove(scene, { pointerId: 1, clientX: 545, clientY: 400 });
    await pass(1000);
    expect(menu()).not.toBeInTheDocument();

    for (const id of ["ar-window-board", "ar-board-canvas", "ar-move-board", "ar-resize-board", "ar-dock-hud"]) {
      press(screen.getByTestId(id));
      await pass(1000);
      expect(menu(), id).not.toBeInTheDocument();
      fireEvent.pointerUp(screen.getByTestId(id), { pointerId: 1 });
    }
  });

  it("opens with a held pinch, and Esc still turns the camera off at once", async () => {
    const { scene, startCamera, deliver, transport } = setup();
    giveSize(scene);
    await startCamera();
    pointAt(scene);
    vi.useFakeTimers();
    const pinch = handAt(500, 250, { pinch: 0.1 });
    await deliver({ running: true, error: null, frame: { ...frameWith(pinch), seq: 1 } });
    await deliver({ running: true, error: null, frame: { ...frameWith(pinch), seq: 2 } });
    expect(screen.getByTestId("ar-hold-ring")).toBeInTheDocument();
    await pass(300);
    await deliver({ running: true, error: null, frame: { ...frameWith(pinch), seq: 3 } });
    await pass(260);
    expect(menu()).toBeInTheDocument();
    await act(async () => void fireEvent.keyDown(window, { key: "Escape" }));
    expect(transport.stopAetherSpace).toHaveBeenCalledTimes(1);
    expect(scene).toHaveAttribute("data-camera", "off");
    expect(menu()).not.toBeInTheDocument();
  });

  it("opens on right-click, stays inside the scene and closes with X or a press outside", () => {
    const { scene, store } = setup();
    store.setBounds({ width: 1200, height: 800 });
    fireEvent.contextMenu(scene, { clientX: 5, clientY: 795 });
    expect(menu()).toHaveStyle({ left: "8px", top: `${800 - 8 - 432}px` });
    fireEvent.click(screen.getByRole("button", { name: "Zamknij menu" }));
    expect(menu()).not.toBeInTheDocument();

    fireEvent.contextMenu(scene, { clientX: 500, clientY: 400 });
    press(scene, 20, 20);
    expect(menu()).not.toBeInTheDocument();
    expect(screen.queryByTestId("ar-hold-ring")).not.toBeInTheDocument();
  });

  it("opens windows, applies presets and flips switches", async () => {
    const { scene, store, startCamera, transport } = setup();
    await startCamera();
    const open = () => fireEvent.contextMenu(scene, { clientX: 500, clientY: 400 });
    const choose = (id: string) => fireEvent.click(screen.getByTestId(`ar-radial-${id}`));

    open();
    expect(screen.getAllByTestId(/^ar-radial-window-/)).toHaveLength(8);
    choose("window-calculator");
    expect(screen.getByTestId("ar-window-calculator")).toBeInTheDocument();
    expect(menu()).not.toBeInTheDocument();

    open();
    choose("dock");
    expect(store.getState().dockOpen).toBe(false);
    choose("wrist");
    expect(store.getState().options.wristHud).toBe(false);
    await waitFor(() => expect(screen.getByTestId("ar-radial-skeleton")).toBeEnabled());
    choose("skeleton");
    expect(transport.updateAetherSpaceSettings).toHaveBeenCalledWith({ show_skeleton: false });
    choose("presets");
    choose("preset-focus");
    expect(screen.getByTestId("ar-window-timer")).toBeVisible();
    expect(screen.getByTestId("ar-window-calculator")).not.toBeVisible();

    open();
    choose("camera");
    expect(transport.stopAetherSpace).toHaveBeenCalledTimes(1);
  });
});

describe("dock, pills and view options", () => {
  it("ignores an open palm held in the middle", async () => {
    const { scene, startCamera, deliver, store } = setup();
    giveSize(scene);
    await startCamera();
    vi.useFakeTimers();
    pointAt(scene);
    const before = store.getState();
    for (let seq = 1; seq <= 30; seq += 1) {
      await deliver({ running: true, error: null, frame: { ...frameWith(palmAt(500, 300)), seq } });
      await pass(100);
    }
    expect(store.getState().dockOpen).toBe(true);
    expect(store.getState().windows).toEqual(before.windows);
    expect(menu()).not.toBeInTheDocument();
    expect(screen.queryByTestId("ar-wrist-hud")).not.toBeInTheDocument();
  });

  it("is raised above the edge and has large magnetic buttons", () => {
    const { store } = setup();
    act(() => store.setBounds({ width: 1120, height: 726 }));
    const dock = screen.getByTestId("aetherspace-dock");
    expect(dock.parentElement).toHaveStyle({ bottom: "72px" });
    const buttons = within(dock).getAllByRole("button");
    expect(buttons).toHaveLength(9);
    for (const button of buttons) {
      expect(button).toHaveAttribute("data-ar-magnet");
      expect(button).toHaveClass("h-16", "min-w-13"); // 64 px and 52 px
    }
  });

  it("minimizes a window to a pill and restores it with its content", () => {
    setup();
    fireEvent.click(screen.getByTestId("ar-dock-hud"));
    fireEvent.change(screen.getByLabelText("Polecenie dla AETHER"), { target: { value: "szkic" } });
    fireEvent.click(screen.getByRole("button", { name: "Minimalizuj okno AETHER" }));
    expect(screen.getByTestId("ar-window-hud")).not.toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Przywróć okno AETHER" }));
    expect(screen.getByTestId("ar-window-hud")).toBeVisible();
    expect(screen.getByLabelText("Polecenie dla AETHER")).toHaveValue("szkic");
    expect(screen.queryByTestId("aetherspace-pills")).not.toBeInTheDocument();
  });

  it("pushes windows aside with the mouse and gathers them by touching one", () => {
    const { store } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-hud"));
    const before = store.getState().windows;
    fireEvent.click(screen.getByRole("button", { name: "Rozrzuć okna" }));
    expect(screen.getByTestId("ar-window-hud").style.transform).toMatch(/translateX/);
    fireEvent.pointerDown(screen.getByTestId("ar-window-hud"), { pointerId: 1, button: 0 });
    expect(screen.getByTestId("ar-window-hud").style.transform).toBe("");
    expect(store.getState().windows).toEqual(before);
  });

  it("remembers the layout for the session, without localStorage", () => {
    const first = setup();
    fireEvent.click(screen.getByTestId("ar-dock-tasks"));
    act(() => {
      first.store.moveTo("tasks", 222, 111);
      first.store.addTask("Zostaje");
      first.store.beginStroke([0.5, 0.5]);
    });
    const before = first.store.getState();
    first.unmount();
    const second = setup({}, first.store);
    expect(second.store.getState().windows).toEqual(before.windows);
    expect(screen.getByTestId("ar-window-tasks")).toHaveTextContent("Zostaje");
    expect(second.store.getState().strokes).toHaveLength(1);
    expect(second.scene).toHaveAttribute("data-camera", "off");
    expect(window.localStorage.length).toBe(0);
  });

  it("dims the camera picture between 0 and 85 percent", () => {
    setup();
    const dimmer = screen.getByTestId("aetherspace-dimmer");
    expect(dimmer).toHaveStyle({ opacity: "0" });
    fireEvent.click(screen.getByRole("button", { name: "Widok" }));
    const slider = screen.getByRole("slider", { name: "Przyciemnienie tła" });
    slider.getBoundingClientRect = () => ({ left: 100, width: 200 }) as DOMRect;
    fireEvent.pointerDown(slider, { pointerId: 1, button: 0, clientX: 200 });
    expect(slider).toHaveAttribute("aria-valuenow", "43");
    fireEvent.pointerMove(slider, { pointerId: 1, clientX: 900 });
    expect(dimmer).toHaveStyle({ opacity: "0.85" });
    fireEvent.pointerUp(slider, { pointerId: 1 });
    fireEvent.keyDown(slider, { key: "ArrowLeft" });
    expect(dimmer).toHaveStyle({ opacity: "0.8" });
  });

  it("clicks audibly only after the sound has been switched on", () => {
    const created = vi.fn();
    const node = () => {
      const param = { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() };
      const self: Record<string, unknown> = { frequency: param, gain: param, start: vi.fn(), stop: vi.fn() };
      self.connect = () => node();
      return self;
    };
    vi.stubGlobal(
      "AudioContext",
      class {
        currentTime = 0;
        destination = {};
        resume = async () => undefined;
        createGain = node;
        createOscillator = () => {
          created();
          return node();
        };
      }
    );
    setup();
    fireEvent.click(screen.getByTestId("ar-dock-hud"), { detail: 1 });
    expect(created).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Widok" }), { detail: 1 });
    fireEvent.click(screen.getByRole("switch", { name: "Dźwięk kliknięcia" }), { detail: 1 });
    fireEvent.click(screen.getByTestId("ar-dock-hud"), { detail: 1 });
    expect(created).toHaveBeenCalled();
  });
});

describe("Wrist HUD", () => {
  it("shows up beside a raised palm at the side, mutes and stops the camera", async () => {
    const onMuteMicrophone = vi.fn();
    const { scene, startCamera, deliver, transport, store } = setup({ microphoneOn: true, onMuteMicrophone });
    giveSize(scene);
    await startCamera();
    vi.useFakeTimers();
    pointAt(scene);
    let seq = 0;
    const hold = async (frames: number, ...hands: Parameters<typeof frameWith>) => {
      for (let i = 0; i < frames; i += 1) {
        seq += 1;
        await deliver({ running: true, error: null, frame: { ...frameWith(...hands), seq } });
        await pass(50);
      }
    };
    await hold(12, palmAt(100, 300));
    const hud = screen.getByTestId("ar-wrist-hud");
    expect(hud).toHaveTextContent(/\d\d:\d\d/);
    expect(hud).toHaveTextContent("Gotowy");
    expect(store.getState().windows).toHaveLength(0);
    fireEvent.click(within(hud).getByRole("button", { name: "Wycisz" }));
    expect(onMuteMicrophone).toHaveBeenCalledTimes(1);

    await hold(12);
    expect(screen.queryByTestId("ar-wrist-hud")).not.toBeInTheDocument();
    act(() => store.setOption("wristHud", false));
    await hold(12, palmAt(100, 300));
    expect(screen.queryByTestId("ar-wrist-hud")).not.toBeInTheDocument();
    act(() => store.setOption("wristHud", true));
    await hold(12, palmAt(100, 300));
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Stop" })));
    expect(transport.stopAetherSpace).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("ar-wrist-hud")).not.toBeInTheDocument();
  });
});

describe("new windows and board tools", () => {
  it("calculates and lists tasks", () => {
    setup();
    fireEvent.click(screen.getByTestId("ar-dock-calculator"));
    const calculator = within(screen.getByTestId("ar-window-calculator"));
    ["1", "2", "×", "3", "="].forEach((name) => fireEvent.click(calculator.getByRole("button", { name })));
    expect(screen.getByTestId("ar-calculator-display")).toHaveTextContent("36");
    expect(calculator.getByText("12 × 3 = 36")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("ar-dock-tasks"));
    fireEvent.change(screen.getByLabelText("Nowe zadanie"), { target: { value: "Test" } });
    fireEvent.click(screen.getByRole("button", { name: "Dodaj" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Test" }));
    expect(screen.getByRole("checkbox", { name: "Test" })).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: /Usuń ukończone/ }));
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("loads a dropped model, keeps the file from the app and survives missing WebGL", async () => {
    const { store } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-model"));
    fireEvent.click(screen.getByRole("button", { name: "Wybierz plik" }), { detail: HAND_CLICK_DETAIL });
    expect(screen.getByRole("alert")).toHaveTextContent("Plik wybierz myszą");

    const appDrop = vi.fn();
    window.addEventListener("drop", appDrop);
    const obj = "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3";
    const file = new File([obj], "klocek.obj");
    file.arrayBuffer ??= async () => new TextEncoder().encode(obj).buffer as ArrayBuffer;
    fireEvent.drop(screen.getByTestId("ar-model-drop"), { dataTransfer: { files: [file] } });
    await waitFor(() => expect(store.getState().model).toMatchObject({ name: "klocek.obj", mesh: { triangles: 1 } }));
    expect(await screen.findByText(/nie obsługuje podglądu 3D/)).toBeInTheDocument();
    expect(appDrop).not.toHaveBeenCalled();
    window.removeEventListener("drop", appDrop);
  });

  it("rejects a file of another type", async () => {
    const { store } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-model"));
    fireEvent.change(screen.getByLabelText("Plik modelu 3D"), { target: { files: [new File(["x"], "a.zip")] } });
    expect(await screen.findByText(/tylko pliki .stl i .obj/)).toBeInTheDocument();
    expect(store.getState().model).toBeNull();
  });

  it("rotates and zooms the model with the mouse", async () => {
    HTMLCanvasElement.prototype.getContext = ((kind: string) =>
      kind === "2d" ? new Proxy({}, { get: () => () => undefined, set: () => true }) : null) as never;
    const { store } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-model"));
    act(() => store.setModel({ name: "a.stl", mesh: { positions: new Float32Array(9), triangles: 1 } }));
    const canvas = screen.getByTestId("ar-model-canvas");
    const { yaw, zoom } = store.getState().model!;
    fireEvent.pointerDown(canvas, { pointerId: 1, button: 0, clientX: 0, clientY: 0 });
    fireEvent.pointerMove(canvas, { pointerId: 1, clientX: 50, clientY: 0 });
    fireEvent.pointerUp(canvas, { pointerId: 1 });
    expect(store.getState().model!.yaw).toBeCloseTo(yaw + 0.5);
    fireEvent.wheel(canvas, { deltaY: -400 });
    expect(store.getState().model!.zoom).toBeGreaterThan(zoom);
  });

  it("draws with a chosen brush, erases, undoes; the laser fades in 1.5 s and leaves nothing", async () => {
    vi.useFakeTimers();
    const { store } = setup();
    fireEvent.click(screen.getByTestId("ar-dock-board"));
    const canvas = screen.getByTestId("ar-board-canvas");
    canvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 100, height: 100 }) as DOMRect;
    Object.defineProperty(canvas, "clientWidth", { value: 100 });
    Object.defineProperty(canvas, "clientHeight", { value: 100 });
    const line = (from: number, to: number) => {
      fireEvent.pointerDown(canvas, { pointerId: 1, button: 0, clientX: from, clientY: 50 });
      fireEvent.pointerMove(canvas, { pointerId: 1, clientX: to, clientY: 50 });
      fireEvent.pointerUp(canvas, { pointerId: 1 });
    };
    const tool = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
    tool("Pędzel: Gruby");
    line(10, 90);
    expect(store.getState().strokes).toMatchObject([{ width: 11 }]);

    tool("Laser (znika po 1,5 s)");
    line(10, 90);
    expect(screen.getByTestId("ar-board-laser")).toBeInTheDocument();
    expect(store.getState().strokes).toHaveLength(1);
    expect(store.getState().strokeHistory).toHaveLength(1);
    await pass(1300);
    expect(screen.getByTestId("ar-board-laser")).toBeInTheDocument();
    await pass(300);
    expect(screen.queryByTestId("ar-board-laser")).not.toBeInTheDocument();

    tool("Gumka");
    line(50, 50);
    expect(store.getState().strokes).toHaveLength(0);
    tool("Cofnij");
    expect(store.getState().strokes).toHaveLength(1);
    tool("Cofnij");
    expect(store.getState().strokes).toHaveLength(0);
  });
});
