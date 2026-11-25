from importlib.metadata import version

from fastapi import FastAPI

from bankintel.api.router import api_router
from bankintel.core.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = get_settings()

    docs_enabled = settings.environment in {"development", "test"}
    application = FastAPI(
        title=settings.app_name,
        version=version("bankintel-ai"),
        debug=settings.debug,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    application.include_router(api_router)
    return application


app = create_app()
