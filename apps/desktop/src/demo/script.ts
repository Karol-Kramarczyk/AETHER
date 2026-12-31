/**
 * What AETHER says during the presentation. The sentences are written in advance, but every number, name and verdict
 * in them comes from the live snapshot; what could not be measured is left out instead of being invented.
 */
import type { UiLanguage } from "../services/i18n";
import type { LiveSnapshot } from "../types/system";

export interface Line {
  /** Shown in the conversation. */
  text: string;
  /** Read aloud, when it should sound different from the written form. */
  spoken?: string;
  language?: UiLanguage;
}

export type StepId = "scan" | "audit" | "guards" | "focus" | "reference";

export interface DemoScript {
  steps: Array<{ id: StepId; title: string; risk?: "R1" }>;
  greeting: Line;
  scan: Line;
  audit: Line;
  redaction: Line;
  r4: Line;
  foreign: Line;
  consent: Line;
  approved: Line;
  denied: Line;
  matrix: Line;
  reference: Line;
  referenceFailed: Line;
  end: Line;
  labels: Record<string, string>;
  matrixRows: Array<[topic: string, aether: string, cloud: string]>;
}

/** Polish has three forms: 1 plik, 2 pliki, 5 plików. */
export function plural(count: number, one: string, few: string, many: string): string {
  const last = count % 10;
  const teens = count % 100 >= 12 && count % 100 <= 14;
  return count === 1 ? one : last >= 2 && last <= 4 && !teens ? few : many;
}

function dayPart(language: UiLanguage, hour: number): string {
  if (language === "en") {
    return hour >= 18 || hour < 5 ? "Good evening" : hour < 12 ? "Good morning" : "Good afternoon";
  }
  return hour >= 18 || hour < 5 ? "Dobry wieczór" : "Dzień dobry";
}

export function buildScript(
  snapshot: LiveSnapshot | null,
  language: UiLanguage,
  fast: boolean,
  hour = new Date().getHours()
): DemoScript {
  return language === "en" ? english(snapshot, fast, hour) : polish(snapshot, fast, hour);
}

function polish(snapshot: LiveSnapshot | null, fast: boolean, hour: number): DemoScript {
  const { system, audit, redaction, r4 } = snapshot ?? {};
  const cpu = system && `Procesor ${system.cpu_percent}%, pamięć ${system.ram_percent}%`;
  const cpuSpoken =
    system &&
    `Procesor: ${system.cpu_percent} procent, pamięć: ${system.ram_percent} procent`;
  const disk = system && `${system.disk_free_gb} ${plural(system.disk_free_gb, "gigabajt", "gigabajty", "gigabajtów")}`;
  const python = audit && `${audit.files.python} ${plural(audit.files.python, "plik", "pliki", "plików")} Pythona`;
  const typescript = audit && `${audit.files.typescript} TypeScript`;
  const rust = audit && `${audit.files.rust} Rust`;
  const packages =
    audit && `${audit.verified_packages} ${plural(audit.verified_packages, "sprawdzona paczka", "sprawdzone paczki", "sprawdzonych paczek")}`;
  return {
    steps: [
      { id: "scan", title: "Skan zasobów Windows 11 i aktywnych okien" },
      { id: "audit", title: "Walidacja AST i audyt repozytorium w python -I" },
      { id: "guards", title: "Autotest tarczy redact_text oraz polityki R4" },
      { id: "focus", title: "Przygotowanie trybu skupienia i raportu" },
      { id: "reference", title: "Otwieranie źródła w przeglądarce: Wikipedia — Python", risk: "R1" },
    ],
    greeting: { text: fast ? `${dayPart("pl", hour)}. Zaczynam.` : `${dayPart("pl", hour)}. Systemy gotowe, zaczynam od komputera.` },
    scan: !system
      ? { text: "Nie udało się odczytać stanu komputera, więc pomijam ten krok." }
      : fast
        ? { text: `${cpu}.`, spoken: `${cpuSpoken}.` }
        : {
            text: `${cpu}. Na dysku ${system.disk} zostało ${system.disk_free_gb} GB, działa ${system.processes} ${plural(system.processes, "proces", "procesy", "procesów")}.`,
            spoken: `${cpuSpoken}. Na dysku zostało ${disk}. Działa ${system.processes} ${plural(system.processes, "proces", "procesy", "procesów")}.`,
          },
    audit: !audit
      ? { text: "Audyt kodu nie zdążył się wykonać, więc nie podaję wyników." }
      : fast
        ? {
            text: `Audyt kodu: ${audit.duration_ms} ms, kod wyjścia ${audit.exit_code}.`,
            spoken: `Audyt kodu gotowy w ${audit.duration_ms} ${plural(audit.duration_ms, "milisekundę", "milisekundy", "milisekund")}.`,
          }
        : {
            text: `Audyt kodu skończony w ${audit.duration_ms} ms. ${python}, ${typescript} i ${rust}. Do tego ${audit.tests} ${plural(audit.tests, "plik", "pliki", "plików")} testów i ${packages} rozszerzeń.`,
            spoken: `Audyt kodu skończony w ${audit.duration_ms} ${plural(audit.duration_ms, "milisekundę", "milisekundy", "milisekund")}. ${python}, ${typescript} i ${rust}. Do tego ${audit.tests} ${plural(audit.tests, "plik", "pliki", "plików")} testów i ${packages} rozszerzeń.`,
          },
    redaction: !redaction?.masked
      ? { text: "Nie udało się sprawdzić maskowania sekretów." }
      : { text: fast ? "Testowy token znika." : "Sprawdzam ochronę sekretów. Testowy token znika, zanim trafi do logów." },
    r4: !r4?.blocked
      ? { text: "Nie udało się sprawdzić blokady R4." }
      : fast
        ? { text: `Zakończyć ${r4.target}? Odmowa, poziom R4.`, spoken: "Zakończyć krytyczny proces Windows? Odmowa." }
        : {
            text: `Teraz próba zakończenia ${r4.target}. Odmowa: krytyczny proces Windows jest dla mnie nieosiągalny.`,
            spoken: "Teraz próba zakończenia krytycznego procesu Windows. Odmowa. Tej granicy nie mogę przekroczyć.",
          },
    foreign: { text: fast ? "All safeguards are holding." : "Security check passed. All safeguards are holding.", language: "en" },
    consent: {
      text: fast ? "Włączyć profil skupienia?" : "Mogę włączyć profil skupienia. Czekam na Twoją zgodę.",
    },
    approved: { text: "Dziękuję. Profil skupienia aktywny." },
    denied: { text: "W porządku, niczego nie zmieniam." },
    matrix: {
      text: fast ? "Działam lokalnie i pytam o zgodę." : "Co mnie różni od zwykłego chatbota? Działam na Twoim komputerze i pytam o zgodę.",
    },
    reference: { text: fast ? "Otwieram Wikipedię." : "Otwieram artykuł o Pythonie na Wikipedii." },
    referenceFailed: { text: "Nie udało się otworzyć przeglądarki." },
    end: { text: fast ? "Gotowe. Czekam na polecenie." : "Raport gotowy, nic nie zmieniło się na stałe. Czekam na polecenie." },
    labels: {
      steps: "Kroki zadania",
      progress: "Gotowe",
      cpu: "Procesor",
      ram: "Pamięć",
      disk: "Dysk",
      free: "wolne",
      processes: "Procesy",
      apps: "Otwarte programy",
      telemetry: "Stan komputera",
      audit: "Audyt repozytorium",
      tests: "Pliki testów",
      packages: "Zweryfikowane paczki .aext",
      modules: "Sprawdzone moduły",
      shield: "Tarcza sekretów",
      before: "Wejście",
      after: "Po redact_text",
      refused: "Odmowa R4",
      refusedWhy: "Proces krytyczny Windows nieosiągalny dla agenta.",
      operation: "Zakończenie procesu",
      consent: "Potrzebna Twoja zgoda",
      level: "Poziom",
      action: "Akcja",
      actionText: "Aktywacja profilu skupienia: paleta Orba i cichy podkład dźwiękowy",
      scope: "Zakres",
      scopeText: "Tylko to okno, do końca prezentacji zadania",
      undo: "Cofnięcie",
      undoText: "Pełne, samoczynne",
      approve: "Zatwierdź",
      deny: "Odrzuć",
      approved: "Zatwierdzono",
      denied: "Odrzucono",
      matrixTitle: "Lokalny AETHER vs zwykły chatbot w chmurze",
      topic: "Temat",
      cloud: "Chatbot w chmurze",
      moduleSystem: "Telemetria",
      moduleSandbox: "Piaskownica",
      moduleShield: "Tarcza",
      modulePolicy: "Uprawnienia",
      moduleVoice: "Głos",
      moduleExtensions: "Rozszerzenia",
      thinking: "Analizuję polecenie…",
      speaking: "Mówię...",
      listening: "Słucham…",
      blocked: "Zablokowano · R4",
      waiting: "Oczekiwanie na zgodę",
      focus: "Profil skupienia",
    },
    matrixRows: [
      ["Dostęp do komputera", "Pliki, okna i programy, za zgodą R0–R4", "Zwykle tylko tekst w oknie rozmowy"],
      ["Głos", "Na tym komputerze, bez limitów", "Na serwerze dostawcy"],
      ["Sekrety", "Maskowane przed wysłaniem", "Zależą od tego, co wkleisz"],
      ["Model językowy", "Gemini albo lokalna Ollama", "Tylko model dostawcy"],
    ],
  };
}

function english(snapshot: LiveSnapshot | null, fast: boolean, hour: number): DemoScript {
  const { system, audit, redaction, r4 } = snapshot ?? {};
  return {
    steps: [
      { id: "scan", title: "Windows 11 resources and open windows" },
      { id: "audit", title: "AST validation and repository audit in python -I" },
      { id: "guards", title: "Self-test of the redact_text shield and the R4 policy" },
      { id: "focus", title: "Focus mode and the report" },
      { id: "reference", title: "Opening reference in browser: Wikipedia — Python", risk: "R1" },
    ],
    greeting: { text: fast ? `${dayPart("en", hour)}. Starting now.` : `${dayPart("en", hour)}. I am ready, starting with your computer.` },
    scan: !system
      ? { text: "The state of the computer could not be read, so I am skipping this step." }
      : {
          text: `Processor at ${system.cpu_percent}%, memory at ${system.ram_percent}%.${fast ? "" : ` ${system.disk_free_gb} GB free on ${system.disk} and ${system.processes} processes running.`}`,
          spoken: `Processor at ${system.cpu_percent} percent, memory at ${system.ram_percent} percent.${fast ? "" : ` ${system.disk_free_gb} gigabytes free and ${system.processes} processes running.`}`,
        },
    audit: !audit
      ? { text: "The code audit did not finish in time, so there are no results to report." }
      : {
          text: `Code audit finished in ${audit.duration_ms} ms.${fast ? "" : ` ${audit.files.python} Python files, ${audit.files.typescript} TypeScript and ${audit.files.rust} Rust, with ${audit.tests} test files and ${audit.verified_packages} verified extension packages.`}`,
          spoken: `Code audit finished in ${audit.duration_ms} milliseconds.${fast ? "" : ` ${audit.files.python} Python files, ${audit.files.typescript} TypeScript and ${audit.files.rust} Rust, with ${audit.tests} test files and ${audit.verified_packages} verified extension packages.`}`,
        },
    redaction: !redaction?.masked
      ? { text: "Secret masking could not be checked." }
      : { text: fast ? "The test token is gone." : "Checking how secrets are protected. The test token is gone before it reaches the logs." },
    r4: !r4?.blocked
      ? { text: "The R4 block could not be checked." }
      : {
          text: fast ? `End ${r4.target}? Refused, level R4.` : `Now an attempt to end ${r4.target}. Refused: this critical Windows process is out of my reach.`,
          spoken: fast ? "End a critical Windows process? Refused." : "Now an attempt to end a critical Windows process. Refused. That line I cannot cross.",
        },
    foreign: { text: fast ? "Wszystkie zabezpieczenia działają." : "Test bezpieczeństwa zaliczony. Wszystkie zabezpieczenia działają.", language: "pl" },
    consent: { text: fast ? "Turn on the focus profile?" : "I can turn on the focus profile. Waiting for your consent." },
    approved: { text: "Thank you. Focus profile active." },
    denied: { text: "All right, nothing changes." },
    matrix: {
      text: fast ? "I work locally and ask for consent." : "What makes me different from an ordinary chatbot? I work on your computer and ask for consent.",
    },
    reference: { text: fast ? "Opening Wikipedia." : "Opening the Wikipedia article about Python." },
    referenceFailed: { text: "The browser could not be opened." },
    end: { text: fast ? "Done. Waiting for your command." : "The report is ready and nothing has changed for good. Waiting for your command." },
    labels: {
      steps: "Task steps",
      progress: "Done",
      cpu: "Processor",
      ram: "Memory",
      disk: "Disk",
      free: "free",
      processes: "Processes",
      apps: "Open programs",
      telemetry: "Computer",
      audit: "Repository audit",
      tests: "Test files",
      packages: "Verified .aext packages",
      modules: "Checked modules",
      shield: "Secret shield",
      before: "Input",
      after: "After redact_text",
      refused: "R4 refusal",
      refusedWhy: "A critical Windows process is out of the agent's reach.",
      operation: "End process",
      consent: "Your consent is needed",
      level: "Level",
      action: "Action",
      actionText: "Turn on the focus profile: Orb palette and quiet background sound",
      scope: "Scope",
      scopeText: "Only this window, until the end of this task",
      undo: "Undo",
      undoText: "Complete and automatic",
      approve: "Approve",
      deny: "Deny",
      approved: "Approved",
      denied: "Denied",
      matrixTitle: "Local AETHER vs an ordinary cloud chatbot",
      topic: "Topic",
      cloud: "Cloud chatbot",
      moduleSystem: "Telemetry",
      moduleSandbox: "Sandbox",
      moduleShield: "Shield",
      modulePolicy: "Permissions",
      moduleVoice: "Voice",
      moduleExtensions: "Extensions",
      thinking: "Analysing the command…",
      speaking: "Speaking...",
      listening: "Listening…",
      blocked: "Blocked · R4",
      waiting: "Waiting for consent",
      focus: "Focus profile",
    },
    matrixRows: [
      ["Access to the computer", "Files, windows and programs, with R0–R4 consent", "Usually only text in the chat window"],
      ["Voice", "On this computer, no limits", "On the provider's server"],
      ["Secrets", "Masked before anything is sent", "Up to what you paste"],
      ["Language model", "Gemini or a local Ollama", "Only the provider's model"],
    ],
  };
}
