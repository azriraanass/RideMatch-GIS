import logging
import math
from dataclasses import dataclass
import httpx
from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class RouteResult:
    coordinates: list[list[float]]  # [[lon, lat], ...]
    distance_m: float
    duration_s: float
    is_fallback: bool = False


def _haversine_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 points."""
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def get_driving_route(
    waypoints: list[tuple[float, float]],
    timeout: float = 8.0,
) -> RouteResult:
    """
    Fetch a driving route from OSRM given waypoints as [(lon, lat), ...].
    Falls back to a straight line if OSRM is unreachable or returns no route.
    """
    if len(waypoints) < 2:
        raise ValueError("At least 2 waypoints (origin and destination) are required.")

    # OSRM expects "lon,lat;lon,lat"
    coords_str = ";".join(f"{lon},{lat}" for lon, lat in waypoints)
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords_str}"
    params = {
        "overview": "full",
        "geometries": "geojson",
    }

    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        if data.get("code") == "Ok" and data.get("routes"):
            best_route = data["routes"][0]
            geometry = best_route["geometry"]
            return RouteResult(
                coordinates=geometry["coordinates"],  # [[lon, lat], ...]
                distance_m=float(best_route["distance"]),
                duration_s=float(best_route["duration"]),
                is_fallback=False,
            )

        logger.warning("OSRM returned non-Ok response: %s", data.get("code"))

    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("OSRM unreachable (%s). Falling back to straight line.", exc)

    # Fallback: straight-line segments between waypoints (estimated at 40 km/h urban speed)
    fallback_coords = [[lon, lat] for lon, lat in waypoints]
    total_dist_m = sum(
        _haversine_meters(waypoints[i][0], waypoints[i][1], waypoints[i + 1][0], waypoints[i + 1][1])
        for i in range(len(waypoints) - 1)
    )
    estimated_duration_s = total_dist_m / (40_000 / 3600)

    return RouteResult(
        coordinates=fallback_coords,
        distance_m=round(total_dist_m, 2),
        duration_s=round(estimated_duration_s, 1),
        is_fallback=True,
    )