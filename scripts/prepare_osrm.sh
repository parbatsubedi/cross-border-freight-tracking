#!/usr/bin/env bash
# Prepare OpenStreetMap road data for the optional OSRM map-matching service.
#
#   ./scripts/prepare_osrm.sh                     # Nepal extract, clipped to the corridor if osmium is installed
#   docker compose --profile osrm up -d osrm      # start OSRM on http://localhost:5001 (backend uses http://osrm:5000)
#   docker compose exec backend python -m scripts.seed_data   # re-seed: planned routes now follow real roads
#
# The full Nepal extract (~400 MB) needs several GB of RAM to process. Installing osmium-tool
# (apt install osmium-tool) lets this script clip it to the corridor bounding box first, which
# needs well under 1 GB.
set -euo pipefail

DATA_DIR="$(cd "$(dirname "$0")/.." && pwd)/osrm-data"
PBF_URL="${PBF_URL:-https://download.geofabrik.de/asia/nepal-latest.osm.pbf}"
# lon_min,lat_min,lon_max,lat_max — Kathmandu valley to Rasuwagadhi and Tatopani borders
BBOX="${BBOX:-84.90,27.50,86.10,28.40}"
IMAGE="${OSRM_IMAGE:-ghcr.io/project-osrm/osrm-backend:v5.27.1}"

mkdir -p "$DATA_DIR"
cd "$DATA_DIR"

if [ ! -f nepal-latest.osm.pbf ]; then
  echo "Downloading $PBF_URL ..."
  curl -fL --retry 3 -o nepal-latest.osm.pbf "$PBF_URL"
fi

if command -v osmium >/dev/null 2>&1; then
  echo "Clipping to corridor bbox $BBOX ..."
  osmium extract -b "$BBOX" nepal-latest.osm.pbf -o region.osm.pbf --overwrite
else
  echo "osmium not found: using the full extract (needs more RAM)."
  cp nepal-latest.osm.pbf region.osm.pbf
fi

docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-extract -p /opt/car.lua /data/region.osm.pbf
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-partition /data/region.osrm
docker run --rm -t -v "$DATA_DIR:/data" "$IMAGE" osrm-customize /data/region.osrm
echo "Done. Start it with: docker compose --profile osrm up -d osrm"
