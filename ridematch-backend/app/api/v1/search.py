from datetime import datetime
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.search import NearbyTripOut, RideMatchOut
from app.services.matching import find_matching_rides, find_nearby_starting_trips

router = APIRouter(prefix="/search", tags=["Search (F03 & F05)"])


@router.get(
    "/rides",
    response_model=list[RideMatchOut],
    summary="Find rides passing near pickup and drop-off in the right direction (F03)",
)
def search_rides(
    db: Annotated[Session, Depends(get_db)],
    pickup_lon: Annotated[float, Query(ge=-180, le=180, description="Pickup longitude")],
    pickup_lat: Annotated[float, Query(ge=-90, le=90, description="Pickup latitude")],
    dropoff_lon: Annotated[float, Query(ge=-180, le=180, description="Drop-off longitude")],
    dropoff_lat: Annotated[float, Query(ge=-90, le=90, description="Drop-off latitude")],
    radius_m: Annotated[float, Query(gt=0, le=5000, description="Max walking radius in meters")] = 500.0,
    depart_after: Annotated[datetime | None, Query(description="Earliest departure (ISO 8601)")] = None,
    depart_before: Annotated[datetime | None, Query(description="Latest departure (ISO 8601)")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[RideMatchOut]:
    if pickup_lon == dropoff_lon and pickup_lat == dropoff_lat:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Pickup and drop-off coordinates cannot be identical.",
        )

    if depart_after and depart_before and depart_after > depart_before:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="depart_after must be earlier than depart_before.",
        )

    return find_matching_rides(
        db=db,
        pickup_lon=pickup_lon,
        pickup_lat=pickup_lat,
        dropoff_lon=dropoff_lon,
        dropoff_lat=dropoff_lat,
        radius_m=radius_m,
        depart_after=depart_after,
        depart_before=depart_before,
        limit=limit,
    )


@router.get(
    "/nearby-trips",
    response_model=list[NearbyTripOut],
    summary="Radius search for trips starting near a coordinate (F05)",
)
def search_nearby_trips(
    db: Annotated[Session, Depends(get_db)],
    lon: Annotated[float, Query(ge=-180, le=180, description="User longitude")],
    lat: Annotated[float, Query(ge=-90, le=90, description="User latitude")],
    radius_m: Annotated[float, Query(gt=0, le=10000, description="Search radius in meters")] = 1000.0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[NearbyTripOut]:
    return find_nearby_starting_trips(
        db=db,
        lon=lon,
        lat=lat,
        radius_m=radius_m,
        limit=limit,
    )