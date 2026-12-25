#!/usr/bin/env bash
mkdir -p "$OUT"
npx playwright install --with-deps firefox webkit > "$OUT/install.txt" 2>&1
node look/bar.mjs dist 2>&1 | tee "$OUT/bar.txt"
exit 0
