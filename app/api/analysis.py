from fastapi import APIRouter

from app.schemas.analysis import AnalysisRequest, AnalysisResponse

router = APIRouter(prefix="/internal/v1", tags=["analysis"])


@router.post("/analyze", response_model=AnalysisResponse)
def analyze(request: AnalysisRequest) -> AnalysisResponse:
    """Contract stub for the Core worker; no separate worker is created."""
    return AnalysisResponse()
