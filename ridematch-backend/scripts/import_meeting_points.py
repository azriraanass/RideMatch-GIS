import logging
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.db.session import SessionLocal, init_db
from app.models.meeting_point import MeetingPoint
from app.services.overpass import build_meeting_points_query, query_overpass

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def _classify_element(tags: dict[str, str]) -> str | None:
    """Map OSM tags to RideMatch meeting_point categories."""
    if tags.get("railway") == "tram_stop":
        return "tram_stop"
    if tags.get("railway") == "station":
        return "train_station"
    if tags.get("amenity") == "university":
        return "university"
    if tags.get("place") == "square":
        return "square"
    return None


def _extract_lon_lat(el: dict) -> tuple[float, float] | None:
    """Extract (lon, lat) from an OSM node or 'out center' way/relation."""
    if "lon" in el and "lat" in el:
        return float(el["lon"]), float(el["lat"])
    center = el.get("center")
    if center and "lon" in center and "lat" in center:
        return float(center["lon"]), float(center["lat"])
    return None


def import_meeting_points() -> None:
    init_db()
    logger.info("Fetching Rabat & Salé meeting points from Overpass...")
    ql = build_meeting_points_query()
    raw_data = query_overpass(ql)

    elements = raw_data.get("elements", [])
    items_by_osm_ref: dict[int, dict] = {}

    for el in elements:
        tags = el.get("tags", {})
        category = _classify_element(tags)
        if not category:
            continue

        name = tags.get("name:fr") or tags.get("name") or tags.get("name:ar")
        if not name:
            continue

        coords = _extract_lon_lat(el)
        if not coords:
            continue

        osm_ref = int(el["id"])
        lon, lat = coords

        # Deduplicate in memory by osm_ref before batching
        items_by_osm_ref[osm_ref] = {
            "osm_ref": osm_ref,
            "name": name.strip(),
            "category": category,
            "lon": lon,
            "lat": lat,
        }

    points = list(items_by_osm_ref.values())
    logger.info("Parsed %d valid meeting points.", len(points))

    if not points:
        return

    with SessionLocal() as db:
        for item in points:
            point_geom = func.ST_SetSRID(
                func.ST_MakePoint(item["lon"], item["lat"]),
                4326,
            )

            stmt = (
                insert(MeetingPoint)
                .values(
                    osm_ref=item["osm_ref"],
                    name=item["name"],
                    category=item["category"],
                    geom=point_geom,
                )
                .on_conflict_do_update(
                    index_elements=["osm_ref"],
                    set_={
                        "name": item["name"],
                        "category": item["category"],
                        "geom": point_geom,
                    },
                )
            )
            db.execute(stmt)

        db.commit()
    logger.info("Successfully upserted %d meeting points into PostgreSQL.", len(points))


if __name__ == "__main__":
    import_meeting_points()