/** The page: one visitor, one shelf, 26 weeks. */
import { firstPlayed, settings, weeksPlayed } from "../../bundle/shop.json";
import { upTo } from "./account";
import { $, drawn, el } from "./dom";
import { showForecasts, showPrices } from "./ending";
import { smooth } from "./fog";
import { createKeeper, type Trouble } from "./keeper";
import type { Ending, ShelfLog } from "./messages";
import { createMotion, type Film } from "./motion";
import { createPicture } from "./picture";
import { load, save } from "./saved";
import { showShelves } from "./shelves";
import { monday, showTable } from "./table";
import { average, before, euro, KEY, outcome, week, type Piece } from "./words";

const keeper = createKeeper(new URLSearchParams(location.search).get("product"));
const picture = createPicture();
const motion = createMotion($("scene"), picture.paint, picture.breeze);
/** A later order would arrive after the end, so the last two weeks run by themselves. */
const ORDERS = weeksPlayed - 2;
const MOST = 999;
/** After the last single order the same button lifts the fog, once nobody has pressed it for this long. */
const PAUSE = 500;

const units = $<HTMLInputElement>("units");
const opening = { head: $("head").textContent, lead: $("lead").textContent };
const still = matchMedia("(prefers-reduced-motion: reduce)");
const wide = matchMedia("(min-width: 60rem)");

let log: ShelfLog | null = null;
let ending: Ending | null = null;
/** What the visitor would order now. Null stands for the usual amount. */
let order: number | null = null;
/** What the page said last, to go back to after a look at another week. */
let latest: readonly Piece[] = [];
/** Whether the button lifts the fog now, and until when it does nothing yet, in the page's milliseconds. */
let lifts = false;
let resting = 0;
/** The shop doesn't answer, and the page has said so. */
let stuck = false;
const isOver = (one: ShelfLog) => one.sold.length === one.weeks;

// ---- asking the shop ----

/**
 * What a visitor asks for is done one after another. A click while the shop still answers waits for a
 * moment and isn't lost. While something moves nobody waits: a click ends the movement.
 */
let turn: Promise<void> = Promise.resolve();
function next(act: () => Promise<void>): void {
  motion.finish();
  turn = turn.finally(() => {
    motion.finish();
    return act();
  });
}

/** Plays all these orders. False if the shop didn't answer, and then the page has said so. */
async function ask(orders: number[], lift = false): Promise<boolean> {
  const all = orders.length < ORDERS ? orders : [...orders.slice(0, ORDERS), 0, 0];
  if (log) save(log.product, { orders: all, lifted: lift });
  try {
    ({ log, ending } = await keeper.ask(all, lift));
  } catch (trouble) {
    fail(trouble as Trouble, all, lift);
    return false;
  }
  stuck = false;
  $("trouble").hidden = true;
  $("desk").classList.remove("opening", "broken");
  return true;
}

const WRONG: Record<Trouble, string> = {
  "no worker": "The shop couldn’t open in this browser.",
  "no data": "A data file is missing, or it isn’t the one that this page was made for.",
  "no answer": "The shop stopped answering.",
};

function fail(trouble: Trouble, orders: number[], lift: boolean): void {
  const made = Math.min(orders.length, ORDERS);
  const kept = made > 1 ? ` Your ${made} orders are kept.` : made ? " Your order is kept." : "";
  stuck = true;
  $("desk").classList.add("broken");
  $("trouble").hidden = false;
  $("wrong").textContent = WRONG[trouble] + kept;
  $("retry").textContent = made ? "Go on" : "Try again";
  $("retry").onclick = () => next(() => (log ? go(orders, lift) : start()));
}

// ---- what the page shows ----

function show(text?: readonly Piece[]): void {
  if (!log) return;
  const now = log.sold.length;
  const over = isOver(log);
  order ??= log.ordered.slice(0, ORDERS).at(-1) ?? log.transit[0]![0];

  $("main").classList.toggle("done", ending !== null);
  $("scene").classList.toggle("lit", ending !== null);
  $("limit").hidden = $("signpost").hidden = ending === null;
  if (ending) {
    const { head, tail, limit } = outcome(log, ending);
    $("head").textContent = head;
    $("lead").replaceChildren(...drawn(tail));
    $("limit").textContent = limit;
    $("every").textContent = `See all ${ending.opened.shelves} together`;
    showForecasts(log, ending);
    showPrices(ending, settings.lostSaleCosts, settings.holdCost);
    showShelves(ending.shelves, log.product);
  } else {
    $("head").textContent = opening.head;
    $("lead").textContent = opening.lead;
  }

  latest = text ?? (ending ? KEY : now > 0 ? week(log, now - 1) : [before(log)]);
  tell(latest);
  if (!motion.runs) count(log);
  key(log);
  showTable(log, firstPlayed, ending?.wanted ?? null);
  $("table").hidden = false;

  $("ask").replaceChildren(
    el("b", {}, over ? "Half a year is over" : `Order for week ${now + 3}`),
    now ? "" : el("span", { class: "early" }, `Before you: ${average(log)} a week. `),
    over ? "This is all the shop will ever know." : "Takes two weeks to arrive.",
  );
  const typing = document.activeElement === units;
  const inForm = $("form").contains(document.activeElement);
  for (const id of ["less", "units", "more", "again", "rush"]) $(id).hidden = over;
  $("afresh").hidden = now === 0;
  $("prices").hidden = now > 0;
  lifts = over;
  buttons();
  if (over && inForm) $("go").focus();
  else if (typing) units.select();

  const [store, name] = log.product.split("-");
  $("shelf").textContent =
    `This shelf: product ${name} in store ${store}, from the week of ${monday(firstPlayed, 0, true)} ` +
    `to that of ${monday(firstPlayed, log.weeks - 1, true)}.`;
  place();
  measure();
}

/** The numbers of the desk. While weeks go by they go along. */
function count(one: ShelfLog): void {
  const now = one.sold.length;
  const [arriving, following] = one.transit[now]!;
  $("facts").replaceChildren(
    fact("On the shelf", String(one.shelf[now]!)),
    ...(isOver(one) ? [] : [fact("Arrives now", String(arriving)), fact("Next week", String(following))]),
  );
  const left = one.shelf.slice(1).reduce((a, b) => a + b, 0);
  // While every shelf had something left, the shop knows that it missed nobody.
  const missed = one.endedEmpty.includes(true)
    ? el("span", { class: "unknown" }, el("span", {}, "nobody knows"))
    : euro(0);
  $("money").replaceChildren(
    fact("Stock left over, so far", euro(settings.holdCost * left)),
    fact("Missed sales, so far", missed),
  );
}

const fact = (name: string, value: string | Node) =>
  el("div", {}, el("dt", {}, name), el("dd", {}, value));
const tell = (text: readonly Piece[]) => $("said").replaceChildren(...drawn(text));

/** Sets the picture to where the game stands. A film that runs does that at its end. */
function place(): void {
  if (!motion.runs) picture.show({ log, units: order ?? 0, wanted: ending?.wanted ?? null });
}
function redraw(): void {
  place();
  motion.redraw();
}
function measure(): void {
  // On a phone the last sentence would push the shelf down, so there it stands below the picture.
  const above = $("words").contains($("limit"));
  if (wide.matches && !above) $("lead").after($("limit"));
  if (!wide.matches && above) $("signpost").before($("limit"));
  const { short, empty } = picture.measure(weeksPlayed);
  $("key").hidden = !short;
  if (empty || !motion.runs) motion.redraw(); // else the film draws the next picture anyway
}

/** What the short marks of a narrow picture mean. */
function key({ sold, endedEmpty, nothingToSell }: ShelfLog): void {
  const last = sold.findLast((_, t) => endedEmpty[t] && !nothingToSell[t]);
  $("key").replaceChildren(
    ...(last === undefined
      ? [
          el("span", {}, el("i"), "on the shelf"),
          el("span", {}, el("i", { class: "way" }), "on its way"),
        ]
      : [el("span", {}, el("b", {}, `${last}+`), ` means at least ${last} wanted`)]),
  );
}

/** Safari forgets a click if the words under it are put in anew, so they stay unless they change. */
function write(id: string, words: string): void {
  if ($(id).textContent !== words) $(id).textContent = words;
}

function buttons(): void {
  if (!log) return;
  if (document.activeElement !== units || Number(units.value) !== order) units.value = String(order);
  write("go", isOver(log) ? "Lift the fog" : `Order ${order}`);
  write("again", `${order} every week until the shelf is empty`);
  write(
    "rush",
    log.sold.length
      ? `Run the rest with ${order} a week`
      : `No time? Run all ${log.weeks} weeks with ${order}.`,
  );
}

function setOrder(wish: number): void {
  if (Number.isNaN(wish)) return;
  order = Math.min(MOST, Math.max(0, Math.round(wish)));
  buttons();
  if (motion.runs) motion.finish(); // it ends with the new order
  else redraw();
}

/** On a phone the order bar lies over the page: scroll until it leaves the shelf and the week free. */
function reveal(): void {
  if (wide.matches) return;
  const covered = $("said").getBoundingClientRect().bottom + 8 - $("till").getBoundingClientRect().top;
  if (covered > 0) scrollBy({ top: covered, behavior: still.matches ? "auto" : "smooth" });
}

/** After a change that took away the button in use, a keyboard goes on from what matters now. */
function settle(): void {
  $("scene").scrollIntoView({ block: "start", behavior: motion.runs ? "smooth" : "auto" });
  $(ending ? "head" : "go").focus({ preventScroll: true });
}

// ---- what moves ----

/** Milliseconds for a week: for one that was ordered, for the last two, and for one of many. */
const WEEK = { one: 400, last: 250, many: 125 };
const LIFT = 3600;

/** One film for each week that went by since week `from`. */
function passing(from: number, ms: (week: number) => number): Film[] {
  return Array.from({ length: log!.sold.length - from }, (_, i) => {
    const then = upTo(log!, from + i + 1);
    let begun = false;
    return {
      ms: ms(from + i),
      gust: 60,
      at(moment) {
        if (!begun) {
          picture.show({ log: then, units: order!, wanted: null });
          count(then);
        }
        begun = true;
        picture.pass(moment);
      },
    };
  });
}

/**
 * The fog lifts, and then the new words come. They are on the page from the first moment, for whoever
 * hears it and doesn't see it. Only a copy of the old ones goes away slowly.
 */
function lifting(then: ShelfLog, wanted: readonly number[]): { film: Film; end: () => void } {
  const old = $("title").cloneNode(true) as HTMLElement;
  old.className = "old";
  old.inert = true;
  old.ariaHidden = "true";
  for (const one of [old, ...old.querySelectorAll("[id]")]) one.removeAttribute("id");
  const fresh = [...document.querySelectorAll<HTMLElement>("#title, #know .limit, #signpost, #table, .after")];
  let begun = false;
  return {
    film: {
      ms: LIFT,
      gust: 80,
      at(moment) {
        if (!begun) {
          $("scene").append(old);
          picture.show({ log: then, units: 0, wanted });
        }
        begun = true;
        picture.lift(moment);
        old.style.opacity = String(1 - smooth(moment / 0.1));
        for (const one of fresh) one.style.opacity = String(smooth((moment - 0.84) / 0.16));
      },
    },
    end() {
      old.remove();
      for (const one of fresh) one.style.opacity = "";
      redraw();
    },
  };
}

// ---- playing ----

/** Goes to where these orders lead, without a film. */
async function go(orders: number[], lift = false): Promise<void> {
  if (!(await ask(orders, lift))) return;
  if (orders.length === 0) order = null;
  show();
  settle();
}

/** Orders the same amount once, until a week ends with an empty shelf, or to the end. */
async function play(until: "once" | "empty" | "end", amount: number): Promise<void> {
  if (!log || stuck) return;
  if (isOver(log)) {
    resting = performance.now() + PAUSE; // it was one click more than there are orders
    return;
  }
  const from = log.sold.length;
  const times = until === "end" ? ORDERS - from : 1;
  do {
    if (!(await ask([...log.ordered, ...Array<number>(times).fill(amount)]))) return;
  } while (until === "empty" && !isOver(log) && !log.endedEmpty.at(-1));

  const now = log.sold.length;
  const text = week(log, now - 1);
  if (isOver(log)) {
    text.unshift(`Weeks ${now - 1} and ${now} ran by themselves, too late for an order. `);
  } else if (now > from + 1) {
    text.unshift(`Weeks ${from + 1} to ${now} went by. `);
  }
  if (until === "once") {
    // The page says at once what happened, and the shelf shows it.
    if (isOver(log)) resting = performance.now() + PAUSE;
    motion.show(
      passing(from, (t) => (t === from ? WEEK.one : WEEK.last)),
      () => {
        count(log!);
        redraw();
      },
    );
    show(text);
  } else {
    motion.show(
      passing(from, () => WEEK.many),
      () => {
        show(text);
        reveal();
      },
    );
  }
  reveal();
}

async function lift(): Promise<void> {
  if (!log || stuck || ending || !(await ask(log.ordered, true))) return;
  const { film, end } = lifting(log, ending!.wanted);
  motion.show([film], end);
  show();
  settle();
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!log) return;
  if (!lifts) return plays("once");
  // A finger that goes on clicking after the last order still means orders, and not the fog.
  if (performance.now() < resting) resting = performance.now() + PAUSE;
  else next(lift);
});
/** The button counts as it was when it was pressed. */
function plays(until: "once" | "empty" | "end"): void {
  const amount = order!;
  next(() => play(until, amount));
}
$("again").addEventListener("click", () => plays("empty"));
$("rush").addEventListener("click", () => plays("end"));
for (const id of ["afresh", "replay"]) $(id).addEventListener("click", () => next(() => go([])));
$("less").addEventListener("click", () => setOrder(order! - 1));
$("more").addEventListener("click", () => setOrder(order! + 1));
units.addEventListener("input", () => setOrder(units.valueAsNumber));
units.addEventListener("focus", () => units.select());
units.addEventListener("blur", buttons);

/** A week under the pointer, or a tapped one, says its numbers in full. */
function look(event: MouseEvent): void {
  const at = picture.weekAt(event.clientX, event.clientY);
  if (log && !motion.runs && at !== null && at < log.sold.length) tell(week(log, at, ending));
}
$("scene").addEventListener("pointermove", look);
$("scene").addEventListener("click", (event) => {
  const onward = ending !== null && motion.runs; // while the fog lifts, it only means: go on to the end
  motion.finish();
  if (!onward) look(event);
});
$("scene").addEventListener("pointerleave", () => tell(latest));

// Whoever clicks anywhere or presses any key has seen enough of what moves.
$("main").addEventListener("click", motion.finish);
addEventListener("keydown", ({ repeat }) => {
  if (!repeat) motion.finish();
});

// ---- the start ----

async function start(): Promise<void> {
  if (!(await ask([])) || !log) return; // the answer says which shelf it is
  const { orders, lifted } = load(log.product);
  if (orders.length > 0 && !(await ask(orders, lifted))) return;
  const now = log.sold.length;
  show(now && !ending ? ["Your shelf is as you left it. ", ...week(log, now - 1)] : undefined);
}

// Another width, larger letters and a font that came late all move the words that the fog leaves free.
measure();
new ResizeObserver(() => requestAnimationFrame(measure)).observe($("scene"));
void document.fonts.ready.then(measure);
next(start);
