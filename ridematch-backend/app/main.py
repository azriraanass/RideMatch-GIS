from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import (
    auth,
    bookings,
    meeting_points,
    search,
    stats,
    trips,
)
from app.core.config import settings
from app.db.session import SessionLocal, init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Enable PostGIS, create SQLAlchemy tables, and build functional ::geography GIST indexes
    init_db()
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    description=(
        "Spatial ridesharing backend powered by FastAPI, PostgreSQL/PostGIS, "
        "OpenStreetMap, and OSRM."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# Configure CORS for Vue 3 / Vite dev server (and any additional origins in .env)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"], summary="Check API and PostGIS database health")
def health_check() -> dict[str, str]:
    with SessionLocal() as db:
        postgis_version = db.execute(text("SELECT PostGIS_Version();")).scalar()
    return {
        "status": "ok",
        "postgis_version": str(postgis_version),
    }


# Register all API v1 feature routers (F01 - F08)
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(trips.router, prefix=settings.API_V1_PREFIX)
app.include_router(search.router, prefix=settings.API_V1_PREFIX)
app.include_router(meeting_points.router, prefix=settings.API_V1_PREFIX)
app.include_router(bookings.router, prefix=settings.API_V1_PREFIX)
app.include_router(stats.router, prefix=settings.API_V1_PREFIX)