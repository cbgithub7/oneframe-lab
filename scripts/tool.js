// @ts-check
// Starts a command-line tool that opens a data root, the way the app starts the engine: uv runs it
// from the locked engine project, with uv's own temporary files (its lock, for one) kept under the
// tool's data root, in `tools_tmp`, rather than in the system temporary folder. Every npm script
// that opens a data root goes through here (spec 003, task 8):
//
//   node scripts/tool.js <module> [args...]      e.g. oneframe.bench_fit test.vram --set n=1
//   node scripts/tool.js <file.py> [args...]     e.g. engine/tests/fit_check.py
//
// A tool ending in `.py` is a file in the repo, run by its absolute path (spec 013); anything else
// is a module.
// The data root is the one the tool will open: `--data <folder>` when given, else ONEFRAME_DATA,
// else the dev root. Ctrl+C reaches the tool itself, which treats it as a Stop; this script waits
// for the tool to end and exits with its code.
//
// npm waits for this script on Linux (checked), but not on Windows: there it passes Ctrl+C on by
// ending the script's shell outright (@npmcli/run-script kills it, and libuv's kill is
// TerminateProcess; read from their sources, not run on Windows) and gives the prompt back while
// the tool is still stopping, so its last lines can print after the prompt (spec 003, AC8's report,
// finding 3). Nothing here can change that. The model tools wait for a store still held instead;
// the other tools do not.

import { spawn } from "node:child_process";
import { mkdirSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { REPO_ROOT, dataRoot, findUv, layout, temporaryEnv, uvMissing } from "../app/main/paths.js";
import { EXIT, helpText, wantsHelp } from "./cli.js";

export const HELP = {
  name: "node scripts/tool.js",
  usage: "<module | file.py> [args...]",
  summary: "Run one of the engine's tools with uv, its temporary files kept under its data folder.",
  example: "node scripts/tool.js oneframe.diagnose --help",
  /** @type {Array<[string, string]>} */
  options: [
    ["<module | file.py>", "the tool: a module such as oneframe.diagnose, or a .py file in the repo"],
    ["[args...]", "the tool's own arguments; add --help after the tool for its help"],
  ],
};

/**
 * The data root the tool will open.
 * @param {string[]} args the tool's own arguments
 * @param {NodeJS.ProcessEnv} env
 * @param {string} cwd where relative paths start, as for the tool
 * @param {string} [platform]
 * @param {string} [home]
 */
export function toolRoot(args, env, cwd, platform = process.platform, home = homedir()) {
  const at = args.indexOf("--data");
  const given = at >= 0 ? args[at + 1] : args.find((a) => a.startsWith("--data="))?.slice("--data=".length);
  if (given) return path.resolve(cwd, given);
  return dataRoot(env, platform, home, false);
}

/**
 * Make the folder uv's temporary files go in, under the tool's data folder. Null when it was
 * made; else what to say, for a folder that cannot be made or written (spec 028): what happened
 * and what to do, never Node's trace.
 * @param {string} tmp
 * @param {string} root the tool's data folder
 * @returns {string | null}
 */
export function makeToolTmp(tmp, root) {
  try {
    mkdirSync(tmp, { recursive: true });
    return null;
  } catch (error) {
    const why = /** @type {NodeJS.ErrnoException} */ (error).code ?? "";
    const plain = {
      EACCES: "you may not write there", EPERM: "you may not write there", EROFS: "the drive is read-only",
      ENOTDIR: "part of the path is a file, not a folder", EEXIST: "part of the path is a file, not a folder",
      ENOSPC: "the drive is full",
    }[why] ?? (/** @type {Error} */ (error).message || "it could not be made");
    return `The data folder ${root} cannot be used: ${plain}. Choose a folder you can write to, with --data or `
      + "ONEFRAME_DATA, then try again.";
  }
}

/**
 * The command that runs `tool` with `args`, and the temporary folder uv is given.
 * @param {string} uv
 * @param {string} tool a module, or a `.py` file relative to the repo
 * @param {string[]} args
 * @param {NodeJS.ProcessEnv} [env]
 * @param {string} [cwd]
 */
export function toolCommand(uv, tool, args, env = process.env, cwd = process.cwd()) {
  const tmp = layout(toolRoot(args, env, cwd)).tools_tmp;
  const target = tool.endsWith(".py") ? [path.resolve(REPO_ROOT, tool)] : ["-m", tool];
  /** @type {NodeJS.ProcessEnv} */
  const childEnv = { ...env, ...temporaryEnv(tmp) };
  return {
    command: uv,
    args: ["run", "--project", path.join(REPO_ROOT, "engine"), "--frozen", "python", "-B", ...target, ...args],
    env: childEnv,
    tmp,
  };
}

function main() {
  const [tool, ...args] = process.argv.slice(2);
  if (!tool || wantsHelp([tool])) {
    if (tool) console.log(helpText(HELP));
    else console.error(`node scripts/tool.js: name the tool to run. Add --help to see how to use it.`);
    return process.exit(tool ? EXIT.DONE : EXIT.BAD_INPUT);
  }
  const uv = findUv();
  if (!uv) {
    const { message, next } = uvMissing();
    console.error(`${message} ${next}`);
    return process.exit(EXIT.BAD_INPUT);
  }
  const { command, args: argv, env, tmp } = toolCommand(uv, tool, args);
  const refused = makeToolTmp(tmp, toolRoot(args, process.env, process.cwd()));
  if (refused) {
    console.error(refused);
    return process.exit(EXIT.BAD_INPUT);
  }
  const child = spawn(command, argv, { stdio: "inherit", env });
  // Ctrl+C goes to the tool too, which stops and says so; this waits for it rather than leaving it.
  process.on("SIGINT", () => {});
  child.on("error", (error) => {
    console.error(`uv could not be started (${command}): ${error.message}. Install uv, or set ONEFRAME_UV to its path.`);
    process.exit(EXIT.BAD_INPUT);
  });
  child.on("exit", (code, signal) => process.exit(code ?? (signal ? EXIT.STOPPED : EXIT.FAILED)));
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
