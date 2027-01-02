import { ENABLE_AETHER_SPACE } from "../config/features";
import { getLanguage, t } from "../services/i18n";
import { instantAnswers } from "../services/instantAnswer";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { AetherTransport } from "../services/apiClient";
import { errorText } from "../services/errors";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { suggestSlash } from "../services/slashCommands";
import { fold } from "../services/text";
import type {
  AppView,
  ConversationResponse,
  PlaybookItem,
  PluginRecord,
  Scene,
  SearchKind,
  SearchResult,
  TaskRecord,
  Workspace,
} from "../types/system";
import { ClipboardHistoryList } from "./ClipboardHistoryList";
import { ColorSwatch } from "./InstantAnswers";
import { PluginPanel } from "./plugins/PluginPanel";
import { SETTINGS_TABS, type SettingsTabId } from "./settings/SettingsSidebar";
import { SECONDARY_BUTTON } from "./settings/ui";

const RoutinesPanel = lazy(async () => ({ default: (await import("./RoutinesPanel")).RoutinesPanel }));

const SEARCH_DELAY_MS = 200;
const MIN_SEARCH_CHARS = 2;
const PER_GROUP = 6;

const SEARCH_GROUPS: Record<SearchKind, string> = {
  conversation: "Rozmowy",
  note: "Notatki",
  flashcard: "Fiszki",
  clipboard: "Schowek",
  document: "Moje pliki",
};

export type PaletteView =
  | { kind: "search" }
  | { kind: "clipboard" }
  | { kind: "routines"; id?: string }
  | { kind: "plugin"; id: string; tool?: string; query?: string };

interface PaletteItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  keywords?: string;
  /** Color of a small sample before the label. */
  swatch?: string;
  /** Stays in the palette after running, e.g. when it opens a plugin. */
  keepOpen?: boolean;
  run: () => Promise<unknown> | unknown;
}

export interface CommandPaletteProps {
  transport: AetherTransport;
  initialView?: PaletteView;
  /** A reply or a task is running, so another command would be refused. */
  busy: boolean;
  onClose: () => void;
  onNavigate: (view: AppView) => void;
  onOpenSettings: (tab: SettingsTabId) => void;
  onOpenHistory: () => void;
  onNewConversation: () => void;
  onOpenConversation: (conversation: ConversationResponse) => void;
  onSearchMemory: (query: string) => void;
  onCaptureRegion?: () => void;
  /** Present when the CFOP trainer extension is installed and on. */
  onOpenTrainer?: () => void;
  onOpenSentinel?: () => void;
  onOpenPageWatcher?: () => void;
  onTask: (task: TaskRecord) => void;
  /** Ordinary text or a "/" command. */
  onSubmitCommand: (command: string) => void;
  onSpeak?: (text: string) => void;
  /** Copies the result of a calculation or a conversion and confirms it by the Orb. */
  onCopyAnswer?: (value: string) => Promise<void>;
}

interface Found {
  query: string;
  items: PaletteItem[];
}

export function CommandPalette({
  transport,
  initialView = { kind: "search" },
  busy,
  onClose,
  onNavigate,
  onOpenSettings,
  onOpenHistory,
  onNewConversation,
  onOpenConversation,
  onSearchMemory,
  onCaptureRegion,
  onOpenTrainer,
  onOpenSentinel,
  onOpenPageWatcher,
  onTask,
  onSubmitCommand,
  onSpeak,
  onCopyAnswer,
}: CommandPaletteProps) {
  const [view, setView] = useState<PaletteView>(initialView);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [plugins, setPlugins] = useState<PluginRecord[] | null>(null);
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [playbooks, setPlaybooks] = useState<PlaybookItem[]>([]);
  const [found, setFound] = useState<Found>({ query: "", items: [] });
  const listRef = useRef<HTMLUListElement | null>(null);
  const previousFocusRef = useRef<Element | null>(null);

  useEffect(() => {
    previousFocusRef.current = document.activeElement;
    return () => {
      if (previousFocusRef.current instanceof HTMLElement) {
        previousFocusRef.current.focus();
      }
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const load = <T,>(request: Promise<T> | undefined, apply: (value: T) => void, missing?: () => void) =>
      request?.then(
        (value) => !cancelled && apply(value),
        () => !cancelled && missing?.()
      );
    void load(transport.listPlugins(), (data) => setPlugins(data.plugins), () => setPlugins([]));
    void load(transport.getScenes?.(), setScenes);
    void load(transport.getWorkspaces?.(), setWorkspaces);
    void load(transport.getPlaybooks?.(), (data) => setPlaybooks(data.playbooks));
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const enabled = useMemo(() => (plugins ?? []).filter((plugin) => plugin.enabled), [plugins]);
  const text = query.trim();
  const slash = query.startsWith("/");

  /** What Enter does with a result of the deep search. */
  const openResult = (item: SearchResult): Pick<PaletteItem, "keepOpen" | "run"> => {
    switch (item.kind) {
      case "conversation":
        return { run: async () => onOpenConversation(await transport.openConversation!(item.id)) };
      case "note":
        return { keepOpen: true, run: () => setView({ kind: "plugin", id: "notes-quickpad", query: text }) };
      case "flashcard":
        return { keepOpen: true, run: () => setView({ kind: "plugin", id: "flashcard-deck", query: text }) };
      case "clipboard":
        return { run: () => transport.copyFromClipboardHistory!(item.id) };
      case "document":
        return { run: () => navigator.clipboard.writeText(`${item.path}:${item.line}`) };
    }
  };

  // Conversations, notes, flashcards, the clipboard, files and memory are searched in the backend.
  useEffect(() => {
    if (slash || text.length < MIN_SEARCH_CHARS) {
      setFound({ query: "", items: [] });
      return;
    }
    let stale = false;
    const timer = window.setTimeout(async () => {
      const quiet = <T,>(request: Promise<T> | undefined) => request?.catch(() => null) ?? Promise.resolve(null);
      const [results, memories] = await Promise.all([
        quiet(transport.searchEverything?.(text)),
        quiet(transport.listMemories(undefined, text)),
      ]);
      if (stale) {
        return;
      }
      setFound({
        query: text,
        items: [
          ...(results ?? []).map((item) => ({
            id: `${item.kind}-${item.id}`,
            group: SEARCH_GROUPS[item.kind],
            label: item.title,
            hint: item.kind === "document" ? `kopiuj plik:linia · ${item.detail}` : item.detail,
            ...openResult(item),
          })),
          ...(memories?.entries ?? []).slice(0, PER_GROUP).map((item) => ({
            id: `memory-${item.id}`,
            group: "Pamięć",
            label: item.title,
            hint: item.content.slice(0, 60),
            run: () => onSearchMemory(text),
          })),
        ],
      });
    }, SEARCH_DELAY_MS);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
    // Callbacks from the parent change on every render and must not restart the search.
  }, [slash, text, transport]);

  const fixedItems: PaletteItem[] = [
    ...(ENABLE_AETHER_SPACE
      ? [{ id: "space", group: "Przejdź do", label: "AetherSpace", keywords: "ar przestrzen kamera", run: () => onNavigate("aetherspace") }]
      : []),
    { id: "assistant", group: "Przejdź do", label: "Czat", keywords: "asystent assistant glowny panel", run: () => onNavigate("assistant") },
    { id: "plugins", group: "Przejdź do", label: "Wtyczki", keywords: "plugins rozszerzenia", run: () => onNavigate("plugins") },
    { id: "activity", group: "Przejdź do", label: "Historia zadań", keywords: "activity aktywnosc zdarzenia bezpieczenstwa", run: () => onNavigate("activity") },
    ...(transport.listConversations
      ? [{ id: "history", group: "Przejdź do", label: "Historia rozmów", keywords: "rozmowy czat", run: onOpenHistory }]
      : []),
    { id: "new", group: "Akcje", label: "Nowa rozmowa", keywords: "new czat wyczysc", run: onNewConversation },
    { id: "pick", group: "Akcje", label: "Color Picker & Linijka", hint: "/pick", keywords: "kolor hex rgb hsl piksel linijka", run: () => onSubmitCommand("/pick") },
    { id: "note", group: "Akcje", label: "Szybka karteczka (Scratchpad)", hint: "/karteczka", keywords: "notatka karteczka scratchpad", run: () => onSubmitCommand("/karteczka") },
    { id: "vault", group: "Przejdź do", label: "Skarbiec Notatek", hint: "/note", keywords: "notatki vault snippet kod checklista", run: () => onNavigate("vault") },
    { id: "hud", group: "Przejdź do", label: "HUD systemu", hint: "/hud", keywords: "procesor cpu ram gpu porty procesy timery", run: () => onNavigate("hud") },
    { id: "audit", group: "Przejdź do", label: "Centrum Audytu", hint: "/audit", keywords: "bezpieczenstwo historia narzedzia r4 cofnij", run: () => onNavigate("audit") },
    { id: "brief", group: "Akcje", label: "Szybki raport", hint: "/brief", keywords: "raport dnia sesji", run: () => onSubmitCommand("/brief") },
    ...(transport.getRoutines
      ? [{ id: "routines", group: "Akcje", label: "Rutyny", hint: "/routine", keywords: "harmonogram brief poranek wieczor powitanie", keepOpen: true, run: () => setView({ kind: "routines" }) }]
      : []),
    ...(transport.copyRegionText
      ? [{ id: "ocr", group: "Akcje", label: "Kopiuj tekst z ekranu", hint: "/ocr", keywords: "ocr tesseract obszar", run: () => onSubmitCommand("/ocr") }]
      : []),
    ...(transport.startVoiceNote
      ? [{ id: "voice-note", group: "Akcje", label: "Notatka głosowa", hint: "/voice-note", keywords: "nagraj dyktuj mikrofon", run: () => onSubmitCommand("/voice-note") }]
      : []),
    ...(enabled.some((plugin) => plugin.id === "flashcard-deck")
      ? [{ id: "study", group: "Akcje", label: "Powtórz fiszki", hint: "Znowu / Trudne / Dobrze / Łatwo", keywords: "nauka powtorka talia", keepOpen: true, run: () => setView({ kind: "plugin", id: "flashcard-deck", tool: "study" }) }]
      : []),
    ...(onOpenTrainer
      ? [{ id: "cfop-trainer", group: "Akcje", label: "Trener kostki (CFOP)", keywords: "rubik cube 3x3 stoper scramble ll speedcubing", run: onOpenTrainer }]
      : []),
    ...(onOpenSentinel
      ? [{ id: "room-sentinel", group: "Akcje", label: "Strażnik Korytarza", keywords: "room sentinel kamera telefon monitoring ktos idzie alert", run: onOpenSentinel }]
      : []),
    ...(onOpenPageWatcher
      ? [{ id: "page-watcher", group: "Akcje", label: "Strażnik Stron", keywords: "page watcher sklep produkt dostepnosc cena shopify ntfy alert", run: onOpenPageWatcher }]
      : []),
    ...(onCaptureRegion
      ? [{ id: "region", group: "Akcje", label: "Zaznacz obszar ekranu", hint: "OCR lub Gemini (R2)", keywords: "wycinek zrzut screenshot ocr", run: onCaptureRegion }]
      : []),
    ...(transport.getClipboardHistory
      ? [{ id: "clip", group: "Akcje", label: "Historia schowka", hint: "/clip", keywords: "clipboard kopiuj", keepOpen: true, run: () => setView({ kind: "clipboard" }) }]
      : []),
    ...enabled.map((plugin) => ({
      id: `plugin-${plugin.id}`,
      group: "Wtyczki",
      label: plugin.name,
      hint: plugin.id,
      keywords: `${plugin.id} ${plugin.description} ${plugin.tools.flatMap((tool) => [tool.title, ...(tool.examples ?? [])]).join(" ")}`,
      keepOpen: true,
      run: () => setView({ kind: "plugin", id: plugin.id }),
    })),
    ...scenes.map((scene) => ({
      id: `scene-${scene.id}`,
      group: "Sceny",
      label: scene.name,
      keywords: "scena uruchom",
      run: async () => onTask(await transport.runScene!(scene.id)),
    })),
    ...workspaces.map((item) => ({
      id: `workspace-${item.id}`,
      group: "Układy okien",
      label: item.name,
      hint: item.programs.join(", "),
      keywords: "uklad okna workspace",
      run: async () => onTask(await transport.runWorkspace!(item.id)),
    })),
    ...SETTINGS_TABS.map((tab) => ({
      id: `settings-${tab.id}`,
      group: "Ustawienia",
      label: `Ustawienia → ${tab.label}`,
      keywords: `ustawienia ${tab.description}`,
      run: () => onOpenSettings(tab.id),
    })),
  ];
  // These would flood the list before anything is typed.
  const searchOnlyItems: PaletteItem[] = [
    ...playbooks.map((item) => ({
      id: `playbook-${item.id}`,
      group: "Playbooki",
      label: item.trigger_pattern,
      hint: `${item.steps.length} kroków`,
      keywords: item.steps.join(" "),
      run: () => onOpenSettings("memory"),
    })),
  ];

  let items: PaletteItem[];
  if (slash) {
    const context = { scenes: [...scenes, ...workspaces].map((item) => item.name), plugins: enabled };
    items = suggestSlash(query, context).map((item) => ({
      id: item.value,
      group: "Komendy",
      label: item.value,
      hint: item.hint,
      keepOpen: !item.complete,
      run: () => (item.complete ? onSubmitCommand(item.value) : setQuery(`${item.value} `)),
    }));
    if (items.length === 0) {
      items = [{ id: "slash", group: "Komendy", label: text, hint: "Enter uruchamia", run: () => onSubmitCommand(text) }];
    }
  } else if (!text) {
    items = fixedItems;
  } else {
    const words = fold(text).split(" ");
    const score = (item: PaletteItem) => {
      const label = fold(t(item.label));
      return label.startsWith(words[0]) ? 0 : label.includes(words[0]) ? 1 : 2;
    };
    const counts = new Map<string, number>();
    const matching = [...fixedItems, ...searchOnlyItems]
      .filter((item) => {
        const haystack = fold(`${item.label} ${t(item.label)} ${item.hint ?? ""} ${item.keywords ?? ""}`);
        return words.every((word) => haystack.includes(word));
      })
      .sort((a, b) => score(a) - score(b))
      .filter((item) => {
        const count = (counts.get(item.group) ?? 0) + 1;
        counts.set(item.group, count);
        return count <= PER_GROUP;
      });
    items = [...matching, ...(found.query === text ? found.items : [])];
    // Groups stay together, in the order of their best match.
    const order = [...new Set(items.map((item) => item.group))];
    items = order.flatMap((group) => items.filter((item) => item.group === group));
    if (onCopyAnswer) {
      const answers = instantAnswers(text, getLanguage()).map(({ id, value, hint, swatch }, position) => ({
        id: `answer-${id}`,
        group: "Wynik",
        label: value,
        hint: position === 0 ? `Enter kopiuje · ${hint}` : hint,
        swatch,
        run: () => onCopyAnswer(value),
      }));
      items.unshift(...answers);
    }
    items.push({
      id: "ask",
      group: "Zapytaj",
      label: `Wyślij do AETHER: „${text}”`,
      run: () => onSubmitCommand(text),
    });
  }
  const selected = Math.min(index, items.length - 1);

  useEffect(() => setIndex(0), [query]);
  useEffect(() => {
    listRef.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest" });
  }, [selected]);

  const choose = async (item: PaletteItem) => {
    setError(null);
    try {
      await item.run();
      if (!item.keepOpen) {
        onClose();
      }
    } catch (err) {
      setError(errorText(err, "Nie udało się wykonać tej akcji."));
    }
  };

  const back = useCallback(() => {
    setView({ kind: "search" });
    setQuery("");
  }, []);

  useEscapeLayer(true, ESC.palette, view.kind === "search" ? onClose : back);

  const onInputKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setIndex((selected + step + items.length) % items.length);
    } else if (e.key === "Enter" && items[selected]) {
      e.preventDefault();
      void choose(items[selected]);
    } else if (e.key === "Tab" && slash && items[selected]?.group === "Komendy") {
      e.preventDefault();
      setQuery(`${items[selected].label} `);
    }
  };

  const plugin = view.kind === "plugin" ? plugins?.find((item) => item.id === view.id) : undefined;

  return (
    <div
      className="aether-scrim fixed inset-0 z-50 flex items-start justify-center px-4 pt-[10vh]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Paleta poleceń"
        data-testid="command-palette"
        className="aether-settings aether-float aether-panel-enter flex max-h-[76vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl text-xs text-fg"
      >
        {view.kind === "search" ? (
          <>
            <input
              autoFocus
              type="text"
              role="combobox"
              aria-expanded="true"
              aria-controls="palette-list"
              aria-activedescendant={items[selected] ? `palette-${items[selected].id}` : undefined}
              aria-label="Szukaj i uruchamiaj"
              data-testid="palette-input"
              placeholder="Szukaj lub wpisz /…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={onInputKeyDown}
              className="w-full border-b border-edge bg-transparent px-5 py-4 text-sm placeholder:text-muted focus:outline-none"
            />
            <ul ref={listRef} id="palette-list" role="listbox" aria-label="Wyniki" className="min-h-0 overflow-y-auto p-2">
              {items.map((item, position) => (
                <li key={item.id} role="presentation">
                  {item.group !== items[position - 1]?.group && (
                    <p className="px-3 pt-2.5 pb-1 text-[11px] text-muted">{item.group}</p>
                  )}
                  <button
                    type="button"
                    role="option"
                    id={`palette-${item.id}`}
                    aria-selected={position === selected}
                    tabIndex={-1}
                    onMouseMove={() => setIndex(position)}
                    onClick={() => void choose(item)}
                    className={`flex w-full items-baseline justify-between gap-4 rounded-lg px-3 py-2 text-left ${
                      position === selected ? "bg-accent/30" : ""
                    }`}
                  >
                    <span className={`min-w-0 truncate ${item.id.startsWith("answer-") ? "font-mono text-sm" : ""}`}>
                      {item.swatch && (
                        <span className="mr-2 inline-flex align-middle">
                          <ColorSwatch color={item.swatch} />
                        </span>
                      )}
                      {item.label}
                    </span>
                    {item.hint && <span className="max-w-[45%] shrink-0 truncate text-muted">{item.hint}</span>}
                  </button>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <div className="min-h-0 space-y-4 overflow-y-auto p-5">
            <button type="button" onClick={back} className={SECONDARY_BUTTON}>
              ← Wróć do wyszukiwania
            </button>
            {view.kind === "routines" && (
              <Suspense fallback={<p role="status">Wczytuję…</p>}>
                <RoutinesPanel transport={transport} openId={view.id} onSpeak={onSpeak} />
              </Suspense>
            )}
            {view.kind === "clipboard" && (
              <ClipboardHistoryList
                transport={transport}
                onTask={(task) => {
                  onTask(task);
                  onClose();
                }}
                onOpenSettings={() => {
                  onOpenSettings("general");
                  onClose();
                }}
              />
            )}
            {view.kind === "plugin" &&
              plugins !== null &&
              (plugin?.enabled ? (
                <PluginPanel
                  plugin={plugin}
                  transport={transport}
                  tool={view.tool}
                  query={view.query}
                  onTask={(task) => {
                    onTask(task);
                    onClose();
                  }}
                />
              ) : (
                <div className="space-y-3" role="alert">
                  <p>
                    {plugin
                      ? `Wtyczka „${plugin.name}” jest wyłączona.`
                      : `Nie ma wtyczki „${view.id}”.`}
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      onOpenSettings("plugins");
                      onClose();
                    }}
                    className={SECONDARY_BUTTON}
                  >
                    Otwórz Wtyczki
                  </button>
                </div>
              ))}
          </div>
        )}
        {(error || (busy && view.kind === "search")) && (
          <p
            role={error ? "alert" : "status"}
            className={`border-t border-edge px-5 py-2.5 ${error ? "text-danger-text" : "text-muted"}`}
          >
            {error ?? "Trwa poprzednie polecenie. Kolejne uruchomisz, gdy się skończy."}
          </p>
        )}
      </div>
    </div>
  );
}
