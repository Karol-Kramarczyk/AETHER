import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import {
  DEFAULT_MIC_KEYS, GLOBAL_SHORTCUTS, KILL_SWITCH_KEYS, polishLetter, PUSH_TO_TALK_KEYS, shortcutOwner, type ShortcutField,
} from "../../services/shortcuts";
import type { DesktopSettings, DesktopSettingsUpdatePayload, GlobalShortcut, SceneShortcut } from "../../types/system";
import { Card, FIELD, Row } from "./ui";

/** Every global shortcut in one place. A shortcut that is already used cannot be chosen. */
export function ShortcutsCard({
  transport,
  settings,
  busy,
  pushToTalk = PUSH_TO_TALK_KEYS,
  onUpdate,
}: {
  transport?: AetherTransport;
  settings: DesktopSettings | null;
  busy: boolean;
  pushToTalk?: string;
  onUpdate?: (payload: DesktopSettingsUpdatePayload) => Promise<void> | void;
}) {
  const [scene, setScene] = useState<SceneShortcut | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    transport?.getSceneShortcut?.().then((next) => !cancelled && setScene(next)).catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const picker = (field: ShortcutField, label: string, description: string, value: GlobalShortcut) => {
    const letter = polishLetter(value);
    return (
      <Row
        label={label}
        description={
          <>
            {description}
            {letter && (
              <span data-testid={`${field}-altgr`} className="mt-1 block text-warn-text">
                {`Na polskiej klawiaturze ten skrót to także prawy Alt i litera „${letter}”, więc nie wpiszesz jej w innych programach.`}
              </span>
            )}
          </>
        }
      >
        <select
          aria-label={label}
          data-testid={`${field}-select`}
          value={value}
          disabled={busy || !settings || !onUpdate}
          onChange={(e) => void onUpdate?.({ [field]: e.target.value as GlobalShortcut })}
          className={`${FIELD} max-w-56`}
        >
          {GLOBAL_SHORTCUTS.map((keys) => {
            const owner = keys === value ? null : shortcutOwner(keys, field, settings, pushToTalk);
            return (
              <option key={keys} value={keys} disabled={owner !== null}>
                {keys === "disabled" ? "Nieprzypisany" : owner ? `${keys} · zajęty` : keys}
              </option>
            );
          })}
        </select>
      </Row>
    );
  };

  return (
    <Card
      testId="shortcuts-card"
      title="Skróty globalne"
      description="Działają w całym Windows, także w grach na pełnym ekranie. AETHER nie pozwala przypisać dwóch akcji do jednego skrótu."
    >
      {picker("mic_shortcut", "Wyciszenie mikrofonu", "Wycisza mikrofon w Windows i nasłuch AETHER-a jednocześnie.", settings?.mic_shortcut ?? DEFAULT_MIC_KEYS)}
      {picker("scene_shortcut", "Uruchomienie sceny", "Uruchamia scenę wybraną poniżej. Zgoda R2 i R3 nadal jest wymagana.", settings?.scene_shortcut ?? "disabled")}
      {scene && transport?.setSceneShortcut && (
        <Row label="Scena dla skrótu">
          <select
            aria-label="Scena dla skrótu"
            data-testid="shortcut-scene-select"
            value={scene.shortcut_scene ?? ""}
            onChange={(e) => {
              setError(null);
              transport.setSceneShortcut!(e.target.value || null)
                .then(setScene)
                .catch((err: unknown) => setError(errorText(err, "Nie udało się zapisać sceny dla skrótu.")));
            }}
            className={`${FIELD} max-w-56`}
          >
            <option value="">Nie wybrano</option>
            {scene.scenes.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </Row>
      )}
      {picker("context_shortcut", "Szybkie akcje schowka przy Orbie", "Otwiera przy Orbie menu dla skopiowanego tekstu: przetłumacz, popraw, skróć, wyjaśnij albo zapisz do notatek.", settings?.context_shortcut ?? "disabled")}
      <Row label="Skróty stałe" description="Zarezerwowane, więc nie można ich przypisać do innej akcji.">
        <span className="space-x-2 font-mono text-muted">
          <kbd title="Kill-Switch">{KILL_SWITCH_KEYS}</kbd>
          <kbd title="Push-to-Talk">{pushToTalk}</kbd>
        </span>
      </Row>
      {error && <p role="alert" className="text-danger-text">{error}</p>}
    </Card>
  );
}
