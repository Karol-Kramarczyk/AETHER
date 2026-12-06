"""Hardware-aware model selection and single-model routing."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from typing import Literal, Sequence

from aether.ai.providers.base import GenerationOptions, ModelInfo, ModelNotFoundError

DEFAULT_LOCAL_MODEL = "qwen2.5:3b"
SAFE_VRAM_MODEL_BYTES = 3_400_000_000  # Leaves headroom for KV cache + Windows UI on 4 GB VRAM.

RECOMMENDED_MODELS: tuple[dict[str, str], ...] = (
    {
        "name": "qwen2.5:3b",
        "license": "Qwen Research License (niekomercyjna)",
        "approx_size": "~1.9 GB (Q4_K_M)",
        "notes": "Kandydat domyślny dla 4 GB VRAM; licencja dopuszcza tylko użycie niekomercyjne.",
    },
    {
        "name": "qwen2.5:1.5b",
        "license": "Apache-2.0",
        "approx_size": "~1.0 GB (Q4_K_M)",
        "notes": "Najlżejszy wariant dla szybkich odpowiedzi i minimalnego zużycia VRAM/RAM.",
    },
    {
        "name": "llama3.2:3b",
        "license": "Llama 3.2 Community License",
        "approx_size": "~2.0 GB (Q4_K_M)",
        "notes": "Alternatywny model 3B do porównania w benchmarku.",
    },
)

TaskKind = Literal["chat", "intent", "planning"]


@dataclass(frozen=True, slots=True)
class VramSnapshot:
    """Point-in-time GPU VRAM availability."""

    detected: bool
    total_mb: int | None = None
    free_mb: int | None = None


@dataclass(frozen=True, slots=True)
class RoutingDecision:
    """Selected model and generation parameters for a request."""

    model: str
    options: GenerationOptions
    fits_vram: bool
    warning: str | None = None


def probe_gpu_vram() -> VramSnapshot:
    """Read GPU total and free VRAM via nvidia-smi if available."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return VramSnapshot(detected=False)
    try:
        completed = subprocess.run(
            [smi, "--query-gpu=memory.total,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if completed.returncode != 0 or not completed.stdout.strip():
            return VramSnapshot(detected=False)
        first_line = completed.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first_line.split(",")]
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            return VramSnapshot(
                detected=True,
                total_mb=int(parts[0]),
                free_mb=int(parts[1]),
            )
    except (OSError, subprocess.SubprocessError):
        pass
    return VramSnapshot(detected=False)


class ModelRouter:
    """Selects a single active local model suited to hardware constraints."""

    def __init__(self, vram_probe=probe_gpu_vram) -> None:
        self._vram_probe = vram_probe

    def select_model(
        self,
        *,
        task_kind: TaskKind,
        configured_model: str,
        available_models: Sequence[ModelInfo],
    ) -> RoutingDecision:
        """Validate model availability and return hardware-aware generation options."""
        if not available_models:
            raise ModelNotFoundError(
                "Brak pobranych modeli lokalnych w Ollama. "
                f"Pobierz lekki model, np. `ollama pull {DEFAULT_LOCAL_MODEL}`."
            )

        matched = next((m for m in available_models if m.name == configured_model), None)
        if matched is None and ":" not in configured_model:
            matched = next(
                (m for m in available_models if m.name == f"{configured_model}:latest"),
                None,
            )

        if matched is None:
            installed_names = ", ".join(m.name for m in available_models)
            raise ModelNotFoundError(
                f"Wybrany model '{configured_model}' nie jest zainstalowany. "
                f"Dostępne modele: {installed_names}."
            )

        vram = self._vram_probe()
        warning: str | None = None
        fits_vram = True

        if matched.size_bytes is not None:
            if vram.detected and vram.total_mb is not None:
                budget_bytes = int(vram.total_mb * 1024 * 1024 * 0.82)
                if matched.size_bytes > budget_bytes:
                    fits_vram = False
                    size_gb = matched.size_bytes / (1024**3)
                    vram_gb = vram.total_mb / 1024
                    warning = (
                        f"Model '{matched.name}' ({size_gb:.1f} GB) przekracza bezpieczny budżet "
                        f"VRAM ({vram_gb:.1f} GB) — część warstw może trafić do RAM CPU."
                    )
            elif matched.size_bytes > SAFE_VRAM_MODEL_BYTES:
                fits_vram = False
                warning = (
                    f"Model '{matched.name}' może przekraczać budżet 4 GB VRAM "
                    "i działać wolniej na CPU."
                )

        # Keep context compact for 3B models on 4 GB VRAM; adjust temperature by task kind.
        if task_kind == "planning":
            options = GenerationOptions(temperature=0.15, num_ctx=4096, keep_alive="5m")
        elif task_kind == "intent":
            options = GenerationOptions(temperature=0.1, num_ctx=2048, keep_alive="5m")
        else:
            options = GenerationOptions(temperature=0.35, num_ctx=4096, keep_alive="5m")

        return RoutingDecision(
            model=matched.name,
            options=options,
            fits_vram=fits_vram,
            warning=warning,
        )
