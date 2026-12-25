#!/usr/bin/env bash
# Pictures of the end for a visitor with their own few colours.
set -e
mkdir -p "$OUT"
NAME=forced- FORCED=1 ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12" npx playwright test -c look.config.ts look.spec
