# ADR-0012: Etap 11 — Audyt bezpieczeństwa, stabilizacja i gotowość AETHER 1.0

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/api/security.py`, `backend/aether/config/logging_setup.py`, `backend/tests/test_security_audit_1_0.py`, `docs/DEVELOPMENT.md`, `docs/SECURITY.md`, `README.md`

## Kontekst
Etap 11 zamyka cykl wdrożeniowy AETHER 1.0: wymaga pełnego audytu bezpieczeństwa (wszystkie 10 punktów §19.3 `README.md`), weryfikacji izolacji wszystkich nowych endpointów z Faz 1–5, ujednolicenia dokumentacji instalacji/bezpieczeństwa oraz uczciwego zaktualizowania statusu etapów i checklisty AETHER 1.0 w `README.md`.

## Wyniki audytu i podjęte działania
1. **Audyt endpointów API i mechanizmów uruchomieniowych**:
   - Zweryfikowano, że wszystkie routery (`tasks`, `ai`, `commands`, `permissions`, `plugins`, `memory`, `voice`, `vision`) oraz `/api/v1/status` i `/api/v1/diagnostics` wymagają tokenu sesyjnego (`require_session_token`).
   - Zweryfikowano brak `shell=True`, `eval()`, `exec()` oraz nasłuchu na `0.0.0.0` w całym kodzie backendu i pluginów.
   - Wzmocniono `LocalIsolationMiddleware` (`backend/aether/api/security.py`) o odrzucanie żądań z nagłówkiem `Sec-Fetch-Site: cross-site` (HTTP 403) obok walidacji `Host` i `Origin`.
   - Rozszerzono `backend/aether/config/logging_setup.py` o jawne maskowanie nagłówka `X-AETHER-Token`.
2. **Zestaw testów audytowych `backend/tests/test_security_audit_1_0.py`**:
   - Dodano 10 dedykowanych testów odwzorowujących 1:1 wymagania bezpieczeństwa z §19.3 `README.md` (R0–R4, sesja zaufana, blokada shell injection, izolacja pluginów i tamper detection, loopback + auth + Host + CSRF dla 18 nowych endpointów Faz 1–5, anulowanie zadań oraz maskowanie sekretów).
3. **Dokumentacja i uczciwe raportowanie stanu sprzętowego**:
   - Utworzono `docs/DEVELOPMENT.md` (instalacja Windows 11 i Linux/CI, konfiguracja Ollama i Gemini, testy, czyszczenie danych i odinstalowanie) oraz `docs/SECURITY.md` (macierz R0–R4, izolacja, prywatność Voice/Vision, jawne ograniczenie izolacji pluginów).
   - Zaktualizowano `README.md` (nagłówek, §20, §21) z wyraźnym rozróżnieniem między zweryfikowanymi testami automatycznymi w środowisku Linux/cloud (z mockami sprzętu) a elementami wymagającymi końcowej ręcznej weryfikacji na docelowym sprzęcie Windows 11 (GTX 1650 SUPER, mikrofon/głośniki, zrzuty ekranu OS, instalator Windows).

## Konsekwencje
- Brak znanych luk krytycznych w audytowanej architekturze lokalnego backendu i rozszerzeń.
- Pełna przejrzystość dla użytkownika co do zakresu testów automatycznych oraz pozostałych kroków weryfikacji sprzętowej na Windows 11.
