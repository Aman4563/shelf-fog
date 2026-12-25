#!/usr/bin/env bash
mkdir -p "$OUT"
P=tests/page
if [ "$1" = pictures ]; then
  npx playwright test -c look/config.ts --project=timed --no-deps $P/answer.spec.ts --repeat-each=5 2>&1 | tee "$OUT/answers.txt"
  npx playwright test -c look/config.ts --project=chromium $P/fog.spec.ts -g "40 more people" --repeat-each=8 2>&1 | tee "$OUT/secret.txt"
else
  npx playwright test -c look/config.ts --project="$1" $P/fit.spec.ts $P/fog.spec.ts $P/motion.spec.ts $P/play.spec.ts $P/shelves.spec.ts $P/trouble.spec.ts 2>&1 | tee "$OUT/tests-$1.txt"
fi
exit 0
