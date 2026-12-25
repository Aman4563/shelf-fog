/**
 * The picture: the half year as one long shelf, one pack for each unit. Fog lies over all that a shop
 * can't know. Until the end it is given the shop's log and nothing else.
 *
 * Layers lie on each other: the ground, the packs, the fog, and the outlines of the stock that the shop
 * knows of. While the fog drifts, the others stay as they are. When a week passes or the fog lifts, only
 * the weeks that look different are drawn again. Without a graphics card a browser copies the whole of
 * every layer for each picture, even if nothing on it has changed. So each is as small as it can be.
 */
import { weeksOf, type Week } from "./account";
import { $, el } from "./dom";
import { cleared, createFog, smooth, type Air, type Box, type Fog, type Weather } from "./fog";
import type { ShelfLog } from "./messages";

/** Weeks before the game that a wide picture shows. */
const WEEKS_BEFORE = 6;
/** From this width of a week on, "at least 7 wanted" fits into it. Below that, the mark is "7+". */
const ROOM_FOR_WORDS = 34;
/** And from this one on "week 7" fits beside the number of the next week. */
const ROOM_FOR_WEEK = 40;

interface Board {
  from: number;
  to: number;
  past: number;
  /** Top of the air above the packs, its height, and the board that the packs stand on. */
  top: number;
  room: number;
  base: number;
  rail: HTMLElement;
}

interface Layout {
  wide: boolean;
  width: number;
  height: number;
  gutter: number;
  pitch: number;
  dots: number;
  /** Marks are "7+", which the page has to explain. */
  short: boolean;
  boards: Board[];
}

/** How the packs of a week stand: so many side by side, each so tall with the gap above it. */
interface Fit {
  across: number;
  tall: number;
}

/** What the picture shows. */
export interface Shown {
  /** Null until the shop has opened. */
  log: ShelfLog | null;
  /** What the visitor would order now. */
  units: number;
  /** Null until the fog lifts. */
  wanted: readonly number[] | null;
}

export interface Picture {
  /** What there is to see from now on, with nothing that moves. `paint` draws it. */
  show(shown: Shown): void;
  /**
   * Reads the sizes again: after a change of the window, of the text or of the font. Says whether the
   * marks are short, so that the page has to explain them, and whether the layers are empty now.
   */
  measure(weeks: number): { short: boolean; empty: boolean };
  /** Sets how far the last week of the log has passed, or how far the fog has lifted: from 0 to 1. */
  pass(moment: number): void;
  lift(moment: number): void;
  /** Draws what has changed, and the fog as the wind has blown it. */
  paint(wind: number): void;
  /** How fast the wind blows by itself, in pixels a second. */
  breeze(): number;
  /** The week at a point of the window, or null. */
  weekAt(x: number, y: number): number | null;
}

type Pen = CanvasRenderingContext2D;
interface Pack {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** How far a moment lies between two others: 0 before the first and 1 after the second. */
const part = (moment: number, from: number, to: number) => Math.min(Math.max((moment - from) / (to - from), 0), 1);
/** What happens when in a week that passes, as parts of it. */
const LANDS = (moment: number) => smooth(part(moment, 0, 0.3));
const SELLS = (moment: number) => part(moment, 0.2, 0.8);
const CLEARS = (moment: number) => smooth(part(moment, 0, 0.75));
/** Over an empty shelf the fog closes again, and what is left over goes on to the next week. */
const CLOSES = (moment: number) => smooth(part(moment, 0.5, 1));

export function createPicture(): Picture {
  const scene = $("scene");
  const pens = ["ground", "view", "mist", "plan"].map((id) => $<HTMLCanvasElement>(id).getContext("2d")!);
  const [ground, shelf, air, sketch] = pens as [Pen, Pen, Pen, Pen];

  let place: Layout | null = null;
  /** The sizes that the layers were made for, to leave them alone while these are the same. */
  let made = { sizes: "", words: "" };
  let fog: Fog;
  let picture: ImageData;
  let pixels: Uint32Array;
  let stripes: CanvasPattern;

  let shown: Shown = { log: null, units: 0, wanted: null };
  let weeks: Week[] = [];
  let passed = 1;
  let lifted = 0;
  let fit: Fit = { across: 1, tall: 0 };
  /** How the packs stood before. New sizes come gently while a week passes. */
  let old = fit;
  let marks: { week: number; name: HTMLElement }[] = [];
  /** What each week, and the layer of outlines, looks like now. */
  let drawn = new Map<number, string>();
  let sketched = "";
  /** The weather that the fog was drawn for. */
  let blown = "";

  function measure(count: number): { short: boolean; empty: boolean } {
    // The style sheet shows one long shelf on a wide page, and two on a narrow one.
    const seen = (kind: string) =>
      [...$("boards").querySelectorAll<HTMLElement>(kind)].filter((one) => one.offsetHeight > 0);
    const [rooms, rails] = [seen(".room"), seen(".rail")];
    // Safari runs the script before the styles are there. No shelf has a size then, so nothing is drawn.
    if (rooms.length === 0) {
      place = null;
      return { short: false, empty: false };
    }
    const width = scene.clientWidth;
    const wide = rooms.length === 1;
    const gutter = parseFloat(getComputedStyle($("words")).paddingLeft);
    const past = wide ? WEEKS_BEFORE : 0;
    const each = count / rooms.length;
    const pitch = (width - 2 * gutter) / (each + past);
    const height = scene.clientHeight;
    const boards = rooms.map((room, i) => ({
      from: i * each,
      to: (i + 1) * each,
      past,
      top: room.offsetTop,
      room: room.offsetHeight,
      base: rails[i]!.offsetTop,
      rail: rails[i]!,
    }));
    const dots = Math.min(devicePixelRatio || 1, 2);
    const short = !wide || pitch < ROOM_FOR_WORDS;
    place = { wide, width, height, gutter, pitch, dots, short, boards };

    // While the fog lifts it lies still where the old words were, although new ones wait there already.
    const free = shown.wanted ? [] : wordsIn(scene);
    const words = shown.wanted ? made.words : JSON.stringify(free);
    const sizes = JSON.stringify([width, height, pitch, devicePixelRatio, boards.map(({ top, base }) => [top, base])]);
    if (made.sizes === sizes && made.words === words) return { short, empty: false };
    made = { sizes, words };
    paintGround();
    spread(shelf, { left: 0, right: width, top: boards[0]!.top, bottom: boards.at(-1)!.base });
    stripes = striped(shelf, wide);
    drawn = new Map();
    sketched = blown = "";

    // Whole pixels from one line to the next, on any screen: else some lines would be thicker than others.
    const usual = wide ? 7 : 5;
    const screen = devicePixelRatio || 1;
    const airs: Air[] = boards.map((board, i) => ({
      bottom: board.base,
      from: board.from - board.past,
      to: board.to,
      left: gutter,
      pitch,
      // It must not hang down to the tallest stock, for which `fitting` leaves room.
      bank: i > 0 ? null : wide ? { low: board.top + 20, sway: 34 } : { low: board.top + 8, sway: 16 },
    }));
    fog = createFog({
      width,
      height,
      gap: Math.round(usual * screen) / screen,
      rows: Math.round(usual * dots),
      step: wide ? 4 : 2,
      airs,
      words: free,
      margin: wide ? 90 : 34,
    });
    [air.canvas.width, air.canvas.height] = [fog.columns, fog.rows];
    air.canvas.style.height = `${fog.height}px`;
    picture = air.createImageData(fog.columns, fog.rows);
    pixels = new Uint32Array(picture.data.buffer);
    settle();
    return { short, empty: true };
  }

  /** Gives a layer its part of the scene, with nothing on it. Its pen still counts from the scene's corner. */
  function spread(pen: Pen, { left, right, top, bottom }: Box): void {
    const { canvas } = pen;
    const { dots } = place!;
    // Whole pixels, or the packs would be blurred. Four pixels of the page are whole ones on most screens,
    // even where one of them is 1.25 or 1.5 on the screen.
    const [x, y] = [left, top].map((edge) => Math.floor(4 * Math.floor(edge / 4) * dots)) as [number, number];
    const [width, height] = [Math.ceil(4 * Math.ceil(right / 4) * dots) - x, Math.ceil(4 * Math.ceil(bottom / 4) * dots) - y];
    if (canvas.width !== width || canvas.height !== height) [canvas.width, canvas.height] = [width, height];
    pen.setTransform(dots, 0, 0, dots, -x, -y);
    pen.clearRect(x / dots, y / dots, width / dots, height / dots);
    // Moved by a transform, it needs no new layout, and nothing on the page counts as a jump.
    const lies = {
      transform: `translate(${x / dots}px, ${y / dots}px)`,
      width: `${width / dots}px`,
      height: `${height / dots}px`,
    };
    for (const [name, value] of Object.entries(lies)) {
      if (canvas.style.getPropertyValue(name) !== value) canvas.style.setProperty(name, value);
    }
  }

  /** The ground is the same from the left to the right, so one column of pixels is enough. */
  function paintGround(): void {
    const { canvas } = ground;
    [canvas.width, canvas.height] = [1, Math.round(place!.height * place!.dots)];
    const green = ground.createLinearGradient(0, 0, 0, canvas.height);
    green.addColorStop(0, "#1f6a49");
    green.addColorStop(0.5, "#17573c");
    green.addColorStop(1, "#0b2e20");
    ground.fillStyle = green;
    ground.fillRect(0, 0, 1, canvas.height);
  }

  // ---- where things are ----

  const boardOf = (week: number) =>
    place!.boards.find((board) => week < board.to && week >= board.from - board.past)!;
  /** The left edge of a week. Weeks before the game count down from -1. */
  function leftOf(week: number): number {
    const board = boardOf(week);
    return place!.gutter + (board.past + week - board.from) * place!.pitch;
  }
  const topOf = (week: number, packs: number) =>
    boardOf(week).base - Math.ceil(packs / fit.across) * fit.tall;
  /** How much of the fog over a week is gone while it lifts. */
  function clearedAt(week: number): number {
    if (lifted === 0) return 0;
    const { boards, width, pitch } = place!;
    const board = boardOf(week);
    return cleared(lifted, (boards.indexOf(board) + (leftOf(week) + pitch / 2) / width) / boards.length);
  }

  /**
   * How many packs stand side by side, and how tall one is. One pack is one unit for every product, so a
   * fast one gets more packs side by side. Only what the shop knows decides the size, or the picture would
   * tell more than the fog hides. Once the fog lifts, the packs make room for what people wanted.
   */
  function fitting(): Fit {
    const { wide, boards } = place!;
    const [air, tallest, least] = wide ? [52, 17, 9] : [22, 8.5, 5.5];
    const room = boards[0]!.room - air;
    const { log, wanted } = shown;
    const known = Math.max(8, ...(log?.before ?? []), ...weeks.map(({ start }) => start), ...coming());
    let across = 1;
    while (across < 5 && room / Math.ceil(known / across) < least) across++;
    const tall = (most: number) => Math.min(tallest, room / Math.ceil(most / across));
    if (!wanted) return { across, tall: tall(known) };
    const more = tall(Math.max(known, ...wanted));
    return { across, tall: tall(known) + (more - tall(known)) * smooth(3 * lifted) };
  }

  /** Stock that the shop knows of: on the shelf this week, on its way, and what would be ordered now. */
  function coming(): number[] {
    const { log, units } = shown;
    if (!log || weeks.length === log.weeks) return [];
    const [arriving, following] = log.transit.at(-1)!;
    return [log.shelf.at(-1)! + arriving, following, units].slice(0, log.weeks - weeks.length);
  }

  /** The packs `from` to `to` of a week: from the bottom up, and side by side from the left. */
  function packs(week: number, from: number, to: number): Pack[] {
    if (to <= from) return [];
    const { pitch } = place!;
    const { across, tall } = fit;
    const inset = pitch * 0.09;
    const seam = across > 1 ? Math.min(2, pitch * 0.05) : 0;
    const wide = (pitch - 2 * inset - seam * (across - 1)) / across;
    const gap = tall > 9 ? 2.5 : Math.min(1.5, tall * 0.3);
    const [left, base] = [leftOf(week) + inset, boardOf(week).base];
    if (tall - gap < 1) {
      // Nobody could see packs that are smaller than a pixel, so they are one column.
      const [low, high] = [(from / across) * tall, (to / across) * tall];
      return [{ x: left, y: base - Math.max(high, low + 1), w: pitch - 2 * inset, h: Math.max(high - low, 1) }];
    }
    return Array.from({ length: to - from }, (_, i) => {
      const [row, column] = [Math.floor((from + i) / across), (from + i) % across];
      return { x: left + column * (wide + seam), y: base - (row + 1) * tall + gap, w: wide, h: tall - gap };
    });
  }

  /** What arrives this week hovers a little above the stock on the shelf, and lands when the week begins. */
  const above = (all: Pack[], much: number) => all.map((one) => ({ ...one, y: one.y - (place!.wide ? 5 : 3) * much }));

  // ---- packs, in the ways that they are painted ----

  const round = () => (place!.wide ? 2 : 1);
  function solid(pen: Pen, all: Pack[], colour: string | CanvasPattern, foot: string): void {
    if (all.length === 0) return;
    pen.fillStyle = colour;
    pen.beginPath();
    for (const { x, y, w, h } of all) pen.roundRect(x, y, w, h, round());
    pen.fill();
    const shade = Math.min(5.2, all[0]!.h * 0.36);
    if (all[0]!.h <= 6 || all[0]!.h > 20) return;
    pen.fillStyle = foot;
    pen.beginPath();
    for (const { x, y, w, h } of all) pen.rect(x, y + h - shade, w, shade);
    pen.fill();
  }
  function hollow(pen: Pen, all: Pack[], colour: string, thick: number, dashes: number[] = [], paper = ""): void {
    if (all.length === 0) return;
    if (paper) {
      pen.fillStyle = paper;
      pen.beginPath();
      for (const { x, y, w, h } of all) pen.rect(x, y, w, h);
      pen.fill();
    }
    pen.strokeStyle = colour;
    pen.lineWidth = thick;
    pen.setLineDash(dashes);
    pen.beginPath();
    for (const { x, y, w, h } of all) {
      pen.roundRect(x + thick / 2, y + thick / 2, w - thick, Math.max(h - thick, 0), round());
    }
    pen.stroke();
  }

  // ---- the packs of each week ----

  /** Draws a week again if it looks different now. `look` says all that decides what `draw` draws. */
  function column(week: number, look: string, draw: () => void): void {
    const key = `${look} ${fit.across} ${fit.tall}`;
    if (drawn.get(week) === key) return;
    drawn.set(week, key);
    const { pitch, dots, boards } = place!;
    const board = boardOf(week);
    // Whole pixels, or a seam would show between two weeks.
    const pixels = (x: number, to: (n: number) => number) => to(x * dots) / dots;
    const left = pixels(leftOf(week) + pitch * 0.045, Math.floor);
    const right = pixels(leftOf(week) + pitch * 0.955, Math.ceil);
    const top = boards[boards.indexOf(board) - 1]?.base ?? 0;
    shelf.clearRect(left, top, right - left, board.base - top);
    draw();
  }

  function paintWeeks(): void {
    const { wide, boards } = place!;
    const { log, wanted } = shown;
    const past = log && wide ? log.before.slice(-boards[0]!.past) : [];
    past.forEach((sold, i) =>
      column(i - past.length, `before ${sold}`, () => {
        shelf.globalAlpha = 0.4 + 0.1 * i;
        solid(shelf, packs(i - past.length, 0, sold), "#5e9478", "rgb(8 40 26 / 25%)");
        shelf.globalAlpha = 1;
      }),
    );
    for (let t = 0; t < (log?.weeks ?? 0); t++) {
      const week = weeks[t];
      if (!week) {
        column(t, "to come", () => {});
        continue;
      }
      const moment = t === weeks.length - 1 ? passed : 1;
      const sold = Math.round(week.sold * SELLS(moment));
      const flies = 1 - LANDS(moment);
      const missed = wanted ? Math.round((wanted[t]! - week.sold) * part(clearedAt(t), 0.35, 0.95)) : 0;
      column(t, `${sold} ${week.start} ${flies} ${missed}`, () => {
        const had = flies > 0 ? Math.max(week.start - week.arrived, sold) : week.start;
        const kept = (all: Pack[]) => hollow(shelf, all, "#a3c7b1", wide ? 1.5 : 1);
        solid(shelf, packs(t, 0, sold), "#f6faf4", "rgb(12 46 32 / 15%)");
        kept(packs(t, sold, had));
        kept(above(packs(t, had, week.start), flies));
        solid(shelf, packs(t, week.sold, week.sold + missed), stripes, "rgb(130 40 0 / 20%)");
      });
    }
  }

  // ---- what the shop knows of the weeks to come stands in the fog as outlines ----

  /** The week that passes and the next three: no others have outlines. */
  function planned(): Box {
    const { boards, pitch } = place!;
    const first = Math.max(weeks.length - 1, 0);
    const near = [0, 1, 2, 3].map((i) => first + i).filter((week) => week < boards.at(-1)!.to);
    const [lefts, over] = [near.map(leftOf), near.map(boardOf)];
    return {
      left: Math.min(...lefts),
      right: Math.max(...lefts) + pitch,
      top: Math.min(...over.map(({ top }) => top)),
      bottom: Math.max(...over.map(({ base }) => base)),
    };
  }

  function paintPlan(): void {
    const { wide } = place!;
    const { log, units } = shown;
    const now = weeks.length;
    const key = JSON.stringify([log && [now, log.shelf.at(-1), log.transit.at(-1)], units, passed, fit]);
    if (sketched === key) return;
    sketched = key;
    spread(sketch, planned());
    if (!log) return;
    const paper = "rgb(235 239 232 / 90%)";
    const dashes = wide ? [4, 3] : [2.5, 1.5];
    const here = (all: Pack[], behind = paper) => hollow(sketch, all, "#2a5a42", wide ? 1.75 : 1.25, [], behind);
    const due = (all: Pack[]) => hollow(sketch, all, "#2a5a42", wide ? 1.5 : 1, dashes, paper);
    const wish = (all: Pack[]) => hollow(sketch, all, "#0c2419", wide ? 2 : 1.25, dashes, "#fff");
    if (passed < 1) {
      // The outlines of the week that passes go with the fog that draws back from it.
      const { start, arrived } = weeks[now - 1]!;
      sketch.globalAlpha = 1 - CLEARS(passed);
      here(packs(now - 1, 0, start - arrived), "");
      here(above(packs(now - 1, start - arrived, start), 1 - LANDS(passed)), "");
      sketch.globalAlpha = 1;
    }
    if (now === log.weeks) return;
    const left = log.shelf.at(-1)!;
    const [arriving, following] = log.transit.at(-1)!;
    const risen = CLOSES(passed);
    if (risen === 0) {
      due(packs(now, 0, arriving));
    } else {
      const lower = (1 - risen) * (boardOf(now).base - topOf(now, left));
      sketch.globalAlpha = risen;
      here(packs(now, 0, left));
      sketch.globalAlpha = 1;
      here(above(packs(now, left, left + arriving), risen).map((one) => ({ ...one, y: one.y + lower })));
    }
    if (now + 1 < log.weeks) due(packs(now + 1, 0, following));
    if (now + 2 < log.weeks) wish(packs(now + 2, 0, units));
  }

  // ---- the fog, with a mark on every week that ended empty ----

  function paintFog(wind: number): void {
    const { short, pitch } = place!;
    const weather: Weather = {
      known: weeks.length - (passed < 1 ? 1 - CLEARS(passed) : 0),
      hiddenAbove: weeks.map(hidden),
      marks: marks.map(({ week }) => {
        const [low, left] = [lowOf(week), leftOf(week)];
        return {
          left: left + 1,
          right: left + pitch - 1,
          top: low - (short ? 15 : 48) - 2,
          bottom: low + 4,
          much: week === weeks.length - 1 ? CLOSES(passed) : 1,
        };
      }),
      wind,
      lifted,
    };
    const key = lifted === 1 ? "clear" : JSON.stringify(weather);
    if (blown === key) return;
    blown = key;
    if (lifted === 1) return air.clearRect(0, 0, fog.columns, fog.rows);
    fog.draw(pixels, weather);
    air.putImageData(picture, 0, 0);
  }

  /** The height above which nobody knows anything. The air over a week that passes clears from below. */
  function hidden({ endedEmpty, start }: Week, week: number): number {
    const { top, base } = boardOf(week);
    const passes = passed < 1 && week === weeks.length - 1;
    if (!endedEmpty) return passes ? base - CLEARS(passed) * (base - top + 40) : -Infinity;
    const packs = topOf(week, start) - 2;
    if (!passes) return packs;
    // For a moment there is more air than packs, and then the fog closes over the gap.
    const gap = Math.min(70, packs - top);
    return base - CLEARS(passed) * (base - packs + gap) + CLOSES(passed) * gap;
  }

  /** The lower edge of a mark, a little above the packs. */
  const lowOf = (week: number) => topOf(week, weeks[week]!.start) - (place!.wide ? 9 : 4);

  /** Marks are words, so they are put in only when the log changes, and then no more than shown and moved. */
  function putMarks(): void {
    const { short, pitch } = place!;
    marks = weeks.flatMap((week, t) => {
      if (!week.endedEmpty) return [];
      const count = week.nothingToSell ? "?" : `${week.sold}${short ? "+" : ""}`;
      const number = el("b", {}, count);
      number.style.fontSize = `${Math.min(short ? 15 : 24, pitch / (0.6 * count.length))}px`;
      const text = short
        ? [number]
        : week.nothingToSell
          ? ["nobody", number, "knows"]
          : ["at least", number, "wanted"];
      const name = el("span", { class: short ? "short" : "" }, ...text);
      name.style.left = `${leftOf(t) + pitch / 2}px`;
      return [{ week: t, name }];
    });
    if (lifted === 1) marks = [];
    $("marks").replaceChildren(...marks.map(({ name }) => name));
    moveMarks();
  }
  function moveMarks(): void {
    for (const { week, name } of marks) {
      const there = week === weeks.length - 1 ? CLOSES(passed) : 1;
      const [top, much] = [`${lowOf(week)}px`, String(there * (1 - part(clearedAt(week), 0, 0.4)))];
      if (name.style.top !== top) name.style.top = top;
      if (name.style.opacity !== much) name.style.opacity = much;
    }
  }

  function label({ log, units }: Shown): void {
    if (!log) return;
    const now = log.sold.length;
    const following = log.transit.at(-1)![1];
    for (const board of place!.boards) {
      const names: HTMLElement[] = [];
      const put = (x: number, text: string, kind = "") => {
        const name = el("span", { class: kind }, text);
        name.style.left = `${x}px`;
        names.push(name);
      };
      const { gutter, pitch } = place!;
      if (board.past) put(gutter + (board.past / 2) * pitch, "sold before you", "past");
      for (let t = board.from; t < board.to; t++) {
        const middle = leftOf(t) + pitch / 2;
        if (t < now) put(middle, String(t + 1));
        else if (t === now) put(middle, pitch > ROOM_FOR_WEEK ? `week ${t + 1}` : String(t + 1), "now");
        else if (t === now + 1) put(middle, `+${following}`, "due");
        else if (t === now + 2) put(middle, `+${units}`, "due");
      }
      board.rail.replaceChildren(...names);
    }
  }

  /** After a change of the log or of the sizes: works out how the packs stand, and puts the words in. */
  function settle(): void {
    if (!place) return;
    refit();
    putMarks();
    label(shown);
  }

  function refit(): void {
    const to = fitting();
    const tall = old.tall + (to.tall - old.tall) * smooth(passed);
    fit = passed < 1 && old.across === to.across ? { ...to, tall } : to;
  }

  return {
    show(next) {
      old = fit;
      weeks = next.log ? weeksOf(next.log) : [];
      shown = next;
      passed = 1;
      lifted = next.wanted ? 1 : 0;
      settle();
    },
    measure,
    pass(moment) {
      passed = moment;
      if (!place) return;
      refit();
      moveMarks();
    },
    lift(moment) {
      const ends = lifted === 1 || moment === 1;
      lifted = moment;
      if (!place) return;
      refit();
      if (ends) putMarks();
      else moveMarks();
    },
    paint(wind) {
      if (!place) return;
      paintWeeks();
      paintPlan();
      paintFog(wind);
    },
    breeze: () => (!place || lifted === 1 ? 0 : place.wide ? 9 : 6),
    weekAt(x, y) {
      if (!place) return null;
      const { left, top } = scene.getBoundingClientRect();
      const board = place.boards.find((one) => y - top > one.top && y - top < one.base + 30);
      if (!board) return null;
      const week = board.from - board.past + Math.floor((x - left - place.gutter) / place.pitch);
      return week >= board.from && week < board.to ? week : null;
    },
  };
}

/** The words that the fog leaves in peace, with a little air around them. */
function wordsIn(scene: HTMLElement): Box[] {
  const { left, top } = scene.getBoundingClientRect();
  return [...scene.querySelectorAll(".mark, .what, .banner, #head, .lead:not([hidden])")].map((one) => {
    const box = one.getBoundingClientRect();
    return {
      left: box.left - left - 14,
      right: box.right - left + 14,
      top: box.top - top - 10,
      bottom: box.bottom - top + 10,
    };
  });
}

/** Missed sales are striped, like their part of the bars further down. */
function striped(pen: Pen, wide: boolean): CanvasPattern {
  const side = wide ? 8 : 4;
  const tile = document.createElement("canvas");
  tile.width = tile.height = side * 2;
  const ink = tile.getContext("2d")!;
  ink.scale(2, 2);
  ink.fillStyle = "#ff7a2f";
  ink.fillRect(0, 0, side, side);
  ink.strokeStyle = "#e05c14";
  ink.lineWidth = side / 2.83;
  for (const shift of [-side, 0, side]) {
    ink.beginPath();
    ink.moveTo(shift - side / 2, side + side / 2);
    ink.lineTo(shift + side + side / 2, -side / 2);
    ink.stroke();
  }
  const pattern = pen.createPattern(tile, "repeat")!;
  pattern.setTransform(new DOMMatrix().scale(0.5));
  return pattern;
}
