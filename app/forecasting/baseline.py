import numpy as np


def mean_last(y: np.ndarray, n: int = 12) -> float:
    """Referencia del instructivo: promedio de los últimos 12 meses."""
    return float(np.mean(y[-n:]))


def zero(y: np.ndarray) -> float:
    """Referencia incómoda: en series intermitentes suele ganar en MAE sin servir para decidir."""
    return 0.0
