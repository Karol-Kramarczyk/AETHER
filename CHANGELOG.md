# Changelog

Wszystkie istotne zmiany w projekcie **AETHER** są dokumentowane w tym pliku.
Format jest zgodny z [Keep a Changelog](https://keepachangelog.com/pl/1.1.0/) oraz [Semantic Versioning](https://semver.org/).

## [1.0.0] — 2026-12-31

### Najważniejsze możliwości wydania

- **Interfejs Smoked Optical Glass & Floating Orb (Tauri 2 + React 19):**
  - Bezramkowy, przeciągalny Floating Orb w zasobniku systemowym z trybem nocnym/sennym, automatycznym auto-DND w pełnoekranowych grach i aplikacjach oraz dwoma motywami (*Obsidian Glass* i bezblurowym *Obsidian Matte* dla 4 GB VRAM).
  - Kontekstowe paski Orba (głośność, timery, muzyka, stan zasobów), lekki rdzeń Core Basic (< 500 kB JS) z leniwym ładowaniem widoków.
  - Pełna dwujęzyczność **PL + EN** (wybór w Ustawieniach, instalatorze NSIS lub na podstawie języka Windows).
- **Bezpieczeństwo R0–R4 i prywatność Local-First:**
  - Każde narzędzie i rozszerzenie przechodzi przez Tool Registry oraz Permission Manager (`R0–R4`) z twardą blokadą `R4` dla okien wrażliwych i procesów systemowych Windows.
  - Lokalny backend nasłuchuje wyłącznie na `127.0.0.1` z uwierzytelnianiem tokenem sesyjnym w pamięci Rusta, walidacją `Host`/CSRF, pustym `localStorage`/`sessionStorage`, obowiązkowym maskowaniem sekretów (`redact_text`) oraz globalnym Kill-Switchem `Ctrl+Alt+F9`.
- **Głos „Hej AETHER” i dwustopniowy STT:**
  - Dwustopniowe lokalne rozpoznawanie mowy (`faster-whisper` CPU `int8`, zero `torch`): szybki profil wybudzania (`tiny` / `beam 1`, z automatycznym zapasem na `small`) oraz wielojęzyczny model `small` dla aktywnych komend, z przerywaniem w pół zdania (barge-in) i Echo Guardem.
  - Normalizator liczb, jednostek i skrótów przed syntezą mowy (PL + EN) z własną mapą wymowy (`voice.pronunciation_map`) oraz darmowy lokalny głos **Supertonic 3** (z zapasem Windows SAPI5 i opcjonalnym Gemini TTS / mostkiem XTTS-v2).
  - Spójne wyciszanie mikrofonu (WASAPI + AETHER) przez przycisk na pasku i Orbie, komendę `/mute` (`/wycisz`) oraz skrót `Ctrl+Shift+M` z opcjonalnym sygnałem dźwiękowym.
- **Operator Windows 11, osobowość „Protokół” i produktywność:**
  - Domyślna formalna osobowość `protocol`, własne instrukcje promptu (`ai.custom_instructions` + `%LOCALAPPDATA%\AETHER\custom_prompt.txt`, zawsze pod twardymi zasadami R0–R4) oraz 13 lokalnych narzędzi Windows 11 (programy, okna i układy wielomonitorowe, mikser audio, zasilanie, porty, ZIP, porządkowanie folderów, czyszczenie TEMP).
  - Timery i Pomodoro (`/timer`), Skarbiec Notatek z FTS5 (`/note`), Scratchpad (`/karteczka`), Color Picker & Linijka (`/pick`), HUD zasobów (`/hud`), meldunek dnia (`/briefing`) oraz Centrum Audytu (`/audit`) z **trwałym „Cofnij” w SQLite v14** (działającym także po restarcie aplikacji, z walidacją integralności i limitem 20 wpisów).
- **Sklep rozszerzeń `.aext`:**
  - 15 gotowych rozszerzeń (w tym 4 moduły **Ultra** odblokowywane za XP) z weryfikacją SHA-256, izolacją `sandbox_html` i instalacją pojedynczą lub zbiorczą.
