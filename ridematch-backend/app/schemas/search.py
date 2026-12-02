from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, Field
from app.schemas.trip import GeoJSONLineString


class GeoJSONPoint(BaseModel):
    type: Literal["Point"] = "Point"
    coordinates: list[float]  # [lon, lat]


# --- F03: Ride Matching ---
class RideMatchOut(BaseModel):
    trip_id: int
    driver_id: int
    driver_name: str
    origin_name: str
    dest_name: str
    departure: datetime
    seats: int
    price: Decimal

    # Spatial matching metrics
    walk_to_pickup_m: float
    walk_from_dropoff_m: float
    total_walk_m: float
    ride_distance_km: float

    # Snapped points & sub-route segment for map rendering
    snapped_pickup: GeoJSONPoint
    snapped_dropoff: GeoJSONPoint
    matched_segment: GeoJSONLineString


# --- F04: Nearest Meeting Points ---
class MeetingPointOut(BaseModel):
    id: int
    name: str
    category: Literal["tram_stop", "train_station", "university", "square"]
    distance_m: float
    geometry: GeoJSONPoint


# --- F05: Nearby Trips (Radius Search) ---
class NearbyTripOut(BaseModel):
    trip_id: int
    driver_name: str
    origin_name: str
    dest_name: str
    departure: datetime
    seats: int
    price: Decimal
    distance_to_start_m: float
    geometry: GeoJSONLineString