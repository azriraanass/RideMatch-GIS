import logging
import time
from typing import Any
import httpx

logger = logging.getLogger(__name__)

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

# Bounding box covering Rabat, Salé, and Témara: (south, west, north, east)
RABAT_SALE_BBOX = (33.88, -6.96, 34.12, -6.68)


class OverpassError(Exception):
    """Raised when all Overpass endpoints fail to return valid data."""


def query_overpass(
    ql_query: str,
    timeout: float = 60.0,
    max_retries_per_endpoint: int = 2,
) -> dict[str, Any]:
    """
    Execute an Overpass QL query against primary and mirror endpoints.
    Returns the parsed JSON response containing 'elements'.
    """
    last_error: Exception | None = None

    with httpx.Client(
        timeout=httpx.Timeout(timeout, connect=10.0),
        headers={"User-Agent": "RideMatch-GIS/1.0 (educational-gis-project)"},
    ) as client:
        for endpoint in OVERPASS_ENDPOINTS:
            for attempt in range(1, max_retries_per_endpoint + 1):
                try:
                    logger.info(
                        "Querying Overpass (%s, attempt %d/%d)...",
                        endpoint,
                        attempt,
                        max_retries_per_endpoint,
                    )
                    response = client.post(endpoint, data={"data": ql_query})

                    # 429 Too Many Requests or 504 Gateway Timeout -> back off and retry
                    if response.status_code in (429, 502, 503, 504):
                        wait_sec = 2 * attempt
                        logger.warning(
                            "Overpass returned %d from %s. Waiting %ds...",
                            response.status_code,
                            endpoint,
                            wait_sec,
                        )
                        time.sleep(wait_sec)
                        continue

                    response.raise_for_status()
                    data = response.json()

                    if "elements" not in data:
                        raise OverpassError(f"Malformed Overpass response from {endpoint}")

                    return data

                except (httpx.HTTPError, ValueError, OverpassError) as exc:
                    last_error = exc
                    logger.warning("Overpass error on %s: %s", endpoint, exc)
                    time.sleep(1.5 * attempt)

    raise OverpassError(f"All Overpass endpoints failed. Last error: {last_error}")


def build_districts_query(
    bbox: tuple[float, float, float, float] = RABAT_SALE_BBOX,
    admin_levels: tuple[str, ...] = ("8", "9"),
) -> str:
    """Build Overpass QL to fetch administrative boundaries (arrondissements/communes)."""
    s, w, n, e = bbox
    levels_regex = "|".join(admin_levels)
    return f"""
    [out:json][timeout:45];
    (
      relation["boundary"="administrative"]["admin_level"~"^({levels_regex})$"]({s},{w},{n},{e});
    );
    out body;
    >;
    out skel qt;
    """


def build_meeting_points_query(
    bbox: tuple[float, float, float, float] = RABAT_SALE_BBOX,
) -> str:
    """
    Build Overpass QL to fetch tram stops, train stations, universities, and squares.
    Uses 'out center' so polygon ways/relations include a center lat/lon.
    """
    s, w, n, e = bbox
    return f"""
    [out:json][timeout:45];
    (
      node["railway"="tram_stop"]({s},{w},{n},{e});
      node["railway"="station"]({s},{w},{n},{e});
      way["railway"="station"]({s},{w},{n},{e});
      node["amenity"="university"]({s},{w},{n},{e});
      way["amenity"="university"]({s},{w},{n},{e});
      relation["amenity"="university"]({s},{w},{n},{e});
      node["place"="square"]({s},{w},{n},{e});
      way["place"="square"]({s},{w},{n},{e});
    );
    out center;
    """