/**
 * The picture: the half year as one long shelf, one pack for each unit. Fog lies over all that a shop
 * can't know. Until the end it is given the shop's log and nothing else.
 */
import { weeksOf } from "./account";
import { $, el } from "./dom";
import { drawFog, type Air, type Box } from "./fog";
import type { ShelfLog } from "./messages";

const FOG = "#ebefe8";
/** Weeks before the game that a wide picture shows. */
const WEEKS_BEFORE = 6;
/** From this width of a week on, "at least 7 wanted" fits into it. Below that, the mark is "7+". */
const ROOM_FOR_WORDS = 34;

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
  /** Marks are "7+", which the page has to explain. */
  short: boolean;
  boards: Board[];
  words: Box[];
}

export interface Picture {
  /**
   * Read the sizes again: after a change of the window, of the text or of the font. Says whether the
   * marks are short, so that the page has to explain them.
   */
  measure(weeks: number): { short: boolean };
  /** `log` is null until the shop has opened, and `wanted` until the fog has lifted. */
  draw(log: ShelfLog | null, units: number, wanted: number[] | null): void;
  /** The played week at a point of the window, or null. */
  weekAt(x: number, y: number): number | null;
}

export function createPicture(): Picture {
  const scene = $("scene");
  const view = $<HTMLCanvasElement>("view");
  const pen = view.getContext("2d")!;
  let place: Layout;
  /** Safari runs the script before the styles are there. No shelf has a size then, so nothing is drawn. */
  let styled = false;

  function measure(weeks: number) {
    // The style sheet shows one long shelf on a wide page, and two on a narrow one.
    const shown = (kind: string) =>
      [...$("boards").querySelectorAll<HTMLElement>(kind)].filter((part) => part.offsetHeight > 0);
    const [rooms, rails] = [shown(".room"), shown(".rail")];
    styled = rooms.length > 0;
    if (!styled) return { short: false };
    const width = scene.clientWidth;
    const wide = rooms.length === 1;
    const gutter = parseFloat(getComputedStyle($("words")).paddingLeft);
    const past = wide ? WEEKS_BEFORE : 0;
    const each = weeks / rooms.length;
    const { left, top } = scene.getBoundingClientRect();
    const pitch = (width - 2 * gutter) / (each + past);
    place = {
      wide,
      width,
      height: scene.clientHeight,
      gutter,
      pitch,
      short: !wide || pitch < ROOM_FOR_WORDS,
      boards: rooms.map((room, i) => ({
        from: i * each,
        to: (i + 1) * each,
        past,
        top: room.offsetTop,
        room: room.offsetHeight,
        base: rails[i]!.offsetTop,
        rail: rails[i]!,
      })),
      words: [...scene.querySelectorAll(".mark, .what, .banner, #head, .lead:not([hidden])")].map((part) => {
        const box = part.getBoundingClientRect();
        return {
          left: box.left - left - 14,
          right: box.right - left + 14,
          top: box.top - top - 10,
          bottom: box.bottom - top + 10,
        };
      }),
    };
    const dots = Math.min(devicePixelRatio || 1, 2);
    view.width = Math.round(width * dots);
    view.height = Math.round(place.height * dots);
    pen.setTransform(dots, 0, 0, dots, 0, 0);
    return { short: place.short };
  }

  const boardOf = (week: number) =>
    place.boards.find((board) => week < board.to && week >= board.from - board.past)!;
  /** The left edge of a week. Weeks before the game count down from -1. */
  function leftOf(week: number): number {
    const board = boardOf(week);
    return place.gutter + (board.past + week - board.from) * place.pitch;
  }

  /**
   * How many packs stand side by side, and the height of one with the gap above it. One pack is one
   * unit for every product, so a fast one gets more packs side by side.
   */
  function pack(known: number, most: number) {
    const [air, tallest, least] = place.wide ? [52, 17, 9] : [22, 8.5, 5.5];
    const room = place.boards[0]!.room - air;
    let across = 1;
    while (across < 5 && room / Math.ceil(known / across) < least) across++;
    return { across, tall: Math.min(tallest, room / Math.ceil(most / across)) };
  }

  function draw(log: ShelfLog | null, units: number, wanted: number[] | null): void {
    if (!styled) return;
    const { wide, short, width, height, pitch, boards } = place;
    const weeks = log ? weeksOf(log) : [];
    const before = log?.before ?? [];
    const coming: number[] = [];
    if (log && weeks.length < log.weeks) {
      const [arriving, following] = log.transit.at(-1)!;
      coming.push(log.shelf.at(-1)! + arriving, following, units);
      coming.length = Math.min(3, log.weeks - weeks.length);
    }

    // Only what the shop knows decides the size, or the picture would tell more than the fog hides.
    const known = Math.max(8, ...before, ...weeks.map((week) => week.start), ...coming);
    const { across, tall } = pack(known, Math.max(known, ...(wanted ?? [])));

    const ground = pen.createLinearGradient(0, 0, 0, height);
    ground.addColorStop(0, "#1f6a49");
    ground.addColorStop(0.5, "#17573c");
    ground.addColorStop(1, "#0b2e20");
    pen.fillStyle = ground;
    pen.fillRect(0, 0, width, height);

    // ---- packs: from the bottom up, and side by side from the left ----
    const inset = pitch * 0.09;
    const seam = across > 1 ? Math.min(2, pitch * 0.05) : 0;
    const wideOf = (pitch - 2 * inset - seam * (across - 1)) / across;
    const gap = tall > 9 ? 2.5 : Math.min(1.5, tall * 0.3);
    type Paint = (x: number, y: number, w: number, h: number) => void;
    const stack = (week: number, from: number, to: number, paint: Paint) => {
      const [left, base] = [leftOf(week) + inset, boardOf(week).base];
      for (let k = from; k < to; k++) {
        const [row, column] = [Math.floor(k / across), k % across];
        const x = left + column * (wideOf + seam);
        paint(x, base - (row + 1) * tall + gap, wideOf, tall - gap);
      }
    };
    const round = wide ? 2 : 1;
    const solid =
      (colour: string | CanvasPattern, foot: string): Paint =>
      (x, y, w, h) => {
        pen.fillStyle = colour;
        pen.beginPath();
        pen.roundRect(x, y, w, h, round);
        pen.fill();
        if (h > 6) {
          const shade = Math.min(5.2, h * 0.36);
          pen.fillStyle = foot;
          pen.fillRect(x, y + h - shade, w, shade);
        }
      };
    const hollow =
      (colour: string, thick: number, dashes: number[] = [], paper = ""): Paint =>
      (x, y, w, h) => {
        if (paper) {
          pen.fillStyle = paper;
          pen.fillRect(x, y, w, h);
        }
        pen.strokeStyle = colour;
        pen.lineWidth = thick;
        pen.setLineDash(dashes);
        pen.beginPath();
        pen.roundRect(x + thick / 2, y + thick / 2, w - thick, h - thick, round);
        pen.stroke();
      };

    before.slice(wide ? -WEEKS_BEFORE : before.length).forEach((sold, i) => {
      pen.globalAlpha = 0.4 + 0.1 * i;
      stack(i - WEEKS_BEFORE, 0, sold, solid("#5e9478", "rgb(8 40 26 / 25%)"));
    });
    pen.globalAlpha = 1;
    const sold = solid("#f6faf4", "rgb(12 46 32 / 15%)");
    const kept = hollow("#a3c7b1", wide ? 1.5 : 1);
    weeks.forEach((week, t) => {
      stack(t, 0, week.sold, sold);
      stack(t, week.sold, week.start, kept);
      if (wanted) stack(t, week.sold, wanted[t]!, solid(striped(pen, wide), "rgb(130 40 0 / 20%)"));
    });
    pen.setLineDash([]);

    // ---- fog, with a mark on every week that ended empty ----
    const marks: Box[] = [];
    const words: HTMLElement[] = [];
    const topOf = (week: number, packs: number) =>
      boardOf(week).base - Math.ceil(packs / across) * tall;
    if (!wanted) {
      weeks.forEach((week, t) => {
        if (!week.endedEmpty) return;
        const low = topOf(t, week.start) - (wide ? 9 : 4);
        const high = low - (short ? 15 : 48);
        const left = leftOf(t);
        marks.push({ left: left + 1, right: left + pitch - 1, top: high - 2, bottom: low + 4 });
        const count = week.nothingToSell ? "?" : `${week.sold}${short ? "+" : ""}`;
        const number = el("b", {}, count);
        number.style.fontSize = `${Math.min(short ? 15 : 24, pitch / (0.6 * count.length))}px`;
        const text = short
          ? [number]
          : week.nothingToSell
            ? ["nobody", number, "knows"]
            : ["at least", number, "wanted"];
        const mark = el("span", { class: short ? "short" : "" }, ...text);
        mark.style.left = `${left + pitch / 2}px`;
        mark.style.top = `${low}px`;
        words.push(mark);
      });
      const sky = {
        width,
        colour: FOG,
        gap: wide ? 7 : 5,
        step: wide ? 8 : 4,
        words: place.words,
        margin: wide ? 90 : 34,
        marks,
      };
      boards.forEach((board, i) => {
        const hidden = Array.from({ length: board.to - board.from }, (_, k) => {
          const week = weeks[board.from + k];
          if (!week) return Infinity;
          return week.endedEmpty ? topOf(board.from + k, week.start) - 2 : -Infinity;
        });
        const air: Air = {
          top: i === 0 ? 0 : boards[i - 1]!.base,
          bottom: board.base,
          left: place.gutter,
          pitch,
          hiddenAbove: [...Array<number>(board.past).fill(-Infinity), ...hidden],
          bank: i > 0 ? null : wide ? { low: board.top + 34, sway: 30 } : { low: board.top + 10, sway: 20 },
        };
        drawFog(pen, sky, air, i);
      });
    }
    $("marks").replaceChildren(...words);

    // ---- known stock stands in the fog as outlines, in the week in which it can be sold ----
    const paper = "rgb(235 239 232 / 90%)";
    const dashes = wide ? [4, 3] : [2.5, 1.5];
    const looks = [
      hollow("#2a5a42", wide ? 1.75 : 1.25, [], paper),
      hollow("#2a5a42", wide ? 1.5 : 1, dashes, paper),
      hollow("#0c2419", wide ? 2 : 1.25, dashes, "#fff"),
    ];
    coming.forEach((packs, i) => stack(weeks.length + i, 0, packs, looks[i]!));
    pen.setLineDash([]);
    if (log) label(log, units);
  }

  function label(log: ShelfLog, units: number): void {
    const now = log.sold.length;
    const following = log.transit.at(-1)![1];
    for (const board of place.boards) {
      const names: HTMLElement[] = [];
      const put = (x: number, text: string, kind = "") => {
        const name = el("span", { class: kind }, text);
        name.style.left = `${x}px`;
        names.push(name);
      };
      if (board.past) put(place.gutter + (board.past / 2) * place.pitch, "sold before you", "past");
      for (let t = board.from; t < board.to; t++) {
        const middle = leftOf(t) + place.pitch / 2;
        if (t < now) put(middle, String(t + 1));
        else if (t === now) put(middle, place.wide ? `week ${t + 1}` : String(t + 1), "now");
        else if (t === now + 1) put(middle, `+${following}`, "due");
        else if (t === now + 2) put(middle, `+${units}`, "due");
      }
      board.rail.replaceChildren(...names);
    }
  }

  function weekAt(x: number, y: number): number | null {
    if (!styled) return null;
    const { left, top } = scene.getBoundingClientRect();
    const board = place.boards.find((one) => y - top > one.top && y - top < one.base + 30);
    if (!board) return null;
    const week = board.from - board.past + Math.floor((x - left - place.gutter) / place.pitch);
    return week >= board.from && week < board.to ? week : null;
  }

  return { measure, draw, weekAt };
}

/** Missed sales are striped, like their part of the bars further down. */
function striped(pen: CanvasRenderingContext2D, wide: boolean): CanvasPattern {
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
