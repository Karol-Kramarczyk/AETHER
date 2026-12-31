import { useState } from "react";
import type { VoiceSettings, VoiceSettingsUpdatePayload } from "../../types/system";
import { Card, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON, ToggleRow } from "./ui";

const MAX_ENTRIES = 100;

/** How the text is read aloud. The conversation and the logs keep the digits. */
export function SpeechTextCard({
  settings,
  locked,
  onUpdate,
}: {
  settings: VoiceSettings;
  locked: boolean;
  onUpdate?: (payload: VoiceSettingsUpdatePayload) => Promise<void> | void;
}) {
  const saved = settings.pronunciation_map ?? {};
  const [written, setWritten] = useState("");
  const [spoken, setSpoken] = useState("");
  const entries = Object.entries(saved);
  const save = (next: Record<string, string>) => void onUpdate?.({ pronunciation_map: next });
  return (
    <Card testId="speech-text-card" title="Wymowa" description="Zmienia tylko to, co słychać. Czat, tabele i logi zachowują cyfry.">
      <ToggleRow
        label="Czytaj liczby i skróty słownie"
        description="Na przykład „37.8 GB” to „trzydzieści siedem przecinek osiem gigabajta”."
        checked={settings.normalize_speech ?? true}
        disabled={locked}
        testId="voice-normalize-toggle"
        onChange={(normalize_speech) => void onUpdate?.({ normalize_speech })}
      />
      <ToggleRow
        label="Dźwięk wyciszenia mikrofonu"
        description="Dwa ciche tony: opadające po wyciszeniu, rosnące po włączeniu."
        checked={settings.mic_sounds ?? true}
        disabled={locked}
        testId="voice-mic-sounds-toggle"
        onChange={(mic_sounds) => void onUpdate?.({ mic_sounds })}
      />
      <div className="space-y-2">
        <p className="font-medium">Mapa wymowy</p>
        <p className="leading-relaxed text-muted">Własna wymowa nazw i skrótów, np. „AETHER” jako „eter”.</p>
        {entries.map(([word, reading]) => (
          <div key={word} data-testid="pronunciation-row" className="flex items-center gap-3">
            <span className="min-w-0 flex-1 truncate select-text">{word}</span>
            <span aria-hidden="true" className="text-muted">→</span>
            <span className="min-w-0 flex-1 truncate select-text">{reading}</span>
            <button
              type="button"
              aria-label={`Usuń wymowę: ${word}`}
              disabled={locked}
              onClick={() => save(Object.fromEntries(entries.filter(([key]) => key !== word)))}
              className={SECONDARY_BUTTON}
            >
              Usuń
            </button>
          </div>
        ))}
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (written.trim() && spoken.trim()) {
              save({ ...saved, [written.trim()]: spoken.trim() });
              setWritten("");
              setSpoken("");
            }
          }}
        >
          <input aria-label="Zapis" placeholder="Zapis" maxLength={40} value={written} onChange={(e) => setWritten(e.target.value)} className={`${FIELD} min-w-0 flex-1`} />
          <input aria-label="Wymowa" placeholder="Wymowa" maxLength={80} value={spoken} onChange={(e) => setSpoken(e.target.value)} className={`${FIELD} min-w-0 flex-1`} />
          <button type="submit" disabled={locked || !written.trim() || !spoken.trim() || entries.length >= MAX_ENTRIES} className={PRIMARY_BUTTON}>
            Dodaj wymowę
          </button>
        </form>
      </div>
    </Card>
  );
}
