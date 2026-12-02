import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db

router = APIRouter(prefix="/stats", tags=["Demand Statistics (F06)"])


@router.get(
    "/summary",
    summary="Global platform metrics (users, trips, bookings, average distance & price/km)",
)
def get_stats_summary(
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    sql = text("""
        WITH trip_metrics AS (
            SELECT
                COUNT(*) AS total_trips,
                COUNT(*) FILTER (WHERE departure >= NOW()) AS upcoming_trips,
                AVG(ST_Length(route::geography) / 1000.0) AS avg_distance_km,
                AVG(
                    CASE
                        WHEN ST_Length(route::geography) > 0
                        THEN price / (ST_Length(route::geography) / 1000.0)
                        ELSE NULL
                    END
                ) AS avg_price_per_km
            FROM trips
        )
        SELECT
            (SELECT COUNT(*) FROM users) AS total_users,
            tm.total_trips,
            tm.upcoming_trips,
            (SELECT COUNT(*) FROM bookings WHERE status = 'confirmed') AS confirmed_bookings,
            COALESCE(ROUND(tm.avg_distance_km::numeric, 2), 0) AS avg_distance_km,
            COALESCE(ROUND(tm.avg_price_per_km::numeric, 2), 0) AS avg_price_per_km
        FROM trip_metrics tm
    """)
    row = db.execute(sql).mappings().one()
    return {
        "total_users": int(row["total_users"]),
        "total_trips": int(row["total_trips"]),
        "upcoming_trips": int(row["upcoming_trips"]),
        "confirmed_bookings": int(row["confirmed_bookings"]),
        "avg_distance_km": float(row["avg_distance_km"]),
        "avg_price_per_km": float(row["avg_price_per_km"]),
    }


@router.get(
    "/trips-by-district",
    summary="Choropleth GeoJSON counting trip departures per district",
)
def get_trips_by_district(
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    sql = text("""
        SELECT
            d.id,
            d.name,
            COUNT(t.id) AS trip_count,
            COALESCE(SUM(t.seats), 0) AS available_seats,
            ST_AsGeoJSON(ST_SimplifyPreserveTopology(d.geom, 0.0002), 6) AS geom_json
        FROM districts d
        LEFT JOIN trips t
            ON ST_Intersects(d.geom, ST_StartPoint(t.route))
        GROUP BY d.id, d.name, d.geom
        ORDER BY trip_count DESC, d.name ASC
    """)
    rows = db.execute(sql).mappings().all()

    features = [
        {
            "type": "Feature",
            "geometry": json.loads(row["geom_json"]),
            "properties": {
                "id": row["id"],
                "name": row["name"],
                "trip_count": int(row["trip_count"]),
                "available_seats": int(row["available_seats"]),
            },
        }
        for row in rows
    ]
    return {"type": "FeatureCollection", "features": features}


@router.get(
    "/popular-departures",
    summary="Cluster trip starting points with ST_ClusterDBSCAN in EPSG:32629",
)
def get_popular_departure_clusters(
    db: Annotated[Session, Depends(get_db)],
    eps_m: Annotated[float, Query(gt=50, le=5000, description="Cluster radius in meters")] = 800.0,
    min_points: Annotated[int, Query(ge=2, le=50, description="Minimum trips per cluster")] = 3,
) -> dict[str, Any]:
    sql = text("""
        WITH clustered AS (
            SELECT
                id,
                ST_StartPoint(route) AS start_geom,
                ST_ClusterDBSCAN(
                    ST_Transform(ST_StartPoint(route), 32629),
                    eps := :eps_m,
                    minpoints := :min_points
                ) OVER () AS cluster_id
            FROM trips
        )
        SELECT
            cluster_id,
            COUNT(*) AS trip_count,
            ST_AsGeoJSON(
                ST_Transform(
                    ST_Centroid(ST_Collect(ST_Transform(start_geom, 32629))),
                    4326
                ),
                6
            ) AS center_json
        FROM clustered
        WHERE cluster_id IS NOT NULL
        GROUP BY cluster_id
        ORDER BY trip_count DESC
    """)
    rows = db.execute(sql, {"eps_m": eps_m, "min_points": min_points}).mappings().all()

    features = [
        {
            "type": "Feature",
            "geometry": json.loads(row["center_json"]),
            "properties": {
                "cluster_id": int(row["cluster_id"]),
                "trip_count": int(row["trip_count"]),
            },
        }
        for row in rows
    ]
    return {"type": "FeatureCollection", "features": features}


@router.get(
    "/departures-heatmap",
    summary="Return [lat, lon, weight] triples formatted directly for Leaflet.heat",
)
def get_departures_heatmap(
    db: Annotated[Session, Depends(get_db)],
) -> list[list[float]]:
    sql = text("""
        SELECT
            ROUND(ST_Y(ST_StartPoint(route))::numeric, 5) AS lat,
            ROUND(ST_X(ST_StartPoint(route))::numeric, 5) AS lon,
            COUNT(*)::float AS weight
        FROM trips
        GROUP BY 1, 2
        ORDER BY weight DESC
    """)
    rows = db.execute(sql).mappings().all()
    # Leaflet.heat expects [lat, lng, intensity]
    return [[float(r["lat"]), float(r["lon"]), float(r["weight"])] for r in rows]