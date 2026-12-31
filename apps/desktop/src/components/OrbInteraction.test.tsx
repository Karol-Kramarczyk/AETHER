import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createDraft } from "../services/draft";
import { offerUndo } from "../services/undo";
import { useElapsed } from "../services/useDisplay";
import type { ConversationMessage, ConversationSummary } from "../types/system";
import { AppHeader } from "./AppHeader";
import { AssistantResponseCard } from "./AssistantResponseCard";
import { CommandInput } from "./CommandInput";
import { groupConversations } from "./ConversationHistory";
import { FileDropZone } from "./FileDropZone";
import HelpSheet from "./HelpSheet";
import { OrbDock } from "./OrbDock";
import { QuickCommandBar } from "./QuickCommandBar";
import { ReplyText } from "./ReplyText";
import { SETTINGS_INDEX, searchSettings } from "./settings/searchIndex";
import { UndoPill } from "./UndoPill";

const wait = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

describe("Orb in its column", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => void vi.useRealTimers());
  const show = () => {
    const calls = { onOpenChat: vi.fn(), onBoop: vi.fn(), onSubmit: vi.fn() };
    render(
      <OrbDock
        side="right" state="idle" label="Gotowy" rings={() => null} eyes={{}} pills={[]} onCancelTimer={vi.fn()} playing={null}
        bar={{ history: [], actions: [{ label: "Ustawienia", icon: null, run: vi.fn() }], onSubmit: calls.onSubmit }}
        onOpenChat={calls.onOpenChat} onBoop={calls.onBoop}
      />
    );
    return calls;
  };
  const orb = () => screen.getByTestId("dock-orb");
  const bar = () => screen.queryByTestId("orb-dock-bar");
  const click = (init = {}) => fireEvent.click(orb(), { detail: 1, ...init });

  it("shows nothing on hover, the bar after one click and closes it with Esc, the Orb or a click outside", () => {
    show();
    fireEvent.pointerEnter(orb());
    wait(2000);
    expect(bar()).not.toBeInTheDocument();
    for (const close of [
      () => fireEvent.keyDown(window, { key: "Escape" }),
      () => fireEvent.pointerDown(document.body),
      () => { fireEvent.pointerDown(orb()); click(); wait(240); },
    ]) {
      click();
      expect(bar()).not.toBeInTheDocument();
      wait(240);
      expect(within(bar()!).getByRole("textbox")).toHaveFocus();
      wait(400);
      close();
      expect(bar()).not.toBeInTheDocument();
      wait(400);
    }
  });

  it("opens the chat on a double click and only blinks on Shift+click", () => {
    const calls = show();
    click();
    wait(100);
    click({ detail: 2 });
    fireEvent.doubleClick(orb());
    wait(1000);
    expect(calls.onOpenChat).toHaveBeenCalledTimes(1);
    expect(bar()).not.toBeInTheDocument();
    click({ shiftKey: true });
    wait(1000);
    expect(calls.onBoop).toHaveBeenCalledTimes(1);
    expect(bar()).not.toBeInTheDocument();
  });

  it("has no line towards the workspace, except when it covers it", () => {
    show();
    expect(screen.getByTestId("orb-dock").className).not.toMatch(/border-[lr]/);
  });
});

describe("earlier commands", () => {
  it.each([
    ["composer", (draft = createDraft()) => <CommandInput draft={draft} disabled={false} submitting={false} errorMessage={null} commandHistory={["nowsze", "/clip", "stare"]} onSubmit={vi.fn()} />],
    ["quick bar", (draft = createDraft()) => <QuickCommandBar draft={draft} history={["nowsze", "/clip", "stare"]} actions={[]} onSubmit={vi.fn()} />],
  ])("come back with the arrows in the %s, keep the draft and never break the list of commands", (_name, field) => {
    const { unmount } = render(field());
    const input = screen.getByRole<HTMLInputElement>("textbox");
    const key = (name: string) => fireEvent.keyDown(input, { key: name });
    fireEvent.change(input, { target: { value: "szkic" } });
    input.setSelectionRange(2, 2);
    key("ArrowUp");
    expect(input).toHaveValue("szkic"); // inside the text the arrow belongs to the caret
    input.setSelectionRange(5, 5);
    key("ArrowUp");
    expect(input).toHaveValue("nowsze");
    key("ArrowUp");
    expect(input).toHaveValue("/clip");
    expect(screen.queryByTestId("slash-suggestions")).not.toBeInTheDocument();
    key("ArrowUp");
    key("ArrowUp");
    expect(input).toHaveValue("stare");
    for (const expected of ["/clip", "nowsze", "szkic"]) {
      key("ArrowDown");
      expect(input).toHaveValue(expected);
    }
    fireEvent.change(input, { target: { value: "/" } });
    const chosen = () => screen.getByRole("option", { selected: true }).textContent;
    const first = chosen();
    key("ArrowDown");
    expect(chosen()).not.toBe(first);
    expect(input).toHaveValue("/");
    unmount();
  });

  it("keeps the draft when the field goes away", () => {
    const draft = createDraft();
    const field = <QuickCommandBar draft={draft} history={[]} actions={[]} onSubmit={vi.fn()} />;
    const first = render(field);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "niedokończone" } });
    first.unmount();
    render(field);
    expect(screen.getByRole("textbox")).toHaveValue("niedokończone");
    expect(window.localStorage).toHaveLength(0);
  });
});

describe("conversation", () => {
  const message = (id: string, role: "user" | "assistant", content: string) =>
    ({ id, role, content, conversation_id: "c", model: "m", created_at: "" }) as ConversationMessage;

  it("offers actions under every reply, but marks only the last as the current one, and edits a question", () => {
    const onEdit = vi.fn();
    render(
      <AssistantResponseCard
        messages={[message("1", "user", "A?"), message("2", "assistant", "a"), message("3", "user", "B?"), message("4", "assistant", "b")]}
        streamingText="" streaming={false} aiStatus={null} onEdit={onEdit}
        renderActions={(reply, question, latest) => <p data-testid="actions">{`${reply.content}|${question}|${latest}`}</p>}
      />
    );
    expect(screen.getAllByTestId("actions").map((row) => row.textContent)).toEqual(["a|A?|false", "b|B?|true"]);
    fireEvent.click(screen.getAllByRole("button", { name: "Edytuj i wyślij ponownie" })[1]);
    expect(onEdit).toHaveBeenCalledWith("B?");
  });

  it("keeps the bubble of a finished reply, so it comes in only once", () => {
    const card = (messages: ConversationMessage[], streaming: boolean, streamingText = "") => (
      <AssistantResponseCard messages={messages} streamingText={streamingText} streaming={streaming} aiStatus={null} />
    );
    const question = message("1", "user", "A?");
    const { rerender } = render(card([question], true));
    const bubble = screen.getByTestId("ai-streaming-bubble");
    expect(bubble).toHaveClass("aether-tile-enter");
    rerender(card([question], true, "Odpo"));
    expect(screen.getByTestId("ai-streaming-bubble")).toBe(bubble);
    rerender(card([question, message("2", "assistant", "Odpowiedź")], false));
    expect(screen.queryByTestId("ai-streaming-bubble")).not.toBeInTheDocument();
    expect(bubble).toBeInTheDocument();
    expect(bubble).toHaveTextContent("Odpowiedź");
  });

  it("does not wait for a reply that is already there", () => {
    render(
      <AssistantResponseCard
        messages={[message("1", "user", "A?"), message("2", "assistant", "Odpowiedź")]}
        streamingText="" streaming aiStatus={null}
      />
    );
    expect(screen.queryByTestId("ai-streaming-bubble")).not.toBeInTheDocument();
  });

  it("collapses code over 25 lines and copies all of it", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { clipboard: { writeText } }));
    const code = (lines: number) => Array.from({ length: lines }, (_, i) => `x${i + 1}`).join("\n");
    render(<ReplyText text={`\`\`\`python\n${code(25)}\n\`\`\`\n\`\`\`js\n${code(32)}\n\`\`\``} />);
    const [short, long] = screen.getAllByTestId("code-block");
    expect(short).toHaveTextContent("python25 linii");
    expect(within(short).queryByRole("button", { name: /Rozwiń/ })).not.toBeInTheDocument();
    expect(long).toHaveTextContent("32 linie");
    expect(long).not.toHaveTextContent("x26");
    fireEvent.click(within(long).getByRole("button", { name: "Kopiuj kod" }));
    expect(writeText).toHaveBeenCalledWith(code(32));
    expect(await within(long).findByText("✓")).toBeInTheDocument();
    fireEvent.click(within(long).getByRole("button", { name: "Rozwiń (32 linii)" }));
    expect(long).toHaveTextContent("x32");
    vi.unstubAllGlobals();
  });

  it("groups the history by day with pinned ones first", () => {
    const now = new Date(2026, 11, 30, 0, 30);
    const at = (id: string, date: Date, pinned = false) =>
      ({ id, title: id, created_at: "", updated_at: date.toISOString(), message_count: 1, pinned }) as ConversationSummary;
    const groups = groupConversations(
      [
        at("dawno-przypięta", new Date(2026, 0, 1), true),
        at("przed chwilą", new Date(2026, 11, 30, 0, 5)),
        at("wieczorem", new Date(2026, 11, 29, 23, 50)),
        at("dawno", new Date(2026, 11, 28, 23, 59)),
      ],
      now
    );
    expect(groups.map(([name, items]) => [name, items.map((item) => item.id)])).toEqual([
      ["Przypięte", ["dawno-przypięta"]],
      ["Dzisiaj", ["przed chwilą"]],
      ["Wczoraj", ["wieczorem"]],
      ["Starsze", ["dawno"]],
    ]);
  });
});

describe("feedback", () => {
  afterEach(() => void vi.useRealTimers());

  it("offers Cofnij for five seconds", async () => {
    vi.useFakeTimers();
    render(<UndoPill />);
    const run = vi.fn();
    act(() => offerUndo("Usunięto rutynę: Poranek", run));
    wait(4900);
    expect(screen.getByTestId("undo-pill")).toHaveTextContent("Usunięto rutynę: Poranek");
    wait(200);
    expect(screen.queryByTestId("undo-pill")).not.toBeInTheDocument();
    vi.useRealTimers();
    act(() => offerUndo("Usunięto fiszkę: dog", run));
    fireEvent.click(screen.getByRole("button", { name: "Cofnij" }));
    await waitFor(() => expect(screen.queryByTestId("undo-pill")).not.toBeInTheDocument());
    expect(run).toHaveBeenCalledTimes(1);
  });

  it("counts seconds only after a longer wait", () => {
    vi.useFakeTimers();
    const Probe = ({ active }: { active: boolean }) => <p>{String(useElapsed(active))}</p>;
    const { rerender, container } = render(<Probe active />);
    wait(2500);
    expect(container).toHaveTextContent("null");
    wait(1000);
    expect(container).toHaveTextContent("3");
    rerender(<Probe active={false} />);
    expect(container).toHaveTextContent("null");
  });

  it("shows the cheat sheet until Esc", () => {
    const onClose = vi.fn();
    render(<HelpSheet onClose={onClose} />);
    for (const text of ["Ctrl+K", "Ctrl+Alt+F9", "Shift + klik", "Dwuklik", "/ask-docs", "/mood"]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps the header tools together in the middle column", () => {
    const run = { onNavigate: vi.fn(), onOpenPalette: vi.fn(), onFloatingOrb: vi.fn(), onNewChat: vi.fn(), onHideChat: vi.fn() };
    render(<AppHeader view="assistant" dnd={null} eyesEnabled {...run} />);
    const tools = within(screen.getByTestId("header-tools"));
    expect(screen.getByRole("banner")).toHaveClass("grid-cols-[minmax(max-content,1fr)_auto_minmax(max-content,1fr)]");
    fireEvent.click(tools.getByRole("button", { name: "Nowa rozmowa" }));
    fireEvent.click(tools.getByRole("button", { name: "Ukryj rozmowę" }));
    expect(tools.getByRole("button", { name: /Ctrl\+K/ })).toBeInTheDocument();
    expect(run.onNewChat).toHaveBeenCalledTimes(1);
    expect(run.onHideChat).toHaveBeenCalledTimes(1);
  });
});

describe("dropped file", () => {
  const drop = (name: string, target: Element | Window = window) => {
    const dataTransfer = { types: ["Files"], files: [new File(["x"], name)], items: [], dropEffect: "none" };
    fireEvent.dragOver(window, { dataTransfer });
    fireEvent.drop(target, { dataTransfer });
  };
  const actions = () => within(screen.getByRole("dialog")).queryAllByRole("button").map((button) => button.textContent);

  it("names the file, offers what fits it and hides on Esc", () => {
    const onFile = vi.fn();
    render(<FileDropZone onFile={onFile} />);
    drop("zdjęcie.PNG");
    expect(screen.getByRole("dialog")).toHaveTextContent("zdjęcie.PNGObraz");
    expect(actions()).toEqual(["Odczytaj tekst (/ocr)", "Opisz obraz"]);
    drop("notatki.pdf");
    expect(actions()).toEqual(["Streść", "Zapytaj o treść", "Indeks /ask-docs"]);
    drop("wirus.exe");
    expect(screen.getByRole("alert")).toHaveTextContent("Nieobsługiwany typ pliku");
    expect(actions()).toEqual([]);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByTestId("file-drop-zone")).not.toBeInTheDocument();
    expect(onFile).not.toHaveBeenCalled();
    drop("main.py");
    fireEvent.click(screen.getByRole("button", { name: "Przegląd kodu" }));
    expect(onFile).toHaveBeenCalledWith(expect.objectContaining({ name: "main.py" }), "find_bugs");
  });

  it("goes away when the file leaves the window, and opens at once in the Orb window", () => {
    const onFile = vi.fn();
    const { rerender } = render(<FileDropZone onFile={onFile} />);
    fireEvent.dragOver(window, { dataTransfer: { types: ["Files"], items: [{ type: "image/png" }] } });
    expect(screen.getByRole("dialog")).toHaveTextContent("Obraz");
    fireEvent.dragLeave(window);
    expect(screen.queryByTestId("file-drop-zone")).not.toBeInTheDocument();
    rerender(<FileDropZone direct onFile={onFile} />);
    drop("a.txt");
    expect(onFile).toHaveBeenCalledWith(expect.objectContaining({ name: "a.txt" }), null);
  });
});

describe("search in settings", () => {
  const sources = Object.values(
    import.meta.glob<string>(["./settings/*.tsx", "./*SettingsCard.tsx"], { query: "?raw", import: "default", eager: true })
  ).join("\n");

  it.each(SETTINGS_INDEX.map((entry) => entry.label))("„%s” still exists on a tab", (label) => {
    expect(sources).toContain(label);
  });

  it.each([
    ["xtts", "Lokalny klon (XTTS-v2 — offline)"],
    ["blur", "Wygląd"],
    ["orb", "Oczy Orba"],
    ["prywatność", "Co trafia do Google"],
    ["głos", "Głos lektora"],
    ["GLOS szybk", "Szybkość mówienia"],
  ])("finds %s", (query, label) => {
    expect(searchSettings(query).map((entry) => entry.label)).toContain(label);
  });

  it("finds nothing for nonsense or an empty field", () => {
    expect(searchSettings("qwertyuiop")).toEqual([]);
    expect(searchSettings("  ")).toEqual([]);
  });
});
