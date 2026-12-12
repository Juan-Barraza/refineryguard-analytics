import numpy as np


def ses(y: np.ndarray, alpha: float = 0.1) -> float:
    level = float(y[0])
    for v in y[1:]:
        level = alpha * float(v) + (1 - alpha) * level
    return level
