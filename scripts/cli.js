// @ts-check
// What the repo's Node scripts share as tools (spec 028, requirement 2), as oneframe/cli.py is for
// the engine's: `--help` with a one-line description, an example and help for each option; the
// same exit codes, documented in docs/development.md; and a refusal of an option they do not know,
// which says how to see the help.

/** The exit codes every tool uses, Python or Node. */
export const EXIT = Object.freeze({ DONE: 0, FAILED: 1, BAD_INPUT: 2, STOPPED: 130 });
export const EXIT_CODES = "Exit codes: 0 done, 1 failed, 2 bad input (nothing was started), 130 stopped by Ctrl+C.";
export const HELP_NEXT = "Add --help to see how to use it.";

/**
 * @typedef {object} ToolHelp
 * @property {string} name how a person starts it, e.g. "npm run docs:check"
 * @property {string} summary what it does, in one line
 * @property {string} example a command a person may copy
 * @property {Array<[string, string]>} [options] each option, as written, and what it does
 * @property {string} [usage] the arguments after the name, e.g. "[--write]"
 */

/**
 * The help a tool prints for --help.
 * @param {ToolHelp} help
 */
export function helpText({ name, summary, example, options = [], usage = "" }) {
  const all = [...options, ["--help", "show this help, and end"]];
  const width = Math.max(...all.map(([flag]) => flag.length));
  return [
    `usage: ${name}${usage ? ` ${usage}` : ""}`,
    "",
    summary,
    "",
    "options:",
    ...all.map(([flag, what]) => `  ${flag.padEnd(width)}  ${what}`),
    "",
    "Example:",
    `  ${example}`,
    "",
    EXIT_CODES,
  ].join("\n");
}

/**
 * Whether the arguments ask for help.
 * @param {string[]} argv
 */
export function wantsHelp(argv) {
  return argv.includes("--help") || argv.includes("-h");
}

/**
 * The tool's start: with --help, its help, and DONE; with an option it does not know, what was
 * wrong and how to see the help, and BAD_INPUT; else null, for the tool to go on.
 * @param {ToolHelp} help
 * @param {string[]} argv
 * @param {string[]} [valued] the options that take a value, which is not an option itself
 * @returns {number | null}
 */
export function startTool(help, argv, valued = []) {
  if (wantsHelp(argv)) {
    console.log(helpText(help));
    return EXIT.DONE;
  }
  const known = new Set((help.options ?? []).map(([flag]) => flag.split(/[ =]/)[0]));
  const unknown = argv.filter((a, i) => a.startsWith("-") && !known.has(a.split("=")[0]) && !valued.includes(argv[i - 1]));
  if (unknown.length) {
    console.error(`${help.name}: ${unknown[0]} is not an option it knows. ${HELP_NEXT}`);
    return EXIT.BAD_INPUT;
  }
  return null;
}
