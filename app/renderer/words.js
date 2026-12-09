// @ts-check
// How the page writes a size and a list (spec 028), as the engine writes them (files.size_text and
// files.join_and in oneframe/files.py): one way each, so a size or a list reads the same on a card,
// in the bar and in a message the engine sent.

/** The units a size is written in, largest first: [bytes in one, name, decimals]. */
const UNITS = /** @type {const} */ ([[1e9, "GB", 1], [1e6, "MB", 0], [1e3, "KB", 0]]);

/**
 * `value` to `places` decimals as Python's format writes it: an exact half goes to the even digit
 * (184.5 to "184"), where toFixed would go up, so a size reads the same here and in the engine's
 * words.
 * @param {number} value @param {number} places
 */
function fixed(value, places) {
  const scaled = value * 10 ** places;
  if (Number.isInteger(scaled * 2) && !Number.isInteger(scaled)) {
    const down = Math.floor(scaled);
    return ((down % 2 === 0 ? down : down + 1) / 10 ** places).toFixed(places);
  }
  return value.toFixed(places);
}

/**
 * A size in bytes as a person reads it: "1.3 GB", "400 MB"; "size not yet measured" for one nobody
 * measured. In the largest unit it reaches, or the next one up where rounding would make it 1000.
 * Zero is "0 bytes". Mirrors `files.size_text`.
 * @param {number | null | undefined} size
 */
export function sizeText(size) {
  if (typeof size !== "number" || !Number.isFinite(size)) return "size not yet measured";
  const bytes = Math.round(size);
  for (let i = 0; i < UNITS.length; i += 1) {
    let [scale, unit, places] = UNITS[i];
    if (bytes < scale) continue;
    if (i > 0 && Number(fixed(bytes / scale, places)) >= 1000) [scale, unit, places] = UNITS[i - 1];
    return `${fixed(bytes / scale, places)} ${unit}`;
  }
  return `${bytes} bytes`;
}

/**
 * The size an install would write, as `files.size_with_runtime` says it. Nothing measured:
 * "size not yet measured". Known bytes and an unmeasured runtime: "1.3 GB, plus a runtime whose
 * size isn't measured yet".
 * @param {number | null | undefined} known @param {boolean} unmeasured
 */
export function sizeWithRuntime(known, unmeasured) {
  if (typeof known !== "number" || !Number.isFinite(known)) return "size not yet measured";
  const said = sizeText(known);
  return unmeasured ? `${said}, plus a runtime whose size isn't measured yet` : said;
}

/**
 * A card's peak on the graphics card, through the one size formatter. `mb` is megabytes.
 * @param {number | null | undefined} mb
 */
export function peakText(mb) {
  if (typeof mb !== "number" || !Number.isFinite(mb)) return "";
  return `${sizeText(mb * 1e6)} on the card at most`;
}

/**
 * Several things named in one sentence: "a", "a and b", "a, b and c"; never a bare comma list.
 * @param {string[]} items @param {"and" | "or"} [word]
 */
export function joinAnd(items, word = "and") {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} ${word} ${items.at(-1)}`;
}
