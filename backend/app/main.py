import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import api_router
from app.api.v1.openapi import DESCRIPTION, TAGS
from app.core.config import settings
from app.core.database import engine, redis_client
from app.services.algorithms.map_matcher import close_http_client
from app.services.demo_simulator import registry as simulations

logger = logging.getLogger("freight")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting %s (%s)", settings.PROJECT_NAME, settings.ENVIRONMENT)
    yield
    await simulations.stop_all()
    await close_http_client()
    await redis_client.aclose()
    await engine.dispose()


app = FastAPI(
    title=f"{settings.PROJECT_NAME} — System",
    version="0.1.0",
    description="Operational endpoints. The frontend API and its Swagger UI live at "
    f"[{settings.API_V1_PREFIX}/docs]({settings.API_V1_PREFIX}/docs).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Frontend-facing API as its own application, so it gets a dedicated Swagger UI (/api/v1/docs),
# ReDoc (/api/v1/redoc) and OpenAPI document (/api/v1/openapi.json) for client generation.
api_v1 = FastAPI(
    title=f"{settings.PROJECT_NAME} — Frontend API",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=TAGS,
    swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True, "filter": True},
)
api_v1.include_router(api_router)
app.mount(settings.API_V1_PREFIX, api_v1)


@app.get("/health", tags=["system"])
async def health() -> JSONResponse:
    """Liveness/readiness probe verifying PostGIS and Redis connectivity."""
    checks: dict[str, dict[str, str]] = {}
    healthy = True

    try:
        async with engine.connect() as conn:
            postgis_version = (await conn.execute(text("SELECT PostGIS_Version()"))).scalar_one()
        checks["postgis"] = {"status": "ok", "version": postgis_version}
    except Exception as exc:  # noqa: BLE001 - report any DB failure
        healthy = False
        checks["postgis"] = {"status": "error", "detail": str(exc)}

    try:
        await redis_client.ping()
        info = await redis_client.info("server")
        checks["redis"] = {"status": "ok", "version": str(info.get("redis_version", "unknown"))}
    except Exception as exc:  # noqa: BLE001 - report any Redis failure
        healthy = False
        checks["redis"] = {"status": "error", "detail": str(exc)}

    return JSONResponse(
        status_code=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"status": "ok" if healthy else "degraded", "checks": checks},
    )
