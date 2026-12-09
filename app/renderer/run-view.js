// @ts-check
// What a run shows, as data: each card's state from the run's events, the offer each failure
// gets, and how far each install and download has gone. Events are the page's view of the
// protocol (app/protocol.d.ts's Page, generated from contracts/protocol.json); nothing here names
// a node or a runtime, and the page asks what an offer needs from the failed step's manifest.

import { sizeText } from "./words.js";

/** @typedef {import("../protocol.js").Page.Event} Event */
/** @typedef {import("../protocol.js").Page.Failure} Failure */
/** @typedef {import("../protocol.js").Page.Fit} Fit */
/** @typedef {import("../protocol.js").Page.Value} Value */
/** @typedef {import("../protocol.js").Page.Collection} Collection */
/**
 * A step run for each (spec 021): how many of its items are done, of how many, and whether any ran.
 * @typedef {{ done: number, of: number, ran: boolean }} Items
 */
/**
 * @typedef {"install" | "download" | "wait" | "retry"} Action
 * @typedef {{ action: Action, for?: "runtime" | "files" }} Offer
 * `waiting`: not reached yet; `queued`: reached, and waiting its turn for a device (spec 023).
 * @typedef {"waiting" | "queued" | "fitting" | "running" | "cached" | "done" | "failed" | "skipped" | "stopped"} Phase
 * @typedef {{ device?: string, card?: number, behind: import("../protocol.js").Page.Place }} Queued
 * @typedef {{ phase: Phase, fit?: Fit, stage?: string, progress?: { done: number | null, total: number | null, what: string },
 *   seconds?: number, peak_vram_mb?: number | null, failure?: Failure, offer?: Offer | null, note?: string,
 *   outputs?: Record<string, Value | Collection>, items?: Items, earlier?: boolean, queued?: Queued }} Card a card's state;
 *   `earlier`: from an earlier run, which a run up to other cards left as it was (spec 022); `queued`:
 *   what its step waits for, and behind which run's step
 * @typedef {"done" | "failed" | "stopped" | null} Ended
 * @typedef {{ ended: Ended, failure?: Failure }} RunEnd
 * @typedef {{ run: string | null, pending: number, presses: number[], pressed: number, early: Record<string, Event[]>,
 *   expected: string[], runs: Record<string, RunEnd>, seq: Record<string, number>, owner: Record<string, string>,
 *   cards: Record<string, Card>, ended: Ended, failure?: Failure, stopping: number, stopped: number,
 *   took: Record<string, Took> }} RunState
 *   Every run this page started (spec 023): `run` the newest, whose ending `ended` and `failure`
 *   say; `presses` the numbers of the presses the engine has not answered, in order, and `pending`
 *   how many they are; `pressed` the last press's number; `early` the events of a run whose
 *   run.start came before its answer while more than one press could be its own, held until the
 *   answer says which; `expected` the runs the engine answered whose run.start has not come; `seq`
 *   each run's place, its press's number; `owner` the run each card shows, the newest that named
 *   its step; `stopping` how many runs were going or starting when Stop was last pressed (0: not
 *   since a press); `stopped` the number of the last press a Stop covered; `took`, for a run whose
 *   run.start took the only press waiting before its answer came, what it took.
 * @typedef {{ cards: Record<string, Card | undefined>, owner: Record<string, string | undefined> }} Took
 *   the cards and owners of the steps a run took, as they were before, each card kept up to date
 *   with what its owner says since, should its press's answer name another run
 * @typedef {{ state: string, text: string, success?: boolean }} Line the bar's words and their state
 *   (`data-state`); `success`: a notice of what the person's action did ("Saved as …"), which a run's
 *   end replaces, where a refusal or a warning stays until the person acts (spec 028)
 */

/**
 * Every failure kind architecture.md's table declares (oneframe/errors.py, and the app's own in
 * app/main/failures.js); a test holds the two equal. A kind not here is one the page does not know.
 */
export const KINDS = new Set([
  "oom", "memory", "fetch", "missing", "node", "error", "died", "contract", "edge", "runtime", "files",
  "download", "store", "graph", "root", "request", "app", "engine",
]);

/** The failures one press can mend, by kind and reason (spec 017, requirement 5). */
const MENDS = /** @type {Record<string, Record<string, Offer>>} */ ({
  runtime: {
    not_installed: { action: "install" },
    out_of_date: { action: "install" },
    installing: { action: "wait", for: "runtime" },
  },
  files: {
    not_downloaded: { action: "download" },
    incomplete: { action: "download" },
    downloading: { action: "wait", for: "files" },
  },
});

/**
 * What the page offers for a failure: Install, Download, a wait for the job that is mending it,
 * Run again when the same run may succeed later, or nothing (its message and `next` say the rest).
 * @param {Pick<Failure, "kind" | "reason" | "retry">} failure
 * @returns {Offer | null}
 */
export function offerFor(failure) {
  if (!KINDS.has(failure.kind)) return null;
  const mend = MENDS[failure.kind]?.[failure.reason ?? ""];
  if (mend) return { ...mend };
  return failure.retry ? { action: "retry" } : null;
}

/** No run yet. @returns {RunState} */
export function idle() {
  return {
    run: null, pending: 0, presses: [], pressed: 0, early: {}, expected: [], runs: {}, seq: {}, owner: {}, cards: {}, ended: null,
    stopping: 0, stopped: 0, took: {},
  };
}

/**
 * Another graph opened, or a new one: no card is kept, nor how the last run ended, which was of
 * the graph before (spec 028: New clears a stale failure); the runs still going are followed to
 * their end, so Stop still stops them and the bar still counts them.
 * @param {RunState} state @returns {RunState}
 */
export function cleared(state) {
  const { failure: _failure, ...rest } = state;
  return { ...rest, cards: {}, owner: {}, took: {}, ended: null, stopping: going(state) ? state.stopping : 0 };
}

/**
 * Whether the card's step is held by a run still going.
 * @param {RunState} state @param {string} step
 */
export function held(state, step) {
  const run = state.owner[step];
  return run !== undefined && state.runs[run]?.ended === null;
}

/** Whether any run this page started goes, or is about to. @param {RunState} state */
export function going(state) {
  return state.pending > 0 || state.expected.length > 0 || Object.values(state.runs).some((r) => r.ended === null);
}

/**
 * The cards no run still going holds, kept as from an earlier run.
 * @param {RunState} state @returns {Record<string, Card>}
 */
function keptEarlier(state) {
  /** @type {Record<string, Card>} */
  const cards = {};
  for (const [step, card] of Object.entries(state.cards)) cards[step] = held(state, step) ? card : { ...card, earlier: true };
  return cards;
}

/**
 * The presses not yet answered, and how many; with none, the events held for a run no press owns
 * are not this page's, and go.
 * @param {RunState} state @param {number[]} presses @returns {RunState}
 */
const unanswered = (state, presses) => ({ ...state, presses, pending: presses.length, ...(presses.length ? {} : { early: {} }) });

/**
 * Run or Run to here was pressed: the press gets the next number (`pressed`), which is its run's
 * place among the runs. The cards no run still going holds are kept, as from an earlier run, until
 * its run says which it resets; another run's cards go on as they are.
 * @param {RunState} [state] @returns {RunState}
 */
export function starting(state = idle()) {
  const pressed = state.pressed + 1;
  return { ...unanswered(state, [...state.presses, pressed]), cards: keptEarlier(state), pressed, stopping: 0 };
}

/**
 * The engine answered press `press` (the oldest unanswered, unless named) with its run's id: the
 * run's place is that press's, whichever of the answer and the run.start comes first. A run.start
 * held until now, and the events after it, are applied now. A run whose run.start took this press
 * as the only one waiting, but which the answer does not name, was not this page's: it is no
 * longer followed.
 * @param {RunState} state @param {string} run @param {number} [press] @returns {RunState}
 */
export function started(state, run, press = state.presses[0]) {
  if (run in state.runs) {
    // Its run.start came first, and took its place: what it took is its own now.
    const { [run]: _took, ...took } = state.took;
    return run in state.took ? { ...state, took } : state;
  }
  if (!state.presses.includes(press)) {
    const taker = takerOf(state, press);
    if (taker === undefined) return state; // not a press waiting for an answer
    state = disowned(state, taker);
  }
  const held = state.early[run];
  const answered = unanswered({ ...state, seq: { ...state.seq, [run]: press } }, state.presses.filter((p) => p !== press));
  const { [run]: _held, ...early } = answered.early;
  let next = { ...answered, early, expected: [...state.expected, run] };
  for (const event of held ?? []) next = runView(next, event);
  return next;
}

/** The run whose run.start took `press` before the press's answer came, if one did. @param {RunState} state @param {number} press */
const takerOf = (state, press) => Object.keys(state.seq).find((other) => state.seq[other] === press);

/**
 * A run this page followed that it did not start: each card it took and still holds shows again
 * what its run before shows now, held by that run; a card a newer run took from it since is the
 * newer run's to give back so; and the bar follows the newest run left, saying how it ended
 * unless a Stop came since.
 * @param {RunState} state @param {string} run @returns {RunState}
 */
function disowned(state, run) {
  const { [run]: _run, ...runs } = state.runs;
  const { [run]: _seq, ...seq } = state.seq;
  const { [run]: was = { cards: {}, owner: {} }, ...kept } = state.took;
  /** @type {Record<string, Took>} */
  const took = {};
  for (const [taker, its] of Object.entries(kept)) {
    const cards = { ...its.cards };
    const owner = { ...its.owner };
    for (const step of Object.keys(was.cards)) {
      if (its.owner[step] === run) [cards[step], owner[step]] = [was.cards[step], was.owner[step]];
    }
    took[taker] = { cards, owner };
  }
  const back = Object.keys(was.cards).filter((step) => state.owner[step] === run);
  /** @type {Record<string, string>} */
  const owner = {};
  for (const [step, other] of Object.entries(state.owner)) if (other !== run) owner[step] = other;
  for (const step of back) if (was.owner[step] !== undefined) owner[step] = /** @type {string} */ (was.owner[step]);
  /** @type {Record<string, Card>} */
  const shown = { ...state.cards };
  for (const step of back) {
    const card = was.cards[step];
    if (card === undefined) delete shown[step];
    else shown[step] = card;
  }
  const next = { ...state, runs, seq, owner, took, cards: shown, expected: state.expected.filter((other) => other !== run) };
  const cards = keptEarlier(next);
  if (state.run !== run) return { ...next, cards };
  const newest = Object.keys(runs).reduce((a, b) => (seq[a] > seq[b] ? a : b), "");
  const ending = newest && state.stopping === 0 ? { ended: runs[newest].ended, failure: runs[newest].failure } : { ended: null, failure: undefined };
  const bar = { run: newest || null, ...ending };
  return { ...next, cards, ...bar };
}

/**
 * Stop was pressed: it stops every run this page started, and those about to start. The newest
 * run's ending, if it had one, is no longer what the bar says: a run that ends from now on says
 * its own, and a press that never starts is one the Stop stopped. With nothing going, nothing changes.
 * @param {RunState} state @returns {RunState}
 */
export function stopping(state) {
  if (!going(state)) return state; // nothing to stop: Stop is not offered then
  return {
    ...state, stopping: live(state) + state.pending + state.expected.length, stopped: state.pressed, ended: null, failure: undefined,
  };
}

/**
 * Whether a Stop covered press `press`: one made before it was pressed, whose run, if the engine
 * took it off its queue, never starts because the person stopped it. A later press does not undo it.
 * @param {RunState} state @param {number} press
 */
export function stoppedPress(state, press) {
  return press <= state.stopped;
}

/**
 * What the bar is told when press `press`'s graph.run is answered empty (taken off the engine's
 * queue): nothing when a Stop covered it, since the person stopped it and the bar's stop words say
 * so; else "The run was not started." (the engine's close took it), kept until the person acts.
 * @param {RunState} state @param {number} press @returns {Line | null}
 */
export function notStartedNotice(state, press) {
  return stoppedPress(state, press) ? null : { state: "", text: REFUSALS.notStarted };
}

/** How many runs this page started are going. @param {RunState} state */
const live = (state) => Object.values(state.runs).filter((r) => r.ended === null).length;

/**
 * The page's own refusals, which the bar keeps until the person acts again, as it keeps the
 * engine's (a ninth run, say: "8 runs are going, which is as many as can go at once. Press Stop
 * to end them, or wait for one to end.").
 */
export const REFUSALS = Object.freeze({
  notStarted: "The run was not started.",
  noName: "Give the graph a name to save it under.",
});

/** A failure as one line: its message and what to do. @param {Partial<Failure> | undefined} failure */
export const failureText = (failure) => [failure?.message, failure?.next].filter(Boolean).join(" ");

/**
 * What the bar says, in words: a `notice` (a refusal, or what the person's last action did) until
 * the person acts again, whatever the runs do meanwhile; else what the runs do; else nothing.
 * @param {RunState} state @param {Line | null} [notice] @returns {Line | null}
 */
export function statusLine(state, notice = null) {
  if (notice) return notice;
  const runs = live(state);
  const presses = state.pending + state.expected.length;
  if (state.stopping > 0 && going(state)) return { state: "running", text: "Stopping…" };
  if (presses > 0) return { state: "running", text: runs > 0 || presses > 1 ? "Starting another run…" : "Starting the run…" };
  if (runs > 1) return { state: "running", text: `${runs} runs are going…` };
  if (runs === 1) return { state: "running", text: "Running…" };
  if (state.ended === "done") return { state: "ready", text: "The run is done." };
  if (state.ended === "failed") return { state: "failed", text: `The run ended with a failure: ${failureText(state.failure)}` };
  // Stopped: the newest run, or, after a Stop, every press, even one whose run never started.
  if (state.ended === "stopped" || state.stopping > 0) {
    return { state: "", text: state.stopping > 1 ? "The runs were stopped." : "The run was stopped." };
  }
  return null;
}

/**
 * The bar's notice once a run has ended: a success notice gives way to the run's end line; a
 * refusal or a warning stays until the person acts (spec 028, requirement 8).
 * @param {Line | null} notice @returns {Line | null}
 */
export function afterRunEnd(notice) {
  return notice?.success ? null : notice;
}

/** The events that end a run. */
export const RUN_ENDS = new Set(["run.done", "run.failed", "run.stopped"]);

/**
 * Whether a key pressed is the person acting, as a click, a change or a submit is (spec 028): a
 * shortcut, a key with Ctrl, Alt or the system key, or Escape. Moving the focus, typing into a
 * field and the modifier keys alone are not.
 * @param {{ key: string, ctrlKey?: boolean, altKey?: boolean, metaKey?: boolean }} event
 */
export function isShortcut(event) {
  if (["Control", "Alt", "Meta", "Shift", "Tab", "CapsLock"].includes(event.key)) return false;
  if (event.key === "Escape") return true;
  return Boolean(event.ctrlKey || event.altKey || event.metaKey);
}

/**
 * A fit's slow warning in words (spec 028): how long, and from what, never "Warning: slow".
 * @param {Record<string, unknown> | null | undefined} warning @returns {string}
 */
export function slowText(warning) {
  if (!warning) return "";
  if (warning.kind !== "slow") return String(warning.message ?? warning.kind ?? "");
  const seconds = typeof warning.seconds === "number" ? Math.max(1, Math.round(warning.seconds)) : null;
  if (seconds === null) return "This may be slow: how long it takes on this machine is not known yet.";
  if (warning.basis === "measured") return `This may take about ${seconds} seconds on this machine, from the last fit.`;
  return `This may take about ${seconds} seconds, from the model's published timings.`;
}

/** The Stop button's words: "Stop all" while more than one run goes or is starting. @param {RunState} state */
export function stopLabel(state) {
  return live(state) + state.pending + state.expected.length > 1 ? "Stop all" : "Stop";
}

/**
 * What a device's slot is called, in words: "the card" on a machine with one graphics card, else a
 * card by its number, counted from 1 (spec 028).
 * @param {Queued} queued @param {number} [cards] how many cards the machine has, when known
 */
export function slotText(queued, cards) {
  if (queued.device === "cuda") return queued.card !== undefined && cards !== 1 ? `card ${queued.card + 1}` : "the card";
  if (queued.device === "cpu") return "the processor";
  if (queued.device === "engine") return "the engine";
  return String(queued.device);
}

/**
 * A press the engine refused (the oldest unanswered, unless named): no run comes of it, and the
 * cards it marked as from an earlier run show again what they showed, unless another press or run
 * has marked them since.
 * @param {RunState} state @param {RunState} before the state the press began from @param {number} [press]
 * @returns {RunState}
 */
export function refused(state, before, press = state.presses[0]) {
  if (!state.presses.includes(press)) {
    // A run.start took this press before its answer; no run came of it, so that run was not its.
    const taker = takerOf(state, press);
    if (taker !== undefined) state = disowned(state, taker);
  }
  const left = unanswered(state, state.presses.filter((p) => p !== press));
  const cards = { ...state.cards };
  if (left.pending === 0) {
    for (const [step, card] of Object.entries(cards)) {
      const was = before.cards[step];
      if (card.earlier && was && !was.earlier && card.phase === was.phase && !held(state, step)) cards[step] = was;
    }
  }
  return { ...left, cards };
}

/**
 * A step's outputs once one item of a for each is done: each port's collection, that item's value
 * put at its place.
 * @param {Record<string, Value | Collection> | undefined} outputs @param {Record<string, Value | Collection>} made
 * @param {number} item
 * @returns {Record<string, Value | Collection>}
 */
function placed(outputs, made, item) {
  /** @type {Record<string, Value | Collection>} */
  const out = { ...outputs };
  for (const [port, value] of Object.entries(made)) {
    if ("items" in value) continue; // a step run for each gives one value an item
    const held = out[port];
    const items = held && "items" in held ? [...held.items] : [];
    items[item] = value;
    out[port] = { type: value.type, items };
  }
  return out;
}

/** @param {Failure} failure @returns {Failure} */
const failureOf = (failure) => ({
  kind: failure.kind,
  ...(failure.reason === undefined ? {} : { reason: failure.reason }),
  message: failure.message,
  ...(failure.next === undefined ? {} : { next: failure.next }),
  retry: failure.retry,
  ...(failure.problems === undefined ? {} : { problems: failure.problems }),
});

/** A card no longer waiting its turn. @type {Partial<Card>} */
const UNQUEUED = { queued: undefined };

/**
 * The runs' state after one event. A run's events change only the cards it holds, so an older
 * run's late events never overwrite a newer one's (spec 023); events of a run this page did not
 * start are ignored.
 * @param {RunState} state @param {Event} event
 * @returns {RunState}
 */
export function runView(state, event) {
  const next = viewed(state, event);
  if (!("run" in event) || event.event === "run.start" || !(event.run in state.runs)) return next;
  // A card a run took from this one before its answer is kept as this run would show it, in case
  // that run is disowned and gives it back.
  const only = "step" in event && !event.event.startsWith("run.") ? String(event.step) : null;
  /** @type {Record<string, Took>} */
  const took = {};
  for (const [taker, its] of Object.entries(state.took)) {
    const steps = Object.keys(its.owner).filter((step) => its.owner[step] === event.run && (only === null || step === only));
    if (steps.length === 0) {
      took[taker] = its;
      continue;
    }
    const cards = { ...state.cards };
    const owner = { ...state.owner };
    for (const step of steps) {
      const card = its.cards[step];
      if (card === undefined) delete cards[step];
      else cards[step] = card;
      owner[step] = event.run;
    }
    const shadow = viewed({ ...state, cards, owner }, event).cards;
    const kept = { ...its.cards };
    for (const step of steps) kept[step] = shadow[step];
    took[taker] = { ...its, cards: kept };
  }
  return { ...next, took };
}

/** @param {RunState} state @param {Event} event @returns {RunState} */
function viewed(state, event) {
  if (!("run" in event)) return state;
  if (event.event === "run.start") {
    let guessed = false; // it took the only press waiting, before the answer could say it is that press's
    if (!(state.expected.includes(event.run) || event.run in state.runs)) {
      if (state.pending === 0) return state; // no press of this page's waits for a run
      // Come before its answer: its place is its press's, known only from the answer, unless one
      // press alone can be its own. Until then it and its events are held.
      if (state.pending > 1 || state.expected.length > 0 || Object.keys(state.early).length > 0) {
        return { ...state, early: { ...state.early, [event.run]: [event] } };
      }
      state = { ...unanswered(state, []), seq: { ...state.seq, [event.run]: state.presses[0] } };
      guessed = true;
    }
    const { seq } = state;
    const place = seq[event.run];
    /** Whether this run is newer than `other`, by the order Run was pressed. @param {string | null | undefined} other */
    const newer = (other) => other === undefined || other === null || other === event.run || (seq[other] ?? 0) < place;
    const runs = { ...state.runs, [event.run]: { ended: /** @type {Ended} */ (null) } };
    // It takes only the cards no newer run holds: a late run.start of an older run takes nothing back.
    const taken = event.order.filter((step) => newer(state.owner[step]));
    const owner = { ...state.owner };
    for (const step of taken) owner[step] = event.run;
    // Only the cards the run holds start again (spec 022); the others keep what they showed, as
    // from an earlier run unless a run still going holds them.
    const cards = keptEarlier({ ...state, runs, owner });
    for (const step of taken) cards[step] = { phase: "waiting" };
    const left = state.expected.filter((run) => run !== event.run);
    /** @type {Took} */
    const was = { cards: {}, owner: {} };
    for (const step of taken) [was.cards[step], was.owner[step]] = [state.cards[step], state.owner[step]];
    const took = guessed ? { ...state.took, [event.run]: was } : state.took;
    const moved = { ...state, expected: left, runs, owner, cards, took };
    // The bar follows the newest run.
    return newer(state.run) ? { ...moved, run: event.run, ended: null, failure: undefined } : moved;
  }
  if (!(event.run in state.runs)) {
    const early = state.early[event.run];
    return early ? { ...state, early: { ...state.early, [event.run]: [...early, event] } } : state;
  }
  const cards = { ...state.cards };
  /** Whether this run holds the step's card. @param {string} step */
  const holds = (step) => state.owner[step] === event.run;
  /** @param {string} step @param {Partial<Card>} change */
  const card = (step, change) => {
    cards[step] = { ...(cards[step] ?? { phase: "waiting" }), ...UNQUEUED, ...change };
  };
  // A step's own event, of a card a newer run now holds: that run's state stands.
  if (!event.event.startsWith("run.") && "step" in event && !holds(String(event.step))) return state;
  // One item of a step run for each: the card counts it, and is done only at the last.
  /** @param {{ step: string, item?: number, of?: number, outputs: Record<string, Value | Collection> }} ev @param {boolean} ran @param {Partial<Card>} change */
  const itemDone = (ev, ran, change) => {
    const was = cards[ev.step]?.items;
    const of = ev.of ?? 0;
    const items = { done: (was?.done ?? 0) + 1, of, ran: (was?.ran ?? false) || ran };
    const outputs = placed(cards[ev.step]?.outputs, ev.outputs, ev.item ?? 0);
    const last = items.done >= of;
    card(ev.step, { ...change, items, outputs, phase: last ? (items.ran ? "done" : "cached") : "running" });
  };
  /** The run ended: its own state, and the bar's when it is the newest. @param {Ended} ended @param {Failure} [failure] */
  const end = (ended, failure) => {
    const runs = { ...state.runs, [event.run]: { ended, ...(failure ? { failure } : {}) } };
    const newest = event.run === state.run ? { ended, failure } : {};
    return { ...state, runs, cards, ...newest };
  };
  switch (event.event) {
    case "node.queued": {
      const queued = { ...(event.device === undefined ? {} : { device: event.device }),
        ...(event.card === undefined ? {} : { card: event.card }), behind: event.behind };
      card(event.step, { phase: "queued", queued });
      break;
    }
    case "node.fit":
      card(event.step, { phase: "fitting", fit: event });
      break;
    case "node.start":
      card(event.step, { phase: "running", stage: undefined, progress: undefined });
      break;
    case "stage":
      card(event.step, { stage: event.message || event.stage });
      break;
    case "progress":
      card(event.step, { progress: { done: event.done, total: event.total, what: event.what } });
      break;
    case "node.oom":
      card(event.step, { note: event.message });
      break;
    case "node.step_oom":
      card(event.step, { note: event.message });
      break;
    case "node.cached":
      if (event.of !== undefined) itemDone(event, false, event.fit ? { fit: event.fit } : {});
      else card(event.step, { phase: "cached", outputs: event.outputs, ...(event.fit ? { fit: event.fit } : {}) });
      break;
    case "node.done":
      if (event.of === 0) {
        card(event.step, { phase: "done", seconds: 0, items: { done: 0, of: 0, ran: false }, outputs: event.outputs });
        break;
      }
      if (event.of !== undefined) {
        const was = cards[event.step]?.seconds ?? 0;
        itemDone(event, true, { seconds: was + event.seconds, peak_vram_mb: event.peak_vram_mb, ...(event.fit ? { fit: event.fit } : {}) });
        break;
      }
      card(event.step, {
        phase: "done", seconds: event.seconds, peak_vram_mb: event.peak_vram_mb, outputs: event.outputs,
        ...(event.fit ? { fit: event.fit } : {}),
      });
      break;
    case "node.failed": {
      const failure = failureOf(event);
      card(event.step, { phase: "failed", failure, offer: offerFor(failure) });
      break;
    }
    case "node.skipped": {
      const why = event.waited_on ? `Not run: ${event.waited_on} did not finish.` : (event.message ?? "Not run.");
      card(event.step, { phase: "skipped", note: why });
      break;
    }
    case "run.done":
      for (const [step, outputs] of Object.entries(event.outputs)) {
        if (holds(step) && cards[step] && !cards[step].outputs) card(step, { outputs });
      }
      return end("done");
    case "run.failed": {
      const failure = failureOf(event);
      // A failure no node.failed told: an edge's, or the engine's own. A step's card shows it.
      if (event.step && holds(event.step) && cards[event.step]?.phase !== "failed") {
        card(event.step, { phase: "failed", failure, offer: offerFor(failure) });
      }
      return end("failed", failure);
    }
    case "run.stopped":
      for (const [step, row] of Object.entries(cards)) {
        if (row.earlier || !holds(step)) continue;
        if (step === event.step || ["running", "fitting", "queued"].includes(row.phase)) card(step, { phase: "stopped" });
        else if (row.phase === "waiting") card(step, { phase: "skipped", note: "Not run: the run was stopped." });
      }
      return end("stopped");
    default:
      return state;
  }
  return { ...state, cards };
}

/**
 * @typedef {{ kind: "runtime" | "files", id: string, state: "running" | "done" | "failed" | "stopped",
 *   text: string, done: number | null, total: number | null, failure?: Failure, node?: string | null,
 *   bytes?: Record<string, number> }} Job a download's `bytes` are each file's so far, by sha256
 */

/**
 * The installs and downloads the page started, after one event: an install by its runtime, a
 * download by its job id.
 * @param {Record<string, Job>} jobs @param {Event} event
 * @returns {Record<string, Job>}
 */
export function jobView(jobs, event) {
  /** @param {string} key @param {Partial<Job> & Pick<Job, "kind" | "id">} change */
  const set = (key, change) => ({
    ...jobs,
    [key]: { ...(jobs[key] ?? { state: "running", text: "", done: null, total: null }), ...change },
  });
  switch (event.event) {
    case "runtime.start":
      return set(`runtime:${event.runtime}`, { kind: "runtime", id: event.runtime, state: "running", text: `Installing (${event.build})` });
    case "runtime.step":
      return set(`runtime:${event.runtime}`, {
        kind: "runtime", id: event.runtime, text: `Step ${event.index} of ${event.total}: ${event.message || event.step}`,
        done: event.index, total: event.total,
      });
    case "runtime.done":
      return set(`runtime:${event.runtime}`, { kind: "runtime", id: event.runtime, state: "done", text: `Installed in ${Math.round(event.seconds)} s` });
    case "runtime.failed":
      return set(`runtime:${event.runtime}`, {
        kind: "runtime", id: event.runtime, state: "failed", text: event.message, failure: failureOf(event),
      });
    case "runtime.stopped":
      return set(`runtime:${event.runtime}`, { kind: "runtime", id: event.runtime, state: "stopped", text: event.message });
    case "model.start":
      return set(`files:${event.job}`, {
        kind: "files", id: event.job, node: event.node, state: "running", text: `Downloading ${sizeText(event.bytes)}`,
        done: 0, total: event.bytes, bytes: {},
      });
    case "model.progress": {
      const job = jobs[`files:${event.job}`];
      if (!job) return jobs;
      const bytes = { ...job.bytes, [event.sha256]: event.bytes };
      return set(`files:${event.job}`, {
        kind: "files", id: event.job, bytes, done: Object.values(bytes).reduce((a, b) => a + b, 0),
        text: `${event.file ?? "a file"}: ${sizeText(event.bytes)}${event.total ? ` of ${sizeText(event.total)}` : ""}`,
      });
    }
    case "model.done":
      return set(`files:${event.job}`, { kind: "files", id: event.job, state: "done", text: "Downloaded" });
    case "model.failed":
      return set(`files:${event.job}`, { kind: "files", id: event.job, state: "failed", text: event.message, failure: failureOf(event) });
    case "model.stopped":
      return set(`files:${event.job}`, { kind: "files", id: event.job, state: "stopped", text: event.message });
    default:
      return jobs;
  }
}
