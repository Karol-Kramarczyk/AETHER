import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type { CustomPromptResponse } from "../../types/system";
import { Card, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./ui";

/** The user's own style rules. They are kept in SQLite and always stand below the R0–R4 rules. */
export function CustomPromptCard({ transport }: { transport: AetherTransport }) {
  const [saved, setSaved] = useState<CustomPromptResponse | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport.getCustomPrompt!()
      .then((next) => {
        if (!cancelled) {
          setSaved(next);
          setText(next.instructions);
        }
      })
      .catch((err: unknown) => !cancelled && setError(errorText(err, "Nie udało się odczytać własnych instrukcji.")));
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const run = async (action: () => Promise<CustomPromptResponse>, done: string | null) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setSaved(await action());
      setNotice(done);
    } catch (err) {
      setError(errorText(err, "Nie udało się zapisać własnych instrukcji."));
    } finally {
      setBusy(false);
    }
  };
  const limit = saved?.max_length ?? 1500;

  return (
    <Card
      testId="custom-prompt-card"
      title="Dodatkowe instrukcje systemowe"
      description="Twoje zasady stylu, np. „odpowiadaj w punktach”. Działają od następnej wiadomości. Zawsze stoją pod zasadami R0–R4, więc nie mogą znieść zgód ani maskowania sekretów."
    >
      <div className="space-y-2">
        <textarea
          aria-label="Dodatkowe instrukcje systemowe"
          data-testid="custom-instructions-input"
          rows={5}
          maxLength={limit}
          value={text}
          disabled={!saved || busy}
          onChange={(e) => {
            setText(e.target.value);
            setNotice(null);
          }}
          className={`${FIELD} w-full resize-y leading-relaxed`}
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="custom-instructions-save"
            disabled={!saved || busy || text.trim() === saved.instructions}
            onClick={() => void run(() => transport.saveCustomPrompt!(text), "Zapisano. Nowe zasady działają od następnej wiadomości.")}
            className={PRIMARY_BUTTON}
          >
            Zapisz instrukcje
          </button>
          <button
            type="button"
            data-testid="custom-prompt-open"
            disabled={!saved || busy}
            onClick={() => void run(() => transport.openCustomPromptFile!(), null)}
            className={SECONDARY_BUTTON}
          >
            Otwórz plik promptu
          </button>
          <span data-testid="custom-instructions-count" className="ml-auto text-muted tabular-nums">{`${text.length} / ${limit}`}</span>
        </div>
        {notice && <p role="status" className="text-ok-text">{notice}</p>}
        {error && <p role="alert" className="text-danger-text">{error}</p>}
      </div>
      {saved && (
        <div>
          <p className="font-medium">Plik promptu</p>
          <p className="mt-0.5 font-mono text-[11px] break-all text-muted">{saved.file_path}</p>
          <p className="mt-0.5 text-muted">{saved.file_exists ? `Wczytano znaków: ${saved.file_chars}` : "Plik jeszcze nie istnieje. Limit to 4 KB."}</p>
          {saved.file_problem && <p className="mt-1 text-warn-text">{saved.file_problem}</p>}
        </div>
      )}
      {saved && (
        <details>
          <summary className="cursor-pointer font-medium">Podgląd całego promptu</summary>
          <p className="mt-1 text-muted">Tylko do odczytu, z zamaskowanymi sekretami. To ostatnia zapisana wersja.</p>
          <pre data-testid="custom-prompt-preview" className="mt-2 max-h-80 overflow-auto rounded-lg bg-tint/4 p-3 font-mono text-[11px] whitespace-pre-wrap select-text">
            {saved.preview}
          </pre>
        </details>
      )}
    </Card>
  );
}
