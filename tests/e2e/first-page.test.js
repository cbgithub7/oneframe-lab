// @ts-check
// The first page, end to end (spec 017, AC4 and AC5): the app started on an empty data root, with
// the test nodes and graphs of tests/app/fixtures/ beside the repo's, and the system's open dialog
// replaced, in the main process, by one that answers the fixture photo. Every wait is on the
// page's own state, with a deadline, and says what it waited for.
import { _electron as electron, expect, test } from "@playwright/test";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const FIXTURES = path.join(ROOT, "tests", "app", "fixtures");
const PHOTO = path.join(FIXTURES, "photo.png");

/** The app on a new, empty data root, its dialog answering the fixture photo. */
async function start() {
  const data = mkdtempSync(path.join(tmpdir(), "oneframe-e2e-"));
  // A container that runs as root cannot start Chromium's sandbox (app/main/main.js); nowhere else.
  const args = process.env.ONEFRAME_NO_SANDBOX === "1" ? ["--no-sandbox", ROOT] : [ROOT];
  const app = await electron.launch({
    args,
    cwd: ROOT,
    env: {
      ...process.env,
      ONEFRAME_DATA: data,
      ONEFRAME_NODES: path.join(FIXTURES, "nodes"),
      ONEFRAME_GRAPHS: path.join(FIXTURES, "graphs"),
    },
  });
  await app.evaluate(({ dialog }, photo) => {
    dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [photo] });
  }, PHOTO);
  const page = await app.firstWindow();
  await expect(page.locator("#engine-status"), "the engine said it is ready").toHaveAttribute("data-state", "ready", { timeout: 90_000 });
  const close = async () => {
    await app.close();
    rmSync(data, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  };
  return { app, page, close, data };
}

/**
 * What a failed test saw, printed into the test's output (CI keeps it in the job's log): the
 * status lines, each card's phase and words, each pane's state, and the end of the app's log,
 * which holds the engine's own lines.
 * @param {import("@playwright/test").Page} page @param {string} data
 */
async function report(page, data) {
  const quick = { timeout: 2_000 };
  /** @type {Record<string, unknown>} */
  let seen;
  try {
    seen = {
      engine: await page.locator("#engine-status").textContent(quick),
      run: await page.locator("#run-status").textContent(quick),
      cards: await Promise.all((await page.locator("article.card").all()).map(async (card) => [
        await card.getAttribute("data-step", quick), await card.getAttribute("data-phase", quick),
        await card.locator(".run").innerText(quick)])),
      panes: await Promise.all((await page.locator("section.pane").all()).map(async (pane) => [
        await pane.getAttribute("data-pane", quick), await pane.getAttribute("data-state", quick),
        await pane.locator(".caption").textContent(quick)])),
    };
  } catch (error) {
    seen = { unreadable: String(error) };
  }
  const log = path.join(data, "logs", "app.log");
  const tail = existsSync(log) ? readFileSync(log, "utf8").split(/\r?\n/).slice(-80).join("\n") : "(no app.log)";
  const text = `The page:\n${JSON.stringify(seen, null, 2)}\n\nThe end of app.log:\n${tail}`;
  console.log(text);
  await test.info().attach("what the page saw", { body: text, contentType: "text/plain" });
}

/**
 * Open a graph by its title, and pick the photo for its source.
 * @param {import("@playwright/test").Page} page @param {string} title
 */
async function openWithPhoto(page, title) {
  await page.getByRole("combobox", { name: "Graph", exact: true }).selectOption({ label: title });
  await expect(page.getByRole("heading", { name: "Photo", exact: true }), `${title} opened`).toBeVisible();
  const photo = page.locator('article[data-step="photo"]');
  await photo.getByRole("button", { name: "Pick a photo" }).click();
  await expect(photo.locator(".photo .name"), "the picked photo is named").toHaveText("photo.png");
}

test("the first page runs a graph and shows two results", async () => {
  const { page, close, data } = await start();
  try {
    await openWithPhoto(page, "Test: a relief, seen two ways");
    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(page.locator('article[data-step="relief"]'), "the relief step ended done").toHaveAttribute("data-phase", "done", { timeout: 60_000 });
    const panes = page.locator("section.pane");
    await expect(panes, "the graph's two panes").toHaveCount(2);
    for (const pane of await panes.all()) {
      await expect(pane, `${await pane.getAttribute("data-pane")} drew its value`).toHaveAttribute("data-state", "drawn", { timeout: 60_000 });
      const url = String(await pane.getAttribute("data-value"));
      expect(url, "read through the value protocol").toMatch(/^oneframe-value:\/\/[0-9a-f]{64}\/[a-z_]+$/);
      const status = await page.evaluate(async (u) => (await fetch(u)).status, url);
      expect(status, `${url} is served`).toBe(200);
    }
    await expect(page.locator('section.pane[data-pane="relief.points"] .caption')).toHaveText(/^drew 3,072 of 3,072 points$/);
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("Stop ends a run and the page says so", async () => {
  const { page, close, data } = await start();
  try {
    await openWithPhoto(page, "Test: a node that waits");
    const card = page.locator('article[data-step="wait"]');
    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(card, "the waiting node started").toHaveAttribute("data-phase", "running");
    await page.getByRole("button", { name: "Stop", exact: true }).click();
    await expect(card, "its card says stopped within 5 s").toHaveAttribute("data-phase", "stopped", { timeout: 5_000 });
    await expect(card.locator(".phase")).toHaveText("Stopped");
    await expect(page.locator("#run-status")).toHaveText("The run was stopped.");
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("a pane shows a collection one item at a time", async () => {
  // Spec 021, AC8: a node that makes three images; its card says three items, its pane shows the
  // first, read by that item's own key, and its Next, pressed from the keyboard, shows the second.
  const { page, close, data } = await start();
  try {
    await page.getByRole("combobox", { name: "Graph", exact: true }).selectOption({ label: "Test: three images, one at a time" });
    const card = page.locator('article[data-step="three"]');
    await expect(card, "the graph opened").toBeVisible();
    await page.getByRole("button", { name: "Run", exact: true }).click();
    await expect(card, "the step ended done").toHaveAttribute("data-phase", "done", { timeout: 60_000 });
    await expect(card.locator(".items"), "its card counts its items").toHaveText("3 items");
    const pane = page.locator('section.pane[data-pane="three.images"]');
    await expect(pane, "the pane drew its first item").toHaveAttribute("data-state", "drawn", { timeout: 60_000 });
    await expect(pane.locator("nav.items .item")).toHaveText("Item 1 of 3");
    await expect(pane.locator(".caption")).toHaveText("1 x 1 px");
    const first = String(await pane.getAttribute("data-value"));
    expect(first, "read by the item's own key").toMatch(/^oneframe-value:\/\/[0-9a-f]{64}\/images%3A0$/);
    expect(await page.evaluate(async (u) => (await fetch(u)).status, first), `${first} is served`).toBe(200);

    const next = pane.getByRole("button", { name: "Next item of Three: images" });
    await next.focus();
    await page.keyboard.press("Enter");
    await expect(pane.locator("nav.items .item"), "Next showed the second").toHaveText("Item 2 of 3");
    await expect(pane, "the second item drawn").toHaveAttribute("data-value", /\/images%3A1$/, { timeout: 30_000 });
    await expect(pane.locator(".caption")).toHaveText("2 x 2 px");
    await expect(next, "Next keeps the keyboard's focus").toBeFocused();
    await expect(pane.getByRole("button", { name: "Previous item of Three: images" })).toBeEnabled();
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("Run to here runs up to a card", async () => {
  // Spec 022, AC5: Run to here, pressed from the keyboard on the card in the middle of a line of
  // three, ends with that card done and the card after it never started.
  const { page, close, data } = await start();
  try {
    await openWithPhoto(page, "Test: three steps in a line");
    const middle = page.locator('article[data-step="hand"]');
    const after = page.locator('article[data-step="relief"]');
    const here = middle.getByRole("button", { name: "Run to here: Hand on", exact: true });
    await here.focus();
    await page.keyboard.press("Enter");
    await expect(middle, "the middle card ended done").toHaveAttribute("data-phase", "done", { timeout: 60_000 });
    await expect(page.locator("#run-status"), "the run ended").toHaveText("The run is done.", { timeout: 30_000 });
    await expect(page.locator('article[data-step="photo"]'), "what it depends on ran").toHaveAttribute("data-phase", "done");
    await expect(after, "the card after it never started").toHaveAttribute("data-phase", "idle");
    await expect(after.locator(".run"), "and says nothing of a run").toHaveText("");
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("a second run waits for the device and says so", async () => {
  // Spec 023, AC8: while a first run's step holds the engine's slot, Run to here on another card
  // shows that card queued behind the first, in words; when the first ends, the card ends done.
  // The first step waits its 8 s (the fixture's own seconds): that is the evidence the second
  // waited for it, so the deadlines below are longer than it.
  const { page, close, data } = await start();
  try {
    await openWithPhoto(page, "Test: two steps for the engine");
    const wait = page.locator('article[data-step="wait"]');
    const quick = page.locator('article[data-step="quick"]');
    await wait.getByRole("button", { name: "Run to here: Wait", exact: true }).click();
    await expect(wait, "the first run's step holds the engine").toHaveAttribute("data-phase", "running", { timeout: 30_000 });
    const here = quick.getByRole("button", { name: "Run to here: Quick", exact: true });
    await expect(here, "Run to here stays enabled while a run goes").toBeEnabled();
    await here.focus();
    await page.keyboard.press("Enter");
    await expect(quick, "the second run's step waits its turn").toHaveAttribute("data-phase", "queued", { timeout: 5_000 });
    await expect(quick.locator(".phase"), "and says so, in words").toHaveText("Queued for the engine, behind Wait (another run)");
    await expect(page.locator("#run-status"), "the bar counts the runs").toHaveText("2 runs are going…");
    await expect(page.locator("#stop"), "Stop stops them all, and says so").toHaveText("Stop all");
    await expect(wait, "the first run's step went on").toHaveAttribute("data-phase", "running");
    await expect(wait, "the first run's step ended done").toHaveAttribute("data-phase", "done", { timeout: 30_000 });
    await expect(quick, "then the second's").toHaveAttribute("data-phase", "done", { timeout: 30_000 });
    await expect(page.locator("#run-status"), "both runs ended").toHaveText("The run is done.", { timeout: 10_000 });
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("Stop all ends every run, and the bar says the runs were stopped", async () => {
  // Spec 023's fix-up: with two runs going, Stop reads "Stop all"; once both are stopped, the bar
  // says so of both, and Stop reads "Stop" again.
  const { page, close, data } = await start();
  try {
    await openWithPhoto(page, "Test: a node that waits");
    const run = page.getByRole("button", { name: "Run", exact: true });
    await run.click();
    await run.click();
    await expect(page.locator("#run-status"), "both runs go").toHaveText("2 runs are going…", { timeout: 30_000 });
    await page.getByRole("button", { name: "Stop all", exact: true }).click();
    await expect(page.locator("#run-status"), "both were stopped").toHaveText("The runs were stopped.", { timeout: 10_000 });
    await expect(page.locator("#stop")).toHaveText("Stop");
    await expect(page.locator("#stop")).toBeDisabled();
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("a ninth run is refused, and a refusal stays until the person acts", async () => {
  // Spec 023's fix-up: eight runs of one graph go at once (the first makes Wait, which the others
  // wait for), and a ninth is refused in words that stay while the runs' events go on and end;
  // a refusal the person's next action brings (Save with no name) replaces it, and stays too, until
  // they act again. The first run's Wait is set to 20 s, so the eight are still going at the ninth.
  const { page, close, data } = await start();
  try {
    await openWithPhoto(page, "Test: two steps for the engine");
    const seconds = page.locator("#ctl-wait-seconds");
    await seconds.fill("20");
    await seconds.press("Tab");
    await expect(page.locator("#ctl-wait-seconds-note"), "Wait's seconds set").toHaveText("set");
    const run = page.getByRole("button", { name: "Run", exact: true });
    const status = page.locator("#run-status");
    const wait = page.locator('article[data-step="wait"]');
    for (let n = 0; n < 8; n += 1) await run.click();
    await expect(status, "eight runs go").toHaveText("8 runs are going…", { timeout: 15_000 });
    await expect(page.locator("#stop")).toHaveText("Stop all");
    await run.click();
    const ninth = "8 runs are going, which is as many as can go at once. Press Stop to end them, or wait for one to end.";
    await expect(status, "the ninth is refused, in words").toHaveText(ninth);
    await expect(wait, "the newest run waits for the first's Wait").toHaveAttribute("data-phase", "queued");
    await expect(wait, "then is answered from the cache").toHaveAttribute("data-phase", "cached", { timeout: 40_000 });
    await expect(status, "the runs' events did not take the refusal away").toHaveText(ninth);

    await page.locator("#graph-name").fill("");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(status, "the person acted: their action's refusal").toHaveText("Give the graph a name to save it under.");
    await expect(page.locator("#stop"), "every run ended").toBeDisabled({ timeout: 30_000 });
    await expect(status, "the runs' endings did not take it away").toHaveText("Give the graph a name to save it under.");

    await run.click();
    await expect(status, "the person acted again: the bar says what the runs do").toHaveText("The run is done.", { timeout: 30_000 });
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});

test("unavailable actions say why from the keyboard, and the page fits 800x600", async () => {
  // Spec 028, AC3 in the app: with no photo picked, Run cannot be pressed, and says why in a
  // tooltip the keyboard reaches; the banner says the same, by the card's label, and its link takes
  // the focus to the card's control; ids sit behind Technical details; New clears the last run's
  // status; and at 800x600 the bar's actions, the banner and the cards are on screen, with nothing
  // wider than the window.
  const { app, page, close, data } = await start();
  try {
    await page.getByRole("combobox", { name: "Graph", exact: true }).selectOption({ label: "Test: a relief, seen two ways" });
    await expect(page.getByRole("heading", { name: "Photo", exact: true }), "the graph opened").toBeVisible();
    const run = page.locator("#run");
    const why = "Photo still needs a file. Pick one on the Photo card.";
    await expect(run, "Run cannot be pressed").toBeDisabled();
    await expect(page.locator("#cant-run"), "the banner says why, by the card's label").toHaveText(why);
    await expect(page.locator("#cant-run")).toHaveAttribute("aria-live", "polite");
    await page.locator("#graph-save").focus();
    await page.keyboard.press("Tab");
    await expect(run, "the keyboard reaches Run").toBeFocused();
    await expect(run).toHaveAttribute("aria-describedby", "run-why");
    await expect(page.locator("#run-why"), "its tooltip shows on focus").toBeVisible();
    await expect(page.locator("#run-why")).toHaveText(why);
    await run.press("Enter");
    await expect(page.locator('article[data-step="photo"]'), "a press that cannot run starts nothing").toHaveAttribute("data-phase", "idle");
    await page.locator("#cant-run").getByRole("button", { name: "Pick one on the Photo card." }).click();
    await expect(page.locator("#ctl-photo-path"), "the banner's link reaches the card's control").toBeFocused();
    await expect(page.locator("#install-all"), "nothing to install").toBeDisabled();
    await expect(page.locator("#install-all-why")).toHaveText("Everything this graph needs is installed.");

    const id = page.locator('article[data-step="photo"] header .id');
    await expect(id, "a node's id is behind Technical details").toBeHidden();
    await page.getByLabel("Technical details").check();
    await expect(id).toBeVisible();
    await page.getByLabel("Technical details").uncheck();

    await page.locator("#ctl-photo-path").click();
    await expect(page.locator("#cant-run"), "the banner goes once the photo is picked").toHaveText("");
    await expect(run).toBeEnabled();
    await run.click();
    await expect(page.locator("#run-status"), "the run ended").toHaveText("The run is done.", { timeout: 60_000 });
    await page.locator("#graph-new").click();
    await expect(page.locator("#run-status"), "New clears the last run's status").toHaveText("");

    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setContentSize(800, 600));
    await page.getByRole("combobox", { name: "Graph", exact: true }).selectOption({ label: "Test: a relief, seen two ways" });
    await expect.poll(() => page.evaluate("[innerWidth, innerHeight]"), "the window is 800x600").toEqual([800, 600]);
    expect(await page.evaluate("document.documentElement.scrollWidth"), "nothing wider than the window").toBeLessThanOrEqual(800);
    for (const selector of ["#run", "#stop", "#install-all", "#graph-save", "#cant-run", 'article[data-step="photo"]']) {
      const box = await page.locator(selector).boundingBox();
      expect(box, `${selector} is drawn`).not.toBeNull();
      const { x, y, width } = /** @type {{ x: number, y: number, width: number }} */ (box);
      expect(x >= 0 && x + width <= 800 && y >= 0 && y < 600, `${selector} is on screen at 800x600: ${JSON.stringify(box)}`).toBe(true);
    }
    await run.focus();
    const tip = await page.locator("#run-why").boundingBox();
    expect(tip && tip.x >= 0 && tip.x + tip.width <= 800 && tip.y + tip.height <= 600, `Run's tooltip is on screen: ${JSON.stringify(tip)}`).toBe(true);
  } catch (error) {
    await report(page, data);
    throw error;
  } finally {
    await close();
  }
});
