// @ts-check
// "Install everything" as a queue (spec 028): one step at a time, and a second press while one
// is going does nothing. The button is marked busy before the needs are asked, so the two presses
// cannot start a runtime and a download together. main.js draws it; the node tests drive it.

/** @typedef {import("./needs-view.js").Needs} Needs */
/** @typedef {ReturnType<typeof import("./needs-view.js").plannedSteps>[number]} Step */

/**
 * @typedef {{ busy: boolean, queue: Step[], failure: string | null }} InstallRun
 * What one press of "Install everything" is doing. `busy` from the press until the queue ends
 * or a step fails. `failure` is the words shown beside the button when it stops.
 */

/** The button's words while a press is going. It stays focusable: aria-disabled, not disabled. */
export const INSTALLING = "Installing…";
/** The tooltip while it is going, which is also why a further press does nothing. */
export const INSTALLING_WHY = "Installing what this graph needs…";

/** @returns {InstallRun} */
export function newInstall() {
  return { busy: false, queue: [], failure: null };
}

/**
 * What the button shows. Busy: "Installing…", with a reason so it is aria-disabled, and
 * `disabled` false so the keyboard keeps its focus.
 * @param {InstallRun} run @param {string} label the words when it is not going
 */
export function installAllFace(run, label) {
  if (run.busy) return { text: INSTALLING, why: INSTALLING_WHY, disabled: false };
  return { text: label, why: /** @type {string | null} */ (null), disabled: false };
}

/**
 * @typedef {{
 *   read: () => Promise<Needs | null>,
 *   refusal: (needs: Needs) => string | null,
 *   steps: (needs: Needs) => Step[],
 *   start: (step: Step) => Promise<"started" | "already" | "failed">,
 *   going: () => boolean,
 *   draw: () => void,
 *   got?: (needs: Needs) => void,
 *   notice?: (text: string) => void,
 * }} InstallIo
 */

/**
 * One press. Busy is set, and `draw` runs, before `read` is awaited, so a second call returns
 * at once. A refusal or a step that does not start clears the queue and the busy flag.
 * @param {InstallRun} run @param {InstallIo} io
 */
export async function pressInstallAll(run, io) {
  if (run.busy) return;
  run.busy = true;
  run.failure = null;
  io.draw();
  const needs = await io.read();
  if (!run.busy) return;
  if (!needs) {
    run.busy = false;
    io.draw();
    return;
  }
  io.got?.(needs);
  const refusal = io.refusal(needs);
  if (refusal) {
    run.busy = false;
    run.failure = refusal;
    io.draw();
    return;
  }
  if (needs.notice) io.notice?.(needs.notice);
  run.queue = io.steps(needs);
  await advanceInstall(run, io);
}

/**
 * Start the next queued step when none is going. An empty queue ends the press.
 * @param {InstallRun} run @param {InstallIo} io
 */
export async function advanceInstall(run, io) {
  if (io.going()) return;
  const next = run.queue.shift();
  if (!next) {
    run.busy = false;
    io.draw();
    return;
  }
  const result = await io.start(next);
  if (result !== "started" && result !== "already") {
    run.queue = [];
    run.busy = false;
    io.draw();
    return;
  }
  if (result === "already") return advanceInstall(run, io);
  io.draw();
}

/**
 * A step this press started has ended. A failure or a stop clears whatever is still queued
 * and ends the press, keeping `message` to show beside the button. A step that finished
 * leaves the queue for `advanceInstall`.
 * @param {InstallRun} run @param {string} outcome @param {string} [message]
 */
export function installStepEnded(run, outcome, message) {
  // A download the person started from a card is not this press: leave it to that card.
  if (!run.busy) return false;
  if (outcome !== "failed" && outcome !== "stopped") return false;
  run.queue = [];
  run.busy = false;
  if (message) run.failure = message;
  return true;
}
