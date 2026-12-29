import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { KnowledgeStatus } from "../../types/system";
import { Badge, Card, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./ui";

const POLL_MS = 1000;

/** Folders that may be searched with /ask-docs. The index stays in the local database. */
export function KnowledgeCard({ transport }: { transport: AetherTransport }) {
  const [status, setStatus] = useState<KnowledgeStatus | null>(null);
  const [folder, setFolder] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const indexing = Boolean(status?.indexing);

  useEffect(() => {
    let cancelled = false;
    transport.getKnowledge!().then(
      (next) => !cancelled && setStatus(next),
      (err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać listy folderów."))
    );
    return () => {
      cancelled = true;
    };
  }, [transport]);
  useEffect(() => {
    if (!indexing) {
      return;
    }
    const timer = window.setInterval(
      () => void transport.getKnowledge!().then(setStatus, () => undefined),
      POLL_MS
    );
    return () => window.clearInterval(timer);
  }, [indexing, transport]);

  const run = async (action: () => Promise<KnowledgeStatus>) => {
    setBusy(true);
    setError(null);
    try {
      setStatus(await action());
      return true;
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać folderów."));
      return false;
    } finally {
      setBusy(false);
    }
  };
  const paths = status?.folders.map((item) => item.path) ?? [];

  return (
    <Card
      testId="knowledge-card"
      title="Moje pliki"
      description="AETHER przeszukuje te foldery lokalnie po komendzie /ask-docs. Do Gemini trafiają tylko wybrane fragmenty i zawsze po zgodzie R2."
      badge={
        status && (
          <Badge health={indexing ? "warn" : paths.length > 0 ? "ok" : "off"}>
            {indexing ? `Indeksuję ${status.done}/${status.total || "…"}` : `Pliki: ${status.files}`}
          </Badge>
        )
      }
    >
      {paths.length > 0 && (
        <ul className="divide-y divide-white/6">
          {status!.folders.map((item) => (
            <li key={item.path} className="flex items-center gap-3 py-2">
              <span className="min-w-0 flex-1 break-all">{item.path}</span>
              <span className={`shrink-0 tabular-nums ${item.available ? "text-[#F2F2F5]/55" : "text-[#F2C97D]"}`}>
                {item.available ? `pliki: ${item.files}` : "niedostępny"}
              </span>
              <button
                type="button"
                aria-label={`Usuń folder: ${item.path}`}
                disabled={busy}
                onClick={() => void run(() => transport.setKnowledgeFolders!(paths.filter((path) => path !== item.path)))}
                className="text-[#F2F2F5]/60 hover:text-white"
              >
                Usuń
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void run(() => transport.setKnowledgeFolders!([...paths, folder.trim()])).then((saved) => saved && setFolder(""));
        }}
      >
        <input
          aria-label="Ścieżka folderu"
          required
          placeholder="C:\Users\…\Dokumenty\Szkoła"
          value={folder}
          onChange={(e) => setFolder(e.target.value)}
          className={`${FIELD} min-w-52 flex-1`}
        />
        <button type="submit" disabled={busy || !status} className={PRIMARY_BUTTON}>
          Dodaj folder
        </button>
        <button
          type="button"
          disabled={busy || indexing || paths.length === 0}
          onClick={() => void run(() => transport.refreshKnowledge!())}
          className={SECONDARY_BUTTON}
        >
          Odśwież indeks
        </button>
      </form>
      {(error ?? status?.error) && (
        <p role="alert" className="text-[#F4A6B0]">
          {error ?? status?.error}
        </p>
      )}
      <p className="text-[#F2F2F5]/50">
        Foldery systemowe, .ssh, pliki .env i klucze są pomijane, a wiersze wyglądające na sekrety nie trafiają do indeksu.{" "}
        {status?.notes ? "Notatki z wtyczki Notatki też są przeszukiwane." : "Włącz wtyczkę Notatki, aby przeszukiwać też notatki."}
      </p>
    </Card>
  );
}
