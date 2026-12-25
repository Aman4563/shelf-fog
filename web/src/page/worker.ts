/**
 * Runs the shops. It alone loads what people wanted and what the planners know. To the page it gives the
 * visitor's own shop log, and the end only when the page lifts the fog after the last week.
 */
import demandFile from "../../bundle/demand.json?url";
import shopFile from "../../bundle/shop.json?url";
import studyFile from "../../bundle/study.json?url";
import type { DemandData, ShopData } from "../engine/game";
import { createHalfYear, type HalfYear } from "./halfyear";
import type { Answer, Ask, Reply } from "./messages";
import type { StudyData } from "./study";

const page = self as unknown as Worker; // the types of a worker's own scope don't fit beside a page's

/** The browser refuses a file with other contents than the page was built with. */
async function load<T>(file: string, integrity: string): Promise<T> {
  const answer = await fetch(file, { integrity });
  if (!answer.ok) throw new Error(`${file}: ${answer.status}`);
  return answer.json() as Promise<T>;
}
const files = Promise.all([
  load<ShopData>(shopFile, SHOP_INTEGRITY),
  load<DemandData>(demandFile, DEMAND_INTEGRITY),
  load<StudyData>(studyFile, STUDY_INTEGRITY),
]);
files.catch(() => {}); // whoever asks is told

let half: HalfYear | null = null;
let opened: string | null = null;

page.onmessage = async ({ data: ask }: MessageEvent<Ask>) => {
  const say = (reply: Reply) => page.postMessage({ id: ask.id, ...reply } satisfies Answer);
  try {
    const [shop, demand, study] = await files;
    const played = half?.log().ordered ?? [];
    const goesOn = ask.product === opened && played.every((units, week) => units === ask.orders[week]);
    if (!half || !goesOn) half = createHalfYear(shop, demand, study, ask.product);
    opened = ask.product;
    for (const units of ask.orders.slice(goesOn ? played.length : 0)) half.play(units);
    say({ log: half.log(), ending: ask.lift ? half.ending() : null });
  } catch (error) {
    half = null;
    say({ trouble: String(error) });
  }
};
