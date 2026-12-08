// @ts-check
// The page's models (spec 017), checked without a browser: each is a plain module under
// app/renderer/ that uses neither Node nor the DOM, so these tests import it as it is.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { choiceText, formModel, readControl } from "../../app/renderer/form.js";
import { feeds, isSet, openGraph, resetParam, setParam } from "../../app/renderer/graph-model.js";
import { readNpz } from "../../app/renderer/npz.js";
import {
  KINDS, REFUSALS, cleared, failureText, going, held, jobView, offerFor, refused, runView, slotText, started, starting, statusLine,
  notStartedNotice, stopLabel, stoppedPress, stopping,
} from "../../app/renderer/run-view.js";
import { REPO_ROOT } from "../../app/main/paths.js";

/** @typedef {import("../../app/protocol.js").Page.Manifest} Manifest */

const FIXTURES = path.join(path.dirname(fileURLToPath(import.meta.url)), "fixtures");

/** A test manifest with one param of each type the engine knows. @type {Manifest} */
const EVERY_PARAM = {
  id: "test.every_param",
  version: "1",
  title: "Every param",
  category: "convert",
  inputs: { image: "Image" },
  outputs: { points: { type: "PointMap[frame=camera]", trust: "predicted" } },
  params: {
    count: { type: "int", default: 4, min: 1, max: 9, label: "Count" },
    scale: { type: "float", default: 0.5, min: 0, max: 2 },
    flip: { type: "bool", default: false },
    mode: { type: "choice", choices: ["fast", "fine"], default: "fine" },
    note: { type: "string", default: "" },
    photo: { type: "file", label: "Photo" },
  },
};

test("a settings form is drawn from a manifest", () => {
  let graph = openGraph({ nodes: { step: { node: EVERY_PARAM.id } }, edges: [{ from: "a.image", to: "step.image" }] });
  const controls = formModel(EVERY_PARAM, graph, "step");
  assert.deepEqual(controls.map((c) => [c.name, c.type, c.control]), [
    ["count", "int", "number"],
    ["scale", "float", "number"],
    ["flip", "bool", "checkbox"],
    ["mode", "choice", "select"],
    ["note", "string", "text"],
    ["photo", "file", "photo"],
  ]);
  const by = Object.fromEntries(controls.map((c) => [c.name, c]));
  assert.deepEqual([by.count.min, by.count.max, by.count.step, by.count.default], [1, 9, 1, 4]);
  assert.deepEqual([by.scale.min, by.scale.max, by.scale.step, by.scale.default], [0, 2, "any", 0.5]);
  assert.deepEqual(by.mode.choices, ["fast", "fine"]);
  assert.equal(by.mode.default, "fine");
  assert.equal(by.count.label, "Count");
  assert.equal(by.note.label, "note"); // a param without a label is named by its key
  assert.ok(controls.every((c) => !c.set), "nothing is set until the person sets it");
  assert.equal(by.count.value, 4, "an unset param shows its default");
  assert.deepEqual(feeds(graph, "step", "image"), { from: "a.image", to: "step.image" });

  // Typed values are read within the manifest's bounds before they reach the graph.
  assert.deepEqual(readControl(by.count, "12"), { problem: "Count is at most 9." });
  assert.deepEqual(readControl(by.count, "2.5"), { problem: "Count needs a whole number." });
  // The choices as a person reads them, joined in plain English (spec 028).
  assert.deepEqual(readControl(by.mode, "slow"), { problem: "mode is one of fast or fine." });
  const labelled = { ...by.mode, choiceLabels: { fine: "Fine detail" } };
  assert.deepEqual(readControl(labelled, "slow"), { problem: "mode is one of fast or Fine detail." });
  assert.equal(choiceText(labelled, "fine"), "Fine detail");
  assert.equal(choiceText(labelled, "fast"), "fast", "a choice without a label is shown as it is");
  const typed = readControl(by.count, "7");
  assert.ok("value" in typed);

  const before = graph;
  graph = setParam(graph, "step", "count", typed.value);
  assert.equal(isSet(before, "step", "count"), false, "an edit leaves the graph it was given as it was");
  const set = Object.fromEntries(formModel(EVERY_PARAM, graph, "step").map((c) => [c.name, c]));
  assert.equal(set.count.set, true);
  assert.equal(set.count.value, 7);
  assert.deepEqual(graph.nodes.step.params, { count: 7 });

  graph = resetParam(graph, "step", "count");
  assert.deepEqual(graph.nodes.step.params, {}, "reset removes the value from the graph");
  assert.equal(formModel(EVERY_PARAM, graph, "step")[0].set, false);
});

test("a json param is edited as text and read back as an object", () => {
  const manifest = { ...EVERY_PARAM, params: { clicks: { type: "json", of: "Clicks", label: "Clicks" } } };
  let graph = openGraph({ nodes: { step: { node: manifest.id } }, edges: [] });
  const [control] = formModel(manifest, graph, "step");
  assert.equal(control.control, "json");
  assert.match(String(/** @type {{ problem: string }} */ (readControl(control, "{ width: 8 }")).problem), /^Clicks is not JSON/);
  assert.deepEqual(readControl(control, "[1, 2]"), { problem: "Clicks should be a JSON object, in braces." });
  const clicks = { width: 8, height: 6, points: [{ x: 1, y: 2, positive: true }], boxes: [] };
  const read = readControl(control, JSON.stringify(clicks, null, 2));
  assert.deepEqual(read, { value: clicks });
  graph = setParam(graph, "step", "clicks", /** @type {{ value: unknown }} */ (read).value);
  assert.deepEqual(graph.nodes.step.params, { clicks });
  assert.deepEqual(formModel(manifest, graph, "step")[0].value, clicks);
});

test("the form has a control for every param type in the contract", () => {
  const vocabulary = JSON.parse(readFileSync(path.join(REPO_ROOT, "contracts", "vocabulary.json"), "utf8"));
  const types = Object.keys(vocabulary.param_types);
  assert.ok(types.length > 0, "the contract names param types");
  for (const type of types) {
    const manifest = { ...EVERY_PARAM, params: { only: { type, choices: ["a"], default: null } } };
    const graph = openGraph({ nodes: { step: { node: manifest.id } }, edges: [] });
    const [control] = formModel(manifest, graph, "step");
    assert.notEqual(control.control, "unknown", `the page has no control for the param type ${type}`);
  }
});

test("the npz reader reads what numpy writes", async () => {
  // The arrays tests/app/fixtures/npz/README.md says numpy was given.
  const points = Float32Array.from({ length: 36 }, (_, i) => i / 4 - 2);
  const valid = Uint8Array.from({ length: 12 }, (_, i) => (i % 3 !== 0 ? 1 : 0));
  for (const name of ["stored.npz", "deflated.npz"]) {
    const bytes = readFileSync(path.join(FIXTURES, "npz", name));
    const arrays = await readNpz(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
    assert.deepEqual([...arrays.keys()].sort(), ["points", "valid"], name);
    const p = /** @type {import("../../app/renderer/npz.js").NpyArray} */ (arrays.get("points"));
    const v = /** @type {import("../../app/renderer/npz.js").NpyArray} */ (arrays.get("valid"));
    assert.equal(p.dtype, "<f4", name);
    assert.deepEqual(p.shape, [3, 4, 3], name);
    assert.ok(p.data instanceof Float32Array, name);
    assert.deepEqual([...p.data], [...points], name);
    assert.equal(v.dtype, "|b1", name);
    assert.deepEqual(v.shape, [3, 4], name);
    assert.deepEqual([...v.data], [...valid], name);
  }
  await assert.rejects(readNpz(new ArrayBuffer(64)), /Not an npz numpy wrote/);
});

test("a failure offers what it needs", () => {
  // Every row of architecture.md's table of failures: its kind, reason and retry.
  const doc = readFileSync(path.join(REPO_ROOT, "docs", "architecture.md"), "utf8");
  const table = doc.slice(doc.indexOf("## Failures"), doc.indexOf("## What comes next"));
  const rows = [...table.matchAll(/^\| `([a-z_]+)` \| (?:`([a-z_]+)`)? *\| (yes|no) \|/gm)]
    .map(([, kind, reason, retry]) => ({ kind, reason, retry: retry === "yes" }));
  assert.ok(rows.length > 60, `the table's rows were found (${rows.length})`);
  assert.deepEqual([...KINDS].sort(), [...new Set(rows.map((r) => r.kind))].sort(), "the page knows every kind, and no other");

  /** Requirement 5, row by row. @param {{ kind: string, reason?: string, retry: boolean }} row */
  const wanted = ({ kind, reason, retry }) => {
    const key = `${kind}/${reason ?? ""}`;
    if (key === "runtime/not_installed" || key === "runtime/out_of_date") return { action: "install" };
    if (key === "files/not_downloaded" || key === "files/incomplete") return { action: "download" };
    if (key === "runtime/installing") return { action: "wait", for: "runtime" };
    if (key === "files/downloading") return { action: "wait", for: "files" };
    return retry ? { action: "retry" } : null;
  };
  for (const row of rows) assert.deepEqual(offerFor(row), wanted(row), `${row.kind}/${row.reason ?? ""}`);
  const offered = new Set(rows.map((r) => offerFor(r)?.action ?? "none"));
  assert.deepEqual([...offered].sort(), ["download", "install", "none", "retry", "wait"]);

  for (const retry of [true, false]) {
    assert.equal(offerFor({ kind: "no_such_kind", retry }), null, "a kind the page does not know gets none");
    assert.equal(offerFor({ kind: "no_such_kind", reason: "not_installed", retry }), null);
  }

  // A card carries its failure's offer, from the run's events.
  let state = runView(starting(), { event: "run.start", run: "r1", order: ["a", "b"], notes: [] });
  state = runView(state, {
    event: "node.failed", run: "r1", step: "a", node: "x.y", kind: "runtime", reason: "not_installed",
    message: "It is not installed.", retry: false,
  });
  state = runView(state, { event: "node.skipped", run: "r1", step: "b", node: "x.z", waited_on: "a" });
  state = runView(state, { event: "node.failed", run: "other", step: "b", node: "x.z", kind: "node", message: "", retry: false });
  assert.deepEqual(state.cards.a.offer, { action: "install" });
  assert.equal(state.cards.b.phase, "skipped", "another run's events change nothing");

  // A download's progress is every file's bytes so far, of the job's total.
  /** @type {Record<string, import("../../app/renderer/run-view.js").Job>} */
  let jobs = jobView({}, { event: "model.start", job: "j", what: "download", node: "x.y", files: [], bytes: 300 });
  jobs = jobView(jobs, { event: "model.progress", job: "j", file: "a", sha256: "1", bytes: 100, total: 100 });
  jobs = jobView(jobs, { event: "model.progress", job: "j", file: "b", sha256: "2", bytes: 50, total: 200 });
  jobs = jobView(jobs, { event: "model.progress", job: "j", file: "b", sha256: "2", bytes: 120, total: 200 });
  assert.deepEqual([jobs["files:j"].done, jobs["files:j"].total, jobs["files:j"].node], [220, 300, "x.y"]);
});

test("a card counts the items of a for each", () => {
  // Spec 021: one state a step, never one an item; done only at the last item; the items' values
  // put in order, whatever order they end in; and a for each over nothing is done at once.
  /** @param {string} key @returns {import("../../app/protocol.js").Page.Value} */
  const value = (key) => ({ type: "Mask", facets: {}, meta: {}, trust: null, key });
  const done = (/** @type {number} */ item, /** @type {number} */ of) => ({
    event: /** @type {const} */ ("node.done"), run: "r1", step: "p", node: "x.y", item, of, key: `e${item}`, attempt: 1,
    seconds: 1, peak_vram_mb: null, peak_reserved_mb: null, peak_ram_mb: null, made_with: {},
    outputs: { mask: value(`e${item}:mask`) },
  });
  let state = runView(starting(), { event: "run.start", run: "r1", order: ["p", "q"], notes: [] });
  state = runView(state, { event: "node.cached", run: "r1", step: "p", node: "x.y", item: 0, of: 3, key: "e0", outputs: { mask: value("e0:mask") } });
  assert.deepEqual([state.cards.p.phase, state.cards.p.items], ["running", { done: 1, of: 3, ran: false }]);
  state = runView(state, { event: "node.start", run: "r1", step: "p", node: "x.y", where: "engine", key: "e2", attempt: 1, item: 2, of: 3 });
  state = runView(state, done(2, 3));
  assert.equal(state.cards.p.phase, "running", "not done before its last item");
  state = runView(state, done(1, 3));
  assert.deepEqual([state.cards.p.phase, state.cards.p.items, state.cards.p.seconds], ["done", { done: 3, of: 3, ran: true }, 2]);
  const mask = state.cards.p.outputs?.mask;
  assert.ok(mask && "items" in mask);
  assert.deepEqual(mask.items.map((v) => v.key), ["e0:mask", "e1:mask", "e2:mask"]);
  assert.deepEqual(Object.keys(state.cards), ["p", "q"], "one card a step");

  state = runView(state, { event: "run.start", run: "r1", order: ["p"], notes: [] });
  state = runView(state, { event: "node.done", run: "r1", step: "p", node: "x.y", of: 0, seconds: 0, peak_vram_mb: null,
    peak_reserved_mb: null, peak_ram_mb: null, outputs: { mask: { type: "Mask", items: [] } } });
  assert.deepEqual([state.cards.p.phase, state.cards.p.outputs], ["done", { mask: { type: "Mask", items: [] } }]);
});

test("a run to a card resets only its cards", () => {
  // Spec 022: a run up to a step starts again only the cards its run.start names; the others keep
  // their state and their outputs, say they are from an earlier run, and a stop leaves them be.
  /** @type {import("../../app/protocol.js").Page.Value} */
  const depth = { type: "Depth", facets: {}, meta: {}, trust: null, key: "k:depth" };
  const done = (/** @type {string} */ run, /** @type {string} */ step) => ({
    event: /** @type {const} */ ("node.done"), run, step, node: "x.y", key: "k", attempt: 1, seconds: 1,
    peak_vram_mb: null, peak_reserved_mb: null, peak_ram_mb: null, made_with: {}, outputs: { depth },
  });
  let state = runView(starting(), { event: "run.start", run: "r1", order: ["a", "b", "c"], notes: [] });
  for (const step of ["a", "b", "c"]) state = runView(state, done("r1", step));
  state = runView(state, { event: "run.done", run: "r1", outputs: {} });

  state = starting(state);
  assert.deepEqual([state.cards.c.phase, state.cards.a.earlier], ["done", true],
    "the cards are kept, as from an earlier run, until run.start says which start again");
  state = runView(state, { event: "run.start", run: "r2", order: ["a", "b"], notes: [] });
  assert.deepEqual([state.cards.a.phase, state.cards.b.phase], ["waiting", "waiting"]);
  assert.deepEqual([state.cards.c.phase, state.cards.c.outputs, state.cards.c.earlier], ["done", { depth }, true]);
  assert.equal(state.cards.a.earlier, undefined);
  state = runView(state, done("r2", "a"));
  state = runView(state, { event: "run.stopped", run: "r2", step: "b" });
  assert.deepEqual([state.cards.a.phase, state.cards.b.phase, state.cards.c.phase], ["done", "stopped", "done"]);
});

test("a newer run's state is not overwritten by an older run's events", () => {
  // Spec 023: two runs at once. Each card shows the newest run that named its step; an older run's
  // late events change only the cards it still holds; a card waiting its turn is queued, behind
  // what; the bar follows the newest run, and the page is going until every run has ended.
  /** @type {import("../../app/protocol.js").Page.Value} */
  const depth = { type: "Depth", facets: {}, meta: {}, trust: null, key: "k:depth" };
  const start = (/** @type {string} */ run, /** @type {string} */ step) => ({
    event: /** @type {const} */ ("node.start"), run, step, node: "x.y", where: "engine", key: "k", attempt: 1,
  });
  const done = (/** @type {string} */ run, /** @type {string} */ step) => ({
    event: /** @type {const} */ ("node.done"), run, step, node: "x.y", key: "k", attempt: 1, seconds: 1,
    peak_vram_mb: null, peak_reserved_mb: null, peak_ram_mb: null, made_with: {}, outputs: { depth },
  });
  let state = starting();
  state = started(state, "old"); // the answer came before its run.start
  state = runView(state, { event: "run.start", run: "old", order: ["photo", "wait"], notes: [] });
  state = runView(state, done("old", "photo"));
  state = runView(state, start("old", "wait"));
  assert.ok(going(state) && held(state, "wait"));

  state = starting(state); // Run to here on another card, while the first run goes
  assert.equal(state.cards.wait.earlier, undefined, "a card a run still holds is not from an earlier run");
  state = runView(state, { event: "run.start", run: "new", order: ["photo", "quick"], notes: [] });
  state = started(state, "new"); // the answer came after: nothing more to expect
  assert.deepEqual([state.pending, state.expected], [0, []]);
  state = runView(state, { event: "node.cached", run: "new", step: "photo", node: "x.y", key: "k", outputs: { depth } });
  state = runView(state, { event: "node.queued", run: "new", step: "quick", node: "x.y", device: "engine",
    behind: { run: "old", step: "wait" } });
  assert.deepEqual([state.cards.quick.phase, state.cards.quick.queued],
    ["queued", { device: "engine", behind: { run: "old", step: "wait" } }]);

  // The old run's late events: its photo card is the new run's now, and stays as it says.
  state = runView(state, { event: "node.failed", run: "old", step: "photo", node: "x.y", kind: "node", message: "late", retry: false });
  assert.equal(state.cards.photo.phase, "cached", "the newer run's state stands");
  state = runView(state, done("old", "wait"));
  state = runView(state, { event: "run.done", run: "old", outputs: { photo: { depth }, wait: { depth } } });
  assert.deepEqual([state.cards.wait.phase, state.cards.photo.phase], ["done", "cached"]);
  assert.equal(state.ended, null, "the bar follows the newest run, still going");
  assert.ok(going(state) && !held(state, "wait"));

  state = runView(state, start("new", "quick"));
  assert.equal(state.cards.quick.queued, undefined, "a card that starts is no longer queued");
  state = runView(state, { event: "run.stopped", run: "new", step: "quick" });
  assert.deepEqual([state.cards.quick.phase, state.cards.wait.phase, state.ended], ["stopped", "done", "stopped"]);
  assert.ok(!going(state));

  // A press the engine refuses starts nothing, and the cards show again what they showed.
  const before = state;
  state = refused(starting(state), before);
  assert.deepEqual([state.pending, state.cards.wait], [0, before.cards.wait]);
  state = runView(state, { event: "run.start", run: "stranger", order: ["wait"], notes: [] });
  assert.equal(state.cards.wait.phase, "done", "a run this page did not start is not followed");

  // Two presses, both answered, whose run.starts come the other way round: each run's place is its
  // press's, so the older run's late run.start takes back neither a shared card nor the bar.
  let late = starting(starting());
  late = started(late, "old");
  late = started(late, "new");
  assert.deepEqual(late.expected, ["old", "new"]);
  late = runView(late, { event: "run.start", run: "new", order: ["photo", "quick"], notes: [] });
  late = runView(late, { event: "node.cached", run: "new", step: "photo", node: "x.y", key: "k", outputs: { depth } });
  late = runView(late, { event: "run.start", run: "old", order: ["photo", "wait"], notes: [] });
  assert.deepEqual([late.owner.photo, late.owner.wait, late.owner.quick], ["new", "old", "new"], "the shared card stays the newer run's");
  assert.equal(late.cards.photo.phase, "cached", "the older run's run.start did not put it back to waiting");
  assert.equal(late.run, "new", "the bar still follows the newer run");
  assert.deepEqual([late.pending, late.expected], [0, []]);
  late = runView(late, { event: "node.done", run: "new", step: "photo", node: "x.y", key: "k2", attempt: 1, seconds: 2,
    peak_vram_mb: null, peak_reserved_mb: null, peak_ram_mb: null, made_with: {}, outputs: { depth } });
  assert.equal(late.cards.photo.seconds, 2, "the newer run's later events for the shared card are shown");
  late = runView(late, { event: "node.failed", run: "old", step: "photo", node: "x.y", kind: "node", message: "late", retry: false });
  assert.equal(late.cards.photo.phase, "done", "the older run's are not");
  late = runView(late, { event: "node.failed", run: "new", step: "quick", node: "x.y", kind: "node", message: "It broke.", retry: true });
  late = runView(late, { event: "run.failed", run: "new", kind: "node", message: "It broke.", retry: true, step: "quick", failed: ["quick"], skipped: [] });
  late = runView(late, done("old", "wait"));
  late = runView(late, { event: "run.done", run: "old", outputs: { photo: { depth }, wait: { depth } } });
  assert.ok(!going(late));
  assert.deepEqual([late.ended, late.failure?.message], ["failed", "It broke."], "the newer run's ending is the one the bar keeps");
  assert.equal(statusLine(late)?.text, "The run ended with a failure: It broke.");
  assert.equal(late.cards.wait.phase, "done");
});

test("a run's place is its press's, whichever of its answer and its run.start comes first", () => {
  // Spec 023's fix-up, round 2: A is pressed, then B. B's answer comes first, and A's run.start (and
  // an event after it) before A's answer: A keeps the earlier place, held until its answer says
  // which press is its own, and B, the newer, keeps the shared cards and the bar, whether B's
  // run.start comes before A's answer or after.
  /** @type {import("../../app/protocol.js").Page.Event} */
  const aStarted = { event: "node.start", run: "a", step: "photo", node: "x.y", where: "engine", key: "k", attempt: 1 };
  for (const bFirst of [false, true]) {
    let state = starting(starting());
    const [a, b] = state.presses;
    state = started(state, "b", b);
    if (bFirst) state = runView(state, { event: "run.start", run: "b", order: ["photo", "quick"], notes: [] });
    state = runView(state, { event: "run.start", run: "a", order: ["photo", "wait"], notes: [] });
    state = runView(state, aStarted);
    // With B started, A's is the one press left: its run.start is A's at once. Else it waits.
    assert.equal("a" in state.runs, bFirst, "A's run.start waits for A's answer while two presses could own it");
    state = started(state, "a", a);
    if (!bFirst) state = runView(state, { event: "run.start", run: "b", order: ["photo", "quick"], notes: [] });
    assert.deepEqual([state.seq.a, state.seq.b], [a, b], "each run's place is its press's");
    assert.deepEqual([state.owner.photo, state.owner.wait, state.owner.quick], ["b", "a", "b"], "B, the newer, keeps the shared card");
    assert.equal(state.run, "b", "and the bar");
    assert.deepEqual([state.pending, state.expected, state.early], [0, [], {}]);
    assert.equal(state.cards.photo.phase, "waiting", "A's held event did not reach B's card");
    state = runView(state, { event: "run.done", run: "a", outputs: {} });
    state = runView(state, { event: "run.stopped", run: "b", step: "photo" });
    assert.equal(statusLine(state)?.text, "The run was stopped.", `B's ending is the bar's (B first: ${bFirst})`);
  }
});

test("the bar says what the runs do, and Stop says what it stops", () => {
  // Spec 023's fix-up: "Starting another run…" until that run's run.start (not its answer); how
  // many runs go; "Stop all" while more than one goes or starts; and, once several were stopped,
  // "The runs were stopped."
  let state = starting();
  assert.deepEqual(statusLine(state), { state: "running", text: "Starting the run…" });
  assert.equal(stopLabel(state), "Stop");
  state = runView(started(state, "a"), { event: "run.start", run: "a", order: ["one"], notes: [] });
  assert.deepEqual([statusLine(state)?.text, stopLabel(state)], ["Running…", "Stop"]);

  state = starting(state);
  assert.deepEqual([statusLine(state)?.text, stopLabel(state)], ["Starting another run…", "Stop all"]);
  state = started(state, "b");
  assert.equal(statusLine(state)?.text, "Starting another run…", "the answer is not the run's start");
  state = runView(state, { event: "run.start", run: "b", order: ["two"], notes: [] });
  assert.deepEqual([statusLine(state)?.text, stopLabel(state)], ["2 runs are going…", "Stop all"]);

  state = stopping(state);
  assert.deepEqual(statusLine(state), { state: "running", text: "Stopping…" });
  state = runView(state, { event: "run.stopped", run: "a", step: "one" });
  assert.deepEqual([statusLine(state)?.text, stopLabel(state)], ["Stopping…", "Stop"]);
  state = runView(state, { event: "run.stopped", run: "b", step: "two" });
  assert.deepEqual(statusLine(state), { state: "", text: "The runs were stopped." });

  state = runView(started(starting(state), "c"), { event: "run.start", run: "c", order: ["one"], notes: [] });
  state = runView(stopping(state), { event: "run.stopped", run: "c", step: "one" });
  assert.equal(statusLine(state)?.text, "The run was stopped.", "one run stopped is one run");
  state = runView(started(starting(state), "d"), { event: "run.start", run: "d", order: ["one"], notes: [] });
  state = runView(state, { event: "run.done", run: "d", outputs: {} });
  assert.deepEqual(statusLine(state), { state: "ready", text: "The run is done." });
});

test("a run.start the answer does not name is not followed", () => {
  // /code-review, round 2: one press waits, and a run.start comes from a run the page did not start
  // (or whose press it counted as refused), so it takes the press. The press's answer names another
  // run: that one is followed, the other no longer.
  let state = starting();
  const press = state.pressed;
  state = runView(state, { event: "run.start", run: "stranger", order: ["one"], notes: [] });
  assert.equal(state.owner.one, "stranger", "the only press waiting took it");
  state = started(state, "mine", press);
  assert.ok(!("stranger" in state.runs) && state.owner.one === undefined && state.run === null);
  assert.deepEqual(state.expected, ["mine"]);
  state = runView(state, { event: "run.start", run: "mine", order: ["one"], notes: [] });
  assert.deepEqual([state.owner.one, state.run, state.seq.mine], ["mine", "mine", press]);
  state = runView(state, { event: "node.failed", run: "stranger", step: "one", node: "x.y", kind: "node", message: "x", retry: false });
  assert.equal(state.cards.one.phase, "waiting", "the stranger's events are ignored");
  state = runView(state, { event: "run.done", run: "mine", outputs: {} });
  assert.equal(statusLine(state)?.text, "The run is done.");
});

test("a run.start the answer does not name gives back the cards it took", () => {
  // Round 3, item 8: an earlier run left three cards done and cached. One press waits, and a
  // run.start of a run the page did not start takes it, and all three cards. The answer names
  // another run, whose order covers only one of them: the two it does not take show again what the
  // earlier run left, not the stranger's "waiting".
  /** @type {import("../../app/protocol.js").Page.Value} */
  const depth = { type: "Depth", facets: {}, meta: {}, trust: null, key: "k:depth" };
  /** @param {string} step */
  const cached = (step) => ({ event: /** @type {const} */ ("node.cached"), run: "old", step, node: "x.y", key: "k", outputs: { depth } });
  let state = runView(started(starting(), "old"), { event: "run.start", run: "old", order: ["photo", "wait", "quick"], notes: [] });
  for (const step of ["photo", "wait", "quick"]) state = runView(state, cached(step));
  state = runView(state, { event: "run.done", run: "old", outputs: {} });
  const left = state.cards;

  state = starting(state);
  const press = state.pressed;
  state = runView(state, { event: "run.start", run: "stranger", order: ["photo", "wait", "quick"], notes: [] });
  assert.equal(state.cards.wait.phase, "waiting", "the stranger took the card");
  state = started(state, "mine", press);
  state = runView(state, { event: "run.start", run: "mine", order: ["photo"], notes: [] });
  assert.deepEqual([state.cards.wait.phase, state.cards.quick.phase], ["cached", "cached"], "the cards it did not take show what they showed");
  assert.deepEqual([state.cards.wait.outputs, state.cards.quick.outputs], [left.wait.outputs, left.quick.outputs]);
  assert.deepEqual([state.cards.photo.phase, state.owner.photo, state.owner.wait], ["waiting", "mine", "old"]);
  assert.deepEqual(state.took, {}, "nothing is kept of the stranger");
});

/** @type {import("../../app/protocol.js").Page.Value} */
const DEPTH = { type: "Depth", facets: {}, meta: {}, trust: null, key: "k:depth" };

/**
 * A page whose run "old" left `steps` cached and ended.
 * @param {string[]} steps
 */
function oldRunCached(steps) {
  let state = runView(started(starting(), "old"), { event: "run.start", run: "old", order: steps, notes: [] });
  for (const step of steps) state = runView(state, { event: "node.cached", run: "old", step, node: "x.y", key: "k", outputs: { depth: DEPTH } });
  return runView(state, { event: "run.done", run: "old", outputs: {} });
}

test("a disowned run gives back only the cards it still holds", () => {
  // Round 3, /code-review: a run.start takes the one press waiting, and its cards; its answer is
  // late, so the next press's run.start takes one of those cards in turn. The first is disowned:
  // the card the second holds stays the second's. Then the second is disowned too: the card goes
  // back to the run that held it before either.
  let state = oldRunCached(["photo", "wait"]);
  state = starting(state);
  const first = state.pressed;
  state = runView(state, { event: "run.start", run: "stranger", order: ["photo", "wait"], notes: [] });
  state = starting(state);
  const second = state.pressed;
  state = runView(state, { event: "run.start", run: "later", order: ["photo"], notes: [] });
  assert.deepEqual([state.owner.photo, state.owner.wait], ["later", "stranger"]);
  state = started(state, "mine", first);
  assert.deepEqual([state.owner.photo, state.cards.photo.phase], ["later", "waiting"], "the newer run keeps its card");
  assert.deepEqual([state.owner.wait, state.cards.wait.phase], ["old", "cached"]);
  state = started(state, "yours", second);
  assert.deepEqual([state.owner.photo, state.cards.photo.phase], ["old", "cached"], "the card goes back to the run before both");
  assert.deepEqual(state.took, {});
});

test("a disowned run's cards are not given back to another graph", () => {
  // Round 3, /code-review: a run.start takes the press and its cards; the person opens another
  // graph, whose cards are new; the answer then names another run. Nothing of the first graph's
  // cards comes back.
  let state = starting(oldRunCached(["photo", "wait"]));
  const press = state.pressed;
  state = runView(state, { event: "run.start", run: "stranger", order: ["photo", "wait"], notes: [] });
  state = cleared(state);
  assert.deepEqual(state.took, {}, "another graph forgets what was taken from the last");
  state = started(state, "mine", press);
  assert.deepEqual(state.cards, {}, "no card of the graph left behind");
  assert.deepEqual(state.owner, {});
});

test("a card given back shows what its run said while another held it", () => {
  // Round 3, /code-review: "old" is still running "wait" when a run.start takes the press and the
  // card. "old" finishes "wait" and itself; the answer names another run, which takes only
  // "photo". "wait" comes back done, not running, and "old" is done.
  let state = runView(started(starting(), "old"), { event: "run.start", run: "old", order: ["photo", "wait"], notes: [] });
  state = runView(state, { event: "node.cached", run: "old", step: "photo", node: "x.y", key: "k", outputs: { depth: DEPTH } });
  state = runView(state, { event: "node.start", run: "old", step: "wait", node: "x.y", where: "engine", key: "k", attempt: 1 });
  state = starting(state);
  const press = state.pressed;
  state = runView(state, { event: "run.start", run: "stranger", order: ["photo", "wait"], notes: [] });
  state = runView(state, { event: "node.done", run: "old", step: "wait", node: "x.y", key: "k", attempt: 1, seconds: 2,
    peak_vram_mb: null, peak_reserved_mb: null, peak_ram_mb: null, made_with: {}, outputs: { depth: DEPTH } });
  state = runView(state, { event: "run.done", run: "old", outputs: {} });
  assert.equal(state.cards.wait.phase, "waiting", "the stranger holds the card meanwhile");
  state = started(state, "mine", press);
  state = runView(state, { event: "run.start", run: "mine", order: ["photo"], notes: [] });
  assert.deepEqual([state.owner.wait, state.cards.wait.phase, state.cards.wait.seconds], ["old", "done", 2]);
  assert.equal(state.runs.old.ended, "done");
});

test("a card taken twice comes back as its run left it", () => {
  // Round 3, /code-review: "old" is running "photo" when a run.start takes the press and the card,
  // and the next press's run.start takes it in turn. "old" finishes "photo", an item at a time,
  // and itself. Both runs are disowned, the second first and then the first, and the other way
  // round: "photo" comes back done, its two items counted once each.
  /** @param {number} item */
  const done = (item) => ({ event: /** @type {const} */ ("node.done"), run: "old", step: "photo", node: "x.y", key: `k${item}`,
    attempt: 1, item, of: 2, seconds: 1, peak_vram_mb: null, peak_reserved_mb: null, peak_ram_mb: null, made_with: {},
    outputs: { depth: DEPTH } });
  for (const order of [["first", "second"], ["second", "first"]]) {
    let state = runView(started(starting(), "old"), { event: "run.start", run: "old", order: ["photo"], notes: [] });
    state = runView(state, { event: "node.start", run: "old", step: "photo", node: "x.y", where: "engine", key: "k0", attempt: 1 });
    state = starting(state);
    /** @type {Record<string, number>} */
    const press = { first: state.pressed };
    state = runView(state, { event: "run.start", run: "stranger", order: ["photo", "wait"], notes: [] });
    state = runView(state, done(0));
    state = starting(state);
    press.second = state.pressed;
    state = runView(state, { event: "run.start", run: "later", order: ["photo"], notes: [] });
    state = runView(runView(state, done(1)), { event: "run.done", run: "old", outputs: {} });
    for (const which of order) state = started(state, which === "first" ? "mine" : "yours", press[which]);
    const photo = state.cards.photo;
    assert.deepEqual([state.owner.photo, photo.phase, photo.items, photo.seconds], ["old", "done", { done: 2, of: 2, ran: true }, 2],
      `disowned ${order.join(", then ")}`);
    assert.deepEqual(state.took, {});
  }
});

test("a press refused after a run.start took it gives back what that run took", () => {
  // Round 3, /code-review: a run.start takes the one press waiting; the press is then refused.
  // That run was not this page's: its cards go back, and the bar says again how the run before it
  // ended.
  let state = starting(oldRunCached(["photo", "wait"]));
  const before = state;
  const press = state.pressed;
  state = runView(state, { event: "run.start", run: "stranger", order: ["photo", "wait"], notes: [] });
  state = refused(state, before, press);
  assert.equal(state.run, "old", "the bar follows the run before it again");
  assert.deepEqual(statusLine(state), { state: "ready", text: "The run is done." });
  assert.ok(!("stranger" in state.runs));
  assert.deepEqual([state.owner.photo, state.cards.photo.phase, state.cards.wait.phase], ["old", "cached", "cached"]);
  assert.deepEqual(state.took, {});

  // After a Stop, the run before it does not say how it ended: the press was stopped.
  state = starting(oldRunCached(["photo"]));
  const stopped = state;
  state = runView(state, { event: "run.start", run: "stranger", order: ["photo"], notes: [] });
  state = refused(stopping(state), stopped, state.pressed);
  assert.deepEqual(statusLine(state), { state: "", text: "The run was stopped." });
});

test("Stop before a run starts says the run was stopped, never nothing", () => {
  // Spec 023's fix-up, round 2: Stop pressed while a press's run has not started (its graph.run
  // still queued, then taken off the engine's queue, which the page sees as a refused press): the
  // bar says "Stopping…", then that the run, or the runs, were stopped; never "Starting the run…",
  // "The run was not started.", nothing, or an earlier run's ending.
  const ended = runView(runView(started(starting(), "old"), { event: "run.start", run: "old", order: ["one"], notes: [] }),
    { event: "run.done", run: "old", outputs: {} });
  assert.equal(statusLine(ended)?.text, "The run is done.");
  for (const presses of [1, 2]) {
    let state = ended;
    for (let n = 0; n < presses; n += 1) state = starting(state);
    const before = state;
    state = stopping(state);
    assert.deepEqual(statusLine(state), { state: "running", text: "Stopping…" });
    for (let n = 0; n < presses; n += 1) {
      state = refused(state, before);
      assert.notEqual(statusLine(state)?.text ?? "", "", "the bar is never blank");
    }
    const words = presses > 1 ? "The runs were stopped." : "The run was stopped.";
    assert.deepEqual(statusLine(state), { state: "", text: words }, `${presses} press(es) stopped before their run.start`);
  }

  // Run, Stop, then Run again before the first press is answered: the first press is still one the
  // Stop covered (its null answer is no "The run was not started."), the second is not.
  let again = stopping(starting(ended));
  const first = again.pressed;
  again = starting(again);
  assert.deepEqual([stoppedPress(again, first), stoppedPress(again, again.pressed)], [true, false]);

  // Answered, but stopped before its run.start: the run says run.start, then run.stopped.
  let state = stopping(started(starting(ended), "late"));
  assert.equal(statusLine(state)?.text, "Stopping…");
  state = runView(state, { event: "run.start", run: "late", order: ["one"], notes: [] });
  state = runView(state, { event: "run.stopped", run: "late", step: "one" });
  assert.deepEqual(statusLine(state), { state: "", text: "The run was stopped." });
});

test("a press Stop took off the engine's queue is not told as not started", () => {
  // Round 3: Run, then Stop before its run.start; the engine answers the graph.run empty (taken off
  // its queue). The page tells no "The run was not started.", and the bar says the run was stopped.
  let state = starting();
  const press = state.pressed;
  const before = state;
  state = stopping(state);
  state = refused(state, before, press); // main.js's notStarted, on the empty answer
  const notice = notStartedNotice(state, press);
  assert.equal(notice, null, "no notice is told for a press the person stopped");
  assert.deepEqual(statusLine(state, notice), { state: "", text: "The run was stopped." });
});

test("a press made after a Stop, answered empty, is told as not started", () => {
  // Round 3: Run, Stop, Run again; both graph.runs are answered empty, in either order. The first
  // press is the Stop's (no notice); the second came after it, so its empty answer is the engine's
  // (its close): the page tells "The run was not started.", and the bar keeps it.
  for (const secondFirst of [false, true]) {
    let state = stopping(starting());
    const first = state.pressed;
    state = starting(state);
    const second = state.pressed;
    const before = state;
    /** @type {Record<number, import("../../app/renderer/run-view.js").Line | null>} */
    const told = {};
    for (const press of secondFirst ? [second, first] : [first, second]) {
      state = refused(state, before, press);
      told[press] = notStartedNotice(state, press);
    }
    assert.equal(told[first], null, "the Stop's press is not told as not started");
    assert.deepEqual(told[second], { state: "", text: "The run was not started." }, "the later press is");
    assert.deepEqual([state.pending, going(state)], [0, false], "both presses answered, nothing goes");
  }
});

test("a refusal stays in the bar until the person acts", () => {
  // Every refusal the bar can show: the page's own, and the engine's (a ninth run's, a bad graph's,
  // any request's). Whatever the runs do meanwhile (another run starting, its steps, its ending, a
  // stop), the bar keeps it; the person's next action (the page's `acted`, which leaves no notice)
  // brings back what the runs do.
  const ninth = { kind: "graph", reason: "busy", message: "8 runs are going, which is as many as can go at once.",
    next: "Press Stop to end them, or wait for one to end.", retry: true };
  const words = [
    failureText(ninth),
    REFUSALS.notStarted,
    REFUSALS.noName,
    failureText({ kind: "graph", message: "The graph has problems.", next: "Fix them, then run again.", retry: false }),
    failureText({ kind: "runtime", reason: "in_use", message: "Run abc is using torch; stop it before removing the runtime.", retry: true }),
  ];
  assert.equal(words[0], "8 runs are going, which is as many as can go at once. Press Stop to end them, or wait for one to end.");
  for (const text of words) {
    const notice = { state: "failed", text };
    let state = runView(started(starting(), "a"), { event: "run.start", run: "a", order: ["one", "two"], notes: [] });
    /** @type {import("../../app/protocol.js").Page.Event[]} */
    const later = [
      { event: "node.start", run: "a", step: "one", node: "x.y", where: "engine", key: "k", attempt: 1 },
      { event: "progress", run: "a", step: "one", stage: "wait", done: 1, total: 2, what: "seconds" },
      { event: "run.start", run: "b", order: ["two"], notes: [] },
      { event: "node.queued", run: "b", step: "two", node: "x.y", device: "engine", behind: { run: "a", step: "one" } },
      { event: "run.stopped", run: "b", step: "two" },
      { event: "run.done", run: "a", outputs: {} },
    ];
    state = started(starting(state), "b");
    for (const event of later) {
      state = runView(state, event);
      assert.deepEqual(statusLine(state, notice), notice, `${text}: kept after ${event.event}`);
    }
    state = stopping(state);
    assert.deepEqual(statusLine(state, notice), notice, `${text}: kept after a stop`);
    assert.equal(statusLine(state, null)?.text, "The run was stopped.", "the person acted: the bar says how the newest run ended");
  }
});

test("a queued card names the card it waits for from 1", () => {
  const behind = { run: "a", step: "depth" };
  assert.equal(slotText({ device: "cuda", card: 0, behind }), "card 1", "card 0 is a card, the first");
  assert.equal(slotText({ device: "cuda", card: 1, behind }), "card 2");
  assert.equal(slotText({ device: "cuda", behind }), "the card");
  assert.equal(slotText({ device: "cpu", behind }), "the processor");
  assert.equal(slotText({ device: "engine", behind }), "the engine");
});

test("every viewer is for a port type that exists", () => {
  const types = Object.keys(JSON.parse(readFileSync(path.join(REPO_ROOT, "contracts", "port-types.json"), "utf8")).types);
  const folder = path.join(REPO_ROOT, "app", "renderer", "viewers");
  const modules = readdirSync(folder).filter((name) => name.endsWith(".js")).sort();
  assert.ok(modules.length >= 4, `the viewers were found (${modules.join(", ")})`);
  /** @type {string[]} */
  const named = [];
  for (const name of modules) {
    // Read, not imported: a viewer draws with the DOM and three.js, which these tests do not load.
    const source = readFileSync(path.join(folder, name), "utf8");
    const type = /^export const TYPE = "([^"]+)";$/m.exec(source)?.[1];
    assert.ok(type !== undefined, `${name} says which type it shows (export const TYPE = "...")`);
    assert.ok(types.includes(type), `${name} shows ${type}, which contracts/port-types.json does not declare`);
    named.push(type);
  }
  assert.equal(new Set(named).size, named.length, "one viewer a type");
  for (const type of ["Image", "Depth", "PointMap", "Camera"]) assert.ok(named.includes(type), `a viewer for ${type}`);
});
