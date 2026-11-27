from __future__ import annotations

import math
from collections.abc import Sequence


def percentile(values: Sequence[float], percentage: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(percentage * len(ordered)) - 1)
    return round(ordered[index], 3)


def synthetic_text(index: int) -> str:
    """Return stable, non-corporate Russian input with varied identifiers."""
    return (
        f"Синтетический фрагмент {index}. В тестовом процессе заявка проходит "
        "проверку, согласование и регистрацию. Ответственный фиксирует срок "
        "исполнения, результат этапа и ссылку на следующий шаг."
    )


def summarize_latencies(
    latencies_ms: list[float], item_counts: list[int]
) -> dict[str, object]:
    total_items = sum(item_counts)
    return {
        "calls": len(latencies_ms),
        "items": total_items,
        "call_latency_ms": {
            "p50": percentile(latencies_ms, 0.50),
            "p95": percentile(latencies_ms, 0.95),
        },
        "item_latency_ms": {
            "p50": percentile(
                [
                    latency / items
                    for latency, items in zip(latencies_ms, item_counts, strict=True)
                ],
                0.50,
            ),
            "p95": percentile(
                [
                    latency / items
                    for latency, items in zip(latencies_ms, item_counts, strict=True)
                ],
                0.95,
            ),
        },
    }
