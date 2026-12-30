import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, type AetherTransport } from "../../services/apiClient";
import type { PluginRecord, TaskRecord } from "../../types/system";
import { formatSolve } from "./CubePanel";
import { addTap, beatsIn, clampBpm, MetronomeEngine, savedRhythm } from "./metronome";
import { permissionBadges, riskSummary } from "./pluginInfo";
import { PluginPanel } from "./PluginPanel";

const plugin = (overrides: Partial<PluginRecord> = {}): PluginRecord => ({
  id: "dev-ports",
  schema_version: "1.0",
  name: "Porty",
  version: "1.0.0",
  description: "",
  author: "AETHER",
  entrypoint: "plugin.py",
  capabilities: [],
  permissions: { filesystem: { read: [], write: [] }, network: false, admin: false },
  risk_level: "R0",
  tools: [],
  status: "enabled",
  sha256: "a".repeat(64),
  accepted: true,
  enabled: true,
  ...overrides,
});

const show = (record: PluginRecord, methods: Partial<AetherTransport>, tool?: string) => {
  const onTask = vi.fn();
  render(<PluginPanel plugin={record} transport={methods as AetherTransport} tool={tool} onTask={onTask} />);
  return { onTask };
};

describe("permissions in plain words", () => {
  it("shows network, local writes and consent separately", () => {
    const labels = (record: PluginRecord) => permissionBadges(record).map((badge) => badge.label);
    const tool = (risk_level: "R0" | "R1" | "R2") => ({ name: "x", description: "", risk_level });
    expect(labels(plugin())).toEqual(["R0 offline"]);
    expect(labels(plugin({ tools: [tool("R1")] }))).toEqual(["R0 offline", "R1 lokalne"]);
    expect(
      labels(plugin({ permissions: { ...plugin().permissions, network: true }, tools: [tool("R1"), tool("R2")] }))
    ).toEqual(["R1 sieć", "R2 zgoda"]);
  });

  it("says that weather sends coordinates away", () => {
    const weather = plugin({
      permissions: { ...plugin().permissions, network: true, host_services: ["weather.forecast"] },
    });
    expect(riskSummary(weather).join()).toMatch(/współrzędne do Open-Meteo/);
  });
});

describe("generic plugin panel", () => {
  const ports = plugin({
    tools: [
      { name: "list_ports", title: "Zajęte porty", description: "", risk_level: "R0", args_schema: { properties: {} } },
      { name: "kill_process", title: "Zakończ", description: "", risk_level: "R2" },
    ],
  });

  it("reads local data at once and asks for consent before ending a program", async () => {
    const task = { id: "t1" } as TaskRecord;
    const runPluginTool = vi.fn().mockImplementation(async (_id: string, tool: string) =>
      tool === "kill_process"
        ? { task }
        : {
            result: {
              summary: "Zajęte porty: 2",
              ports: [
                { port: 5173, process: "node.exe", pid: 11, protected: null },
                { port: 445, process: "System", pid: 4, protected: "proces systemowy" },
              ],
            },
          }
    );
    const { onTask } = show(ports, { runPluginTool });
    expect(await screen.findByText("Zajęte porty: 2")).toBeInTheDocument();
    // The protected process has no button at all.
    fireEvent.click(screen.getByRole("button", { name: "Zakończ (R2)" }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(task));
    expect(runPluginTool).toHaveBeenLastCalledWith("dev-ports", "kill_process", { port: 5173, pid: 11 });
  });

  it("waits for a click before using the network, unless the action was named", async () => {
    const weather = plugin({
      id: "weather-openmeteo",
      tools: [
        {
          name: "forecast",
          title: "Prognoza",
          description: "",
          risk_level: "R1",
          args_schema: { properties: { city: { type: "string", description: "Miejscowość" } } },
        },
      ],
    });
    const runPluginTool = vi.fn().mockResolvedValue({ result: { summary: "Gdańsk: 5°C" } });
    show(weather, { runPluginTool });
    expect(runPluginTool).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Miejscowość"), { target: { value: "Gdańsk" } });
    fireEvent.click(screen.getByRole("button", { name: "Uruchom" }));
    expect(await screen.findByText("Gdańsk: 5°C")).toBeInTheDocument();
    expect(runPluginTool).toHaveBeenCalledWith("weather-openmeteo", "forecast", { city: "Gdańsk" });
  });

  it("shows the reason when a tool fails", async () => {
    show(ports, { runPluginTool: vi.fn().mockRejectedValue(new ApiClientError("Brak dostępu.", 422)) });
    expect(await screen.findByRole("alert")).toHaveTextContent("Brak dostępu.");
  });

  it("edits plugin settings with types from the backend", async () => {
    const config = {
      values: { feeds: ["https://a.example/rss"], limit: 5, on: true },
      fields: [
        { name: "feeds", title: "Kanały", type: "array" as const },
        { name: "limit", title: "Limit", type: "integer" as const },
        { name: "on", title: "Włączone", type: "boolean" as const },
      ],
    };
    const savePluginConfig = vi.fn().mockResolvedValue(config);
    show({ ...ports, has_config: true }, {
      runPluginTool: vi.fn().mockResolvedValue({ result: {} }),
      getPluginConfig: vi.fn().mockResolvedValue(config),
      savePluginConfig,
    });
    fireEvent.click(screen.getByRole("button", { name: "Ustawienia" }));
    fireEvent.change(await screen.findByLabelText("Kanały"), {
      target: { value: "https://a.example/rss\n\n https://b.example/atom " },
    });
    fireEvent.change(screen.getByLabelText("Limit"), { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Zapisz ustawienia" }));
    await waitFor(() =>
      expect(savePluginConfig).toHaveBeenCalledWith("dev-ports", {
        feeds: ["https://a.example/rss", "https://b.example/atom"],
        limit: 7,
        on: true,
      })
    );
  });
});

describe("metronome", () => {
  it("counts the tempo from taps and starts again after a pause", () => {
    let state = addTap([], 0);
    expect(state.bpm).toBeNull();
    for (const time of [500, 1000, 1500]) {
      state = addTap(state.taps, time);
    }
    expect(state.bpm).toBe(120);
    expect(addTap(state.taps, 9000)).toEqual({ taps: [9000], bpm: null });
  });

  it("keeps the tempo between 30 and 240 and knows the meters", () => {
    expect([clampBpm(5), clampBpm(999), clampBpm(Number.NaN)]).toEqual([30, 240, 30]);
    expect([beatsIn("6/8"), beatsIn("3/4")]).toEqual([6, 3]);
    expect(savedRhythm({ values: { bpm: 90, meter: "dziwne" }, fields: [] })).toEqual({ bpm: 90, meter: "4/4" });
  });

  it("plays evenly spaced clicks with an accent on the first beat and closes the audio", () => {
    vi.useFakeTimers();
    const clicks: Array<{ time: number; frequency: number }> = [];
    const close = vi.fn().mockResolvedValue(undefined);
    let now = 0;
    vi.stubGlobal(
      "AudioContext",
      class {
        get currentTime() {
          return now;
        }
        destination = {};
        close = close;
        createOscillator() {
          const oscillator = {
            frequency: { value: 0 },
            connect: (node: unknown) => node,
            start: (time: number) => clicks.push({ time, frequency: oscillator.frequency.value }),
            stop: vi.fn(),
          };
          return oscillator;
        }
        createGain() {
          return {
            gain: { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() },
            connect: vi.fn(),
          };
        }
      }
    );
    const engine = new MetronomeEngine();
    engine.bpm = 240;
    engine.meter = "3/4";
    engine.start();
    for (let step = 0; step < 48; step += 1) {
      now += 0.025;
      vi.advanceTimersByTime(25);
    }
    engine.stop();
    expect(clicks.length).toBeGreaterThanOrEqual(5);
    clicks.slice(1).forEach((click, i) => expect(click.time - clicks[i].time).toBeCloseTo(0.25, 6));
    expect(clicks.slice(0, 4).map((click) => click.frequency)).toEqual([1600, 1000, 1000, 1600]);
    expect(close).toHaveBeenCalled();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });
});

describe("speedcubing timer", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance", "requestAnimationFrame", "cancelAnimationFrame"] });
  });
  afterEach(() => vi.useRealTimers());

  it("formats times", () => {
    expect([formatSolve(12349), formatSolve(61050), formatSolve(990)]).toEqual(["12.34", "1:01.05", "0.99"]);
  });

  it("starts after holding the space bar, stops with any key and saves the time", async () => {
    const runPluginTool = vi.fn().mockImplementation(async (_id: string, tool: string) => ({
      result:
        tool === "scramble"
          ? { scramble: "R U R'" }
          : { count: 1, single: "8.00", best: "8.00", ao5: null, ao12: null, solves: [{ number: 1, time: "8.00", penalty: "none", scramble: "" }] },
    }));
    show(plugin({ id: "speed-scramble" }), { runPluginTool });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    const panel = screen.getByTestId("cube-panel");
    const space = { key: " ", code: "Space" };

    // A short press must not start the timer.
    fireEvent.keyDown(panel, space);
    fireEvent.keyUp(panel, space);
    expect(screen.getByText("Przytrzymaj spację")).toBeInTheDocument();

    fireEvent.keyDown(panel, space);
    act(() => void vi.advanceTimersByTime(350));
    expect(screen.getByText("Puść spację, aby zacząć")).toBeInTheDocument();
    fireEvent.keyUp(panel, space);
    act(() => void vi.advanceTimersByTime(8000));
    await act(async () => {
      fireEvent.keyDown(panel, { key: "a", code: "KeyA" });
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(runPluginTool).toHaveBeenCalledWith("speed-scramble", "save_time", {
      event: "3x3",
      seconds: 8,
      scramble: "R U R'",
      penalty: "none",
    });
    expect(screen.getByRole("button", { name: "+2" })).toBeEnabled();
  });
});

describe("notes panel", () => {
  it("adds, tags and moves notes to the trash", async () => {
    const note = { id: 3, content: "kupić filament", tags: ["druk"], pinned: false, updated: "2026-12-06T10:00", in_trash: false };
    const runPluginTool = vi.fn().mockImplementation(async (_id: string, tool: string) => ({
      result: tool === "search" ? { notes: [note], summary: "" } : { summary: "Gotowe." },
    }));
    show(plugin({ id: "notes-quickpad" }), { runPluginTool });
    expect(await screen.findByText("kupić filament")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Treść notatki"), { target: { value: "nowa" } });
    fireEvent.change(screen.getByLabelText("Tagi"), { target: { value: "dom" } });
    fireEvent.click(screen.getByRole("button", { name: "Dodaj notatkę" }));
    await waitFor(() =>
      expect(runPluginTool).toHaveBeenCalledWith("notes-quickpad", "save", { content: "nowa", tags: "dom" })
    );
    await waitFor(() => expect(screen.getByLabelText("Treść notatki")).toHaveValue(""));
    fireEvent.click(screen.getByRole("button", { name: "Do kosza" }));
    await waitFor(() => expect(runPluginTool).toHaveBeenCalledWith("notes-quickpad", "trash", { note_id: 3 }));
    expect(window.localStorage).toHaveLength(0);
  });
});
