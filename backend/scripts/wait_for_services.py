"""Block until PostGIS and Redis accept connections. Usage: python -m scripts.wait_for_services"""

import asyncio
import sys

from sqlalchemy import text

from app.core.database import engine, redis_client

MAX_ATTEMPTS = 30
DELAY_SECONDS = 2


async def main() -> int:
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with engine.connect() as conn:
                version = (await conn.execute(text("SELECT PostGIS_Version()"))).scalar_one()
            await redis_client.ping()
            print(f"PostGIS {version} and Redis are ready.")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"[{attempt}/{MAX_ATTEMPTS}] services not ready: {exc}")
            await asyncio.sleep(DELAY_SECONDS)
        finally:
            await engine.dispose()
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
