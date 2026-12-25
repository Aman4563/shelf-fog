#!/usr/bin/env bash
# Pictures of the opening product as I would play it.
set -e
mkdir -p "$OUT"
NAME=two- ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12" npx playwright test -c look.config.ts look.spec
NAME=button- EACH=12 npx playwright test -c look.config.ts look.spec
