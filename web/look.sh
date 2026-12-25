#!/usr/bin/env bash
# Pictures of the end for a visitor with their own few colours.
set -e
mkdir -p "$OUT"
export FORCED=1 ORDERS="10 8 8 6 6 8 10 12 14 12 12 10 14 12 12 10 12 14 14 12 10 12 14 12"
NAME=light- FLAGS="--force-high-contrast" npx playwright test -c look.config.ts look.spec
NAME=dark- FLAGS="--force-high-contrast --force-dark-mode" npx playwright test -c look.config.ts look.spec
