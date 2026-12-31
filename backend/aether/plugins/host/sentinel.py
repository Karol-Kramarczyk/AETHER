"""Live system load and the optional background monitor behind the discreet Orb warnings."""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from aether.tools.deep_windows import _query_nvidia_smi
from aether.tools.models import ToolExecutionError

logger = logging.getLogger("aether.sentinel")

SAMPLE_SECONDS = 5.0
SLOW_SAMPLE_SECONDS = 60.0
COOLDOWN_SECONDS = 30 * 60
_GB = 1024**3
# Recovery and vendor partitions are always nearly full; they are not disks the user can clean up.
_MIN_DISK_BYTES = 4 * _GB


@dataclass(frozen=True, slots=True)
class Sample:
    cpu: float
    ram: float
    disks_free_gb: dict[str, float]
    gpu_temperature: int | None = None


def _disks(psutil: Any) -> list[dict[str, Any]]:
    disks = []
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        if usage.total < _MIN_DISK_BYTES:
            continue
        disks.append(
            {"disk": part.device.rstrip("\\"), "free_gb": round(usage.free / _GB, 1), "total_gb": round(usage.total / _GB, 1),
             "used_percent": usage.percent}
        )  # fmt: skip
    return disks


def snapshot(top: int = 5) -> dict[str, Any]:
    """CPU, memory, disks, network, uptime and the heaviest processes, measured over half a second."""
    try:
        import psutil
    except ImportError as exc:
        raise ToolExecutionError("Brak biblioteki psutil.") from exc
    processes = [process for process in psutil.process_iter(["pid", "name"]) if process.pid]
    for process in processes:
        try:
            process.cpu_percent()
        except psutil.Error:
            pass
    before = psutil.net_io_counters()
    started = time.monotonic()
    cpu = psutil.cpu_percent(interval=0.5)
    seconds = time.monotonic() - started
    after = psutil.net_io_counters()
    cores = os.cpu_count() or 1
    rows = []
    for process in processes:
        try:
            with process.oneshot():
                rows.append(
                    {"name": process.info["name"] or "?", "pid": process.pid,
                     "cpu_percent": round(process.cpu_percent() / cores, 1),
                     "ram_mb": round(process.memory_info().rss / 1024**2)}
                )  # fmt: skip
        except psutil.Error:
            continue
    memory = psutil.virtual_memory()
    disks = _disks(psutil)
    uptime = int(time.time() - psutil.boot_time())
    gpu = next(iter(_query_nvidia_smi() or []), None)
    free = ", ".join(f"{disk['disk']} {disk['free_gb']} GB wolne" for disk in disks)
    return {
        "cpu_percent": cpu,
        "ram": {"used_percent": memory.percent, "used_gb": round((memory.total - memory.available) / _GB, 1),
                "total_gb": round(memory.total / _GB, 1)},
        "disks": disks,
        "network": {"download_kb_s": round((after.bytes_recv - before.bytes_recv) / 1024 / seconds, 1),
                    "upload_kb_s": round((after.bytes_sent - before.bytes_sent) / 1024 / seconds, 1)},
        "gpu": gpu,
        "uptime": f"{uptime // 86400} d {uptime % 86400 // 3600} h {uptime % 3600 // 60} min",
        "top_ram": sorted(rows, key=lambda row: -row["ram_mb"])[:top],
        "top_cpu": sorted(rows, key=lambda row: -row["cpu_percent"])[:top],
        "summary": f"Procesor {cpu:.0f}%, pamięć {memory.percent:.0f}%, {free or 'brak danych o dyskach'}.",
    }  # fmt: skip


class SentinelMonitor:
    """Turns samples into rare warnings: a limit must be exceeded for a while and then stays quiet for 30 minutes."""

    def __init__(
        self,
        config: Callable[[], BaseModel | None],
        *,
        muted: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._muted = muted
        # Watchers from Settings warn about the same things, so only one of the two speaks.
        self.superseded: Callable[[], bool] = lambda: False
        self.on_alert: Callable[[str], object] = lambda _text: None
        self._clock = clock
        self._over_since: dict[str, float] = {}
        self._last_alert: dict[str, float] = {}
        self._alerts: deque[dict[str, Any]] = deque(maxlen=5)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def alerts(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._alerts)

    def dismiss(self, alert_id: str) -> bool:
        with self._lock:
            kept = [alert for alert in self._alerts if alert["id"] != alert_id]
            removed = len(kept) != len(self._alerts)
            self._alerts = deque(kept, maxlen=5)
        return removed

    def clear(self) -> None:
        with self._lock:
            self._alerts.clear()
        self._over_since.clear()

    def observe(self, sample: Sample, config: Any) -> list[dict[str, Any]]:
        checks: list[tuple[str, bool, float, str]] = [
            ("ram", sample.ram > config.ram_percent, config.ram_seconds,
             f"Pamięć RAM jest zajęta w {sample.ram:.0f}%. Zamknij program, którego nie używasz."),
            ("cpu", sample.cpu > config.cpu_percent, config.cpu_seconds,
             f"Procesor od dłuższego czasu pracuje na {sample.cpu:.0f}%."),
            ("gpu", (sample.gpu_temperature or 0) > config.gpu_temperature_c, config.cpu_seconds,
             f"Karta graficzna ma {sample.gpu_temperature}°C."),
        ]  # fmt: skip
        checks += [
            (f"disk:{disk}", free < config.disk_free_gb, 0, f"Na dysku {disk} zostało tylko {free:.1f} GB.")
            for disk, free in sample.disks_free_gb.items()
        ]
        now, created = self._clock(), []
        for kind, over, hold, text in checks:
            if not over:
                self._over_since.pop(kind, None)
                continue
            since = self._over_since.setdefault(kind, now)
            quiet = now - self._last_alert.get(kind, float("-inf")) < COOLDOWN_SECONDS
            if now - since < hold or quiet or self._muted():
                continue
            self._last_alert[kind] = now
            created.append({"id": uuid.uuid4().hex, "kind": kind.split(":")[0], "text": text, "at": time.time()})
        with self._lock:
            self._alerts.extend(created)
        for alert in created:
            self.on_alert(alert["text"])
        return created

    # -- background thread -------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="aether-sentinel", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.clear()

    def _loop(self) -> None:
        import psutil

        slow_at, disks, gpu = float("-inf"), {}, None
        psutil.cpu_percent()
        while not self._stop.wait(SAMPLE_SECONDS):
            try:
                config = self._config()
                if config is None or self.superseded():
                    self.clear()
                    continue
                if self._clock() - slow_at >= SLOW_SAMPLE_SECONDS:
                    slow_at = self._clock()
                    disks = {disk["disk"]: disk["free_gb"] for disk in _disks(psutil)}
                    gpu = next((row["temperature_c"] for row in _query_nvidia_smi() or []), None)
                self.observe(Sample(psutil.cpu_percent(), psutil.virtual_memory().percent, disks, gpu), config)
            except Exception:
                logger.exception("System check failed")
