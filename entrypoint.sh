#!/bin/sh
set -e

uv run fastapi run app/main.py \
  --workers "${WORKERS}" \
  --host "${HOST}" \
  --port "${PORT}"