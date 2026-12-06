# ADR-0002: Etap 3 — Lokalny AI Engine, adapter Ollama, routing poleceń i SQLite v3

- **Status:** Zaimplementowane w Etapie 3
- **Data:** 2026-12-06
- **Kontekst:** [README.md](../../README.md) (Sekcje 4.2, 12, 17, 20) oraz [ADR-0001](0001-stage1-runtime-and-backend.md)

## 1. Kontekst sprzętowy i założenia

Docelowa maszyna użytkownika to Windows 11 Pro, AMD Ryzen 3 3200G (4C/4T), 16 GB RAM, NVIDIA GTX 1650 SUPER (4 GB VRAM).

Wymagania nadrzędne z `README.md`:
- Tryb **local-first**: podstawowe działanie nie wymaga chmury ani płatnych API.
- Brak zainstalowanego runtime AI (np. Ollama) lub brak pobranego modelu nie może blokować uruchamiania aplikacji ani deterministycznych zadań systemowych.
- Jednocześnie ładowany jest najwyżej jeden lekki, skwantyzowany model, z jawnym raportowaniem budżetu VRAM.

## 2. Podjęte decyzje architektoniczne

1. **Wspólny kontrakt `AIProvider` (`backend/aether/ai/providers/base.py`):**
   - Zdefiniowano jednolity interfejs (`health_check`, `capabilities`, `list_models`, `generate`, `stream`, `close`) niezależny od konkretnego silnika, co umożliwia późniejsze dodanie alternatywnego runtime lokalnego lub opcjonalnego adaptera chmurowego.
2. **Adapter `OllamaProvider` ograniczony do pętli zwrotnej (`backend/aether/ai/providers/ollama.py`):**
   - Komunikuje się przez `httpx.AsyncClient` (przeniesiony z zależności `dev` do głównych zależności w `backend/pyproject.toml`, bez nowych pakietów zewnętrznych).
   - `validate_local_ollama_url` odrzuca adresy spoza `127.0.0.1` / `localhost` / `::1`, zapobiegając przypadkowemu wysyłaniu danych poza komputer.
   - Obsługuje zarówno generowanie pełne (`/api/chat`, `stream: false`), jak i strumieniowanie NDJSON (`/api/chat`, `stream: true`) oraz jawne mapowanie błędów (`ProviderUnavailableError`, `ModelNotFoundError`).
3. **Dobór modeli pod 4 GB VRAM i jawne licencje (`backend/aether/ai/routing/router.py`):**
   - `ModelRouter` weryfikuje dostępność skonfigurowanego modelu oraz porównuje rozmiar pliku z bezpiecznym budżetem VRAM (~82% wykrytego VRAM z `nvidia-smi` lub próg 3.4 GB), emitując ostrzeżenie przy ryzyku przeniesienia warstw do RAM CPU.
   - Kandydaci rekomendowani pod 4 GB VRAM (kwantyzacja Q4_K_M):
     - `qwen2.5:1.5b` (~1.0 GB, **Apache-2.0**) — najlżejszy, z permisywną licencją;
     - `qwen2.5:3b` (~1.9 GB, **Qwen Research License — niekomercyjna**) — domyślny kandydat do benchmarku języka polskiego;
     - `llama3.2:3b` (~2.0 GB, **Llama 3.2 Community License**) — alternatywa 3B.
4. **Centralny routing poleceń w backendzie (`backend/aether/api/commands.py`):**
   - Endpoint `POST /api/v1/commands/route` stanowi pojedyncze źródło prawdy: jeśli `TaskManager` rozpoznaje deterministyczne zadanie (np. „Uruchom diagnostykę systemu”), polecenie trafia do `task`; w przeciwnym razie, jeśli lokalny provider AI odpowiada, trafia do `chat`; gdy provider AI jest niedostępny, trafia do `task`, który uczciwie raportuje brak obsługi bez udawania AI.
   - Frontend (`App.tsx`) nie duplikuje listy poleceń planera.
5. **Atomowy zapis tur rozmowy i migracja SQLite v3 (`backend/aether/database/sqlite_store.py`, `backend/aether/ai/engine.py`):**
   - Migracja `v2 -> v3` bezpiecznie dodaje tabele `conversations` i `messages` bez naruszania `sessions`, `events`, `tasks` i `task_steps`.
   - `AIEngine.chat_stream` zapisuje wiadomość użytkownika i odpowiedź asystenta w SQLite dopiero po uzyskaniu kompletnej, niepustej odpowiedzi. Przerwanie strumienia (`AbortController`) lub błąd SSE (`event: error`) nie pozostawia osieroconych wiadomości ani w bazie, ani w stanie UI.
6. **Strumieniowanie SSE przez istniejący proxy Vite (`backend/aether/api/ai.py`):**
   - Endpoint `POST /api/v1/ai/chat/stream` zwraca `text/event-stream` (`event: meta`, `token`, `done`, `error`), dzięki czemu token autoryzacyjny nadal pozostaje wyłącznie po stronie procesu Node/Vite (bez `VITE_*` i bez tokenów w URL WebSocket).

## 3. Znane ograniczenia Etapu 3

- Na maszynie deweloperskiej usługa **Ollama** nie jest obecnie zainstalowana. Adapter `OllamaProvider`, strumieniowanie NDJSON/SSE, routing oraz obsługa błędów zostały przetestowane automatycznie przeciwko lokalnemu transportowi HTTP (`httpx.MockTransport`) oraz na żywo przeciwko backendowi i proxy Vite w trybie braku Ollamy; pełny benchmark z żywym procesem `ollama serve` wymaga ręcznej instalacji Ollamy i pobrania modelu (np. `ollama pull qwen2.5:1.5b` lub `ollama pull qwen2.5:3b`).
- W Etapie 3 model AI nie ma dostępu do narzędzi systemowych ani uprawnień R0–R4 (Etapy 4 i 5); prompt systemowy zabrania symulowania wykonania operacji na komputerze.
