import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { UpdateCheckResult } from "../../types/system";
import { Badge, Card, PRIMARY_BUTTON, Row, SECONDARY_BUTTON } from "./ui";

/** Version of the app and a check for a newer one. GitHub is asked only after a click. */
export function AboutCard({ transport }: { transport: AetherTransport }) {
  const [version, setVersion] = useState<string | null>(null);
  const [found, setFound] = useState<UpdateCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [message, setMessage] = useState<{ text: string; failed: boolean } | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport.getHealth().then(
      (health) => !cancelled && setVersion(health.version),
      () => undefined
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const check = async () => {
    setChecking(true);
    setMessage(null);
    setFound(null);
    try {
      setFound(await transport.checkForUpdates!());
    } catch (err) {
      setMessage({ text: errorText(err, "Nie udało się sprawdzić aktualizacji."), failed: true });
    } finally {
      setChecking(false);
    }
  };
  const open = async () => {
    setMessage(null);
    try {
      const { task } = await transport.openUpdatePage!();
      setMessage({ text: task ? "Otwarcie strony czeka na Twoją zgodę." : "Otwarto w przeglądarce.", failed: false });
    } catch (err) {
      setMessage({ text: errorText(err, "Nie udało się otworzyć przeglądarki."), failed: true });
    }
  };

  const current = found?.current ?? version;
  return (
    <Card
      title="O aplikacji"
      testId="about-card"
      badge={
        found && (
          <Badge health={found.update_available ? "warn" : "ok"} testId="update-state">
            {found.update_available ? "Jest nowa wersja" : found.latest ? "Masz najnowszą wersję" : "Brak wydań"}
          </Badge>
        )
      }
    >
      <Row
        label="Aktualizacje"
        description="AETHER pyta GitHuba o numer najnowszej wersji tylko po kliknięciu. Nie wysyła przy tym żadnych danych o Tobie ani o komputerze."
      >
        <button type="button" data-testid="check-updates-btn" disabled={checking} onClick={() => void check()} className={SECONDARY_BUTTON}>
          {checking ? "Sprawdzam…" : "Sprawdź aktualizacje"}
        </button>
      </Row>
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5">
        <dt className="text-muted">Twoja wersja</dt>
        <dd data-testid="current-version" className="font-mono">{current ?? "…"}</dd>
        {found && (
          <>
            <dt className="text-muted">Najnowsza wersja na GitHubie</dt>
            <dd data-testid="latest-version" className="font-mono">{found.latest ?? "Nie ma jeszcze żadnego wydania"}</dd>
          </>
        )}
      </dl>
      {found?.download_url && (
        <div className="space-y-2">
          <button
            type="button"
            data-testid="download-update-btn"
            onClick={() => void open()}
            className={found.update_available ? PRIMARY_BUTTON : SECONDARY_BUTTON}
          >
            {found.installer ? "Pobierz instalator" : "Otwórz stronę wydania"}
          </button>
          <p data-testid="download-link" className="font-mono text-[11px] break-all text-muted select-text">
            {found.download_url}
          </p>
        </div>
      )}
      {message && (
        <p role={message.failed ? "alert" : "status"} className={message.failed ? "text-danger-text" : "text-muted"}>
          {message.text}
        </p>
      )}
    </Card>
  );
}
