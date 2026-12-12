#!/bin/sh
set -eu

python manage.py migrate --noinput
# Idempotent: upserts stations and prices from the committed CSV files.
python manage.py import_fuel_prices

exec "$@"
