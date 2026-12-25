#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$OUT"
# Somebody who orders less while stock is left over, and more after empty shelves.
export ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12"
SIZES="1440x900 390x664 390x844 320x568 1000x700" npx playwright test -c look.config.ts
NAME=fast- ROW=60-23 ORDERS="30 30 20 20 40 40 60 50 40 40 50 50 40 40 50 60 60 40 40 50 50 40 40 50" SIZES="1440x900 390x844" npx playwright test -c look.config.ts look.spec
NAME=slow- ROW=61-39 ORDERS="3 3 1 1 2 3 4 3 3 2 3 4 3 3 2 3 3 4 3 3 2 3 3 3" SIZES="1440x900 390x844" npx playwright test -c look.config.ts look.spec
