
#!/usr/bin/env bash

set -e

PROJECT="RideMatch-GIS"

# Create directory structure
mkdir -p "$PROJECT"/{database,ridematch-backend/app/{core,db,models,schemas,api/v1,services},ridematch-backend/{scripts,tests},ridematch-frontend}

# Root files
touch "$PROJECT"/{docker-compose.yml,.env,.gitignore}

# Database SQL files
touch "$PROJECT"/database/{01-schema.sql,02-indexes.sql,03-views.sql}

# Backend root files
touch "$PROJECT"/ridematch-backend/{Dockerfile,.dockerignore,.env,requirements.txt}

# Python package initialization files
touch "$PROJECT"/ridematch-backend/app/__init__.py
touch "$PROJECT"/ridematch-backend/app/core/__init__.py
touch "$PROJECT"/ridematch-backend/app/db/__init__.py
touch "$PROJECT"/ridematch-backend/app/models/__init__.py
touch "$PROJECT"/ridematch-backend/app/schemas/__init__.py
touch "$PROJECT"/ridematch-backend/app/api/__init__.py
touch "$PROJECT"/ridematch-backend/app/api/v1/__init__.py
touch "$PROJECT"/ridematch-backend/app/services/__init__.py
touch "$PROJECT"/ridematch-backend/scripts/__init__.py
touch "$PROJECT"/ridematch-backend/tests/__init__.py

# Application files
touch "$PROJECT"/ridematch-backend/app/{main.py}
touch "$PROJECT"/ridematch-backend/app/core/{config.py,security.py}
touch "$PROJECT"/ridematch-backend/app/db/{session.py,base.py}

# Models
touch "$PROJECT"/ridematch-backend/app/models/{user.py,trip.py,booking.py,district.py,meeting_point.py}

# Schemas
touch "$PROJECT"/ridematch-backend/app/schemas/{user.py,trip.py,booking.py,search.py}

# API dependencies
touch "$PROJECT"/ridematch-backend/app/api/deps.py

# API v1 endpoints
touch "$PROJECT"/ridematch-backend/app/api/v1/{auth.py,trips.py,search.py,meeting_points.py,bookings.py,stats.py}

# Services
touch "$PROJECT"/ridematch-backend/app/services/{overpass.py,routing.py,matching.py}

# Scripts
touch "$PROJECT"/ridematch-backend/scripts/{import_districts.py,import_meeting_points.py,seed_trips.py}

# Tests
touch "$PROJECT"/ridematch-backend/tests/{test_auth.py,test_search.py,test_bookings.py}

echo "RideMatch-GIS project structure created successfully!"

# Display structure
if command -v tree >/dev/null 2>&1; then
    tree "$PROJECT"
else
    find "$PROJECT" -print | sort
fi
