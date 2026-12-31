"""Light readings for the HUD and the telemetry bar. Nothing runs in the background: a reading is made when asked for."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from typing import Any

TOP_PROCESSES = 5
_CORES = os.cpu_count() or 1


class _Cached:
    """A costly reading that several quick questions share."""

    def __init__(self, read: Callable[[], Any], seconds: float, clock: Callable[[], float]) -> None:
        self._read, self._seconds, self._clock = read, seconds, clock
        self._at: float | None = None
        self._value: Any = None

    def get(self) -> Any:
        now = self._clock()
        if self._at is None or now - self._at >= self._seconds:
            try:
                self._value = self._read()
            except Exception:
                self._value = None
            self._at = self._clock()
        return self._value


class Telemetry:
    """Processor load since the previous question, so there is no waiting and no thread."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._times: tuple[float, float] | None = None
        self._cpu: float | None = None
        self._gpu = _Cached(_gpu_temperature, 4.0, clock)
        self._disk = _Cached(_free_space, 30.0, clock)
        self._known: dict[int, Any] = {}
        self._top = _Cached(self._processes, 3.0, clock)

    @staticmethod
    def _cpu_times() -> tuple[float, float]:
        import psutil

        times = psutil.cpu_times()
        return sum(times), times.idle

    def load(self, *, settle: bool = False) -> dict[str, Any]:
        """``settle`` waits a moment when there is nothing to compare with yet."""
        import psutil

        with self._lock:
            if self._times is None:
                self._times = self._cpu_times()
                if settle:
                    time.sleep(0.3)
            total, idle = self._cpu_times()
            passed = total - self._times[0]
            # Shorter spans give random numbers.
            if passed >= 0.2 * _CORES:
                self._cpu = round(min(100.0, max(0.0, 100 * (1 - (idle - self._times[1]) / passed))), 1)
                self._times = (total, idle)
            memory = psutil.virtual_memory()
            return {
                "cpu_percent": self._cpu if self._cpu is not None or not settle else 0.0,
                "ram_percent": round(memory.percent, 1),
                "ram_used_gb": round((memory.total - memory.available) / 1024**3, 1),
                "ram_total_gb": round(memory.total / 1024**3, 1),
                "gpu_temperature_c": self._gpu.get(), "disk_free_gb": self._disk.get(),
            }  # fmt: skip

    def _processes(self) -> list[dict[str, Any]]:
        import psutil

        alive: dict[int, Any] = {}
        rows = []
        for process in psutil.process_iter(["name"]):
            if not process.pid:
                continue
            known = self._known.get(process.pid)
            process = known if known is not None and known == process else process
            alive[process.pid] = process
            try:
                with process.oneshot():
                    rows.append(
                        {"name": process.info["name"] or "?", "pid": process.pid,
                         "cpu_percent": round(process.cpu_percent() / _CORES, 1),
                         "ram_mb": round(process.memory_info().rss / 1024**2)}
                    )  # fmt: skip
            except psutil.Error:
                continue
        self._known = alive
        return sorted(rows, key=lambda row: (-row["cpu_percent"], -row["ram_mb"]))[:TOP_PROCESSES]

    def top(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._top.get() or []


def _gpu_temperature() -> int | None:
    from aether.tools.deep_windows import _query_nvidia_smi

    return next((row["temperature_c"] for row in _query_nvidia_smi() or []), None)


def _free_space() -> float:
    import psutil

    return round(psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").free / 1024**3, 1)


class Hud:
    def __init__(
        self,
        telemetry: Telemetry,
        *,
        ports: Callable[[], list[dict[str, Any]]],
        microphone: Callable[[], dict[str, Any]],
        timers: Callable[[], list[dict[str, Any]]],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._telemetry = telemetry
        self._ports = _Cached(ports, 6.0, clock)
        self._microphone = microphone
        self._timers = timers

    def read(self) -> dict[str, Any]:
        return {
            "at": time.time(), "load": self._telemetry.load(), "processes": self._telemetry.top(),
            "ports": self._ports.get(), "microphone": self._microphone(), "timers": self._timers(),
        }  # fmt: skip
