import { useCallback, useEffect, useState } from "react";
import { AetherOrb } from "./components/AetherOrb";
import { DiagnosticsPanel } from "./components/DiagnosticsPanel";
import { ApiClientError, httpTransport, type AetherTransport } from "./services/apiClient";
import type { DiagnosticsResponse, OrbState, StatusResponse } from "./types/system";

interface AppProps {
  transport?: AetherTransport;
}

export default function App({ transport = httpTransport }: AppProps) {
  const [orbState, setOrbState] = useState<OrbState>("thinking");
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [diagnostics, setDiagnostics] = useState<DiagnosticsResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [expanded, setExpanded] = useState<boolean>(false);

  const loadBackendState = useCallback(async () => {
    setLoading(true);
    setOrbState("thinking");
    setErrorMessage(null);

    try {
      await transport.getHealth();
      const [statusData, diagnosticsData] = await Promise.all([
        transport.getStatus(),
        transport.getDiagnostics(),
      ]);
      setStatus(statusData);
      setDiagnostics(diagnosticsData);
      setOrbState(statusData.orb_state);
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Nie udało się połączyć z lokalnym backendem AETHER.";
      setStatus(null);
      setDiagnostics(null);
      setErrorMessage(message);
      setOrbState("error");
    } finally {
      setLoading(false);
    }
  }, [transport]);

  useEffect(() => {
    void loadBackendState();
  }, [loadBackendState]);

  const orbLabel =
    orbState === "idle"
      ? "Gotowy (idle)"
      : orbState === "thinking"
        ? "Łączenie i diagnostyka..."
        : "Brak połączenia z backendem";

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-[#101114] px-4 py-10 text-[#F2F2F5]">
      <div className="flex w-full max-w-2xl flex-col items-center gap-10">
        <AetherOrb state={orbState} label={orbLabel} />

        <DiagnosticsPanel
          expanded={expanded}
          onToggle={() => setExpanded((prev) => !prev)}
          onRefresh={() => void loadBackendState()}
          loading={loading}
          errorMessage={errorMessage}
          status={status}
          diagnostics={diagnostics}
        />
      </div>
    </main>
  );
}
