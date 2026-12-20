"""GPU power and memory while reviews run, read from `nvidia-smi` (NVIDIA only; None elsewhere).

One `nvidia-smi --loop-ms` process runs for the whole benchmark; each review takes the samples of its own
time window. Energy is the power readings integrated over time (trapezoids), so it includes whatever
else the GPU does meanwhile: run the benchmark on an otherwise idle machine.
"""

import itertools
import shutil
import subprocess
import threading
import time
from types import TracebackType
from typing import Self

from coliziune.contracts import GpuMeasurement

SAMPLE_MS = 250


class GpuMonitor:
    def __init__(self, interval_ms: int = SAMPLE_MS) -> None:
        self._interval_ms = interval_ms
        self._samples: list[tuple[float, float, int]] = []
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    @property
    def available(self) -> bool:
        return self._process is not None

    def __enter__(self) -> Self:
        exe = shutil.which("nvidia-smi")
        if exe is None:
            return self
        self._process = subprocess.Popen(
            [
                exe,
                "--query-gpu=power.draw,memory.used",
                "--format=csv,noheader,nounits",
                f"--loop-ms={self._interval_ms}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        threading.Thread(target=self._read, daemon=True).start()
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        if self._process is not None:
            self._process.terminate()
            self._process.wait(timeout=10)
            self._process = None

    def _read(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            try:
                power, memory = (part.strip() for part in line.split(",")[:2])
                sample = (time.perf_counter(), float(power), int(float(memory)))
            except ValueError:
                continue  # "[N/A]" or a partial line
            with self._lock:
                self._samples.append(sample)

    def measure(self, start: float, end: float) -> GpuMeasurement | None:
        """Readings between two `time.perf_counter()` values; None without at least two samples."""
        with self._lock:
            window = [s for s in self._samples if start <= s[0] <= end]
            self._samples = [s for s in self._samples if s[0] > end]
        return summarise(window)


def summarise(window: list[tuple[float, float, int]]) -> GpuMeasurement | None:
    if len(window) < 2:
        return None
    joules = sum((b[0] - a[0]) * (a[1] + b[1]) / 2 for a, b in itertools.pairwise(window))
    seconds = window[-1][0] - window[0][0]
    return GpuMeasurement(
        energy_wh=round(joules / 3600, 4),
        mean_power_w=round(joules / seconds, 2) if seconds > 0 else 0.0,
        peak_memory_mib=max(s[2] for s in window),
        samples=len(window),
    )
