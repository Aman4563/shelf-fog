/**
 * The fog: a screen of horizontal lines, as in an engraving. Thick lines are thick fog. It is told
 * which weeks it covers and from which height on, and knows nothing else of the game.
 */

/** One shelf of the picture, with the air above it. All lengths are CSS pixels. */
export interface Air {
  /** Where the fog may begin, and the board that it ends on. */
  top: number;
  bottom: number;
  /** The left edge of the first week, and the width of each. */
  left: number;
  pitch: number;
  /**
   * For each week, the height above which nobody knows anything: `Infinity` for a week to come, and
   * `-Infinity` for one with nothing hidden.
   */
  hiddenAbove: number[];
  /** Fog that hangs over all weeks of the upper shelf: how far down, and how much that sways. */
  bank: { low: number; sway: number } | null;
}

export interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

export interface Sky {
  width: number;
  colour: string;
  /** Between two lines, and between two points of a line. */
  gap: number;
  step: number;
  /** Words that must stay readable: the fog is even there, and this far around them. */
  words: Box[];
  margin: number;
  /** Small marks inside the fog, without a margin. */
  marks: Box[];
}

const smooth = (t: number) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));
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

/** Noise without corners. */
function grain(x: number, y: number): number {
  const [i, j] = [Math.floor(x), Math.floor(y)];
  const [u, v] = [smooth(x - i), smooth(y - j)];
  return mix(mix(at(i, j), at(i + 1, j), u), mix(at(i, j + 1), at(i + 1, j + 1), u), v);
}

/** Below this the air is clear. */
const THINNEST = 0.07;

/** How thick the line at height `y` is at each of its points: 0 is clear, from 1 on lines touch. */
function thickness(sky: Sky, air: Air, y: number, ragged: number): Float32Array {
  const { bank, left, pitch } = air;
  const covered = air.hiddenAbove.map((height) => smooth((height - y) / 7));
  const near = (box: Box, margin: number) => y > box.top - margin && y < box.bottom + margin;
  const words = sky.words.filter((box) => near(box, sky.margin / 1.6));
  const marks = sky.marks.filter((box) => near(box, 0));
  const reach = 0.07 + 0.2 * ragged; // the edge between two weeks is frayed, line by line

  return Float32Array.from({ length: Math.ceil(sky.width / sky.step) + 3 }, (_, k) => {
    const x = (k - 1) * sky.step;
    const place = (x - left) / pitch;
    const week = Math.min(Math.max(Math.floor(place), 0), covered.length - 1);
    const inside = place - week;
    let cover = covered[week]!;
    if (inside >= 0 && inside < reach && week > 0) {
      cover = mix(cover, covered[week - 1]!, 0.5 * (1 - inside / reach));
    } else if (inside <= 1 && 1 - inside < reach && week < covered.length - 1) {
      cover = mix(cover, covered[week + 1]!, 0.5 * (1 - (1 - inside) / reach));
    }
    if (bank) {
      const low = bank.low + bank.sway * (grain(x / 60, 3) - 0.5);
      cover = Math.max(cover, smooth((low - y) / 30));
    }
    if (cover < 0.02) return 0;

    let even = marks.some((box) => x > box.left && x < box.right) ? 1 : 0;
    for (const box of words) {
      const across = Math.max(box.left - x, 0, x - box.right);
      const along = 1.6 * Math.max(box.top - y, 0, y - box.bottom);
      even = Math.max(even, 1 - smooth(Math.hypot(across, along) / sky.margin));
    }
    const billow = 0.62 * grain(x / 190, y / 46 + 5) + 0.38 * grain(x / 70, y / 19 + 40);
    return cover * mix(0.5 + 0.86 * billow, 1.1, even);
  });
}

/** Draws the fog of one shelf. `shelf` is its number, so that no two shelves fray alike. */
export function drawFog(pen: CanvasRenderingContext2D, sky: Sky, air: Air, shelf: number): void {
  const { gap, step } = sky;
  const lines: { y: number; thick: Float32Array }[] = [];
  for (let j = 0; air.top + (j - 0.5) * gap < air.bottom; j++) {
    const y = air.top + (j + 0.5) * gap;
    const ragged = NOISE[(j * 37 + shelf * 11) % NOISE.length]!;
    lines.push({ y, thick: thickness(sky, air, y, ragged) });
  }
  pen.save();
  pen.beginPath();
  pen.rect(0, air.top, sky.width, air.bottom - air.top);
  pen.clip();
  pen.fillStyle = sky.colour;
  // A soft veil lies under the lines: bare stripes would be hard on the eyes.
  for (const [much, alpha] of [
    [2.4, 0.45],
    [1, 1],
  ] as const) {
    pen.globalAlpha = alpha;
    pen.beginPath();
    for (const { y, thick } of lines) {
      ribbons(pen, y, step, thick, (value) => (gap / 2) * Math.min(1.05, value * much));
    }
    pen.fill();
  }
  pen.restore();
}

/** One line as ribbons that swell and taper, broken wherever the air is clear. */
function ribbons(
  pen: CanvasRenderingContext2D,
  y: number,
  step: number,
  thick: Float32Array,
  half: (thickness: number) => number,
): void {
  for (let from = 0; from < thick.length; from++) {
    let to = from;
    while (to < thick.length && thick[to]! > THINNEST) to++;
    if (to - from > 1) {
      pen.moveTo((from - 1.7) * step, y);
      for (let k = from; k < to; k++) pen.lineTo((k - 1) * step, y - half(thick[k]!));
      pen.lineTo((to - 1.3) * step, y);
      for (let k = to - 1; k >= from; k--) pen.lineTo((k - 1) * step, y + half(thick[k]!));
      pen.closePath();
    }
    from = to;
  }
}
