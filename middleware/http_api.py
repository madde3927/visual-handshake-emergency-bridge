from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from passability_service import PassabilityService

app = FastAPI(title="Middleware VLM API", version="0.1.0")
passability_service = PassabilityService()


class VerifyTransitionRequest(BaseModel):
    image_ref: str = Field(..., description="Image URI or reference")
    transition_id: str | None = Field(default=None, description="Transition identifier")
    waypoint_context: str | None = Field(default=None, description="Waypoint context")


class VerifyTransitionResponse(BaseModel):
    predicted_passable: bool
    provider: str
    provider_model: str | None = None
    prompt_version: str | None = None
    confidence: float | None = None
    reason: str | None = None
    model_is_ai_generated: bool | None = None
    model_is_passable: bool | None = None
    model_is_transition_area: bool | None = None
    model_blocker_type: str | None = None
    raw_response: dict | None = None


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "provider_mode": passability_service.provider_mode}


@app.post("/verify-transition", response_model=VerifyTransitionResponse)
async def verify_transition(payload: VerifyTransitionRequest) -> VerifyTransitionResponse:
    try:
        result = await passability_service.verify_transition(
            image_ref=payload.image_ref,
            transition_id=payload.transition_id,
            waypoint_context=payload.waypoint_context,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"verify-transition failed: {exc}") from exc

    if not isinstance(result.get("predicted_passable"), bool):
        raise HTTPException(
            status_code=500,
            detail="Provider returned non-binary predicted_passable",
        )

    return VerifyTransitionResponse(**result)