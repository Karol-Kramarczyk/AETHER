import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, type AetherTransport } from "../../services/apiClient";
import type { PluginRecord, TaskRecord } from "../../types/system";
import { UndoPill } from "../UndoPill";
import { countdowns } from "./DatesPanel";
import { PluginPanel } from "./PluginPanel";
import { codeSvg } from "./QrPanel";

const TASK = { id: "t1" } as TaskRecord;

/** Shows the panel of `id`; `answers` gives the result of each tool, or `TASK` when it needs consent. */
function show(
  id: string,
  answers: Record<string, unknown>,
  { tools = [], methods = {}, tool }: { tools?: unknown[]; methods?: Partial<AetherTransport>; tool?: string } = {}
) {
  const plugin = { id, name: id, tools, permissions: {} } as unknown as PluginRecord;
  const run = vi.fn(async (_id: string, name: string, args: Record<string, unknown>) => {
    const answer = answers[name];
    const value = typeof answer === "function" ? (answer as (a: typeof args) => unknown)(args) : answer;
    if (value instanceof Error) {
      throw value;
    }
    return value === TASK ? { task: TASK } : { result: value ?? {} };
  });
  const onTask = vi.fn();
  render(
    <PluginPanel
      plugin={plugin}
      transport={{ runPluginTool: run, ...methods } as unknown as AetherTransport}
      tool={tool}
      onTask={onTask}
    />
  );
  return { run, onTask };
}

const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

afterEach(() => {
  vi.unstubAllGlobals();
  expect(window.localStorage).toHaveLength(0);
  expect(window.sessionStorage).toHaveLength(0);
});

describe("net-pulse", () => {
  it("shows the local state at once, but measures only after a click", async () => {
    const { run } = show("net-pulse", {
      status: {
        online: true,
        summary: "Połączono: Ethernet",
        interfaces: [{ name: "Ethernet", ips: ["192.168.1.5"], speed_mbps: 1000, virtual: false, active: true }],
      },
      measure: {
        hosts: [
          { host: "dns.google", address: "8.8.8.8", dns_ms: 4, connect_ms: 12, error: null, history: [10, null, 12] },
          { host: "zly.example", address: null, dns_ms: null, connect_ms: null, error: "Nie znaleziono adresu.", history: [null] },
        ],
      },
    });
    expect(await screen.findByText(/192\.168\.1\.5 · 1000 Mb\/s/)).toBeInTheDocument();
    expect(run.mock.calls.map((call) => call[1])).toEqual(["status"]);
    press("Zmierz opóźnienie");
    expect(await screen.findByText("DNS 4 ms · połączenie 12 ms")).toBeInTheDocument();
    expect(screen.getByText("Nie znaleziono adresu.")).toBeInTheDocument();
    // The failed measurement breaks the line instead of drawing zero.
    const line = screen.getByRole("img", { name: /dns\.google: 2 pomiarów/ }).querySelector("path")!;
    expect(line.getAttribute("d")!.match(/M/g)).toHaveLength(2);
  });
});

describe("duplicate-finder", () => {
  const file = (id: number, name: string) => ({ id, name, folder: ".", modified: "2026-01-02T10:00" });

  it("never lets a whole group be picked and asks for consent", async () => {
    const { run, onTask } = show("duplicate-finder", {
      scan: (args: Record<string, unknown>) =>
        args.folder
          ? {
              folders: ["C:\\Zdjęcia"], scan: "s1", found: 1, complete: true, summary: "Grup identycznych: 1",
              groups: [{ size: 2_097_152, files: [file(1, "a.jpg"), file(2, "b.jpg"), file(3, "c.jpg")] }],
            }
          : { folders: ["C:\\Zdjęcia"], scan: null, summary: "" },
      quarantine: TASK,
    });
    fireEvent.click(await screen.findByRole("button", { name: "Szukaj duplikatów" }));
    await screen.findByText("Grup identycznych: 1");
    const boxes = screen.getAllByRole("checkbox");
    boxes.forEach((box) => fireEvent.click(box));
    expect(boxes.map((box) => (box as HTMLInputElement).checked)).toEqual([true, true, false]);
    press("Zaznacz nowsze kopie");
    press("Przenieś 2 (4,0 MB) do kwarantanny (zgoda R2)");
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(TASK));
    expect(run).toHaveBeenLastCalledWith("duplicate-finder", "quarantine", { ref: "s1", picked: "2,3" });
  });
});

describe("git-scribe", () => {
  it("describes locally and copies a ready command", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const { run, onTask } = show("git-scribe", {
      status: {
        repositories: ["C:\\repo"], branch: "main", status: ["M  a.py"], summary: "Przygotowane pliki: 2",
        staged: [{ name: "a.py", added: 3, removed: 1, private: false }, { name: ".env", added: 1, removed: 0, private: true }],
      },
      describe: {
        job: "j1", description: "Zmieniono plik.", source: null, left_out: 1,
        proposals: [{ message: "fix: a", command: 'git commit -m "fix: a"' }],
      },
      result: {
        ready: true, description: "Zmieniono a.", source: "qwen", left_out: 1,
        proposals: [{ message: "fix: a", command: 'git commit -m "fix: a"' }],
      },
      describe_cloud: TASK,
    });
    expect(await screen.findByText("pominięty: może zawierać sekrety")).toBeInTheDocument();
    press("Opisz zmiany");
    expect(await screen.findByText(/propozycje z nazw plików/)).toHaveTextContent("Pominięte pliki z sekretami: 1");
    expect(await screen.findByText("Zmieniono a.", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText(/lokalny model qwen/)).toBeInTheDocument();
    press("Kopiuj: fix: a");
    expect(await screen.findByText("Skopiowano")).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith('git commit -m "fix: a"');
    expect(onTask).not.toHaveBeenCalled();
    press("Przez Gemini (zgoda R2)");
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(TASK));
    expect(run).toHaveBeenLastCalledWith("git-scribe", "describe_cloud", { repository: "C:\\repo" });
  });
});

describe("study-pdf", () => {
  const answers = {
    sources: { sources: [{ id: "doc:1", name: "Wzory", kind: "Studio Markdown" }], format: "pdf", folder: "C:\\karty" },
    load: { title: "Wzory", text: "# Wzory", cut: false },
    preview: { image: "data:image/png;base64,AA==", summary: "ok" },
    save: { ref: "r1", path: "C:\\karty\\Wzory.pdf", summary: "ok" },
  };

  it("loads a document, previews, saves and opens the card", async () => {
    const { run } = show("study-pdf", answers);
    await screen.findByRole("option", { name: /Wzory/ });
    type("Wczytaj dokument", "doc:1");
    await waitFor(() => expect(screen.getByLabelText("Tekst lub Markdown")).toHaveValue("# Wzory"));
    press("Podgląd");
    expect(await screen.findByRole("img", { name: "Podgląd strony A4" })).toBeInTheDocument();
    press("Zapisz PDF");
    expect(await screen.findByText("C:\\karty\\Wzory.pdf")).toBeInTheDocument();
    press("Otwórz folder");
    await waitFor(() => expect(run).toHaveBeenLastCalledWith("study-pdf", "open", { ref: "r1", folder: true }));
    type("Tekst lub Markdown", "inny");
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("says plainly when only a printable page can be made", async () => {
    show("study-pdf", { ...answers, sources: { ...answers.sources, format: "html" } });
    expect(await screen.findByText(/strona HTML do druku/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zapisz HTML do druku" })).toBeInTheDocument();
  });
});

describe("sqlite-inspector", () => {
  const tables = {
    databases: ["C:\\dane\\sklep.db"],
    tables: [{ name: 'dziwna"nazwa', kind: "table", sql: "CREATE TABLE …", columns: [{ name: "id", type: "INTEGER", key: true }] }],
    summary: "Tabele: 1",
  };

  it("opens the first allowed database, quotes names and shows NULL", async () => {
    const { run } = show("sqlite-inspector", {
      tables,
      query: { columns: ["id", "opis"], rows: [[1, null]], truncated: false, ms: 2, summary: "Wierszy: 1." },
    });
    fireEvent.click(await screen.findByText("Pokaż 50 wierszy"));
    const table = await screen.findByTestId("sqlite-result");
    expect(within(table).getByText("NULL")).toBeInTheDocument();
    expect(run).toHaveBeenLastCalledWith("sqlite-inspector", "query", {
      database: "C:\\dane\\sklep.db",
      sql: 'SELECT * FROM "dziwna""nazwa" LIMIT 50',
    });
  });

  it("shows why a write was refused", async () => {
    show("sqlite-inspector", { tables, query: new ApiClientError("Dozwolone jest tylko czytanie.", 422) });
    await screen.findByText("Pokaż 50 wierszy");
    type("Zapytanie SELECT", "DROP TABLE x");
    press("Wykonaj");
    expect(await screen.findByRole("alert")).toHaveTextContent("Dozwolone jest tylko czytanie.");
    expect(screen.queryByTestId("sqlite-result")).not.toBeInTheDocument();
  });
});

describe("file-organizer", () => {
  const folders = ["C:\\Pobrane"];
  const plan = {
    folders,
    plan: "plan-1",
    moves: [{ name: "a.pdf", to: "Dokumenty", size: 2048 }],
    groups: [{ name: "Dokumenty", count: 1 }],
    duplicates: [["b.png", "c.png"]],
    summary: "Do przeniesienia: 1",
  };

  it("moves files only through a consent task made from the shown preview", async () => {
    const { run, onTask } = show("file-organizer", {
      preview: (args: Record<string, unknown>) => (args.folder ? plan : { folders, plan: null, summary: "" }),
      move: TASK,
    });
    fireEvent.click(await screen.findByRole("button", { name: "Pokaż podgląd" }));
    expect(await screen.findByText("Do przeniesienia: 1")).toBeInTheDocument();
    expect(screen.getByText("b.png = c.png")).toBeInTheDocument();
    // Other choices make the preview out of date.
    type("Podział", "date");
    expect(screen.queryByRole("button", { name: /Przenieś pliki/ })).not.toBeInTheDocument();
    press("Pokaż podgląd");
    fireEvent.click(await screen.findByRole("button", { name: "Przenieś pliki (zgoda R2)" }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(TASK));
    expect(run).toHaveBeenLastCalledWith("file-organizer", "move", { ref: "plan-1" });
  });

  it("offers to undo the last move, also with consent", async () => {
    const { run, onTask } = show("file-organizer", {
      preview: { folders, plan: null, undo: { ref: "u1", count: 3, folder: "C:\\Pobrane" }, summary: "" },
      undo: TASK,
    });
    fireEvent.click(await screen.findByRole("button", { name: "Cofnij (zgoda R2)" }));
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(TASK));
    expect(run).toHaveBeenLastCalledWith("file-organizer", "undo", { ref: "u1" });
  });
});

describe("qr-barcode-lab", () => {
  it("draws a quiet zone and joins neighbouring cells", () => {
    const qr = codeSvg(["110", "001", "000"]);
    expect(qr).toContain('viewBox="0 0 11 11"');
    expect(qr).toContain("M4 4h2v1h-2z");
    expect(qr).toContain("M6 5h1v1h-1z");
    // One row is a barcode, drawn tall.
    expect(codeSvg(["101"])).toContain('viewBox="0 0 11 5"');
  });

  it("copies the code, but never offers to save a Wi-Fi password", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const code = { payload: "x", rows: ["101"], summary: "Kod" };
    const { run } = show("qr-barcode-lab", { encode: code, wifi: code, save: { summary: "Zapisano 2 pliki." } });
    fireEvent.change(await screen.findByLabelText("Adres URL albo tekst"), { target: { value: "https://example.org" } });
    press("Utwórz kod");
    expect(await screen.findByTestId("qr-code")).toHaveAttribute("src", expect.stringContaining("data:image/svg+xml"));
    press("Kopiuj SVG");
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(codeSvg(["101"])));
    press("Zapisz SVG i PNG");
    expect(await screen.findByText("Zapisano 2 pliki.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Wi-Fi" }));
    type("Nazwa sieci", "Dom");
    const password = screen.getByLabelText(/Hasło/);
    expect(password).toHaveAttribute("type", "password");
    fireEvent.change(password, { target: { value: "tajne-haslo" } });
    press("Utwórz kod");
    expect(await screen.findByAltText("Kod Wi-Fi dla sieci Dom")).toBeInTheDocument();
    expect(run).toHaveBeenLastCalledWith("qr-barcode-lab", "wifi", {
      ssid: "Dom", password: "tajne-haslo", security: "WPA", level: "M",
    });
    expect(screen.queryByRole("button", { name: "Zapisz SVG i PNG" })).not.toBeInTheDocument();
  });
});

describe("music-chord-lab", () => {
  it("plays the chord with Web Audio, and Esc silences it", async () => {
    const started: number[] = [];
    const close = vi.fn().mockResolvedValue(undefined);
    const node = () => ({
      connect: (next: unknown) => next,
      frequency: { value: 0 },
      gain: { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() },
      start() {
        started.push((this as unknown as { frequency: { value: number } }).frequency.value);
      },
      stop: vi.fn(),
    });
    vi.stubGlobal("AudioContext", class {
      currentTime = 0;
      destination = {};
      createOscillator = node;
      createGain = node;
      close = close;
    });
    const select = (name: string, args: Record<string, string[]>) => ({
      name,
      args_schema: { properties: Object.fromEntries(Object.entries(args).map(([arg, list]) => [arg, { enum: list, default: list[0] }])) },
    });
    const { run } = show(
      "music-chord-lab",
      {
        chord: (args: Record<string, unknown>) => ({
          name: String(args.root), midi: [60, 64, 67], notes: ["C", "E", "G"], summary: `Akord ${String(args.root)}`,
        }),
        circle: { keys: [{ major: "C", minor: "a", signs: 0 }, { major: "G", minor: "e", signs: 1 }] },
      },
      {
        tools: [
          select("chord", { root: ["C", "G"], quality: ["major", "minor"] }),
          select("scale", { root: ["C", "G"], name: ["major"] }),
          select("progression", { root: ["C", "G"], pattern: ["I–V–vi–IV"] }),
        ],
      }
    );
    expect(await screen.findByTestId("chord-summary")).toHaveTextContent("Akord C");
    expect(screen.getByRole("button", { name: "Klawisz 64" })).toHaveAttribute("aria-pressed", "true");
    press("Zagraj");
    expect(started).toHaveLength(3);
    expect(started[0]).toBeCloseTo(261.63, 1);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(close).toHaveBeenCalledTimes(1);
    press("G dur, e, 1×♯");
    await waitFor(() => expect(screen.getByTestId("chord-summary")).toHaveTextContent("Akord G"));
    expect(run).toHaveBeenLastCalledWith("music-chord-lab", "chord", { root: "G", quality: "major" });
  });
});

describe("gcode-inspector", () => {
  it("warns about clips and loads the chosen layer", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const { run } = show("gcode-inspector", {
      files: { files: [{ name: "kostka.gcode", size: 1_000_000, modified: 1 }], summary: "" },
      inspect: {
        name: "kostka.gcode", box: { x: [2, 22], y: [100, 120], z: [0, 20] }, seconds: 4500, time_source: "slicer",
        filament_mm: 4210, nozzle: [210], bed: [60], layer_count: 100, warnings: ["Ruch wchodzi na klipsy stołu."],
        area: { x: 220, y: 220, z: 250, clip_margin: 10 },
      },
      layer: (args: Record<string, unknown>) => ({ number: args.number, z: 0.2 * Number(args.number), segments: [[0, 0, 1, 1]], total: 1 }),
    });
    await screen.findByRole("option", { name: /kostka\.gcode/ });
    type("Plik G-code", "kostka.gcode");
    expect(await screen.findByRole("alert")).toHaveTextContent("klipsy");
    expect(screen.getByText("1 godz 15 min (ze slicera)")).toBeInTheDocument();
    expect(screen.getByText("20,0 × 20,0 × 20,0 mm")).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: /^Warstwa 1,/ })).toBeInTheDocument();
    type("Numer warstwy", "50");
    expect(await screen.findByRole("img", { name: /^Warstwa 50, Z 10 mm/ })).toBeInTheDocument();
    expect(run).toHaveBeenLastCalledWith("gcode-inspector", "layer", { name: "kostka.gcode", number: 50 });
  });
});

describe("flashcard-deck", () => {
  const card = { id: 7, deck: "Angielski", front: "dog", back: "pies" };
  const overview = {
    decks: [{ name: "Angielski", cards: 1, due: 1, new: 1, mature: 0 }],
    due: 1, cards: 1, streak_days: 2, today: 0, remembered_percent: null,
  };

  it("hides the answer first, then grades with the keyboard", async () => {
    let left = 1;
    const { run } = show(
      "flashcard-deck",
      {
        overview,
        study: () => ({ left, card: left ? { ...card, next_days: { again: 0.007, hard: 1, good: 3, easy: 7 } } : null }),
        review: () => {
          left = 0;
          return { summary: "ok" };
        },
      },
      { tool: "study" }
    );
    expect(await screen.findByText("dog")).toBeInTheDocument();
    expect(screen.queryByText("pies")).not.toBeInTheDocument();
    fireEvent.keyDown(window, { key: "3" });
    fireEvent.keyDown(window, { key: " " });
    expect(screen.getByTestId("flashcard-back")).toHaveTextContent("pies");
    expect(screen.getByRole("button", { name: /Znowu/ })).toHaveTextContent("10 min");
    fireEvent.keyDown(window, { key: "3" });
    expect(await screen.findByText(/Na teraz to wszystko/)).toBeInTheDocument();
    expect(run.mock.calls.filter((call) => call[1] === "review").map((call) => call[2])).toEqual([{ card_id: 7, grade: "good" }]);
  });

  it("adds, imports and restores a removed card", async () => {
    const { run } = show("flashcard-deck", {
      overview,
      search: { cards: [card] },
      save: { summary: "Zapisano fiszkę." },
      import_cards: { summary: "Dodano fiszek: 2." },
      remove: { summary: "Usunięto fiszkę.", removed: { deck: "Angielski", front: "dog", back: "pies" } },
    });
    await screen.findByText("Angielski");
    type("Pytanie", "cat");
    type("Odpowiedź", "kot");
    type("Talia", "Angielski");
    press("Dodaj fiszkę");
    expect(await screen.findByText("Zapisano fiszkę.")).toBeInTheDocument();
    expect(run).toHaveBeenCalledWith("flashcard-deck", "save", { deck: "Angielski", front: "cat", back: "kot" });

    press("Import");
    type("Treść importu", "a;b\nc;d");
    press("Importuj do talii");
    expect(await screen.findByText("Dodano fiszek: 2.")).toBeInTheDocument();
    expect(run).toHaveBeenCalledWith("flashcard-deck", "import_cards", { text: "a;b\nc;d", format: "csv", deck: "Angielski" });

    type("Szukaj fiszek", "dog");
    render(<UndoPill />);
    fireEvent.click(await screen.findByRole("button", { name: "Usuń fiszkę: dog" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cofnij" }));
    await waitFor(() =>
      expect(run).toHaveBeenCalledWith("flashcard-deck", "save", { deck: "Angielski", front: "dog", back: "pies" })
    );
  });
});

describe("http-scratchpad", () => {
  const response = {
    status: 200, reason: "OK", ms: 12, headers: [{ name: "Content-Type", value: "text/html" }],
    body: "<img src=x onerror=alert(1)>", is_json: false, content_type: "text/html", size: 28, truncated: false,
  };

  it("fetches directly, and writes the body as text", async () => {
    const { run } = show("http-scratchpad", { prepare: { ref: "r1", needs_consent: false }, fetch: response });
    fireEvent.change(await screen.findByLabelText("Adres"), { target: { value: "https://example.org" } });
    press("Pobierz");
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(run).toHaveBeenLastCalledWith("http-scratchpad", "fetch", { ref: "r1" });
  });

  it("turns POST into a task that waits for R2 consent", async () => {
    const { run, onTask } = show("http-scratchpad", { prepare: { ref: "r2", needs_consent: true }, send: TASK });
    fireEvent.change(await screen.findByLabelText("Metoda"), { target: { value: "POST" } });
    type("Adres", "https://example.org/api");
    type("Treść żądania", "{}");
    press("Wyślij (zgoda R2)");
    await waitFor(() => expect(onTask).toHaveBeenCalledWith(TASK));
    expect(run.mock.calls.map((call) => call[1])).toEqual(["prepare", "send"]);
    expect(screen.queryByTestId("http-response")).not.toBeInTheDocument();
  });
});

describe("habit-streak", () => {
  it("draws days up to today, and checks today and earlier days", async () => {
    const { run } = show("habit-streak", {
      overview: {
        start: "2026-12-21", today: "2026-12-29", weeks: 2,
        habits: [{ id: 1, name: "Ruch", done_today: false, current_streak: 1, longest_streak: 4, total: 9, days: ["2026-12-28"] }],
      },
    });
    const map = await screen.findByRole("group", { name: /Kalendarz nawyku Ruch/ });
    const days = map.querySelectorAll("rect");
    expect(days).toHaveLength(9);
    expect(map.querySelectorAll('[data-done="true"]')).toHaveLength(1);
    press("Odhacz dziś");
    await waitFor(() => expect(run).toHaveBeenCalledWith("habit-streak", "check", { habit_id: 1, done: true }));
    fireEvent.click(days[0]);
    await waitFor(() =>
      expect(run).toHaveBeenCalledWith("habit-streak", "check", { habit_id: 1, day: "2026-12-21", done: true })
    );
    await waitFor(() => expect(screen.getByRole("button", { name: "Ukryj nawyk: Ruch" })).toBeEnabled());
    press("Ukryj nawyk: Ruch");
    fireEvent.click(await screen.findByRole("button", { name: "Cofnij" }));
    await waitFor(() => expect(run).toHaveBeenCalledWith("habit-streak", "archive", { habit_id: 1, restore: true }));
  });
});

describe("regex-log-tailer", () => {
  it("filters in the backend and colours levels", async () => {
    const { run } = show("regex-log-tailer", {
      tail: {
        files: ["C:\\logi\\app.log"], lines: [{ level: "ERROR", text: "2026 ERROR padło" }],
        matched: 1, read: 40, errors_in_window: 1, warnings_in_window: 0, window_from_dates: true, summary: "",
      },
    });
    expect(await screen.findByText("2026 ERROR padło")).toHaveClass("text-danger-text");
    expect(screen.getByText(/w ostatniej godzinie · pasuje 1 z 40/)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("regex"));
    type("Filtr", "pad.o$");
    type("Poziom", "ERROR");
    await waitFor(() =>
      expect(run).toHaveBeenLastCalledWith("regex-log-tailer", "tail", {
        file: "C:\\logi\\app.log", text: "pad.o$", regex: true, level: "ERROR", minutes: 60,
      })
    );
  });

  it("explains how to add a log when there is none", async () => {
    show("regex-log-tailer", { tail: { files: [], lines: [], summary: "Dodaj plik w ustawieniach wtyczki." } });
    expect(await screen.findByText("Dodaj plik w ustawieniach wtyczki.")).toBeInTheDocument();
  });
});

describe("cron-date-lab", () => {
  it("counts days between local dates and puts past events last", () => {
    const events = countdowns(
      ["2026-12-01 Minęło", "2027-01-01 Nowy Rok", "nie data", "2026-12-29 Dziś"],
      new Date(2026, 11, 29, 23, 59)
    );
    expect(events.map((event) => [event.name, event.days])).toEqual([["Dziś", 0], ["Nowy Rok", 3], ["Minęło", -28]]);
  });

  it("lists cron runs and reads events from the plugin settings", async () => {
    const { run } = show(
      "cron-date-lab",
      { cron: { summary: "Dni robocze o 9:00", runs: [{ time: "2026-12-30T09:00:00+01:00", day: "środa" }] } },
      { methods: { getPluginConfig: vi.fn().mockResolvedValue({ values: { events: ["2099-01-01 Daleko"] }, fields: [] }) } }
    );
    expect(await screen.findByText("Daleko")).toBeInTheDocument();
    const cron = within(screen.getByRole("form", { name: /Cron/ }));
    fireEvent.click(cron.getByRole("button", { name: "Policz" }));
    expect(await screen.findByText("2026-12-30 09:00 · środa")).toBeInTheDocument();
    expect(run).toHaveBeenCalledWith("cron-date-lab", "cron", { expression: "0 9 * * 1-5", zone_name: "Europe/Warsaw" });
  });
});

describe("markdown-studio", () => {
  it("previews markup as text without running it, and saves drafts", async () => {
    const { run } = show("markdown-studio", {
      list: { documents: [{ id: 3, title: "Stary", updated_at: 1 }] },
      save: { id: 9, title: "Plan", summary: "Zapisano." },
      open: { id: 3, title: "Stary", content: "stara treść" },
      export: { summary: "Zapisano plik.", path: "C:\\AETHER\\plan.md" },
    });
    const content = "# Plan\n\n<script>alert(1)</script>\n\n[zły](javascript:alert)\n\n## Drugi";
    fireEvent.change(await screen.findByLabelText("Treść Markdown"), { target: { value: content } });
    const preview = screen.getByTestId("markdown-preview");
    await waitFor(() => expect(preview).toHaveTextContent("<script>alert(1)</script>"));
    expect(preview.querySelector("script, a, img, iframe")).toBeNull();
    expect(within(preview).getByText("zły").closest("[title]")).toHaveAttribute("title", "Adres pominięty");
    expect(within(screen.getByRole("navigation", { name: "Spis treści" })).getAllByRole("button")).toHaveLength(2);

    // Opening another document keeps the unsaved one.
    await screen.findByRole("option", { name: "Stary" });
    type("Dokument", "3");
    await waitFor(() => expect(screen.getByLabelText("Treść Markdown")).toHaveValue("stara treść"));
    expect(run).toHaveBeenCalledWith("markdown-studio", "save", { title: "", content });
    await act(async () => undefined);
    press("Eksport .md");
    expect(await screen.findByText(/C:\\AETHER\\plan\.md/)).toBeInTheDocument();
  });
});
