import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.search import GeoJSONPoint, MeetingPointOut

router = APIRouter(tags=["Meeting Points & Districts (F04)"])


@router.get(
    "/meeting-points",
    summary="List meeting points as a GeoJSON FeatureCollection",
)
def list_meeting_points(
    db: Annotated[Session, Depends(get_db)],
    category: Annotated[
        Literal["tram_stop", "train_station", "university", "square"] | None,
        Query(description="Optional category filter"),
    ] = None,
) -> dict[str, Any]:
    sql = text("""
        SELECT
            id,
            name,
            category,
            ST_AsGeoJSON(geom, 6) AS geom_json
        FROM meeting_points
        WHERE (:category IS NULL OR category = :category)
        ORDER BY name ASC
    """)
    rows = db.execute(sql, {"category": category}).mappings().all()

    features = [
        {
            "type": "Feature",
            "geometry": json.loads(row["geom_json"]),
            "properties": {
                "id": row["id"],
                "name": row["name"],
                "category": row["category"],
            },
        }
        for row in rows
    ]
    return {"type": "FeatureCollection", "features": features}


@router.get(
    "/meeting-points/nearest",
    response_model=list[MeetingPointOut],
    summary="Find the nearest meeting points using KNN (<->) and exact geodesic meters (F04)",
)
def get_nearest_meeting_points(
    db: Annotated[Session, Depends(get_db)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    lat: Annotated[float, Query(ge=-90, le=90)],
    category: Annotated[
        Literal["tram_stop", "train_station", "university", "square"] | None,
        Query(description="Optional category filter"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 3,
) -> list[MeetingPointOut]:
    # KNN <-> uses the GIST index on `geom` to fetch the closest candidates rapidly,
    # while ST_Distance(...::geography) returns exact distances in meters.
    sql = text("""
        WITH target AS (
            SELECT ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) AS pt
        ),
        knn_candidates AS (
            SELECT
                mp.id,
                mp.name,
                mp.category,
                mp.geom,
                ST_Distance(mp.geom::geography, target.pt::geography) AS distance_m
            FROM meeting_points mp
            CROSS JOIN target
            WHERE (:category IS NULL OR mp.category = :category)
            ORDER BY mp.geom <-> target.pt
            LIMIT :candidate_limit
        )
        SELECT
            id,
            name,
            category,
            ROUND(distance_m::numeric, 1) AS distance_m,
            ST_AsGeoJSON(geom, 6) AS geom_json
        FROM knn_candidates
        ORDER BY distance_m ASC
        LIMIT :limit
    """)

    rows = db.execute(
        sql,
        {
            "lon": lon,
            "lat": lat,
            "category": category,
            "candidate_limit": max(limit * 3, 15),  # over-fetch slightly for exact spherical re-ranking
            "limit": limit,
        },
    ).mappings().all()

    return [
        MeetingPointOut(
            id=row["id"],
            name=row["name"],
            category=row["category"],
            distance_m=float(row["distance_m"]),
            geometry=GeoJSONPoint(**json.loads(row["geom_json"])),
        )
        for row in rows
    ]


@router.get(
    "/districts",
    summary="Get simplified administrative districts as a GeoJSON FeatureCollection",
)
def list_districts(
    db: Annotated[Session, Depends(get_db)],
    tolerance: Annotated[
        float,
        Query(ge=0.0, le=0.01, description="Simplification tolerance in degrees (~0.0002 = ~20m)"),
    ] = 0.0002,
) -> dict[str, Any]:
    sql = text("""
        SELECT
            id,
            name,
            osm_ref,
            ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, :tolerance), 6) AS geom_json
        FROM districts
        ORDER BY name ASC
    """)
    rows = db.execute(sql, {"tolerance": tolerance}).mappings().all()

    features = [
        {
            "type": "Feature",
            "geometry": json.loads(row["geom_json"]),
            "properties": {
                "id": row["id"],
                "name": row["name"],
                "osm_ref": row["osm_ref"],
            },
        }
        for row in rows
    ]
    return {"type": "FeatureCollection", "features": features}


@router.get(
    "/districts/at-point",
    summary="Identify which district contains a given (lon, lat) coordinate",
)
def get_district_at_point(
    db: Annotated[Session, Depends(get_db)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    lat: Annotated[float, Query(ge=-90, le=90)],
) -> dict[str, Any]:
    sql = text("""
        SELECT id, name, osm_ref
        FROM districts
        WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))
        LIMIT 1
    """)
    row = db.execute(sql, {"lon": lon, "lat": lat}).mappings().first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Coordinate does not fall inside any imported district.",
        )
    return dict(row)