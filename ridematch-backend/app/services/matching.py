import json
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.search import GeoJSONPoint, NearbyTripOut, RideMatchOut
from app.schemas.trip import GeoJSONLineString


def find_matching_rides(
    db: Session,
    pickup_lon: float,
    pickup_lat: float,
    dropoff_lon: float,
    dropoff_lat: float,
    radius_m: float = 500.0,
    depart_after: datetime | None = None,
    depart_before: datetime | None = None,
    limit: int = 20,
) -> list[RideMatchOut]:
    """
    F03: Find available trips passing within `radius_m` of both pickup and dropoff,
    in the forward direction along the route, ranked by total walking distance.
    """
    effective_depart_after = depart_after or datetime.now(timezone.utc)

    sql = text("""
        WITH pts AS (
            SELECT
                ST_SetSRID(ST_MakePoint(:pickup_lon, :pickup_lat), 4326)   AS pickup_geom,
                ST_SetSRID(ST_MakePoint(:dropoff_lon, :dropoff_lat), 4326) AS dropoff_geom
        ),
        candidates AS (
            SELECT
                t.id AS trip_id,
                t.driver_id,
                u.name AS driver_name,
                t.origin_name,
                t.dest_name,
                t.departure,
                t.seats,
                t.price,
                t.route,
                ST_LineLocatePoint(t.route, pts.pickup_geom)  AS pickup_frac,
                ST_LineLocatePoint(t.route, pts.dropoff_geom) AS dropoff_frac,
                ST_Distance(t.route::geography, pts.pickup_geom::geography)  AS walk_to_pickup_m,
                ST_Distance(t.route::geography, pts.dropoff_geom::geography) AS walk_from_dropoff_m,
                pts.pickup_geom,
                pts.dropoff_geom
            FROM trips t
            JOIN users u ON u.id = t.driver_id
            CROSS JOIN pts
            WHERE t.seats > 0
              AND t.departure >= :depart_after
              AND (CAST(:depart_before AS TIMESTAMPTZ) IS NULL OR t.departure <= :depart_before)
              AND ST_DWithin(t.route::geography, pts.pickup_geom::geography, :radius_m)
              AND ST_DWithin(t.route::geography, pts.dropoff_geom::geography, :radius_m)
              AND ST_LineLocatePoint(t.route, pts.pickup_geom) < ST_LineLocatePoint(t.route, pts.dropoff_geom)
        )
        SELECT
            trip_id,
            driver_id,
            driver_name,
            origin_name,
            dest_name,
            departure,
            seats,
            price,
            ROUND(walk_to_pickup_m::numeric, 1) AS walk_to_pickup_m,
            ROUND(walk_from_dropoff_m::numeric, 1) AS walk_from_dropoff_m,
            ROUND((walk_to_pickup_m + walk_from_dropoff_m)::numeric, 1) AS total_walk_m,
            ROUND(
                (ST_Length(ST_LineSubstring(route, pickup_frac, dropoff_frac)::geography) / 1000.0)::numeric,
                2
            ) AS ride_distance_km,
            ST_AsGeoJSON(ST_ClosestPoint(route, pickup_geom), 6)  AS snapped_pickup_json,
            ST_AsGeoJSON(ST_ClosestPoint(route, dropoff_geom), 6) AS snapped_dropoff_json,
            ST_AsGeoJSON(ST_LineSubstring(route, pickup_frac, dropoff_frac), 6) AS matched_segment_json
        FROM candidates
        ORDER BY (walk_to_pickup_m + walk_from_dropoff_m) ASC, departure ASC
        LIMIT :limit
    """)

    rows = db.execute(
        sql,
        {
            "pickup_lon": pickup_lon,
            "pickup_lat": pickup_lat,
            "dropoff_lon": dropoff_lon,
            "dropoff_lat": dropoff_lat,
            "radius_m": radius_m,
            "depart_after": effective_depart_after,
            "depart_before": depart_before,
            "limit": limit,
        },
    ).mappings().all()

    results: list[RideMatchOut] = []
    for row in rows:
        results.append(
            RideMatchOut(
                trip_id=row["trip_id"],
                driver_id=row["driver_id"],
                driver_name=row["driver_name"],
                origin_name=row["origin_name"],
                dest_name=row["dest_name"],
                departure=row["departure"],
                seats=row["seats"],
                price=Decimal(str(row["price"])),
                walk_to_pickup_m=float(row["walk_to_pickup_m"]),
                walk_from_dropoff_m=float(row["walk_from_dropoff_m"]),
                total_walk_m=float(row["total_walk_m"]),
                ride_distance_km=float(row["ride_distance_km"]),
                snapped_pickup=GeoJSONPoint(**json.loads(row["snapped_pickup_json"])),
                snapped_dropoff=GeoJSONPoint(**json.loads(row["snapped_dropoff_json"])),
                matched_segment=GeoJSONLineString(**json.loads(row["matched_segment_json"])),
            )
        )
    return results


def find_nearby_starting_trips(
    db: Session,
    lon: float,
    lat: float,
    radius_m: float = 1000.0,
    limit: int = 30,
) -> list[NearbyTripOut]:
    """
    F05: Find future available trips whose starting point is within `radius_m`
    of (lon, lat), sorted by distance to the start point.
    """
    now = datetime.now(timezone.utc)

    sql = text("""
        WITH user_pt AS (
            SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography AS geog
        )
        SELECT
            t.id AS trip_id,
            u.name AS driver_name,
            t.origin_name,
            t.dest_name,
            t.departure,
            t.seats,
            t.price,
            ROUND(
                ST_Distance(ST_StartPoint(t.route)::geography, user_pt.geog)::numeric,
                1
            ) AS distance_to_start_m,
            ST_AsGeoJSON(t.route, 6) AS route_json
        FROM trips t
        JOIN users u ON u.id = t.driver_id
        CROSS JOIN user_pt
        WHERE t.seats > 0
          AND t.departure >= :now
          AND ST_DWithin(ST_StartPoint(t.route)::geography, user_pt.geog, :radius_m)
        ORDER BY ST_Distance(ST_StartPoint(t.route)::geography, user_pt.geog) ASC, t.departure ASC
        LIMIT :limit
    """)

    rows = db.execute(
        sql,
        {
            "lon": lon,
            "lat": lat,
            "radius_m": radius_m,
            "now": now,
            "limit": limit,
        },
    ).mappings().all()

    return [
        NearbyTripOut(
            trip_id=row["trip_id"],
            driver_name=row["driver_name"],
            origin_name=row["origin_name"],
            dest_name=row["dest_name"],
            departure=row["departure"],
            seats=row["seats"],
            price=Decimal(str(row["price"])),
            distance_to_start_m=float(row["distance_to_start_m"]),
            geometry=GeoJSONLineString(**json.loads(row["route_json"])),
        )
        for row in rows
    ]