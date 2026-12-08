import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.database import engine, redis_client

logger = logging.getLogger("freight")


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting %s (%s)", settings.PROJECT_NAME, settings.ENVIRONMENT)
    yield
    await redis_client.aclose()
    await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    description=(
        "Real-time cargo visibility for the Nepal-China trade corridor: "
        "Chinese supplier hubs -> Rasuwagadhi/Tatopani dry ports -> Customs -> Kathmandu."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
