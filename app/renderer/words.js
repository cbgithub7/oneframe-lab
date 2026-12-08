// @ts-check
// How the page writes a size and a list (spec 028), as the engine writes them (files.size_text and
// files.join_and in oneframe/files.py): one way each, so a size or a list reads the same on a card,
// in the bar and in a message the engine sent.

/** The units a size is written in, largest first: [bytes in one, name, decimals]. */
const UNITS = /** @type {const} */ ([[1e9, "GB", 1], [1e6, "MB", 0], [1e3, "KB", 0]]);

/**
 * A size in bytes as a person reads it: "1.3 GB", "400 MB"; "unknown" for one nobody measured.
 * In the largest unit it reaches, or the next one up where rounding would make it 1000.
 * @param {number | null | undefined} size
 */
export function sizeText(size) {
  if (typeof size !== "number" || !Number.isFinite(size)) return "unknown";
  const bytes = Math.round(size);
  for (let i = 0; i < UNITS.length; i += 1) {
    let [scale, unit, places] = UNITS[i];
    if (bytes < scale) continue;
    if (i > 0 && Number((bytes / scale).toFixed(places)) >= 1000) [scale, unit, places] = UNITS[i - 1];
    return `${(bytes / scale).toFixed(places)} ${unit}`;
  }
  return `${bytes} bytes`;
}

/**
 * Several things named in one sentence: "a", "a and b", "a, b and c"; never a bare comma list.
 * @param {string[]} items @param {"and" | "or"} [word]
 */
export function joinAnd(items, word = "and") {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} ${word} ${items.at(-1)}`;
}
