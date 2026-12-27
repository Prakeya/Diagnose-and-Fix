"""Statistical helpers for Role 2 evaluation summaries."""

from __future__ import annotations

import math


def wilson_interval(
    correct: int,
    total: int,
    z: float = 1.959963984540054,
) -> dict[str, float] | None:
    """
    Compute the Wilson score confidence interval (default 95%) for a proportion.

    Why Wilson instead of the naive normal approximation?
    Benchmark slices like Tamil (12 questions) and Tanglish (13 questions) are
    small; the naive formula can overshoot [0, 1] or collapse to zero width when
    accuracy is 100%, whereas Wilson stays bounded and well-calibrated.
    """
    if total <= 0:
        return None
    if correct < 0 or correct > total:
        raise ValueError(f"correct ({correct}) must be between 0 and total ({total})")

    p_hat = correct / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p_hat + z2 / (2.0 * total)) / denom
    half_width = (
        z * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * total)) / total)
    ) / denom

    return {
        "low": max(0.0, center - half_width),
        "high": min(1.0, center + half_width),
    }
