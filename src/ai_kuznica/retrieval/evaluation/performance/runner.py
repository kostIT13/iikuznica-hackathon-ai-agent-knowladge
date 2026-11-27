from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import psutil

from ai_kuznica.retrieval.evaluation.performance.protocol import (
    summarize_latencies,
    synthetic_text,
)


class PeakMemorySampler:
    def __init__(self, interval_seconds: float = 0.05) -> None:
        self._process = psutil.Process()
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._peak = 0
        self._thread: threading.Thread | None = None

    @property
    def peak_bytes(self) -> int:
        return self._peak

    def __enter__(self) -> PeakMemorySampler:
        self._peak = self._process.memory_info().rss
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self._sample_once()

    def _sample(self) -> None:
        while not self._stop.wait(self._interval):
            self._sample_once()

    def _sample_once(self) -> None:
        try:
            self._peak = max(self._peak, self._process.memory_info().rss)
        except psutil.Error:
            pass


def _profile(
    encode: Callable[[list[str]], object],
    calls: int,
    concurrency: int,
    batch_size: int,
) -> dict[str, object]:
    texts = [synthetic_text(index) for index in range(max(calls * batch_size, 1))]
    latencies: list[float] = []
    item_counts: list[int] = []
    latency_lock = threading.Lock()

    def invoke(index: int) -> None:
        start = time.perf_counter()
        start_at = (index * batch_size) % len(texts)
        batch = [
            texts[(start_at + offset) % len(texts)] for offset in range(batch_size)
        ]
        embeddings = encode(batch)
        if len(embeddings) != batch_size:
            raise RuntimeError(
                "Encoder returned a different number of vectors than inputs"
            )
        latency_ms = (time.perf_counter() - start) * 1000
        with latency_lock:
            latencies.append(latency_ms)
            item_counts.append(batch_size)

    process = psutil.Process()
    rss_before = process.memory_info().rss
    cpu_before = time.process_time()
    wall_started = time.perf_counter()
    with PeakMemorySampler() as sampler:
        if concurrency == 1:
            for index in range(calls):
                invoke(index)
        else:
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                list(executor.map(invoke, range(calls)))
    wall_seconds = time.perf_counter() - wall_started
    cpu_seconds = time.process_time() - cpu_before
    rss_after = process.memory_info().rss
    summary = summarize_latencies(latencies, item_counts)
    total_items = sum(item_counts)
    summary.update(
        {
            "concurrency": concurrency,
            "batch_size": batch_size,
            "requests_per_worker": math.ceil(calls / concurrency),
            "wall_seconds": round(wall_seconds, 3),
            "requests_per_second": round(calls / wall_seconds, 3)
            if wall_seconds
            else None,
            "items_per_second": round(total_items / wall_seconds, 3)
            if wall_seconds
            else None,
            "process_cpu_seconds": round(cpu_seconds, 3),
            "cpu_core_equivalents": round(cpu_seconds / wall_seconds, 3)
            if wall_seconds
            else None,
            "rss_before_bytes": rss_before,
            "rss_after_bytes": rss_after,
            "rss_peak_bytes": sampler.peak_bytes,
        }
    )
    return summary


def run_profiles(
    encode: Callable[[list[str]], object],
    calls: int,
    batch_sizes: list[int],
    concurrency_levels: list[int],
) -> dict[str, list[dict[str, object]]]:
    batch_profiles = [
        _profile(encode, calls, 1, batch_size) for batch_size in batch_sizes
    ]
    concurrency_profiles = [
        _profile(encode, calls * concurrency, concurrency, 1)
        for concurrency in concurrency_levels
    ]
    return {
        "external_batch_sizes": batch_profiles,
        "single_item_request_concurrency": concurrency_profiles,
    }
