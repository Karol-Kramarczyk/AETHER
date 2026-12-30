import type { ReactNode } from "react";

export interface QuickAction {
  label: string;
  icon: ReactNode;
  run: () => void;
  hidden?: boolean;
  disabled?: boolean;
}

/** Round icon buttons; their names are in the tooltips. */
export function ActionRow({ actions }: { actions: QuickAction[] }) {
  return (
    <div role="toolbar" aria-label="Szybkie akcje Orba" className="flex justify-center gap-1.5 border-t border-edge pt-1.5">
      {actions
        .filter((action) => !action.hidden)
        .map((action) => (
          <button
            key={action.label}
            type="button"
            aria-label={action.label}
            data-tip={action.label}
            disabled={action.disabled}
            onClick={action.run}
            className="aether-tip aether-tip-up flex h-[34px] w-[34px] items-center justify-center rounded-full text-fg/80 hover:bg-tint/12 hover:text-fg disabled:opacity-35"
          >
            {action.icon}
          </button>
        ))}
    </div>
  );
}
