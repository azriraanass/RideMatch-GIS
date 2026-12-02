from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, CheckConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class MeetingPoint(Base):
    __tablename__ = "meeting_points"
    __table_args__ = (
        CheckConstraint(
            "category IN ('tram_stop', 'train_station', 'university', 'square')",
            name="chk_meeting_points_category",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    osm_ref: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    geom: Mapped[str] = mapped_column(
        Geometry(geometry_type="POINT", srid=4326), nullable=False
    )