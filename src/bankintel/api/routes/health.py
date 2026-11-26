from asyncio import timeout

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from bankintel.api.schemas.health import LivenessResponse, NotReadyResponse, ReadyResponse

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def liveness(request: Request) -> LivenessResponse:
    app: FastAPI = request.app
    return LivenessResponse(status="ok", service=app.title, version=app.version)


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": NotReadyResponse}},
)
async def readiness(request: Request) -> ReadyResponse | JSONResponse:
    engine: AsyncEngine = request.app.state.database_engine
    probe_timeout: int = request.app.state.database_probe_timeout
    try:
        async with timeout(probe_timeout), engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, TimeoutError):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=NotReadyResponse().model_dump(),
        )
    return ReadyResponse()
