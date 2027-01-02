import { ENABLE_AETHER_SPACE } from "../../config/features";
import type {
  AetherSpaceSettings,
  AetherSpaceStatus,
  HandSteeringSettingsUpdate,
  HandSteeringStatus,
  PreviewFps,
  PreviewSize,
  SteeringAction,
  SteeringGesture,
  VisionStatusResponse,
} from "../../types/system";
import {
  Badge,
  Card,
  DataList,
  FIELD,
  PRIMARY_BUTTON,
  Row,
  SliderField,
  StatusTile,
  ToggleRow,
} from "./ui";

const GESTURES: Array<{ id: SteeringGesture; label: string }> = [
  { id: "open_palm", label: "Otwarta dłoń (przytrzymana)" },
  { id: "pinch", label: "Pinch: kciuk + wskazujący" },
  { id: "swipe_left", label: "Machnięcie w lewo" },
  { id: "swipe_right", label: "Machnięcie w prawo" },
  { id: "thumbs_up", label: "Kciuk w górę" },
  { id: "thumbs_down", label: "Kciuk w dół" },
];

const ACTIONS: Array<{ id: SteeringAction; label: string }> = [
  { id: "none", label: "Brak akcji" },
  { id: "show_orb", label: "Pokaż Orba" },
  { id: "scroll", label: "Przewijanie (trzymaj i przesuwaj)" },
  { id: "pause_resume_task", label: "Pauza / wznowienie zadania" },
  { id: "pause_listening", label: "Wstrzymaj nasłuch" },
  { id: "interrupt_speech", label: "Przerwij czytanie" },
  { id: "deny_approval", label: "Odrzuć oczekującą zgodę" },
];

const PREVIEW_SIZES: Array<{ value: PreviewSize; label: string }> = [
  { value: "640x360", label: "640 × 360 (najlżejszy)" },
  { value: "960x540", label: "960 × 540 (domyślny)" },
  { value: "1280x720", label: "1280 × 720 (najostrzejszy)" },
];
const PREVIEW_FPS: PreviewFps[] = [15, 24, 30];

interface VisionTabProps {
  visionStatus: VisionStatusResponse | null;
  space: AetherSpaceStatus | null;
  steering: HandSteeringStatus | null;
  updating: boolean;
  onUpdateSpace?: (payload: Partial<AetherSpaceSettings>) => Promise<void> | void;
  onUpdateSteering?: (payload: HandSteeringSettingsUpdate) => Promise<void> | void;
  onToggleSteering?: (enabled: boolean) => Promise<void> | void;
  onOpenSpace?: () => void;
  onCaptureRegion?: () => void;
  enableAetherSpace?: boolean;
}

function labelOf<T extends string>(items: Array<{ id: T; label: string }>, id: T): string {
  return items.find((item) => item.id === id)?.label ?? id;
}

function SteeringCard({
  steering,
  updating,
  onUpdate,
  onToggle,
}: {
  steering: HandSteeringStatus | null;
  updating: boolean;
  onUpdate?: VisionTabProps["onUpdateSteering"];
  onToggle?: VisionTabProps["onToggleSteering"];
}) {
  const settings = steering?.settings;
  const locked = updating || !settings || !onUpdate;
  const problem = steering?.error ?? steering?.availability_reason;
  const last = steering?.running ? steering.last_gesture : null;
  const slider = (key: "sensitivity" | "smoothing" | "deadzone", label: string, min: number, max: number) => {
    const percent = Math.round((settings?.[key] ?? 0) * 100);
    return (
      <SliderField
        id={`steering-${key}`}
        testId={`steering-${key}`}
        label={label}
        valueLabel={`${percent}%`}
        min={min}
        max={max}
        step={key === "deadzone" ? 1 : 5}
        value={percent}
        disabled={locked}
        onChange={(next) => void onUpdate?.({ [key]: next / 100 })}
      />
    );
  };

  const description = ENABLE_AETHER_SPACE
    ? "Sterowanie akcjami i kursorem poza oknem AR: gesty działają w całym systemie, bez podglądu kamery. Do okien w przestrzeni służy AetherSpace. Gest nigdy nie klika ani nie zatwierdza zgód R2–R4."
    : "Sterowanie akcjami i kursorem gestami dłoni w całym systemie, bez podglądu kamery. Gest nigdy nie klika ani nie zatwierdza zgód R2–R4.";
  return (
    <Card
      testId="hand-steering-settings-card"
      title="Hand Steering — sterowanie dłonią"
      description={description}
      badge={
        <Badge testId="hand-steering-status-badge" health={steering?.running ? "ok" : "off"}>
          {steering?.running ? "Kamera włączona" : "Wyłączone"}
        </Badge>
      }
    >
      <ToggleRow
        label="Włącz sterowanie dłonią"
        description="Po każdym uruchomieniu AETHER jest wyłączone. Esc lub Ctrl+Alt+F9 zatrzymuje je z dowolnego programu."
        checked={Boolean(steering?.running)}
        disabled={updating || !onToggle || Boolean(steering?.availability_reason)}
        testId="hand-steering-toggle"
        onChange={(next) => void onToggle?.(next)}
      />
      {problem && (
        <div>
          <p role="alert" className="rounded-lg bg-warn/12 px-3 py-2 text-warn-text">
            {problem}
          </p>
        </div>
      )}
      {steering?.notice && (
        <div>
          <p role="status" className="rounded-lg bg-tint/6 px-3 py-2">
            {steering.notice}
          </p>
        </div>
      )}
      {steering?.running && (
        <p data-testid="hand-steering-last-gesture" className="text-fg/70">
          Ostatni gest:{" "}
          {last ? `${labelOf(GESTURES, last.gesture)} → ${labelOf(ACTIONS, last.action)}` : "jeszcze żaden"}
          {last?.blocked_reason && <span className="text-warn-text"> · {last.blocked_reason}</span>}
        </p>
      )}
      {slider("sensitivity", "Czułość", 10, 100)}
      {slider("smoothing", "Wygładzanie ruchu", 0, 95)}
      {slider("deadzone", "Martwa strefa", 0, 15)}
      <ToggleRow
        label="Ruch kursora palcem wskazującym"
        description="Tylko przesuwa kursor Windows. Klikasz zawsze myszą."
        checked={Boolean(settings?.cursor_enabled)}
        disabled={locked}
        testId="steering-cursor-toggle"
        onChange={(next) => void onUpdate?.({ cursor_enabled: next })}
      />
      <table className="w-full text-left" data-testid="steering-bindings">
        <caption className="sr-only">Akcje przypisane do gestów</caption>
        <thead className="text-[11px] text-muted">
          <tr>
            <th className="pb-2 font-normal">Gest</th>
            <th className="pb-2 font-normal">Akcja</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-edge/60">
          {GESTURES.map(({ id, label }) => (
            <tr key={id}>
              <th scope="row" className="py-2 pr-3 font-medium">
                {label}
              </th>
              <td className="py-2">
                <select
                  aria-label={`Akcja gestu: ${label}`}
                  data-testid={`steering-binding-${id}`}
                  value={settings?.bindings[id] ?? "none"}
                  disabled={locked}
                  onChange={(e) =>
                    void onUpdate?.({ bindings: { [id]: e.target.value as SteeringAction } })
                  }
                  className={`${FIELD} w-full`}
                >
                  {ACTIONS.filter((action) => action.id !== "scroll" || !id.startsWith("swipe")).map(
                    (action) => (
                      <option key={action.id} value={action.id}>
                        {action.label}
                      </option>
                    )
                  )}
                </select>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export function VisionTab({
  visionStatus,
  space,
  steering,
  updating,
  onUpdateSpace,
  onUpdateSteering,
  onToggleSteering,
  onOpenSpace,
  onCaptureRegion,
  enableAetherSpace = ENABLE_AETHER_SPACE,
}: VisionTabProps) {
  const settings = space?.settings;
  const locked = updating || !settings || !onUpdateSpace;
  return (
    <div className="space-y-4">
      <Card
        testId="vision-settings-card"
        title="Screen Vision — analiza ekranu"
        description="Działa tylko na Twoje polecenie. Wysłanie zrzutu do Gemini wymaga zgody R2, a okna wrażliwe (bank, menedżer haseł, tryb prywatny) są zawsze blokowane na poziomie R4."
        badge={<Badge health="off">Na żądanie</Badge>}
      >
        {onCaptureRegion && (
          <Row
            label="Wycinek ekranu"
            description="Zaznaczasz prostokąt, a potem wybierasz: lokalny odczyt tekstu albo Gemini po zgodzie R2."
          >
            <button
              type="button"
              data-testid="vision-region-btn"
              onClick={onCaptureRegion}
              className={PRIMARY_BUTTON}
            >
              Zaznacz obszar ekranu
            </button>
          </Row>
        )}
        {visionStatus ? (
          <>
            <div className="grid gap-2 @lg:grid-cols-2">
              <StatusTile
                testId="vision-diag-capture"
                label={`Zrzut ekranu (${visionStatus.capture_engine})`}
                ok={visionStatus.capture_available}
                status={visionStatus.capture_available ? "Gotowy" : "Niedostępny"}
                detail={visionStatus.capture_reason}
              />
              <StatusTile
                testId="vision-diag-ocr"
                label={`Lokalny odczyt tekstu OCR (${visionStatus.ocr_engine})`}
                ok={visionStatus.ocr_available}
                status={visionStatus.ocr_available ? "Gotowy" : "Niedostępny"}
                detail={
                  visionStatus.ocr_reason ??
                  "Opcjonalny: Gemini Vision analizuje obraz także bez OCR."
                }
              />
            </div>
            <div data-testid="vision-privacy-guarantees">
              <DataList
                items={[
                  [
                    "Nagrywanie w tle",
                    visionStatus.background_recording ? "Aktywne" : "Wyłączone (na stałe)",
                  ],
                  [
                    "Domyślna wysyłka zrzutów do chmury",
                    visionStatus.cloud_upload_default ? "Włączona" : "Wyłączona",
                  ],
                  ["Zapisywanie zrzutów na dysku", "Wyłączone domyślnie"],
                ]}
              />
            </div>
          </>
        ) : (
          <p className="text-warn-text">Backend nie zwrócił stanu modułu wzroku.</p>
        )}
      </Card>

      {enableAetherSpace && (
      <Card
        testId="aetherspace-settings-card"
        title="AetherSpace — przestrzeń AR"
        description="Podgląd z kamery z pływającymi oknami, które chwytasz dłonią lub myszą. Gesty działają tylko na tej scenie. Obraz nie opuszcza komputera i nie jest zapisywany."
      >
        {space?.availability_reason && (
          <div>
            <p role="alert" className="rounded-lg bg-warn/12 px-3 py-2 text-warn-text">
              {space.availability_reason}
            </p>
          </div>
        )}
        <Row label="Scena AR" description="Kamerę włączasz osobnym przyciskiem na scenie. Wyjście ze sceny ją wyłącza.">
          <button
            type="button"
            data-testid="open-aetherspace-btn"
            disabled={!onOpenSpace}
            onClick={onOpenSpace}
            className={PRIMARY_BUTTON}
          >
            Otwórz AetherSpace
          </button>
        </Row>
        <Row label="Kamera" description="Wspólna dla AetherSpace i Hand Steering; naraz używa jej jeden tryb.">
          <select
            aria-label="Źródło kamery"
            data-testid="camera-select"
            value={settings?.camera_index ?? 0}
            disabled={locked}
            onChange={(e) => void onUpdateSpace?.({ camera_index: Number(e.target.value) })}
            className={FIELD}
          >
            {(space?.cameras ?? []).map((camera) => (
              <option key={camera.index} value={camera.index}>
                {camera.name}
              </option>
            ))}
          </select>
        </Row>
        <Row label="Rozdzielczość podglądu">
          <select
            aria-label="Rozdzielczość podglądu"
            data-testid="aetherspace-size-select"
            value={settings?.preview_size ?? "960x540"}
            disabled={locked}
            onChange={(e) => void onUpdateSpace?.({ preview_size: e.target.value as PreviewSize })}
            className={FIELD}
          >
            {PREVIEW_SIZES.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Row>
        <Row label="Limit klatek" description="Mniej klatek to mniejsze obciążenie procesora.">
          <select
            aria-label="Limit klatek podglądu"
            data-testid="aetherspace-fps-select"
            value={settings?.preview_fps ?? 30}
            disabled={locked}
            onChange={(e) =>
              void onUpdateSpace?.({ preview_fps: Number(e.target.value) as PreviewFps })
            }
            className={FIELD}
          >
            {PREVIEW_FPS.map((fps) => (
              <option key={fps} value={fps}>
                {fps} kl./s
              </option>
            ))}
          </select>
        </Row>
        <ToggleRow
          label="Odbicie lustrzane"
          checked={settings?.mirror ?? true}
          disabled={locked}
          testId="aetherspace-mirror-toggle"
          onChange={(next) => void onUpdateSpace?.({ mirror: next })}
        />
        <ToggleRow
          label="Pokaż szkielet dłoni"
          checked={settings?.show_skeleton ?? true}
          disabled={locked}
          testId="aetherspace-skeleton-toggle"
          onChange={(next) => void onUpdateSpace?.({ show_skeleton: next })}
        />
      </Card>
      )}

      <SteeringCard
        steering={steering}
        updating={updating}
        onUpdate={onUpdateSteering}
        onToggle={onToggleSteering}
      />
    </div>
  );
}
