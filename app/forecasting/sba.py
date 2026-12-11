"""Syntetos-Boylan bias adjustment for Croston's forecast."""

from collections.abc import Sequence

from app.forecasting.croston import croston


def sba(y: Sequence[float], alpha: float = 0.1) -> float:
    return (1 - alpha / 2) * croston(y, alpha)
