// @ts-check
// Electron's main process: one window, one engine, and a single narrow door between them.
//
// The renderer is sandboxed and isolated, and can do exactly two things: ask one of the methods
// listed in ENGINE_METHODS or APP_METHODS (methods.js), and listen to the engine's events. It cannot
// read files, start processes or open windows. The method and the shape of its arguments are
// checked in door.js; the engine checks their values. Every answer is a value, a failure included,
// and no answer or event names a path on this machine (door.js's forPage).

import { app, BrowserWindow, dialog, ipcMain, protocol, session, shell } from "electron";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

import { PAGE_PARTITION, boot } from "./boot.js";
import { answer, forPage } from "./door.js";
import { EngineClient, EngineError } from "./engine.js";
import { appFailure } from "./failures.js";
import { RotatingLog } from "./log.js";
import { REPO_ROOT, engineCommand, findUv, layout, uvMissing } from "./paths.js";
import { VALUE_SCHEME, carrierMimes, valueHandler } from "./values.js";

// The page as npm run page:build bundles it (scripts/page-build.js), never app/renderer/ itself.
const RENDERER = path.join(REPO_ROOT, "dist", "renderer", "index.html");
const RENDERER_URL = pathToFileURL(RENDERER).href;
const EXTERNAL_HOSTS = new Set(["github.com"]);

// ONEFRAME_NO_SANDBOX=1 is for automated tests in containers that run as root, where Chromium's
// OS-level sandbox cannot start. It never applies otherwise; the page stays isolated either way.
if (process.env.ONEFRAME_NO_SANDBOX === "1") app.commandLine.appendSwitch("no-sandbox");
else app.enableSandbox();

// The page reads a run's values by key through this scheme (values.js), which must be known
// before the app is ready. It serves nothing but a committed value.
protocol.registerSchemesAsPrivileged([
  // corsEnabled: the page is a file:// page, so its fetch of a value is cross-origin (values.js).
  { scheme: VALUE_SCHEME, privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true, corsEnabled: true } },
]);

// Electron's folders under the data root first (the dev root in a checkout, the app's own root once
// packaged; ONEFRAME_DATA overrides either), then the single-instance lock, which is one per root.
const { root: data, first } = boot(app);
if (!first) app.quit();
const log = new RotatingLog(path.join(layout(data).logs, "app.log"));
/** The folders no answer or event the page receives may name (door.js). */
const PLACES = Object.freeze({ data, repo: REPO_ROOT, home: homedir() });
/** The photos the open dialog offers: what the image source reads. */
const IMAGES = ["jpg", "jpeg", "png", "webp", "tif", "tiff", "bmp"];
/** @type {EngineClient | null} */
let engine = null;
/** @type {BrowserWindow | null} */
let win = null;

process.on("uncaughtException", (error) => log.write("main", `uncaught: ${error.stack ?? error}`));
process.on("unhandledRejection", (reason) => log.write("main", `unhandled rejection: ${String(reason)}`));

/**
 * Why the engine is not running, once that is known: the page may have subscribed too late for
 * the engine.failed event, so the door answers its requests with this (door.js).
 * @type {import("./failures.js").Failure | null}
 */
let down = null;

/** @typedef {import("../protocol.js").Wire.Event} Event the contract's (app/protocol.d.ts) */

/** Where the door logs a message contracts/protocol.json does not declare, once per name. @param {string} line */
const logProtocol = (line) => log.write("protocol", line);

/** An event, as the page may see it (door.js). @param {Event} payload */
function send(payload) {
  if (win && !win.isDestroyed()) win.webContents.send("engine:event", forPage(payload, PLACES, { log: logProtocol }));
}

/** The system's open dialog, for photo.pick: the file chosen, or null. */
async function pickPhoto() {
  if (!win || win.isDestroyed()) return null;
  const chosen = await dialog.showOpenDialog(win, {
    title: "Pick a photo",
    properties: ["openFile"],
    filters: [{ name: "Images", extensions: IMAGES }],
  });
  return chosen.canceled ? null : (chosen.filePaths[0] ?? null);
}

async function startEngine() {
  const uv = findUv();
  if (!uv) {
    const { message, next } = uvMissing();
    down = appFailure("no_uv", message, next);
    send({ event: "engine.failed", ...down });
    return;
  }
  const spec = engineCommand(uv, data, app.isPackaged);
  const client = new EngineClient({ ...spec, requestTimeoutMs: 60_000 });
  engine = client;
  client.on("log", (line) => log.write("engine", line));
  client.on("event", (/** @type {Event} */ event) => {
    // Kept before it is sent, so a page that subscribes a moment later still learns why.
    if (event.event === "engine.failed") down = new EngineError(String(event.message), event).failure;
    send(event);
  });
  let started = false;
  client.on("exit", (info) => {
    log.write("main", `engine exited: ${JSON.stringify(info)}`);
    // An engine that never started has said why (engine.failed, from it or from the catch below);
    // a bare "the engine stopped" sent after it would hide the reason and what to do.
    if (!started) return;
    down = appFailure("not_running", `The engine stopped (code ${info.code}).`, "Restart the app.");
    send({ event: "engine.exit", code: info.code });
  });
  try {
    const ready = await client.start();
    started = true;
    log.write("main", `engine ready: ${JSON.stringify(ready)}`);
    send(ready);
  } catch (error) {
    log.write("main", `engine failed to start: ${String(error)}`);
    // An engine that said why it refused has already sent its own engine.failed to the page.
    down = error instanceof EngineError ? error.failure : appFailure("start_failed", String(error));
    if (!(error instanceof EngineError)) send({ event: "engine.failed", ...down });
  }
}

function createWindow() {
  win = new BrowserWindow({
    width: 1400,
    height: 900,
    title: "Oneframe Lab",
    backgroundColor: "#16181c",
    webPreferences: {
      preload: path.join(REPO_ROOT, "app", "preload", "preload.cjs"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
      spellcheck: false,
      partition: PAGE_PARTITION,
    },
  });
  win.removeMenu();
  if (!existsSync(RENDERER)) {
    dialog.showErrorBox("The page is not built", "Run npm run page:build, or start the app with npm start, which builds it.");
    app.quit();
    return;
  }
  win.loadFile(RENDERER);
  win.on("closed", () => {
    win = null;
  });
}

app.on("web-contents-created", (_event, contents) => {
  contents.setWindowOpenHandler(({ url }) => {
    try {
      if (EXTERNAL_HOSTS.has(new URL(url).hostname)) shell.openExternal(url);
    } catch {
      // not a URL: nothing to open
    }
    return { action: "deny" };
  });
  contents.on("will-navigate", (event, url) => {
    if (url !== RENDERER_URL) event.preventDefault();
  });
});

// Answered with a value, a failure included, so its kind, reason and next reach the page (door.js).
ipcMain.handle("engine:request", (event, method, params) =>
  answer(engine, event.senderFrame?.url, RENDERER_URL, method, params, down,
    { pick: pickPhoto, places: PLACES, log: logProtocol }));

app.whenReady().then(() => {
  // app.quit() above does not stop this file: a second launch on the same root opens no window and
  // starts no engine, and the first one comes to the front ("second-instance" below).
  if (!first) return;
  for (const each of [session.defaultSession, session.fromPartition(PAGE_PARTITION)]) {
    each.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
    // Local only: a session would fetch spelling dictionaries from Google at every start. Turning
    // the spellchecker off does not stop that; an empty list of languages does.
    each.setSpellCheckerLanguages([]);
    each.setSpellCheckerEnabled(false);
  }
  const contract = JSON.parse(readFileSync(path.join(REPO_ROOT, "contracts", "port-types.json"), "utf8"));
  session.fromPartition(PAGE_PARTITION).protocol.handle(VALUE_SCHEME, valueHandler({
    locate: (key, port) => (engine && engine.ready
      ? engine.request("values.locate", { key, port })
      : Promise.reject(new Error("The engine is not running."))),
    objects: layout(data).objects,
    mimes: carrierMimes(contract),
  }));
  createWindow();
  startEngine();
});

app.on("second-instance", () => {
  if (win) {
    if (win.isMinimized()) win.restore();
    win.focus();
  }
});

app.on("window-all-closed", () => app.quit());

app.on("will-quit", (event) => {
  if (!engine || !engine.ready) return;
  event.preventDefault();
  const closing = engine;
  engine = null;
  closing.stop().finally(() => app.quit());
});
