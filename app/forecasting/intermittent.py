"""Métodos para demanda intermitente con inicialización explícita."""
import numpy as np


def croston(y: np.ndarray, alpha: float = 0.1) -> float:
    nz = np.flatnonzero(y > 0)
    if len(nz) == 0:
        return 0.0
    z, interval, prev = float(y[nz[0]]), float(nz[0] + 1), nz[0]
    for i in nz[1:]:
        z = alpha * y[i] + (1 - alpha) * z
        interval = alpha * (i - prev) + (1 - alpha) * interval
        prev = i
    return z / interval


def sba(y: np.ndarray, alpha: float = 0.1) -> float:
    return (1 - alpha / 2) * croston(y, alpha)


def tsb(y: np.ndarray, alpha: float = 0.1, beta: float = 0.1) -> float:
    nz = np.flatnonzero(y > 0)
    if len(nz) == 0:
        return 0.0
    z, prob = float(y[nz[0]]), 1 / (nz[0] + 1)
    for v in y[nz[0] + 1:]:
        prob = beta * float(v > 0) + (1 - beta) * prob
        if v > 0:
            z = alpha * v + (1 - alpha) * z
    return prob * z
