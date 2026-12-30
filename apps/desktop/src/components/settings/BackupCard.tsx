import { useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { BackupCounts } from "../../types/system";
import { Card, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./ui";

const LABELS: Record<string, string> = {
  settings: "ustawienia",
  notes: "notatki",
  flashcards: "fiszki",
  habits: "nawyki",
  documents: "dokumenty Markdown",
  playbooks: "playbooki",
  scenes: "sceny",
  workspaces: "układy okien",
  context_rules: "reguły okien",
};
const MAX_BYTES = 30_000_000;

const describe = (counts: BackupCounts) =>
  Object.entries(counts)
    .filter(([, count]) => count > 0)
    .map(([name, count]) => `${LABELS[name] ?? name}: ${count}`)
    .join(", ") || "nic nowego";

export function BackupCard({ transport, onImported }: { transport: AetherTransport; onImported?: () => void }) {
  const [file, setFile] = useState<{ name: string; content: string; counts: BackupCounts } | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<void>, fallback: string) => {
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    } finally {
      setBusy(false);
    }
  };
  const choose = (chosen: File) =>
    run(async () => {
      setFile(null);
      if (chosen.size > MAX_BYTES) {
        setError("Plik jest za duży na kopię AETHER-a.");
        return;
      }
      const content = await chosen.text();
      setFile({ name: chosen.name, content, counts: await transport.previewBackup!(content) });
    }, "Nie udało się odczytać pliku.");

  return (
    <Card
      testId="backup-card"
      title="Kopia danych"
      description="Jeden plik JSON z ustawieniami wyglądu, notatkami, fiszkami, nawykami, dokumentami, playbookami i scenami. Nie zawiera kluczy API, tokenów, rozmów ani dzienników."
    >
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              const saved = await transport.exportBackup!();
              setMessage(`Zapisano ${saved.path} (${describe(saved.counts)}).`);
            }, "Nie udało się zapisać kopii.")
          }
          className={PRIMARY_BUTTON}
        >
          Eksportuj
        </button>
        <label className={`${SECONDARY_BUTTON} cursor-pointer focus-within:border-edge-strong`}>
          Wybierz plik do importu
          <input
            type="file"
            aria-label="Plik kopii"
            accept=".json,application/json"
            className="sr-only"
            onChange={(e) => {
              const chosen = e.target.files?.[0];
              e.target.value = "";
              if (chosen) {
                void choose(chosen);
              }
            }}
          />
        </label>
      </div>
      {file && (
        <div data-testid="backup-preview" className="flex flex-wrap items-center gap-3 rounded-lg bg-tint/5 p-3">
          <p className="min-w-0 flex-1">
            <span className="font-medium">{file.name}</span>: {describe(file.counts)}. Import dodaje brakujące rzeczy i niczego nie usuwa.
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const done = await transport.importBackup!(file.content);
                setMessage(`Dodano: ${describe(done.added)}.${done.skipped ? ` Pominięto: ${done.skipped}.` : ""}`);
                setFile(null);
                onImported?.();
              }, "Nie udało się zaimportować kopii.")
            }
            className={PRIMARY_BUTTON}
          >
            Importuj
          </button>
        </div>
      )}
      {message && (
        <p role="status" className="break-all text-ok-text">
          {message}
        </p>
      )}
      {error && (
        <p role="alert" className="text-danger-text">
          {error}
        </p>
      )}
    </Card>
  );
}
