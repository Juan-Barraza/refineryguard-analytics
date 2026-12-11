"""Describe the frequency and size variation of observed demand."""

from collections.abc import Sequence
from statistics import mean, pvariance
from typing import TypedDict


class DemandPattern(TypedDict):
    adi: float | None
    cv2: float | None
    kind: str


def adi_cv2(y: Sequence[float]) -> DemandPattern:
    positive = [value for value in y if value > 0]
    if len(positive) < 2:
        return {"adi": None, "cv2": None, "kind": "insufficient"}

    adi = len(y) / len(positive)
    cv2 = pvariance(positive) / mean(positive) ** 2
    # Descriptive classification cutoffs, independent of purchasing policy.
    kinds = {
        (False, False): "smooth", (False, True): "erratic",
        (True, False): "intermittent", (True, True): "lumpy",
    }
    return {"adi": adi, "cv2": cv2, "kind": kinds[adi >= 1.32, cv2 >= 0.49]}
