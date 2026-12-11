"""Forecast demand size and occurrence probability separately."""

from collections.abc import Sequence


def tsb(y: Sequence[float], alpha: float = 0.1, beta: float = 0.1) -> float:
    if not 0 < alpha <= 1 or not 0 < beta <= 1:
        raise ValueError("alpha and beta must be in (0, 1]")
    first = next((index for index, value in enumerate(y) if value > 0), None)
    if first is None:
        return 0.0

    size = y[first]
    probability = 1 / (first + 1)
    for value in y[first + 1:]:
        occurred = value > 0
        probability = beta * occurred + (1 - beta) * probability
        if occurred:
            size = alpha * value + (1 - alpha) * size
    return float(probability * size)
