import { useState } from "react";
import { SECONDARY_BUTTON } from "../settings/ui";
import { CubePanel } from "./CubePanel";
import { FocusPanel } from "./FocusPanel";
import { GenericPanel } from "./GenericPanel";
import { MetronomePanel } from "./MetronomePanel";
import { NotesPanel } from "./NotesPanel";
import { PluginConfigForm } from "./PluginConfigForm";
import { PluginIcon } from "./pluginInfo";
import type { PluginPanelProps } from "./usePluginTool";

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
  return (
    <section
      aria-label={plugin.name}
      data-testid={`plugin-panel-${plugin.id}`}
      className="space-y-4 text-xs text-[#F2F2F5]"
    >
      <header className="flex items-center gap-2">
        <span className="text-[#C5B4FA]">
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
        {plugin.id === "metronome-studio" ? (
          <MetronomePanel {...props} />
        ) : plugin.id === "speed-scramble" ? (
          <CubePanel {...props} />
        ) : plugin.id === "notes-quickpad" ? (
          <NotesPanel {...props} initialQuery={query} />
        ) : plugin.id === "focus-tracker" ? (
          <FocusPanel {...props} />
        ) : (
          <GenericPanel {...props} initialTool={tool} />
        )}
      </div>
    </section>
  );
}
