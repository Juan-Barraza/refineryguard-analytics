from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import require_token
from app.assistant.guards import GuardError
from app.assistant.service import ServiceUnavailable, explain
from app.schemas.assistant import AssistantRequest, AssistantResponse

router = APIRouter(prefix="/internal/v1", tags=["assistant"], dependencies=[Depends(require_token)])


@router.post("/assistant", response_model=AssistantResponse, responses={401: {}, 503: {}})
def assistant(request: AssistantRequest) -> AssistantResponse:
    try:
        answer = explain(request.question, request.context, source=request.source)
    except GuardError as exc:
        raise HTTPException(422, str(exc)) from None
    except ServiceUnavailable:
        raise HTTPException(503, "Explanation service unavailable.") from None
    return AssistantResponse(request_id=request.request_id, **asdict(answer))
