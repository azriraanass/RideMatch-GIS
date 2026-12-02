from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class District(Base):
    __tablename__ = "districts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    osm_ref: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    # GeoAlchemy2 automatically creates a GIST index on geom by default (spatial_index=True)
    geom: Mapped[str] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=False
    )