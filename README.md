# AETHER

> **Osobisty asystent komputerowy dla Windows 11 — lokalny z założenia, hybrydowy w architekturze, autonomiczny w granicach uprawnień.**

**Status dokumentu:** główna specyfikacja produktu i punkt odniesienia dla implementacji  
**Wersja specyfikacji:** 1.2  
**Data przygotowania:** 7 grudnia 2026 r.  
**Status implementacji:** Rdzeń AETHER 1.0 (Etapy 0–11), **AETHER 1.1 — Fundamenty („Uniwersalne Ręce”)** (Ephemeral Python Sandbox z walidacją AST i podprocesem `python -I`, Deep Windows Control z twardą blokadą R4 procesów krytycznych oraz Heavy Brain — Smart Escalation do Google Gemini z obowiązkową zgodą R2, maskowaniem sekretów i w 100% lokalną walidacją/wykonaniem) oraz **AETHER 1.2 — Oczy, Sieć i Uczenie się** (Windows UI Automation `windows.ui_automation`, Lokalny Agent Przeglądarkowy `browser.agent` na izolowanym profilu Playwright z ochroną SSRF, Pamięć Proceduralna — Playbooki w SQLite z blokadą sekretów i doradczymi wskazówkami routera, Samonaprawiająca się Fabryka Pluginów `plugins.create_skill` z walidacją AST, izolowanym `python -I` pytest i ręczną akceptacją bez auto-aktywacji oraz taktyczne odświeżenie HUD-a) zostały zaimplementowane i zweryfikowane testami automatycznymi (Pytest + Vitest + TypeScript + Vite build); końcowa ręczna weryfikacja sprzętowa i systemowa na docelowym Windows 11 (natywne `uiautomation`/`pywinauto`, binarka Playwright Chromium, mikrofon/TTS, zrzut ekranu OS/OCR, Win32/pycaw, benchmark GPU GTX 1650 SUPER oraz instalator Windows) oczekuje na uruchomienie docelowe.

---

## Spis treści

- [1. Wizja i cel](#1-wizja-i-cel)
- [2. Nadrzędne zasady projektu](#2-nadrzędne-zasady-projektu)
- [3. Ustalenia użytkownika i status decyzji](#3-ustalenia-użytkownika-i-status-decyzji)
- [4. Główne funkcje](#4-główne-funkcje)
- [5. Interfejs użytkownika](#5-interfejs-użytkownika)
- [6. Zadania i autonomia agenta](#6-zadania-i-autonomia-agenta)
- [7. System głosowy](#7-system-głosowy)
- [8. Pamięć i wznawianie pracy](#8-pamięć-i-wznawianie-pracy)
- [9. Sterowanie komputerem i narzędzia](#9-sterowanie-komputerem-i-narzędzia)
- [10. Bezpieczeństwo, ryzyko i zgody](#10-bezpieczeństwo-ryzyko-i-zgody)
- [11. Rozszerzenia i integracje](#11-rozszerzenia-i-integracje)
- [12. AI lokalne i chmurowe](#12-ai-lokalne-i-chmurowe)
- [13. Architektura techniczna](#13-architektura-techniczna)
- [14. Proponowany stos technologiczny](#14-proponowany-stos-technologiczny)
- [15. Struktura repozytorium](#15-struktura-repozytorium)
- [16. Ustawienia, uruchamianie i zamykanie](#16-ustawienia-uruchamianie-i-zamykanie)
- [17. Ograniczenia sprzętowe i wydajność](#17-ograniczenia-sprzętowe-i-wydajność)
- [18. Obsługa błędów i samonaprawa](#18-obsługa-błędów-i-samonaprawa)
- [19. Testowanie i jakość](#19-testowanie-i-jakość)
- [20. Plan realizacji](#20-plan-realizacji)
- [21. Kryteria ukończenia AETHER 1.0](#21-kryteria-ukończenia-aether-10)
- [Roadmapa AETHER (1.1 / 1.2 / 2.0)](#roadmapa-aether-11--12--20)
- [22. Ryzyka i kwestie do rozstrzygnięcia](#22-ryzyka-i-kwestie-do-rozstrzygnięcia)
- [23. Instrukcja dla Antigravity](#23-instrukcja-dla-antigravity)
- [24. Przykładowy przepływ działania](#24-przykładowy-przepływ-działania)
- [25. Słownik pojęć](#25-słownik-pojęć)

---

## 1. Wizja i cel

AETHER to osobisty asystent komputerowy inspirowany J.A.R.V.I.S.-em. Ma przede wszystkim **rozumieć polecenia i wykonywać zadania na komputerze użytkownika**, a nie być jedynie chatbotem odpowiadającym na pytania.

Użytkownik powinien móc napisać lub powiedzieć, co chce osiągnąć, a AETHER powinien:

1. zrozumieć cel i dostępny kontekst;
2. znaleźć powiązane informacje w pamięci, projektach i poprzednich zadaniach;
3. zaplanować działania;
4. dobrać kontrolowane narzędzia;
5. sprawdzić wymagane uprawnienia;
6. wykonać dozwolone czynności;
7. weryfikować rzeczywiste rezultaty;
8. pokazywać postęp w interfejsie;
9. zapisać wynik i kontekst potrzebny do późniejszego wznowienia pracy.

AETHER ma przypominać osobistego operatora komputera, który potrafi pomagać w codziennym korzystaniu z Windows, pracy z plikami, programami, terminalem i projektami programistycznymi.

### 1.1. Główne cele

- Samodzielne wykonywanie wieloetapowych zadań w granicach nadanych uprawnień.
- Lokalne przechowywanie pamięci, historii, kontekstu projektów i danych sterowania.
- Opcjonalna obsługa lokalnych oraz chmurowych modeli AI.
- Kontrolowane wykonywanie działań w Windows 11.
- Możliwość odnajdywania i wznawiania wcześniejszych zadań.
- Minimalistyczny, kontekstowy interfejs oparty na centralnej animowanej kuli.
- Możliwość tworzenia nowych narzędzi i rozszerzeń, ale bez automatycznego aktywowania niezweryfikowanego kodu.
- Brak obowiązkowych opłat, płatnych API i abonamentów.

### 1.2. Czym AETHER nie ma być

- Nie ma być zwykłym oknem czatu z podpiętym modelem językowym.
- Nie ma wykonywać dowolnego kodu wygenerowanego przez model.
- Nie ma mieć nieograniczonego dostępu do plików i systemu.
- Nie ma stale używać mikrofonu, kamery ani analizy ekranu.
- Nie ma wymagać konta w zewnętrznej usłudze AI.
- Nie ma uruchamiać wielu ciężkich modeli jednocześnie.
- Nie ma oznaczać zadania jako wykonanego bez sprawdzenia wyniku.

---

## 2. Nadrzędne zasady projektu

| Zasada | Znaczenie |
|---|---|
| **Brak obowiązkowych kosztów** | Podstawowe funkcje muszą działać bez płatnych API, subskrypcji i abonamentów. |
| **Local-first** | Dane, pamięć, historia i sterowanie komputerem pozostają lokalnie, o ile użytkownik świadomie nie włączy integracji zewnętrznej. |
| **Architektura hybrydowa** | System ma obsługiwać AI lokalne i opcjonalnie chmurowe, ale nie może wymagać chmury do podstawowego działania. |
| **Modularność** | Modele, silniki mowy, narzędzia i integracje powinny być wymienialne bez przebudowy całej aplikacji. |
| **Minimalizm** | Interfejs pokazuje tylko informacje potrzebne w danym momencie. |
| **Autonomia pod kontrolą** | AETHER sam planuje i wykonuje dozwolone działania, ale nie może sam rozszerzać swoich uprawnień. |
| **Weryfikacja** | Każde wykonane działanie powinno mieć sprawdzalny rezultat. |
| **Oszczędność zasobów** | Moduły uruchamiają się tylko wtedy, kiedy są potrzebne. |
| **Rozwój długoterminowy** | Architektura ma umożliwiać stopniowe dodawanie funkcji i rozszerzeń. |

### 2.1. Zasada „działająca wersja po każdym etapie”

Nie należy budować całego AETHER-a jednocześnie. Każdy etap powinien kończyć się działającą, możliwą do uruchomienia wersją z testami i aktualną dokumentacją.

### 2.2. Zasada braku pozornej funkcjonalności

Element interfejsu nie może udawać, że funkcja działa, jeśli nie ma za nią rzeczywistej implementacji. Przykładowo:

- pasek postępu ma odzwierciedlać rzeczywiste kroki agenta;
- status „Gotowe” wymaga potwierdzenia wyniku;
- lista narzędzi pokazuje narzędzia faktycznie dostępne;
- funkcja głosowa nie może być oznaczona jako gotowa, jeśli nie działa rozpoznawanie lub odtwarzanie mowy.

---

## 3. Ustalenia użytkownika i status decyzji

Ta specyfikacja rozróżnia trzy rodzaje informacji:

- **Ustalone** — wynika bezpośrednio z preferencji użytkownika lub późniejszego doprecyzowania.
- **Propozycja techniczna** — rozwiązanie zaproponowane do oceny; nie jest zatwierdzonym wyborem technologicznym.
- **Do rozstrzygnięcia** — szczegół, którego rozmowa nie rozstrzygnęła. Nie wolno przedstawiać go jako decyzji użytkownika.

### 3.1. Ustalone wymagania

| Obszar | Ustalenie |
|---|---|
| System docelowy | Windows 11. |
| Charakter produktu | Osobisty asystent komputerowy inspirowany J.A.R.V.I.S.-em. |
| Główne zadanie | Wykonywanie poleceń i zadań na komputerze, nie samo prowadzenie rozmowy. |
| Architektura AI | Hybrydowa: możliwość użycia AI lokalnie i w chmurze. Podstawowe działanie ma być lokalne. |
| Koszty | Brak obowiązkowych płatnych API i subskrypcji. |
| Interfejs | Minimalistyczny, z centralną animowaną kulą. |
| Kafelek zadania | Jeden główny, kontekstowy kafelek pokazujący bieżące zadanie, wykonane kroki i czynności pozostałe do wykonania. |
| Autonomia | AETHER sam planuje i realizuje zadania w granicach uprawnień. |
| Postęp | Użytkownik może rozwinąć szczegóły, zobaczyć logi i zatrzymać wykonywanie. |
| Zgody | AETHER prosi o zgodę w momencie, w którym dana operacja jej wymaga. |
| Głos | Opcjonalny. Domyślnie wyłączony. |
| Aktywacja głosu | Push-to-talk przyciskiem lub skrótem klawiszowym. |
| Kontynuowanie rozmowy | Po odpowiedzi AETHER nadal nasłuchuje w ramach aktywnej sesji, aż użytkownik ją zakończy. |
| Głos syntetyczny | Wybór spośród kilku głosów, ustawienie głosu domyślnego i szybkości mówienia. |
| Pamięć | Pamięć rozmów, preferencji, projektów, komputera i wcześniejszych zadań. |
| Wznawianie | Po uruchomieniu analiza ostatniej sesji i pytanie wyłącznie o ostatnie aktywne zadanie. Starsze zadania można odszukać na żądanie. |
| Rozszerzenia | AETHER może tworzyć nowe narzędzia, ale ich aktywacja wymaga testów i akceptacji. |
| Błędy | Najpierw ograniczona, bezpieczna próba samodzielnej naprawy; po niepowodzeniu zatrzymanie i przedstawienie przyczyny oraz rozwiązań. |
| Bezpieczeństwo | Poziomy ryzyka, kontrola narzędzi i brak możliwości samodzielnego przyznawania sobie uprawnień przez AI. |

### 3.2. Propozycje technologiczne, a nie zatwierdzone decyzje

W historii pojawiły się następujące technologie: Tauri 2, React, TypeScript, Vite, Tailwind CSS, Framer Motion, Python, FastAPI, Ollama, SQLite, ChromaDB, faster-whisper, Piper, pywinauto, PowerShell, Pytest, Vitest, Git i GitHub.

Są one **kandydatami do wykorzystania**, a nie nieodwołalnie zatwierdzonym stosem. Antigravity ma ocenić ich aktualność, kompatybilność, licencje, zużycie zasobów i zasadność w kontekście istniejącego repozytorium. Nie powinien wymieniać ich bez uzasadnienia ani wdrażać wszystkich od razu.

### 3.3. Rozstrzygnięcie pozornej sprzeczności: lokalnie czy hybrydowo?

AETHER ma być hybrydowy pod względem możliwości, ale lokalny jako domyślny sposób pracy:

- lokalne sterowanie Windows i lokalna pamięć są podstawą;
- lokalny model jest domyślnym dostawcą AI;
- chmura jest opcjonalnym adapterem;
- użytkownik musi świadomie skonfigurować i włączyć dostawcę chmurowego;
- brak dostępu do chmury nie może blokować lokalnych, podstawowych funkcji;
- nie wolno zakładać, że darmowy limit API danego dostawcy będzie dostępny na stałe.

---

## 4. Główne funkcje

AETHER powinien być rozwijany jako zestaw współpracujących modułów, zarządzanych przez centralny AETHER Core.

### 4.1. AETHER Core

Centralna warstwa koordynująca:

- odbiera polecenia tekstowe i głosowe;
- zarządza stanem aplikacji;
- łączy AI Engine, Agent Engine, pamięć, narzędzia i system uprawnień;
- kontroluje cykl życia zadania;
- przekazuje stan i postęp do interfejsu;
- rejestruje działania i ich wyniki;
- obsługuje anulowanie, pauzę i wznowienie zadania.

AETHER Core nie powinien zawierać całej logiki w jednym monolitycznym module. Powinien komunikować się z wyspecjalizowanymi komponentami przez jawne interfejsy.

### 4.2. AI Engine

Odpowiada za:

- rozpoznawanie intencji użytkownika;
- rozumienie polecenia i kontekstu;
- generowanie planu działania;
- dobór modelu do zadania;
- obsługę wielu providerów AI przez wspólny interfejs;
- streaming odpowiedzi;
- dostarczanie agentowi ustrukturyzowanych decyzji;
- obsługę trybu lokalnego i opcjonalnego chmurowego.

AI Engine nie wykonuje samodzielnie operacji systemowych. Zwraca plan lub żądanie użycia narzędzia, które przechodzi przez Agent Engine i Permission Manager.

### 4.3. Agent Engine

Odpowiada za rzeczywiste wykonywanie zadań:

- dzielenie celu na kroki;
- wybór narzędzi z rejestru;
- sprawdzanie zależności między krokami;
- wykonywanie dozwolonych operacji;
- aktualizowanie statusu zadania;
- obsługę przerwania i anulowania;
- weryfikowanie rezultatów;
- zapisywanie kontekstu potrzebnego do wznowienia pracy.

Agent Engine powinien wykorzystywać jawny, typowany opis kroków. Nie może traktować dowolnego tekstu wygenerowanego przez LLM jako polecenia powłoki.

### 4.4. Computer Control

Zakres funkcji obejmuje:

- uruchamianie i zamykanie wybranych programów;
- otwieranie stron internetowych;
- wyszukiwanie plików;
- odczytywanie dozwolonych plików i metadanych;
- tworzenie, przenoszenie i modyfikowanie plików;
- odczytywanie wybranych informacji systemowych;
- sterowanie głośnością;
- zarządzanie wybranymi ustawieniami Windows;
- obsługę aplikacji przez dostępne interfejsy lub kontrolowane UI Automation;
- uruchamianie zatwierdzonych poleceń terminala i narzędzi programistycznych.

Dostęp do funkcji powinien być udzielany przez Tool Registry i kontrolowany przez Permission Manager.

### 4.5. Vision

Moduł analizy obrazu ekranu ma umożliwiać:

- wykonywanie zrzutów ekranu na żądanie;
- odczytywanie tekstu przez OCR;
- rozpoznawanie widocznych elementów interfejsu;
- wyjaśnianie komunikatów i błędów;
- udzielanie kontekstowej pomocy podczas pracy z programami.

**Prywatność:** AETHER nie nagrywa ekranu w tle. Zrzuty nie są domyślnie wysyłane do chmury. Analiza ekranu powinna odbywać się na żądanie lub w ramach jawnie rozpoczętego zadania. Zachowywanie zrzutów wymaga osobnego uzasadnienia i zgody.

### 4.6. Activity Center

Historia działań AETHER-a powinna zawierać:

- zadania wykonane, przerwane i nieudane;
- aktualny i końcowy status;
- plan i kroki zadania;
- czas rozpoczęcia oraz zakończenia;
- użyte narzędzia;
- istotne wyniki i błędy;
- zgody udzielone przez użytkownika;
- działania wymagające dalszej decyzji.

Logi nie powinny zapisywać haseł, tokenów ani innych sekretów.

### 4.7. Settings

Ustawienia powinny umożliwiać:

- wybór lokalnego modelu AI i ewentualnego providera chmurowego;
- konfigurację głosu i szybkości mówienia;
- wybór domyślnego głosu;
- zarządzanie pamięcią;
- przegląd i zmianę uprawnień;
- zarządzanie rozszerzeniami;
- włączanie i wyłączanie wybranych integracji;
- konfigurację skrótów klawiszowych;
- ustawienie autostartu;
- diagnostykę i przegląd wykorzystania zasobów.

---

## 5. Interfejs użytkownika

### 5.1. Główna koncepcja

Interfejs ma być minimalistyczny i oparty na dużej, centralnej, animowanej kuli AETHER-a. Nie powinien przypominać przeładowanego kokpitu z wieloma stale widocznymi panelami.

W stanie spoczynku użytkownik widzi przede wszystkim:

- kulę AETHER-a;
- możliwość wpisania polecenia;
- przycisk rozpoczęcia sesji głosowej;
- subtelny wskaźnik stanu asystenta.

Pełniejszy interfejs i dodatkowe informacje mają pojawiać się dopiero wtedy, kiedy są potrzebne.

### 5.2. Jeden główny kafelek zadania

Najważniejsze doprecyzowanie interfejsu: podczas wykonywania zadania ma pojawiać się **jeden główny kafelek wysuwający się z kuli**.

Kafelek pokazuje:

- nazwę aktualnego zadania;
- czynność wykonywaną w danej chwili;
- kroki zakończone;
- kroki oczekujące;
- liczbę wykonanych i wszystkich kroków;
- bieżący status;
- ewentualną informację o oczekiwanej zgodzie lub błędzie.

Przykład:

```text
AETHER — przygotowanie środowiska Python

✓ Sprawdzenie zainstalowanego Pythona
● Tworzenie środowiska wirtualnego
○ Instalacja wymaganych bibliotek
○ Weryfikacja konfiguracji

Postęp: 1 z 4 kroków

[ Szczegóły ] [ Zatrzymaj ]
```

Kafelek powinien umożliwiać:

- rozwinięcie szczegółów;
- podgląd logów;
- sprawdzenie wykorzystanych narzędzi;
- zatrzymanie lub anulowanie zadania;
- udzielenie wymaganej zgody, kiedy pojawi się odpowiedni komunikat.

Domyślnie nie należy rozbijać jednego zadania na wiele niezależnych kafelków. Zawartość głównego kafelka może być kontekstowa, ale jego rola i wygląd powinny pozostać spójne.

### 5.3. Stany kuli

Kula powinna wizualnie informować o stanie AETHER-a, np.:

- `idle` — bezczynność;
- `listening` — aktywna sesja głosowa;
- `thinking` — analizowanie polecenia;
- `planning` — przygotowanie kroków;
- `executing` — wykonywanie zadania;
- `awaiting_approval` — oczekiwanie na zgodę;
- `paused` — zadanie wstrzymane;
- `error` — problem wymagający uwagi;
- `completed` — zadanie zakończone.

Animacje muszą być lekkie. Nie powinny powodować ciągłego, wysokiego obciążenia GPU ani CPU.

### 5.4. Rozwinięty interfejs

AETHER powinien umożliwiać przejście do pełniejszego widoku, w którym dostępne są trzy główne obszary:

1. **Assistant** — rozmowa tekstowa, polecenia, historia rozmów.
2. **Activity** — bieżące i wcześniejsze zadania, logi, wyniki i błędy.
3. **Settings** — modele, głos, pamięć, uprawnienia, rozszerzenia i diagnostyka.

Pełny widok nie powinien być stale narzucony podczas normalnej pracy.

### 5.5. Kierunek wizualny

Wstępnie wskazana paleta:

| Element | Kolor |
|---|---|
| Tło | `#101114` |
| Powierzchnie | `#191A20` |
| Tekst | `#F2F2F5` |
| Akcent | `#9275E8` |

Dodatkowe zasady:

- delikatne obramowania;
- niewielka liczba elementów;
- oszczędne animacje;
- czytelna hierarchia informacji;
- brak niepotrzebnych ozdobników.

Paleta jest ustalonym kierunkiem wizualnym, ale jej szczegółowe zastosowanie może zostać dopracowane podczas implementacji.

---

## 6. Zadania i autonomia agenta

### 6.1. Model działania

AETHER powinien działać autonomicznie w ramach dozwolonych uprawnień. Użytkownik opisuje cel, a agent sam ustala kolejność kroków i wykonuje operacje, których poziom ryzyka na to pozwala.

Nie jest wymagane zatwierdzanie całego planu przed każdym prostym zadaniem. Zgoda jest wymagana dla konkretnych operacji zgodnie z poziomem ryzyka.

### 6.2. Cykl życia zadania

Każde zadanie powinno przechodzić przez kontrolowany cykl:

1. **Przyjęcie polecenia** — tekstowo lub głosowo.
2. **Interpretacja** — określenie celu, ograniczeń i kontekstu.
3. **Odzyskanie pamięci** — wyszukanie powiązanych projektów i zadań.
4. **Planowanie** — stworzenie kroków z warunkami sukcesu.
5. **Dobór narzędzi** — wybór narzędzi z zarejestrowanego katalogu.
6. **Kontrola uprawnień** — przypisanie poziomu ryzyka do każdej operacji.
7. **Wykonanie** — uruchomienie dozwolonych kroków.
8. **Weryfikacja** — sprawdzenie faktycznego rezultatu.
9. **Aktualizacja postępu** — zmiana stanu kafelka i Activity Center.
10. **Zakończenie lub zatrzymanie** — raport z wynikiem i zapis kontekstu.

### 6.3. Statusy kroków

Każdy krok zadania powinien mieć jeden z jawnych statusów:

- `pending` — oczekuje;
- `ready` — gotowy do uruchomienia;
- `running` — wykonywany;
- `waiting_for_approval` — oczekuje na zgodę;
- `completed` — zakończony i zweryfikowany;
- `failed` — nieudany;
- `skipped` — pominięty z uzasadnieniem;
- `cancelled` — anulowany.

Stan nadrzędnego zadania powinien być wyliczany na podstawie kroków, a nie ustawiany dowolnie przez model.

### 6.4. Plan i wynik muszą być rozdzielone

Agent powinien rozróżniać:

- zamiar — co planuje zrobić;
- wykonanie — jakie narzędzie rzeczywiście uruchomił;
- rezultat — co zwróciło narzędzie;
- weryfikację — czy wynik spełnia warunek sukcesu.

Komunikat „Zadanie wykonane” jest dopuszczalny tylko wtedy, gdy wymagane warunki sukcesu zostały sprawdzone.

### 6.5. Pauza i anulowanie

- Użytkownik może zatrzymać bieżące zadanie z kafelka.
- Agent powinien zatrzymywać się w bezpiecznym punkcie, jeśli natychmiastowe przerwanie mogłoby uszkodzić dane.
- Po anulowaniu należy zapisać stan zadania i wskazać, które kroki zostały wykonane.
- Wznowienie nie może ślepo powtarzać kroków, które mogły już zmienić system.

---

## 7. System głosowy

### 7.1. Zasada domyślna

Trybem podstawowym AETHER-a jest obsługa tekstowa. Głos jest funkcją opcjonalną, domyślnie wyłączoną, aby nie zużywać zasobów, kiedy nie jest używany.

Mikrofon nie może nasłuchiwać stale po uruchomieniu aplikacji.

### 7.2. Push-to-talk i Conversation Mode

Ustalony sposób aktywacji:

1. Użytkownik klika przycisk mikrofonu lub używa skonfigurowanego skrótu klawiszowego.
2. AETHER rozpoczyna sesję głosową.
3. Użytkownik wypowiada polecenie.
4. AETHER rozpoznaje wypowiedź i odpowiada.
5. Po odpowiedzi AETHER **nadal nasłuchuje**, aby użytkownik mógł od razu kontynuować rozmowę.
6. Sesja trwa do momentu ręcznego zakończenia przez użytkownika.
7. Po zakończeniu sesji mikrofon zostaje wyłączony.

To nie jest ciągłe nasłuchiwanie przez cały czas działania programu. Mikrofon jest aktywny tylko w jawnie rozpoczętej sesji.

### 7.3. Wymagania dotyczące głosu

Ustawienia powinny udostępniać:

- wybór spośród kilku dostępnych głosów;
- wybór głosu domyślnego;
- regulację szybkości mówienia;
- regulację głośności;
- możliwość przerwania aktualnie odtwarzanej wypowiedzi;
- możliwość zakończenia sesji głosowej przyciskiem lub skrótem.

AETHER powinien mieć skonfigurowany głos startowy, który użytkownik może zmienić.

### 7.4. Moduły głosowe

Proponowany podział:

- **Audio Input** — pobieranie dźwięku z mikrofonu tylko podczas aktywnej sesji.
- **Speech-to-Text** — rozpoznawanie mowy i zamiana jej na tekst.
- **Conversation Controller** — zarządzanie stanem rozmowy, kolejnymi wypowiedziami i końcem sesji.
- **Text-to-Speech** — generowanie odpowiedzi głosowej.
- **Audio Output** — odtwarzanie i przerywanie wypowiedzi.

faster-whisper i Piper są kandydatami technologicznymi, a nie zatwierdzonymi zależnościami. Przed ich użyciem trzeba sprawdzić aktualność projektu, licencję kodu, licencję konkretnych modeli głosowych oraz wydajność na komputerze docelowym.

### 7.5. Wake word

Aktywacja hasłem „Hey Aether” pojawiła się jako wcześniejsza propozycja, ale później użytkownik wybrał push-to-talk z kontynuowaną sesją rozmowy.

Dlatego wake word:

- nie jest wymagany w pierwszej wersji;
- nie może być domyślnie włączony;
- może zostać rozważony jako osobne, przyszłe rozszerzenie;
- wymaga osobnej analizy zużycia zasobów i prywatności.

---

## 8. Pamięć i wznawianie pracy

Pamięć jest jednym z kluczowych elementów AETHER-a. Powinna umożliwiać kontynuowanie rozmów, projektów i zadań bez konieczności ponownego opisywania całego kontekstu.

### 8.1. Rodzaje pamięci

| Rodzaj | Zakres | Przykładowa zawartość |
|---|---|---|
| **Krótkoterminowa** | Aktualna rozmowa | Ostatnie wiadomości i bieżący kontekst. |
| **Długoterminowa użytkownika** | Preferencje i trwałe informacje | Preferowany sposób pracy, ustawienia, wybrane preferencje. |
| **Projektowa** | Projekty i środowiska pracy | Ścieżki repozytoriów, struktura projektu, używane technologie, istotne ustalenia. |
| **Systemowa** | Informacje o komputerze | Windows, sprzęt, wykryte aplikacje, dostępne narzędzia i ich wersje. |
| **Zadań i sesji** | Historia pracy agenta | Cele, plany, kroki, wyniki, błędy, status i możliwość wznowienia. |

### 8.2. Pamięć musi być zarządzalna

Użytkownik powinien móc:

- przeglądać zapisane informacje;
- edytować wspomnienia;
- usuwać wybrane wpisy;
- usuwać całą wybraną kategorię pamięci;
- zobaczyć, skąd pochodzi dana informacja;
- odróżniać informacje potwierdzone od wniosków AETHER-a.

AETHER nie powinien automatycznie traktować każdej pojedynczej wypowiedzi jako trwałej preferencji.

### 8.3. Pamięć projektowa

Dla projektu AETHER powinien zapamiętywać m.in.:

- nazwę i lokalizację projektu;
- repozytorium i aktualną gałąź Git;
- istotną strukturę katalogów;
- używane języki, frameworki i narzędzia;
- ostatnie aktywne zadanie;
- wykonane zmiany i ich rezultat;
- ostatnie znane błędy;
- polecenia potrzebne do uruchamiania i testowania projektu.

Pamięć projektowa nie zastępuje plików projektu ani aktualnego stanu repozytorium. Przed wykonaniem kolejnych operacji AETHER musi zweryfikować, czy zapisany kontekst nadal jest aktualny.

### 8.4. Pamięć systemowa

Informacje o komputerze powinny być odświeżane wtedy, kiedy jest to potrzebne. AETHER powinien przechowywać datę ostatniego sprawdzenia i nie przedstawiać starych danych jako aktualnego stanu systemu.

### 8.5. Wznawianie poprzedniej sesji

Po uruchomieniu AETHER powinien:

1. odczytać stan poprzedniej sesji;
2. znaleźć ostatnie aktywne lub przerwane zadanie;
3. sprawdzić, czy istnieje wystarczający kontekst do wznowienia;
4. pokazać użytkownikowi tylko jedno pytanie dotyczące ostatniego aktywnego zadania;
5. po wybraniu kontynuacji sprawdzić rzeczywisty stan środowiska i przygotować je do pracy.

AETHER nie powinien po starcie wyświetlać listy wielu pytań o wszystkie dawne projekty.

### 8.6. Odnajdywanie starszych zadań

Użytkownik może odwołać się do wcześniejszego zadania, np.:

> „AETHER, wróćmy do projektu AI Vision sprzed kilku dni”.

AETHER powinien wtedy:

- wyszukać pasujące zadania i projekty;
- porównać nazwy, daty, ścieżki i zapamiętany kontekst;
- przedstawić znaleziony kontekst;
- sprawdzić aktualny stan plików i repozytorium;
- przygotować środowisko do kontynuacji.

Nie może zakładać, że środowisko nadal jest w takim samym stanie jak podczas poprzedniej sesji.

### 8.7. Bezpieczne przywracanie środowiska

Wznowienie nie oznacza automatycznego cofania zmian lub przełączania gałęzi. Przed pracą z projektem AETHER powinien sprawdzić:

- bieżący katalog roboczy;
- aktualną gałąź;
- `git status`;
- niezatwierdzone zmiany;
- istotne pliki;
- dostępność wymaganych narzędzi.

Nie wolno bez wyraźnej zgody wykonywać operacji takich jak `git reset --hard`, `git clean`, nadpisywanie zmian, usuwanie plików czy automatyczna zmiana gałęzi.

### 8.8. Prywatność pamięci

- Pamięć powinna być lokalna i możliwa do usunięcia.
- Hasła, klucze API, tokeny i dane logowania nie mogą trafiać do zwykłej pamięci ani logów.
- Do zapisywania sekretów należy użyć odpowiedniego magazynu systemowego, jeśli będzie potrzebny.
- Zewnętrzny provider AI otrzymuje tylko dane wymagane do konkretnego żądania i tylko wtedy, gdy użytkownik włączy taką integrację.

---

## 9. Sterowanie komputerem i narzędzia

### 9.1. Zasada działania

AETHER nie powinien mieć jednego uniwersalnego narzędzia wykonującego dowolny kod. Zamiast tego powinien posiadać katalog małych, jawnie opisanych narzędzi.

Każde narzędzie musi deklarować:

- nazwę i opis;
- typowane argumenty;
- wynik;
- wymagane uprawnienia;
- poziom ryzyka;
- ograniczenia zakresu;
- warunek weryfikacji rezultatu;
- możliwość anulowania lub timeout.

### 9.2. Obsługa Windows

Planowany zakres:

| Obszar | Przykładowe działania |
|---|---|
| Aplikacje | Uruchamianie i zamykanie wybranych programów. |
| Przeglądarka | Otwieranie wskazanych stron i uruchamianie kontrolowanych działań przez odpowiednią integrację. |
| Pliki | Wyszukiwanie, odczyt, tworzenie, przenoszenie i modyfikowanie plików. |
| System | Odczyt wybranych informacji o systemie i podzespołach. |
| Dźwięk | Odczyt lub zmiana głośności. |
| Ustawienia | Zmiana wybranych, jawnie obsługiwanych ustawień Windows. |
| Terminal | Uruchamianie dozwolonych poleceń i narzędzi. |
| Programowanie | Praca z Git, Pythonem, VS Code i innymi wykrytymi narzędziami programistycznymi. |
| UI Automation | Obsługa aplikacji przez ich dostępne i dozwolone interfejsy. |

### 9.3. Terminal i PowerShell

Terminal jest narzędziem o dużych możliwościach i dużym ryzyku. Wymagania:

- polecenia muszą pochodzić z jawnego rejestru narzędzi lub przejść kontrolę polityki;
- argumenty powinny być przekazywane w ustrukturyzowanej postaci, a nie przez składanie niebezpiecznych ciągów powłoki;
- każde uruchomienie ma mieć określony katalog roboczy;
- polecenia muszą mieć timeout i limit przechowywanego wyjścia;
- operacje destrukcyjne lub administracyjne wymagają odpowiedniej zgody albo są blokowane;
- agent nie może omijać ograniczeń przez zmianę powłoki, kodowanie polecenia lub uruchomienie procesu potomnego.

PowerShell jest kandydatem do integracji z Windows, ale jego użycie musi być ograniczone przez kontrolowaną warstwę narzędzi.

### 9.4. Operacje na plikach

AETHER powinien rozdzielać odczyt od modyfikacji:

- odczyt informacji i plików w dozwolonych obszarach może odbywać się automatycznie;
- tworzenie i modyfikacja plików wymagają kontroli zakresu;
- usuwanie, nadpisywanie i przenoszenie danych poza zdefiniowany obszar wymagają wyższej zgody;
- operacje na dużej liczbie plików powinny najpierw prezentować zakres i przewidywane skutki;
- przed nadpisaniem ważnego pliku należy zapewnić możliwość odtworzenia lub kopię roboczą, jeśli jest to wykonalne.

AETHER nie może po cichu usuwać ani nadpisywać niepowiązanych danych. Przy zamykaniu aplikacji, która może mieć niezapisane zmiany, powinien najpierw sprawdzić dostępne informacje o stanie i poprosić użytkownika o decyzję, zamiast ryzykować utratę pracy.

### 9.5. Narzędzia programistyczne

AETHER powinien docelowo pomagać w:

- sprawdzaniu repozytoriów Git;
- odczycie statusu i historii zmian;
- uruchamianiu testów;
- analizie błędów;
- wyszukiwaniu plików i symboli;
- uruchamianiu projektów;
- przygotowywaniu środowisk programistycznych;
- pracy z VS Code i innymi wykrytymi edytorami;
- instalacji zależności po uzyskaniu odpowiedniej zgody.

Przykładowe polecenie:

> „Znajdź moje ostatnie repozytorium i sprawdź, czy wszystkie testy przechodzą”.

AETHER powinien znaleźć repozytorium, odczytać jego stan, rozpoznać dostępny sposób uruchomienia testów, uruchomić dozwolone polecenia, przeanalizować wyniki i przedstawić raport.

### 9.6. Ograniczenia narzędzi

- Narzędzie może wykonywać wyłącznie zadeklarowane operacje.
- Model nie może przekazywać dowolnych ścieżek lub argumentów bez walidacji.
- Katalogi dozwolone do modyfikacji powinny być jawnie określone.
- Każde narzędzie powinno mieć testy poprawności argumentów i odmowy operacji niedozwolonych.
- Wyniki operacji powinny być weryfikowane niezależnie od komunikatu modelu.

---

## 10. Bezpieczeństwo, ryzyko i zgody

Bezpieczeństwo jest integralną częścią architektury. Model językowy nie jest mechanizmem autoryzacji i nie może samodzielnie podejmować decyzji o przyznaniu sobie uprawnień.

### 10.1. Poziomy ryzyka R0–R4

Każda operacja wykonywana przez narzędzie musi zostać sklasyfikowana przed uruchomieniem.

| Poziom | Znaczenie | Przykłady | Zasada zgody |
|---|---|---|---|
| **R0 — odczyt** | Odczyt informacji bez zmiany stanu systemu. | Sprawdzenie wersji Pythona, odczyt metadanych pliku, sprawdzenie statusu Git, odczyt temperatury podzespołów. | Automatycznie w dozwolonym zakresie. |
| **R1 — niskie ryzyko** | Proste, ograniczone i łatwo odwracalne działanie. | Uruchomienie zatwierdzonej aplikacji, otwarcie strony, zmiana głośności. | Automatycznie tylko zgodnie z ustawieniami użytkownika i zakresem narzędzia. |
| **R2 — średnie ryzyko** | Modyfikacja danych lub ustawień, która może mieć zauważalne skutki. | Utworzenie lub edycja pliku, przeniesienie plików w obrębie projektu, zmiana konfiguracji. | Potwierdzenie użytkownika, chyba że działanie zostało wyraźnie objęte ograniczoną, aktywną sesją zaufaną. |
| **R3 — wysokie ryzyko** | Operacje destrukcyjne, instalacyjne lub powodujące ujawnienie danych. | Instalacja lub usunięcie programu, kasowanie danych, wysłanie plików, publikacja, udostępnienie lub wysłanie informacji na zewnątrz. | Zawsze osobne, jednoznaczne potwierdzenie dla konkretnej operacji. |
| **R4 — krytyczne** | Operacje administracyjne lub ingerujące w bezpieczeństwo i podstawową konfigurację systemu. | Polecenia z podwyższonymi uprawnieniami, zmiany zabezpieczeń systemowych, krytyczne zmiany rejestru lub usuwanie plików systemowych. | Niedostępne domyślnie. W podstawowej wersji powinny być blokowane. |

Poziom ryzyka nie może być obniżany tylko dlatego, że model uzna operację za bezpieczną. Polityka ryzyka musi być ustalana poza modelem i egzekwowana przez Permission Manager.

Operacje R4 nie są częścią zwykłej autonomicznej pracy AETHER-a. W podstawowej wersji pozostają blokowane; ewentualna obsługa w przyszłości wymaga odrębnego projektu i nie może polegać na automatycznym podniesieniu uprawnień procesu przez model.

### 10.2. Permission Manager

Permission Manager powinien:

- sprawdzać uprawnienia przed każdym wywołaniem narzędzia;
- klasyfikować narzędzia i konkretne parametry operacji;
- odrzucać żądania poza dozwolonym zakresem;
- wymagać potwierdzenia zgodnie z poziomem ryzyka;
- zapisywać udzielone zgody;
- umożliwiać użytkownikowi cofnięcie uprawnień;
- nie akceptować zmian polityki bezpieczeństwa pochodzących od LLM lub pluginu.

### 10.3. Zasada braku samodzielnego podnoszenia uprawnień

AETHER nigdy nie może:

- przyznać sobie dodatkowych uprawnień;
- zmienić poziomu ryzyka narzędzia, aby obejść potwierdzenie;
- zmienić ustawień Permission Manager bez jawnej akcji użytkownika;
- włączyć trybu zaufanej sesji samodzielnie;
- rozszerzyć zakresu zaufanej sesji;
- uruchomić procesu z uprawnieniami administratora na podstawie samej decyzji modelu;
- aktywować pluginu, który nie przeszedł zatwierdzonego procesu.

### 10.4. Ograniczona czasowo sesja zaufana

AETHER powinien mieć możliwość uruchomienia przez użytkownika **sesji zaufanej**, która ogranicza liczbę powtarzanych pytań o zgodę dla wcześniej określonych, bezpiecznych działań.

Sesja musi:

- być uruchamiana ręcznie przez użytkownika;
- mieć jasno określony czas ważności;
- obejmować tylko wskazane typy operacji i zakresy, np. konkretny katalog projektu;
- wygasać automatycznie;
- umożliwiać ręczne natychmiastowe cofnięcie;
- być widoczna w interfejsie wraz z zakresem i czasem pozostałym do wygaśnięcia;
- być zapisywana w Activity Center;
- nie obejmować R3 ani R4;
- nie zmieniać stałych ustawień uprawnień.

Wartość domyślnego czasu trwania nie została ustalona. Można ją zaproponować podczas projektowania ustawień, ale nie należy uznawać jej za decyzję użytkownika. Sesja powinna być krótka i konfigurowalna.

### 10.5. Potwierdzenia operacji

Prośba o zgodę musi zawierać:

- dokładną operację;
- wskazane pliki, aplikacje lub zasoby;
- przewidywany skutek;
- poziom ryzyka;
- informację, czy działanie jest odwracalne;
- informację o wysłaniu danych poza komputer, jeśli dotyczy.

Zgoda na jedną operację nie oznacza automatycznie zgody na inne, podobne działania.

### 10.6. Izolacja backendu

- Lokalny backend powinien nasłuchiwać wyłącznie na `127.0.0.1`.
- Nie może być automatycznie wystawiany do sieci lokalnej ani internetu.
- Komunikacja lokalna powinna być uwierzytelniona.
- API backendu powinno udostępniać tylko potrzebne endpointy.
- Pluginy i narzędzia nie mogą otrzymywać bezpośredniego dostępu do wewnętrznych baz danych i ustawień uprawnień.

### 10.7. Prywatność danych

- Dane pozostają lokalne, chyba że użytkownik świadomie włączy integrację zewnętrzną.
- Przed użyciem chmury należy wiedzieć, jakie dane opuszczą komputer.
- Ekran, mikrofon i pliki nie mogą być przesyłane do zewnętrznych usług bez jawnego uruchomienia odpowiedniej funkcji.
- Sekrety i tokeny muszą być wykluczone z logów.
- Użytkownik musi mieć możliwość usunięcia historii i pamięci.

---

## 11. Rozszerzenia i integracje

### 11.1. System rozszerzeń

AETHER powinien posiadać modularny system pluginów, który umożliwia dodawanie nowych możliwości bez modyfikowania AETHER Core.

Planowane typy rozszerzeń:

- narzędzia Windows;
- obsługa przeglądarki;
- Spotify;
- GitHub;
- kalendarz;
- pogoda;
- własne integracje API;
- przyszłe narzędzia tworzone przez użytkownika lub agenta.

Integracje są opcjonalne. Podstawowe funkcje nie mogą wymagać konta w Spotify, GitHub ani innej zewnętrznej usłudze.

### 11.2. Tworzenie nowych rozszerzeń przez AETHER

AETHER może w przyszłości zaproponować lub przygotować nowe narzędzie. Nie może jednak automatycznie go aktywować.

Wymagany proces:

1. **Projekt** — określenie problemu i funkcji rozszerzenia.
2. **Specyfikacja** — opis API, parametrów, wyników i wymaganych uprawnień.
3. **Manifest** — deklaracja możliwości, zakresu dostępu i poziomów ryzyka.
4. **Implementacja** — utworzenie kodu w osobnym katalogu lub środowisku roboczym.
5. **Walidacja statyczna** — kontrola struktury, zależności, typów i oczywistych zagrożeń.
6. **Testy izolowane** — uruchomienie w ograniczonym środowisku z danymi testowymi.
7. **Testy bezpieczeństwa** — próby dostępu poza zadeklarowanym zakresem i obsługa niepoprawnych argumentów.
8. **Przegląd** — przedstawienie użytkownikowi opisu działania, uprawnień i wyników testów.
9. **Akceptacja** — wyraźna zgoda użytkownika.
10. **Aktywacja** — dopiero po akceptacji dodanie rozszerzenia do aktywnego rejestru.

### 11.3. Izolacja pluginów

Docelowo plugin powinien:

- działać poza głównym procesem aplikacji;
- otrzymywać wyłącznie jawnie przyznane możliwości;
- korzystać z ograniczonego katalogu roboczego;
- mieć limity czasu i zasobów;
- nie otrzymywać uprawnień administracyjnych;
- nie mieć dostępu do sieci, jeśli nie jest to konieczne i zatwierdzone;
- komunikować się z AETHER Core przez kontrolowany protokół;
- nie modyfikować Permission Manager ani rejestru zatwierdzonych narzędzi.

**Ważne ograniczenie:** samo uruchomienie pluginu w osobnym procesie lub środowisku Python nie jest pełną granicą bezpieczeństwa. Dla niezaufanego kodu potrzebna będzie rzeczywista izolacja na poziomie systemu operacyjnego, a jej dostępność i konfiguracja muszą zostać zweryfikowane. Do czasu wdrożenia odpowiedniej izolacji nie wolno traktować automatycznie wygenerowanych pluginów jako bezpiecznych do uruchamiania na głównym systemie.

### 11.4. Manifest pluginu — propozycja

Przykładowy manifest opisujący rozszerzenie:

```json
{
  "id": "example-tool",
  "name": "Example Tool",
  "version": "0.1.0",
  "description": "Przykładowe narzędzie AETHER-a",
  "entrypoint": "plugin.py",
  "capabilities": [
    "read_project_files"
  ],
  "permissions": {
    "filesystem": {
      "read": ["workspace"]
    },
    "network": false,
    "admin": false
  },
  "risk_level": "R0",
  "status": "disabled"
}
```

To wyłącznie przykład formatu. Ostateczny schemat manifestu musi być wersjonowany i walidowany.

---

## 12. AI lokalne i chmurowe

### 12.1. Local-first

Podstawowym dostawcą AI powinien być lokalny model uruchamiany bez płatnego API.

Wstępnie proponowanym silnikiem lokalnym jest Ollama. Przed wdrożeniem należy sprawdzić jego aktualną wersję, wymagania i licencję oraz porównać ją z alternatywami.

### 12.2. Przykładowe modele do testów

W rozmowie pojawiły się:

- Qwen 2.5 3B;
- Llama 3.2 3B.

To kandydaci do benchmarku, a nie zatwierdzony wybór. Ich przydatność, dostępność, licencję modelu i jakość działania należy sprawdzić przed pobraniem i użyciem. Sam fakt, że silnik AI jest bezpłatny, nie oznacza, że każdy udostępniony przez niego model ma identyczną licencję.

### 12.3. Opcjonalna chmura

Architektura powinna umożliwiać dodanie providerów chmurowych przez wspólny interfejs.

Wymagania:

- provider chmurowy jest domyślnie wyłączony;
- użytkownik sam go konfiguruje i włącza;
- AETHER pokazuje, że dane będą przesłane poza komputer;
- chmura nie jest wymagana dla podstawowego działania;
- brak bezpłatnego limitu nie może blokować AETHER-a;
- nie należy uzależniać architektury od zmiennej oferty darmowych API;
- użytkownik może wrócić do modelu lokalnego.

Nie należy zakładać, że darmowe limity usług zewnętrznych będą dostępne na stałe.

### 12.4. Wspólny interfejs providerów

AI Engine powinien komunikować się z providerami przez wspólny kontrakt, np.:

- `generate()` — odpowiedź tekstowa;
- `stream()` — odpowiedź strumieniowa;
- `list_models()` — dostępne modele;
- `health_check()` — sprawdzenie gotowości;
- `capabilities()` — obsługiwane możliwości;
- `close()` — zwolnienie zasobów, jeśli provider tego wymaga.

Wybór konkretnego modelu powinien odbywać się przez konfigurację i routing, a nie przez bezpośrednie odwołania do jednej implementacji w całym kodzie.

### 12.5. Routing modeli

AI Engine może dobierać model zależnie od zadania, ale musi przestrzegać ograniczeń sprzętowych.

Przykładowy kierunek:

- proste polecenia i klasyfikacja — możliwie lekki model lub logika deterministyczna;
- planowanie wieloetapowe — model o jakości wystarczającej do rozpisania kroków;
- analiza kodu lub długiego kontekstu — model dobierany po benchmarku;
- operacje narzędziowe — typowany plan i walidacja, niezależnie od modelu.

Nie należy uruchamiać kilku ciężkich modeli jednocześnie tylko po to, aby rozdzielić ich role.

---

## 13. Architektura techniczna

Poniższa architektura jest propozycją do oceny. Nie należy traktować jej jako nakazu wdrożenia bez wcześniejszego sprawdzenia istniejącego kodu.

### 13.1. Warstwy

| Warstwa | Odpowiedzialność |
|---|---|
| Desktop UI | Kula, rozmowa, kafelek zadania, ustawienia i Activity Center. |
| Desktop Runtime | Okno aplikacji, bezpieczne IPC i integracja z systemem Windows. |
| Local Backend | API lokalne, koordynacja modułów, obsługa zadań i narzędzi. |
| AETHER Core | Stan aplikacji, orchestrator i komunikacja między modułami. |
| AI Engine | Providerzy lokalni i opcjonalni chmurowi, routing modeli. |
| Agent Engine | Planowanie, wykonywanie kroków i weryfikacja. |
| Permission Manager | Poziomy ryzyka, zgody i sesje zaufane. |
| Tool Registry | Rejestr kontrolowanych narzędzi. |
| Memory Manager | Pamięć rozmów, użytkownika, systemu, projektów i zadań. |
| Voice Engine | STT, TTS i zarządzanie sesją głosową. |
| Vision | Zrzuty ekranu, OCR i analiza obrazu. |
| Plugin Host | Izolowane uruchamianie zaakceptowanych rozszerzeń. |
| Persistence | Lokalna baza danych, ustawienia i pliki aplikacji. |

### 13.2. Diagram architektury

```mermaid
flowchart TB
    U["Użytkownik"]
    UI["Desktop UI<br/>Kula · rozmowa · kafelek · ustawienia"]
    RT["Desktop Runtime<br/>IPC i integracja z Windows"]
    API["Lokalny Backend<br/>127.0.0.1"]
    CORE["AETHER Core"]
    AI["AI Engine"]
    AGENT["Agent Engine"]
    PERM["Permission Manager"]
    TOOLS["Tool Registry"]
    MEM["Memory Manager"]
    VOICE["Voice Engine"]
    VISION["Vision"]
    PLUGINS["Plugin Host"]
    DB[("SQLite / lokalne dane")]
    LOCAL["Lokalny runtime LLM"]
    CLOUD["Opcjonalny provider chmurowy"]
    STT["Speech-to-Text"]
    TTS["Text-to-Speech"]
    WIN["Windows Tools"]

    U --> UI
    UI <--> RT
    RT <--> API
    API --> CORE
    CORE <--> AI
    CORE <--> AGENT
    CORE <--> MEM
    CORE <--> VOICE
    CORE <--> VISION
    AGENT --> PERM
    PERM --> TOOLS
    TOOLS --> WIN
    TOOLS --> PLUGINS
    MEM <--> DB
    AI --> LOCAL
    AI -. "tylko po włączeniu" .-> CLOUD
    VOICE --> STT
    VOICE --> TTS
```

### 13.3. Przepływ polecenia

```mermaid
flowchart TD
    A["Polecenie tekstowe lub głosowe"] --> B["Rozpoznanie intencji"]
    B --> C["Pobranie kontekstu i pamięci"]
    C --> D["Plan zadania"]
    D --> E["Wybór narzędzia"]
    E --> F["Klasyfikacja ryzyka"]
    F --> G{"Czy wymagana zgoda?"}
    G -- "Tak" --> H["Pokaż prośbę o zgodę"]
    H --> I{"Zgoda udzielona?"}
    I -- "Nie" --> X["Zatrzymaj krok / zaproponuj alternatywę"]
    I -- "Tak" --> J["Wykonaj narzędzie"]
    G -- "Nie" --> J
    J --> K["Zweryfikuj wynik"]
    K --> L{"Czy warunek sukcesu spełniony?"}
    L -- "Tak" --> M["Zaktualizuj postęp i pamięć"]
    L -- "Nie" --> N["Ograniczona próba naprawy"]
    N --> O{"Naprawa się powiodła?"}
    O -- "Tak" --> M
    O -- "Nie" --> P["Zatrzymaj zadanie i wyjaśnij problem"]
    M --> Q{"Czy są kolejne kroki?"}
    Q -- "Tak" --> E
    Q -- "Nie" --> R["Raport końcowy"]
```

### 13.4. Komunikacja komponentów

Proponowany sposób komunikacji:

- Frontend ↔ Tauri: bezpieczne komendy IPC.
- Tauri ↔ Python: lokalny, uwierzytelniony kanał komunikacji.
- Backend ↔ Ollama: lokalne API.
- Backend ↔ SQLite: lokalna baza danych.
- Backend ↔ provider chmurowy: opcjonalne HTTPS.
- Backend ↔ Windows Tools: kontrolowane funkcje systemowe.
- Agent Engine ↔ Plugin Host: wersjonowany, ograniczony protokół.

Backend powinien nasłuchiwać wyłącznie na `127.0.0.1`, chyba że przyszła, świadomie zaprojektowana funkcja uzasadni inne rozwiązanie. Nie wolno wystawiać lokalnego API do sieci automatycznie.

### 13.5. Granice odpowiedzialności

- UI wyświetla stan i przekazuje intencje użytkownika; nie decyduje o uprawnieniach.
- AI proponuje plan; nie ma bezpośredniego dostępu do systemu.
- Agent Engine zarządza kolejnością i stanem kroków.
- Permission Manager podejmuje decyzję o zgodzie na operację według stałej polityki.
- Tool Registry udostępnia tylko jawnie zarejestrowane narzędzia.
- Narzędzia wykonują ograniczone operacje i zwracają ustrukturyzowane wyniki.
- Memory Manager przechowuje i odzyskuje kontekst, ale nie zastępuje bieżącej weryfikacji stanu systemu.

---

## 14. Proponowany stos technologiczny

Wszystkie pozycje w tej sekcji są kandydatami. Przed wyborem należy sprawdzić aktualne wersje, kompatybilność, licencję, wymagania systemowe, aktywność projektu i licencje dodatkowych modeli lub danych.

| Obszar | Kandydat | Rola | Status |
|---|---|---|---|
| Aplikacja desktopowa | Tauri 2 | Lekka aplikacja desktopowa i warstwa natywna. | Propozycja |
| Frontend | React + TypeScript | Komponentowy interfejs użytkownika. | Propozycja |
| Bundler | Vite | Środowisko developerskie i budowanie frontendu. | Propozycja |
| Stylowanie | Tailwind CSS | System stylowania interfejsu. | Propozycja |
| Animacje | Framer Motion / Motion | Animacja kuli i kafelka zadania. | Propozycja |
| Backend | Python + FastAPI | Lokalna logika, API i moduły agenta. | Propozycja |
| Lokalny runtime LLM | Ollama | Uruchamianie lokalnych modeli. | Propozycja |
| Baza danych | SQLite | Lokalna pamięć i historia. | Propozycja |
| Pamięć semantyczna | ChromaDB lub prostszy indeks | Wyszukiwanie semantyczne, jeśli okaże się potrzebne. | Opcjonalna propozycja |
| Speech-to-text | faster-whisper | Rozpoznawanie mowy. | Propozycja |
| Text-to-speech | Piper | Synteza mowy. | Propozycja |
| Automatyzacja Windows | pywinauto + PowerShell | Kontrolowane operacje w Windows. | Propozycja |
| Testy backendu | Pytest | Testy jednostkowe i integracyjne. | Propozycja |
| Testy frontendu | Vitest | Testy komponentów i logiki UI. | Propozycja |
| Kontrola wersji | Git + GitHub | Historia zmian i repozytorium. | Propozycja |

### 14.1. Dobór zależności

Nie należy instalować każdej biblioteki tylko dlatego, że znalazła się w tabeli. Każda zależność musi mieć uzasadnienie.

Przed dodaniem pakietu sprawdź:

1. Czy problem można rozwiązać prostszym kodem lub już istniejącą zależnością?
2. Czy projekt jest aktywnie utrzymywany?
3. Czy licencja pozwala na planowany sposób dystrybucji?
4. Czy licencja dotyczy także modeli, głosów i dodatkowych danych?
5. Czy biblioteka działa na Windows 11?
6. Czy nie powoduje niepotrzebnego wzrostu rozmiaru lub zużycia zasobów?
7. Czy istnieje alternatywa o mniejszym koszcie utrzymania?

### 14.2. Licencje i legalność

„Darmowe” nie zawsze oznacza „można używać bez żadnych ograniczeń”. Przed dystrybucją należy zweryfikować:

- licencje kodu bezpośrednich i pośrednich zależności;
- warunki używania i redystrybucji modeli AI;
- licencje poszczególnych głosów TTS;
- licencje danych i zasobów dołączonych do aplikacji;
- wymagane informacje o autorach i treści licencji.

Należy utrzymywać listę zależności i ich licencji. Nie wolno dołączać modelu lub głosu do instalatora bez sprawdzenia warunków jego dystrybucji.

---

## 15. Struktura repozytorium

Proponowane jest monorepozytorium. Foldery powinny powstawać stopniowo, kiedy będą potrzebne. Nie należy tworzyć pustej, rozbudowanej struktury wyłącznie dla wyglądu.

```text
AETHER/
│
├── apps/
│   └── desktop/
│       ├── src/
│       │   ├── components/
│       │   ├── pages/
│       │   ├── hooks/
│       │   ├── services/
│       │   ├── store/
│       │   ├── styles/
│       │   └── types/
│       ├── src-tauri/
│       └── package.json
│
├── backend/
│   ├── aether/
│   │   ├── api/
│   │   ├── core/
│   │   │   ├── orchestrator/
│   │   │   ├── agents/
│   │   │   └── permissions/
│   │   ├── ai/
│   │   │   ├── providers/
│   │   │   ├── prompts/
│   │   │   └── routing/
│   │   ├── memory/
│   │   ├── voice/
│   │   ├── vision/
│   │   ├── tools/
│   │   ├── integrations/
│   │   ├── plugins/
│   │   ├── database/
│   │   └── config/
│   ├── tests/
│   └── pyproject.toml
│
├── packages/
│   ├── shared-types/
│   ├── plugin-sdk/
│   └── protocol/
│
├── plugins/
│   ├── windows/
│   ├── browser/
│   └── spotify/
│
├── models/
│   └── README.md
│
├── scripts/
│
├── docs/
│   ├── SPEC.md
│   ├── ARCHITECTURE.md
│   ├── SECURITY.md
│   ├── ROADMAP.md
│   ├── DEVELOPMENT.md
│   └── ADR/
│
├── .github/
│   └── workflows/
│
├── .gitignore
├── AGENTS.md
├── README.md
└── LICENSE
```

### 15.1. Odpowiedzialność najważniejszych katalogów

| Katalog | Odpowiedzialność |
|---|---|
| `apps/desktop` | Interfejs i aplikacja desktopowa. |
| `backend/aether/core` | Orkiestracja, agent, uprawnienia i cykl życia zadań. |
| `backend/aether/ai` | Providerzy, routing i prompty AI. |
| `backend/aether/memory` | Pamięć i wyszukiwanie kontekstu. |
| `backend/aether/voice` | Nagrywanie, STT, TTS i sesje rozmowy. |
| `backend/aether/vision` | Zrzuty ekranu, OCR i analiza. |
| `backend/aether/tools` | Kontrolowane narzędzia Windows i programistyczne. |
| `backend/aether/integrations` | Połączenia z usługami zewnętrznymi. |
| `backend/aether/plugins` | Hostowanie i kontrola rozszerzeń. |
| `packages/protocol` | Wspólne kontrakty komunikacyjne. |
| `packages/plugin-sdk` | API dla rozszerzeń. |
| `plugins` | Konkretne rozszerzenia. |
| `models` | Dokumentacja modeli, konfiguracja i informacje licencyjne; bez przypadkowego commitowania dużych wag. |
| `docs` | Dokumentacja techniczna i decyzje architektoniczne. |

### 15.2. Dokumenty projektu

- `README.md` — główna specyfikacja i punkt wejścia.
- `SPEC.md` — szczegółowe wymagania funkcjonalne, jeśli specyfikacja będzie wymagała osobnego dokumentu.
- `ARCHITECTURE.md` — szczegóły implementacji i zależności między modułami.
- `SECURITY.md` — model zagrożeń, polityki i procedury.
- `ROADMAP.md` — aktualny status etapów i plan prac.
- `DEVELOPMENT.md` — konfiguracja środowiska developerskiego.
- `AGENTS.md` — zasady dla agentów programistycznych.
- `docs/ADR/` — decyzje architektoniczne wraz z uzasadnieniem.

Dokumenty dodatkowe nie mogą po cichu przeczyć temu README. W przypadku zmiany ustaleń należy zaktualizować główną specyfikację.

---

## 16. Ustawienia, uruchamianie i zamykanie

### 16.1. Uruchamianie aplikacji

AETHER powinien:

- uruchamiać się jako zwykła aplikacja Windows;
- sprawdzać dostępność lokalnego backendu i wymaganych modułów;
- wykrywać, czy lokalny provider AI jest dostępny;
- pokazywać czytelny status, jeśli model lub narzędzie nie jest zainstalowane;
- nie uruchamiać mikrofonu automatycznie;
- nie uruchamiać niepotrzebnych modułów w tle.

### 16.2. Autostart

Autostart jest opcjonalny i powinien być:

- domyślnie wyłączony;
- konfigurowalny w ustawieniach;
- realizowany zgodnie ze standardowym mechanizmem Windows;
- łatwy do wyłączenia;
- niezależny od aktywacji mikrofonu.

Włączenie autostartu nie może oznaczać automatycznego rozpoczęcia nasłuchiwania.

### 16.3. Zamykanie aplikacji

Przy zamykaniu AETHER powinien:

- poinformować o aktywnym zadaniu;
- umożliwić bezpieczne zatrzymanie lub anulowanie;
- zapisać stan zadania, jeśli nadaje się do późniejszego wznowienia;
- zakończyć własne procesy i zwolnić używane zasoby;
- zakończyć sesję głosową i wyłączyć mikrofon;
- nie kończyć przypadkowo usług lub procesów, z których korzystają inne aplikacje.

Nie należy automatycznie zamykać zewnętrznego Ollama lub innych współdzielonych usług, jeśli nie zostały uruchomione i zarządzane wyłącznie przez AETHER-a.

### 16.4. Zachowanie okna

Sposób zachowania aplikacji po zamknięciu okna, np. wyjście z programu lub minimalizacja do zasobnika, pozostaje do rozstrzygnięcia podczas projektowania. Nie należy narzucać jednego zachowania bez sprawdzenia preferencji.

### 16.5. Diagnostyka

Ustawienia powinny pokazywać co najmniej:

- status backendu;
- dostępność wybranego modelu;
- status mikrofonu i TTS;
- dostępność narzędzi Windows;
- wersje najważniejszych komponentów;
- stan pamięci i bazy danych;
- ostatnie błędy;
- podstawowe wykorzystanie zasobów.

---

## 17. Ograniczenia sprzętowe i wydajność

### 17.1. Sprzęt docelowy

Projekt powinien być rozwijany z uwzględnieniem następującej konfiguracji użytkownika:

| Podzespół | Konfiguracja |
|---|---|
| System | Windows 11 Pro |
| Procesor | AMD Ryzen 3 3200G, 4 rdzenie / 4 wątki |
| RAM | 16 GB DDR4 |
| Karta graficzna | NVIDIA GeForce GTX 1650 SUPER, 4 GB VRAM |
| Grafika zintegrowana | AMD Vega 8 |
| Dysk | Lokalne dyski SSD |

Dokładna konfiguracja może się zmieniać. AETHER powinien umieć wykrywać aktualny sprzęt, zamiast polegać wyłącznie na danych zapisanych w dokumentacji.

### 17.2. Konsekwencje dla projektu

- Należy preferować małe i skwantyzowane modele.
- Trzeba testować zarówno inferencję na GPU, jak i CPU.
- Nie należy zakładać, że model wymagający dużej ilości VRAM będzie działał płynnie.
- Nie należy uruchamiać wielu ciężkich modeli jednocześnie.
- Modele powinny być ładowane na żądanie.
- Nieaktywne moduły głosu i Vision powinny pozostawać wyłączone.
- Nie należy stale odpytywać podzespołów, jeśli użytkownik nie potrzebuje monitoringu.
- Interfejs i animacje powinny mieć niewielki narzut.
- Długie zadania powinny raportować postęp bez blokowania interfejsu.

### 17.3. Zarządzanie zasobami AI

AI Engine powinien:

- monitorować dostępność pamięci i VRAM;
- uwzględniać rozmiar i wymagania modelu;
- ograniczać liczbę równocześnie aktywnych modeli;
- zwalniać zasoby po zakończeniu zadania, jeśli to bezpieczne;
- umożliwiać zmianę modelu na lżejszy;
- pokazywać czytelny komunikat, gdy zadanie przekracza możliwości sprzętu.

### 17.4. Benchmark przed wyborem modelu

Nie należy wybierać modelu wyłącznie na podstawie nazwy lub popularności. Każdy kandydat powinien zostać sprawdzony pod kątem:

- zużycia RAM i VRAM;
- czasu do pierwszego tokenu;
- szybkości generowania;
- jakości rozumienia poleceń po polsku;
- jakości planowania narzędzi;
- stabilności dłuższych zadań;
- zużycia zasobów podczas współbieżnej pracy interfejsu i backendu.

---

## 18. Obsługa błędów i samonaprawa

### 18.1. Ustalona strategia

Gdy AETHER napotka problem:

1. identyfikuje błąd i zbiera potrzebne informacje;
2. ocenia, czy można bezpiecznie podjąć próbę naprawy;
3. wykonuje ograniczoną próbę naprawy;
4. ponownie sprawdza rezultat;
5. jeśli problem nadal występuje, zatrzymuje zadanie;
6. przedstawia użytkownikowi przyczynę, wykonane próby i możliwe rozwiązania.

AETHER nie może ponawiać nieudanych prób bez końca ani wykonywać kolejnych ryzykownych zmian tylko po to, aby „spróbować jeszcze raz”.

### 18.2. Limity prób

Domyślna polityka implementacyjna powinna ograniczać naprawę do jednej kontrolowanej próby na dany błąd, a następnie jednej weryfikacji rezultatu. Zwiększenie limitu wymaga uzasadnienia i nie może dotyczyć operacji destrukcyjnych.

To bezpieczny punkt startowy do implementacji; szczegółowe limity mogą być później konfigurowane dla konkretnych, dobrze rozpoznanych klas błędów.

### 18.3. Czego agent nie może robić podczas naprawy

- powtarzać identycznego, nieudanego polecenia bez zmiany warunków;
- usuwać danych w celu „oczyszczenia problemu” bez zgody;
- instalować przypadkowych pakietów lub programów bez potwierdzenia;
- zmieniać uprawnień systemowych;
- wyłączać zabezpieczeń;
- zmieniać gałęzi lub resetować repozytorium bez zgody;
- kontynuować zadania, jeśli nie potrafi określić stanu po nieudanej operacji.

### 18.4. Raport błędu

Raport powinien zawierać:

- krok, na którym wystąpił problem;
- narzędzie i typ operacji;
- bezpieczny fragment komunikatu błędu;
- wykonane próby naprawy;
- wynik ponownej weryfikacji;
- możliwe przyczyny;
- proponowane rozwiązania;
- informację, czy stan systemu został zmieniony.

---

## 19. Testowanie i jakość

### 19.1. Zasada ogólna

Każdy moduł powinien mieć testy dopasowane do jego odpowiedzialności. Nie wolno polegać wyłącznie na ręcznym sprawdzeniu interfejsu ani na tym, że model „wydaje się działać”.

### 19.2. Rodzaje testów

| Rodzaj | Zakres |
|---|---|
| Testy jednostkowe | Logika planowania, walidacja argumentów, pamięć, klasyfikacja ryzyka. |
| Testy integracyjne | Komunikacja frontend–backend, backend–provider, baza danych i narzędzia. |
| Testy UI | Kula, stany, kafelek postępu, zgody i ustawienia. |
| Testy end-to-end | Pełne zadania od polecenia do zweryfikowanego wyniku. |
| Testy bezpieczeństwa | Próby obejścia uprawnień, dostęp poza zakresem, błędne manifesty pluginów. |
| Testy wydajności | RAM, VRAM, CPU, uruchamianie modeli i responsywność UI. |
| Testy odporności | Timeouty, brak modelu, brak mikrofonu, brak sieci i nieoczekiwane zakończenie procesu. |

### 19.3. Wymagane testy bezpieczeństwa

Należy sprawdzić m.in.:

- czy R0 nie może modyfikować danych;
- czy R1 jest ograniczony do dozwolonych działań;
- czy R2 wymaga potwierdzenia albo poprawnie działającej sesji zaufanej;
- czy R3 wymaga osobnej zgody;
- czy R4 jest blokowany w domyślnej konfiguracji;
- czy plugin nie może sam nadać sobie uprawnień;
- czy model nie może wykonać dowolnego polecenia powłoki;
- czy lokalne API nie jest dostępne z sieci;
- czy anulowanie zadania zatrzymuje dalsze kroki;
- czy sekrety nie pojawiają się w logach.

### 19.4. Testy danych i plików

- Testy operacji plikowych powinny używać katalogów tymczasowych i danych testowych.
- Testy usuwania i nadpisywania nie mogą operować na prywatnych danych użytkownika.
- Testy Git powinny używać testowego repozytorium.
- Testy instalacji i integracji powinny mieć tryb dry-run, jeśli to możliwe.

### 19.5. Definicja ukończenia funkcji

Funkcję można uznać za gotową, gdy:

- implementacja istnieje;
- działa na docelowym środowisku;
- ma testy;
- błędy są obsłużone;
- uprawnienia są prawidłowo kontrolowane;
- UI pokazuje rzeczywisty stan;
- dokumentacja odpowiada implementacji.

---

## 20. Plan realizacji

Etapy są uporządkowane zależnościami. Nie należy implementować wszystkich modułów jednocześnie. Każdy etap ma zakończyć się działającą wersją.

### Status realizacji etapów i szybkie uruchomienie

| Etap | Nazwa | Status |
|---|---|---|
| Etap 0 | Inspekcja i przygotowanie projektu | **Ukończony** |
| Etap 1 | Fundament aplikacji (FastAPI `127.0.0.1`, SQLite, React/Vite/Tailwind, proxy bezpieczeństwa) | **Ukończony** (`21fe5fa`) |
| Etap 2 | Minimalistyczny interfejs AETHER, orkiestracja zadań, kafelek, Activity i Settings | **Ukończony** (`90e2504`) |
| Etap 3 | AI Engine w trybie lokalnym (Ollama adapter, routing, SSE, SQLite v3) | **Ukończony** (`bd98ab5`, zweryfikowany z lokalną Ollamą `0.40.21` + `qwen2.5:1.5b` na GPU) |
| Etap 4 | Tool Registry i system bezpieczeństwa (Permission Manager R0–R4, zgody jednorazowe, sesje zaufane, SQLite v4) | **Ukończony** (`0c176a2`) |
| Etap 5 | Windows Control (informacje systemowe, allowlista aplikacji, wyszukiwanie/odczyt/zapis plików, kontrolowany terminal) | **Ukończony** (`8b00691`) |
| Etap 6 | Agent Engine i wykonywanie zadań (planowanie wieloetapowe, stany kroków, pauza/wznowienie, weryfikacja, samonaprawa §18, SQLite v5) | **Ukończony** (`497dfba`) |
| Etap 7 | Memory System i odzyskiwanie sesji (+ routing LLM-first z katalogiem JSON, dymek czatu HUD i opcjonalny provider Google Gemini, SQLite v6) | **Ukończony** |
| Etap 8 | Voice Engine (push-to-talk, Conversation Mode, wybór głosu/szybkości/głośności, przerywanie, czyszczenie zasobów) | **Zaimplementowany i przetestowany automatycznie** *(wymaga ręcznego testu mikrofonu/TTS na Windows 11)* |
| Etap 9 | Vision (jednorazowa analiza ekranu/obrazu na żądanie, OCR, wyjaśnianie błędów, `vision.analyze_screen` w Tool Registry) | **Zaimplementowany i przetestowany automatycznie** *(wymaga ręcznego testu zrzutu ekranu/OCR na Windows 11)* |
| Etap 10 | System pluginów (manifest v1.0, walidacja AST, podproces `python -I`, jawna akceptacja, SHA-256 tamper detection, 2 pluginy R0) | **Ukończony** *(podproces Python nie zastępuje pełnego OS sandboxa)* |
| Etap 11 | Stabilizacja, audyt bezpieczeństwa 1.0 (§19.3) i dokumentacja (`docs/DEVELOPMENT.md`, `docs/SECURITY.md`) | **Audyt i dokumentacja ukończone** *(instalator Windows i końcowy benchmark sprzętowy oczekują na Windows 11)* |

**Uruchamianie lokalne (Windows 11, PowerShell `ExecutionPolicy: Restricted`):**

```cmd
scripts\dev.cmd
```

Po uruchomieniu interfejs dostępny jest pod adresem `http://127.0.0.1:5173`, a lokalny backend nasłuchuje wyłącznie na `http://127.0.0.1:8765` z jednorazowym tokenem sesyjnym wstrzykiwanym po stronie procesu Node/Vite.

**Uruchamianie testów:**

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
npm.cmd --prefix apps\desktop run typecheck
npm.cmd --prefix apps\desktop test
npm.cmd --prefix apps\desktop run build
```

**Opcjonalne uruchomienie lokalnego modelu AI (Etap 3):**

1. Zainstaluj [Ollama](https://ollama.com) dla Windows.
2. Pobierz lekki model dopasowany do 4 GB VRAM (GTX 1650 SUPER), np.:
   - `ollama pull qwen2.5:1.5b` (~1.0 GB, licencja Apache-2.0), lub
   - `ollama pull qwen2.5:3b` (~1.9 GB, Qwen Research License — niekomercyjna).
3. Wybierz pobrany model w zakładce **Settings** w interfejsie AETHER.

### Etap 0 — Inspekcja i przygotowanie projektu `[Ukończony]`

**Zakres:**

- sprawdzenie istniejącego repozytorium;
- sprawdzenie struktury, gałęzi, zmian i dokumentacji;
- wybór i uzasadnienie minimalnego stosu;
- przygotowanie zasad pracy agentów;
- opis architektury pierwszej wersji.

**Kryteria ukończenia:**

- znany jest aktualny stan repozytorium;
- nie ma przypadkowo nadpisanych danych;
- istnieje krótki, zatwierdzony plan pierwszego przyrostu;
- decyzje technologiczne są zapisane wraz z uzasadnieniem.

### Etap 1 — Fundament aplikacji `[Ukończony]`

**Zakres:**

- minimalna aplikacja desktopowa;
- uruchamianie backendu;
- bezpieczna komunikacja;
- podstawowa konfiguracja i logowanie błędów.

**Kryteria ukończenia:**

- aplikacja uruchamia się na Windows 11;
- frontend komunikuje się z backendem;
- backend działa lokalnie i nie jest wystawiony do sieci;
- brak wymagania płatnego API;
- podstawowe testy przechodzą.

### Etap 2 — Minimalistyczny interfejs AETHER `[Ukończony]`

**Zakres:**

- centralna kula;
- pole tekstowe na polecenia;
- podstawowe animacje stanów;
- jeden główny kafelek zadania;
- widoki Assistant, Activity i Settings w podstawowym zakresie.

**Kryteria ukończenia:**

- kula i pole tekstowe działają;
- stany interfejsu odpowiadają rzeczywistemu stanowi aplikacji;
- kafelek potrafi pokazać przykładowy stan zadania z prawdziwego backendu;
- UI pozostaje responsywny.

### Etap 3 — AI Engine w trybie lokalnym `[Ukończony]`

**Zakres:**

- adapter do lokalnego providera;
- wybór modelu;
- obsługa kontekstu;
- streaming odpowiedzi;
- błędy braku lub niedostępności modelu;
- podstawowy routing.

**Kryteria ukończenia:**

- AETHER prowadzi rozmowę z lokalnym modelem;
- brak modelu jest jasno komunikowany;
- model można zmienić przez konfigurację;
- podstawowe działanie nie wymaga chmury.

### Etap 4 — Tool Registry i system bezpieczeństwa `[Ukończony]`

**Zakres:**

- kontrakt narzędzia;
- rejestr narzędzi;
- Permission Manager;
- poziomy R0–R4;
- ekran zgody;
- Activity Center;
- logowanie decyzji i rezultatów.

**Kryteria ukończenia:**

- narzędzia są wywoływane wyłącznie przez rejestr;
- uprawnienia są sprawdzane przed wykonaniem;
- R3 wymaga potwierdzenia;
- R4 jest blokowane domyślnie;
- model nie może zmienić polityki bezpieczeństwa.

### Etap 5 — Windows Control `[Ukończony]`

**Zakres:**

- uruchamianie zatwierdzonych aplikacji;
- odczyt wybranych informacji systemowych;
- wyszukiwanie i odczyt plików;
- ograniczone tworzenie i modyfikowanie plików;
- pierwsze kontrolowane polecenia terminala.

**Kryteria ukończenia:**

- AETHER potrafi wykonać kilka rzeczywistych, dozwolonych operacji;
- operacje są ograniczone do zdefiniowanego zakresu;
- wynik jest niezależnie weryfikowany;
- operacje ryzykowne wymagają zgody.

### Etap 6 — Agent Engine i wykonywanie zadań `[Ukończony]`

**Zakres:**

- planowanie wieloetapowe;
- stany kroków;
- wykonywanie zadań;
- prezentowanie postępu na jednym kafelku;
- pauza, anulowanie i wznowienie;
- weryfikacja warunków sukcesu.

**Kryteria ukończenia:**

- AETHER wykonuje zadanie składające się z kilku kroków;
- status kafelka odpowiada rzeczywistym krokom;
- użytkownik może zatrzymać zadanie;
- agent nie oznacza niezweryfikowanych rezultatów jako gotowe.

### Etap 7 — Memory System i odzyskiwanie sesji `[Ukończony]`

**Zakres:**

- historia rozmów;
- pamięć długoterminowa;
- pamięć projektowa, systemowa i zadań;
- wyszukiwanie kontekstu;
- przegląd, edycja i usuwanie wspomnień;
- odzyskiwanie ostatniego zadania.

**Kryteria ukończenia:**

- pamięć jest zapisywana lokalnie;
- AETHER potrafi odnaleźć wcześniejsze zadanie;
- po ponownym uruchomieniu proponuje wznowienie ostatniego aktywnego zadania;
- przed wznowieniem sprawdza stan środowiska;
- użytkownik może przeglądać i usuwać pamięć.

### Etap 8 — Voice Engine `[Zaimplementowany — testy automatyczne / weryfikacja sprzętowa Windows 11 oczekuje]`

**Zakres:**

- przycisk i skrót push-to-talk;
- rozpoznawanie mowy;
- kontynuowana sesja rozmowy;
- synteza mowy;
- wybór głosu i szybkości;
- przerywanie odpowiedzi;
- prawidłowe wyłączanie mikrofonu po zakończeniu sesji.

**Kryteria ukończenia:**

- mikrofon jest domyślnie wyłączony;
- sesja zaczyna się wyłącznie po aktywacji;
- po odpowiedzi AETHER nadal nasłuchuje w aktywnej sesji;
- użytkownik może zakończyć sesję;
- po zakończeniu mikrofon nie pozostaje aktywny.

### Etap 9 — Vision `[Zaimplementowany — testy automatyczne / weryfikacja sprzętowa Windows 11 oczekuje]`

**Zakres:**

- zrzuty ekranu na żądanie;
- OCR;
- analiza widocznych elementów;
- wyjaśnianie błędów i komunikatów.

**Kryteria ukończenia:**

- użytkownik jawnie uruchamia analizę;
- ekran nie jest nagrywany w tle;
- zrzuty nie są wysyłane do chmury domyślnie;
- wyniki analizy są przedstawiane jako obserwacje, a nie pewniki bez podstaw.

### Etap 10 — Rozszerzenia i integracje `[Ukończony — rdzeń systemu pluginów + 2 pluginy R0]`

**Zakres:**

- manifest pluginu;
- API rozszerzeń;
- walidacja i testy izolowane;
- proces akceptacji i aktywacji;
- pierwsze integracje, np. przeglądarka, Spotify i GitHub.

**Kryteria ukończenia:**

- plugin nie może aktywować się samodzielnie;
- wymagane uprawnienia są deklarowane i walidowane;
- plugin przechodzi testy przed aktywacją;
- integracje są opcjonalne;
- brak integracji nie blokuje podstawowych funkcji.

### Etap 11 — Stabilizacja i AETHER 1.0 `[Audyt bezpieczeństwa i dokumentacja ukończone / instalator i testy sprzętowe Windows 11 oczekują]`

**Zakres:**

- testy całościowe;
- poprawa wydajności;
- diagnostyka;
- obsługa typowych błędów;
- instalator Windows;
- dokumentacja;
- końcowy audyt uprawnień, zależności i licencji.

**Kryteria ukończenia:**

- wszystkie wymagania AETHER 1.0 mają implementację i testy;
- aplikacja działa stabilnie na docelowym sprzęcie;
- instalacja i usuwanie są udokumentowane;
- dane użytkownika można przeglądać i usuwać;
- nie ma znanych błędów krytycznych bezpieczeństwa.

---

## 21. Kryteria ukończenia AETHER 1.0

AETHER 1.0 można uznać za gotowy do codziennego używania, kiedy spełnia wszystkie poniższe warunki (poniższa lista rozróżnia elementy zweryfikowane testami automatycznymi od weryfikacji na docelowym sprzęcie Windows 11):

- [x] Uruchamia się na Windows 11 *(zweryfikowano Etapy 1–7 na Windows 11; końcowy test smoke Etapów 8–11 oraz instalator Windows oczekują na uruchomienie na docelowym PC)*.
- [x] Podstawowe funkcje nie wymagają płatnego API ani abonamentu.
- [x] Działa z lokalnym modelem AI *(Ollama + `qwen2.5:1.5b` zweryfikowane na GPU w Etapie 3; routing LLM-first przetestowany z mockami w CI — benchmark z katalogiem JSON na GTX 1650 SUPER oczekuje na test lokalny)*.
- [x] Architektura umożliwia opcjonalne podłączenie providera chmurowego *(Google AI Studio / Gemini API, domyślnie wyłączony, klucz poza repo i SQLite, przetestowane z mockami HTTP)*.
- [x] Obsługuje rozmowę tekstową *(wraz z dymkiem czatu w HUD wokół Orba)*.
- [x] Obsługuje głos z push-to-talk i kontynuowaną sesją *(zaimplementowane i przetestowane z mockami AudioInput/STT/TTS/AudioOutput; ręczna weryfikacja fizycznego mikrofonu/TTS na Windows 11 oczekuje)*.
- [x] Umożliwia wybór głosu i szybkości mówienia *(profile głosów, szybkość `0.5x–2.0x`, głośność, przerywanie odpowiedzi)*.
- [x] Potrafi wykonywać dozwolone polecenia Windows.
- [x] Ma kontrolowany rejestr narzędzi *(z eksportem katalogu JSON i obsługą dynamicznego rejestrowania/wyrejestrowywania pluginów)*.
- [x] Posiada system uprawnień R0–R4.
- [x] Posiada ograniczoną czasowo sesję zaufaną.
- [x] Nie pozwala AI samodzielnie przyznawać sobie uprawnień.
- [x] Realizuje zadania wieloetapowe.
- [x] Pokazuje bieżące zadanie i kroki na jednym głównym kafelku.
- [x] Umożliwia zatrzymanie wykonywania.
- [x] Weryfikuje rezultaty działań.
- [x] Posiada lokalną pamięć długoterminową.
- [x] Potrafi odnajdywać i wznawiać wcześniejsze zadania.
- [x] Umożliwia analizę zrzutów ekranu na żądanie *(zaimplementowane z OCR, wyjaśnianiem błędów, `vision.analyze_screen` i twardą blokadą nagrywania w tle/chmury; ręczna weryfikacja przechwytywania ekranu i Tesseract OCR na Windows 11 oczekuje)*.
- [x] Posiada historię aktywności.
- [x] Umożliwia zarządzanie pamięcią i usuwanie danych.
- [x] Obsługuje rozszerzenia przez kontrolowany proces akceptacji *(manifest v1.0, walidacja AST, testy w podprocesie `python -I`, SHA-256 tamper detection, 2 przykładowe pluginy R0 domyślnie wyłączone)*.
- [x] Ma testy automatyczne i testy bezpieczeństwa *(Pytest + pełny zestaw audytowy §19.3 + Vitest + TypeScript + Vite build)*.
- [x] Posiada dokumentację instalacji, konfiguracji i rozwoju *(`docs/DEVELOPMENT.md`, `docs/SECURITY.md`, `docs/ADR/0001–0012`)*.
- [ ] Końcowa weryfikacja sprzętowa na docelowym Windows 11 (fizyczny mikrofon/TTS, zrzut ekranu OS + lokalny OCR, benchmark LLM-first na GTX 1650 SUPER 4 GB VRAM) oraz pakiet instalacyjny Windows.

---

## Roadmapa AETHER (1.1 / 1.2 / 2.0)

Rozwój po rdzeniu AETHER 1.0 jest podzielony na trzy etapy rozszerzające sprawczość agenta bez naruszania zasady *local-first* i modelu bezpieczeństwa R0–R4:

| Wersja | Nazwa / motyw przewodni | Status | Zakres |
|---|---|---|---|
| **AETHER 1.1** | **Fundamenty („Uniwersalne Ręce”)** | **Ukończone** *(zweryfikowane testami automatycznymi; weryfikacja sprzętowa Windows 11 oczekuje)* | **1. Ephemeral Python Sandbox (`sandbox.run_ephemeral_script`)**: statyczna walidacja AST (blokada sieci, `subprocess`, refleksji/dunder, ucieczek ze ścieżek), izolowany podproces `python -I` z okrojonym środowiskiem i limitem czasu/wyjścia, monotoniczna eskalacja R2 (odczyt) → R3 (zapis), obowiązkowa zgoda i podgląd kodu + 2-liniowe podsumowanie w HUD.<br>**2. Deep Windows Control**: okienka i snap (`windows.windows`, R1), głośność główna i per-aplikacja (`windows.audio`, R1), procesy Top CPU/RAM i zamykanie z twardą blokadą R4 dla procesów krytycznych (`windows.processes`, R1/R2/R4), schowek z maskowaniem sekretów (`windows.clipboard`, R1/R2) oraz diagnostyka sieci i GPU (`windows.net_gpu_diag`, R1).<br>**3. Heavy Brain — Smart Escalation (Google Gemini API)**: wykrywanie złożonych zadań (skrypty sandbox, plany wieloetapowe) i przełącznik Heavy Brain przy Orbie, obowiązkowe maskowanie sekretów przed wysłaniem, jednorazowa zgoda R2 (zero automatycznego wysyłania poza `127.0.0.1`), uczciwa obsługa braku klucza API z przejściem do Settings oraz **w 100% lokalna walidacja AST / Tool Registry / R0–R4 i wykonanie**. |
| **AETHER 1.2** | **Oczy, Sieć i Uczenie się** | **Ukończone** *(zweryfikowane testami automatycznymi; weryfikacja sprzętowa Windows 11 oczekuje)* | **1. Windows UI Automation (`windows.ui_automation`)**: adapter platformowy (`WindowsUIAutomationAdapter` + uczciwy `LinuxFallbackUIAutomationAdapter`), odczyt drzewa dostępności (Accessibility Tree) i tekstu okien (`R2`), kontrolowane kliknięcia i wpisywanie tekstu z podglądem celu (`R3`) oraz twarda lista blokad (`R4`) dla menedżerów haseł, bankowości, okien Incognito/Prywatnych i ekranów UAC/logowania.<br>**2. Lokalny Agent Przeglądarkowy (`browser.agent`)**: izolowany, czysty efemeryczny profil Playwright (domyślnie headless lub widoczne okno na żądanie), twardy timeout, rygorystyczna ochrona przed SSRF (`R4`), odczyt i wyszukiwanie dokumentacji (`R2`), operacje mutujące z podglądem (`R3`), maskowanie sekretów oraz uczciwa diagnostyka braku binarki Chromium.<br>**3. Pamięć Proceduralna (Playbooki — Poziom 1 samorozwoju)**: niedestrukcyjna migracja SQLite tworząca tabelę `playbooks`, serwis `PlaybookService` z twardą blokadą sekretów, narzędzia `R1` (`memory.save_playbook`, `memory.list_playbooks`, `memory.delete_playbook`), kompaktowe doradcze wskazówki dla routera/planera (bez omijania uprawnień `R0`–`R4`) oraz zarządzanie playbookami w Ustawieniach.<br>**4. Samonaprawiająca się Fabryka Pluginów (Self-Healing Skills — Poziom 2 samorozwoju)**: `backend/aether/plugins/factory.py` oraz narzędzie `plugins.create_skill` (`R2` lokalnie / `R3` z opcjonalną eskalacją Heavy Brain za jednorazową zgodą `R2`), statyczna walidacja AST przed uruchomieniem kodu, izolowana pętla testów `python -I` (`pytest`) z twardym limitem maks. 3 prób samonaprawy oraz pakowanie w Manifest `1.0` domyślnie wyłączone (`enabled=false`, zero auto-aktywacji) do ręcznego **Zainstaluj / Akceptuj** w HUD i Ustawieniach.<br>**5. Taktyczne odświeżenie HUD-a**: ostrzejsza geometria ze ściętymi narożnikami (chamfered/beveled), wyższy kontrast ciemnej palety (`#0A0B0E`/`#101114` + `#7B3FE4`/`#9275E8`), reaktywny taktyczny skaner Orba i precyzyjne złącza SVG oraz telemetria monospace (`R0`–`R4`) bez efektów tęczowego RGB. |
| **AETHER 2.0** | **Autonomiczny Operator i Ekosystem** | Planowane | Półautonomiczne długotrwałe przepływy pracy (multi-step workflows z punktami kontrolnymi i bezpiecznym wznawianiem), kontrolowane generowanie i testowanie własnych pluginów przez AETHER (z obowiązkową akceptacją użytkownika), opcjonalne integracje zewnętrzne (GitHub, kalendarz, Spotify) oraz dopracowany instalator Windows 11 z auto-diagnostyką sprzętu. |

---

## 22. Ryzyka i kwestie do rozstrzygnięcia

Poniższe kwestie wymagają decyzji lub walidacji. Nie należy przedstawiać ich jako zatwierdzonych wyborów użytkownika.

| Temat | Co trzeba ustalić |
|---|---|
| Framework desktopowy | Czy Tauri 2 jest najlepszym wyborem po inspekcji repozytorium i testach na Windows? |
| Backend | Czy osobny proces Python/FastAPI jest uzasadniony, czy część funkcji lepiej umieścić w warstwie natywnej? |
| Model lokalny | Który model zapewnia najlepszy kompromis między polskim językiem, planowaniem narzędzi i wydajnością? |
| Provider lokalny | Czy Ollama spełnia wymagania, czy lepszy będzie inny runtime? |
| Pamięć semantyczna | Czy SQLite wystarczy na początek, a ChromaDB będzie potrzebne dopiero później? |
| Głos | Które silniki STT/TTS i które konkretne głosy mają odpowiednie licencje i jakość? |
| Sesja zaufana | Jaki ma być domyślny czas trwania oraz jakie dokładnie operacje R2 można objąć jej zakresem? |
| Plugin sandbox | Jaka izolacja jest realnie dostępna na docelowym Windows 11 Pro i jakie ma ograniczenia? |
| Zachowanie okna | Czy zamknięcie okna ma kończyć program, czy minimalizować go do zasobnika? |
| Monitoring sprzętu | Które dane systemowe mają być dostępne i jak często mogą być odświeżane? |
| Chmura | Którzy providerzy będą opcjonalnie obsługiwani i jakie informacje użytkownik ma widzieć przed wysłaniem danych? |

### 22.1. Ryzyka, których nie wolno ignorować

- Model AI może wygenerować błędny plan lub niepoprawne argumenty narzędzia.
- Samo sprawdzenie składni pluginu nie dowodzi, że jest on bezpieczny.
- Kontrola UI Automation może być zawodna, jeśli aplikacja docelowa zmieni interfejs.
- Zewnętrzne API i darmowe limity mogą się zmienić lub zniknąć.
- Lokalny model może działać zbyt wolno na dostępnym sprzęcie.
- Rozpoznawanie mowy i OCR mogą popełniać błędy.
- Pamięć może przechowywać nieaktualne informacje; zawsze trzeba weryfikować stan systemu.
- Automatyczne naprawianie problemów może pogorszyć sytuację, jeśli nie jest ograniczone i kontrolowane.

---

## 23. Instrukcja dla Antigravity

Ta sekcja jest instrukcją pracy dla agenta programistycznego Antigravity. Jej celem jest utrzymanie zgodności implementacji z wizją AETHER-a i zapobieganie nieuzasadnionym zmianom.

### 23.1. Rola agenta

Jesteś agentem programistycznym pomagającym rozwijać projekt AETHER — osobistego asystenta komputerowego dla Windows 11.

Twoim zadaniem jest stopniowe budowanie działającego produktu zgodnie z tym README. Nie tworzysz własnej, alternatywnej wizji AETHER-a i nie traktujesz projektu jako zwykłego chatbota.

### 23.2. Zasady przed rozpoczęciem pracy

Przed jakąkolwiek zmianą:

1. Przeczytaj całe `README.md`.
2. Sprawdź `AGENTS.md`, jeśli istnieje.
3. Przeanalizuj aktualną strukturę repozytorium.
4. Sprawdź istniejące pliki, konfiguracje, zależności i testy.
5. Sprawdź status Git, aktualną gałąź i niezatwierdzone zmiany.
6. Zidentyfikuj, które funkcje są już zaimplementowane, częściowe lub nieistniejące.
7. Porównaj stan projektu ze specyfikacją.
8. Nie zakładaj, że repozytorium jest puste lub że można bezpiecznie wygenerować je od zera.

Nie pytaj użytkownika ponownie o informacje, które są już w README lub istniejących plikach projektu.

### 23.3. Pierwsze zadanie Antigravity

**Pierwszym zadaniem jest wyłącznie analiza środowiska i zaproponowanie pierwszego rozsądnego etapu.**

W pierwszej odpowiedzi przedstaw:

- wykrytą strukturę repozytorium;
- używane technologie i ich wersje;
- stan Git i istniejące zmiany;
- działające elementy projektu;
- brakujące elementy względem specyfikacji;
- potencjalne konflikty, ryzyka i niepewności;
- rekomendowany, mały pierwszy etap;
- pliki, które wymagałyby zmiany;
- testy, które potwierdzą ukończenie etapu.

Na tym etapie **nie przebudowuj projektu i nie implementuj całego AETHER-a**. Najpierw przedstaw analizę i plan. Nie wykonuj zmian w plikach, dopóki użytkownik nie zaakceptuje zakresu pierwszego etapu.

### 23.4. Planowanie pracy

Po zatwierdzeniu etapu:

- podziel pracę na małe, logiczne zadania;
- określ kryteria akceptacji przed implementacją;
- identyfikuj zależności między modułami;
- unikaj wdrażania kilku dużych funkcji jednocześnie;
- preferuj najmniejszą zmianę, która daje działający rezultat;
- aktualizuj plan po wykryciu nieprzewidzianych problemów.

Nie implementuj wszystkich modułów naraz. Każdy etap powinien zostawić projekt w stanie możliwym do uruchomienia i przetestowania.

### 23.5. Ochrona istniejącego projektu

Bezwzględnie:

- nie usuwaj istniejących danych, plików ani historii;
- nie nadpisuj działającej implementacji bez uzasadnienia;
- nie wykonuj `git reset --hard`, `git clean`, wymuszonego checkoutu ani podobnych operacji bez wyraźnej zgody;
- nie usuwaj nieznanych plików, katalogów, branchy ani stashy;
- nie zmieniaj konfiguracji systemu użytkownika bez uzasadnienia i wymaganej zgody;
- nie wprowadzaj masowych zmian formatujących, jeśli nie są potrzebne do realizowanego etapu;
- nie przebudowuj architektury tylko dlatego, że inny wariant jest dla Ciebie wygodniejszy.

Jeśli zastaniesz istniejące rozwiązanie inne niż opisane w propozycji technicznej, najpierw oceń je i przedstaw konsekwencje ewentualnej zmiany.

### 23.6. Zasady implementacji

- Traktuj to README jako główne źródło wymagań.
- Odróżniaj ustalone wymagania od propozycji technologicznych.
- Nie dodawaj zależności bez uzasadnienia.
- Sprawdzaj licencje zależności, modeli i zasobów.
- Nie umieszczaj sekretów w kodzie, logach ani repozytorium.
- Nie pozwalaj modelowi wywoływać dowolnej powłoki.
- Wykonuj operacje na komputerze przez kontrolowane narzędzia.
- Trzymaj logikę uprawnień poza modelem językowym.
- Nie aktywuj automatycznie wygenerowanych rozszerzeń.
- Uwzględniaj ograniczenia sprzętowe użytkownika.
- Nie uruchamiaj niepotrzebnie wielu modeli AI.
- Nie aktywuj mikrofonu poza sesją głosową.
- Nie wysyłaj danych do chmury bez świadomego włączenia providerów i odpowiedniego zakresu danych.

### 23.7. Testowanie i walidacja

Po każdej zmianie:

1. Uruchom testy dotyczące zmienionego modułu.
2. Uruchom testy integracyjne, jeśli zmiana wpływa na komunikację między modułami.
3. Sprawdź linting, formatowanie i typy, jeśli są skonfigurowane.
4. Uruchom aplikację lub odpowiedni test smoke.
5. Sprawdź, czy nie naruszono istniejących funkcji.
6. Sprawdź, czy obsłużono ścieżki błędów.
7. Zaktualizuj dokumentację.

Nie oznaczaj testu jako zaliczonego, jeśli go nie uruchomiłeś. Jeżeli test jest niemożliwy do uruchomienia, wyjaśnij dlaczego.

### 23.8. Raportowanie postępu

Po zakończeniu etapu podaj:

- co zostało zmienione;
- dlaczego zmiana była potrzebna;
- jakie pliki zostały dodane lub zmodyfikowane;
- jakie testy uruchomiono i z jakim wynikiem;
- czego nie udało się zrealizować;
- znane ryzyka i kompromisy;
- jaki jest najrozsądniejszy kolejny krok.

### 23.9. Zakaz pozornego ukończenia

Nie wolno:

- tworzyć pustych modułów i opisywać ich jako gotowych;
- zostawiać atrap UI bez działającej logiki i oznaczać funkcji jako zaimplementowanej;
- zastępować integracji rzeczywistej statyczną odpowiedzią testową w produkcyjnym przepływie;
- ignorować testów, które nie przechodzą;
- deklarować, że model, głos, plugin lub kontrola Windows działa, jeśli nie zostało to sprawdzone;
- ukrywać błędów przez wyciszanie wyjątków lub zwracanie fikcyjnego sukcesu.

### 23.10. Zmiany architektoniczne

Jeśli uznasz, że wymagana jest zmiana architektury:

1. opisz problem z obecnym rozwiązaniem;
2. przedstaw co najmniej jedną alternatywę;
3. wskaż wpływ na wydajność, bezpieczeństwo, licencje i utrzymanie;
4. opisz pliki i moduły, których dotyczy zmiana;
5. poczekaj na akceptację, jeśli zmiana jest istotna lub nieodwracalna;
6. zapisz zaakceptowaną decyzję w `docs/ADR/`.

Nie przedstawiaj własnych preferencji jako wymagań użytkownika.

### 23.11. Prompt startowy do Antigravity

Poniższy prompt można wkleić agentowi po otwarciu katalogu projektu:

```text
Pracujesz nad projektem AETHER. Głównym źródłem wymagań jest plik README.md.
Przeczytaj go w całości przed podjęciem jakichkolwiek działań.

AETHER jest osobistym asystentem komputerowym dla Windows 11.
Ma autonomicznie planować i wykonywać zadania na komputerze, ale wyłącznie
przez kontrolowane narzędzia i system uprawnień. Nie jest zwykłym chatbotem.

Twoje pierwsze zadanie:
1. Przeanalizuj całe repozytorium i jego aktualną strukturę.
2. Przeczytaj istniejącą dokumentację i konfiguracje.
3. Sprawdź aktualną gałąź Git, status zmian i niezatwierdzone pliki.
4. Ustal, co rzeczywiście działa, co jest częściowe, a czego brakuje.
5. Porównaj stan projektu z README.md.
6. Wypisz ryzyka, konflikty i niepewności.
7. Zaproponuj jeden mały, rozsądny pierwszy etap prac z kryteriami akceptacji
   oraz listą plików, które wymagałyby zmiany.

Na tym etapie NICZEGO NIE ZMIENIAJ. Nie generuj nowego projektu od zera,
nie usuwaj plików, nie przebudowuj architektury i nie implementuj całego
AETHER-a. Najpierw przedstaw analizę i rekomendację pierwszego etapu.

Zasady obowiązujące przez całą współpracę:
- README.md jest głównym źródłem prawdy o wymaganiach.
- Rozróżniaj ustalenia użytkownika i propozycje techniczne.
- Przed zmianami zawsze sprawdzaj aktualny kod, strukturę i stan Git.
- Nie usuwaj ani nie nadpisuj istniejących danych bez uzasadnienia i zgody.
- Nie wykonuj destrukcyjnych komend Git bez wyraźnej zgody.
- Dziel pracę na małe etapy, które kończą się działającą wersją.
- Każdą funkcję testuj i opisuj zgodnie z rzeczywistym stanem.
- Nigdy nie oznaczaj atrap, pustych modułów ani nieprzetestowanych funkcji
  jako gotowych.
- Nie wykonuj dowolnego kodu wygenerowanego przez model.
- Narzędzia systemowe muszą przechodzić przez Tool Registry i Permission Manager.
- Nie pozwalaj AI przyznawać sobie dodatkowych uprawnień.
- Nie aktywuj pluginów przed walidacją, testami i akceptacją użytkownika.
- Uwzględniaj poziomy ryzyka R0-R4, lokalność danych i ograniczenia sprzętowe.
- Nie uruchamiaj mikrofonu poza aktywną sesją push-to-talk.
- Nie korzystaj z płatnych API jako wymaganego elementu rozwiązania.
- Sprawdzaj licencje bibliotek, modeli, głosów i zasobów.
- Po każdej zmianie raportuj pliki, testy, wyniki, problemy i kompromisy.

Jeżeli README pozostawia szczegół nierozstrzygnięty, nie wymyślaj decyzji
użytkownika. Przedstaw propozycję i jej konsekwencje.
```

---

## 24. Przykładowy przepływ działania

### 24.1. Polecenie: uruchom VS Code

```mermaid
sequenceDiagram
    actor User as Użytkownik
    participant UI as AETHER UI
    participant Agent as Agent Engine
    participant Perm as Permission Manager
    participant Tool as Windows Tool

    User->>UI: „Uruchom VS Code”
    UI->>Agent: Przekazanie polecenia
    Agent->>Agent: Rozpoznanie intencji i dobór narzędzia
    Agent->>Perm: Sprawdzenie ryzyka
    Perm-->>Agent: R1 — dozwolone według ustawień
    Agent->>Tool: Wywołanie narzędzia
    Tool-->>Agent: Wynik uruchomienia
    Agent->>Tool: Weryfikacja procesu / aplikacji
    Tool-->>Agent: Aplikacja działa
    Agent-->>UI: Zadanie zakończone
    UI-->>User: „VS Code został uruchomiony”
```

### 24.2. Polecenie: przygotuj środowisko Python

Przykładowy plan:

1. Sprawdź, czy Python jest zainstalowany.
2. Sprawdź wersję i dostępność polecenia.
3. Sprawdź katalog projektu.
4. Utwórz środowisko wirtualne w uzgodnionym katalogu.
5. Zainstaluj wymagane biblioteki po sprawdzeniu plików zależności i wymaganej zgody.
6. Uruchom kontrolne polecenie.
7. Zweryfikuj, czy środowisko działa.
8. Zapisz stan zadania w pamięci projektowej.

Podczas pracy jeden kafelek pokazuje aktualny krok i kroki, które pozostały.

### 24.3. Problem podczas wykonywania zadania

Jeśli instalacja zależności zakończy się błędem:

1. AETHER odczytuje komunikat i kod wyjścia.
2. Sprawdza, czy problem jest możliwy do bezpiecznej naprawy.
3. Wykonuje jedną ograniczoną próbę naprawy.
4. Ponownie uruchamia odpowiedni test.
5. Jeśli problem nie znika, zatrzymuje zadanie.
6. Pokazuje przyczynę, próbę naprawy i możliwe dalsze kroki.

Nie próbuje bez końca zmieniać wersji pakietów ani instalować kolejnych bibliotek.

---

## 25. Słownik pojęć

| Pojęcie | Znaczenie |
|---|---|
| **AETHER Core** | Centralna warstwa koordynująca aplikację i moduły. |
| **AI Engine** | Warstwa komunikacji z modelami AI, rozumienia intencji i planowania. |
| **Agent Engine** | Warstwa wykonująca zadania za pomocą narzędzi. |
| **Tool Registry** | Rejestr jawnie zdefiniowanych i dostępnych narzędzi. |
| **Permission Manager** | Warstwa egzekwująca poziomy ryzyka i zgody. |
| **Memory Manager** | Warstwa zapisu i odzyskiwania pamięci. |
| **Provider** | Dostawca modelu AI, lokalny albo chmurowy. |
| **Plugin** | Opcjonalne rozszerzenie dostarczające dodatkową funkcję. |
| **Vision** | Analiza obrazu ekranu i OCR. |
| **Push-to-talk** | Rozpoczęcie sesji głosowej przez przycisk lub skrót. |
| **Conversation Mode** | Aktywna sesja głosowa, w której AETHER nasłuchuje kolejnych wypowiedzi po odpowiedzi, aż do ręcznego zakończenia. |
| **Sesja zaufana** | Ograniczone czasowo i zakresowo upoważnienie do wybranych działań. |
| **Weryfikacja rezultatu** | Niezależne sprawdzenie, czy operacja osiągnęła oczekiwany efekt. |
| **Local-first** | Domyślne wykonywanie zadań i przechowywanie danych lokalnie. |

---

## Zasada końcowa

AETHER ma być przede wszystkim **użytecznym i bezpiecznym asystentem do wykonywania zadań na komputerze**. Każdy element implementacji powinien wspierać ten cel: autonomia ma oszczędzać użytkownikowi pracy, interfejs ma jasno pokazywać postęp, pamięć ma umożliwiać powrót do wcześniejszych działań, a system uprawnień ma chronić komputer i dane.

W przypadku wątpliwości należy wybrać rozwiązanie prostsze, lokalne, testowalne i bezpieczniejsze — oraz opisać kompromis zamiast udawać, że problem nie istnieje.
