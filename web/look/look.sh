#!/usr/bin/env bash
# The numbers, the pictures and the film that are handed over.
mkdir -p "$OUT"
for round in 1 2; do
  node look/cost.mjs look/before before 2>&1 | tee -a "$OUT/cost.txt"
  node look/cost.mjs dist after 2>&1 | tee -a "$OUT/cost.txt"
done
node look/pair.mjs look/before before 2>&1 | tee "$OUT/pair.txt"
node look/pair.mjs dist after 2>&1 | tee -a "$OUT/pair.txt"
node look/final.mjs dist 2>&1 | tee "$OUT/final.txt"
node look/film.mjs dist "$PWD/film" wide 2>&1 | tee "$OUT/film.txt"
(sudo apt-get update && sudo apt-get install -y ffmpeg) > "$OUT/apt.txt" 2>&1
two() { ffmpeg -v error -y -framerate 30 -i film/f%04d.png -c:v libvpx-vp9 -b:v 0 -crf "$1" -deadline good -cpu-used 1 -row-mt 1 -threads 4 -pix_fmt yuv420p -an -pass "$2" -passlogfile "$PWD/film/log" -f "$3" "$4"; }
two 28 1 null /dev/null && two 28 2 webm "$OUT/film.webm"
ls -la "$OUT/film.webm" | tee -a "$OUT/film.txt"
# Every 14th frame of the finished film, to look at it here.
ffmpeg -v error -y -i "$OUT/film.webm" -vf "select='not(mod(n,14))',scale=480:-1,tile=6x4" -frames:v 1 "$OUT/film-sheet.png"
exit 0
