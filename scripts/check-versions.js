// @ts-check
// Is everything this project pins the current release? Run: npm run versions
//
// The rule (docs/versions.md): every tool, language and library is on its latest stable release,
// unless versions.json names it with a reason and a date by which that reason is looked at again.
// A release gets a short grace period (GRACE_DAYS) so Dependabot's pull request can land; after
// that, an old pin fails this check. An exception past its review date fails it too, so nothing
// stays old just because nobody looked.
//
// Checked: npm devDependencies, the engine's direct Python dependencies (as locked), the engine's
// Python minor version, the uv the engine requires, the Node version the pinned Electron bundles
// (.node-version and engines.node) and the matching @types/node, every GitHub Action (pinned by
// commit, with the version in a comment), and the uv each workflow installs, which must be the
// engine's.
//
// With --rules-only, only the rules a change can break fail the check: exact pins, actions pinned
// by commit, .node-version, engines.node and Electron's bundled Node agreeing, @types/node on that
// Node major, the workflows' uv matching the engine's, and exceptions that name what is pinned.
// Being behind the latest release, or an exception's date passing, is left to the run on main and
// the weekly run, so an upstream release never turns an unrelated pull request red. Being behind
// the latest Node LTS is not a failure on any run: this project's Node is Electron's bundle.

import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { startTool } from "./cli.js";

const ELECTRON_RELEASES = "https://releases.electronjs.org/releases.json";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const GRACE_DAYS = 14;
const DAY = 24 * 60 * 60 * 1000;

/** @typedef {{ area: string, name: string, pinned: string, latest: string, released?: string, status: string, note?: string }} Row */

/** @param {string} file */
const read = (file) => readFileSync(path.join(ROOT, file), "utf8");

/** @param {string} a @param {string} b  Compare dotted numeric versions. */
export function compareVersions(a, b) {
  const pa = a.replace(/^v/, "").split(/[.+-]/).map((x) => Number.parseInt(x, 10) || 0);
  const pb = b.replace(/^v/, "").split(/[.+-]/).map((x) => Number.parseInt(x, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] ?? 0) - (pb[i] ?? 0);
    if (d !== 0) return Math.sign(d);
  }
  return 0;
}

/**
 * A registry's JSON, read as it comes (Node's fetch types it unknown).
 * @param {string} url
 * @returns {Promise<any>}
 */
async function json(url) {
  const res = await fetch(url, { headers: { accept: "application/json" } });
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}

/**
 * @param {{ pinned: string, latest: string, released?: string, exception?: any, now: number }} v
 * @returns {{ status: string, note?: string, rule?: boolean }}
 */
export function judge({ pinned, latest, released, exception, now }) {
  if (exception) {
    const review = Date.parse(exception.review_by);
    if (Number.isNaN(review) || review < now) {
      return { status: "fail", note: `exception expired ${exception.review_by}: ${exception.reason}` };
    }
    if (exception.pin && exception.pin !== pinned) {
      return { status: "fail", rule: true, note: `exception is for ${exception.pin}, pinned is ${pinned}` };
    }
    return { status: "excepted", note: `${exception.reason} (review by ${exception.review_by})` };
  }
  if (compareVersions(pinned, latest) >= 0) return { status: "ok" };
  if (released) {
    const age = (now - Date.parse(released)) / DAY;
    if (age < GRACE_DAYS) return { status: "grace", note: `released ${Math.floor(age)} days ago` };
  }
  return { status: "fail" };
}

/** @returns {Promise<Array<Omit<Row, "status">>>} */
async function npmRows() {
  const pkg = JSON.parse(read("package.json"));
  const rows = [];
  for (const [name, spec] of Object.entries(/** @type {Record<string, string>} */ (pkg.devDependencies ?? {}))) {
    if (!/^\d+\.\d+\.\d+$/.test(spec)) throw new Error(`${name} is pinned as ${spec}; pins must be exact versions.`);
    const meta = await json(`https://registry.npmjs.org/${name.replace("/", "%2F")}`);
    let latest = meta["dist-tags"].latest;
    if (name === "@types/node") {
      // Types follow the Node the app runs on (Electron's bundled Node, the major of
      // engines.node), not the newest Node.
      const major = String(pkg.engines.node).match(/(\d+)/)?.[1];
      latest = Object.keys(meta.versions).filter((v) => v.startsWith(`${major}.`) && !v.includes("-"))
        .sort(compareVersions).at(-1);
    }
    rows.push({ area: "npm", name, pinned: spec, latest, released: meta.time?.[latest] });
  }
  return rows;
}

/** @returns {Promise<Array<Omit<Row, "status">>>} */
async function pythonRows() {
  const pyproject = read("engine/pyproject.toml");
  const lock = read("engine/uv.lock");
  const direct = [...pyproject.matchAll(/^\s*"([A-Za-z0-9_.-]+)\s*[<>=!~]/gm)].map((m) => m[1].toLowerCase());
  const locked = new Map([...lock.matchAll(/\[\[package\]\]\nname = "([^"]+)"\nversion = "([^"]+)"/g)]
    .map((m) => [m[1].toLowerCase(), m[2]]));
  const rows = [];
  for (const name of new Set(direct)) {
    if (name === "uv_build" || name === "uv-build") continue; // checked with uv below
    const pinned = locked.get(name) ?? locked.get(name.replace(/_/g, "-"));
    if (!pinned) continue;
    const meta = await json(`https://pypi.org/pypi/${name}/json`);
    const latest = meta.info.version;
    rows.push({ area: "pypi", name, pinned, latest, released: meta.releases?.[latest]?.[0]?.upload_time_iso_8601 });
  }
  const uvPin = engineUvPin(pyproject);
  if (uvPin) {
    const meta = await json("https://pypi.org/pypi/uv/json");
    rows.push({ area: "tool", name: "uv", pinned: uvPin, latest: meta.info.version,
      released: meta.releases?.[meta.info.version]?.[0]?.upload_time_iso_8601 });
  }
  return rows;
}

/** @param {string} pyproject engine/pyproject.toml's text @returns {string | undefined} the uv it requires */
export function engineUvPin(pyproject) {
  return pyproject.match(/required-version\s*=\s*"(?:>=|==)?\s*([\d.]+)"/)?.[1];
}

/**
 * The `version` given to each `astral-sh/setup-uv` step in a workflow, by line; null where a step
 * gives none.
 * @param {string} text a workflow's YAML
 * @returns {Array<{ line: number, version: string | null }>}
 */
export function workflowUvVersions(text) {
  const lines = text.split(/\r?\n/);
  const found = [];
  for (const [i, line] of lines.entries()) {
    const step = line.match(/^(\s*)(-\s+)?uses:\s*["']?astral-sh\/setup-uv@/);
    if (!step) continue;
    const keys = step[1].length + (step[2]?.length ?? 0); // the indent of the step's own keys
    let inWith = false;
    let version = null;
    for (const next of lines.slice(i + 1)) {
      if (!next.trim() || next.trim().startsWith("#")) continue;
      const indent = next.length - next.trimStart().length;
      if (indent < keys || (indent === keys && next.trimStart().startsWith("-"))) break; // the next step
      if (indent === keys) inWith = /^with:\s*(#.*)?$/.test(next.trim());
      else if (inWith) version = next.match(/^\s*version:\s*["']?([^"'\s#]+)/)?.[1] ?? version;
    }
    found.push({ line: i + 1, version });
  }
  return found;
}

/**
 * Every workflow step that installs a uv other than the engine's pin, as a line to print.
 * @param {Array<{ file: string, text: string }>} workflows
 * @param {string | undefined} pin the uv engine/pyproject.toml requires
 * @returns {string[]}
 */
export function workflowUvProblems(workflows, pin) {
  const problems = [];
  for (const { file, text } of workflows) {
    for (const { line, version } of workflowUvVersions(text)) {
      if (version === pin) continue;
      const installs = version === null ? "gives setup-uv no version" : `installs uv ${version}`;
      problems.push(`${file}:${line} ${installs}, but engine/pyproject.toml requires ${pin ? `uv ${pin}` : "no uv version"}.`);
    }
  }
  return problems;
}

/** Each workflow's file name and text. */
function workflows() {
  const dir = path.join(".github", "workflows");
  return readdirSync(path.join(ROOT, dir)).filter((f) => /\.ya?ml$/.test(f)).sort()
    .map((file) => ({ file: path.posix.join(".github/workflows", file), text: read(path.join(dir, file)) }));
}

/** The newest stable CPython minor that uv can install, against engine/.python-version. */
function pythonVersionRow() {
  const pinned = read("engine/.python-version").trim();
  const out = execFileSync("uv", ["python", "list", "--all-versions", "--only-downloads"], { encoding: "utf8" });
  const minors = [...out.matchAll(/cpython-(\d+)\.(\d+)\.(\d+)-/g)].map((m) => `${m[1]}.${m[2]}`);
  const latest = [...new Set(minors)].sort(compareVersions).at(-1) ?? pinned;
  return { area: "python", name: "engine Python", pinned, latest };
}

/**
 * The `node` field of one exact Electron release in the official index. Empty when that release
 * is absent or names no Node.
 * @param {Array<{ version?: string, node?: string }> | unknown} releases
 * @param {string} electronVersion devDependencies.electron, an exact version
 * @returns {string}
 */
export function bundledNodeVersion(releases, electronVersion) {
  if (!Array.isArray(releases)) return "";
  const hit = releases.find((r) => r?.version === electronVersion);
  return typeof hit?.node === "string" ? hit.node.replace(/^v/, "") : "";
}

/**
 * .node-version, engines.node (the version after >=) and the Node the pinned Electron bundles
 * must be the same version. A newer Node LTS is not a failure. Null when the three agree.
 * @param {string} nodeVersion .node-version, trimmed
 * @param {string} enginesNode package.json's engines.node
 * @param {string} bundledNode the pinned Electron's node field; empty when it is missing
 * @returns {{ status: string, note: string, rule: boolean } | null}
 */
export function nodeFollowsElectron(nodeVersion, enginesNode, bundledNode) {
  const bare = (/** @type {string} */ value) => String(value ?? "").trim().replace(/^v/, "");
  const pin = bare(nodeVersion);
  const engines = bare(String(enginesNode ?? "").replace(/^>=\s*/, ""));
  const bundled = bare(bundledNode);
  if (!pin || !engines || pin !== engines) {
    return {
      status: "fail",
      rule: true,
      note: `.node-version (${pin || "missing"}) and engines.node (${enginesNode || "missing"}) disagree`,
    };
  }
  if (!bundled) {
    return { status: "fail", rule: true, note: "the pinned Electron's bundled Node is missing" };
  }
  if (pin !== bundled) {
    return {
      status: "fail",
      rule: true,
      note: `.node-version (${pin}) is not the Node ${bundled} the pinned Electron bundles`,
    };
  }
  return null;
}

/**
 * Node from the installed Electron binary, only when that binary is the pinned version.
 * @param {string} electronVersion
 * @returns {string} empty when Electron is not installed or is a different version
 */
function installedElectronNode(electronVersion) {
  try {
    const binary = createRequire(path.join(ROOT, "package.json"))("electron");
    if (typeof binary !== "string" || !binary) return "";
    const reported = execFileSync(binary, ["--version"], { encoding: "utf8" }).trim().replace(/^v/, "");
    if (reported !== electronVersion) return "";
    return execFileSync(binary, ["-e", "process.stdout.write(process.versions.node)"], {
      encoding: "utf8",
      env: { ...process.env, ELECTRON_RUN_AS_NODE: "1" },
    }).trim().replace(/^v/, "");
  } catch {
    return "";
  }
}

/**
 * The Node bundled by one exact Electron version. The releases index is the source; the
 * installed binary is used only when that index cannot be fetched, because the versions job
 * does not install npm packages before it runs.
 * @param {string} electron
 * @returns {Promise<string>}
 */
async function electronBundledNode(electron) {
  try {
    const index = await json(ELECTRON_RELEASES);
    const bundled = bundledNodeVersion(index, electron);
    if (!bundled) {
      throw new Error(`Electron ${electron} is missing from ${ELECTRON_RELEASES}, so its bundled Node is unknown.`);
    }
    return bundled;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    if (message.includes("is missing from")) throw error;
    const fromBinary = installedElectronNode(electron);
    if (!fromBinary) throw error;
    return fromBinary;
  }
}

/**
 * The Node the pinned Electron bundles. Latest for this row is that bundle, not the Node LTS
 * line.
 * @returns {Promise<{ area: string, name: string, pinned: string, latest: string }>}
 */
async function nodeRow() {
  const pkg = JSON.parse(read("package.json"));
  const pinned = read(".node-version").trim().replace(/^v/, "");
  const electron = String(pkg.devDependencies?.electron ?? "");
  if (!/^\d+\.\d+\.\d+$/.test(electron)) {
    throw new Error(`devDependencies.electron is pinned as ${electron || "nothing"}; the Node check needs an exact version.`);
  }
  const bundled = await electronBundledNode(electron);
  return { area: "tool", name: "Node (Electron)", pinned, latest: bundled };
}

/**
 * Every `uses: owner/repo@<sha> # vX.Y.Z` in the workflows, against the repo's newest tag; an action
 * in a folder of its repository (`owner/repo/path@<sha>`) is held to its repository's tags.
 */
function actionRows() {
  const rows = [];
  const seen = new Set();
  for (const { file, text } of workflows()) {
    for (const m of text.matchAll(/uses:\s*([\w.-]+\/[\w.-]+)(?:\/[\w./-]+)?@(\S+)(?:\s*#\s*(v[\d.]+))?/g)) {
      const [, repo, ref, comment] = m;
      if (seen.has(repo)) continue;
      seen.add(repo);
      if (!/^[0-9a-f]{40}$/.test(ref) || !comment) {
        throw new Error(`${file}: ${repo}@${ref} must be pinned to a commit with its version in a comment.`);
      }
      const tags = execFileSync("git", ["ls-remote", "--tags", `https://github.com/${repo}`], { encoding: "utf8" });
      const latest = [...tags.matchAll(/refs\/tags\/(v\d+\.\d+\.\d+)$/gm)].map((t) => t[1]).sort(compareVersions).at(-1);
      rows.push({ area: "action", name: repo, pinned: comment, latest: latest ?? comment });
    }
  }
  return rows;
}

/**
 * @types/node must describe the Node the code runs on, so its major is engines.node's. A newer
 * major is ahead of the latest this check computes, which judge() would pass as "ok".
 * @param {string} pinned the @types/node pin
 * @param {string} enginesNode package.json's engines.node
 * @returns {{ status: string, note: string, rule: boolean } | null}
 */
export function typesFollowNode(pinned, enginesNode) {
  const major = (/** @type {string} */ v) => v.match(/(\d+)/)?.[1];
  if (major(pinned) === major(enginesNode)) return null;
  return { status: "fail", rule: true, note: `types for Node ${major(pinned)}, but the app runs on Node ${major(enginesNode)}` };
}

/**
 * How many failures count. Rules-only counts the rules a change can break (`rule` failures, and
 * broken rules outside the rows: exceptions for names pinned nowhere, a workflow's uv that is not
 * the engine's), not pins behind their latest release.
 * @param {Array<{ status: string, rule?: boolean }>} rows
 * @param {number} brokenRules
 * @param {boolean} rulesOnly
 */
export function failureCount(rows, brokenRules, rulesOnly) {
  return rows.filter((r) => r.status === "fail" && (!rulesOnly || r.rule)).length + brokenRules;
}

export const HELP = {
  name: "npm run versions",
  usage: "[-- --rules-only]",
  summary: "Check that every pinned tool, language, library and action is its latest stable release, or excepted.",
  example: "npm run versions -- --rules-only",
  /** @type {Array<[string, string]>} */
  options: [["--rules-only", "fail only on the rules a change can break, not on pins behind their latest release"]],
};

async function main() {
  const started = startTool(HELP, process.argv.slice(2));
  if (started !== null) {
    process.exitCode = started;
    return;
  }
  const rulesOnly = process.argv.includes("--rules-only");
  const policy = JSON.parse(read("versions.json"));
  const exceptions = new Map((policy.exceptions ?? []).map((/** @type {any} */ e) => [e.name, e]));
  const now = Date.now();
  const enginesNode = String(JSON.parse(read("package.json")).engines.node);
  const raw = [...(await npmRows()), ...(await pythonRows()), pythonVersionRow(), await nodeRow(), ...actionRows()];
  /** @type {Row[]} */
  const rows = raw.map((r) => ({
    ...r,
    ...((r.name === "@types/node" && typesFollowNode(r.pinned, enginesNode))
      || (r.name === "Node (Electron)" && nodeFollowsElectron(r.pinned, enginesNode, r.latest))
      || judge({ ...r, exception: exceptions.get(r.name), now })),
  }));
  const width = Math.max(...rows.map((r) => r.name.length));
  for (const r of rows) {
    const mark = { ok: "  ok  ", grace: " grace", excepted: "except", fail: " FAIL " }[r.status];
    console.log(`${mark}  ${r.area.padEnd(6)} ${r.name.padEnd(width)}  ${r.pinned.padEnd(10)} latest ${r.latest}${r.note ? `  — ${r.note}` : ""}`);
  }
  for (const name of exceptions.keys()) {
    if (!rows.some((r) => r.name === name)) console.log(` FAIL   versions.json has an exception for ${name}, which is not pinned anywhere.`);
  }
  const uvProblems = workflowUvProblems(workflows(), engineUvPin(read("engine/pyproject.toml")));
  for (const problem of uvProblems) console.log(` FAIL   ${problem}`);
  const stray = [...exceptions.keys()].filter((n) => !rows.some((r) => r.name === n)).length;
  const failed = failureCount(rows, stray + uvProblems.length, rulesOnly);
  if (rulesOnly && !failed) console.log("\nrules only: pins follow the rules (being behind is judged on main and weekly).");
  if (failed) {
    console.log(`\n${failed} pin(s) fail. Fix a broken rule; update a pin that is behind, or add a dated exception with a reason to versions.json.`);
    process.exitCode = 1;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    console.error(error.message);
    process.exitCode = 2;
  });
}
