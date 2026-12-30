import { fold } from "../../services/text";
import { SETTINGS_TABS, type SettingsTabId } from "./SettingsSidebar";

export interface SettingsEntry {
  tab: SettingsTabId;
  /** Exactly as shown on the tab, so that the option can be found there. */
  label: string;
  words: string;
}

const list = (tab: SettingsTabId, entries: Record<string, string>): SettingsEntry[] =>
  Object.entries(entries).map(([label, words]) => ({ tab, label, words }));

/** Tabs load on demand, so their options are listed here. A test compares the labels with the sources. */
export const SETTINGS_INDEX: SettingsEntry[] = [
  ...list("general", {
    "Autostart z Windows 11": "uruchamianie start logowanie zasobnik",
    Wygląd: "motyw kolor akcent blur rozmycie szkło glass matte mat gpu wydajność",
    "Tryb pływającej kuli": "orb okno odczepiony",
    "Zawsze na wierzchu": "orb okno",
    "Teraz odtwarzane pod Orbem": "orb widżet muzyka multimedia",
    "Oczy Orba": "orb mina twarz",
    "Dźwięki optycznego szkła": "dzwiek audio ui klik boop",
    "Auto-DND w pełnym ekranie": "gra fullscreen nie przeszkadzaj dnd",
    "Strona panelu Orba": "orb lewa prawa układ",
    "Pozycja pływającego Orba": "orb monitor reset",
    "Skrót paska Orba": "orb klawiatura ctrl alt",
    "Szybkie akcje schowka": "prywatność kopiowanie gemini",
    "Historia schowka": "prywatność kopiowanie",
    "Prywatny dziennik zgód schowka": "prywatność log r2",
    "Kopia danych": "backup eksport import",
    "Kill-Switch": "stop awaryjne zatrzymanie ctrl alt f9",
  }),
  ...list("ai", {
    "Połączenie z Gemini API": "klucz api google test",
    "Model Google Gemini": "ai model flash pro",
    "Styl odpowiedzi": "długość krótkie szczegółowe",
    "Persona odpowiedzi": "persona konkret nauczyciel senior dev minimal",
    "Co trafia do Google": "prywatność chmura dane",
    "Zużycie w tej sesji": "tokeny limit koszt",
  }),
  ...list("voice", {
    "Tryb głosowy": "głos mowa włącz",
    "Czytaj odpowiedzi na głos": "głos mowa auto",
    "Głos lektora": "głos prywatność xtts edge windows adam",
    "Szybkość mówienia": "głos tempo",
    Głośność: "głos cicho głośno",
    "Efekt głosu": "głos robot radio asystent",
    "Silniki głosu": "głos elevenlabs edge gemini tts klucz",
    "Lokalny klon (XTTS-v2 — offline)": "głos xtts klonowanie serwer cuda",
    "Mikrofon i rozmowa": "nagrywanie stt mowa",
    "Tryb uśpienia": "standby hej aether wybudzanie",
    "Inne sposoby wybudzania": "hej aether aether alias klaśnięcie wake word",
    "Wykryte urządzenia i silniki": "głos mikrofon głośnik diagnostyka",
  }),
  ...list("vision", {
    "Screen Vision — analiza ekranu": "ocr zrzut ekranu prywatność",
    "AetherSpace — przestrzeń AR": "kamera hologram",
    Kamera: "ar dłoń obraz",
    "Limit klatek": "fps wydajność gpu",
    "Hand Steering — sterowanie dłonią": "gesty kursor mysz",
  }),
  ...list("automation", {
    Sceny: "automatyzacja kroki",
    "Układy okien": "workspace okna",
    Rutyny: "harmonogram brief poranek",
    "Reguły aktywnego okna": "kontekst program",
    "Timery i przypomnienia": "minutnik czas",
  }),
  ...list("memory", {
    "Moje pliki": "foldery indeks ask-docs prywatność",
    "Pamięć lokalna AETHER": "wspomnienia fakty prywatność",
    "Pamięć Proceduralna": "playbook procedury",
  }),
  ...list("permissions", {
    "Obsługa komputera": "programy pliki okna",
    Zgody: "r0 r1 r2 r3 r4 ryzyko prywatność",
    "Automatyczna zgoda na R1": "ryzyko",
    "Sesja zaufana R2": "ryzyko zgoda czas",
  }),
  ...list("diagnostics", {
    "Użycie w ostatnich 14 dniach": "statystyki tokeny",
    Moduły: "stan zdrowie",
    "Backend AETHER": "wersja port baza",
  }),
];

/** Every typed word has to appear in the name, the hidden words or the name of the tab. */
export function searchSettings(query: string): SettingsEntry[] {
  const wanted = fold(query).split(/\s+/).filter(Boolean);
  if (wanted.length === 0) {
    return [];
  }
  const tabName = (id: SettingsTabId) => SETTINGS_TABS.find((tab) => tab.id === id)!.label;
  const rank = (entry: SettingsEntry) => (fold(entry.label).includes(wanted[0]) ? 0 : 1);
  return SETTINGS_INDEX.filter((entry) => {
    const text = fold(`${entry.label} ${entry.words} ${tabName(entry.tab)}`);
    return wanted.every((word) => text.includes(word));
  }).sort((a, b) => rank(a) - rank(b));
}
