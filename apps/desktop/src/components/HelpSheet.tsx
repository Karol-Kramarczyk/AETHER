import type { ReactNode } from "react";
import { COMMANDS } from "../services/slashCommands";
import { ESC, useEscapeLayer } from "../services/useEscapeLayer";
import { CloseIcon } from "./icons";

const SHORTCUTS: Array<[string, string]> = [
  ["Ctrl+K", "Szukaj wszędzie"],
  ["Ctrl+Shift+Space", "Mów do AETHER"],
  ["Ctrl+Shift+M", "Wycisz mikrofon w Windows i AETHER-ze (do zmiany w Ustawieniach)"],
  ["Ctrl+Alt+O", "Pasek odczepionego Orba (do zmiany w Ustawieniach)"],
  ["↑ / ↓", "Poprzednie polecenia"],
  ["Esc", "Przerwij mowę, potem zamknij panel"],
  ["Ctrl+Alt+F9", "Kill-Switch: zatrzymaj wszystko"],
];
const GESTURES: Array<[string, string]> = [
  ["Klik", "Pasek poleceń pod Orbem"],
  ["Dwuklik", "Pełny czat"],
  ["Shift + klik", "Szturchnij Orba"],
  ["Prawy przycisk", "Menu odczepionego Orba"],
  ["Przeciągnięcie", "Przesuń odczepionego Orba"],
];

function Group({ title, rows }: { title: string; rows: Array<[string, ReactNode]> }) {
  return (
    <section aria-label={title} className="space-y-1.5">
      <h3 className="text-[11px] font-medium text-muted">{title}</h3>
      <dl className="space-y-1">
        {rows.map(([keys, text]) => (
          <div key={keys} className="flex items-baseline gap-3">
            <dt className="w-32 shrink-0 font-mono text-[11px] text-accent-text">{keys}</dt>
            <dd className="min-w-0">{text}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

const commandRows = COMMANDS.map(({ name, hint }): [string, ReactNode] => [`/${name}`, hint]);

/** Cheat sheet opened with /help. Without `onClose` it is only the content, for the panel of the detached Orb. */
export default function HelpSheet({ onClose }: { onClose?: () => void }) {
  useEscapeLayer(Boolean(onClose), ESC.palette, () => onClose?.());
  if (!onClose) {
    return (
      <div data-testid="help-sheet" className="space-y-4">
        <Group title="Gesty Orba" rows={GESTURES} />
        <Group title="Skróty" rows={SHORTCUTS} />
        <Group title="Komendy" rows={commandRows} />
      </div>
    );
  }
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-canvas/70 p-4"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Ściąga"
        data-testid="help-sheet"
        className="aether-float aether-tile-enter max-h-full w-full max-w-3xl overflow-y-auto rounded-2xl p-6 text-xs text-fg"
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-semibold">Ściąga</h2>
          <button type="button" autoFocus aria-label="Zamknij ściągę" onClick={onClose} className="rounded-full p-1.5 text-muted hover:bg-tint/8 hover:text-fg">
            <CloseIcon />
          </button>
        </div>
        <div className="grid gap-6 md:grid-cols-2">
          <div className="space-y-6">
            <Group title="Gesty Orba" rows={GESTURES} />
            <Group title="Skróty" rows={SHORTCUTS} />
          </div>
          <Group title="Komendy" rows={commandRows} />
        </div>
      </div>
    </div>
  );
}
