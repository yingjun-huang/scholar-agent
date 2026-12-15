"""GPU VRAM guard: real CUDA kernel liveness probe, OOM stepped batch fallback, and model unloading."""

from __future__ import annotations

import gc
import threading
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")


def probe_cuda_liveness() -> dict[str, Any]:
    """Verify CUDA works on an actual 8x8 tensor matmul (catches zombie driver/VRAM errors)."""
    try:
        import torch

        if not torch.cuda.is_available():
            return {"cuda_available": False, "device": "cpu", "vram_total_mb": 0, "vram_free_mb": 0}
        a = torch.ones((8, 8), device="cuda", dtype=torch.float32)
        b = a @ a
        _ = float(b[0, 0].item())
        free_b, total_b = torch.cuda.mem_get_info()
        name = torch.cuda.get_device_name(0)
        return {
            "cuda_available": True,
            "device": "cuda",
            "gpu_name": name,
            "vram_total_mb": round(total_b / (1024 * 1024), 1),
            "vram_free_mb": round(free_b / (1024 * 1024), 1),
        }
    except Exception as exc:
        return {"cuda_available": False, "device": "cpu", "error": f"{type(exc).__name__}: {exc}"}


def release_cuda_cache() -> None:
    """Safely reclaim Python & PyTorch CUDA allocator memory."""
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def adaptive_batch_size(base_batch: int = 16, floor: int = 4) -> int:
    info = probe_cuda_liveness()
    if not info.get("cuda_available"):
        return floor
    free_mb = float(info.get("vram_free_mb") or 0.0)
    if free_mb < 2200:
        return floor
    if free_mb < 4500:
        return max(floor, base_batch // 2)
    return base_batch


def run_with_oom_fallback(
    fn: Callable[[int], T],
    initial_batch: int = 16,
    on_cpu_fallback: Callable[[], T] | None = None,
) -> T:
    """Execute batch-sized GPU inference with automatic bs -> bs//2 -> 4 -> CPU degradation."""
    bs = max(2, int(initial_batch))
    last_exc: Exception | None = None
    for trial_bs in (bs, max(2, bs // 2), 4):
        try:
            return fn(trial_bs)
        except Exception as exc:
            msg = str(exc).lower()
            if "out of memory" in msg or "cuda" in msg or "alloc" in msg:
                last_exc = exc
                release_cuda_cache()
                continue
            raise
    if on_cpu_fallback is not None:
        release_cuda_cache()
        return on_cpu_fallback()
    if last_exc is not None:
        raise last_exc
    return fn(4)


class IdleResourceReleaser:
    """Calls unload_fn if resource sits idle past ttl_seconds (e.g., Docling converter after 60s)."""

    def __init__(self, ttl_seconds: float, unload_fn: Callable[[], None]) -> None:
        self.ttl_seconds = ttl_seconds
        self.unload_fn = unload_fn
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._last_touch = time.monotonic()

    def touch(self) -> None:
        with self._lock:
            self._last_touch = time.monotonic()
            if self._timer is not None:
                self._timer.cancel()
            t = threading.Timer(self.ttl_seconds, self._on_timeout)
            t.daemon = True
            t.start()
            self._timer = t

    def _on_timeout(self) -> None:
        with self._lock:
            if time.monotonic() - self._last_touch < self.ttl_seconds - 0.5:
                return
        self.unload_fn()
        release_cuda_cache()
