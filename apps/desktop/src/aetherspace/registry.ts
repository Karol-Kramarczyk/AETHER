import type { ComponentType } from "react";
import type { AetherTransport } from "../services/apiClient";
import type { TaskRecord } from "../types/system";
import type { ArStore } from "./store";

export interface ArSize {
  width: number;
  height: number;
}

/** Live app data and actions available to every AR window. Approvals are deliberately absent. */
export interface ArContext {
  transport: AetherTransport;
  backendOnline: boolean;
  statusLabel: string;
  /** A command, reply or task is in progress, so a new command cannot be sent. */
  busy: boolean;
  awaitingApproval: boolean;
  currentTask: TaskRecord | null;
  lastReply: string | null;
  errorMessage: string | null;
  model: string | null;
  geminiReady: boolean;
  listening: boolean;
  voiceDisabled: boolean;
  microphoneOn: boolean;
  cameraOn: boolean;
  document: {
    filename: string;
    preview: string | null;
    busy: boolean;
    answer: string | null;
    error: string | null;
  } | null;
  onSubmitCommand: (command: string) => void;
  onToggleListening: () => void;
  /** Close the microphone completely, including the wake word, until the user turns it on again. */
  onMuteMicrophone: () => void;
  /** Follow a task started from a window; its consent waits on the TaskTile. */
  onTaskStarted: (task: TaskRecord) => void;
  onSummarizeDocument: () => void;
  onCloseDocument: () => void;
}

export interface ArWindowProps {
  store: ArStore;
  context: ArContext;
}

export interface ArWindowDefinition {
  id: string;
  title: string;
  /** Short name shown on the dock. */
  label: string;
  icon: ComponentType;
  defaultSize: ArSize;
  minSize: ArSize;
  /** Keep the camera picture clearly visible behind the content. */
  seeThrough?: boolean;
  component: ComponentType<ArWindowProps>;
}

/**
 * Catalogue of windows that can be opened in AetherSpace. To add a widget, write a component taking
 * `ArWindowProps` and register it in `windows/index.ts`; the dock and window handling pick it up.
 */
export class AetherSpaceWindowRegistry {
  private readonly definitions = new Map<string, ArWindowDefinition>();

  register(definition: ArWindowDefinition): this {
    if (this.definitions.has(definition.id)) {
      throw new Error(`Okno AR „${definition.id}” jest już zarejestrowane.`);
    }
    this.definitions.set(definition.id, definition);
    return this;
  }

  get(id: string): ArWindowDefinition | undefined {
    return this.definitions.get(id);
  }

  list(): ArWindowDefinition[] {
    return [...this.definitions.values()];
  }
}
