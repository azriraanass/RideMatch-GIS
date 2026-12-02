import logging
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import polygonize, unary_union
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.db.session import SessionLocal, init_db
from app.models.district import District
from app.services.overpass import build_districts_query, query_overpass

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def _parse_osm_relations(elements: list[dict]) -> list[dict]:
    """Assemble Overpass nodes, ways, and boundary relations into WKT MultiPolygons."""
    nodes: dict[int, tuple[float, float]] = {}
    ways: dict[int, list[tuple[float, float]]] = {}
    relations: list[dict] = []

    for el in elements:
        el_type = el.get("type")
        if el_type == "node":
            # Pair as (lon, lat) for Shapely / PostGIS
            nodes[el["id"]] = (el["lon"], el["lat"])
        elif el_type == "way":
            coords = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
            if len(coords) >= 2:
                ways[el["id"]] = coords
        elif el_type == "relation":
            relations.append(el)

    parsed_districts: list[dict] = []

    for rel in relations:
        tags = rel.get("tags", {})
        name = tags.get("name:fr") or tags.get("name") or tags.get("name:ar")
        if not name:
            continue

        outer_lines: list[LineString] = []
        inner_lines: list[LineString] = []

        for member in rel.get("members", []):
            if member.get("type") != "way":
                continue
            way_coords = ways.get(member["ref"])
            if not way_coords:
                continue

            line = LineString(way_coords)
            if member.get("role") == "inner":
                inner_lines.append(line)
            else:
                # Treat "outer" or empty role as outer boundary
                outer_lines.append(line)

        if not outer_lines:
            continue

        # Polygonize outer and inner rings separately, then subtract holes
        outer_polys = list(polygonize(outer_lines))
        if not outer_polys:
            logger.warning("Could not polygonize outer boundary for '%s' (OSM %d)", name, rel["id"])
            continue

        geom = unary_union(outer_polys)
        if inner_lines:
            inner_polys = list(polygonize(inner_lines))
            if inner_polys:
                geom = geom.difference(unary_union(inner_polys))

        if geom.is_empty:
            continue

        # Normalize Polygon -> MultiPolygon
        if isinstance(geom, Polygon):
            multi_poly = MultiPolygon([geom])
        elif isinstance(geom, MultiPolygon):
            multi_poly = geom
        else:
            # Extract only polygonal components if GeometryCollection
            polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
            if not polys:
                continue
            multi_poly = MultiPolygon(polys)

        parsed_districts.append({
            "osm_ref": rel["id"],
            "name": name.strip(),
            "wkt": multi_poly.wkt,
        })

    return parsed_districts


def import_districts() -> None:
    init_db()
    logger.info("Fetching Rabat & Salé administrative boundaries from Overpass...")
    ql = build_districts_query(admin_levels=("8", "9"))
    raw_data = query_overpass(ql)

    districts = _parse_osm_relations(raw_data.get("elements", []))
    logger.info("Parsed %d valid district polygons.", len(districts))

    if not districts:
        logger.warning("No districts found. Check bounding box or admin_level.")
        return

    with SessionLocal() as db:
        for item in districts:
            # ST_CollectionExtract(..., 3) guarantees only Polygon/MultiPolygon types remain after ST_MakeValid
            clean_geom = func.ST_Multi(
                func.ST_CollectionExtract(
                    func.ST_MakeValid(func.ST_GeomFromText(item["wkt"], 4326)),
                    3,
                )
            )

            stmt = (
                insert(District)
                .values(
                    osm_ref=item["osm_ref"],
                    name=item["name"],
                    geom=clean_geom,
                )
                .on_conflict_do_update(
                    index_elements=["osm_ref"],
                    set_={
                        "name": item["name"],
                        "geom": clean_geom,
                    },
                )
            )
            db.execute(stmt)

        db.commit()
    logger.info("Successfully upserted %d districts into PostgreSQL.", len(districts))


if __name__ == "__main__":
    import_districts()