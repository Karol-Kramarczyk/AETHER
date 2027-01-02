"""One camera, one owner: hands the webcam over between AetherSpace, Hand Steering and the CFOP trainer.

Windows lets a single process stream open a webcam at a time, so all of them capture through this
pipeline. Each run lives on its own worker thread, which is the only thread touching the device: it
waits for the previous run to release the camera, opens it, and always releases it on the way out.
The camera is never started by itself; nothing about a running camera is persisted.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from aether.camera.adapter import CameraAdapter, CameraFrame, CaptureConfig, OpenCVCameraAdapter
from aether.camera.models import CameraDeviceInfo, CameraMode
from aether.database.sqlite_store import SQLiteStore

_logger = logging.getLogger("aether.camera")

SETTING_CAMERA_INDEX = "camera.index"
_LEGACY_CAMERA_INDEX = "holodesk.camera_index"  # preference saved before the HoloDesk split

MODE_LABELS: dict[CameraMode, str] = {
    "aether_space": "AetherSpace",
    "hand_steering": "Hand Steering",
    "cfop_trainer": "Trener CFOP",
}
_OPEN_TIMEOUT_SECONDS = 20.0
_STOP_TIMEOUT_SECONDS = 3.0
_NO_FRAMES_SECONDS = 3.0


@dataclass(frozen=True, slots=True)
class CameraStart:
    ok: bool
    error: str | None = None
    switched_from: CameraMode | None = None


@dataclass(eq=False)
class _Run:
    mode: CameraMode
    config: CaptureConfig
    on_frame: Callable[[CameraFrame], None]
    on_end: Callable[[], None]
    abandoned_after: float | None
    stop: threading.Event = field(default_factory=threading.Event)
    ready: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    opened: bool = False
    error: str | None = None
    last_used: float = field(default_factory=time.monotonic)


class CameraPipeline:
    """Owns the webcam and runs at most one camera mode at a time."""

    def __init__(
        self,
        store: SQLiteStore,
        *,
        adapter: CameraAdapter | None = None,
        session_id_provider: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._adapter: CameraAdapter = adapter or OpenCVCameraAdapter()
        self._session_id_provider = session_id_provider or (lambda: "uninitialized")
        self._lock = threading.Lock()
        self._run: _Run | None = None
        self._errors: dict[CameraMode, str | None] = {}

    # --- state -----------------------------------------------------------------------------------

    @property
    def mode(self) -> CameraMode | None:
        """Mode that currently holds (or is just opening) the camera."""
        with self._lock:
            return self._run.mode if self._run is not None else None

    def is_running(self, mode: CameraMode) -> bool:
        with self._lock:
            return self._run is not None and self._run.mode == mode and self._run.opened

    def error(self, mode: CameraMode) -> str | None:
        with self._lock:
            return self._errors.get(mode)

    def availability_reason(self) -> str | None:
        return self._adapter.availability_reason()

    def list_cameras(self) -> list[CameraDeviceInfo]:
        return self._adapter.list_cameras()

    def get_camera_index(self) -> int:
        raw = self._store.get_setting(SETTING_CAMERA_INDEX, None) or self._store.get_setting(
            _LEGACY_CAMERA_INDEX, None
        )
        try:
            return max(0, min(16, int(raw or 0)))
        except ValueError:
            return 0

    def set_camera_index(self, index: int) -> None:
        self._store.set_setting(SETTING_CAMERA_INDEX, str(max(0, min(16, int(index)))))

    # --- control ---------------------------------------------------------------------------------

    def start(
        self,
        mode: CameraMode,
        config: CaptureConfig,
        on_frame: Callable[[CameraFrame], None],
        *,
        on_end: Callable[[], None] = lambda: None,
        abandoned_after: float | None = None,
    ) -> CameraStart:
        """Open the camera for ``mode``, taking it over cleanly from whichever mode had it.

        With ``abandoned_after`` the camera switches itself off when nobody calls :meth:`touch`.
        """
        run = _Run(mode, config, on_frame, on_end, abandoned_after)
        with self._lock:
            previous = self._run
            if previous is not None:
                previous.stop.set()
            self._run = run
            self._errors[mode] = None
            run.thread = threading.Thread(
                target=self._capture, args=(run, previous), name=f"aether-camera-{mode}", daemon=True
            )
            run.thread.start()
        switched_from = previous.mode if previous is not None and previous.mode != mode else None
        if not run.ready.wait(_OPEN_TIMEOUT_SECONDS):
            self._stop_run(run)
            error = "Kamera nie odpowiada. Odłącz ją i podłącz ponownie."
            with self._lock:
                self._errors[mode] = error
            return CameraStart(False, error, switched_from)
        if not run.opened:
            return CameraStart(False, run.error or "Uruchamianie kamery przerwano.", switched_from)
        return CameraStart(True, None, switched_from)

    def stop(self, mode: CameraMode | None = None) -> bool:
        """Release the camera (only if ``mode`` holds it, when given). Returns once it is released."""
        with self._lock:
            run = self._run
            if run is None or (mode is not None and run.mode != mode):
                return True
        return self._stop_run(run)

    def request_stop(self) -> None:
        """Ask the current run to release the camera, without waiting for it."""
        with self._lock:
            if self._run is not None:
                self._run.stop.set()

    def touch(self, mode: CameraMode) -> None:
        """Tell the pipeline that someone is still watching."""
        with self._lock:
            if self._run is not None and self._run.mode == mode:
                self._run.last_used = time.monotonic()

    def _stop_run(self, run: _Run) -> bool:
        run.stop.set()
        thread = run.thread
        if thread is None or thread is threading.current_thread():
            return True
        thread.join(_STOP_TIMEOUT_SECONDS)
        return not thread.is_alive()

    # --- worker ----------------------------------------------------------------------------------

    def _capture(self, run: _Run, previous: _Run | None) -> None:
        touched_device = False
        try:
            if previous is not None and previous.thread is not None:
                previous.thread.join(_OPEN_TIMEOUT_SECONDS)
                if previous.thread.is_alive():
                    run.error = "Kamera nie została jeszcze zwolniona. Spróbuj ponownie za chwilę."
                    return
            if run.stop.is_set():
                return
            touched_device = True
            if not self._adapter.open(run.config):
                run.error = self._adapter.open_error() or "Kamera jest niedostępna."
                return
            if run.stop.is_set():
                return
            run.last_used = time.monotonic()
            with self._lock:
                run.opened = True
            run.ready.set()
            self._record("camera_started", f"Kamera włączona: {MODE_LABELS[run.mode]}.")
            self._read_frames(run)
        except Exception as exc:
            _logger.exception("Camera worker failed")
            run.error = f"Praca kamery została przerwana ({type(exc).__name__})."
        finally:
            if touched_device:
                self._adapter.close()
            with self._lock:
                was_open, run.opened = run.opened, False
                self._errors[run.mode] = run.error
                if self._run is run:
                    self._run = None
            run.on_end()
            run.ready.set()
            if was_open:
                self._record("camera_stopped", f"Kamera wyłączona: {MODE_LABELS[run.mode]}.")

    def _read_frames(self, run: _Run) -> None:
        last_frame = time.monotonic()
        while not run.stop.is_set():
            now = time.monotonic()
            if run.abandoned_after is not None and now - run.last_used > run.abandoned_after:
                run.error = "Kamerę wyłączono, bo podgląd nie był wyświetlany."
                return
            frame = self._adapter.read()
            if frame is not None:
                last_frame = time.monotonic()
                if not run.stop.is_set():
                    run.on_frame(frame)
            elif now - last_frame > _NO_FRAMES_SECONDS:
                run.error = "Kamera przestała przesyłać obraz (odłączona lub zajęta przez inny program)."
                return
            else:
                run.stop.wait(0.02)

    def _record(self, event_type: str, message: str) -> None:
        sid = self._session_id_provider()
        try:
            self._store.record_event(
                event_type=event_type,
                source="aether.camera",
                message=message,
                session_id=sid if sid and sid != "uninitialized" else None,
            )
        except Exception:
            _logger.exception("Could not record a camera event")
