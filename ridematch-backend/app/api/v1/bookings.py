from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.booking import Booking
from app.models.trip import Trip
from app.models.user import User
from app.schemas.booking import BookingCreate, BookingDetailOut, BookingOut

router = APIRouter(prefix="/bookings", tags=["Bookings (F07)"])

MAX_PICKUP_DROPOFF_RADIUS_M = 500.0


def _fetch_booking_out(db: Session, booking_id: int) -> BookingOut:
    """Helper to return a BookingOut with extracted pickup/dropoff lon/lat."""
    sql = text("""
        SELECT
            id,
            trip_id,
            passenger_id,
            ST_X(pickup)  AS pickup_lon,
            ST_Y(pickup)  AS pickup_lat,
            ST_X(dropoff) AS dropoff_lon,
            ST_Y(dropoff) AS dropoff_lat,
            status,
            created_at
        FROM bookings
        WHERE id = :booking_id
    """)
    row = db.execute(sql, {"booking_id": booking_id}).mappings().one()
    return BookingOut(**row)


@router.post(
    "",
    response_model=BookingOut,
    status_code=status.HTTP_201_CREATED,
    summary="Book a seat on a trip with row-level locking and spatial validation (F07)",
)
def create_booking(
    payload: BookingCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    radius_m: Annotated[float, Query(gt=0, le=5000)] = MAX_PICKUP_DROPOFF_RADIUS_M,
) -> BookingOut:
    if (
        payload.pickup.lon == payload.dropoff.lon
        and payload.pickup.lat == payload.dropoff.lat
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Pickup and drop-off points cannot be identical.",
        )

    # 1. Lock the trip row for the duration of this transaction (SELECT ... FOR UPDATE)
    trip = db.scalar(
        select(Trip)
        .where(Trip.id == payload.trip_id)
        .with_for_update()
    )
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trip not found.",
        )

    # 2. Business rule checks
    if trip.driver_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Drivers cannot book a seat on their own trip.",
        )

    now = datetime.now(timezone.utc)
    trip_departure = (
        trip.departure
        if trip.departure.tzinfo
        else trip.departure.replace(tzinfo=timezone.utc)
    )
    if trip_departure <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot book a trip that has already departed.",
        )

    if trip.seats <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No seats available on this trip.",
        )

    # 3. Spatial validation: pickup & dropoff must be within radius_m and in forward order
    spatial_check = text("""
        WITH pts AS (
            SELECT
                ST_SetSRID(ST_MakePoint(:p_lon, :p_lat), 4326) AS pickup_pt,
                ST_SetSRID(ST_MakePoint(:d_lon, :d_lat), 4326) AS dropoff_pt
        )
        SELECT
            ST_DWithin(t.route::geography, pts.pickup_pt::geography, :radius_m)  AS pickup_near,
            ST_DWithin(t.route::geography, pts.dropoff_pt::geography, :radius_m) AS dropoff_near,
            ST_LineLocatePoint(t.route, pts.pickup_pt) < ST_LineLocatePoint(t.route, pts.dropoff_pt) AS valid_order
        FROM trips t
        CROSS JOIN pts
        WHERE t.id = :trip_id
    """)
    check_row = db.execute(
        spatial_check,
        {
            "trip_id": trip.id,
            "p_lon": payload.pickup.lon,
            "p_lat": payload.pickup.lat,
            "d_lon": payload.dropoff.lon,
            "d_lat": payload.dropoff.lat,
            "radius_m": radius_m,
        },
    ).mappings().one()

    if not check_row["pickup_near"] or not check_row["dropoff_near"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Pickup and drop-off points must be within {int(radius_m)}m of the trip route.",
        )

    if not check_row["valid_order"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pickup point must come before drop-off point along the route.",
        )

    # 4. Insert booking & decrement available seats atomically
    booking = Booking(
        trip_id=trip.id,
        passenger_id=current_user.id,
        pickup=func.ST_SetSRID(
            func.ST_MakePoint(payload.pickup.lon, payload.pickup.lat), 4326
        ),
        dropoff=func.ST_SetSRID(
            func.ST_MakePoint(payload.dropoff.lon, payload.dropoff.lat), 4326
        ),
        status="confirmed",
    )

    trip.seats -= 1
    db.add(booking)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active booking for this trip.",
        )

    db.refresh(booking)
    return _fetch_booking_out(db, booking.id)


@router.get(
    "/mine",
    response_model=list[BookingDetailOut],
    summary="List all bookings made by the authenticated passenger",
)
def list_my_bookings(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[BookingDetailOut]:
    sql = text("""
        SELECT
            b.id,
            b.trip_id,
            b.passenger_id,
            ST_X(b.pickup)  AS pickup_lon,
            ST_Y(b.pickup)  AS pickup_lat,
            ST_X(b.dropoff) AS dropoff_lon,
            ST_Y(b.dropoff) AS dropoff_lat,
            b.status,
            b.created_at,
            t.origin_name,
            t.dest_name,
            t.departure,
            u.name AS driver_name
        FROM bookings b
        JOIN trips t ON t.id = b.trip_id
        JOIN users u ON u.id = t.driver_id
        WHERE b.passenger_id = :passenger_id
        ORDER BY t.departure DESC
    """)
    rows = db.execute(sql, {"passenger_id": current_user.id}).mappings().all()
    return [BookingDetailOut(**row) for row in rows]


@router.get(
    "/trip/{trip_id}",
    response_model=list[BookingOut],
    summary="List all bookings for a specific trip (driver/owner only)",
)
def list_trip_bookings(
    trip_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[BookingOut]:
    trip = db.get(Trip, trip_id)
    if not trip:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Trip not found.",
        )

    if trip.driver_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the trip driver can view passenger bookings.",
        )

    sql = text("""
        SELECT
            id,
            trip_id,
            passenger_id,
            ST_X(pickup)  AS pickup_lon,
            ST_Y(pickup)  AS pickup_lat,
            ST_X(dropoff) AS dropoff_lon,
            ST_Y(dropoff) AS dropoff_lat,
            status,
            created_at
        FROM bookings
        WHERE trip_id = :trip_id
        ORDER BY created_at ASC
    """)
    rows = db.execute(sql, {"trip_id": trip_id}).mappings().all()
    return [BookingOut(**row) for row in rows]


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingOut,
    summary="Cancel a booking and restore 1 seat to the trip (passenger only)",
)
def cancel_booking(
    booking_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> BookingOut:
    # Lock the booking row first
    booking = db.scalar(
        select(Booking)
        .where(Booking.id == booking_id)
        .with_for_update()
    )
    if not booking:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Booking not found.",
        )

    if booking.passenger_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only cancel your own bookings.",
        )

    if booking.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This booking is already cancelled.",
        )

    # Lock the parent trip row and restore the seat atomically
    trip = db.scalar(
        select(Trip)
        .where(Trip.id == booking.trip_id)
        .with_for_update()
    )
    booking.status = "cancelled"
    if trip:
        trip.seats += 1

    db.commit()
    return _fetch_booking_out(db, booking.id)