// @ts-check
// Where things live. Everything the app writes goes under one data root the person can see and
// remove: the node cache, model weights, runtimes, uv's own cache and Pythons, Electron's folders,
// and logs. This mirrors the engine's oneframe/layout.py, and contracts/layout.json holds the cases
// both test suites check, so the two never disagree about where a file is.

import { existsSync, mkdirSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

/** The folder holding app/, engine/, contracts/ and nodes/ in development. */
export const REPO_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");

export const ROOT_FILE = "oneframe-root.json";
/** Per platform family: the dev root's folder name, then the packaged app's. */
const NAMES = { win32: ["OneframeLab-dev", "OneframeLab"], other: ["oneframe-lab-dev", "oneframe-lab"] };
const DRIVE = /^[A-Za-z]:\\/;
const UNC = /^\\\\[^\\]+\\[^\\]+/;

/**
 * `value` as an absolute path in the platform's spelling, with `.`, `..` and repeated or trailing
 * separators gone; null when it is not absolute (empty, relative, or on Windows a path without a
 * drive or share, such as `C:x` or `\\x`), since nothing here knows the working folder. Spelled out
 * rather than left to Node's path or Python's ntpath, which disagree at the edges.
 * @param {string | undefined} value
 * @param {string} platform
 * @returns {string | null}
 */
export function absolute(value, platform) {
  if (!value) return null;
  let sep, head, rest;
  if (platform === "win32") {
    sep = "\\";
    const text = value.replaceAll("/", sep);
    const anchor = DRIVE.exec(text) ?? UNC.exec(text);
    if (!anchor) return null;
    head = anchor[0].replace(/\\+$/, "");
    rest = text.slice(anchor[0].length);
  } else {
    sep = "/";
    if (!value.startsWith(sep)) return null;
    head = "";
    rest = value;
  }
  /** @type {string[]} */
  const parts = [];
  for (const part of rest.split(sep)) {
    if (part === "" || part === ".") continue;
    if (part === "..") parts.pop();
    else parts.push(part);
  }
  return head + sep + parts.join(sep);
}

/**
 * @param {string} base
 * @param {string} platform
 * @param {...string} names
 */
function join(base, platform, ...names) {
  const sep = platform === "win32" ? "\\" : "/";
  let trimmed = base;
  while (trimmed.endsWith(sep)) trimmed = trimmed.slice(0, -1);
  return trimmed + sep + names.join(sep);
}

/**
 * The data root for this environment, platform and home folder. ONEFRAME_DATA wins when it is
 * absolute. Otherwise, on Windows, a folder in LOCALAPPDATA (or `<home>\\AppData\\Local`); elsewhere,
 * in XDG_DATA_HOME (or `<home>/.local/share`). A variable that is empty or relative is ignored, as
 * the XDG spec says of its own. Only the app knows whether it is packaged; it passes the root it
 * chose to the engine with --data.
 * @param {NodeJS.ProcessEnv} env
 * @param {string} platform
 * @param {string} home
 * @param {boolean} packaged
 */
export function dataRoot(env, platform, home, packaged) {
  const chosen = absolute(env.ONEFRAME_DATA, platform);
  if (chosen !== null) return chosen;
  const name = NAMES[platform === "win32" ? "win32" : "other"][packaged ? 1 : 0];
  const homeDir = absolute(home, platform);
  if (homeDir === null) throw new Error(`The home folder is not an absolute path: ${JSON.stringify(home)}`);
  const base = platform === "win32"
    ? absolute(env.LOCALAPPDATA, platform) ?? join(homeDir, platform, "AppData", "Local")
    : absolute(env.XDG_DATA_HOME, platform) ?? join(homeDir, platform, ".local", "share");
  return join(base, platform, name);
}

/**
 * Every path under one data root, by name, as oneframe/layout.py's Layout names them.
 * @param {string} root
 */
export function layout(root) {
  return Object.freeze({
    root_file: path.join(root, ROOT_FILE),
    settings: path.join(root, "settings.json"),
    learned: path.join(root, "memory", "learned.json"),
    cache: path.join(root, "cache"),
    cachedir_tag: path.join(root, "cache", "CACHEDIR.TAG"),
    objects: path.join(root, "cache", "objects"),
    tmp: path.join(root, "cache", "tmp"),
    runtime_caches: path.join(root, "cache", "runtime"),
    pycache: path.join(root, "cache", "pycache"),
    electron_cache: path.join(root, "cache", "electron"),
    app_tmp: path.join(root, "cache", "electron", "tmp"),
    tools_tmp: path.join(root, "cache", "tools", "tmp"),
    electron: path.join(root, "electron"),
    models: path.join(root, "models"),
    store_file: path.join(root, "models", "oneframe-store.json"),
    blobs: path.join(root, "models", "blobs"),
    partials: path.join(root, "models", "partial"),
    records: path.join(root, "models", "records"),
    runtimes: path.join(root, "runtimes"),
    uv_cache: path.join(root, "uv", "cache"),
    uv_python: path.join(root, "uv", "python"),
    logs: path.join(root, "logs"),
    journals: path.join(root, "logs", "journal"),
    step_logs: path.join(root, "logs", "steps"),
    crashes: path.join(root, "logs", "crashes"),
    locks: path.join(root, "logs", "locks"),
    inputs: path.join(root, "inputs"),
    graphs: path.join(root, "graphs"),
    reports: path.join(root, "reports"),
  });
}

/**
 * Find uv: ONEFRAME_UV, then PATH. The packaged app will carry its own pinned uv; until then a
 * developer's uv is used and the engine project pins the minimum version it accepts. An
 * ONEFRAME_UV that names no file finds nothing, rather than a path that fails to start (spec 028):
 * the person set it, so PATH is not tried behind their back, and uvMissing says what to do.
 * @param {NodeJS.ProcessEnv} [env]
 * @param {NodeJS.Platform} [platform]
 * @returns {string | null}
 */
export function findUv(env = process.env, platform = process.platform) {
  const dirs = (env.PATH ?? env.Path ?? "").split(path.delimiter).filter(Boolean);
  /** @param {string} file */
  const found = (file) => [file, ...(platform === "win32" && !file.toLowerCase().endsWith(".exe") ? [`${file}.exe`] : [])]
    .find((candidate) => existsSync(candidate)) ?? null;
  if (env.ONEFRAME_UV) {
    const named = env.ONEFRAME_UV;
    // A command's name (`uv`) is looked for on PATH, as the engine's find_uv starts it; a path, there.
    if (!/[\\/]/.test(named)) return dirs.map((dir) => found(path.join(dir, named))).find(Boolean) ?? null;
    return found(named);
  }
  const extra = [path.join(homedir(), ".local", "bin"), path.join(homedir(), ".cargo", "bin")];
  for (const dir of [...dirs, ...extra]) {
    const candidate = found(path.join(dir, "uv"));
    if (candidate) return candidate;
  }
  return null;
}

/**
 * Why findUv found nothing, said as the `no_uv` failure says it: what happened, and what to do.
 * @param {NodeJS.ProcessEnv} [env]
 * @returns {{ message: string, next: string }}
 */
export function uvMissing(env = process.env) {
  return {
    message: env.ONEFRAME_UV ? `uv was not found at ${env.ONEFRAME_UV}, which ONEFRAME_UV names.` : "uv was not found.",
    next: "Install uv, or set ONEFRAME_UV to its path.",
  };
}

/**
 * The variables that name a process's temporary folder. oneframe/environment.py names the same,
 * and contracts/layout.json holds the two equal.
 */
export const TEMP_VARIABLES = Object.freeze(["TMP", "TEMP", "TMPDIR"]);
/**
 * uv keeps its package cache and downloaded Pythons under the data root, in these folders of
 * layout(), so removing the data root removes them too, and hard links between cache and runtimes
 * stay on one volume. UV_SETTINGS keep it writing anything outside them: no python link in the
 * person's bin folder, no Windows registry entry. The engine sets the same for the uv it starts.
 */
export const UV_FOLDERS = Object.freeze(
  /** @type {const} */ ({ UV_CACHE_DIR: "uv_cache", UV_PYTHON_INSTALL_DIR: "uv_python" }));
export const UV_SETTINGS = Object.freeze({ UV_PYTHON_INSTALL_BIN: "0", UV_PYTHON_INSTALL_REGISTRY: "0" });

/**
 * Each temporary-folder variable set to `folder`.
 * @param {string} folder
 * @returns {Record<string, string>}
 */
export function temporaryEnv(folder) {
  return Object.fromEntries(TEMP_VARIABLES.map((name) => [name, folder]));
}

/**
 * The person's own folders of nodes and of graphs, from ONEFRAME_NODES and ONEFRAME_GRAPHS (lists,
 * as PATH is), as the engine's --nodes and --graphs, each after the repo's own folder: how a person
 * tries a node of their own, and how the e2e test gives its fixtures. A folder that is not absolute
 * is ignored, as dataRoot ignores one.
 * @param {NodeJS.ProcessEnv} env
 * @param {string} platform
 * @returns {string[]}
 */
export function folderArgs(env, platform) {
  const separator = platform === "win32" ? ";" : ":";
  /** @type {string[]} */
  const args = [];
  for (const [variable, flag, own] of [["ONEFRAME_NODES", "--nodes", "nodes"], ["ONEFRAME_GRAPHS", "--graphs", "graphs"]]) {
    const folders = (env[variable] ?? "").split(separator).map((f) => absolute(f, platform)).filter((f) => f !== null);
    if (folders.length === 0) continue;
    for (const folder of [path.join(REPO_ROOT, own), ...folders]) args.push(flag, folder);
  }
  return args;
}

/**
 * The command that starts the engine in development: uv runs it from the locked project, so the
 * interpreter and every package are exactly what engine/uv.lock says. It makes the app's temporary
 * folder, which uv uses until the engine takes a folder of its own.
 * @param {string} uv
 * @param {string} data
 * @param {boolean} [packaged] the engine records which kind of app made a root, and warns when the
 *   other kind uses it
 */
export function engineCommand(uv, data, packaged = false) {
  const folders = layout(data);
  const tmp = folders.app_tmp;
  mkdirSync(tmp, { recursive: true });
  /** @type {NodeJS.ProcessEnv} */
  const env = {
    ...process.env,
    ONEFRAME_ROOT: REPO_ROOT,
    ...Object.fromEntries(Object.entries(UV_FOLDERS).map(([name, folder]) => [name, folders[folder]])),
    ...UV_SETTINGS,
    // The engine's bytecode goes under the root, not beside its source in the install folder or in
    // nodes/. The engine keeps it from uv and from runtime children, which read their own.
    PYTHONPYCACHEPREFIX: folders.pycache,
    // uv's own lock for the engine's environment, and anything else it makes for a moment.
    ...temporaryEnv(tmp),
  };
  return {
    command: uv,
    args: ["run", "--project", path.join(REPO_ROOT, "engine"), "--frozen", "python", "-m", "oneframe.server",
      "--data", data, ...folderArgs(process.env, process.platform), ...(packaged ? ["--packaged"] : [])],
    cwd: REPO_ROOT,
    env,
  };
}
