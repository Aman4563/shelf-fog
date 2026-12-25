#!/usr/bin/env bash
# Pictures of a few half years: the opening product as I would play it, and the ends of others.
set -e
mkdir -p "$OUT"
NAME=one- ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12" npx playwright test -c look.config.ts look.spec
NAME=button- EACH=12 PRICE=€0.20 npx playwright test -c look.config.ts look.spec
NAME=forced- FORCED=1 ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12" npx playwright test -c look.config.ts look.spec
NAME=slow- ROW=60-2 WAY="careful" PRICE=€0.20 npx playwright test -c look.config.ts look.spec
NAME=small- SIZES="320x568 768x900" ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12" npx playwright test -c look.config.ts look.spec
