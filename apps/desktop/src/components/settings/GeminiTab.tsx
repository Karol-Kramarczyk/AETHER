import { useState, type FormEvent } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { PERSONA_MODES, PERSONA_OPTIONS } from "../../services/slashCommands";
import type {
  AIStatusResponse,
  AIUsageResponse,
  GeminiAIConfigUpdatePayload,
  GeminiAITestResult,
  PersonaId,
  PersonaMode,
  ResponseStyle,
} from "../../types/system";
import { CustomPromptCard } from "./CustomPromptCard";
import { Badge, Card, DANGER_BUTTON, FIELD, PRIMARY_BUTTON, Row, SECONDARY_BUTTON } from "./ui";

const DEFAULT_GEMINI_MODELS = [
  "gemini-3.5-flash-lite",
  "gemini-2.5-flash-lite",
  "gemini-2.0-flash",
  "gemini-2.5-pro",
];

const RESPONSE_STYLES: Array<{ value: ResponseStyle; label: string }> = [
  { value: "short", label: "Krótki (domyślny)" },
  { value: "normal", label: "Normalny" },
  { value: "detailed", label: "Szczegółowy" },
];

interface GeminiTabProps {
  transport?: AetherTransport;
  aiStatus: AIStatusResponse | null;
  usage: AIUsageResponse | null;
  updating: boolean;
  testing: boolean;
  testResult: GeminiAITestResult | null;
  onUpdate?: (payload: GeminiAIConfigUpdatePayload) => Promise<boolean | void> | void;
  onTest?: () => Promise<void> | void;
}

const formatNumber = (value: number) => value.toLocaleString("pl-PL");

export function GeminiTab({
  transport,
  aiStatus,
  usage,
  updating,
  testing,
  testResult,
  onUpdate,
  onTest,
}: GeminiTabProps) {
  const [apiKeyInput, setApiKeyInput] = useState("");
  const keyConfigured = Boolean(aiStatus?.api_key_configured);
  const selected =
    aiStatus?.selected_model ?? aiStatus?.configured_model ?? DEFAULT_GEMINI_MODELS[0];
  const available = aiStatus?.available_models?.length
    ? aiStatus.available_models
    : DEFAULT_GEMINI_MODELS;
  const models = available.includes(selected) ? available : [selected, ...available];

  const handleSaveKey = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = apiKeyInput.trim();
    if (!cleaned || !onUpdate) {
      return;
    }
    try {
      await onUpdate({ api_key: cleaned });
    } finally {
      // Never retain plaintext secret input longer than needed.
      setApiKeyInput("");
    }
  };

  return (
    <div data-testid="gemini-ai-settings-card" className="space-y-4">
      <Card
        title="Połączenie z Gemini API"
        description={
          aiStatus?.status_message ??
          "Dodaj klucz API Google AI Studio, aby korzystać z rozmowy i planowania zadań."
        }
        badge={
          <Badge
            testId="gemini-status-badge"
            health={aiStatus?.status === "ready" ? "ok" : "warn"}
          >
            {aiStatus?.status === "ready"
              ? "Połączono"
              : aiStatus?.status === "error"
                ? "Błąd połączenia"
                : "Brak klucza API"}
          </Badge>
        }
      >
        <form onSubmit={(e) => void handleSaveKey(e)} className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">Klucz API Google AI Studio</span>
            <Badge testId="gemini-key-status" health={keyConfigured ? "ok" : "off"}>
              {keyConfigured
                ? `Klucz skonfigurowany${aiStatus?.storage_backend ? ` (${aiStatus.storage_backend})` : ""}`
                : "Brak klucza"}
            </Badge>
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              aria-label="Klucz API Google AI Studio (Gemini)"
              data-testid="gemini-api-key-input"
              placeholder={keyConfigured ? "Wklej nowy klucz, aby zastąpić zapisany" : "Wklej klucz API"}
              className={`${FIELD} min-w-[200px] flex-1`}
            />
            <button
              type="submit"
              data-testid="gemini-save-key-btn"
              disabled={updating || !apiKeyInput.trim() || !onUpdate}
              className={PRIMARY_BUTTON}
            >
              {updating ? "Zapisywanie..." : "Zapisz klucz"}
            </button>
          </div>
          <p className="text-muted">
            Klucz nigdy nie jest zapisywany w przeglądarce, SQLite ani logach.
          </p>
        </form>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            data-testid="gemini-test-connection-btn"
            disabled={testing || updating || !keyConfigured || !onTest}
            onClick={() => void onTest?.()}
            className={SECONDARY_BUTTON}
          >
            {testing ? "Testowanie..." : "Testuj połączenie"}
          </button>
          <button
            type="button"
            data-testid="gemini-clear-key-btn"
            disabled={updating || !keyConfigured || !onUpdate}
            onClick={() => void onUpdate?.({ clear_api_key: true })}
            className={DANGER_BUTTON}
          >
            Usuń klucz
          </button>
        </div>
        {testResult && (
          <p
            data-testid="gemini-test-result"
            className={`rounded-lg px-3 py-2 ${
              testResult.ok ? "bg-ok/10 text-ok-text" : "bg-danger/10 text-danger-text"
            }`}
          >
            {testResult.message}
          </p>
        )}
      </Card>

      <Card title="Model i styl odpowiedzi">
        <Row label="Model Google Gemini" description="Używany w rozmowie, planowaniu i analizie ekranu.">
          <select
            aria-label="Model Google Gemini"
            data-testid="gemini-model-select"
            value={selected}
            disabled={updating || !onUpdate}
            onChange={(e) => void onUpdate?.({ model: e.target.value })}
            className={FIELD}
          >
            {models.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </Row>
        <Row
          label="Osobowość"
          description="Protokół: chłodne, formalne raporty. Dotyczy rozmowy, wyników zadań i mowy, od razu po zmianie."
        >
          <select
            aria-label="Osobowość"
            data-testid="persona-mode-select"
            value={aiStatus?.persona_mode ?? "protocol"}
            disabled={updating || !onUpdate}
            onChange={(e) => void onUpdate?.({ persona_mode: e.target.value as PersonaMode })}
            className={FIELD}
          >
            {PERSONA_MODES.map((mode) => (
              <option key={mode.value} value={mode.value}>
                {mode.value === "protocol" ? "Protokół (Sztywny)" : mode.label}
              </option>
            ))}
          </select>
        </Row>
        <Row
          label="Styl odpowiedzi"
          description="Krótki: 1–3 zdania. O dłuższą odpowiedź zawsze możesz poprosić w rozmowie."
        >
          <select
            aria-label="Styl odpowiedzi"
            data-testid="gemini-response-style-select"
            value={aiStatus?.response_style ?? "short"}
            disabled={updating || !onUpdate}
            onChange={(e) =>
              void onUpdate?.({ response_style: e.target.value as ResponseStyle })
            }
            className={FIELD}
          >
            {RESPONSE_STYLES.map((style) => (
              <option key={style.value} value={style.value}>
                {style.label}
              </option>
            ))}
          </select>
        </Row>
        <Row
          label="Persona odpowiedzi"
          description="Ustala ton odpowiedzi: Konkret, Nauczyciel, Senior Dev lub Minimal."
        >
          <select
            aria-label="Persona odpowiedzi"
            data-testid="gemini-persona-select"
            value={aiStatus?.persona ?? "konkret"}
            disabled={updating || !onUpdate}
            onChange={(e) =>
              void onUpdate?.({ persona: e.target.value as PersonaId })
            }
            className={FIELD}
          >
            {PERSONA_OPTIONS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </Row>
      </Card>

      {transport?.getCustomPrompt && <CustomPromptCard transport={transport} />}

      {usage && (
        <Card
          title="Zużycie w tej sesji"
          description="Liczone od uruchomienia AETHER. Zapisywane są tylko liczby, bez treści rozmów."
          testId="gemini-usage-card"
        >
          <dl className="grid grid-cols-2 gap-3 @lg:grid-cols-4">
            {(
              [
                ["Zapytania", usage.requests, "usage-requests"],
                ["Tokeny wejścia", usage.prompt_tokens, "usage-prompt"],
                ["Tokeny odpowiedzi", usage.output_tokens, "usage-output"],
                ["Tokeny razem", usage.total_tokens, "usage-total"],
              ] as const
            ).map(([label, value, testId]) => (
              <div key={testId}>
                <dt className="text-muted">{label}</dt>
                <dd data-testid={testId} className="mt-0.5 text-lg font-semibold tabular-nums">
                  {formatNumber(value)}
                </dd>
              </div>
            ))}
          </dl>
          {usage.failed_requests > 0 && (
            <p className="text-warn-text">
              Nieudane zapytania (np. limit lub przeciążenie): {formatNumber(usage.failed_requests)}
            </p>
          )}
        </Card>
      )}

      <Card
        title="Co trafia do Google"
        testId="gemini-security-notice"
        description={
          aiStatus?.local_execution_notice ??
          "Sekrety i tokeny są maskowane lokalnie przed wysłaniem. Narzędzia i uprawnienia R0–R4 działają wyłącznie na tym komputerze."
        }
      />
    </div>
  );
}
