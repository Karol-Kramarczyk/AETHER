import type { ReactNode } from "react";

export interface OrbHudStageProps {
  /** Shown while there is nothing else on screen. */
  greeting?: ReactNode;
  taskTile?: ReactNode | null;
  chatTile?: ReactNode | null;
  pluginFactoryTile?: ReactNode | null;
}

/** One calm column with the task or the conversation; the Orb lives beside it in its own dock. */
export function OrbHudStage({
  greeting = null,
  taskTile = null,
  chatTile = null,
  pluginFactoryTile = null,
}: OrbHudStageProps) {
  const content = taskTile ? "task" : chatTile ? "chat" : "idle";
  return (
    <div data-testid="orb-hud-stage" data-content={content} className="flex w-full flex-col items-center gap-6">
      {content === "idle" && greeting}
      {taskTile && (
        <div data-testid="orb-hud-task-slot" className="w-full">
          {taskTile}
        </div>
      )}
      {chatTile && (
        <div data-testid="orb-hud-chat-slot" className="w-full">
          {chatTile}
        </div>
      )}
      {pluginFactoryTile && (
        <div data-testid="orb-hud-plugin-factory-slot" className="w-full">
          {pluginFactoryTile}
        </div>
      )}
    </div>
  );
}
