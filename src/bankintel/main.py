from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI

from bankintel.api.router import api_router
from bankintel.core.config import Settings, get_settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        engine = create_database_engine(config)
        application.state.database_engine = engine
        application.state.database_probe_timeout = config.db_connect_timeout
        application.state.session_factory = create_session_factory(engine)
        try:
            async with AsyncExitStack() as stack:
                if config.live_profile is not None:
                    from bankintel.api.live_workspace import LiveWorkspace

                    private = stack.enter_context(TemporaryDirectory(prefix="bankintel-live-"))
                    live = LiveWorkspace(
                        config, application.state.session_factory, Path(private) / "profile.json"
                    )
                    application.state.live_workspace = live
                    stack.push_async_callback(live.runs.close)
                yield
        finally:
            await engine.dispose()

    docs_enabled = config.environment in {"development", "test"}
    application = FastAPI(
        title=config.app_name,
        version=version("bankintel-ai"),
        debug=config.debug and config.live_profile is None,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    application.include_router(api_router)
    if config.live_profile is not None:
        from bankintel.api.live_routes import router as live_router

        application.include_router(live_router)
    return application


app = create_app()
