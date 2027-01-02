import { ENABLE_AETHER_SPACE } from "../../config/features";
import { t } from "../../services/i18n";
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
    "Język aplikacji": "language english polski angielski tłumaczenie",
    "Autostart z Windows 11": "uruchamianie start logowanie zasobnik napraw rejestr",
    Wygląd: "motyw kolor akcent blur rozmycie szkło glass matte mat gpu wydajność",
    "Tryb pływającej kuli": "orb okno odczepiony",
    "Zawsze na wierzchu": "orb okno",
    "Teraz odtwarzane pod Orbem": "orb widżet muzyka multimedia",
    "Kontekstowe paski Orba": "orb głośność timer muzyka telemetria pasek wysuwany smart dismiss",
    "Napisy przy Orbie podczas mówienia": "orb tts mowa napisy live captions dymek",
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
    "O aplikacji": "wersja aktualizacje update github instalator wydanie",
  }),
  ...list("ai", {
    "Połączenie z Gemini API": "klucz api google test",
    "Model Google Gemini": "ai model flash pro",
    Osobowość: "protokół protocol sztywny formalny rzeczowy standardowy ton styl persona",
    "Styl odpowiedzi": "długość krótkie szczegółowe",
    "Dodatkowe instrukcje systemowe": "prompt własny system plik custom",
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
    Wymowa: "tts liczby skróty słownie normalizacja mapa dźwięk mikrofon",
    "Charakter głosu": "głos efekt robot radio asystent aether ai naturalny syntetyczny",
    "Silniki głosu": "głos elevenlabs edge gemini tts klucz",
    "Lokalny klon (XTTS-v2 — offline)": "głos xtts klonowanie serwer cuda",
    "Rozpoznawanie mowy": "stt whisper język polski angielski auto detekcja model pobierz mikrofon",
    Mikrofon: "urządzenie poziom sygnału miernik vu test",
    "Mikrofon i rozmowa": "nagrywanie stt mowa",
    "Tryb uśpienia": "standby hej hey aether wybudzanie wake word alias czułość test",
    "Inne sposoby wybudzania": "klaśnięcie klaskanie",
    "Wykryte urządzenia i silniki": "głos mikrofon głośnik diagnostyka",
  }),
  ...list("vision", {
    "Screen Vision — analiza ekranu": "ocr zrzut ekranu prywatność",
    ...(ENABLE_AETHER_SPACE
      ? {
          "AetherSpace — przestrzeń AR": "kamera hologram",
          Kamera: "ar dłoń obraz",
          "Limit klatek": "fps wydajność gpu",
        }
      : {}),
    "Hand Steering — sterowanie dłonią": "gesty kursor mysz",
  }),
  ...list("automation", {
    Sceny: "automatyzacja kroki",
    "Skróty globalne": "klawiatura mikrofon scena schowek ctrl shift alt m f8",
    "Lokalne strażniki": "watcher zasoby cpu ram gpu dysk temperatura przerwa proces",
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
    "Centrum Audytu": "historia narzędzia blokady r4 cofnij sekrety",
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
  const rank = (entry: SettingsEntry) => (fold(`${entry.label} ${t(entry.label)}`).includes(wanted[0]) ? 0 : 1);
  return SETTINGS_INDEX.filter((entry) => {
    const text = fold(`${entry.label} ${t(entry.label)} ${entry.words} ${tabName(entry.tab)} ${t(tabName(entry.tab))}`);
    return wanted.every((word) => text.includes(word));
  }).sort((a, b) => rank(a) - rank(b));
}
