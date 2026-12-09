// @ts-check
// What a graph needs before it can run, as the page shows it (spec 028): the engine's graph.needs
// answer (oneframe/needs.py) turned into the words of "Install everything this graph needs", the
// per-card Install and Download buttons, and the refusals they meet. Pure, so the node tests check
// it without a browser; main.js draws it.

import { sizeText, sizeWithRuntime } from "./words.js";

/** @typedef {Exclude<import("../protocol.js").Page.Answer<"graph.needs">, import("../protocol.js").Page.Stopped>} Needs */
/** @typedef {import("../protocol.js").Page.Need} Need */

/** What one press of "Install everything" starts, in order: the runtimes, then the files. */
const INSTALLABLE = new Set(["not_installed", "out_of_date", "moved"]);

/** The action's name, the same on its button and in what is said of it. */
export const INSTALL_ALL = "Install everything this graph needs";

/**
 * Whether a press would install a runtime whose size is not measured. Its bytes are null, and
 * they are not added into the total.
 * @param {Needs} needs
 */
export function unmeasuredRuntime(needs) {
  return needs.items.some((item) => item.kind === "runtime" && item.bytes === null && INSTALLABLE.has(item.state));
}

/**
 * The size a press would write, in words: "1.3 GB"; "1.3 GB, plus a runtime whose size isn't
 * measured yet" when an installable runtime has no size; "size not yet measured" when none is.
 * @param {Needs} needs
 */
export function totalText(needs) {
  if (needs.items.length === 0) return "";
  const known = needs.items.some((item) => item.bytes !== null);
  if (!known) return "size not yet measured";
  return sizeWithRuntime(needs.bytes, unmeasuredRuntime(needs));
}

/**
 * The button's words, with the total: "Install everything this graph needs (1.3 GB)".
 * @param {Needs | null} needs
 */
export function installAllLabel(needs) {
  const total = needs ? totalText(needs) : "";
  return total ? `${INSTALL_ALL} (${total})` : INSTALL_ALL;
}

/**
 * Why "Install everything" cannot be pressed now, or null when it can: nothing to install, an
 * install or download already going, or a run using one of its runtimes.
 * @param {Needs | null} needs @param {(runtime: string) => boolean} inUse @param {boolean} busy
 * @returns {string | null}
 */
export function installAllWhy(needs, inUse, busy) {
  if (!needs) return "Open a graph to see what it needs.";
  if (needs.items.length === 0) return "Everything this graph needs is installed.";
  if (busy) return "An install or a download is going; wait for it to end.";
  if (needs.items.some((item) => item.kind === "runtime" && inUse(item.id))) return inUseText("install");
  return null;
}

/**
 * What a press meets before anything starts: the drive too short for it, or a runtime that cannot
 * be installed here. Null when it may go on.
 * @param {Needs} needs @returns {string | null}
 */
export function refusalOf(needs) {
  const blocked = needs.items.find((item) => item.state === "blocked" || item.state === "unknown");
  if (blocked) return itemRefusal(blocked);
  const short = /** @type {{ message?: string, next?: string } | null} */ (needs.short);
  return short ? [short.message, short.next].filter(Boolean).join(" ") : null;
}

/**
 * What one press starts, in order: each runtime to install, then each node's files to download.
 * @param {Needs} needs
 * @returns {Array<{ kind: "runtime", id: string } | { kind: "files", id: string, checkpoint: string | null }>}
 */
export function plannedSteps(needs) {
  const runtimes = needs.items.filter((item) => item.kind === "runtime" && INSTALLABLE.has(item.state))
    .map((item) => ({ kind: /** @type {const} */ ("runtime"), id: item.id }));
  const files = needs.items.filter((item) => item.kind === "files")
    .map((item) => ({ kind: /** @type {const} */ ("files"), id: item.id, checkpoint: item.checkpoint ?? null }));
  return [...runtimes, ...files];
}

/**
 * What a step's card needs of the kind its offer mends.
 * @param {Needs | null} needs @param {string} step @param {"runtime" | "files"} kind
 * @returns {Need | undefined}
 */
export function needOf(needs, step, kind) {
  return needs?.items.find((item) => item.kind === kind && item.steps.includes(step));
}

/**
 * What one item's own button meets before it starts: it cannot be installed here, or the drive is
 * too short for it alone. Null when it may go on.
 * @param {Need | undefined} need @returns {string | null}
 */
export function itemRefusal(need) {
  if (!need) return null;
  if (need.state === "blocked" || need.state === "unknown") return need.why ?? `${need.title} cannot be installed here.`;
  const short = /** @type {{ message?: string, next?: string } | null} */ (need.short);
  return short ? [short.message, short.next].filter(Boolean).join(" ") : null;
}

/**
 * A card's Install or Download button's words, with its size: "Install (4.7 GB)".
 * @param {string} word @param {Need | undefined} need
 */
export function offerLabel(word, need) {
  if (!need) return word;
  return `${word} (${need.bytes === null ? "size not yet measured" : sizeText(need.bytes)})`;
}

/**
 * The refusal an install or remove meets while a run uses the runtime (spec 028, requirement 7).
 * @param {"install" | "remove"} doing
 */
export function inUseText(doing) {
  return `A run is using this runtime. Press Stop, then ${doing} it.`;
}
