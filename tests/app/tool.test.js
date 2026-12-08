// @ts-check
// scripts/tool.js starts every command-line tool that opens a data root (spec 003, AC7): uv's
// temporary files go under the tool's root, so with TMP, TEMP and TMPDIR pointed at an empty
// folder, each tool leaves nothing there.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";

import { REPO_ROOT, dataRoot, findUv, uvMissing } from "../../app/main/paths.js";
import { EXIT, EXIT_CODES, HELP_NEXT } from "../../scripts/cli.js";
import { toolCommand, toolRoot } from "../../scripts/tool.js";

test("the tool's root is --data, then ONEFRAME_DATA, then the dev root", () => {
  const env = { ONEFRAME_DATA: "/srv/oneframe" };
  assert.equal(toolRoot(["x", "--data", "rel/root"], env, "/work", "linux", "/home/ana"), path.resolve("/work", "rel/root"));
  assert.equal(toolRoot(["--data=/abs/root"], env, "/work", "linux", "/home/ana"), path.resolve("/abs/root"));
  assert.equal(toolRoot(["x"], env, "/work", "linux", "/home/ana"), "/srv/oneframe");
  assert.equal(toolRoot([], {}, "/work", "linux", "/home/ana"), dataRoot({}, "linux", "/home/ana", false));
});

test("uv runs the tool from the locked engine with its temporary folder under the root", () => {
  const root = path.resolve("/data/root");
  const made = toolCommand("uv", "oneframe.diagnose", ["--data", root], { PATH: "p", TMP: "/tmp" }, "/");
  const tmp = path.join(root, "cache", "tools", "tmp");
  assert.equal(made.tmp, tmp);
  assert.deepEqual([made.env.TMP, made.env.TEMP, made.env.TMPDIR, made.env.PATH], [tmp, tmp, tmp, "p"]);
  assert.deepEqual(made.args, ["run", "--project", path.join(REPO_ROOT, "engine"), "--frozen", "python", "-B", "-m",
    "oneframe.diagnose", "--data", root]);
});

test("a tool given as a .py path runs that file, by its absolute path", () => {
  const made = toolCommand("uv", "engine/tests/fit_check.py", ["--data", "/d"], { PATH: "p" }, "/elsewhere");
  assert.deepEqual(made.args, ["run", "--project", path.join(REPO_ROOT, "engine"), "--frozen", "python", "-B",
    path.join(REPO_ROOT, "engine", "tests", "fit_check.py"), "--data", "/d"]);
  const absolute = path.join(REPO_ROOT, "engine", "tests", "fit_check.py");
  assert.equal(toolCommand("uv", absolute, [], { PATH: "p" }, "/").args[6], absolute);
});

test("every npm tool that opens a data root starts through scripts/tool.js", () => {
  const scripts = JSON.parse(readFileSync(path.join(REPO_ROOT, "package.json"), "utf8")).scripts;
  for (const name of ["bench:runtime", "bench:fit", "diagnose", "models:download", "models:pin", "runtime:check"]) {
    assert.match(scripts[name], /^node scripts\/tool\.js oneframe\./, name);
  }
  assert.equal(scripts["bench:fit-check"], "node scripts/tool.js engine/tests/fit_check.py");
  assert.match(scripts["engine:check"], /&& npm run runtime:check &&/, "engine:check");
});

const uv = findUv();
const usable = uv !== null && spawnSync(uv, ["--version"]).status === 0;

test("with TMP, TEMP and TMPDIR pointed at an empty folder, each tool leaves nothing there",
  { skip: !usable && "uv not found", timeout: 300_000 }, () => {
    const scratch = mkdtempSync(path.join(tmpdir(), "oneframe-tool-"));
    const empty = path.join(scratch, "tmp");
    const data = path.join(scratch, "data");
    /** @type {NodeJS.ProcessEnv} */
    const env = { ...process.env, TMP: empty, TEMP: empty, TMPDIR: empty };
    delete env.ONEFRAME_DATA;
    const noRuntimes = path.join(scratch, "runtimes");
    try {
      mkdirSync(empty);
      mkdirSync(noRuntimes);
      const runs = [
        ["oneframe.diagnose", "--data", data],
        ["oneframe.bench_runtime", "no-such-runtime", "--data", data],
        ["oneframe.bench_fit", "no.such.node", "--data", data],
        ["oneframe.models.tools", "download", "no.such.node", "--data", data],
        ["oneframe.models.tools", "pin", "no.such.node", "--data", data],
        ["engine/tests/fit_check.py", "--data", data, "--runtimes", noRuntimes],
      ];
      for (const args of runs) {
        const done = spawnSync(process.execPath, [path.join(REPO_ROOT, "scripts", "tool.js"), ...args],
          { cwd: REPO_ROOT, env, encoding: "utf8", timeout: 120_000 });
        assert.notEqual(done.status, null, `${args[0]} did not end: ${done.stderr}`);
        assert.deepEqual(readdirSync(empty), [], `${args.join(" ")} left something in TMP:\n${done.stderr}`);
      }
      assert.ok(readdirSync(path.join(data, "reports")).length > 0, "diagnose wrote its report under the root");
    } finally {
      rmSync(scratch, { recursive: true, force: true });
    }
  });

test("bench:fit-check runs spec 002's check from the tests folder",
  { skip: !usable && "uv not found", timeout: 300_000 }, () => {
    const scratch = mkdtempSync(path.join(tmpdir(), "oneframe-fit-check-"));
    const data = path.join(scratch, "data");
    const noRuntimes = path.join(scratch, "runtimes");
    /** @type {NodeJS.ProcessEnv} */
    const env = { ...process.env };
    delete env.ONEFRAME_DATA;
    try {
      mkdirSync(noRuntimes);
      // The npm script's own command, with node as this one: npm itself is not needed to run it.
      const [node, ...command] = JSON.parse(readFileSync(path.join(REPO_ROOT, "package.json"), "utf8"))
        .scripts["bench:fit-check"].split(" ");
      assert.equal(node, "node");
      const done = spawnSync(process.execPath, [...command, "--data", data, "--runtimes", noRuntimes],
        { cwd: REPO_ROOT, env, encoding: "utf8", timeout: 120_000 });
      assert.equal(done.status, 0, done.stderr);
      // Under the root's reports/, read from there: the path printed may spell the folder another way
      // (Windows' short names).
      const reports = readdirSync(path.join(data, "reports"));
      assert.equal(reports.length, 1, done.stdout);
      assert.match(readFileSync(path.join(data, "reports", reports[0]), "utf8"), /^Not measured: /m);
    } finally {
      rmSync(scratch, { recursive: true, force: true });
    }
  });

test("test_each_dev_tool_helps_and_exits_cleanly", async () => {
  // Every Node script a person runs: --help says what it does, gives an example and helps with
  // each option, and an option it does not know is bad input, said as such (spec 028, AC2).
  const scripts = JSON.parse(readFileSync(path.join(REPO_ROOT, "package.json"), "utf8")).scripts;
  const files = new Set(["scripts/tool.js", ...Object.values(scripts)
    .map((command) => /^node (scripts\/[\w-]+\.js)/.exec(String(command))?.[1])
    .filter((file) => file !== undefined)]);
  assert.ok(files.size >= 6, [...files].join(", "));
  for (const file of files) {
    const { HELP } = await import(pathToFileURL(path.join(REPO_ROOT, file)).href);
    assert.ok(HELP?.summary && !HELP.summary.includes("\n"), `${file} has no one-line summary`);
    const help = spawnSync(process.execPath, [file, "--help"], { cwd: REPO_ROOT, encoding: "utf8", timeout: 60_000 });
    assert.equal(help.status, EXIT.DONE, `${file} --help: ${help.stderr}`);
    assert.ok(help.stdout.includes(HELP.summary), `${file} --help has no summary:\n${help.stdout}`);
    assert.ok(help.stdout.includes(`Example:\n  ${HELP.example}`), `${file} --help has no example`);
    assert.ok(help.stdout.includes(EXIT_CODES), `${file} --help has no exit codes`);
    for (const [flag, what] of HELP.options ?? []) {
      assert.ok(what && help.stdout.includes(flag), `${file} --help does not explain ${flag}`);
    }
    if (file === "scripts/tool.js") continue; // the tool's own options are the tool's to judge
    const wrong = spawnSync(process.execPath, [file, "--no-such-option"], { cwd: REPO_ROOT, encoding: "utf8", timeout: 60_000 });
    assert.equal(wrong.status, EXIT.BAD_INPUT, `${file} --no-such-option: ${wrong.stdout}${wrong.stderr}`);
    assert.ok(wrong.stderr.includes(HELP_NEXT), wrong.stderr);
  }
  assert.deepEqual(EXIT, { DONE: 0, FAILED: 1, BAD_INPUT: 2, STOPPED: 130 });
  const docs = readFileSync(path.join(REPO_ROOT, "docs", "development.md"), "utf8");
  for (const code of Object.values(EXIT)) assert.match(docs, new RegExp(`[|] ${code} `), `exit code ${code} is not documented`);

  const scratch = mkdtempSync(path.join(tmpdir(), "oneframe-tool-help-"));
  try {
    // An unusable --data: a folder under a file, made inside the test's own folder. Any file stands
    // for uv, which is never started.
    const blocker = path.join(scratch, "a-file");
    writeFileSync(blocker, "not a folder");
    /** @type {NodeJS.ProcessEnv} */
    const env = { ...process.env, ONEFRAME_UV: process.execPath };
    const data = path.join(blocker, "data");
    const unwritable = spawnSync(process.execPath, ["scripts/tool.js", "oneframe.diagnose", "--data", data],
      { cwd: REPO_ROOT, env, encoding: "utf8", timeout: 60_000 });
    assert.equal(unwritable.status, EXIT.BAD_INPUT, unwritable.stderr);
    assert.match(unwritable.stderr, /^The data folder .+ cannot be used: part of the path is a file, not a folder\. Choose a folder you can write to, with --data or ONEFRAME_DATA, then try again\.$/m);
    assert.ok(unwritable.stderr.includes(data), unwritable.stderr);
    assert.doesNotMatch(unwritable.stderr, /\n\s+at |Error:|ENOTDIR|EEXIST/, unwritable.stderr);

    // A bad ONEFRAME_UV: the no_uv message, not spawn ENOENT.
    const missing = path.join(scratch, "no-such-uv");
    assert.equal(findUv({ ONEFRAME_UV: missing, PATH: "" }), null);
    assert.equal(findUv({ ONEFRAME_UV: process.execPath, PATH: "" }), process.execPath);
    // A command's name is looked for on PATH, as the engine's find_uv starts it.
    const node = path.basename(process.execPath, ".exe");
    assert.equal(findUv({ ONEFRAME_UV: node, PATH: path.dirname(process.execPath) }), process.execPath);
    assert.equal(findUv({ ONEFRAME_UV: "no-such-uv", PATH: path.dirname(process.execPath) }), null);
    assert.deepEqual(uvMissing({ ONEFRAME_UV: missing }), {
      message: `uv was not found at ${missing}, which ONEFRAME_UV names.`, next: "Install uv, or set ONEFRAME_UV to its path." });
    const badUv = spawnSync(process.execPath, ["scripts/tool.js", "oneframe.diagnose", "--data", path.join(scratch, "data")],
      { cwd: REPO_ROOT, env: { ...process.env, ONEFRAME_UV: missing }, encoding: "utf8", timeout: 60_000 });
    assert.equal(badUv.status, EXIT.BAD_INPUT, badUv.stderr);
    assert.equal(badUv.stderr.trim(), `uv was not found at ${missing}, which ONEFRAME_UV names. Install uv, or set ONEFRAME_UV to its path.`);
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
});
