import { ENABLE_AETHER_SPACE } from "../../config/features";
import type { AetherTransport } from "../../services/apiClient";
import type { DiagnosticsResponse, StatusResponse } from "../../types/system";
import { Badge, Card, DataList } from "./ui";
import { UsageCard } from "./UsageCard";

const MODULES: Record<string, string> = {
  gemini_api: "Gemini API",
  voice_speaker: "Głos · Głośnik",
  voice_tts: "Głos · Synteza mowy (TTS)",
  voice_microphone: "Głos · Mikrofon",
  voice_stt: "Głos · Rozpoznawanie mowy (STT)",
  wake_word: "Wake Word („Hej AETHER”)",
  double_clap: "Podwójne klaśnięcie",
  vision_capture: "Vision · Przechwytywanie ekranu",
  vision_ocr: "Vision · Silnik OCR",
  ...(ENABLE_AETHER_SPACE ? { aether_space: "AetherSpace · Kamera i dłonie" } : {}),
  hand_steering: "Hand Steering · Gesty",
  plugins: "Pluginy / Rozszerzenia",
};

const ENVIRONMENT: Record<string, string> = {
  python: "Python",
  git: "Git",
  node: "Node.js",
  npm: "npm",
  gpu: "GPU (NVIDIA)",
  webview2: "WebView2 Runtime",
};

interface DiagnosticsTabProps {
  transport?: AetherTransport;
  status: StatusResponse | null;
  diagnostics: DiagnosticsResponse | null;
}

type Tool = DiagnosticsResponse["tools"][number];

function ToolTable({ caption, rows }: { caption: string; rows: Array<[string, Tool]> }) {
  return (
    <table className="w-full table-fixed text-left">
      <caption className="sr-only">{caption}</caption>
      <thead className="text-[11px] text-muted">
        <tr>
          <th className="w-[36%] pb-2 font-normal">Moduł</th>
          <th className="pb-2 font-normal">Szczegóły</th>
          <th className="w-24 pb-2 text-right font-normal">Stan</th>
        </tr>
      </thead>
      <tbody className="divide-y divide-edge/60">
        {rows.map(([label, tool]) => (
          <tr key={tool.name} data-testid={`diag-tool-${tool.name}`}>
            <th scope="row" className="py-2.5 pr-3 align-top font-medium">
              {label}
            </th>
            <td className="py-2.5 pr-3 align-top break-words text-muted">
              {[tool.version, tool.details].filter(Boolean).join(" — ") || "Brak informacji"}
            </td>
            <td className="py-2.5 text-right align-top">
              <Badge health={tool.available ? "ok" : "warn"}>
                {tool.available ? "Działa" : "Brak"}
              </Badge>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function DiagnosticsTab({ transport, status, diagnostics }: DiagnosticsTabProps) {
  const byName = new Map(diagnostics?.tools.map((tool) => [tool.name, tool]));
  const modules = Object.entries(MODULES).flatMap(([name, label]): Array<[string, Tool]> => {
    const tool = byName.get(name);
    return tool ? [[label, tool]] : [];
  });
  const environment = (diagnostics?.tools ?? [])
    .filter((tool) => !(tool.name in MODULES))
    .map((tool): [string, Tool] => [ENVIRONMENT[tool.name] ?? tool.name, tool]);

  return (
    <div className="space-y-4">
      {transport?.getUsageStats && <UsageCard transport={transport} />}
      <Card
        title="Backend AETHER"
        badge={<Badge health={status ? "ok" : "warn"}>{status ? "Działa" : "Brak połączenia"}</Badge>}
      >
        {status && (
          <DataList
            items={[
              ["Wersja", status.version],
              ["Adres", `${status.host}:${status.port}`],
              ["Czas pracy", `${Math.round(status.uptime_seconds)} s`],
              ["Sesja", status.session_id],
              ["SQLite / schemat", `${status.database.sqlite_version} (v${status.database.schema_version ?? 1})`],
              ["Zadania / wiadomości", `${status.database.task_count ?? 0} / ${status.database.message_count ?? 0}`],
              ["Zdarzenia / sesje", `${status.database.event_count} / ${status.database.session_count}`],
              ["Plik bazy", status.database.db_path],
            ]}
          />
        )}
      </Card>

      {diagnostics && (
        <div data-testid="diagnostics-card" className="space-y-4">
          <Card
            title="Moduły"
            badge={
              diagnostics.plugins && (
                <span data-testid="diagnostics-plugins-summary" className="text-muted">
                  Pluginy: {diagnostics.plugins.enabled}/{diagnostics.plugins.discovered} aktywnych
                </span>
              )
            }
          >
            <ToolTable caption="Stan modułów AETHER" rows={modules} />
          </Card>
          <Card
            title={`Środowisko (${diagnostics.platform.system} ${diagnostics.platform.machine})`}
          >
            <ToolTable caption="Narzędzia systemowe" rows={environment} />
          </Card>
        </div>
      )}
    </div>
  );
}
