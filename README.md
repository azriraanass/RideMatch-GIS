<<<<<<< HEAD
# 🚗 RideMatch GIS – Step-by-Step Backend Development Roadmap

This guide breaks down the **RideMatch GIS** backend (FastAPI + PostgreSQL/PostGIS + OpenStreetMap + OSRM) into sequential, manageable phases. Every step maps to a feature (`F01`–`F08`) and includes **exact search terms** so you know what to look up when coding.

**The idea in two lines:** a driver publishes a trip whose route is a **LineString**. A passenger gives a pickup point and a drop-off point, and the backend returns the trips whose route passes within a few hundred meters of both points, in the right direction.

---

## 🧩 Feature Map

| Code | Feature | Suggested endpoint | Main PostGIS functions |
|------|---------|--------------------|------------------------|
| `F01` | Map of trips | `GET /api/v1/trips` | `ST_AsGeoJSON`, `ST_Length` |
| `F02` | Publish a trip (driver) | `POST /api/v1/trips` | `ST_GeomFromGeoJSON`, `ST_Length`, `ST_StartPoint`, `ST_EndPoint` |
| `F03` | Find a ride (passenger) | `GET /api/v1/search/rides` | `ST_DWithin`, `ST_LineLocatePoint`, `ST_LineSubstring` |
| `F04` | Walking distance & meeting point | `GET /api/v1/meeting-points/nearest` | `ST_Distance`, `ST_ClosestPoint`, `<->` (KNN) |
| `F05` | Radius search (trips starting near me) | `GET /api/v1/search/nearby-trips` | `ST_DWithin`, `ST_StartPoint` |
| `F06` | Demand statistics | `GET /api/v1/stats/...` | `ST_Intersects`, `ST_ClusterDBSCAN`, `ST_Transform` |
| `F07` | Booking a seat | `POST /api/v1/bookings` | `ST_DWithin` (validation), SQL transactions |
| `F08` | Client account | `POST /api/v1/auth/register`, `/login` | – |

---

## 🏗️ Recommended Project Structure

Before starting, organize your project repository cleanly:

```text
RideMatch-GIS/
├── docker-compose.yml
├── .env                              # POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, JWT_SECRET
├── .gitignore
│
├── database/                         # ALL .sql files (mounted into initdb.d)
│   ├── 01-schema.sql
│   ├── 02-indexes.sql
│   └── 03-views.sql                  # optional: statistics views
│
├── ridematch-backend/
│   ├── Dockerfile                    # python:3.12-slim + uv
│   ├── .dockerignore
│   ├── .env                          # only for running outside Docker (localhost:5433)
│   ├── requirements.txt
│   │
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                   # FastAPI entry point, CORS, lifespan, /health
│   │   │
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py             # Environment variables (.env)
│   │   │   └── security.py           # JWT tokens, password hashing
│   │   │
│   │   ├── db/
│   │   │   ├── __init__.py
│   │   │   ├── session.py            # PostgreSQL + PostGIS connection
│   │   │   └── base.py               # SQLAlchemy declarative base
│   │   │
│   │   ├── models/                   # SQLAlchemy + GeoAlchemy2 (map to the SQL tables)
│   │   │   ├── __init__.py
│   │   │   ├── user.py
│   │   │   ├── trip.py
│   │   │   ├── booking.py
│   │   │   ├── district.py
│   │   │   └── meeting_point.py
│   │   │
│   │   ├── schemas/                  # Pydantic models & GeoJSON schemas
│   │   │   ├── __init__.py
│   │   │   ├── user.py
│   │   │   ├── trip.py
│   │   │   ├── booking.py
│   │   │   └── search.py
│   │   │
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── deps.py               # get_db, get_current_user
│   │   │   └── v1/
│   │   │       ├── __init__.py
│   │   │       ├── auth.py           # F08  Register / Login
│   │   │       ├── trips.py          # F01, F02  Map & publish a trip
│   │   │       ├── search.py         # F03, F05  Ride matching & radius search
│   │   │       ├── meeting_points.py # F04  Nearest meeting points
│   │   │       ├── bookings.py       # F07  Booking & cancellation
│   │   │       └── stats.py          # F06  Demand statistics
│   │   │
│   │   └── services/                 # Overpass ETL, routing, matching logic
│   │       ├── __init__.py
│   │       ├── overpass.py           # Overpass API client
│   │       ├── routing.py            # OSRM client (route between two points)
│   │       └── matching.py           # SQL of the ride-matching query
│   │
│   ├── scripts/
│   │   ├── __init__.py
│   │   ├── import_districts.py       # Rabat & Salé boundaries from OSM
│   │   ├── import_meeting_points.py  # Tram stops, stations, universities, squares
│   │   └── seed_trips.py             # Fake users + trips for demos
│   │
│   └── tests/
│       ├── __init__.py
│       ├── test_auth.py
│       ├── test_search.py
│       └── test_bookings.py
│
└── ridematch-frontend/               # Vue 3 + Vite + Leaflet (add later)
```

---

## Phase 1: Environment, Docker, PostgreSQL & PostGIS Setup

### 🎯 Goal
Run FastAPI and a spatial PostgreSQL database in Docker, with Python living only inside the container.

### 🛠️ Tasks
1. Create `docker-compose.yml` with two services:
   - `db`: image `postgis/postgis:16-3.4`, volume for data, `./database` mounted on `/docker-entrypoint-initdb.d`, and a `healthcheck` (`pg_isready`).
   - `backend`: built from `ridematch-backend/`, `depends_on` the healthy `db`, source code mounted as a volume, started with `uvicorn --reload`.
2. Map the database to host port **5433** (another PostGIS container may already use 5432) and keep credentials in the root `.env`.
3. Write the `Dockerfile` (`python:3.12-slim` + `uv`) and `requirements.txt`: `fastapi`, `uvicorn`, `sqlalchemy`, `psycopg2-binary`, `geoalchemy2`, `pydantic-settings`, `pyjwt`, `bcrypt`, `httpx`, `shapely`, `pytest`.
4. Run every command through Docker (`docker compose exec backend ...`), no virtual environment on the host.
5. Enable PostGIS in `01-schema.sql` and check the version:
   ```sql
   CREATE EXTENSION IF NOT EXISTS postgis;
   SELECT PostGIS_Full_Version();
   ```
6. Write `core/config.py` and `db/session.py`, then add a `/health` endpoint that runs `SELECT PostGIS_Version()`.
7. Register the database in pgAdmin (host `host.docker.internal`, port `5433` when pgAdmin runs in a container).

### 🔍 What to Search For
- `"docker-compose postgis image healthcheck pg_isready"`
- `"docker-entrypoint-initdb.d runs only once"` *(init scripts run only when the volume is empty. To replay them: `docker compose down -v`.)*
- `"uv pip install in Dockerfile python slim"`
- `"FastAPI SQLAlchemy PostgreSQL project structure"`
- `"Understanding SRID 4326 vs PostGIS geography type"` *(Crucial: SRID 4326 is the GPS Lat/Lon standard used by Leaflet and OpenStreetMap, and `::geography` gives distances in meters.)*

### ✅ Done When
`docker compose up` starts both containers, `GET /health` returns the PostGIS version, and pgAdmin connects to the database.

---

## Phase 2: Spatial Database Modeling

### 🎯 Goal
Design relational + spatial tables for Users, Districts, Meeting Points, Trips (with a route line) and Bookings.

### 🛠️ Tasks
1. **Users Table:** `id`, `name`, `email` (unique, lowercase), `hashed_password`, `created_at`.
2. **Districts Table:** `id`, `name`, `osm_ref` (unique), `geom` (`MULTIPOLYGON`, 4326).
3. **Meeting Points Table:** `id`, `name`, `osm_ref` (unique), `category` (`tram_stop`, `train_station`, `university`, `square`), `geom` (`POINT`, 4326).
4. **Trips Table:** `id`, `driver_id`, `origin_name`, `dest_name`, `departure` (`TIMESTAMPTZ`), `seats` (seats still available, `CHECK seats >= 0`), `price`, `route` (`LINESTRING`, 4326).
5. **Bookings Table:** `id`, `trip_id`, `passenger_id`, `pickup` (`POINT`), `dropoff` (`POINT`), `status` (`confirmed`, `cancelled`), `created_at`.
6. Add a **partial unique index** so a passenger has only one active booking per trip: `UNIQUE (trip_id, passenger_id) WHERE status <> 'cancelled'`.
7. Add **spatial indexes (`GIST`)** on every geometry column, plus one on the geography cast of the route, since your searches will use meters:
   ```sql
   CREATE INDEX idx_trips_route      ON trips USING GIST (route);
   CREATE INDEX idx_trips_route_geog ON trips USING GIST ((route::geography));
   ```
8. Add normal indexes on `trips(departure)`, `trips(driver_id)` and `bookings(passenger_id)`.
9. Map the tables in `models/` with GeoAlchemy2 (`Geometry('LINESTRING', srid=4326)`).

### 🔍 What to Search For
- `"PostGIS LineString geometry type"`
- `"GeoAlchemy2 Geometry column Point Polygon LineString SRID 4326"`
- `"PostGIS GIST index on geography cast expression"`
- `"PostgreSQL partial unique index WHERE"`
- `"PostgreSQL TIMESTAMPTZ timezone Africa/Casablanca"`

### ✅ Done When
All tables exist after a fresh `docker compose up`, and `\d trips` in pgAdmin shows the `LINESTRING` column and both indexes.

---

## Phase 3: GIS Data Acquisition & Seeding (Rabat & Salé)

### 🎯 Goal
Populate the database with real reference data from **OpenStreetMap** and realistic demo trips, without QGIS.

### 🛠️ Tasks
1. Write `services/overpass.py`: send a query to the Overpass API with a timeout, retries and a mirror endpoint as backup.
2. Write `scripts/import_districts.py`:
   - Query administrative boundaries (`boundary=administrative`) inside a bounding box covering Rabat and Salé.
   - Check the right `admin_level` for the arrondissements on overpass-turbo.eu first (try 8, 9 or 10).
   - Assemble the member ways of each relation into a polygon with Shapely (`polygonize`), then insert with `ST_MakeValid` and `ST_Multi`. Use `INSERT ... ON CONFLICT (osm_ref)` so the script can run many times.
3. Write `scripts/import_meeting_points.py`: tram stops (`railway=tram_stop`), stations (`railway=station`), universities (`amenity=university`) and squares (`place=square`). For ways, ask Overpass for `out center`.
4. Write `services/routing.py`: call OSRM (`/route/v1/driving/lon,lat;lon,lat?overview=full&geometries=geojson`) and return coordinates, distance and duration. Fall back to a straight line if OSRM is unreachable.
5. Write `scripts/seed_trips.py`:
   - About 20 fake users (hash one password once and reuse it).
   - About 200 trips between realistic pairs: Salé, Témara, Hay Riad → Agdal, universities, train stations.
   - Morning and evening commute times over the next 7 days.
   - Request each route once and reuse it reversed for the return trip (the OSRM demo server is for light use, about 1 request per second).
6. Verify in pgAdmin: row counts, `ST_AsText(route)`, and coordinates around `lon ≈ -6.8`, `lat ≈ 34.0`.

### 🔍 What to Search For
- `"Overpass API query bounding box admin_level boundary administrative"`
- `"Overpass API out center ways"`
- `"Shapely polygonize ways to polygon OSM relation"`
- `"PostGIS ST_MakeValid ST_Multi ST_CollectionExtract"`
- `"OSRM route service geojson geometries Python"`
- `"PostgreSQL INSERT ON CONFLICT DO UPDATE upsert"`
- `"Shapely Point from longitude latitude"` *(Watch out: PostGIS, Shapely, GeoJSON and OSRM use `(longitude, latitude)`, whereas Leaflet uses `[latitude, longitude]`!)*

### ✅ Done When
`districts`, `meeting_points`, `users` and `trips` contain data, and a trip route drawn from `ST_AsGeoJSON` lands on the Rabat–Salé roads.

---

## Phase 4: Authentication (`F08`)

### 🎯 Goal
Let a client register and log in. Every client can be both a driver and a passenger, so one role is enough.

### 🛠️ Tasks
1. Build `POST /api/v1/auth/register` (JSON body, `409` if the email already exists) and `POST /api/v1/auth/login` returning a JWT access token.
2. Use `OAuth2PasswordRequestForm` for login so the **Authorize** button of Swagger UI works.
3. Hash passwords with `bcrypt` (keep passwords under 72 bytes) and store the lowercase email.
4. Create the dependency `get_current_user` in `api/deps.py`: decode the token (with expiration), load the user, return `401` otherwise.
5. Add `GET /api/v1/auth/me`.
6. Plan the ownership rules now: only the driver can delete a trip, only the passenger can cancel their booking.

### 🔍 What to Search For
- `"FastAPI OAuth2PasswordBearer JWT authentication tutorial"`
- `"PyJWT encode decode expiration"`
- `"bcrypt Python hashpw checkpw"`
- `"passlib bcrypt compatibility error"` *(common issue with recent bcrypt versions, so using `bcrypt` directly is simpler.)*
- `"FastAPI dependency injection get_current_user"`

### ✅ Done When
You can register, log in, click **Authorize** in Swagger, and `GET /auth/me` returns your user.

---

## Phase 5: Trip Map & Publishing (`F01` & `F02`)

### 🎯 Goal
Serve trips as valid **GeoJSON** so Leaflet can draw the route lines, and let a driver publish a trip.

### 🛠️ Tasks
1. **F01 (Map of trips):** create `GET /api/v1/trips` returning a GeoJSON `FeatureCollection` where each feature is a route `LineString` with properties: `id`, `driver_name`, `origin_name`, `dest_name`, `departure`, `seats`, `price`, `distance_km`.
   - Filters: departure window, minimum seats, limit. By default return only future trips.
2. Add `GET /api/v1/trips/{id}` and `GET /api/v1/trips/mine`.
3. Add `GET /api/v1/routing/preview` (calls OSRM) so the frontend can show a route before publishing.
4. **F02 (Publish a trip):** create `POST /api/v1/trips`:
   - Accept either a list of `[lon, lat]` points or `origin` + `destination` (the backend then calls OSRM).
   - Build the line with `ST_GeomFromGeoJSON`.
   - Compute the distance with `ST_Length(route::geography)`.
   - If no price is sent, suggest `distance_km × price_per_km`.
   - Reject departures in the past.
5. Add `DELETE /api/v1/trips/{id}` (owner only).
6. Validate with Pydantic: longitude between `-180` and `180`, latitude between `-90` and `90`, at least 2 points, seats between 1 and 8.

### 🔍 What to Search For
- `"PostGIS ST_AsGeoJSON FastAPI FeatureCollection"`
- `"PostGIS ST_GeomFromGeoJSON LineString insert"`
- `"PostGIS ST_Length geography meters"`
- `"SQLAlchemy text() query parameters PostGIS"`
- `"Pydantic v2 model_validator"`
- `"OSRM geojson coordinates order lon lat"`

### ✅ Done When
A logged-in user publishes a trip in Swagger, and `GET /trips` returns it with a `LineString` that you can paste into geojson.io.

---

## Phase 6: Ride Matching (`F03`) – the core of the project

### 🎯 Goal
Given a pickup and a drop-off point, return the trips whose route passes close to both points, in the right direction, ranked by walking distance.

### 🛠️ Tasks
1. Create `GET /api/v1/search/rides` with `pickup_lon`, `pickup_lat`, `dropoff_lon`, `dropoff_lat`, `radius_m` (default 500), `depart_after`, `depart_before`.
2. Filter candidates: seats left, time window, and both points within `radius_m` of the route.
3. Check the direction: the pickup must come **before** the drop-off along the route.
   ```sql
   WHERE ST_DWithin(t.route::geography, pickup::geography,  500)
     AND ST_DWithin(t.route::geography, dropoff::geography, 500)
     AND ST_LineLocatePoint(t.route, pickup) < ST_LineLocatePoint(t.route, dropoff)
   ```
4. Enrich each result:
   - `walk_to_pickup_m` and `walk_from_dropoff_m` with `ST_Distance(route::geography, point::geography)`.
   - The part of the route actually ridden with `ST_LineSubstring`, and its length with `ST_Length`.
   - The pickup and drop-off points snapped on the route with `ST_ClosestPoint`.
5. Rank by `walk_to_pickup_m + walk_from_dropoff_m`, then by departure time.
6. Keep the SQL in `services/matching.py`.
7. Test edge cases: no result, drop-off before pickup, same point twice, full trips, very large radius.
8. Run `EXPLAIN ANALYZE` and check that the `GIST` index on `route::geography` is used.

### 🔍 What to Search For
- `"PostGIS ST_LineLocatePoint example"`
- `"PostGIS ST_LineSubstring example"`
- `"PostGIS ST_ClosestPoint point on line"`
- `"PostGIS find points near a line ST_DWithin geography"`
- `"PostgreSQL EXPLAIN ANALYZE GIST index scan"`
- `"PostgreSQL ORDER BY alias expression error"` *(an alias from the SELECT cannot be used inside an expression in ORDER BY. Use a CTE or repeat the expression.)*

### ✅ Done When
A search from a point in Salé to a point in Agdal returns the trips going that way, sorted by walking distance, and returns nothing for the opposite direction.

---

## Phase 7: Meeting Points & Radius Search (`F04` & `F05`)

### 🎯 Goal
Help a passenger find the nearest meeting point and the trips that start around them.

### 🛠️ Tasks
1. Create `GET /api/v1/meeting-points` (GeoJSON, optional `category` filter).
2. **F04:** create `GET /api/v1/meeting-points/nearest?lon=...&lat=...&limit=3`:
   - Order candidates with the KNN operator `geom <-> point`.
   - Return the exact distance in meters with `ST_Distance(...::geography)`.
3. **F05:** create `GET /api/v1/search/nearby-trips?lon=...&lat=...&radius_m=1000` using `ST_DWithin(ST_StartPoint(route)::geography, point::geography, radius)`, sorted by distance to the start.
4. Create `GET /api/v1/districts` (GeoJSON, simplified) and `GET /api/v1/districts/at-point` (`ST_Intersects`).

### 🔍 What to Search For
- `"PostGIS KNN nearest neighbor <-> operator ORDER BY LIMIT"`
- `"PostGIS ST_DWithin vs ST_Distance performance"`
- `"PostGIS ST_StartPoint ST_EndPoint"`
- `"PostGIS point in polygon ST_Intersects ST_Contains"`

### ✅ Done When
Clicking any coordinate returns the 3 nearest meeting points with distances, and the radius search returns only trips starting within the chosen distance.

---

## Phase 8: Booking (`F07`)

### 🎯 Goal
Let a passenger book a seat safely, even when two people book the last seat at the same time.

### 🛠️ Tasks
1. Create `POST /api/v1/bookings` with `trip_id`, `pickup` and `dropoff` (lon/lat).
2. Do everything in **one transaction**:
   - Lock the trip row with `SELECT ... FOR UPDATE`.
   - Re-check that pickup and drop-off are close to the route and in the right order (same conditions as Phase 6).
   - Check that seats > 0, the departure is in the future, and the passenger is not the driver.
   - Insert the booking and decrement `trips.seats`.
3. Return `409` when the passenger already has an active booking (the partial unique index raises the error) or when the trip is full.
4. Create `GET /api/v1/bookings/mine`, `GET /api/v1/bookings/trip/{trip_id}` (driver only) and `POST /api/v1/bookings/{id}/cancel` (restores the seat).
5. Test concurrency: two simultaneous requests for the last seat, only one must succeed.

### 🔍 What to Search For
- `"PostgreSQL SELECT FOR UPDATE row lock"`
- `"SQLAlchemy session transaction commit rollback"`
- `"PostgreSQL CHECK constraint seats >= 0"`
- `"FastAPI HTTPException 409 conflict"`
- `"psycopg2 UniqueViolation catch"`

### ✅ Done When
Booking the last seat works once and fails the second time, and cancelling a booking gives the seat back.

---

## Phase 9: Demand Statistics (`F06`)

### 🎯 Goal
Provide indicators about where trips start and which areas are the most active.

### 🛠️ Tasks
1. Create `GET /api/v1/stats/summary`: number of users, trips, upcoming trips, confirmed bookings, average distance, average price per km.
2. Create `GET /api/v1/stats/trips-by-district`: count trips by departure district with a spatial join `ST_Intersects(district.geom, ST_StartPoint(route))`. Return GeoJSON so the frontend can draw a choropleth.
3. Create `GET /api/v1/stats/popular-departures`:
   - Project start points to a metric system (`EPSG:32629`) with `ST_Transform`.
   - Cluster them with `ST_ClusterDBSCAN` (for example `eps` = 800 m, `minpoints` = 3).
   - Return each cluster's center (back in 4326) and number of trips.
4. Create `GET /api/v1/stats/departures-heatmap` returning `[lat, lon, weight]` points for Leaflet.heat.
5. Optionally move the heavy queries into SQL views (`03-views.sql`).

### 🔍 What to Search For
- `"PostGIS ST_ClusterDBSCAN example eps minpoints"`
- `"PostGIS ST_Transform EPSG 32629 Morocco UTM"`
- `"PostGIS ST_Centroid ST_Collect cluster center"`
- `"PostgreSQL LEFT JOIN COUNT GROUP BY spatial join"`
- `"Leaflet.heat data format lat lng intensity"`

### ✅ Done When
The statistics endpoints return sensible numbers for the seeded data, and the cluster centers fall on the main departure areas (Salé, Témara, Hay Riad).

---

## Phase 10: Optimization, CORS & API Testing

### 🎯 Goal
Make sure the backend talks smoothly with Vue, answers fast, and is tested before the frontend integration.

### 🛠️ Tasks
1. **CORS:** configure `CORSMiddleware` in `main.py` for your Vue dev server (`http://localhost:5173`).
2. **Lighter payloads:** use `ST_SimplifyPreserveTopology` for district polygons and limit decimals with `ST_AsGeoJSON(geom, 6)`.
3. **Performance:** run `EXPLAIN ANALYZE` on the search queries, confirm the `GIST` indexes are used, and use a connection pool.
4. **Automated tests** with `pytest` and `TestClient`: register → login → publish → search → book → cancel. Add edge cases: invalid coordinates, missing token, someone else's trip, full trip, wrong direction.
5. **Postman collection:** folders for Auth, Trips, Search, Meeting points, Bookings and Stats.
6. **Swagger UI** at `http://localhost:8000/docs`: add tags and short descriptions to every endpoint for your demo.
7. Optional: for real production use, host your own OSRM instance, since the public demo server is for light usage only.

### 🔍 What to Search For
- `"FastAPI CORSMiddleware Vue Vite localhost 5173"`
- `"PostGIS ST_SimplifyPreserveTopology GeoJSON"`
- `"PostGIS ST_AsGeoJSON maxdecimaldigits"`
- `"FastAPI Pytest TestClient PostgreSQL"`
- `"Postman visualize GeoJSON on map"` *(Tip: the Postman visualizer lets you preview GeoJSON responses on a map before your Vue frontend exists.)*

### ✅ Done When
`pytest` passes, the Postman collection runs without errors, and the whole flow (publish → search → book) works from Swagger.
=======
# RideMatch-GIS
>>>>>>> origin/main
