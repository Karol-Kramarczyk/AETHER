# ADR-0008: Opcjonalny provider chmurowy Google AI Studio / Gemini API

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/config/secrets.py`, `backend/aether/config/logging_setup.py`, `backend/aether/ai/providers/gemini.py`, `backend/aether/ai/engine.py`, `backend/aether/api/ai.py`, `backend/aether/api/server.py`

## Kontekst
Zgodnie z sekcjami §3.3, §8.8, §10.7 oraz §12.3 `README.md`, AETHER jest asystentem **local-first**, ale dopuszcza opcjonalne podłączenie providera chmurowego przez wspólny interfejs `AIProvider`, gdy użytkownik świadomie go włączy i skonfiguruje własny klucz API (np. Google AI Studio / Gemini).

## Decyzje architektoniczne
1. **Bezpieczne przechowywanie kluczy API poza repozytorium i poza SQLite (`SecretStore`)**:
   - Moduł `backend/aether/config/secrets.py` korzysta z systemowego magazynu poświadczeń (`keyring`), gdy jest dostępny, albo z bezpiecznego pliku lokalnego w katalogu danych aplikacji (`settings.data_dir / "secrets" / "secrets.json"`) poza repozytorium z uprawnieniami `0o600` (POSIX).
   - Klucz API nigdy nie trafia do bazy SQLite, logów, odpowiedzi HTTP ani frontendu.
   - `logging_setup.py` rozszerzono o automatyczną redakcję kluczy Google (`AIza...`), nagłówka `x-goog-api-key` oraz parametrów `?key=`.
2. **Adapter `GeminiProvider` zgodny z kontraktem `AIProvider`**:
   - Implementuje `generate()`, `stream()` (SSE `?alt=sse`), `list_models()`, `health_check()`, `capabilities()` oraz `close()` wobec `https://generativelanguage.googleapis.com/v1beta`.
   - Klucz API jest przekazywany wyłącznie w nagłówku HTTP `x-goog-api-key` (nigdy w URL).
   - Błędy 401/403 (zły klucz), 429 (limit/quota), 404 (brak modelu), timeout i brak sieci są mapowane na czytelne polskie komunikaty bez wycieku sekretu.
3. **Domyślne wyłączenie i jawne informowanie o transmisji zewnętrznej**:
   - Chmura jest **domyślnie wyłączona** (`cloud_enabled=False`, `active_provider="ollama"`). Brak konfiguracji lub błędy chmury nie blokują lokalnej Ollamy ani deterministycznego planera.
   - W SQLite zapisywane są wyłącznie niesekretne preferencje (`ai.active_provider`, `ai.cloud.gemini.enabled`, `ai.cloud.gemini.model`).
   - Aktywacja `active_provider="gemini"` wymaga włączenia chmury i zapisanego klucza (w przeciwnym razie `POST /api/v1/ai/cloud/config` zwraca HTTP 400). Usunięcie klucza lub wyłączenie chmury natychmiast wraca do `ollama`.
   - Odpowiedzi `GET /api/v1/ai/status`, `POST /api/v1/ai/chat` i zdarzenia SSE `POST /api/v1/ai/chat/stream` zwracają jawne pola `provider`, `is_cloud` oraz `cloud_notice`, a routing LLM-first zachowuje pełną walidację Pydantic + `ToolRegistry` + `PermissionManager` (R0–R4).

## Konsekwencje
- Brak nowych wymaganych zależności zewnętrznych (opcjonalny `keyring` wykrywany dynamicznie, komunikacja przez istniejący `httpx`).
- Pełna wsteczna kompatybilność istniejących endpointów `/api/v1/ai/*`.
