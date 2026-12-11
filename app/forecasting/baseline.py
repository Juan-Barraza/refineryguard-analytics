"""Fixed-horizon average and simple exponential smoothing."""

from collections.abc import Sequence
from statistics import mean


def baseline(y: Sequence[float], window: int = 12) -> float:
    if window < 1:
        raise ValueError("window must be positive")
    return float(mean(y[-window:])) if len(y) else 0.0


def ses(y: Sequence[float], alpha: float = 0.1) -> float:
    if not 0 < alpha <= 1:
        raise ValueError("alpha must be in (0, 1]")
    if not len(y):
        return 0.0
    level = float(y[0])
    for value in y[1:]:
        level = alpha * value + (1 - alpha) * level
    return level
