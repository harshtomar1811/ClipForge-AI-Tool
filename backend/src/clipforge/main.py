"""The API application."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from clipforge import __version__
from clipforge.api.router import router
from clipforge.core.config import get_settings
from clipforge.core.errors import register_error_handlers
from clipforge.core.logging import configure_logging
from clipforge.core.middleware import LocalOnlyMiddleware, RequestContextMiddleware

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    settings.create_directories()
    configure_logging(settings, "api")
    logger.info("API started", extra={"version": __version__, "data_dir": str(settings.data_dir)})
    yield
    logger.info("API stopped")


def create_app() -> FastAPI:
    """Build the application. Tests call this to get a fresh one."""
    settings = get_settings()
    app = FastAPI(
        title="ClipForge AI",
        version=__version__,
        lifespan=_lifespan,
        docs_url="/docs",
        redoc_url=None,
        # Short, stable names for the generated TypeScript types.
        generate_unique_id_function=lambda route: route.name,
    )
    register_error_handlers(app)
    app.include_router(router)

    # The last one added runs first, so every refusal also gets a request ID.
    app.add_middleware(
        LocalOnlyMiddleware,
        allowed_hosts=frozenset({"127.0.0.1", "localhost"}),
        allowed_origins=settings.allowed_origins,
    )
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()
