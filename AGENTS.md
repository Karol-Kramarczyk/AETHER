# AGENTS.md — Zasady pracy dla agentów programistycznych w projekcie AETHER

Głównym źródłem prawdy o wymaganiach i wizji projektu jest [README.md](README.md).
Dokumenty pomocnicze nie mogą po cichu przeczyć ustaleniom w `README.md`.

## Zasady nadrzędne

1. **Przed każdą pracą sprawdź aktualny stan:**
   - Przeczytaj `README.md` oraz istotne dokumenty w `docs/ADR/`.
   - Sprawdź `git status`, aktualną gałąź oraz istniejący kod przed wprowadzaniem zmian.
   - Nie zakładaj, że moduł nie istnieje — nie twórz duplikatów.
2. **Rozróżniaj ustalenia od propozycji:**
   - Wymagania użytkownika z `README.md` są wiążące.
   - Szczegóły nierozstrzygnięte przedstawiaj jako propozycje techniczne z uzasadnieniem.
3. **Bezpieczeństwo i uprawnienia (R0–R4):**
   - Nie wykonuj dowolnych poleceń wygenerowanych przez model LLM.
   - Każde narzędzie musi przechodzić przez Tool Registry i Permission Manager.
   - AI nie może samodzielnie przyznawać sobie uprawnień ani obniżać poziomu ryzyka.
   - Lokalny backend nasłuchuje wyłącznie na `127.0.0.1` i wymaga uwierzytelniania.
   - Nie umieszczaj tokenów ani sekretów w kodzie frontendu, `VITE_*`, `localStorage`, logach ani repozytorium.
   - Nie traktuj samego CORS jako zabezpieczenia — wymagane są token, walidacja `Host` oraz ochrona przed CSRF.
4. **Środowisko i zasoby sprzętowe:**
   - Sprzęt docelowy: Windows 11 Pro, Ryzen 3 3200G, 16 GB RAM, GTX 1650 SUPER (4 GB VRAM).
   - Backend korzysta z dedykowanego środowiska `.venv` opartego na **Python 3.13 (64-bit)**. Nie modyfikuj ani nie usuwaj innych wersji Pythona w systemie.
   - W Windows PowerShell przy `ExecutionPolicy: Restricted` używaj `npm.cmd` oraz skryptów `.cmd`/`.bat` zamiast `.ps1`.
   - Nie uruchamiaj ciężkich modeli AI bez potrzeby; brak modelu nie może blokować startu rdzenia aplikacji.
5. **Jakość, testy i brak pozornej funkcjonalności:**
   - Nie oznaczaj funkcji jako gotowej, jeśli nie została zaimplementowana, uruchomiona i przetestowana.
   - Nie twórz atrap UI udających działające integracje.
   - Każda istotna zmiana wymaga uruchomienia testów (`pytest`, `vitest`, kontrola TypeScript, build).
   - Nie wykonuj destrukcyjnych operacji Git (`reset --hard`, `clean`), commitów ani pushów bez wyraźnej zgody użytkownika.
