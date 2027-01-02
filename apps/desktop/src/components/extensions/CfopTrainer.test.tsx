import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import logicSource from "../../../../../scripts/extension_sources/cfop-trainer/ui/logic.js?raw";
import type { AetherTransport } from "../../services/apiClient";
import { CommandPalette } from "../CommandPalette";
import { SandboxHtmlHost } from "./SandboxHtmlHost";

type Zone = { x: number; y: number; w: number; h: number };
interface Solve { number: number; value: number | null }
interface Point { solve: Solve; x: number; y: number }
interface Chart {
  points: Point[]; lines: Point[][]; dnfs: Point[]; best: Point; average: number | null;
  ticks: Array<{ value: number; y: number }>; area: { left: number; right: number; top: number; bottom: number };
}
interface Logic {
  chart(solves: Solve[], average: number | null, width: number, height: number): Chart | null;
  ALGORITHMS: Array<{ set: "OLL" | "PLL"; look: number; name: string; moves: string }>;
  solvedBy(moves: string): Record<"U" | "D" | "R" | "L" | "F" | "B", string[]>;
  scramble(length?: number, random?: () => number): string;
  net(scramble: string): Record<"U" | "D" | "R" | "L" | "F" | "B", string[]>;
  clock(ms: number): string;
  stackmat(): { state: string; reset(): void; update(present: boolean, now: number): { type: string; at?: number } | null };
  handInZone(hands: number[][], before: number[][], zone: Zone, seconds: number, sensitivity: number): boolean;
  zoneChanged(grey: Uint8Array, empty: Uint8Array, width: number, height: number, zone: Zone, sensitivity: number): boolean;
}
// The very code that is packed into cfop-trainer.aext.
const logic = new Function(`${logicSource}; return CubeLogic;`)() as Logic;
const SOLVED = logic.net("");
const AXIS: Record<string, string> = { U: "y", D: "y", R: "x", L: "x", F: "z", B: "z" };

describe("CFOP trainer: scrambles", () => {
  it("makes 20 valid turns, never the same face again on one axis (R R, R L R)", () => {
    const starts = new Set<string>();
    for (let i = 0; i < 500; i += 1) {
      const moves = logic.scramble().split(" ");
      expect(moves).toHaveLength(20);
      expect(moves.every((move) => /^[UDRLFB]['2]?$/.test(move))).toBe(true);
      starts.add(moves.join(" "));
      let run: string[] = [];
      for (const [face] of moves) {
        run = run.length > 0 && AXIS[run[0]] === AXIS[face] ? [...run, face] : [face];
        expect(new Set(run).size, moves.join(" ")).toBe(run.length);
      }
    }
    expect(starts.size).toBe(500);
  });

  it("draws the net that a real cube would have", () => {
    expect(SOLVED.F).toEqual(Array(9).fill("F"));
    expect(logic.net("R").U.join("")).toBe("UUFUUFUUF");
    expect(logic.net("R").B.join("")).toBe("UBBUBBUBB");
    expect(logic.net("U").F.join("")).toBe("RRRFFFFFF");
    expect(logic.net("F").R.join("")).toBe("URRURRURR");
    expect(logic.net("R U R' U' ".repeat(6))).toEqual(SOLVED);
    expect(logic.net("M2 U M2 U2 M2 U M2")).not.toEqual(SOLVED);
    expect(logic.net("r")).toEqual(logic.net("L x"));
    expect(logic.net("Rw2 F")).toEqual(logic.net("r2 F"));
    const colours = Object.values(logic.net(logic.scramble())).flat();
    expect([..."UDRLFB"].map((face) => colours.filter((colour) => colour === face).length)).toEqual(Array(6).fill(9));
  });

  it("cuts the time to hundredths like a cubing timer", () => {
    expect([0, 9999, 59_999, 60_000, 65_129].map(logic.clock)).toEqual(["0.00", "9.99", "59.99", "1:00.00", "1:05.12"]);
  });
});

describe("CFOP trainer: progress chart", () => {
  /** Oldest first here, newest first for the chart, as the backend sends them. */
  const draw = (values: Array<number | null>, average: number | null = null) =>
    logic.chart(values.map((value, i) => ({ number: i + 1, value })).reverse(), average, 600, 190);

  it("shows the last 50 solves in order, marks the best of them and the current Ao12", () => {
    const chart = draw([100, ...Array.from({ length: 50 }, (_, i) => 1500 - i * 10)], 1200)!;
    expect(chart.points.map(({ solve }) => solve.number)).toEqual(Array.from({ length: 50 }, (_, i) => i + 2));
    expect(chart.best.solve).toEqual({ number: 51, value: 1010 }); // the 1.00 is older than the chart
    expect(chart.lines).toHaveLength(1);
    expect(chart.points[0].x).toBe(chart.area.left);
    expect(chart.points[49].x).toBe(chart.area.right);
    expect(chart.best.y).toBeGreaterThan(chart.average!); // faster is lower
    for (const { y } of [...chart.points, ...chart.ticks]) {
      expect(y).toBeGreaterThanOrEqual(chart.area.top);
      expect(y).toBeLessThanOrEqual(chart.area.bottom);
    }
    expect(chart.ticks.length).toBeLessThanOrEqual(6);
  });

  it("breaks the line at a DNF and never counts it as a time", () => {
    const chart = draw([1000, 1100, null, 900, null, null, 1200, 1300])!;
    expect(chart.lines.map((line) => line.map(({ solve }) => solve.number))).toEqual([[1, 2], [4], [7, 8]]);
    expect(chart.dnfs.map(({ solve }) => solve.number)).toEqual([3, 5, 6]);
    expect(chart.dnfs.every(({ y }) => y < chart.area.top)).toBe(true);
    expect(chart.best.solve.value).toBe(900);
    expect(chart.average).toBeNull();
  });

  it("has nothing to draw for one solve or only DNFs, and stays finite for equal and very long times", () => {
    expect(draw([])).toBeNull();
    expect(draw([1000])).toBeNull();
    expect(draw([null, null])).toBeNull();
    for (const values of [[1000, 1000], [1, 360_200]]) {
      expect(draw(values)!.points.every(({ y }) => Number.isFinite(y))).toBe(true);
    }
  });
});

describe("CFOP trainer: 2-Look cheat sheet", () => {
  const of = (set: string, look: number) => logic.ALGORITHMS.filter((item) => item.set === set && item.look === look);
  const top = (moves: string) => logic.solvedBy(moves).U.map((face) => (face === "U" ? "#" : ".")).join("");
  const corners = (moves: string) => [0, 2, 6, 8].filter((i) => top(moves)[i] === "#").length;

  it("has the cases of both looks", () => {
    expect(of("OLL", 2).map(({ name }) => name)).toEqual(["Sune", "Antisune", "H", "Pi", "U", "T", "L"]);
    expect(of("PLL", 1).map(({ name }) => name)).toEqual(["T-Perm", "Y-Perm"]);
    expect(of("PLL", 2).map(({ name }) => name)).toEqual(["Ua-Perm", "Ub-Perm", "H-Perm", "Z-Perm"]);
  });

  it("has only algorithms that leave the first two layers alone", () => {
    for (const { name, moves } of logic.ALGORITHMS) {
      const cube = logic.solvedBy(moves);
      expect(cube.D, name).toEqual(SOLVED.D);
      for (const side of ["F", "R", "B", "L"] as const) expect(cube[side].slice(3), name).toEqual(SOLVED[side].slice(3));
    }
  });

  it("solves the case it is named after", () => {
    expect(of("OLL", 1).map(({ moves }) => [1, 3, 5, 7].filter((i) => top(moves)[i] === "#").length)).toEqual([0, 2, 2]);
    expect(top(of("OLL", 1)[2].moves).slice(3, 6)).toBe("###");
    // All edges are already up in the second look; the cases differ in the corners.
    for (const { name, moves } of of("OLL", 2)) expect([1, 3, 5, 7].every((i) => top(moves)[i] === "#"), name).toBe(true);
    expect(of("OLL", 2).map(({ moves }) => corners(moves))).toEqual([1, 1, 0, 0, 2, 2, 2]);
    for (const { name, moves } of logic.ALGORITHMS.filter(({ set }) => set === "PLL")) expect(top(moves), name).toBe("#########");
    for (const { name, moves } of of("PLL", 2)) {
      const cube = logic.solvedBy(moves);
      for (const side of ["F", "R", "B", "L"] as const) expect([cube[side][0], cube[side][2]], name).toEqual([side, side]);
    }
    expect(new Set(logic.ALGORITHMS.map(({ moves }) => JSON.stringify(logic.solvedBy(moves)))).size).toBe(logic.ALGORITHMS.length);
  });
});

describe("CFOP trainer: virtual Stackmat", () => {
  const play = (mat: ReturnType<Logic["stackmat"]>, steps: Array<[from: number, to: number, present: boolean]>) => {
    const events: Array<[string, number]> = [];
    for (const [from, to, present] of steps) {
      for (let now = from; now < to; now += 40) {
        const event = mat.update(present, now);
        if (event) events.push([event.type, event.at ?? now]);
      }
    }
    return events;
  };

  it("arms after a hold, starts when the hands leave and stops when they come back, from the real moments", () => {
    const events = play(logic.stackmat(), [[0, 800, true], [800, 9000, false], [9000, 10_000, true]]);
    expect(events.map(([type]) => type)).toEqual(["arm", "start", "stop"]);
    expect(events[1][1]).toBe(800);
    expect(events[2][1]).toBe(9000);
  });

  it("ignores a passing hand, single lost pictures and hands that never left after the stop", () => {
    expect(play(logic.stackmat(), [[0, 300, true], [300, 2000, false]])).toEqual([]);
    expect(play(logic.stackmat(), [[0, 800, true], [800, 880, false], [880, 1600, true]]).map(([type]) => type)).toEqual(["arm"]);
    const mat = logic.stackmat();
    play(mat, [[0, 800, true], [800, 5000, false], [5000, 9000, true]]);
    expect(mat.state).toBe("wait");
  });

  it("sees a still hand in the zone, and a change against the empty desk but not a change of light", () => {
    const zone = { x: 0.25, y: 0.5, w: 0.5, h: 0.5 };
    expect(logic.handInZone([[0.5, 0.75]], [[0.5, 0.75]], zone, 0.04, 5)).toBe(true);
    expect(logic.handInZone([[0.5, 0.75]], [[0.4, 0.75]], zone, 0.04, 5)).toBe(false);
    expect(logic.handInZone([[0.5, 0.2]], [[0.5, 0.2]], zone, 0.04, 5)).toBe(false);
    const empty = new Uint8Array(96 * 54).fill(90);
    const brighter = empty.map((value) => value + 60);
    const hand = empty.map((value, i) => (i % 96 > 30 && i % 96 < 66 && i / 96 > 30 ? 200 : value));
    expect(logic.zoneChanged(empty, empty, 96, 54, zone, 10)).toBe(false);
    expect(logic.zoneChanged(brighter, empty, 96, 54, zone, 10)).toBe(false);
    expect(logic.zoneChanged(hand, empty, 96, 54, zone, 5)).toBe(true);
  });
});

describe("CFOP trainer in AETHER", () => {
  function openHost(risk: "R0" | "R2") {
    const runHostAction = vi.fn().mockResolvedValue({ action: "camera", result: { running: true }, task: null });
    const previewHostAction = vi.fn().mockResolvedValue({ action: "camera", risk, steps: [] });
    const transport = { runHostAction, previewHostAction } as unknown as AetherTransport;
    const view = render(<SandboxHtmlHost extensionId="cfop-trainer" name="Trener" version="1.0.0" html="" transport={transport} />);
    const frame = screen.getByTestId<HTMLIFrameElement>("sandbox-iframe-cfop-trainer");
    const send = (action: string, args: object, requestId = 1) =>
      act(async () => {
        const data = { type: "aether:ext:host_action", extensionId: "cfop-trainer", payload: { action, args }, requestId };
        window.dispatchEvent(new MessageEvent("message", { data, source: frame.contentWindow }));
      });
    return { runHostAction, send, view, frame };
  }

  it("asks with an R2 card before the camera starts, and turns it off when the panel closes", async () => {
    const { runHostAction, send, view, frame } = openHost("R2");
    expect(frame).toHaveAttribute("sandbox", "allow-scripts");
    expect(frame).not.toHaveAttribute("allow");
    await send("camera", { op: "start" });
    expect(await screen.findByTestId("host-action-consent")).toHaveTextContent("kamerę");
    expect(runHostAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("host-action-cancel"));
    expect(runHostAction).not.toHaveBeenCalled();

    await send("camera", { op: "start" });
    fireEvent.click(await screen.findByTestId("host-action-confirm"));
    await waitFor(() => expect(runHostAction).toHaveBeenCalledWith("cfop-trainer", "camera", { op: "start" }, "R2"));
    await send("camera", { op: "frame", after: 0 });
    expect(screen.queryByTestId("host-action-consent")).not.toBeInTheDocument();

    view.unmount();
    expect(runHostAction).toHaveBeenLastCalledWith("cfop-trainer", "camera", { op: "stop" });
  });

  it("does not ask again once the backend remembers the consent, and never for its own data", async () => {
    const { runHostAction, send, view } = openHost("R0");
    await send("cfop_data", { request: { op: "load", mode: "ll" } });
    view.unmount();
    expect(runHostAction).toHaveBeenCalledTimes(1); // the camera was not used, so there is nothing to stop

    const again = openHost("R0");
    await again.send("camera", { op: "start" });
    await waitFor(() => expect(again.runHostAction).toHaveBeenCalledWith("cfop-trainer", "camera", { op: "start" }, undefined));
    expect(screen.queryByTestId("host-action-consent")).not.toBeInTheDocument();
  });

  it("is in the palette only when the extension is installed and on", async () => {
    const noop = vi.fn();
    const onOpenTrainer = vi.fn();
    const transport = { listPlugins: vi.fn().mockResolvedValue({ plugins: [] }), listMemories: vi.fn().mockResolvedValue({ entries: [] }) };
    const palette = (open?: () => void) => (
      <CommandPalette
        transport={transport as unknown as AetherTransport} busy={false} onClose={noop} onNavigate={noop} onOpenSettings={noop}
        onOpenHistory={noop} onNewConversation={noop} onOpenConversation={noop} onSearchMemory={noop} onTask={noop}
        onSubmitCommand={noop} onOpenTrainer={open}
      />
    );
    const { rerender } = render(palette());
    expect(screen.queryByText("Trener kostki (CFOP)")).not.toBeInTheDocument();
    rerender(palette(onOpenTrainer));
    fireEvent.click(await screen.findByText("Trener kostki (CFOP)"));
    expect(onOpenTrainer).toHaveBeenCalledTimes(1);
  });
});
