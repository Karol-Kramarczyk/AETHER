import { lazy, Suspense, useState } from "react";
import { SECONDARY_BUTTON } from "../settings/ui";
import { PluginConfigForm } from "./PluginConfigForm";
import { PluginIcon } from "./pluginInfo";
import type { PluginPanelProps } from "./usePluginTool";

type PanelProps = PluginPanelProps & { initialTool?: string; initialQuery?: string };

// Loaded when a plugin is opened, so that they do not slow down the start of AETHER.
const GenericPanel = lazy(async () => ({ default: (await import("./GenericPanel")).GenericPanel }));
const PANELS: Record<string, React.LazyExoticComponent<React.ComponentType<PanelProps>>> = {
  "metronome-studio": lazy(async () => ({ default: (await import("./MetronomePanel")).MetronomePanel })),
  "speed-scramble": lazy(async () => ({ default: (await import("./CubePanel")).CubePanel })),
  "notes-quickpad": lazy(async () => ({ default: (await import("./NotesPanel")).NotesPanel })),
  "focus-tracker": lazy(async () => ({ default: (await import("./FocusPanel")).FocusPanel })),
  "net-pulse": lazy(async () => ({ default: (await import("./NetPulsePanel")).NetPulsePanel })),
  "sqlite-inspector": lazy(async () => ({ default: (await import("./SqlitePanel")).SqlitePanel })),
  "file-organizer": lazy(async () => ({ default: (await import("./FileOrganizerPanel")).FileOrganizerPanel })),
  "qr-barcode-lab": lazy(async () => ({ default: (await import("./QrPanel")).QrPanel })),
  "music-chord-lab": lazy(async () => ({ default: (await import("./ChordPanel")).ChordPanel })),
  "gcode-inspector": lazy(async () => ({ default: (await import("./GcodePanel")).GcodePanel })),
  "flashcard-deck": lazy(async () => ({ default: (await import("./FlashcardsPanel")).FlashcardsPanel })),
  "http-scratchpad": lazy(async () => ({ default: (await import("./HttpPanel")).HttpPanel })),
  "habit-streak": lazy(async () => ({ default: (await import("./HabitsPanel")).HabitsPanel })),
  "regex-log-tailer": lazy(async () => ({ default: (await import("./LogPanel")).LogPanel })),
  "cron-date-lab": lazy(async () => ({ default: (await import("./DatesPanel")).DatesPanel })),
  "duplicate-finder": lazy(async () => ({ default: (await import("./DuplicatesPanel")).DuplicatesPanel })),
  "git-scribe": lazy(async () => ({ default: (await import("./ScribePanel")).ScribePanel })),
  "study-pdf": lazy(async () => ({ default: (await import("./StudyPdfPanel")).StudyPdfPanel })),
  "markdown-studio": lazy(async () => ({ default: (await import("./MarkdownPanel")).MarkdownPanel })),
};

interface Props extends PluginPanelProps {
  /** Action named by the user, e.g. in "/plugin git-pulse pulse". */
  tool?: string;
  query?: string;
}

/** Interactive view of an enabled plugin, used both in the palette and in Settings. */
export function PluginPanel({ tool, query, onClose, ...props }: Props) {
  const { plugin, transport } = props;
  const [configOpen, setConfigOpen] = useState(false);
  // Remounts the panel so that it picks up new settings.
  const [version, setVersion] = useState(0);
  const Panel = PANELS[plugin.id] ?? GenericPanel;
  return (
    <section
      aria-label={plugin.name}
      data-testid={`plugin-panel-${plugin.id}`}
      className="space-y-4 text-xs text-fg"
    >
      <header className="flex items-center gap-2">
        <span className="text-accent-text">
          <PluginIcon name={plugin.icon} />
        </span>
        <h2 className="mr-auto text-sm font-semibold">{plugin.name}</h2>
        {plugin.has_config && transport.getPluginConfig && (
          <button
            type="button"
            aria-expanded={configOpen}
            onClick={() => setConfigOpen(!configOpen)}
            className={SECONDARY_BUTTON}
          >
            Ustawienia
          </button>
        )}
        {onClose && (
          <button type="button" onClick={onClose} className={SECONDARY_BUTTON}>
            Zamknij
          </button>
        )}
      </header>
      {configOpen && (
        <PluginConfigForm
          pluginId={plugin.id}
          transport={transport}
          onSaved={() => setVersion((prev) => prev + 1)}
        />
      )}
      <div key={version}>
        <Suspense fallback={<p role="status">Otwieram…</p>}>
          <Panel {...props} initialTool={tool} initialQuery={query} />
        </Suspense>
      </div>
    </section>
  );
}
