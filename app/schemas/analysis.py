from pydantic import BaseModel, Field


class AnalysisRequest(BaseModel):
    """Minimal contractual request; extend with the agreed Core contract."""

    series: list[float] = Field(min_length=1)
    horizon: int = Field(default=1, ge=1)


class AnalysisResponse(BaseModel):
    status: str = "stub"
    message: str = "Analysis contract stub; forecasting is not implemented."
