"""Croston's method with the playbook's first-event initialization."""

from collections.abc import Sequence


def croston(y: Sequence[float], alpha: float = 0.1) -> float:
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0, 1]")
    events = ((index, value) for index, value in enumerate(y) if value > 0)
    first = next(events, None)
    if first is None:
        return 0.0
    previous, size = first
    interval = previous + 1
    for index, value in events:
        size = alpha * value + (1 - alpha) * size
        interval = alpha * (index - previous) + (1 - alpha) * interval
        previous = index
    return float(size / interval)
