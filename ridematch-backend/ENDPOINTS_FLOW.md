# RideMatch GIS — End-to-End Endpoint Execution Flows (F01 – F07)

This document traces the full lifecycle of every non-auth endpoint in **RideMatch GIS**, from the incoming HTTP request through FastAPI dependencies, services, PostGIS SQL execution, and Pydantic/GeoJSON response serialization.

---

## Global Request Lifecycle (Shared Across Endpoints)

1. **Application Startup (`app/main.py` → `lifespan`)**
   * Calls `init_db()` in `app/db/session.py`.
   * Executes `CREATE EXTENSION IF NOT EXISTS postgis;`, runs `Base.metadata.create_all()`, and creates functional `GIST` indexes (`idx_trips_route_geog`, `idx_trips_start_geog`).
2. **Per-Request Database Session (`app/api/deps.py` → `get_db`)**
   * Opens a `SessionLocal()` connection from the SQLAlchemy pool and closes it in a `finally:` block after the response is sent.
3. **Authentication Guard (`app/api/deps.py` → `get_current_user`)** *(Used on write/private endpoints)*
   * Extracts the `Authorization: Bearer <token>` header via `oauth2_scheme`.
   * Calls `decode_access_token(token)` in `app/core/security.py`, extracts `sub` (`user_id`), and queries `db.get(User, user_id)`. Returns `401 Unauthorized` if invalid.

---

## 1. Trips & Routing (`app/api/v1/trips.py`)

### `GET /api/v1/trips/routing/preview` — Route Preview (Pre-Publish)
* **Auth required:** No
* **Execution Flow:**
  1. `preview_route()` validates query params (`origin_lon`, `origin_lat`, `dest_lon`, `dest_lat`) via FastAPI `Query` bounds (`[-180, 180]`, `[-90, 90]`).
  2. Calls `get_driving_route([(origin_lon, origin_lat), (dest_lon, dest_lat)])` in `app/services/routing.py`.
  3. **Inside `get_driving_route()`:**
     * Sends HTTP `GET` to OSRM (`/route/v1/driving/lon,lat;lon,lat?overview=full&geometries=geojson`).
     * *Fallback:* If OSRM times out or fails, computes straight-line distance via `_haversine_meters()` and estimates duration at `40 km/h`.
  4. Converts meters to `distance_km`, seconds to `duration_min`, wraps coordinates in `GeoJSONLineString`, and returns `RoutePreviewOut`.

---

### `POST /api/v1/trips` — Publish a Trip (`F02`)
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow:**
  1. **Validation (`app/schemas/trip.py` → `TripCreate`):**
     * `departure_must_be_future` checks `departure > now(UTC)`.
     * `check_route_input` verifies that either `(origin + destination)` OR `coordinates` (`>= 2` `[lon, lat]` pairs) was sent.
  2. **Route Resolution (`create_trip()`):**
     * If `payload.coordinates` is provided, uses it directly.
     * Otherwise, calls `get_driving_route()` (`app/services/routing.py`) to fetch road geometry from OSRM.
  3. **PostGIS Geometry & Distance Calculation:**
     * Serializes coordinates into a GeoJSON string and builds a PostGIS `LineString`: `func.ST_SetSRID(func.ST_GeomFromGeoJSON(geojson_str), 4326)`.
     * Executes `SELECT ST_Length(route::geography)` in PostgreSQL to measure true geodesic meters and converts to `distance_km`.
  4. **Pricing & Persistence:**
     * Uses `payload.price` if supplied, or calculates `round(distance_km * settings.DEFAULT_PRICE_PER_KM, 2)`.
     * Inserts `Trip` into PostgreSQL and commits (`db.commit()`).
  5. **Response Formatting:**
     * Queries `_base_trip_feature_query().where(Trip.id == trip.id)` (`ST_AsGeoJSON(route, 6)` + `ST_Length`) and passes the row to `_row_to_trip_feature()` → returns a GeoJSON `TripFeature` (`201 Created`).

---

### `GET /api/v1/trips` — Map of All Available Trips (`F01`)
* **Auth required:** No
* **Execution Flow:**
  1. `list_trips()` defaults `depart_after` to `datetime.now(timezone.utc)` if omitted.
  2. Builds SQLAlchemy query via `_base_trip_feature_query()`:
     * Joins `trips` with `users` on `driver_id`.
     * Selects `ST_AsGeoJSON(Trip.route, 6)` and `ST_Length(Trip.route::geography) / 1000.0`.
     * Filters `departure >= effective_after`, `seats >= min_seats`, and optional `departure <= depart_before`.
  3. Maps each database row through `_row_to_trip_feature()` and wraps the list in a GeoJSON `TripFeatureCollection`.

---

### `GET /api/v1/trips/mine` — Driver's Published Trips
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow:**
  1. `list_my_trips()` calls `_base_trip_feature_query().where(Trip.driver_id == current_user.id)` ordered by `departure DESC`.
  2. Formats rows via `_row_to_trip_feature()` and returns `TripFeatureCollection`.

---

### `GET /api/v1/trips/{trip_id}` — Single Trip Details
* **Auth required:** No
* **Execution Flow:**
  1. `get_trip()` runs `_base_trip_feature_query().where(Trip.id == trip_id)`.
  2. Raises `404 Not Found` if `row is None`; otherwise returns `TripFeature`.

---

### `DELETE /api/v1/trips/{trip_id}` — Delete a Trip
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow:**
  1. `delete_trip()` fetches `db.get(Trip, trip_id)` (`404` if missing).
  2. Checks `trip.driver_id != current_user.id` (`403 Forbidden` if not the owner).
  3. Deletes the trip (`CASCADE` removes associated bookings) and commits (`204 No Content`).

---

## 2. Spatial Search (`app/api/v1/search.py` → `app/services/matching.py`)

### `GET /api/v1/search/rides` — Ride Matching (`F03`)
* **Auth required:** No
* **Execution Flow:**
  1. **Guard Checks (`search_rides()`):**
     * Rejects identical pickup/dropoff coordinates (`422`).
     * Rejects `depart_after > depart_before` (`422`).
  2. **Service Call (`find_matching_rides()` in `app/services/matching.py`):**
     * Executes a 2-stage CTE PostGIS query:
       * **`pts` CTE:** Constructs `pickup_geom` and `dropoff_geom` (`SRID 4326`).
       * **`candidates` CTE:**
         * Filters `t.seats > 0` and time window.
         * Uses `ST_DWithin(t.route::geography, pickup_geom::geography, :radius_m)` and `ST_DWithin(t.route::geography, dropoff_geom::geography, :radius_m)` (leveraging `idx_trips_route_geog`).
         * Enforces travel direction: `ST_LineLocatePoint(t.route, pickup_geom) < ST_LineLocatePoint(t.route, dropoff_geom)`.
         * Computes `walk_to_pickup_m` and `walk_from_dropoff_m` via `ST_Distance(...::geography)`.
       * **Outer `SELECT`:**
         * Slices the exact sub-route ridden using `ST_LineSubstring(route, pickup_frac, dropoff_frac)` and computes `ride_distance_km` via `ST_Length(...::geography)`.
         * Snaps passenger points onto the driver's route using `ST_ClosestPoint(route, ...)`.
         * Orders by `(walk_to_pickup_m + walk_from_dropoff_m) ASC, departure ASC`.
  3. Parses JSON strings into `GeoJSONPoint` / `GeoJSONLineString` and returns `list[RideMatchOut]`.

---

### `GET /api/v1/search/nearby-trips` — Radius Search (`F05`)
* **Auth required:** No
* **Execution Flow:**
  1. `search_nearby_trips()` calls `find_nearby_starting_trips()` in `app/services/matching.py`.
  2. **PostGIS Query:**
     * Creates `user_pt` (`SRID 4326` cast to `::geography`).
     * Filters `t.seats > 0`, `t.departure >= now`, and `ST_DWithin(ST_StartPoint(t.route)::geography, user_pt.geog, :radius_m)` (hits `idx_trips_start_geog`).
     * Orders by `ST_Distance(ST_StartPoint(t.route)::geography, user_pt.geog) ASC`.
  3. Returns `list[NearbyTripOut]`.

---

## 3. Meeting Points & Districts (`app/api/v1/meeting_points.py`)

### `GET /api/v1/meeting-points` — All Meeting Points
* **Auth required:** No
* **Execution Flow:**
  1. `list_meeting_points()` runs `SELECT id, name, category, ST_AsGeoJSON(geom, 6)` with optional `WHERE category = :category`.
  2. Returns a GeoJSON `FeatureCollection` of `Point` features.

---

### `GET /api/v1/meeting-points/nearest` — K-Nearest Meeting Points (`F04`)
* **Auth required:** No
* **Execution Flow:**
  1. `get_nearest_meeting_points()` executes a two-step spatial query:
     * **`knn_candidates` CTE:** Uses the GiST index KNN operator `ORDER BY mp.geom <-> target.pt LIMIT :candidate_limit` (over-fetching `max(limit * 3, 15)` planar candidates for speed) while calculating exact spherical `ST_Distance(mp.geom::geography, target.pt::geography)`.
     * **Outer `SELECT`:** Re-sorts those candidates by exact geodesic `distance_m ASC` and slices `LIMIT :limit`.
  2. Returns `list[MeetingPointOut]`.

---

### `GET /api/v1/districts` — Simplified District Polygons
* **Auth required:** No
* **Execution Flow:**
  1. `list_districts()` runs `ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, :tolerance), 6)` to reduce polygon vertex payload size without breaking shared borders.
  2. Returns a GeoJSON `FeatureCollection` of `MultiPolygon` features.

---

### `GET /api/v1/districts/at-point` — Reverse Geocode Coordinate to District
* **Auth required:** No
* **Execution Flow:**
  1. `get_district_at_point()` executes `SELECT id, name, osm_ref FROM districts WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) LIMIT 1`.
  2. Raises `404` if outside Rabat/Salé polygons; otherwise returns district metadata.

---

## 4. Seat Bookings (`app/api/v1/bookings.py`)

### `POST /api/v1/bookings` — Reserve a Seat (`F07`)
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow (Single Atomic Transaction):**
  1. `create_booking()` rejects identical pickup/dropoff points (`422`).
  2. **Pessimistic Row Lock:** Executes `SELECT ... FROM trips WHERE id = :trip_id FOR UPDATE` (`with_for_update()`), blocking concurrent transactions from modifying the same trip until commit/rollback.
  3. **Business Validation:**
     * Trip exists (`404`).
     * `trip.driver_id != current_user.id` (`400`).
     * `trip.departure > now(UTC)` (`400`).
     * `trip.seats > 0` (`409 Conflict` if full).
  4. **Spatial Validation Query:**
     * Checks `ST_DWithin(route::geography, pickup::geography, 500)`, `ST_DWithin(route::geography, dropoff::geography, 500)`, and `ST_LineLocatePoint(route, pickup) < ST_LineLocatePoint(route, dropoff)`. Raises `400` if invalid.
  5. **Atomic Write:**
     * Decrements `trip.seats -= 1`, inserts `Booking(status="confirmed")`, and calls `db.commit()`.
     * *Duplicate Guard:* Catches `IntegrityError` from the partial unique index `idx_bookings_unique_active` and returns `409 Conflict`.
  6. Calls `_fetch_booking_out(db, booking.id)` (`ST_X` / `ST_Y` extraction) and returns `BookingOut` (`201 Created`).

---

### `GET /api/v1/bookings/mine` — Passenger's Bookings
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow:**
  1. `list_my_bookings()` joins `bookings` → `trips` → `users` (driver) filtered by `b.passenger_id = :passenger_id`, extracting `ST_X`/`ST_Y` for pickup and dropoff.
  2. Returns `list[BookingDetailOut]`.

---

### `GET /api/v1/bookings/trip/{trip_id}` — Passengers on a Driver's Trip
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow:**
  1. `list_trip_bookings()` verifies `trip` exists (`404`) and `trip.driver_id == current_user.id` (`403` otherwise).
  2. Queries `bookings WHERE trip_id = :trip_id` and returns `list[BookingOut]`.

---

### `POST /api/v1/bookings/{booking_id}/cancel` — Cancel Booking & Restore Seat
* **Auth required:** Yes (`get_current_user`)
* **Execution Flow (Single Atomic Transaction):**
  1. `cancel_booking()` locks the booking row (`SELECT ... FROM bookings WHERE id = :booking_id FOR UPDATE`).
  2. Verifies ownership (`booking.passenger_id == current_user.id` → `403`) and ensures `booking.status != "cancelled"` (`409`).
  3. Locks the parent `Trip` row (`with_for_update()`), sets `booking.status = "cancelled"`, increments `trip.seats += 1`, and commits.
  4. Calls `_fetch_booking_out()` and returns the updated `BookingOut`.

---

## 5. Demand Statistics (`app/api/v1/stats.py`)

### `GET /api/v1/stats/summary` — Platform KPIs (`F06`)
* **Auth required:** No
* **Execution Flow:**
  1. `get_stats_summary()` runs a single aggregate query with a `trip_metrics` CTE calculating `total_trips`, `upcoming_trips` (`FILTER (WHERE departure >= NOW())`), `avg_distance_km`, and `avg_price_per_km`, alongside `total_users` and `confirmed_bookings`.
  2. Returns JSON summary dictionary.

---

### `GET /api/v1/stats/trips-by-district` — District Departure Choropleth (`F06`)
* **Auth required:** No
* **Execution Flow:**
  1. `get_trips_by_district()` executes a spatial `LEFT JOIN` between `districts` and `trips` using `ST_Intersects(d.geom, ST_StartPoint(t.route))`.
  2. Groups by district to count `trip_count` and sum `available_seats`, serializing simplified geometry via `ST_AsGeoJSON(ST_SimplifyPreserveTopology(d.geom, 0.0002), 6)`.
  3. Returns a GeoJSON `FeatureCollection`.

---

### `GET /api/v1/stats/popular-departures` — DBSCAN Departure Hotspots (`F06`)
* **Auth required:** No
* **Execution Flow:**
  1. `get_popular_departure_clusters()` projects trip start points from `EPSG:4326` (degrees) to **UTM Zone 29N (`EPSG:32629`, meters)** via `ST_Transform`.
  2. Runs `ST_ClusterDBSCAN(..., eps := :eps_m, minpoints := :min_points) OVER ()` window function to assign `cluster_id`s.
  3. Filters out noise (`WHERE cluster_id IS NOT NULL`), computes the centroid of each cluster (`ST_Centroid(ST_Collect(...))`), transforms back to `EPSG:4326`, and returns a GeoJSON `FeatureCollection` of cluster centers.

---

### `GET /api/v1/stats/departures-heatmap` — Heatmap Coordinates (`F06`)
* **Auth required:** No
* **Execution Flow:**
  1. `get_departures_heatmap()` rounds `ST_Y(ST_StartPoint(route))` (`lat`) and `ST_X(ST_StartPoint(route))` (`lon`) to 5 decimal places, groups by `(lat, lon)` to count density `weight`, and returns `[[lat, lon, weight], ...]` formatted for `Leaflet.heat`.