import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { ComputerSettings } from "../../types/system";
import { Card, FIELD, SECONDARY_BUTTON, ToggleRow } from "./ui";

export function ComputerControlCard({ transport }: { transport: AetherTransport }) {
  const [settings, setSettings] = useState<ComputerSettings | null>(null);
  const [filesRoot, setFilesRoot] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport
      .getComputerSettings?.()
      .then((next) => {
        if (!cancelled) {
          setSettings(next);
          setFilesRoot(next.files_root ?? "");
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(errorText(err, "Nie udało się odczytać ustawień obsługi komputera."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [transport]);

  if (!transport.getComputerSettings) {
    return null;
  }

  const save = async (payload: { dry_run?: boolean; files_root?: string }) => {
    setBusy(true);
    setError(null);
    try {
      const next = await transport.updateComputerSettings!(payload);
      setSettings(next);
      if (payload.files_root !== undefined) {
        setFilesRoot(next.files_root ?? "");
      }
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać ustawienia."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      testId="computer-control-card"
      title="Obsługa komputera"
      description="Mysz, pisanie, skróty i zmiany plików wymagają zgody R2 lub sesji zaufanej. Menedżery haseł, bank, logowanie, UAC, terminale i okna administratora są zablokowane. Zatrzymasz działanie przez Ctrl+Alt+F9 albo przesunięcie myszy w róg ekranu."
    >
      {settings && !settings.available && (
        <p className="text-[#F2C97D]">Obsługa komputera działa tylko w Windows.</p>
      )}
      <ToggleRow
        label="Tylko podgląd planu (Dry Run)"
        description="AETHER pokaże na kafelku zadania, co by zrobił, ale niczego nie wykona."
        checked={settings?.dry_run ?? false}
        disabled={busy || !settings}
        testId="computer-dry-run-toggle"
        onChange={(next) => void save({ dry_run: next })}
      />
      <form
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          void save({ files_root: filesRoot.trim() });
        }}
      >
        <label htmlFor="computer-files-root" className="font-medium">
          Katalog do operacji na plikach
        </label>
        <p className="text-[#F2F2F5]/55">
          Kopiowanie, przenoszenie i zmiana nazw działają tylko w tym katalogu. Puste pole wyłącza je.
        </p>
        <div className="flex gap-2">
          <input
            id="computer-files-root"
            value={filesRoot}
            disabled={busy || !settings}
            onChange={(e) => setFilesRoot(e.target.value)}
            placeholder="np. D:\Projekty"
            className={`${FIELD} min-w-0 flex-1`}
          />
          <button
            type="submit"
            disabled={busy || !settings || filesRoot.trim() === (settings.files_root ?? "")}
            className={SECONDARY_BUTTON}
          >
            Zapisz
          </button>
        </div>
      </form>
      {error && (
        <p role="alert" className="text-[#F4A6B0]">
          {error}
        </p>
      )}
    </Card>
  );
}
