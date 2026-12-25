/** Checked by `npm run check` only: the types of a running game have no way to the demand. */
import type { Game } from "../src/engine/game";
import type { Shop } from "../src/engine/shop";

export function sealed(game: Game, shop: Shop): void {
  // @ts-expect-error A running game has no demand.
  void game.wanted;
  // @ts-expect-error The log holds no lost sales.
  void game.log().lost;
  // @ts-expect-error Nor any cost.
  void game.log().cost;
  // @ts-expect-error Nor the planners.
  void game.planners;
  // @ts-expect-error What was wanted is not to be read off a shop.
  void shop.wanted;
  // @ts-expect-error Ordering gives nothing back.
  void game.order([]).sold;
  // @ts-expect-error The log can't be edited.
  game.log().sold[0]![0] = 1;
}
