# ADR-0001: Fundament Etapu 1 — Backend FastAPI, izolacja na `127.0.0.1` i bezpieczna komunikacja frontend–backend

- **Status:** Zaakceptowane dla Etapu 1
- **Data:** 2026-12-06
- **Kontekst:** [README.md](../../README.md) (Sekcje 10.6, 13, 14, 17, 20, 22)

## 1. Kontekst i ograniczenia środowiskowe

Inspekcja środowiska Windows 11 wykazała:
- Zainstalowany **Python 3.13.17 (64-bit)** w `%LOCALAPPDATA%\Programs\Python\Python313\python.exe` (obok wcześniejszego Pythona 3.15.2 32-bit, którego nie należy modyfikować).
- **Node.js v26.13.1**, **npm 11.20.0** (`npm.cmd`, ponieważ `ExecutionPolicy` wynosi `Restricted`).
- **Edge WebView2** dostępny w systemie; brak zainstalowanego Rust/Cargo i MSVC Build Tools.
- Brak zainstalowanego runtime **Ollama** (Etap 1 nie zależy od AI).

## 2. Decyzje technologiczne (Etap 1)

1. **Backend:** Python 3.13.17 (64-bit) w izolowanym `.venv` (`backend/.venv`) z **FastAPI**, **Uvicorn**, **SQLite** (wbudowany `sqlite3` `3.50.4`) oraz **Pytest** + `httpx` do testów.
   - *Uzasadnienie:* 64-bitowy Python 3.13 zapewnia kompatybilność z przyszłymi pakietami (AI, OCR, automatyzacja Windows) i brak 32-bitowego limitu pamięci, a FastAPI daje silne typowanie (Pydantic) i jawne kontrakty API.
2. **Frontend:** **React + TypeScript + Vite + Tailwind CSS + Vitest** w `apps/desktop/`.
   - *Uzasadnienie:* Tailwind CSS ma zerowy narzut runtime CSS-in-JS (oszczędność CPU/RAM), a Vitest współdzieli konfigurację z Vite.
3. **Desktop Runtime:** W Etapie 1 nie dodajemy jeszcze `src-tauri/` (brak Rust/MSVC), ale interfejs komunikacji klienta (`src/services/apiClient.ts`) jest odizolowany od konkretnego transportu, dzięki czemu późniejsze podpięcie Tauri 2 IPC nie wymaga przebudowy UI ani backendu.

## 3. Architektura bezpieczeństwa komunikacji lokalnej

Wymagania z `README.md` §10.6 oraz dodatkowe wymagania Etapu 1:
- Backend nasłuchuje **wyłącznie na `127.0.0.1`** (konfiguracja waliduje adres i odrzuca inne hosty, np. `0.0.0.0`).
- Przy starcie backend wymaga kryptograficznie losowego tokenu sesyjnego (`AETHER_SESSION_TOKEN` przekazany przez zaufany proces uruchamiający lub generowany przez `secrets.token_urlsafe(32)`).
- Wszystkie chronione endpointy (`/api/v1/*`) weryfikują nagłówek `Authorization: Bearer <token>` metodą odporną na ataki czasowe (`hmac.compare_digest`).
- **Brak sekretów w kodzie przeglądarki:** Token **nigdy** nie trafia do zmiennych `VITE_*`, kodu JS/TS przeglądarki, `localStorage` ani `sessionStorage`.
- **Lokalny proxy deweloperski w procesie Node (Vite):**
  - Proces Vite nasłuchuje wyłącznie na `127.0.0.1` (`server.host = '127.0.0.1'`).
  - Kod konfiguracyjny `vite.config.ts` (wykonywany wyłącznie w procesie Node.js, niedołączany do bundla klienta) odczytuje token sesyjny ze zmiennej środowiskowej procesu (`AETHER_SESSION_TOKEN`) i wstrzykuje nagłówek `Authorization: Bearer <token>` przy przekazywaniu żądań `/api/*` do backendu.
  - Aby zapobiec wykorzystaniu proxy Vite przez inne strony otwarte w przeglądarce (CSRF / cross-origin fetch na `127.0.0.1:5173`), proxy weryfikuje nagłówki `Origin`, `Referer` oraz `Sec-Fetch-Site` (dopuszcza wyłącznie własny origin serwera dev) oraz wymaga własnego nagłówka `X-Aether-UI: 1` (który w przeglądarce wymusza preflight CORS).
- **Walidacja po stronie backendu FastAPI:**
  - CORS nie jest traktowany jako uwierzytelnianie.
  - Middleware waliduje nagłówek `Host` (dozwolone wyłącznie `127.0.0.1:<port>` i `localhost:<port>`, ochrona przed DNS rebinding).
  - Jeśli w żądaniu obecny jest nagłówek `Origin`, middleware sprawdza, czy znajduje się on na jawnej liście dozwolonych lokalnych adresów UI (bez wildcardów `*`).
- **Logowanie:** Filtr logów automatycznie maskuje tokeny Bearer, hasła i klucze API przed zapisem do stdout lub plików logów.

## 4. Znane ograniczenia mechanizmu Etapu 1 i plan docelowy

1. **Tryb deweloperski (Node/Vite proxy):**
   - Proxy Vite służy wyłącznie do pracy deweloperskiej. W wersji produkcyjnej z **Tauri 2** (przyszły etap) serwerem pośredniczącym będzie natywny proces Rust, komunikujący się z UI przez Tauri IPC i trzymający token wyłącznie w pamięci procesu rodzimego.
   - W samym trybie dev inny lokalny program uruchomiony z uprawnieniami tego samego użytkownika Windows może wykonać żądanie bezpośrednio do `127.0.0.1:5173` z pominięciem mechanizmów przeglądarkowych (fałszując nagłówki `Origin`/`Sec-Fetch-Site`). Pełna izolacja proces–proces wymaga natywnego hosta Tauri 2 (np. komunikacji przez nazwany potok / losowy port z sekretem trzymanym wyłącznie w procesie rodzica bez proxy HTTP dla stron WWW).
2. **Baza danych SQLite:**
   - W Etapie 1 baza przechowywana jest w lokalnym katalogu danych użytkownika (`%LOCALAPPDATA%\AETHER\data\aether.db`, konfigurowalnym przez `AETHER_DATA_DIR` do celów testowych). Baza nie przechowuje sekretów ani haseł.
