"""Privacy-safe concurrent load profiles for the retrieval-only API endpoint."""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import cycle
from pathlib import Path
from statistics import median
from time import perf_counter, sleep

import httpx
import psutil

from ai_kuznica.api.dependencies import COOKIE_NAME

ROOT = Path(__file__).resolve().parents[5]
GOLDEN_SET = ROOT / "research" / "retrieval" / "golden.json"
PROFILE_NAMES = ("employee", "specialist")


class ProcessSampler:
    def __init__(self, pid: int | None) -> None:
        self._process = psutil.Process(pid) if pid else None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._rss_peak = 0
        self._cpu_before = 0.0
        self._rss_before = 0

    def _resources(self) -> tuple[int, float]:
        if self._process is None:
            return 0, 0.0
        processes = [self._process]
        try:
            processes.extend(self._process.children(recursive=True))
        except psutil.Error:
            pass
        rss = 0
        cpu = 0.0
        for process in processes:
            try:
                rss += process.memory_info().rss
                times = process.cpu_times()
                cpu += times.user + times.system
            except psutil.Error:
                continue
        if not rss:
            raise psutil.NoSuchProcess(self._process.pid)
        return rss, cpu

    def __enter__(self) -> ProcessSampler:
        if self._process is not None:
            self._rss_before, self._cpu_before = self._resources()
            self._rss_peak = self._rss_before
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()
        return self

    def _sample(self) -> None:
        assert self._process is not None
        while not self._stop.is_set():
            try:
                rss, _ = self._resources()
                self._rss_peak = max(self._rss_peak, rss)
            except psutil.Error:
                return
            sleep(0.1)

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)

    def result(self) -> dict[str, int | float] | None:
        if self._process is None:
            return None
        try:
            rss_after, cpu_after = self._resources()
            return {
                "rss_before_bytes": self._rss_before,
                "rss_peak_bytes": self._rss_peak,
                "rss_after_bytes": rss_after,
                "cpu_seconds": round(cpu_after - self._cpu_before, 3),
            }
        except psutil.Error:
            return {"process_exited": 1}


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    return round(ordered[math.ceil(percentile * len(ordered)) - 1], 2)


def _load_cases(split: str) -> tuple[dict, list[dict]]:
    payload = json.loads(GOLDEN_SET.read_text(encoding="utf-8"))
    cases = [
        case for case in payload["cases"] if split == "all" or case["split"] == split
    ]
    cases = [case for case in cases if case["profile"] in PROFILE_NAMES]
    if not cases:
        raise ValueError(f"No golden queries found for split {split}")
    return payload, cases


def _sessions(base_url: str) -> dict[str, str]:
    codes = {
        "employee": os.getenv("DEMO_EMPLOYEE_CODE", ""),
        "specialist": os.getenv("DEMO_SPECIALIST_CODE", ""),
    }
    if any(not code for code in codes.values()) or len(set(codes.values())) != 2:
        raise ValueError(
            "Set two distinct synthetic demo codes in the process environment"
        )
    tokens: dict[str, str] = {}
    for profile, code in codes.items():
        with httpx.Client(base_url=base_url, timeout=10) as client:
            response = client.post("/api/v1/demo/session", json={"code": code})
            response.raise_for_status()
            if response.json().get("profile") != profile:
                raise RuntimeError("Demo session returned an unexpected profile")
            token = response.cookies.get(COOKIE_NAME)
            if not token:
                raise RuntimeError("Demo session did not return an access token")
            tokens[profile] = token
    return tokens


def _run_profile(
    base_url: str,
    tokens: dict[str, str],
    cases: list[dict],
    calls: int,
    concurrency: int,
    api_pid: int | None,
) -> dict:
    schedule = [case for _, case in zip(range(calls), cycle(cases), strict=False)]
    clients = {
        profile: httpx.Client(
            base_url=base_url,
            timeout=30,
        )
        for profile, cookies in tokens.items()
    }

    def request(case: dict) -> tuple[float, int | None, str | None]:
        started = perf_counter()
        try:
            response = clients[case["profile"]].get(
                "/api/v1/search",
                params={"q": case["query"], "as_of": case["as_of"], "limit": 10},
                headers={"Authorization": f"Bearer {tokens[case['profile']]}"},
            )
            return (perf_counter() - started) * 1000, response.status_code, None
        except httpx.HTTPError as error:
            return (perf_counter() - started) * 1000, None, type(error).__name__

    try:
        with ProcessSampler(api_pid) as sampler:
            started = perf_counter()
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                results = list(pool.map(request, schedule))
            wall_seconds = perf_counter() - started
    finally:
        for client in clients.values():
            client.close()

    latencies = [item[0] for item in results]
    statuses = [item[1] for item in results]
    failures = sum(status != 200 for status in statuses)
    if failures == calls:
        raise RuntimeError("API profile returned no successful requests")
    error_types: dict[str, int] = {}
    for _, _, error_type in results:
        if error_type:
            error_types[error_type] = error_types.get(error_type, 0) + 1
    return {
        "calls": calls,
        "concurrency": concurrency,
        "wall_seconds": round(wall_seconds, 3),
        "latency_ms": {
            "p50": round(median(latencies), 2),
            "p95": _percentile(latencies, 0.95),
        },
        "successful_requests_per_second": round((calls - failures) / wall_seconds, 3),
        "error_rate": round(failures / calls, 4),
        "status_counts": {
            str(status): statuses.count(status)
            for status in sorted(set(statuses), key=str)
        },
        "error_types": error_types,
        "api_process": sampler.result(),
    }


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--split", choices=("tune", "heldout", "all"), default="heldout"
    )
    parser.add_argument("--calls", type=int, default=40, help="fixed calls per profile")
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument(
        "--api-pid", type=int, help="API process ID for CPU/RSS sampling"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.calls < 1 or any(value < 1 for value in args.concurrency):
        parser.error("calls and concurrency levels must be positive")
    return args


def main() -> int:
    args = _parse_args()
    started = datetime.now(UTC)
    output = args.output or (
        ROOT
        / "research"
        / "retrieval"
        / "runs"
        / f"api-search-{started.strftime('%Y%m%dT%H%M%SZ')}.json"
    )
    if not output.is_absolute():
        output = ROOT / output
    if not output.resolve().is_relative_to((ROOT / "research").resolve()):
        raise SystemExit("API load reports must be written under research/")

    try:
        payload, cases = _load_cases(args.split)
        with httpx.Client(base_url=args.base_url, timeout=5) as client:
            ready = client.get("/health/ready")
            ready.raise_for_status()
            readiness = ready.json()
        if readiness.get("status") != "ready":
            raise RuntimeError("API dependencies are not ready")
        tokens = _sessions(args.base_url)
        results = []
        for concurrency in args.concurrency:
            results.append(
                _run_profile(
                    args.base_url,
                    tokens,
                    cases,
                    args.calls,
                    concurrency,
                    args.api_pid,
                )
            )
    except (OSError, ValueError, RuntimeError, httpx.HTTPError) as error:
        print(f"API load profile failed ({type(error).__name__})")
        return 2

    report = {
        "run_started_at_utc": started.isoformat(),
        "git_commit": subprocess.run(
            ("git", "rev-parse", "HEAD"),
            cwd=ROOT,
            capture_output=True,
            check=False,
            text=True,
        ).stdout.strip()
        or "unknown",
        "data_policy": "synthetic_golden_queries_only; search endpoint only; no LLM calls",
        "split": args.split,
        "corpus_manifest_sha256": payload["source_manifest_sha256"],
        "dataset_cases": len(cases),
        "endpoint": "/api/v1/search",
        "readiness": readiness,
        "calls_per_profile": args.calls,
        "profiles": results,
        "api_process_id": args.api_pid,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"API load profile completed; report={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
