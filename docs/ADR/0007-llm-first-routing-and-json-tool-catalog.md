# ADR-0007: Routing LLM-first z ustrukturyzowanym katalogiem narzędzi JSON

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/tools/models.py`, `backend/aether/tools/registry.py`, `backend/aether/tools/builtin.py`, `backend/aether/tools/windows_control.py`, `backend/aether/ai/intent.py`, `backend/aether/ai/engine.py`, `backend/aether/ai/routing/router.py`, `backend/aether/api/commands.py`, `backend/aether/api/tasks.py`, `backend/aether/api/permissions.py`

## Kontekst
W Etapie 7 (ADR-0006) routing działał w kolejności deterministyczno-hybrydowej: `RuleBasedTaskPlanner` miał pierwszeństwo, a lokalny LLM był uruchamiany dopiero dla nierozpoznanych wyrażeń i otrzymywał jedynie spłaszczoną listę tekstową narzędzi. Takie podejście ograniczało rozumienie potocznych polskich poleceń i planowania wieloetapowego, a także mogło przesłaniać interpretację kontekstową modelu.

## Decyzje architektoniczne
1. **Ustrukturyzowany katalog narzędzi JSON w `ToolRegistry`**:
   - `ToolSpec` został rozszerzony (wstecznie kompatybilnie) o `short_description` oraz potoczne polskie `examples`.
   - `ToolRegistry.build_tool_catalog(...)` i `ToolRegistry.export_tool_catalog_json(...)` generują dla każdego narzędzia obiekt JSON zawierający: `name`, `short_description`, `examples`, `args_schema` (z `spec.args_model.model_json_schema()`) oraz informacyjny `risk_level`.
   - Katalog przekazywany do LLM domyślnie wyklucza narzędzia krytyczne `R4` oraz narzędzia niedostępne w bieżącym kontekście.
   - Dodano uwierzytelniony endpoint `GET /api/v1/tools/catalog` (obok wstecznie kompatybilnego `GET /api/v1/tools`).
2. **Prawdziwy routing LLM-first (`POST /api/v1/commands/route` + `POST /api/v1/tasks`)**:
   - Gdy dostawca AI (np. Ollama) jest dostępny, **wszystkie polecenia użytkownika trafiają najpierw do LLM** wraz z ustrukturyzowanym katalogiem narzędzi JSON (`num_ctx=3072`, `temperature=0.0`, `format="json"`).
   - Model zwraca decyzję JSON: pojedyncze narzędzie (`intent: "tool"`), plan wieloetapowy (`intent: "plan"`, maks. 6 kroków z sekwencyjnym `depends_on`), albo zwykły czat (`intent: "chat"`).
   - `POST /api/v1/tasks` konsumuje zwalidowany plan z krótkiego cache (TTL 60 s) przed sięgnięciem do planera deterministycznego.
3. **Ścisłe granice bezpieczeństwa R0–R4 i bezpieczny fallback**:
   - Każda propozycja narzędzia z LLM przechodzi przez `evaluate_llm_intent`: weryfikację istnienia w `ToolRegistry`, blokadę `R4`, odrzucenie prób zmiany/obniżenia `risk_level` lub przekazania flag omijających uprawnienia (`bypass_approval`, `auto_approve` itd.), ścisłą walidację Pydantic (`extra="forbid"`) oraz walidację zakresu (`scope_validator`).
   - Wykonanie każdego kroku nadal przechodzi pełną kontrolę `PermissionManager` (R0–R4, jednorazowe zgody, sesja zaufana, jednorazowy token zdolności) i niezależną weryfikację wyniku w `ToolRegistry`.
   - Gdy Ollama jest niedostępna, wystąpi timeout/błąd HTTP albo model zwróci niepoprawny JSON, router bezpiecznie spada do deterministycznego `RuleBasedTaskPlanner` (`source: "deterministic_fallback"`), lub do czatu/uczciwego komunikatu offline (`offline_fallback`).

## Konsekwencje
- Pełna wsteczna kompatybilność kontraktu `/api/v1/commands/route` (`route`, `source`, `reason`, `tool_name` + opcjonalne `tool_names`, `step_count`, `rejected_tool`).
- Brak nowych zależności zewnętrznych; pełna izolacja `127.0.0.1` i brak możliwości obejścia uprawnień przez LLM.

## Aktualizacja optymalizacyjna (4 GB VRAM / `qwen2.5:3b`)
- Dodano osobny, ultrakompaktowy katalog narzędzi dla promptu routera (`ToolRegistry.build_router_tool_catalog` / `export_router_tool_catalog_json`: wyłącznie `name`, jednozdaniowy opis `desc`, minimalne `args` i 1–2 potoczne przykłady) oraz 4 krótkie przykłady few-shot JSON (3 narzędzia + 1 czat), zmniejszając prompt z ~10,6 KB do ~4,5 KB.
- Dostrojono wywołanie routera w Ollamie pod GTX 1650 SUPER (4 GB VRAM): `format="json"`, `temperature=0.0`, `num_ctx=2048`, `num_predict=160`, `keep_alive="15m"`, usunięto nadmiarowe odpytywania `/api/tags` oraz dodano 60-sekundowy cache dla sondy `nvidia-smi`.
- Jednoznaczne gotowe polecenia (przyciski przykładów i jawna składnia) obsługiwane są szybkim fast-pathem bez wywołania LLM, a dla potocznych fraz (np. „włącz notatnik”, „ile mam ramu i jaki procek?”, „sprawdź status gita w repozytorium”) dodano bezpieczną normalizację oraz deterministyczny fallback również wtedy, gdy mały model zwróci `chat` lub błędny JSON — bez osłabiania walidacji Pydantic, `ToolRegistry` i `PermissionManager` (R0–R4).
- Dodano lokalną telemetrię czasu routingu (ms, ścieżka `llm_router` / `deterministic_fallback` / `chat`, wybrane narzędzie) w logach backendu (`aether.ai.routing`) z automatycznym maskowaniem sekretów.
