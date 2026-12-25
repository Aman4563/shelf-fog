#!/usr/bin/env bash
# Pictures of a few half years: the opening product as I would play it, and the ends of others.
set -e
mkdir -p "$OUT"
NAME=one- ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12" npx playwright test -c look.config.ts look.spec
NAME=even- ROW=61-238 WAY="the past average" npx playwright test -c look.config.ts look.spec
NAME=slow- ROW=60-2 WAY="careful" npx playwright test -c look.config.ts look.spec
NAME=fast- ROW=60-23 WAY="careful" npx playwright test -c look.config.ts look.spec
