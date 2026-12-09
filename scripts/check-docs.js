// @ts-check
// Every repo path the rules and docs name must exist, and a spec being worked on stays short.
// Run: node scripts/check-docs.js
//
// A stale rules file is worse than none: an agent follows it confidently. This catches the most
// common kind of staleness -- a file or folder renamed or removed while the docs still point at
// it. It checks relative markdown links in every doc, and, in the documents that describe the
// current state (not specs, which describe what is to be built, nor reviews, which are dated
// records kept as the owner read them), paths written in backticks.
//
// A spec is the contract the owner approves once; every line of it spends the owner's attention.
// One that is not yet done may be at most SPEC_MAX_LINES long (specs/README.md), not counting its
// "Decisions taken", the log written while the work goes on, after the approval. A finished spec
// is history, and is left as it ended.

import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { sizeText } from "../app/renderer/words.js";
import { startTool } from "./cli.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const TOP = ["app", "engine", "nodes", "contracts", "scripts", "docs", "specs", "tests", "runtimes", ".claude", ".github"];
const ROOT_FILES = new Set(["package.json", "package-lock.json", "versions.json", "AGENTS.md", "CLAUDE.md", "README.md",
  "tsconfig.json", "tsconfig.base.json", "tsconfig.page.json", "tsconfig.preload.json", "playwright.config.js", "ruff.toml", "pyrightconfig.json", "eslint.config.js", ".node-version"]);

/** @param {string} dir @returns {string[]} */
function markdownFiles(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...markdownFiles(full));
    else if (entry.name.endsWith(".md")) out.push(full);
  }
  return out;
}

/**
 * The part of a path pattern that must exist: everything before the first placeholder.
 * `runtimes/<id>/uv.lock` -> `runtimes`; `nodes/*\/node.json` -> `nodes`.
 * @param {string} p
 */
export function literalPrefix(p) {
  const parts = p.split("/");
  const cut = parts.findIndex((part) => /[<>*{}]|NNN/.test(part));
  return (cut === -1 ? parts : parts.slice(0, cut)).filter(Boolean).join("/");
}

/**
 * Paths named in backticks that look like this repo's paths.
 * @param {string} text
 * @returns {string[]}
 */
export function backtickPaths(text) {
  const out = [];
  for (const m of text.matchAll(/`([^`\s]+)`/g)) {
    let p = m[1].replace(/[.,;:]$/, "");
    if (p.startsWith("oneframe/")) p = `engine/src/${p}`;
    const top = p.split("/")[0];
    if ((TOP.includes(top) && p.includes("/")) || ROOT_FILES.has(p)) out.push(p);
  }
  return out;
}

export const SPEC_MAX_LINES = 200;

/** The section of a spec the cap leaves out: its heading, and every line up to the next section. */
const LOG_SECTION = /^## Decisions taken\s*$/;

/**
 * The lines of a spec the cap counts: all but its "Decisions taken" section, which is written as
 * the work goes on, after the owner approved the rest (the review of 2026-11-07, decision 3).
 * @param {string} text the spec.md
 */
export function countedLines(text) {
  let counted = 0;
  let inLog = false;
  for (const line of text.replace(/\n$/, "").split("\n")) {
    if (/^## /.test(line)) inLog = LOG_SECTION.test(line);
    if (!inLog) counted += 1;
  }
  return counted;
}

/**
 * Why a spec is too long, or null: only a spec not yet done or dropped is held to the cap, or to
 * the length the owner allowed it (`Length allowed: N lines`, specs/README.md), over the lines
 * `countedLines` counts.
 * @param {string} text the spec.md
 * @returns {string | null}
 */
export function specTooLong(text) {
  const status = /^Status:\s*(.*)$/m.exec(text)?.[1] ?? "";
  if (/^(done|dropped)\b/i.test(status)) return null;
  const allowed = /^Length allowed:\s*(\d+) lines\b/m.exec(text);
  const cap = allowed ? Number(allowed[1]) : SPEC_MAX_LINES;
  const lines = countedLines(text);
  if (lines <= cap) return null;
  return allowed
    ? `is ${lines} lines; the owner allowed it ${cap}`
    : `is ${lines} lines; a spec being worked on is at most ${SPEC_MAX_LINES}`;
}

/**
 * Relative link targets in markdown: [text](target), without anchors, skipping URLs.
 * @param {string} text
 */
export function linkTargets(text) {
  return [...text.matchAll(/\]\(([^)\s]+)\)/g)].map((m) => m[1])
    .filter((t) => !/^[a-z]+:/i.test(t) && !t.startsWith("#"))
    .map((t) => t.split("#")[0]);
}

/** The variables the app sets for its own engine, which a person never sets. */
const INTERNAL_VARIABLES = new Set(["ONEFRAME_ROOT"]);
/** The longest quick start the README may open with (spec 028, requirement 1). */
export const QUICK_START_MAX_LINES = 5;

/**
 * Every `ONEFRAME_*` variable the app, the scripts and the engine read, but those the app sets for
 * its own engine.
 * @param {string} root
 * @returns {string[]}
 */
export function personVariables(root) {
  /** @type {Set<string>} */
  const found = new Set();
  /** @param {string} dir */
  const walk = (dir) => {
    if (!existsSync(dir)) return;
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (/\.(js|py)$/.test(entry.name)) {
        for (const m of readFileSync(full, "utf8").matchAll(/\bONEFRAME_[A-Z_]*[A-Z]\b/g)) found.add(m[0]);
      }
    }
  };
  for (const dir of ["app/main", "scripts", "engine/src"]) walk(path.join(root, dir));
  return [...found].filter((v) => !INTERNAL_VARIABLES.has(v)).sort();
}

/**
 * What the first run downloads, read from what ships rather than named here: the graph the app
 * opens first (the first of graphs/*.json by name, as the engine lists them), and for each of its
 * nodes with files, its title (up to any bracket, "MoGe-2") and the size of the files its default
 * checkpoint reads, as the page writes a size.
 * @param {string} root @returns {Array<{ name: string, size: string }>}
 */
export function firstRunDownloads(root) {
  const graphs = readdirSync(path.join(root, "graphs")).filter((f) => f.endsWith(".json")).sort();
  if (graphs.length === 0) return [];
  const graph = JSON.parse(readFileSync(path.join(root, "graphs", graphs[0]), "utf8"));
  const found = [];
  for (const row of Object.values(graph.nodes ?? {})) {
    const file = path.join(root, "nodes", String(/** @type {any} */ (row).node), "node.json");
    if (!existsSync(file)) continue;
    const manifest = JSON.parse(readFileSync(file, "utf8"));
    const checkpoint = manifest.files_by ? manifest.params?.[manifest.files_by]?.default : undefined;
    const files = (manifest.files ?? []).filter((/** @type {any} */ f) => !f.checkpoints || f.checkpoints.includes(checkpoint));
    if (files.length === 0) continue;
    found.push({
      name: String(manifest.title).split(" (")[0],
      size: sizeText(files.reduce((/** @type {number} */ sum, /** @type {any} */ f) => sum + Number(f.size), 0)),
    });
  }
  return found;
}

/**
 * Why the README is not a person's first-run guide (spec 028, AC1), checked by its structure and the
 * facts it must hold, never word for word: it opens with what the app is and a screenshot, before
 * any section; states the `npm run <tool> -- <args>` rule there, once; its quick start is a
 * PowerShell block of at most QUICK_START_MAX_LINES lines, with a bash one beside it, and names the
 * first download's size; nothing asks for `engine:sync`; every variable a person may set has its
 * PowerShell and bash forms, and none the bash-only `VAR=x cmd` form; and the developer content it
 * moved out lives under docs/ and is linked.
 * @param {string} text the README @param {string} root @param {string[]} variables `personVariables(root)`
 * @returns {string[]}
 */
export function readmeProblems(text, root, variables, downloads = firstRunDownloads(root)) {
  const problems = [];
  const top = text.split(/^## /m)[0];
  if (!/^# \S/.test(text)) problems.push("does not open with the app's name as its title");
  if (top.replace(/^# .*$/m, "").replace(/!\[[^\]]*\]\([^)]*\)/g, "").trim().split(/\s+/).length < 20) {
    problems.push("does not say what the app is before its first section");
  }
  const shot = /!\[[^\]]+\]\(([^)\s]+\.(?:png|jpg|webp))\)/.exec(top);
  if (!shot) problems.push("has no screenshot before its first section");
  else if (!existsSync(path.join(root, shot[1]))) problems.push(`its screenshot ${shot[1]} does not exist`);
  if (!/`npm run [^`]*-- [^`]*`/.test(top) || !/after `--`/.test(top)) {
    problems.push("does not state the `npm run <tool> -- <args>` rule before its first section");
  }
  if ((text.match(/after `--`/g) ?? []).length > 1) problems.push("states the `--` rule more than once");
  const quick = /^## Quick start[^\n]*\n([\s\S]*?)(?=^## )/m.exec(text)?.[1] ?? "";
  const blocks = [...quick.matchAll(/^```(\w*)\n([\s\S]*?)^```/gm)].map((m) => ({ lang: m[1], lines: m[2].trimEnd().split("\n") }));
  if (blocks[0]?.lang !== "powershell") problems.push("its quick start does not begin with a PowerShell block");
  else if (blocks[0].lines.length > QUICK_START_MAX_LINES) {
    problems.push(`its quick start is ${blocks[0].lines.length} lines; at most ${QUICK_START_MAX_LINES}`);
  }
  if (!blocks.some((b) => b.lang === "bash")) problems.push("its quick start has no bash form");
  const firstRun = /^## Your first run[^\n]*\n([\s\S]*?)(?=^## )/m.exec(text)?.[1] ?? "";
  for (const { name, size } of downloads) {
    if (!firstRun.includes(name) || !firstRun.includes(size)) problems.push(`its first run does not name ${name}'s download size (${size})`);
  }
  if (/engine:sync/.test(text)) problems.push("asks for engine:sync, which npm start does not need");
  for (const name of variables) {
    if (!text.includes(`$env:${name} = `)) problems.push(`does not give ${name}'s PowerShell form ($env:${name} = ...)`);
    if (!text.includes(`export ${name}=`)) problems.push(`does not give ${name}'s bash form (export ${name}=...)`);
  }
  const inline = /(?:^|[\s`])((?:ONEFRAME|HF)_[A-Z_]+=\S*) +(?:npm|node|npx|xvfb-run|electron)\b/m.exec(text);
  if (inline) problems.push(`sets ${inline[1].split("=")[0]} in the bash-only form \`${inline[1]} <command>\``);
  if (!/\]\(docs\/development\.md\)/.test(text)) problems.push("does not link the developer docs (docs/development.md)");
  else if (!existsSync(path.join(root, "docs", "development.md"))
    || !/^## Commands$/m.test(readFileSync(path.join(root, "docs", "development.md"), "utf8"))) {
    problems.push("its developer docs (docs/development.md) have no Commands section");
  }
  return problems;
}

/**
 * Every problem in the docs under `root`: a link or a backticked path to nothing, a spec being
 * worked on that is too long, and a README that is not a first-run guide.
 * @param {string} root
 * @returns {{ docs: number, problems: string[] }}
 */
export function checkDocs(root) {
  const docs = [...["AGENTS.md", "CLAUDE.md", "README.md"].map((f) => path.join(root, f)).filter((f) => existsSync(f)),
    ...[path.join(root, "docs"), path.join(root, "specs"), path.join(root, ".claude", "skills")]
      .filter((d) => existsSync(d)).flatMap((d) => markdownFiles(d))];
  const problems = [];
  for (const file of docs) {
    const rel = path.relative(root, file).split(path.sep).join("/");
    if (rel.startsWith("specs/_template/")) continue;
    const text = readFileSync(file, "utf8");
    if (rel === "README.md") {
      for (const why of readmeProblems(text, root, personVariables(root))) problems.push(`README.md: ${why}`);
    }
    for (const target of linkTargets(text)) {
      if (!existsSync(path.resolve(path.dirname(file), target))) problems.push(`${rel}: link to ${target}, which does not exist`);
    }
    if (/^specs\/\d{3}-[^/]+\/spec\.md$/.test(rel)) {
      const why = specTooLong(text);
      if (why) problems.push(`${rel}: ${why}`);
    }
    if (rel.startsWith("specs/")) continue; // specs name files that are still to be built
    if (rel.startsWith("docs/reviews/")) continue; // a review names files as they were that day
    for (const p of backtickPaths(text)) {
      const prefix = literalPrefix(p);
      if (prefix && !existsSync(path.join(root, prefix))) problems.push(`${rel}: names ${p}, and ${prefix} does not exist`);
      else if (prefix === p && p.endsWith("/") && !statSync(path.join(root, p)).isDirectory()) {
        problems.push(`${rel}: names ${p} as a folder, which it is not`);
      }
    }
  }
  return { docs: docs.length, problems };
}

export const HELP = {
  name: "npm run docs:check",
  summary: "Check that every path the docs name exists, the README is a first-run guide, and open specs stay short.",
  example: "npm run docs:check",
};

function main() {
  const started = startTool(HELP, process.argv.slice(2));
  if (started !== null) {
    process.exitCode = started;
    return;
  }
  const { docs, problems } = checkDocs(ROOT);
  if (problems.length) {
    for (const p of problems) console.log(p);
    console.log(`\ncheck-docs: ${problems.length} problem(s). Update the docs in the same change as the code, and keep a`
      + " spec to its contract (specs/README.md).");
    process.exitCode = 1;
    return;
  }
  console.log(`check-docs: ok (${docs} documents).`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
