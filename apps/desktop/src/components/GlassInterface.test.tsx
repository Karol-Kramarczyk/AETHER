import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { publishVoiceLevel } from "../services/voiceLevel";
import type { OrbState } from "../types/system";
import { CommandInput } from "./CommandInput";
import { PillStack } from "./MicroPill";
import { ERROR_MS, OrbEyes } from "./OrbEyes";
import { ReplyText } from "./ReplyText";

const wait = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

describe("Orb eyes", () => {
  const eyes = () => screen.getByTestId("orb-eyes");
  const mood = () => eyes().dataset.mood;
  const lid = () => eyes().querySelector<HTMLElement>(".eye-lid")!;
  const reduceMotion = (matches: boolean) =>
    vi.stubGlobal("matchMedia", () => ({ matches, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  const hideWindow = (hidden: boolean) => {
    vi.spyOn(document, "hidden", "get").mockReturnValue(hidden);
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
  };

  beforeEach(() => {
    vi.useFakeTimers();
    reduceMotion(false);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it.each<[OrbState, string]>([
    ["idle", "calm"],
    ["listening", "focus"],
    ["thinking", "think"],
    ["speaking", "talk"],
    ["sleeping", "rest"],
    ["error", "worried"],
  ])("look %s as %s", (state, expected) => {
    render(<OrbEyes state={state} />);
    expect(mood()).toBe(expected);
  });

  it("rest during Do Not Disturb, but wake up for work", () => {
    const { rerender } = render(<OrbEyes state="idle" asleep />);
    expect(mood()).toBe("rest");
    rerender(<OrbEyes state="listening" asleep />);
    expect(mood()).toBe("focus");
  });

  it("smile for a moment on hover and after finished work, then calm down", () => {
    const { rerender } = render(<OrbEyes state="idle" hovered />);
    expect(mood()).toBe("happy");
    wait(800);
    expect(mood()).toBe("calm");
    rerender(<OrbEyes state="completed" />);
    expect(mood()).toBe("happy");
    wait(800);
    expect(mood()).toBe("calm");
  });

  it("stop worrying when the error pill is gone", () => {
    render(<OrbEyes state="error" />);
    wait(ERROR_MS - 100);
    expect(mood()).toBe("worried");
    wait(200);
    expect(mood()).toBe("calm");
  });

  it("blink every 4–7 seconds and in answer to a click", () => {
    vi.spyOn(Math, "random").mockReturnValue(0.5);
    const { rerender } = render(<OrbEyes state="idle" />);
    wait(5400);
    expect(lid().dataset.blink).toBeUndefined();
    wait(150);
    expect(lid().dataset.blink).toBe("1");
    wait(450);
    expect(lid().dataset.blink).toBeUndefined();
    rerender(<OrbEyes state="idle" pokes={1} />);
    expect(lid().dataset.blink).toBe("1");
  });

  it("leave no timer or frame running in a hidden window, and start again when it returns", () => {
    render(<OrbEyes state="idle" />);
    expect(vi.getTimerCount()).toBe(1);
    hideWindow(true);
    fireEvent.pointerMove(window, { clientX: 40, clientY: 40 });
    expect(vi.getTimerCount()).toBe(0);
    hideWindow(false);
    expect(vi.getTimerCount()).toBe(1);
  });

  it("keep a still expression with reduced motion", () => {
    reduceMotion(true);
    const { rerender } = render(<OrbEyes state="idle" />);
    rerender(<OrbEyes state="idle" hovered pokes={1} />);
    fireEvent.pointerMove(window, { clientX: 40, clientY: 40 });
    wait(20_000);
    expect(mood()).toBe("calm");
    expect(lid().dataset.blink).toBeUndefined();
    expect(eyes().innerHTML).not.toContain("translate(");
  });

  it("move with the voice only while speaking", () => {
    const { rerender } = render(<OrbEyes state="speaking" />);
    act(() => publishVoiceLevel(1));
    expect(lid().firstElementChild).toHaveStyle({ transform: "translateY(-2.50%) scaleY(0.740)" });
    rerender(<OrbEyes state="idle" />);
    act(() => publishVoiceLevel(1));
    expect((lid().firstElementChild as HTMLElement).style.transform).toBe("");
  });
});

describe("Esc", () => {
  function Layer({ priority, close }: { priority: number; close: () => boolean | void }) {
    useEscapeLayer(true, priority, close);
    return null;
  }

  it("removes one layer at a time: speech, then a menu, then the palette", () => {
    const calls: string[] = [];
    const layers = [
      ["palette", ESC.palette],
      ["speech", ESC.speech],
      ["menu", ESC.menu],
    ] as const;
    const view = (left: ReadonlyArray<(typeof layers)[number]>) => (
      <>
        {left.map(([name, priority]) => (
          <Layer key={name} priority={priority} close={() => void calls.push(name)} />
        ))}
      </>
    );
    const { rerender } = render(view(layers));
    for (const expected of ["speech", "menu", "palette"]) {
      fireEvent.keyDown(window, { key: "Escape" });
      expect(calls.at(-1)).toBe(expected);
      rerender(view(layers.filter(([name]) => !calls.includes(name))));
    }
    fireEvent.keyDown(window, { key: "Escape" });
    expect(calls).toHaveLength(3);
  });
});

describe("composer", () => {
  it("keeps the extra actions behind +, and closes them with Esc or after a choice", () => {
    const onVoiceNote = vi.fn();
    render(<CommandInput disabled={false} submitting={false} errorMessage={null} commandHistory={[]} onSubmit={vi.fn()} onVoiceNote={onVoiceNote} />);
    const toggle = screen.getByTestId("composer-menu-btn");
    expect(screen.queryByTestId("composer-menu")).not.toBeInTheDocument();
    fireEvent.click(toggle);
    fireEvent.keyDown(toggle, { key: "Escape" });
    expect(screen.queryByTestId("composer-menu")).not.toBeInTheDocument();
    fireEvent.click(toggle);
    fireEvent.click(screen.getByRole("menuitem", { name: /Notatka głosowa/ }));
    expect(onVoiceNote).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("composer-menu")).not.toBeInTheDocument();
  });
});

describe("micro-pills of the main window", () => {
  it("show one main message with one helper, and list the others under the counter", () => {
    const confirm = vi.fn();
    render(
      <PillStack
        items={[
          { id: "a", tone: "info", text: "Trening" },
          { id: "b", tone: "busy", text: "Raport", detail: "1/3" },
          { id: "c", tone: "warn", text: "Mało pamięci", actions: [{ label: "OK", run: confirm }] },
        ]}
      />
    );
    expect(screen.getAllByTestId("micro-pill").map((pill) => pill.textContent)).toEqual(["Raport1/3", "Trening+1"]);
    expect(screen.queryByText("Mało pamięci")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("micro-pill-more"));
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(confirm).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("micro-pill-list")).not.toBeInTheDocument();
  });
});

describe("ReplyText", () => {
  it("puts only code and file:line sources in glass, and never renders HTML from a reply", () => {
    const { container } = render(
      <ReplyText text={'Zobacz src/app.py:42 o 12:30.\n\n```python\nprint("<b>x</b>")\n```\nKoniec <img src=x>'} />
    );
    expect([...container.querySelectorAll("code")].map((code) => code.textContent)).toEqual([
      "src/app.py:42",
      'print("<b>x</b>")',
    ]);
    expect(container.querySelectorAll("pre")).toHaveLength(1);
    expect(container.querySelector("img, b")).toBeNull();
    expect(container).toHaveTextContent("Koniec <img src=x>");
  });

  it("shows a code block that is still being streamed", () => {
    const { container } = render(<ReplyText text={"Kod:\n```js\nconst a"} />);
    expect(container.querySelector("pre")).toHaveTextContent("const a");
  });
});
