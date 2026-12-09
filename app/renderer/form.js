// @ts-check
// A node's settings form, as data: one control per param of its manifest, drawn by its type
// (contracts/vocabulary.json's param types), with its bounds, choices and default, and whether the
// person set it. The page draws the controls (main.js); a test reads them without a browser.

import { isSet } from "./graph-model.js";
import { joinAnd } from "./words.js";

/** @typedef {import("../protocol.js").Page.Manifest} Manifest */
/** @typedef {import("./graph-model.js").Graph} Graph */
/**
 * @typedef {{ name: string, type: string, control: "number" | "checkbox" | "select" | "text" | "photo" | "json" | "unknown",
 *   label: string, doc: string, min: number | null, max: number | null, step: number | "any" | null,
 *   choices: string[], choiceLabels: Record<string, string>, default: unknown, value: unknown, set: boolean }} Control
 *   `choiceLabels`: a choice as a person reads it, where its manifest names it ("Base+" for base_plus)
 */

/** The control each param type is drawn with. */
const CONTROLS = /** @type {const} */ ({
  int: "number",
  float: "number",
  bool: "checkbox",
  choice: "select",
  string: "text",
  file: "photo",
  json: "json", // a text area holding JSON, the keyboard's way into any structured value (spec 020)
});

/** @param {unknown} value @returns {Record<string, string>} */
const labelsOf = (value) => (value !== null && typeof value === "object" && !Array.isArray(value)
  ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, String(v)])) : {});

/** A choice as a person reads it. @param {Control} control @param {string} choice */
export const choiceText = (control, choice) => control.choiceLabels[choice] ?? choice;

/** @param {unknown} value @returns {number | null} */
const bound = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);

/**
 * The controls of a step's form: one per param of its manifest, in the manifest's order.
 * @param {Manifest} manifest @param {Graph} graph @param {string} step
 * @returns {Control[]}
 */
export function formModel(manifest, graph, step) {
  const params = /** @type {Record<string, Record<string, unknown>>} */ (manifest.params ?? {});
  const given = graph.nodes[step]?.params ?? {};
  return Object.entries(params).map(([name, row]) => {
    const type = String(row.type ?? "");
    const set = isSet(graph, step, name);
    return {
      name,
      type,
      control: CONTROLS[/** @type {keyof typeof CONTROLS} */ (type)] ?? "unknown",
      label: String(row.label || name),
      doc: String(row.doc ?? ""),
      min: bound(row.min),
      max: bound(row.max),
      step: type === "int" ? 1 : type === "float" ? "any" : null,
      choices: Array.isArray(row.choices) ? row.choices.map(String) : [],
      choiceLabels: labelsOf(row.choice_labels),
      default: row.default ?? null,
      value: set ? given[name] : (row.default ?? null),
      set,
    };
  });
}

/**
 * What the person typed or chose, as the param's value, or why it is not one. The engine checks
 * every value again (check_param); this answers at once, while the person types.
 * @param {Control} control @param {string | boolean} input
 * @returns {{ value: unknown } | { problem: string }}
 */
export function readControl(control, input) {
  if (control.control === "checkbox") return { value: Boolean(input) };
  const text = String(input).trim();
  if (control.control === "number") {
    if (text === "") return { problem: `${control.label} needs a number.` };
    const value = Number(text);
    if (!Number.isFinite(value)) return { problem: `${control.label} needs a number.` };
    if (control.type === "int" && !Number.isInteger(value)) return { problem: `${control.label} needs a whole number.` };
    if (control.min !== null && value < control.min) return { problem: `${control.label} is at least ${control.min}.` };
    if (control.max !== null && value > control.max) return { problem: `${control.label} is at most ${control.max}.` };
    return { value };
  }
  if (control.control === "json") {
    let value;
    try {
      value = JSON.parse(text);
    } catch (error) {
      return { problem: `${control.label} is not JSON: ${error instanceof Error ? error.message : String(error)}` };
    }
    if (value === null || typeof value !== "object" || Array.isArray(value)) {
      return { problem: `${control.label} should be a JSON object, in braces.` };
    }
    return { value }; // its shape is the engine's to check (oneframe/ports.py), on Run
  }
  if (control.control === "select" && !control.choices.includes(text)) {
    return { problem: `${control.label} is one of ${joinAnd(control.choices.map((c) => choiceText(control, c)), "or")}.` };
  }
  return { value: text };
}

/**
 * @typedef {{ step: string, control: string, text: string, where: string }} Blocker what keeps a
 *   graph from running: `text` what is missing, by the label the card shows ("Photo still needs a
 *   file."); `where` where to mend it ("Pick one on the Photo card."); `control` the param's name
 */

/**
 * What keeps the graph from running that the page sees at once, before the engine is asked
 * (spec 028, requirement 4): each param with no value and no default. The engine's plan checks
 * the rest when Run is pressed, and says it in the same words (graph.py).
 * @param {(node: string) => Manifest | undefined} manifestOf
 * @param {Graph} graph @param {(step: string) => string} cardOf a step's card, as its heading reads
 * @returns {Blocker[]}
 */
export function cannotRun(manifestOf, graph, cardOf) {
  /** @type {Blocker[]} */
  const found = [];
  for (const [step, row] of Object.entries(graph.nodes)) {
    const manifest = manifestOf(row.node);
    if (!manifest) continue;
    for (const control of formModel(manifest, graph, step)) {
      if (control.value !== null && control.value !== undefined) continue;
      const file = control.type === "file";
      found.push({
        step, control: control.name,
        text: `${control.label} still needs ${file ? "a file" : "a value"}.`,
        where: `${file ? "Pick one" : "Set it"} on the ${cardOf(step)} card.`,
      });
    }
  }
  return found;
}
