import { useEffect, useState } from "react";
import type { AetherTransport } from "../../services/apiClient";
import { errorText } from "../../services/errors";
import type {
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  RemindersResponse,
  Scene,
  SceneStep,
  TaskRecord,
} from "../../types/system";
import { RemindersPanel } from "../RemindersPanel";
import { RoutinesPanel } from "../RoutinesPanel";
import { ContextRulesCard } from "./ContextRulesCard";
import { describeStep, kindOf, newStep, STEP_KINDS } from "./sceneSteps";
import { ShortcutsCard } from "./ShortcutsCard";
import { Card, DANGER_BUTTON, FIELD, PRIMARY_BUTTON, SECONDARY_BUTTON } from "./ui";
import { WatchersCard } from "./WatchersCard";
import { WorkspacesCard } from "./WorkspacesCard";

const MAX_STEPS = 10;

interface AutomationTabProps {
  transport: AetherTransport;
  reminders: RemindersResponse | null;
  onRemoveReminder: (id: string) => void;
  onTaskStarted: (task: TaskRecord) => void;
  onSpeak?: (text: string) => void;
  desktopSettings?: DesktopSettings | null;
  updatingDesktopSettings?: boolean;
  pushToTalk?: string;
  onUpdateDesktopSettings?: (payload: DesktopSettingsUpdatePayload) => Promise<void> | void;
}

interface Draft {
  id?: string;
  name: string;
  steps: SceneStep[];
}

function SceneEditor({
  draft,
  busy,
  onChange,
  onSave,
  onCancel,
}: {
  draft: Draft;
  busy: boolean;
  onChange: (draft: Draft) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const setStep = (index: number, step: SceneStep) =>
    onChange({ ...draft, steps: draft.steps.map((item, i) => (i === index ? step : item)) });
  const move = (index: number) => {
    const steps = [...draft.steps];
    [steps[index - 1], steps[index]] = [steps[index], steps[index - 1]];
    onChange({ ...draft, steps });
  };
  return (
    <form
      data-testid="scene-editor"
      className="space-y-3 rounded-lg bg-tint/4 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSave();
      }}
    >
      <input
        aria-label="Nazwa sceny"
        required
        minLength={2}
        maxLength={60}
        value={draft.name}
        placeholder="Nazwa, np. Tryb nauki"
        onChange={(e) => onChange({ ...draft, name: e.target.value })}
        className={`${FIELD} w-full`}
      />
      <ol className="space-y-2">
        {draft.steps.map((step, index) => {
          const kind = kindOf(step);
          const label = `Krok ${index + 1}`;
          return (
            <li key={index} className="flex flex-wrap items-center gap-2">
              <span className="w-5 text-right text-muted tabular-nums">{index + 1}.</span>
              <span className="min-w-36 flex-1">{kind?.label ?? step.tool}</span>
              {kind?.options && (
                <select
                  aria-label={`${label}: ${kind.label}`}
                  value={kind.read(step.args)}
                  onChange={(e) => setStep(index, { ...step, args: kind.write(e.target.value, step.args) })}
                  className={FIELD}
                >
                  {kind.options.map(([value, text]) => (
                    <option key={value} value={value}>
                      {text}
                    </option>
                  ))}
                </select>
              )}
              {kind?.input && (
                <input
                  aria-label={`${label}: ${kind.label}`}
                  required
                  type={kind.input.type}
                  min={kind.input.min}
                  max={kind.input.max}
                  placeholder={kind.input.placeholder}
                  value={kind.read(step.args)}
                  onChange={(e) => setStep(index, { ...step, args: kind.write(e.target.value, step.args) })}
                  className={`${FIELD} ${kind.input.type === "number" ? "w-20" : "w-60"}`}
                />
              )}
              <button
                type="button"
                aria-label={`${label}: przesuń wyżej`}
                disabled={index === 0}
                onClick={() => move(index)}
                className="px-1.5 text-muted hover:text-fg disabled:opacity-25"
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`${label}: usuń`}
                onClick={() => onChange({ ...draft, steps: draft.steps.filter((_, i) => i !== index) })}
                className="px-1.5 text-muted hover:text-fg"
              >
                ×
              </button>
            </li>
          );
        })}
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Dodaj krok"
          value=""
          disabled={draft.steps.length >= MAX_STEPS}
          onChange={(e) => {
            const kind = STEP_KINDS.find((item) => item.id === e.target.value);
            if (kind) {
              onChange({ ...draft, steps: [...draft.steps, newStep(kind)] });
            }
          }}
          className={FIELD}
        >
          <option value="">Dodaj krok…</option>
          {STEP_KINDS.map((kind) => (
            <option key={kind.id} value={kind.id}>
              {kind.label}
            </option>
          ))}
        </select>
        <button type="button" onClick={onCancel} className={`${SECONDARY_BUTTON} ml-auto`}>
          Anuluj
        </button>
        <button type="submit" disabled={busy || draft.steps.length === 0} className={PRIMARY_BUTTON}>
          Zapisz scenę
        </button>
      </div>
    </form>
  );
}

export function AutomationTab({
  transport,
  reminders,
  onRemoveReminder,
  onTaskStarted,
  onSpeak,
  desktopSettings = null,
  updatingDesktopSettings = false,
  pushToTalk,
  onUpdateDesktopSettings,
}: AutomationTabProps) {
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    transport
      .getScenes?.()
      .then((next) => {
        if (!cancelled) {
          setScenes(next);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(errorText(err, "Nie udało się odczytać scen."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [transport]);

  const run = async (action: () => Promise<void>, fallback: string) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    run(async () => {
      setScenes(await transport.saveScene!(draft!));
      setDraft(null);
    }, "Nie udało się zapisać sceny.");

  return (
    <div className="space-y-4">
      {transport.getRoutines && (
        <Card
          testId="routines-card"
          title="Rutyny"
          description="AETHER sam przygotuje brief albo o czymś przypomni o wybranej porze. Rutyny tylko czytają dane (R0–R1) i nie przerywają w trybie „Nie przeszkadzać”."
        >
          <RoutinesPanel transport={transport} onSpeak={onSpeak} />
        </Card>
      )}
      <Card
        testId="scenes-card"
        title="Sceny"
        description="Kilka kroków pod jednym przyciskiem, poleceniem lub skrótem, np. „włącz tryb nauki”. Jeśli któryś krok wymaga zgody R2 lub R3, przed startem zobaczysz jedną kartę ze wszystkimi krokami. Klikania, pisania i plików nie można tu dodać."
      >
        <ul className="divide-y divide-edge/60">
          {scenes.map((scene) => (
            <li key={scene.id} data-testid="scene-row" className="py-3">
              {draft?.id === scene.id ? (
                <SceneEditor
                  draft={draft}
                  busy={busy}
                  onChange={setDraft}
                  onSave={() => void save()}
                  onCancel={() => setDraft(null)}
                />
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <div className="min-w-48 flex-1">
                    <p className="font-medium">{scene.name}</p>
                    <p className="mt-0.5 text-muted">{scene.steps.map(describeStep).join(" → ")}</p>
                  </div>
                  <button
                    type="button"
                    aria-label={`Uruchom: ${scene.name}`}
                    disabled={busy}
                    onClick={() =>
                      void run(
                        async () => onTaskStarted(await transport.runScene!(scene.id)),
                        "Nie udało się uruchomić sceny."
                      )
                    }
                    className={PRIMARY_BUTTON}
                  >
                    Uruchom
                  </button>
                  <button
                    type="button"
                    aria-label={`Edytuj: ${scene.name}`}
                    disabled={busy}
                    onClick={() => setDraft(scene)}
                    className={SECONDARY_BUTTON}
                  >
                    Edytuj
                  </button>
                  <button
                    type="button"
                    aria-label={`Usuń: ${scene.name}`}
                    disabled={busy}
                    onClick={() =>
                      void run(
                        async () => setScenes(await transport.deleteScene!(scene.id)),
                        "Nie udało się usunąć sceny."
                      )
                    }
                    className={DANGER_BUTTON}
                  >
                    Usuń
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
        {draft && !draft.id ? (
          <SceneEditor
            draft={draft}
            busy={busy}
            onChange={setDraft}
            onSave={() => void save()}
            onCancel={() => setDraft(null)}
          />
        ) : (
          <div>
            <button
              type="button"
              disabled={busy}
              onClick={() => setDraft({ name: "", steps: [] })}
              className={SECONDARY_BUTTON}
            >
              Nowa scena
            </button>
          </div>
        )}
        {error && (
          <p role="alert" className="text-danger-text">
            {error}
          </p>
        )}
      </Card>

      <ShortcutsCard
        key={scenes.map((scene) => `${scene.id}${scene.name}`).join()}
        transport={transport}
        settings={desktopSettings}
        busy={updatingDesktopSettings}
        pushToTalk={pushToTalk}
        onUpdate={onUpdateDesktopSettings}
      />

      {transport.getWatchers && <WatchersCard transport={transport} />}

      {transport.getWorkspaces && <WorkspacesCard transport={transport} onTaskStarted={onTaskStarted} />}

      {transport.getContextRules && <ContextRulesCard transport={transport} />}

      <Card title="Timery i przypomnienia">
        <RemindersPanel reminders={reminders} onRemove={onRemoveReminder} />
      </Card>
    </div>
  );
}
