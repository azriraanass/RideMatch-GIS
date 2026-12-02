import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.models.trip import Trip
from app.models.user import User
from app.schemas.trip import (
    GeoJSONLineString,
    RoutePreviewOut,
    TripCreate,
    TripFeature,
    TripFeatureCollection,
    TripProperties,
)
from app.services.routing import get_driving_route

router = APIRouter(prefix="/trips", tags=["Trips (F01 & F02)"])


def _row_to_trip_feature(row) -> TripFeature:
    """Convert a SQLAlchemy row with trip columns + route_json + distance_km into a GeoJSON Feature."""
    return TripFeature(
        geometry=GeoJSONLineString(**json.loads(row.route_json)),
        properties=TripProperties(
            id=row.id,
            driver_id=row.driver_id,
            driver_name=row.driver_name,
            origin_name=row.origin_name,
            dest_name=row.dest_name,
            departure=row.departure,
            seats=row.seats,
            price=Decimal(str(row.price)),
            distance_km=round(float(row.distance_km), 2),
        ),
    )


def _base_trip_feature_query():
    """Shared SELECT returning Trip fields, driver name, GeoJSON route, and geodesic km length."""
    return (
        select(
            Trip.id,
            Trip.driver_id,
            User.name.label("driver_name"),
            Trip.origin_name,
            Trip.dest_name,
            Trip.departure,
            Trip.seats,
            Trip.price,
            func.ST_AsGeoJSON(Trip.route, 6).label("route_json"),
            (func.ST_Length(Trip.route.cast(func.geography)) / 1000.0).label("distance_km"),
        )
        .join(User, User.id == Trip.driver_id)
    )


@router.get(
    "/routing/preview",
    response_model=RoutePreviewOut,
    summary="Preview a driving route between two points via OSRM before publishing",
)
def preview_route(
    origin_lon: Annotated[float, Query(ge=-180, le=180)],
    origin_lat: Annotated[float, Query(ge=-90, le=90)],
    dest_lon: Annotated[float, Query(ge=-180, le=180)],
    dest_lat: Annotated[float, Query(ge=-90, le=90)],
) -> RoutePreviewOut:
    route = get_driving_route([(origin_lon, origin_lat), (dest_lon, dest_lat)])
    return RoutePreviewOut(
        distance_km=round(route.distance_m / 1000.0, 2),
        duration_min=round(route.duration_s / 60.0, 1),
        geometry=GeoJSONLineString(coordinates=route.coordinates),
    )


@router.get(
    "/mine",
    response_model=TripFeatureCollection,
    summary="List all trips published by the authenticated driver",
)
def list_my_trips(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> TripFeatureCollection:
    stmt = (
        _base_trip_feature_query()
        .where(Trip.driver_id == current_user.id)
        .order_by(Trip.departure.desc())
    )
    rows = db.execute(stmt).all()
    return TripFeatureCollection(features=[_row_to_trip_feature(r) for r in rows])


@router.get(
    "",
    response_model=TripFeatureCollection,
    summary="Get published trips as a GeoJSON FeatureCollection (F01)",
)
def list_trips(
    db: Annotated[Session, Depends(get_db)],
    depart_after: Annotated[datetime | None, Query(description="Filter trips departing at or after this ISO timestamp")] = None,
    depart_before: Annotated[datetime | None, Query(description="Filter trips departing at or before this ISO timestamp")] = None,
    min_seats: Annotated[int, Query(ge=1, le=8)] = 1,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> TripFeatureCollection:
    effective_after = depart_after or datetime.now(timezone.utc)

    stmt = (
        _base_trip_feature_query()
        .where(Trip.departure >= effective_after)
        .where(Trip.seats >= min_seats)
    )

    if depart_before is not None:
        stmt = stmt.where(Trip.departure <= depart_before)

    stmt = stmt.order_by(Trip.departure.asc()).limit(limit)
    rows = db.execute(stmt).all()

    return TripFeatureCollection(features=[_row_to_trip_feature(r) for r in rows])


@router.get(
    "/{trip_id}",
    response_model=TripFeature,
    summary="Get a single trip as a GeoJSON Feature",
)
def get_trip(
    trip_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> TripFeature:
    stmt = _base_trip_feature_query().where(Trip.id == trip_id)
    row = db.execute(stmt).first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trip not found.",
        )
    return _row_to_trip_feature(row)


@router.post(
    "",
    response_model=TripFeature,
    status_code=status.HTTP_201_CREATED,
    summary="Publish a new trip with a LineString route (F02)",
)
def create_trip(
    payload: TripCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> TripFeature:
    # 1. Resolve route coordinates (either passed directly or calculated via OSRM)
    if payload.coordinates is not None:
        route_coords = payload.coordinates
    else:
        assert payload.origin is not None and payload.destination is not None
        osrm_result = get_driving_route([
            (payload.origin.lon, payload.origin.lat),
            (payload.destination.lon, payload.destination.lat),
        ])
        route_coords = osrm_result.coordinates

    geojson_str = json.dumps({
        "type": "LineString",
        "coordinates": route_coords,
    })

    # 2. Build PostGIS geometry and compute geodesic distance in meters
    route_geom = func.ST_SetSRID(func.ST_GeomFromGeoJSON(geojson_str), 4326)
    distance_m = db.scalar(select(func.ST_Length(route_geom.cast(func.geography)))) or 0.0
    distance_km = float(distance_m) / 1000.0

    # 3. Use provided price or suggest distance_km * DEFAULT_PRICE_PER_KM
    final_price = (
        payload.price
        if payload.price is not None
        else Decimal(str(round(distance_km * settings.DEFAULT_PRICE_PER_KM, 2)))
    )

    trip = Trip(
        driver_id=current_user.id,
        origin_name=payload.origin_name.strip(),
        dest_name=payload.dest_name.strip(),
        departure=payload.departure,
        seats=payload.seats,
        price=final_price,
        route=route_geom,
    )

    db.add(trip)
    db.commit()
    db.refresh(trip)

    # Return the newly created trip formatted as a GeoJSON Feature
    created_row = db.execute(
        _base_trip_feature_query().where(Trip.id == trip.id)
    ).first()
    return _row_to_trip_feature(created_row)


@router.delete(
    "/{trip_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a trip (driver/owner only)",
)
def delete_trip(
    trip_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trip not found.",
        )

    if trip.driver_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own trips.",
        )

    db.delete(trip)
    db.commit()