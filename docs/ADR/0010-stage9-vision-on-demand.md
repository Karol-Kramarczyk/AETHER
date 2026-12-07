# ADR-0010: Etap 9 — Vision (jednorazowa analiza ekranu na żądanie)

**Status:** Zaakceptowany i wdrożony  
**Data:** 2026-12-06  
**Zakres:** `backend/aether/vision/`, `backend/aether/api/vision.py`, `backend/aether/tools/builtin.py`, `backend/aether/tools/models.py`, `backend/aether/ai/engine.py`, `backend/aether/core/diagnostics.py`, `backend/aether/api/server.py`

## Kontekst
Sekcja §4.5 oraz Etap 9 (§20) pliku `README.md` określają moduł Vision jako narzędzie do jednorazowego odczytu zrzutu ekranu na żądanie, OCR i wyjaśniania błędów — przy twardych gwarancjach prywatności: brak nagrywania ekranu w tle, brak domyślnej wysyłki zrzutów do chmury oraz brak domyślnego zapisu zrzutów na dysku.

## Decyzje architektoniczne
1. **Modularna architektura `backend/aether/vision/`**:
   - `capture.py` — `ScreenCaptureAdapter` + leniwy `LocalScreenCapture` (`mss`/`Pillow` z uczciwym fallbackiem headless bez `DISPLAY`/`Wayland`) oraz ścisły walidator przesyłanych obrazów `PNG`/`JPEG` (`decode_uploaded_image`, limit 10 MB, weryfikacja sygnatur binarnych). Brak jakichkolwiek wątków lub timerów w tle.
   - `ocr.py` — `OCREngine` + leniwy `LocalOCREngine` (`pytesseract`+`tesseract` / `easyocr` z uczciwym `available=False` gdy brak pakietu).
   - `analyzer.py` — deterministyczne rozpoznawanie typowych błędów (traceback Python, HTTP 4xx/5xx, Windows/PowerShell, TypeScript/npm), redakcja sekretów (`redact_text`) oraz opcjonalne kontekstowe wyjaśnienie z lokalnego AI, zawsze prezentowane jako obserwacja z jawnym zastrzeżeniem (`OBSERVATION_DISCLAIMER`).
   - `service.py` — `VisionService` z niezmiennikami `background_recording=False`, `cloud_upload_default=False` i `save_screenshot=False` domyślnie.
2. **Twarda granica chmury i kontrola w `ToolRegistry` / `PermissionManager` (R0–R4)**:
   - Zarejestrowano narzędzie `vision.analyze_screen` (`R1`, z polskimi przykładami w katalogu JSON), którego walidator zakresu (`_vision_analyze_scope`) bezwarunkowo odrzuca `allow_cloud=True` oraz `save_screenshot=True` — model LLM nie może nigdy wysłać zrzutu do chmury ani zapisać go na dysku.
   - W `AIEngine.generate_vision_explanation(..., allow_cloud=False)` nawet przy aktywnym Gemini w czacie analiza Vision domyślnie pozostaje w 100% lokalna (korzysta wyłącznie z lokalnej Ollamy lub deterministycznego analizatora).
   - Jawne `allow_cloud=True` na `POST /api/v1/vision/analyze` wymaga włączonego i skonfigurowanego providera chmurowego (inaczej HTTP 400 + wpis `blocked_policy` w `security_events`).
3. **Uwierzytelnione API i diagnostyka**:
   - `GET /api/v1/vision/status` i `POST /api/v1/vision/analyze` (z audytem w `security_events`).
   - `core/diagnostics.py` raportuje `vision_capture` i `vision_ocr` bez wykonywania zrzutu ekranu.

## Konsekwencje
- Brak obowiązkowych ciężkich bibliotek graficznych; pełna funkcjonalność analizy przesłanego obrazu PNG/JPEG i testowalność przez mocki na środowisku headless.
