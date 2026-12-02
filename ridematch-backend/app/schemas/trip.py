from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CoordinatePoint(BaseModel):
    lon: float = Field(..., ge=-180, le=180, examples=[-6.8498])
    lat: float = Field(..., ge=-90, le=90, examples=[33.9716])


class TripCreate(BaseModel):
    origin_name: str = Field(..., min_length=2, max_length=150, examples=["Gare Salé Tabriquet"])
    dest_name: str = Field(..., min_length=2, max_length=150, examples=["Agdal, Rabat"])
    departure: datetime = Field(..., examples=["2026-12-03T08:00:00Z"])
    seats: int = Field(..., ge=1, le=8, examples=[3])
    price: Decimal | None = Field(default=None, ge=0, examples=[15.00])

    # Option A: Backend calculates route via OSRM from origin & destination
    origin: CoordinatePoint | None = None
    destination: CoordinatePoint | None = None

    # Option B: Frontend sends explicit LineString coordinates [[lon, lat], ...]
    coordinates: list[list[float]] | None = None

    @field_validator("departure")
    @classmethod
    def departure_must_be_future(cls, v: datetime) -> datetime:
        now = datetime.now(timezone.utc)
        dt = v if v.tzinfo else v.replace(tzinfo=timezone.utc)
        if dt <= now:
            raise ValueError("Departure time must be in the future.")
        return dt

    @field_validator("coordinates")
    @classmethod
    def validate_linestring_coords(cls, v: list[list[float]] | None) -> list[list[float]] | None:
        if v is None:
            return v
        if len(v) < 2:
            raise ValueError("A route must have at least 2 [lon, lat] points.")
        for pt in v:
            if len(pt) != 2:
                raise ValueError("Each coordinate must be [lon, lat].")
            lon, lat = pt
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError(f"Invalid coordinate bounds: [{lon}, {lat}].")
        return v

    @model_validator(mode="after")
    def check_route_input(self) -> "TripCreate":
        has_endpoints = self.origin is not None and self.destination is not None
        has_coords = self.coordinates is not None
        if not has_endpoints and not has_coords:
            raise ValueError("Provide either (origin and destination) or coordinates.")
        return self


class TripProperties(BaseModel):
    id: int
    driver_id: int
    driver_name: str
    origin_name: str
    dest_name: str
    departure: datetime
    seats: int
    price: Decimal
    distance_km: float


class GeoJSONLineString(BaseModel):
    type: Literal["LineString"] = "LineString"
    coordinates: list[list[float]]


class TripFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: GeoJSONLineString
    properties: TripProperties


class TripFeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[TripFeature]


class RoutePreviewOut(BaseModel):
    distance_km: float
    duration_min: float
    geometry: GeoJSONLineString