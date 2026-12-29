import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AIChatStreamEvent } from "../types/system";
import { httpTransport } from "./apiClient";
import type { NativeSseStreamPayload } from "./tauriBridge";

type Listener = (event: { payload: NativeSseStreamPayload }) => void;

const tauri = vi.hoisted(() => ({
  listeners: new Set<unknown>(),
}));

vi.mock("@tauri-apps/api/event", () => ({
  listen: async (_name: string, handler: unknown) => {
    tauri.listeners.add(handler);
    return () => tauri.listeners.delete(handler);
  },
}));

let streamId = "";
const invoke = vi.fn(async (cmd: string, args?: Record<string, unknown>) => {
  if (cmd === "aether_api_stream") {
    // The listener must exist before the native stream starts, or early frames are lost.
    expect(tauri.listeners.size).toBe(1);
    streamId = args?.streamId as string;
  }
});

function emit(payload: Partial<NativeSseStreamPayload>) {
  for (const listener of [...tauri.listeners] as Listener[]) {
    listener({ payload: { stream_id: streamId, chunk: "", done: false, error: null, ...payload } });
  }
}

const streamStarted = () =>
  vi.waitFor(() => expect(invoke).toHaveBeenCalledWith("aether_api_stream", expect.anything()));

beforeEach(() => {
  invoke.mockClear();
  tauri.listeners.clear();
  window.__TAURI_INTERNALS__ = { invoke: invoke as never };
  vi.stubGlobal("fetch", vi.fn());
});

afterEach(() => {
  delete window.__TAURI_INTERNALS__;
  vi.unstubAllGlobals();
});

describe("streamAIChat over the Tauri bridge", () => {
  it("parses line-by-line frames, ignores other streams, and flushes an unterminated tail", async () => {
    const events: AIChatStreamEvent[] = [];
    const done = httpTransport.streamAIChat("Cześć", (ev) => events.push(ev));
    await streamStarted();

    emit({ stream_id: "other", chunk: 'event: token\ndata: {"delta":"X"}\n\n' });
    for (const line of ["event: token", 'data: {"delta":"Zażółć"}', "", "event: token"]) {
      emit({ chunk: `${line}\n` });
    }
    expect(events).toEqual([{ event: "token", data: { delta: "Zażółć" } }]);
    emit({ chunk: 'data: {"delta":"!"}\n' });
    emit({ done: true });

    await done;
    expect(events).toHaveLength(2);
    expect(tauri.listeners.size).toBe(0);
    expect(fetch).not.toHaveBeenCalled();
  });

  it("rejects with the backend error message", async () => {
    const done = httpTransport.streamAIChat("Cześć", vi.fn());
    await streamStarted();
    emit({ done: true, error: "Brak klucza API" });
    await expect(done).rejects.toThrow("Brak klucza API");
  });

  it("rejects instead of hanging when a frame is not valid JSON", async () => {
    const done = httpTransport.streamAIChat("Cześć", vi.fn());
    await streamStarted();
    emit({ chunk: "event: token\ndata: {oops\n\n" });
    await expect(done).rejects.toThrow();
  });

  it("stops listening and cancels the native stream on abort", async () => {
    const controller = new AbortController();
    const done = httpTransport.streamAIChat("Cześć", vi.fn(), controller.signal);
    await streamStarted();
    controller.abort();
    await expect(done).resolves.toBeUndefined();
    expect(tauri.listeners.size).toBe(0);
    expect(invoke).toHaveBeenCalledWith("aether_api_stream_cancel", { streamId });
  });
});
