/** The same as the picture, as a table. */
import { weeksOf } from "./account";
import { $, el } from "./dom";
import type { ShelfLog } from "./messages";

const DAY = 86_400_000;
/** Made once, because making them takes longer than all the dates of a table. */
const [SHORT, LONG] = [
  new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }),
  new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }),
];
/** The Monday that a week begins with. Weeks before the game count down from -1. */
export const monday = (first: string, week: number, year = false): string =>
  (year ? LONG : SHORT).format(Date.parse(first) + 7 * week * DAY);

/** As many as a wide picture shows. */
const WEEKS_BEFORE = 6;

export function showTable(log: ShelfLog, first: string, wanted: number[] | null): void {
  const heads = ["Week", "Came in", "On the shelf", "Sold", "Left", "Wanted"];
  if (wanted) heads.push("Missed");
  heads.push("You ordered");
  $("columns").replaceChildren(
    el("tr", {}, ...heads.map((head) => el("th", { scope: "col" }, head))),
  );

  const row = (name: string, week: number, kind: string, cells: (string | number | HTMLElement)[]) =>
    el(
      "tr",
      { class: kind },
      el("th", { scope: "row" }, `${name} `, el("small", {}, monday(first, week))),
      ...cells.map((cell) => (cell instanceof HTMLElement ? cell : el("td", {}, String(cell)))),
    );
  const blank = (n: number) => Array<string>(n).fill("–");
  const [weeks, now] = [weeksOf(log), log.sold.length];

  const before = log.before
    .slice(-WEEKS_BEFORE)
    .map((sold, i) => row("before you", i - WEEKS_BEFORE, "ahead", ["–", "–", sold, ...blank(heads.length - 4)]));
  const played = weeks.map((week, t) => {
    const wants = wanted
      ? [wanted[t]!, wanted[t]! - week.sold]
      : week.endedEmpty
        ? [el("td", { class: "guess" }, el("span", {}, week.nothingToSell ? "not known" : `at least ${week.sold}`))]
        : [week.sold];
    // The last two orders would arrive after the end, so none are made.
    const ordered = t < log.weeks - 2 ? week.ordered : "–";
    return row(String(t + 1), t, "", [week.arrived, week.start, week.sold, week.left, ...wants, ordered]);
  });
  const ahead: HTMLElement[] = [];
  if (now < log.weeks) {
    const [arriving, following] = log.transit[now]!;
    const start = log.shelf[now]! + arriving;
    ahead.push(row(String(now + 1), now, "ahead", [arriving, start, ...blank(4)]));
    if (now + 1 < log.weeks) ahead.push(row(String(now + 2), now + 1, "ahead", [following, ...blank(5)]));
  }
  $("rows").replaceChildren(...before, ...played, ...ahead);
}
