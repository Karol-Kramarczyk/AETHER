import { useCallback, useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { setLanguage } from "../../services/i18n";
import { setNativeLanguage } from "../../services/tauriBridge";
import type { AutostartStatus, LanguageChoice, LanguageStatus } from "../../types/system";
import { Card, DANGER_BUTTON, FIELD, PRIMARY_BUTTON, Row, SECONDARY_BUTTON, ToggleRow } from "./ui";

const message = (err: unknown, fallback: string) => (err instanceof Error && err.message ? err.message : fallback);

interface StartupCardProps {
  transport?: AetherTransport;
  /** The saved preference, shown until the real state of Windows is known. */
  saved: boolean;
  disabled: boolean;
  onChange?: (enabled: boolean) => Promise<void> | void;
}

/** Autostart as it really is in Windows, with a repair of what older versions left there. */
export function StartupCard({ transport, saved, disabled, onChange }: StartupCardProps) {
  const [status, setStatus] = useState<AutostartStatus | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; ok: boolean } | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus((await transport?.getAutostart?.()) ?? null);
    } catch (err) {
      setNotice({ text: message(err, "Nie udało się odczytać autostartu."), ok: false });
    }
  }, [transport]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const change = async (enabled: boolean) => {
    setNotice(null);
    await onChange?.(enabled);
    await refresh();
  };

  const repair = async () => {
    setBusy(true);
    try {
      const { removed, ...next } = await transport!.repairAutostart!();
      setStatus(next);
      setNotice({ text: `Usunięto stare wpisy: ${removed.join(", ")}.`, ok: true });
    } catch (err) {
      setNotice({ text: message(err, "Nie udało się wyczyścić autostartu."), ok: false });
    } finally {
      setBusy(false);
      setAsking(false);
    }
  };

  const enabled = status ? status.enabled : saved;
  const stale = status?.stale ?? [];
  return (
    <Card title="Uruchamianie" testId="startup-card">
      <ToggleRow
        label="Autostart z Windows 11"
        description="AETHER uruchomi się w zasobniku systemowym po zalogowaniu."
        checked={enabled}
        disabled={disabled || busy || (Boolean(status?.blocked_reason) && !enabled)}
        testId="desktop-autostart-toggle"
        onChange={(next) => void change(next)}
      />
      {status && (
        <div className="space-y-2" data-testid="autostart-status">
          <p className="text-muted">
            {status.enabled ? "Stan w Windows: włączony." : "Stan w Windows: wyłączony."}
          </p>
          {status.command && (
            <p className="break-all font-mono text-[11px] text-muted" data-no-i18n>
              {status.command}
            </p>
          )}
          {status.blocked_reason && (
            <p data-testid="autostart-blocked" className="text-warn-text">
              {status.blocked_reason}
            </p>
          )}
          {status.disabled_in_task_manager && (
            <p className="text-warn-text">
              Autostart jest wyłączony w Menedżerze zadań. Włącz go tam na karcie „Aplikacje autostartu”.
            </p>
          )}
        </div>
      )}
      {stale.length > 0 && (
        <div data-testid="autostart-stale" className="space-y-2.5">
          <p className="font-medium text-warn-text">Zepsute lub stare wpisy autostartu:</p>
          <ul className="space-y-2">
            {stale.map((entry) => (
              <li key={entry.name}>
                <p>
                  <strong data-no-i18n>{entry.name}</strong>: <span>{entry.problem}</span>
                </p>
                <p className="break-all font-mono text-[11px] text-muted" data-no-i18n>
                  {entry.command}
                </p>
              </li>
            ))}
          </ul>
          {asking ? (
            <div role="alertdialog" aria-label="Potwierdzenie R2" className="space-y-2 rounded-xl border border-warn/35 bg-warn/8 p-3">
              <p>Usunąć powyższe wpisy z rejestru Windows (R2)? Programów i plików to nie usuwa.</p>
              <div className="flex gap-2">
                <button type="button" data-testid="autostart-repair-confirm" disabled={busy} onClick={() => void repair()} className={DANGER_BUTTON}>
                  Usuń wpisy (R2)
                </button>
                <button type="button" disabled={busy} onClick={() => setAsking(false)} className={SECONDARY_BUTTON}>
                  Anuluj
                </button>
              </div>
            </div>
          ) : (
            <button type="button" data-testid="autostart-repair-btn" onClick={() => setAsking(true)} className={PRIMARY_BUTTON}>
              Napraw / wyczyść stary autostart
            </button>
          )}
        </div>
      )}
      {notice && (
        <p role="status" data-testid="autostart-notice" className={notice.ok ? "text-ok-text" : "text-danger-text"}>
          {notice.text}
        </p>
      )}
    </Card>
  );
}

const SOURCES: Record<LanguageStatus["source"], string> = {
  user: "Wybrany ręcznie.",
  installer: "Wybrany w instalatorze.",
  system: "Zgodny z językiem Windows.",
};

export function LanguageCard({ transport }: { transport: AetherTransport }) {
  const [status, setStatus] = useState<LanguageStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    transport.getLanguage?.().then(
      (found) => active && setStatus(found),
      (err) => active && setError(message(err, "Nie udało się odczytać języka."))
    );
    return () => {
      active = false;
    };
  }, [transport]);

  const choose = async (choice: LanguageChoice) => {
    setError(null);
    try {
      const next = await transport.setLanguage!(choice);
      setStatus(next);
      await setLanguage(next.language);
      void setNativeLanguage(next.language);
    } catch (err) {
      setError(message(err, "Nie udało się zmienić języka."));
    }
  };

  return (
    <Card title="Język" testId="language-card">
      <Row
        label="Język aplikacji"
        description={status ? SOURCES[status.source] : "Dotyczy interfejsu, odpowiedzi AI i zapasowego głosu Windows."}
      >
        <select
          aria-label="Język aplikacji"
          data-testid="language-select"
          value={status?.choice ?? "auto"}
          disabled={!status}
          onChange={(e) => void choose(e.target.value as LanguageChoice)}
          className={FIELD}
        >
          <option value="auto">Automatyczny (system)</option>
          <option value="pl" data-no-i18n>
            Polski
          </option>
          <option value="en" data-no-i18n>
            English
          </option>
        </select>
      </Row>
      {error && <p className="text-danger-text">{error}</p>}
    </Card>
  );
}
