/** The page: one visitor, one shelf, 26 weeks. */
import { firstPlayed, settings, weeksPlayed } from "../../bundle/shop.json";
import { $, drawn, el } from "./dom";
import { showForecasts, showPrices } from "./ending";
import { createKeeper, type Trouble } from "./keeper";
import type { Ending, ShelfLog } from "./messages";
import { createPicture } from "./picture";
import { savedOrders, saveOrders } from "./saved";
import { monday, showTable } from "./table";
import { average, before, euro, KEY, outcome, week, type Piece } from "./words";

const product = new URLSearchParams(location.search).get("product");
const keeper = createKeeper(product);
const picture = createPicture();
/** A later order would arrive after the end, so the last two weeks run by themselves. */
const ORDERS = weeksPlayed - 2;
const MOST = 999;
<<<<<<< HEAD
/** After the last order, the button for orders lifts the fog. Not before nobody pressed it for so long. */
=======
/** After the last order the same button lifts the fog, once nobody has pressed it for this long. */
>>>>>>> game-page
const PAUSE = 500;

const units = $<HTMLInputElement>("units");
const opening = { head: $("head").textContent, lead: $("lead").textContent };
const still = matchMedia("(prefers-reduced-motion: reduce)");

let log: ShelfLog | null = null;
let ending: Ending | null = null;
/** What the visitor would order now. Null stands for the usual amount. */
let order: number | null = null;
/** What the page said last, to go back to after a look at another week. */
let latest: readonly Piece[] = [];
let busy = false;
/** Until then, in milliseconds since the page opened, the button does nothing. */
let resting = 0;
const isOver = (one: ShelfLog) => one.sold.length === one.weeks;

// ---- asking the shop ----

/** Plays all these orders. False if the shop didn't answer, and then the page has said so. */
async function ask(orders: number[], lift = false): Promise<boolean> {
  busy = true;
  const all = orders.length < ORDERS ? orders : [...orders.slice(0, ORDERS), 0, 0];
  saveOrders(product, all);
  try {
    ({ log, ending } = await keeper.ask(all, lift));
  } catch (trouble) {
    fail(trouble as Trouble, all, lift);
    return false;
  } finally {
    busy = false;
  }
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
  $("desk").classList.add("broken");
  $("trouble").hidden = false;
  $("wrong").textContent = WRONG[trouble] + kept;
  $("retry").textContent = made ? "Go on" : "Try again";
  $("retry").onclick = async () => {
    if (busy || !(await ask(orders, lift))) return;
    show();
    settle();
  };
}

// ---- what the page shows ----

function show(text?: readonly Piece[]): void {
  if (!log) return;
  const now = log.sold.length;
  const over = isOver(log);
  order ??= log.ordered.slice(0, ORDERS).at(-1) ?? log.transit[0]![0];

  $("main").classList.toggle("done", ending !== null);
  $("scene").classList.toggle("lit", ending !== null);
  $("limit").hidden = ending === null;
  if (ending) {
    const { head, tail, limit } = outcome(log, ending);
    $("head").textContent = head;
    $("lead").replaceChildren(...drawn(tail));
    $("limit").textContent = limit;
    showForecasts(log, ending);
    showPrices(ending, settings.lostSaleCosts, settings.holdCost);
  } else {
    $("head").textContent = opening.head;
    $("lead").textContent = opening.lead;
  }

  latest = text ?? (ending ? KEY : now > 0 ? week(log, now - 1) : [before(log)]);
  tell(latest);
  const [arriving, following] = log.transit[now]!;
  $("facts").replaceChildren(
    fact("On the shelf", String(log.shelf[now]!)),
    ...(over ? [] : [fact("Arrives now", String(arriving)), fact("Next week", String(following))]),
  );
  const left = log.shelf.slice(1).reduce((a, b) => a + b, 0);
  // While every shelf had something left, the shop knows that it missed nobody.
  const missed = log.endedEmpty.includes(true)
    ? el("span", { class: "unknown" }, el("span", {}, "nobody knows"))
    : euro(0);
  $("money").replaceChildren(
    fact("Stock left over, so far", euro(settings.holdCost * left)),
    fact("Missed sales, so far", missed),
  );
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
  buttons();
  if (over && inForm) $("go").focus();
  else if (typing) units.select();

  const [store, name] = log.product.split("-");
  $("shelf").textContent =
    `This shelf: product ${name} in store ${store}, from the week of ${monday(firstPlayed, 0, true)} ` +
    `to that of ${monday(firstPlayed, log.weeks - 1, true)}.`;
  measure();
}

const fact = (name: string, value: string | Node) =>
  el("div", {}, el("dt", {}, name), el("dd", {}, value));
const tell = (text: readonly Piece[]) => $("said").replaceChildren(...drawn(text));
const draw = () => picture.draw(log, order ?? 0, ending?.wanted ?? null);
function measure(): void {
  $("key").hidden = !picture.measure(weeksPlayed).short;
  draw();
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
  draw();
}

/** On a phone the order bar lies over the page: scroll until it leaves the week and the stock free. */
function reveal(): void {
  const covered = $("facts").getBoundingClientRect().bottom + 8 - $("form").getBoundingClientRect().top;
  if (getComputedStyle($("form")).position === "sticky" && covered > 0) {
    scrollBy({ top: covered, behavior: still.matches ? "auto" : "smooth" });
  }
}

/** After a change that took away the button in use, a keyboard goes on from what matters now. */
function settle(): void {
  $("scene").scrollIntoView({ block: "start" });
  $(ending ? "head" : "go").focus({ preventScroll: true });
}

// ---- playing ----

/** Orders the same amount once, until a week ends with an empty shelf, or to the end. */
async function play(until: "once" | "empty" | "end"): Promise<void> {
  if (busy || !log || isOver(log)) return;
  const from = log.sold.length + 1;
  const amount = order!;
  const times = until === "end" ? ORDERS - log.sold.length : 1;
  do {
    if (!(await ask([...log.ordered, ...Array<number>(times).fill(amount)]))) return;
  } while (until === "empty" && !isOver(log) && !log.endedEmpty.at(-1));

  const now = log.sold.length;
  const text = week(log, now - 1);
  if (isOver(log)) {
    text.unshift(`Weeks ${now - 1} and ${now} ran by themselves, too late for an order. `);
  } else if (now > from) {
    text.unshift(`Weeks ${from} to ${now} went by. `);
  }
  show(text);
  reveal();
  if (isOver(log)) resting = performance.now() + PAUSE;
}

async function lift(): Promise<void> {
  if (busy || !log || !(await ask(log.ordered, true))) return;
  show();
  settle();
}

async function afresh(): Promise<void> {
  if (busy || !(await ask([]))) return;
  order = null;
  show();
  settle();
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!log || !isOver(log)) return void play("once");
  // A finger that goes on clicking after the last order still means orders, and not the fog.
  if (performance.now() < resting) resting = performance.now() + PAUSE;
  else void lift();
});
$("again").addEventListener("click", () => void play("empty"));
$("rush").addEventListener("click", () => void play("end"));
$("afresh").addEventListener("click", () => void afresh());
$("replay").addEventListener("click", (event) => {
  event.preventDefault();
  void afresh();
});
$("less").addEventListener("click", () => setOrder(order! - 1));
$("more").addEventListener("click", () => setOrder(order! + 1));
units.addEventListener("input", () => setOrder(units.valueAsNumber));
units.addEventListener("focus", () => units.select());
units.addEventListener("blur", buttons);

/** A week under the pointer, or a tapped one, says its numbers in full. */
function look(event: MouseEvent): void {
  const at = picture.weekAt(event.clientX, event.clientY);
  if (log && !busy && at !== null && at < log.sold.length) tell(week(log, at, ending));
}
$("scene").addEventListener("pointermove", look);
$("scene").addEventListener("click", look);
$("scene").addEventListener("pointerleave", () => tell(latest));

// ---- the start ----

async function start(): Promise<void> {
  const orders = savedOrders(product);
  if (!(await ask(orders)) || !log) return;
  const now = log.sold.length;
  show(now ? ["Your shelf is as you left it. ", ...week(log, now - 1)] : undefined);
}

// Another width, larger letters and a font that came late all move the words that the fog leaves free.
measure();
new ResizeObserver(() => requestAnimationFrame(measure)).observe($("scene"));
void document.fonts.ready.then(measure);
void start();
