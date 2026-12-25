/**
 * What the page's planners know from a shop of all 599 shelves of the study: last year's season, and how
 * far above their forecast to order. A planner learns both from all shelves of its shop together.
 */
import type { Shared, ShopData, View } from "../engine/game";
import { seasonFactors } from "../engine/planner";
import type { Bill, Opened } from "./messages";

/** `web/bundle/study.json`, without what it says about its source. */
export interface StudyData {
  shelves: number;
  /** What a shelf sold in each week on record, on average, and the level of each order. */
  planners: Record<View, { averages: number[]; levels: number[] }>;
  opened: Opened;
  /** For each product: what its planners would have left over and missed, had they expected no season. */
  withoutSeason: Record<string, Record<View, Bill>>;
}

/** The season of a shop is that of a shelf that sold the average. A morning knows the weeks before it. */
export function learned({ firstWeek, history }: ShopData, { planners }: StudyData): Record<View, Shared> {
  const before = history.sold[0]!.length;
  const of = ({ averages, levels }: StudyData["planners"][View]): Shared => ({
    levels,
    seasons: levels.map((_, week) => {
      const sold = averages.slice(0, before + week);
      return seasonFactors([sold], [sold.map(() => true)], firstWeek);
    }),
  });
  return { none: of(planners.none), floor: of(planners.floor), "all-sales": of(planners["all-sales"]) };
}
