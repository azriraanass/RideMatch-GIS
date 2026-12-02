from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.trip import CoordinatePoint


class BookingCreate(BaseModel):
    trip_id: int = Field(..., gt=0)
    pickup: CoordinatePoint
    dropoff: CoordinatePoint


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    passenger_id: int
    pickup_lon: float
    pickup_lat: float
    dropoff_lon: float
    dropoff_lat: float
    status: Literal["confirmed", "cancelled"]
    created_at: datetime


class BookingDetailOut(BookingOut):
    """Enriched booking info for 'GET /bookings/mine'."""
    origin_name: str
    dest_name: str
    departure: datetime
    driver_name: str