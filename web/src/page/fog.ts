/**
 * The fog: a screen of horizontal lines, as in an engraving. Thick lines are thick fog. It is told which
 * weeks it covers and from which height on, how far the wind has blown it, and nothing else of the game.
 *
 * A line changes slowly from left to right. So the fog is worked out pixel by pixel for a picture that is
 * as high as the scene and has few columns, and the browser stretches it. That takes a tenth of the time
 * that drawing each line as a shape takes, and the same weather always gives the same pixels.
 */

export interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

/** The air above one board. All lengths are CSS pixels. */
export interface Air {
  /** The board that this fog ends on. */
  bottom: number;
  /** The first week above this board and the one after the last, the left edge, and the width of a week. */
  from: number;
  to: number;
  left: number;
  pitch: number;
  /** Fog that hangs over all weeks of this board: how far down, and how much that sways. */
  bank: { low: number; sway: number } | null;
}

/** All that stays as it is while the fog moves. */
export interface Sky {
  width: number;
  height: number;
  /** From one line to the next, and how many rows of pixels that is. */
  gap: number;
  rows: number;
  /** The width of a column of pixels. */
  step: number;
  /** From the top one down. */
  airs: Air[];
  /** Words that must stay readable: fog lies still behind them, and this far around them. */
  words: Box[];
  margin: number;
}

export interface Weather {
  /** So many weeks are known, the last one in part while it passes. Fog covers all others. */
  known: number;
  /** For each known week, the height above which nobody knows anything. `-Infinity`: nothing is hidden. */
  hiddenAbove: readonly number[];
  /** Small marks inside the fog, which is even there. `much` is 1, or less while the mark appears. */
  marks: readonly (Box & { much: number })[];
  /** How far the wind has blown, in pixels. */
  wind: number;
  /** How much of the fog has lifted, from the left to the right: from 0 to 1. */
  lifted: number;
}

export interface Fog {
  /** The size of the picture in its own pixels, and the height that it is shown at. */
  columns: number;
  rows: number;
  height: number;
  draw(pixels: Uint32Array, weather: Weather): void;
}

export const smooth = (t: number): number => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));
/**
 * How much of the lifting fog is gone at a place, which goes from 0, the left end of the first board, to 1,
 * the right end of the last one. Each line is a little earlier or later than the others.
 */
export const cleared = (lifted: number, place: number, ragged = 0.5): number =>
  smooth((lifted * 1.37 - place * 0.85 - 0.12 * ragged) / 0.4);
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

const SIDE = 64;
const NOISE = (() => {
  let state = 11;
  return Float32Array.from(
    { length: SIDE * SIDE },
    () => (state = (state * 16807) % 2147483647) / 2147483647,
  );
})();
const at = (i: number, j: number) => NOISE[(j & (SIDE - 1)) * SIDE + (i & (SIDE - 1))]!;

/** One layer of noise without corners, which the wind moves as a whole. */
function layer(columns: number, step: number, wide: number, high: number, from: number) {
  const cell = new Uint8Array(columns);
  const part = new Float32Array(columns);
  const row = new Float32Array(SIDE + 1);
  return {
    /** The noise in a column, at the height that `sink` got ready. */
    at: (k: number): number => mix(row[cell[k]!]!, row[cell[k]! + 1]!, part[k]!),
    blow(wind: number): void {
      for (let k = 0; k < columns; k++) {
        const x = ((k + 0.5) * step - wind) / wide;
        const i = Math.floor(x);
        cell[k] = i & (SIDE - 1);
        part[k] = smooth(x - i);
      }
    },
    /** Gets the noise at one height ready, for all columns together. */
    sink(y: number): void {
      const place = y / high + from;
      const j = Math.floor(place);
      const v = smooth(place - j);
      for (let i = 0; i < SIDE; i++) row[i] = mix(at(i, j), at(i, j + 1), v);
      row[SIDE] = row[0]!;
    },
  };
}

/** The pixels of one line for each thickness: from 0, clear, to `FULL`, where lines touch. */
const LEVELS = 256;
const FULL = 1.1;
const [RED, GREEN, BLUE] = [0xeb, 0xef, 0xe8];

function inks(gap: number, rows: number): Uint32Array {
  const table = new Uint32Array(rows * LEVELS);
  const bytes = new DataView(table.buffer);
  for (let level = 0; level < LEVELS; level++) {
    const thick = (level / (LEVELS - 1)) * FULL;
    /** How much of a row of pixels lies within so many pixels of the line's middle. */
    const covered = (row: number, much: number) => {
      const half = (gap / 2) * Math.min(1.05, thick * much);
      const [top, bottom] = [row, row + 1].map((edge) => (edge / rows - 0.5) * gap) as [number, number];
      return Math.max(0, Math.min(bottom, half) - Math.max(top, -half)) / (gap / rows);
    };
    for (let row = 0; row < rows; row++) {
      // A soft veil lies under the lines: bare stripes would be hard on the eyes.
      const alpha = 1 - (1 - 0.45 * covered(row, 2.4)) * (1 - covered(row, 1));
      const place = 4 * (row * LEVELS + level);
      [RED, GREEN, BLUE, Math.round(255 * alpha)].forEach((part, i) => bytes.setUint8(place + i, part));
    }
  }
  return table;
}

export function createFog(sky: Sky): Fog {
  const { width, gap, step, airs } = sky;
  const lines = Math.ceil(sky.height / gap);
  const columns = Math.ceil(width / step);
  const ink = inks(gap, sky.rows);
  const billows = [layer(columns, step, 190, 46, 5), layer(columns, step, 70, 19, 40)] as const;
  const hems = [layer(columns, step, 130, 1, 3), layer(columns, step, 48, 1, 9)] as const;

  /** Behind words the fog is thick and lies still: 1 there, and less and less around them. */
  const calm = new Float32Array(lines * columns);
  for (let j = 0; j < lines; j++) {
    const y = (j + 0.5) * gap;
    // Not equally far in each line, or the still part would show as a shape with an edge.
    const wider = 1 + 1.2 * NOISE[(j * 23) % NOISE.length]!;
    for (const box of sky.words) {
      const along = 1.6 * Math.max(box.top - y, 0, y - box.bottom);
      if (along >= sky.margin) continue;
      for (let k = 0; k < columns; k++) {
        const x = (k + 0.5) * step;
        const across = Math.max(box.left - x, 0, x - box.right) / wider;
        if (across >= sky.margin) continue;
        const much = 1 - smooth(Math.hypot(across, along) / sky.margin);
        if (much > calm[j * columns + k]!) calm[j * columns + k] = much;
      }
    }
  }

  /** How thick the fog is in each column of the line that is worked out. */
  const cover = new Float32Array(columns);
  const level = new Uint8Array(columns);
  const column = (x: number) => Math.min(Math.max(Math.round(x / step), 0), columns);

  /** How much of the air at height `y` is covered in each column: 1 is fog, 0 is clear. */
  function lie(air: Air, y: number, ragged: number, weather: Weather): void {
    const { from, to, left, pitch } = air;
    const known = Math.min(Math.max(weather.known, from), to);
    if (known === from) return void cover.fill(1);
    const weeks = Math.ceil(known);
    const edge = (week: number) => left + (week - from) * pitch;
    /** Nothing is hidden in the weeks before the game. */
    const hidden = (week: number) => (week < 0 ? 0 : smooth((weather.hiddenAbove[week]! - y) / 7));

    // The fog of the weeks to come begins here. While one passes, each line draws back at its own pace.
    const passing = known % 1;
    const wide = weeks < to ? pitch : width - edge(to - 1);
    const pace = 0.6 * pitch * (ragged - 0.5) * 4 * passing * (1 - passing);
    const ends = known === to ? width : edge(weeks - 1) + (passing || 1) * wide + pace;
    cover.fill(1, column(ends));
    for (let week = from; week < weeks; week++) {
      const next = week < weeks - 1 ? Math.min(edge(week + 1), ends) : ends;
      cover.fill(hidden(week), week === from ? 0 : column(edge(week)), column(next));
    }

    /** The edge between two weeks is frayed, line by line. */
    const reach = (0.07 + 0.2 * ragged) * pitch;
    const fray = (x: number, before: number, after: number) => {
      if (before === after) return;
      for (let k = column(x - reach); k < column(x + reach); k++) {
        cover[k] = mix(before, after, ((k + 0.5) * step - x + reach) / (2 * reach));
      }
    };
    for (let week = from + 1; week < weeks; week++) fray(edge(week), hidden(week - 1), hidden(week));
    if (known < to) fray(ends, hidden(weeks - 1), 1);
  }

  /** Fog hangs over all weeks of a board. Its lower edge sways, and each strand ends somewhere else. */
  function hang({ low, sway }: { low: number; sway: number }, y: number, ragged: number): void {
    if (y > low + sway) return;
    for (let k = 0; k < columns; k++) {
      const wave = 0.65 * hems[0].at(k) + 0.35 * hems[1].at(k);
      const much = smooth((low + sway * (2 * wave - 1 + 0.5 * (ragged - 0.5)) - y) / (3 * gap));
      if (much > cover[k]!) cover[k] = much;
    }
  }

  // Each loop over the columns is a small function of its own. A browser soon has fast code for such a one,
  // and it keeps that code when something new happens elsewhere, for example when the half year is over.

  /** Billows give the fog its shape. Behind the words themselves it is thick, and around them it gets calmer. */
  function billow(line: number): void {
    const first = line * columns;
    for (let k = 0; k < columns; k++) {
      const there = cover[k]!;
      const still = calm[first + k]!;
      const free = there * (0.5 + 0.86 * (0.62 * billows[0].at(k) + 0.38 * billows[1].at(k)));
      cover[k] = free + ((still === 1 ? FULL : FULL * there) - free) * still;
    }
  }

  function thicken({ left, right, much }: Box & { much: number }): void {
    for (let k = column(left); k < column(right); k++) cover[k] = mix(cover[k]!, FULL, much);
  }

  /** The fog lifts from the left to the right, and from one board to the next. */
  function thin(lifted: number, board: number, ragged: number): void {
    for (let k = 0; k < columns; k++) {
      cover[k]! *= 1 - cleared(lifted, (board + ((k + 0.5) * step) / width) / airs.length, ragged);
    }
  }

  function print(pixels: Uint32Array, line: number): void {
    for (let k = 0; k < columns; k++) level[k] = Math.min(LEVELS - 1, (cover[k]! * (LEVELS - 1)) / FULL + 0.5);
    const first = line * sky.rows * columns;
    // A line is the same above and below its middle, so half of its rows are copies.
    for (let row = 0; row < sky.rows; row++) {
      const twin = first + (sky.rows - 1 - row) * columns;
      const start = first + row * columns;
      if (twin < start) pixels.copyWithin(start, twin, twin + columns);
      else fill(pixels, start, row * LEVELS);
    }
  }
  function fill(pixels: Uint32Array, start: number, inks: number): void {
    for (let k = 0; k < columns; k++) pixels[start + k] = ink[inks + level[k]!]!;
  }

  return {
    columns,
    rows: lines * sky.rows,
    height: lines * gap,
    draw(pixels, weather) {
      const { wind, lifted, marks } = weather;
      // Large billows are near and small ones are far, so they don't move alike and the fog changes shape.
      billows[0].blow(wind);
      billows[1].blow(0.63 * wind);
      hems[0].blow(0.8 * wind);
      hems[1].blow(0.5 * wind);
      for (const hem of hems) hem.sink(0);

      for (let line = 0; line < lines; line++) {
        const y = (line + 0.5) * gap;
        // A line that lies across a board belongs to the air above it.
        const board = Math.max(airs.findIndex((air) => y - gap / 2 < air.bottom), 0);
        const air = airs[board]!;
        const ragged = NOISE[(line * 37) % NOISE.length]!;
        lie(air, y, ragged, weather);
        if (air.bank) hang(air.bank, y, ragged);
        billows[0].sink(y);
        billows[1].sink(y - 0.12 * wind); // it rises a little, too
        billow(line);
        for (const mark of marks) if (y >= mark.top && y <= mark.bottom) thicken(mark);
        if (lifted > 0) thin(lifted, board, ragged);
        print(pixels, line);
      }
    },
  };
}
