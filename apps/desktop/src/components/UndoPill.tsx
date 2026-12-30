import { useEffect, useState } from "react";
import { errorText } from "../services/errors";
import { closeUndo, useUndoOffer, type UndoOffer } from "../services/undo";

export const UNDO_MS = 5000;

function Pill({ offer }: { offer: UndoOffer }) {
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const timer = window.setTimeout(() => closeUndo(offer.seq), UNDO_MS);
    return () => window.clearTimeout(timer);
  }, [offer, error]);

  const undo = async () => {
    try {
      await offer.run();
      closeUndo(offer.seq);
    } catch (err) {
      setError(errorText(err, "Nie udało się tego cofnąć."));
    }
  };
  return (
    <div
      role={error ? "alert" : "status"}
      data-testid="undo-pill"
      className="aether-float aether-tile-enter fixed bottom-24 left-1/2 z-[70] flex max-w-[min(420px,calc(100vw-32px))] -translate-x-1/2 items-center gap-3 rounded-xl px-3.5 py-2 text-xs text-fg"
    >
      <span className={`min-w-0 truncate ${error ? "text-danger-text" : ""}`}>{error ?? offer.text}</span>
      {!error && (
        <button type="button" onClick={() => void undo()} className="shrink-0 rounded-full bg-tint/12 px-2.5 py-1 font-medium hover:bg-tint/20">
          Cofnij
        </button>
      )}
    </div>
  );
}

/** A change that was made at once, without asking, can be taken back for a few seconds. */
export function UndoPill() {
  const offer = useUndoOffer();
  return offer && <Pill key={offer.seq} offer={offer} />;
}
