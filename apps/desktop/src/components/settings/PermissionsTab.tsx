import { useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import type { PermissionsStatusResponse, RegisteredToolInfo } from "../../types/system";
import { ComputerControlCard } from "./ComputerControlCard";
import { Badge, Card, DANGER_BUTTON, DataList, FIELD, PRIMARY_BUTTON, Row, SECONDARY_BUTTON, ToggleRow } from "./ui";

const TRUSTED_TOOLS = ["notes.save", "files.write", "terminal.run_allowed"];
const TRUSTED_COMPUTER_TOOLS = ["computer.mouse", "computer.type_text", "computer.hotkey", "computer.files"];

const RISK_STYLE: Record<string, string> = {
  R0: "bg-tint/8 text-fg/70",
  R1: "bg-tint/8 text-fg/85",
  R2: "bg-warn/12 text-warn-text",
  R3: "bg-danger/14 text-danger-text",
  R4: "bg-danger/30 text-fg",
};

interface PermissionsTabProps {
  transport?: AetherTransport;
  permissions: PermissionsStatusResponse | null;
  tools: RegisteredToolInfo[];
  updating: boolean;
  onToggleR1AutoAllow: (enabled: boolean) => Promise<void> | void;
  onStartTrustedSession: (durationMinutes: number, allowedTools: string[]) => Promise<void> | void;
  onRevokeTrustedSession: () => Promise<void> | void;
  onOpenAudit?: () => void;
}

export function PermissionsTab({
  transport,
  permissions,
  tools,
  updating,
  onToggleR1AutoAllow,
  onStartTrustedSession,
  onRevokeTrustedSession,
  onOpenAudit,
}: PermissionsTabProps) {
  const [minutes, setMinutes] = useState(15);
  const [withComputer, setWithComputer] = useState(false);
  const trusted = permissions?.trusted_session ?? null;
  return (
    <div className="space-y-4">
      <Card
        testId="permissions-settings-card"
        title="Zgody"
        description="R0 działa od razu. R2 wymaga zgody lub sesji zaufanej. R3 zawsze pyta osobno. R4 jest zablokowane na stałe."
      >
        {permissions && (
          <ToggleRow
            label="Automatyczna zgoda na R1"
            description="Drobne, odwracalne działania bez pytania. Wyłączone: każde R1 czeka na zgodę."
            checked={permissions.policy.r1_auto_allow}
            disabled={updating}
            testId="r1-auto-allow-toggle"
            onChange={(next) => void onToggleR1AutoAllow(next)}
          />
        )}
        {onOpenAudit && (
          <Row label="Centrum Audytu" description="Historia narzędzi z filtrem R0–R4, zablokowane próby R4 i cofanie ostatnich zmian.">
            <button type="button" onClick={onOpenAudit} className={SECONDARY_BUTTON}>
              Otwórz
            </button>
          </Row>
        )}
      </Card>

      {transport && <ComputerControlCard transport={transport} />}

      <Card
        title="Sesja zaufana R2"
        description="Przez wybrany czas nie pyta o zgodę na zapis notatek i plików oraz dozwolone polecenia terminala."
        badge={
          trusted && (
            <Badge health="ok">
              Sesja zaufana aktywna ({Math.ceil(trusted.remaining_seconds / 60)} min)
            </Badge>
          )
        }
      >
        {trusted ? (
          <>
            <DataList
              items={[
                ["Narzędzia", trusted.allowed_tools.join(", ")],
                ["Zakres", trusted.scope_path],
              ]}
            />
            <button
              type="button"
              disabled={updating}
              onClick={() => void onRevokeTrustedSession()}
              className={DANGER_BUTTON}
            >
              Zakończ sesję zaufaną
            </button>
          </>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Czas sesji zaufanej"
              value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))}
              className={FIELD}
            >
              <option value={5}>5 min</option>
              <option value={15}>15 min</option>
              <option value={30}>30 min</option>
            </select>
            {transport?.getComputerSettings && (
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={withComputer}
                  onChange={(e) => setWithComputer(e.target.checked)}
                  className="accent-accent"
                />
                Także mysz, pisanie, skróty i pliki
              </label>
            )}
            <button
              type="button"
              disabled={updating}
              onClick={() =>
                void onStartTrustedSession(
                  minutes,
                  withComputer ? [...TRUSTED_TOOLS, ...TRUSTED_COMPUTER_TOOLS] : TRUSTED_TOOLS
                )
              }
              className={PRIMARY_BUTTON}
            >
              Uruchom sesję zaufaną
            </button>
          </div>
        )}
      </Card>

      {permissions?.allowed_scopes && (
        <Card title="Dozwolone katalogi">
          <DataList
            items={[
              ["Zapis (R2)", permissions.allowed_scopes.write_roots.join(" · ")],
              ["Odczyt (R0)", permissions.allowed_scopes.read_roots.join(" · ")],
            ]}
          />
        </Card>
      )}

      {tools.length > 0 && (
        <Card
          testId="tool-registry-card"
          title={`Zarejestrowane narzędzia (${tools.length})`}
          description="AETHER może użyć wyłącznie narzędzi z tej listy."
        >
          <ul className="divide-y divide-edge/60">
            {tools.map((tool) => (
              <li key={tool.name} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <p className="font-mono">{tool.name}</p>
                  <p className="mt-0.5 text-muted">{tool.description}</p>
                </div>
                <span
                  className={`shrink-0 rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold ${RISK_STYLE[tool.risk_level] ?? RISK_STYLE.R0}`}
                >
                  {tool.risk_level}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
