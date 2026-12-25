#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$OUT"
EACH=12 SIZES="1440x900 390x664 390x844 320x568 960x700" npx playwright test -c look.config.ts
