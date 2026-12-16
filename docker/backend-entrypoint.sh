#!/bin/sh
# Container start: update the database, then run the API.
set -e

python -m jobhunter.cli migrate
exec uvicorn jobhunter.main:create_app --factory --host 0.0.0.0 --port 8000 --app-dir backend
