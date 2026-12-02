from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401 - ensures all ORM models are registered on Base.metadata
from app.core.config import settings
from app.db.base import Base

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """
    Initialize the spatial database on FastAPI startup:
    1. Enable PostGIS extension.
    2. Create all SQLAlchemy tables and standard GIST indexes.
    3. Add functional ::geography GIST indexes for fast meter-based ST_DWithin searches.
    """
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))

    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_trips_route_geog "
                "ON trips USING GIST ((route::geography));"
            )
        )
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS idx_trips_start_geog "
                "ON trips USING GIST ((ST_StartPoint(route)::geography));"
            )
        )