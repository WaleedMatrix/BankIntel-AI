from fastapi import APIRouter, FastAPI, Request

from bankintel.api.schemas.health import LivenessResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def liveness(request: Request) -> LivenessResponse:
    app: FastAPI = request.app
    return LivenessResponse(status="ok", service=app.title, version=app.version)
