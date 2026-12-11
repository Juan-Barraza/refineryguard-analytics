from fastapi import APIRouter

from app.schemas.assistant import AssistantRequest, AssistantResponse

router = APIRouter(prefix="/internal/v1", tags=["assistant"])


@router.post("/assistant", response_model=AssistantResponse)
def assistant(request: AssistantRequest) -> AssistantResponse:
    return AssistantResponse()
