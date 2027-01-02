import type { AetherTransport } from "../../services/apiClient";
import type {
  CommandBarShortcut,
  DesktopSettings,
  DesktopSettingsUpdatePayload,
  OrbPanelSide,
} from "../../types/system";
import { AboutCard } from "./AboutCard";
import { AccentPicker, ThemePicker } from "./AccentPicker";
import { BackupCard } from "./BackupCard";
import { LanguageCard, StartupCard } from "./StartupCard";
import { Card, DANGER_BUTTON, FIELD, Row, SECONDARY_BUTTON, ToggleRow } from "./ui";

const SHORTCUTS: Array<{ value: CommandBarShortcut; label: string }> = [
  { value: "Alt+P", label: "Alt+P" },
  { value: "Ctrl+Alt+P", label: "Ctrl+Alt+P" },
  { value: "Ctrl+Alt+Space", label: "Ctrl+Alt+Space" },
  { value: "Ctrl+Alt+A", label: "Ctrl+Alt+A" },
  { value: "disabled", label: "Wyłączony" },
];

const ORB_SIDES: Array<{ value: OrbPanelSide; label: string }> = [
  { value: "right", label: "Prawa (domyślna)" },
  { value: "left", label: "Lewa" },
];

interface GeneralTabProps {
  transport?: AetherTransport;
  onImported?: () => void;
  settings: DesktopSettings | null;
  busy: boolean;
  onUpdate?: (payload: DesktopSettingsUpdatePayload) => Promise<void> | void;
  onEnterFloatingOrb?: () => void;
  onResetOrbPosition?: () => void;
  onTriggerKillSwitch?: () => void;
  onClearClipboardHistory?: () => Promise<void> | void;
}

export function GeneralTab({
  transport,
  onImported,
  settings,
  busy,
  onUpdate,
  onEnterFloatingOrb,
  onResetOrbPosition,
  onTriggerKillSwitch,
  onClearClipboardHistory,
}: GeneralTabProps) {
  const locked = busy || !onUpdate;
  return (
    <div data-testid="desktop-native-settings-card" className="space-y-4">
      {transport?.getLanguage && <LanguageCard transport={transport} />}

      <StartupCard
        transport={transport}
        saved={Boolean(settings?.autostart_enabled)}
        disabled={locked}
        onChange={(next) => onUpdate?.({ autostart_enabled: next })}
      />

      <Card title="Wygląd" description="Motyw ustala tło, powierzchnie i tekst. Akcent zmienia tylko przyciski, zaznaczenia i drobne wyróżnienia.">
        <ThemePicker
          value={settings?.theme ?? "obsidian-glass"}
          disabled={locked}
          onChange={(theme) => void onUpdate?.({ theme })}
        />
        <AccentPicker
          theme={settings?.theme ?? "obsidian-glass"}
          value={settings?.accent ?? "theme"}
          disabled={locked}
          onChange={(accent) => void onUpdate?.({ accent })}
        />
      </Card>

      <Card title="Orb">
        <Row
          label="Tryb pływającej kuli"
          description="Podwójne kliknięcie Orba wraca do pełnego panelu."
        >
          <button
            type="button"
            data-testid="settings-enter-orb-btn"
            disabled={!onEnterFloatingOrb}
            onClick={onEnterFloatingOrb}
            className={SECONDARY_BUTTON}
          >
            Przełącz na Orba
          </button>
        </Row>
        <ToggleRow
          label="Zawsze na wierzchu"
          ariaLabel="Floating Orb zawsze na wierzchu"
          description="Orb pozostaje nad oknami innych aplikacji."
          checked={settings?.floating_orb_always_on_top ?? true}
          disabled={locked}
          testId="floating-always-on-top-toggle"
          onChange={(next) => void onUpdate?.({ floating_orb_always_on_top: next })}
        />
        <ToggleRow
          label="Teraz odtwarzane pod Orbem"
          description="Wąska pigułka z tytułem, tylko gdy coś gra. Po kliknięciu: multimedia, procesor, RAM i „Nie przeszkadzać”."
          checked={Boolean(settings?.orb_widget_enabled)}
          disabled={locked}
          testId="orb-widget-toggle"
          onChange={(next) => void onUpdate?.({ orb_widget_enabled: next })}
        />
        <ToggleRow
          label="Kontekstowe paski Orba"
          description="Przy poleceniach o głośności, timerach, muzyce i stanie komputera obok Orba na chwilę wysuwa się pasek. Znika, gdy odsuniesz mysz, klikniesz gdzie indziej albo zaczniesz pisać."
          checked={settings?.orb_context_bars_enabled ?? true}
          disabled={locked}
          testId="orb-context-bars-toggle"
          onChange={(next) => void onUpdate?.({ orb_context_bars_enabled: next })}
        />
        <ToggleRow
          label="Napisy przy Orbie podczas mówienia"
          description="Pokazuje lekki dymek napisów na żywo obok pływającego Orba podczas odczytu TTS i płynnie go wygasza po zakończeniu mowy."
          checked={settings?.orb_live_captions_enabled ?? true}
          disabled={locked}
          testId="orb-live-captions-toggle"
          onChange={(next) => void onUpdate?.({ orb_live_captions_enabled: next })}
        />
        <ToggleRow
          label="Oczy Orba"
          description="Spokojne oczy w szklanej kuli: mrugają, zerkają na kursor i pokazują stan AETHER-a."
          checked={settings?.orb_eyes_enabled ?? true}
          disabled={locked}
          testId="orb-eyes-toggle"
          onChange={(next) => void onUpdate?.({ orb_eyes_enabled: next })}
        />
        <ToggleRow
          label="Dźwięki optycznego szkła"
          description="Ultra-subtelne dźwięki interfejsu syntetyzowane w locie (Web Audio). Respektują tryb DND i wyciszenie."
          checked={settings?.ui_sounds_enabled ?? true}
          disabled={locked}
          testId="ui-sounds-toggle"
          onChange={(next) => void onUpdate?.({ ui_sounds_enabled: next })}
        />
        <ToggleRow
          label="Auto-DND w pełnym ekranie"
          description="Automatycznie wycisza pigułki i dźwięki, gdy na Windows działa pełnoekranowa gra lub aplikacja."
          checked={settings?.auto_dnd_fullscreen ?? true}
          disabled={locked}
          testId="auto-dnd-fullscreen-toggle"
          onChange={(next) => void onUpdate?.({ auto_dnd_fullscreen: next })}
        />
        <Row label="Strona panelu Orba" description="Po której stronie obszaru roboczego jest duży Orb w głównym oknie.">
          <div role="radiogroup" aria-label="Strona panelu Orba" className="flex gap-1 rounded-lg border border-edge p-1">
            {ORB_SIDES.map(({ value, label }) => {
              const checked = (settings?.orb_panel_side ?? "right") === value;
              return (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={checked}
                  data-testid={`orb-side-${value}`}
                  disabled={locked}
                  onClick={() => void onUpdate?.({ orb_panel_side: value })}
                  className={`rounded-md px-2.5 py-1.5 disabled:opacity-45 ${checked ? "bg-accent/15 text-fg" : "text-muted hover:text-fg"}`}
                >
                  {label}
                </button>
              );
            })}
          </div>
        </Row>
        <Row
          label="Pozycja pływającego Orba"
          description="Przeciągnij Orba w dowolne miejsce — pozycja jest zapamiętywana."
        >
          <button
            type="button"
            data-testid="orb-reset-position-btn"
            disabled={!onResetOrbPosition}
            title={onResetOrbPosition ? undefined : "Dostępne w aplikacji desktopowej"}
            onClick={onResetOrbPosition}
            className={SECONDARY_BUTTON}
          >
            Przywróć domyślną
          </button>
        </Row>
        <Row
          label="Skrót paska Orba"
          description="Otwiera pasek poleceń z dowolnego programu."
        >
          <select
            aria-label="Skrót paska Orba"
            data-testid="command-bar-shortcut-select"
            value={settings?.command_bar_shortcut ?? "Alt+P"}
            disabled={locked}
            onChange={(e) =>
              void onUpdate?.({ command_bar_shortcut: e.target.value as CommandBarShortcut })
            }
            className={FIELD}
          >
            {SHORTCUTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </Row>
      </Card>

      <Card title="Schowek">
        <ToggleRow
          label="Szybkie akcje schowka"
          ariaLabel="Clipboard Quick Actions"
          description="Po skopiowaniu tekstu proponuje: popraw, skróć, przetłumacz, wyjaśnij. Do Gemini trafia dopiero po kliknięciu akcji."
          checked={Boolean(settings?.clipboard_quick_actions_enabled)}
          disabled={locked}
          testId="clipboard-quick-actions-toggle"
          onChange={(next) => void onUpdate?.({ clipboard_quick_actions_enabled: next })}
        />
        <ToggleRow
          label="Historia schowka"
          description="Pamięta ostatnie 20 skopiowanych tekstów, tylko w pamięci RAM do zamknięcia AETHER-a. Hasła, klucze, tokeny i teksty z okien wrażliwych (R4) pomija w całości. Wyłączenie czyści historię."
          checked={Boolean(settings?.clipboard_history_enabled)}
          disabled={locked}
          testId="clipboard-history-toggle"
          onChange={(next) => void onUpdate?.({ clipboard_history_enabled: next })}
        />
        <ToggleRow
          label="Prywatny dziennik zgód schowka"
          description="W dzienniku zgód R2 zostaje tylko nazwa akcji i liczba znaków, bez fragmentu tekstu. Zgoda dalej jest wymagana."
          checked={Boolean(settings?.clipboard_private_log)}
          disabled={locked}
          testId="clipboard-private-log-toggle"
          onChange={(next) => void onUpdate?.({ clipboard_private_log: next })}
        />
        {settings?.clipboard_history_enabled && onClearClipboardHistory && (
          <button
            type="button"
            data-testid="clipboard-history-clear-btn"
            disabled={busy}
            onClick={() => void onClearClipboardHistory()}
            className={SECONDARY_BUTTON}
          >
            Wyczyść historię
          </button>
        )}
      </Card>

      {transport?.exportBackup && <BackupCard transport={transport} onImported={onImported} />}

      <Card
        title="Kill-Switch"
        description="Natychmiast zatrzymuje zadania, mowę, mikrofon, kamerę i przeglądarkę. Działa z każdego programu."
      >
        <Row label={<kbd className="rounded bg-tint/8 px-2 py-1 font-mono">Ctrl+Alt+F9</kbd>}>
          <button
            type="button"
            data-testid="settings-kill-switch-btn"
            disabled={!onTriggerKillSwitch}
            onClick={onTriggerKillSwitch}
            className={DANGER_BUTTON}
          >
            Zatrzymaj wszystko teraz
          </button>
        </Row>
      </Card>

      {transport?.checkForUpdates && <AboutCard transport={transport} />}
    </div>
  );
}
