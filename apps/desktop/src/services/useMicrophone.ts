import { useCallback, useEffect, useRef, useState } from "react";
import type { MicrophoneState } from "../types/system";
import type { AetherTransport } from "./apiClient";
import { errorText } from "./errors";
import { DEFAULT_MIC_KEYS, pressed } from "./shortcuts";
import { onNativeEvent } from "./tauriBridge";

const POLL_MS = 3000;
const NOTICE_MS = 2000;

/**
 * The microphone switch shared by Windows and AETHER. The backend follows Windows, this follows the backend, and every
 * change (the button, the shortcut, a headset key, the Windows mixer) is shown for two seconds.
 */
export function useMicrophone(
  transport: AetherTransport,
  online: boolean,
  keys: string = DEFAULT_MIC_KEYS,
  onError: (message: string) => void = () => undefined
) {
  const [microphone, setMicrophone] = useState<MicrophoneState | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const known = useRef<boolean | null>(null);
  const busy = useRef(false);
  const errorRef = useRef(onError);
  errorRef.current = onError;

  const accept = useCallback((next: MicrophoneState) => {
    if (known.current !== null && known.current !== next.muted) {
      setNotice(next.message);
    }
    known.current = next.muted;
    setMicrophone((prev) => (prev && prev.muted === next.muted && prev.note === next.note ? prev : next));
  }, []);

  useEffect(() => {
    if (!notice) {
      return;
    }
    const timer = window.setTimeout(() => setNotice(null), NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    const read = transport.getMicrophone;
    if (!online || !read) {
      return;
    }
    let cancelled = false;
    const load = async () => {
      if (document.hidden || busy.current) {
        return;
      }
      const next = await read().catch(() => null);
      if (next && !cancelled && !busy.current) {
        accept(next);
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    document.addEventListener("visibilitychange", load);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [accept, online, transport]);

  /** Without a value it switches to the other state. */
  const setMuted = useCallback(
    async (muted?: boolean) => {
      if (busy.current || !transport.toggleMicrophone || !transport.muteMicrophone) {
        return;
      }
      busy.current = true;
      try {
        const next = await (muted === undefined ? transport.toggleMicrophone() : transport.muteMicrophone(muted));
        accept(next);
        setNotice(next.message);
      } catch (err) {
        errorRef.current(errorText(err, "Nie udało się przełączyć mikrofonu."));
      } finally {
        busy.current = false;
      }
    },
    [accept, transport]
  );

  useEffect(
    () =>
      onNativeEvent<MicrophoneState | { error: string }>("aether://microphone", (payload) => {
        if ("error" in payload) {
          errorRef.current("Nie udało się przełączyć mikrofonu.");
        } else {
          accept(payload);
          setNotice(payload.message);
        }
      }),
    [accept]
  );

  useEffect(() => {
    if (!online) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (pressed(event, keys) && !event.repeat) {
        event.preventDefault();
        void setMuted();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [keys, online, setMuted]);

  return { microphone, notice, setMuted };
}
