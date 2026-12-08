// @ts-check
// Spec 028, AC1: the README is a person's first-run guide, checked by scripts/check-docs.js on its
// structure and the facts it must hold, never word for word.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";

import { REPO_ROOT } from "../../app/main/paths.js";
import { QUICK_START_MAX_LINES, personVariables, readmeProblems } from "../../scripts/check-docs.js";

const README = readFileSync(path.join(REPO_ROOT, "README.md"), "utf8");

test("test_the_readme_is_a_first_run_guide", () => {
  const variables = personVariables(REPO_ROOT);
  for (const name of ["ONEFRAME_DATA", "ONEFRAME_UV", "ONEFRAME_NODES", "ONEFRAME_GRAPHS", "ONEFRAME_NO_SANDBOX"]) {
    assert.ok(variables.includes(name), `${name} is found among the variables the code reads`);
  }
  assert.ok(!variables.includes("ONEFRAME_ROOT"), "the variable the app sets for its engine is not the person's");
  assert.deepEqual(readmeProblems(README, REPO_ROOT, variables), [], "the README as it is");

  /** @param {string} text */
  const problems = (text) => readmeProblems(text, REPO_ROOT, variables);
  const quick = README.split("```powershell\n")[1].split("```")[0];
  const longer = README.replace(quick, `${quick}npm run page:build\n`);
  assert.equal(quick.trimEnd().split("\n").length, QUICK_START_MAX_LINES, "the quick start is at its limit");
  assert.match(problems(longer).join("\n"), /quick start is 6 lines; at most 5/);
  assert.match(problems(README.replace("npm install\nnpm start", "npm install\nnpm run engine:sync\nnpm start")).join("\n"),
    /engine:sync/);
  assert.match(problems(`${README}\nRun it as root: ONEFRAME_NO_SANDBOX=1 npm run e2e\n`).join("\n"),
    /sets ONEFRAME_NO_SANDBOX in the bash-only form/);
  assert.match(problems(README.replaceAll("$env:ONEFRAME_DATA = ", "$ONEFRAME_DATA = ")).join("\n"),
    /ONEFRAME_DATA's PowerShell form/);
  assert.match(problems(README.replace("```bash", "```sh")).join("\n"), /no bash form/);
  assert.match(problems(README.replace(/^!\[.*$/m, "")).join("\n"), /no screenshot/);
  assert.match(problems(README.replaceAll("1.3 GB", "a while")).join("\n"), /MoGe-2's download size/);
  assert.match(problems(README.replace("A command's own options go after `--`", "Options go")).join("\n"), /the `npm run <tool> -- <args>` rule/);
  assert.match(problems(README.replaceAll("(docs/development.md)", "(docs/handoff.md)")).join("\n"), /does not link the developer docs/);
});
