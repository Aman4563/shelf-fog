/**
 * The page's one clock. All that moves is drawn from here, so one place decides when nothing is drawn: if
 * a visitor asks for less movement, while the tab is hidden or the shelf is out of sight, and when nothing
 * changes any more.
 */

/** A movement with an end, such as a week that passes. */
export interface Film {
  ms: number;
  /** So much faster the wind blows meanwhile, in pixels a second. */
  gust: number;
  /** Sets the picture to a moment of the film, from 0 to 1. A short film may be over before it is seen. */
  at(moment: number): void;
}

export interface Motion {
  /** Something has changed. It is drawn at the end of this task, or as soon as the shelf can be seen. */
  redraw(): void;
  /** Shows films one after another and then calls `end`. Without movement that is at once. */
  show(films: Film[], end: () => void): void;
  /** Goes to the end of the films that run, at once. */
  finish(): void;
  readonly runs: boolean;
}

/** The least time from one picture to the next, in milliseconds. Weather needs fewer than a film. */
const PACE = { film: 1000 / 60, weather: 1000 / 30 };
/** Without a touch for so long the fog comes to rest and spares the battery, until the next touch. */
const REST = 60_000;
/** The wind doesn't start, change or stop at once. */
const INERTIA = 400;
const CALM = 0.2;
const TOUCHES = ["pointerdown", "pointermove", "keydown", "wheel", "scroll"];

/** `paint` draws the picture. `breeze` is how fast the wind blows by itself: 0 where there is no fog. */
export function createMotion(
  scene: Element,
  paint: (wind: number) => void,
  breeze: () => number,
): Motion {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let inSight = true;
  /** Something has changed since the last picture. */
  let changed = false;
  /** How far the wind has blown the fog, in pixels, and how fast it blows. */
  let wind = 0;
  let speed = 0;
  let touched = performance.now();
  let films: Film[] = [];
  let spent = 0;
  let then: () => void = () => {};
  /** When the last picture was drawn, or null if time has stood still since then. */
  let last: number | null = null;
  let frame = 0;

  const seen = () => inSight && !document.hidden;

  /** One click can change many things, and all of them together get one picture. */
  function redraw(): void {
    if (!changed) queueMicrotask(draw);
    changed = true;
    wake();
  }
  function draw(): void {
    if (changed && seen()) picture(performance.now());
  }

  /**
   * Lets time pass until now, for the wind and the films, and draws all that is new. So a picture that a
   * click asked for is also the next one of the weather, and the frame after it has nothing left to do.
   */
  function picture(now: number): void {
    if (last !== null) {
      const passed = Math.max(now - last, 0);
      last = now;
      const aim = (now - touched < REST ? breeze() : 0) + (films[0]?.gust ?? 0);
      speed += (aim - speed) * (1 - Math.exp(-passed / INERTIA));
      wind += (speed * passed) / 1000;
      roll(passed);
    }
    changed = false;
    paint(wind);
  }

  /** Asks for the next picture, if there will be anything new on it. */
  function wake(): void {
    if (frame !== 0 || still.matches || !seen()) return;
    const blows = breeze() > 0 && (performance.now() - touched < REST || speed > CALM);
    if (films.length > 0 || blows) frame = requestAnimationFrame(step);
    else last = null;
  }

  function step(now: number): void {
    frame = 0;
    const pace = films.length > 0 ? PACE.film : PACE.weather;
    last ??= now;
    // A screen isn't exact to the millisecond.
    if (now - last > pace - 5) picture(now);
    wake();
  }

  /** Lets time pass for the films, and leaves out those that nobody would have seen. */
  function roll(passed: number): void {
    if (films.length === 0) return;
    spent += passed;
    while (films.length > 0 && spent >= films[0]!.ms) spent -= films.shift()!.ms;
    if (films.length > 0) films[0]!.at(spent / films[0]!.ms);
    else then();
  }

  function finish(): void {
    if (films.length === 0) return;
    films = [];
    then();
  }

  /** After a change of what may move. The time in between doesn't count, so a film goes on where it was. */
  function begin(): void {
    cancelAnimationFrame(frame);
    frame = 0;
    last = null;
    draw(); // what has changed meanwhile
    wake();
  }
  new IntersectionObserver((entries) => {
    inSight = entries.at(-1)!.isIntersecting;
    if (!inSight) finish(); // nobody would see it, and what comes after it must not wait
    begin();
  }).observe(scene);
  document.addEventListener("visibilitychange", begin);
  still.addEventListener("change", () => {
    finish();
    begin();
  });
  const touch = () => {
    touched = performance.now();
    wake();
  };
  for (const kind of TOUCHES) addEventListener(kind, touch, { passive: true, capture: true });

  return {
    redraw,
    finish,
    show(all, end) {
      finish();
      if (all.length === 0 || still.matches || !inSight) return end();
      [films, spent, then] = [all, 0, end];
      last = performance.now();
      films[0]!.at(0);
      wake();
    },
    get runs() {
      return films.length > 0;
    },
  };
}
