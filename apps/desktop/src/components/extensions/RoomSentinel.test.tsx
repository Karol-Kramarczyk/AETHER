import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import shared from "../../../../../scripts/extension_sources/_shared/ultra.js?raw";
import page from "../../../../../scripts/extension_sources/room-sentinel/ui/index.html?raw";
import type { AetherTransport } from "../../services/apiClient";
import type { SentinelDetection } from "../../types/system";
import { CommandPalette } from "../CommandPalette";
import { FloatingGlassOrb } from "../FloatingGlassOrb";
import { SandboxHtmlHost } from "./SandboxHtmlHost";
import { SentinelAlertCard, SentinelWatch } from "./SentinelAlert";

const CAMERA = "192.168.1.50:8080";
const CONFIG = {
  camera_url: `http://${CAMERA}/video`, webhook_url: "", confidence: 0.55, cooldown: 20, fps: 2, phrase: "",
  speak_in_dnd: false, silent: false, clear_snapshot: true,
};
const OFF = {
  state: "off", error: null as string | null, webhook_error: null, marks: [] as unknown[], history: [] as unknown[],
  config: CONFIG, camera: CAMERA, voice_enabled: true,
};
const PERSON = { confidence: 0.82, box: [0.25, 0.1, 0.5, 0.9] };
const ALERT: SentinelDetection = { id: 3, at: 1_790_000_000, confidence: 0.82, jpeg: "/9j/AAAA" };

afterEach(() => {
  cleanup();
  document.body.replaceChildren();
});

/** Runs the very page that is packed into room-sentinel.aext, with AETHER played by the test. */
async function openPage(lang: "pl" | "en", backend: { status: typeof OFF; frame?: unknown }) {
  const parsed = new DOMParser().parseFromString(page, "text/html");
  const script = [...parsed.scripts].map((node) => node.textContent).join("\n").replace("/*{{ULTRA_JS}}*/", () => shared);
  parsed.querySelectorAll("script").forEach((node) => node.remove());
  document.body.innerHTML = parsed.body.innerHTML;

  const requests: Array<Record<string, unknown>> = [];
  const listeners: Array<(event: unknown) => void> = [];
  const timers: Array<() => void> = [];
  const post = (data: object) => listeners.forEach((listener) => listener({ source: parent, data }));
  const parent = {
    postMessage: (message: { type: string; payload?: { args: { request: Record<string, unknown> } }; requestId?: number }) => {
      if (message.type !== "aether:ext:host_action") return;
      const { request } = message.payload!.args;
      requests.push(request);
      if (request.op === "stop") backend.status = { ...backend.status, state: "off" };
      if (request.op === "start") backend.status = { ...backend.status, state: "connecting" };
      const { config: _config, history: _history, camera: _camera, voice_enabled: _voice, ...brief } = backend.status;
      const result = request.op === "frame" ? { ...brief, ...(request.preview ? { frame: backend.frame ?? null } : {}) } : backend.status;
      queueMicrotask(() => post({ type: "aether:host:action_result", requestId: message.requestId, ok: true, result: structuredClone(result) }));
    },
  };
  const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
  const TEXT = new Function("parent", "addEventListener", "setTimeout", `${script}; return TEXT;`)(
    parent,
    (_type: string, listener: (event: unknown) => void) => listeners.push(listener),
    (callback: () => void) => timers.push(callback)
  ) as Record<"pl" | "en", Record<string, string>>;
  post({ type: "aether:host:init", lang, theme: "obsidian-matte", state: {} });
  await settle();
  const byId = (id: string) => document.getElementById(id) as HTMLInputElement & HTMLImageElement & HTMLButtonElement;
  /** Lets the page ask once more for the state and the picture. */
  const next = async () => {
    timers.splice(0).forEach((run) => run());
    await settle();
  };
  return { TEXT, requests, byId, next, settle };
}

describe("Room Sentinel panel", () => {
  it("has the same texts in both languages and shows all of them", async () => {
    const polish = await openPage("pl", { status: OFF });
    expect(Object.keys(polish.TEXT.en).sort()).toEqual(Object.keys(polish.TEXT.pl).sort());
    expect(document.body).toHaveTextContent("Monitoring wyłączony");
    expect(polish.byId("phrase").placeholder).toBe("Ktoś idzie.");

    const english = await openPage("en", { status: OFF });
    expect(document.body).toHaveTextContent("Monitoring is off");
    expect(english.byId("phrase").placeholder).toBe("Someone is coming.");
    expect(document.body.textContent).not.toMatch(/[ąćęłńóśźż]/i);
    for (const node of document.querySelectorAll<HTMLElement>("[data-t]")) {
      expect(node.textContent, node.dataset.t).toBe(english.TEXT.en[node.dataset.t!]);
    }
    expect(page).not.toMatch(/localStorage|sessionStorage|backdrop-filter/);
  });

  it("shows the settings and saves all of them before the start, which names the camera", async () => {
    const { requests, byId, settle } = await openPage("pl", { status: OFF });
    expect(byId("confidence").value).toBe("0.55");
    expect([byId("cooldown").min, byId("cooldown").max, byId("fps").min, byId("fps").max]).toEqual(["5", "120", "1", "5"]);
    byId("cooldown").value = "45";
    byId("phrase").value = "Mama idzie";
    byId("speak_in_dnd").checked = true;
    byId("toggle").click();
    await settle();
    expect(requests.slice(-2)).toEqual([
      { op: "config", config: { ...CONFIG, cooldown: 45, phrase: "Mama idzie", speak_in_dnd: true } },
      { op: "start", camera: CAMERA },
    ]);
    expect(byId("toggle")).toHaveTextContent("Stop");
  });

  it("draws a box around the person, and one click ends the preview", async () => {
    const backend = { status: { ...OFF, state: "watching" }, frame: { seq: 7, jpeg: "/9j/BBBB", people: [PERSON] } };
    const { requests, byId, next } = await openPage("pl", backend);
    await next();
    expect(byId("picture").src).toBe("data:image/jpeg;base64,/9j/BBBB");
    const box = document.querySelector<HTMLElement>(".person")!;
    expect(box).toHaveTextContent("Osoba 82%");
    expect([box.style.left, box.style.top, box.style.width, box.style.height]).toEqual(["25%", "10%", "25%", "80%"]);

    byId("preview").click();
    expect(document.querySelector(".person")).toBeNull();
    expect(byId("picture").hasAttribute("src")).toBe(false);
    await next();
    expect(requests.at(-1)).toEqual({ op: "frame", after: 7, preview: false });
  });

  it("removes its pictures when the Kill-Switch cleared them, and says why the camera is lost", async () => {
    const history = [{ id: 1, at: ALERT.at, confidence: 0.82, jpeg: "/9j/CCCC" }];
    const backend = {
      status: { ...OFF, state: "watching", marks: [[1, true]] as unknown[], history: history as unknown[] },
      frame: { seq: 1, jpeg: "/9j/BBBB", people: [] } as unknown,
    };
    const { byId, next } = await openPage("en", backend);
    await next();
    expect(document.querySelectorAll("img[src]")).toHaveLength(2);

    backend.status = { ...backend.status, state: "reconnecting", error: "The camera does not answer." };
    await next();
    expect(byId("problem")).toHaveTextContent("The camera does not answer.");

    backend.status = OFF;
    backend.frame = null;
    await next();
    expect(document.querySelectorAll("img[src]")).toHaveLength(0);
    expect(byId("no-history").hidden).toBe(false);
    expect(byId("toggle")).toHaveTextContent("Start");
  });
});

describe("Room Sentinel in AETHER", () => {
  it("asks for R2 with the camera address at every start, and for nothing else", async () => {
    const runHostAction = vi.fn().mockResolvedValue({ action: "room_sentinel", result: { state: "connecting" }, task: null });
    const previewHostAction = vi
      .fn()
      .mockResolvedValue({ action: "room_sentinel", risk: "R2", steps: [{ title: `Połącz z kamerą ${CAMERA}`, risk: "R2" }] });
    const transport = { runHostAction, previewHostAction } as unknown as AetherTransport;
    render(<SandboxHtmlHost extensionId="room-sentinel" name="Strażnik" version="1.0.0" html="" transport={transport} />);
    const frame = screen.getByTestId<HTMLIFrameElement>("sandbox-iframe-room-sentinel");
    const send = (request: object) =>
      act(async () => {
        const data = { type: "aether:ext:host_action", extensionId: "room-sentinel", payload: { action: "room_sentinel", args: { request } }, requestId: 1 };
        window.dispatchEvent(new MessageEvent("message", { data, source: frame.contentWindow }));
      });
    for (const op of ["status", "frame", "config", "stop", "clear"]) await send({ op });
    expect(runHostAction).toHaveBeenCalledTimes(5);
    expect(previewHostAction).not.toHaveBeenCalled();

    const start = { op: "start", camera: CAMERA };
    for (const round of [1, 2]) {
      await send(start);
      expect(await screen.findByTestId("host-action-consent")).toHaveTextContent(CAMERA);
      expect(runHostAction).toHaveBeenCalledTimes(4 + round);
      fireEvent.click(screen.getByTestId("host-action-confirm"));
      await waitFor(() => expect(runHostAction).toHaveBeenLastCalledWith("room-sentinel", "room_sentinel", { request: start }, "R2"));
    }
  });

  it("is in the palette and in the Orb menu only when the extension is on", async () => {
    const noop = vi.fn();
    const open = vi.fn();
    const transport = { listPlugins: vi.fn().mockResolvedValue({ plugins: [] }), listMemories: vi.fn().mockResolvedValue({ entries: [] }) };
    const palette = (onOpenSentinel?: () => void) => (
      <CommandPalette
        transport={transport as unknown as AetherTransport} busy={false} onClose={noop} onNavigate={noop} onOpenSettings={noop}
        onOpenHistory={noop} onNewConversation={noop} onOpenConversation={noop} onSearchMemory={noop} onTask={noop}
        onSubmitCommand={noop} onOpenSentinel={onOpenSentinel}
      />
    );
    const { rerender, unmount } = render(palette());
    expect(screen.queryByText("Strażnik Korytarza")).not.toBeInTheDocument();
    rerender(palette(open));
    fireEvent.click(await screen.findByText("Strażnik Korytarza"));
    expect(open).toHaveBeenCalledTimes(1);
    unmount();

    const orb = (onOpenSentinel?: () => void) => (
      <FloatingGlassOrb
        state="idle" label="" currentTask={null} panelRequest={{ panel: "menu", seq: 1 }} onSubmitCommand={noop}
        onExpandFullPanel={noop} onTriggerKillSwitch={noop} onOpenSentinel={onOpenSentinel}
      />
    );
    const view = render(orb());
    expect(await screen.findByTestId("orb-menu-rubberduck")).toBeInTheDocument();
    expect(screen.queryByTestId("orb-menu-sentinel")).not.toBeInTheDocument();
    view.rerender(orb(open));
    fireEvent.click(screen.getByTestId("orb-menu-sentinel"));
    expect(open).toHaveBeenCalledTimes(2);
  });

  it("shows the picture and the time beside the Orb, and OK closes the alert", () => {
    const onClose = vi.fn();
    render(
      <FloatingGlassOrb
        state="idle" label="" currentTask={null} onSubmitCommand={vi.fn()} onExpandFullPanel={vi.fn()} onTriggerKillSwitch={vi.fn()}
        alertCard={<SentinelAlertCard alert={ALERT} onClose={onClose} />}
      />
    );
    const card = within(screen.getByTestId("floating-orb-side")).getByRole("alert");
    expect(card).toHaveTextContent("Wykryto osobę");
    expect(card).toHaveTextContent(new Date(ALERT.at * 1000).toLocaleTimeString("pl"));
    expect(within(card).getByAltText("Osoba wykryta przez kamerę")).toHaveAttribute("src", "data:image/jpeg;base64,/9j/AAAA");
    fireEvent.click(within(card).getByRole("button", { name: "OK, zamknij alert" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  describe("waiting for alerts", () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it("gives each alert once, and takes it back after the Kill-Switch or without a connection", async () => {
      const answers: Array<{ watching: boolean; alert: SentinelDetection | null } | Error> = [
        { watching: true, alert: null }, { watching: true, alert: ALERT }, { watching: true, alert: ALERT },
        { watching: false, alert: null }, { watching: true, alert: ALERT }, new Error("offline"),
      ];
      const waitForSentinelAlert = vi.fn(async (_shown: number) => {
        const answer = answers.shift() ?? { watching: false, alert: null };
        if (answer instanceof Error) throw answer;
        return answer;
      });
      const onAlert = vi.fn();
      const { unmount } = render(<SentinelWatch transport={{ waitForSentinelAlert } as unknown as AetherTransport} onAlert={onAlert} />);
      await vi.advanceTimersByTimeAsync(3500);
      expect(onAlert.mock.calls.map(([alert]) => alert)).toEqual([ALERT, null, ALERT, null]);
      expect(waitForSentinelAlert.mock.calls.map(([shown]) => shown)).toEqual([0, 0, 3, 3, 0, 3]);
      unmount();
      const calls = waitForSentinelAlert.mock.calls.length;
      await vi.advanceTimersByTimeAsync(20_000);
      expect(waitForSentinelAlert).toHaveBeenCalledTimes(calls);
    });
  });
});
