/**
 * Turn the backend's `difflib.SequenceMatcher` opcodes into per-side segments.
 *
 * The server already diffed the two recorded texts; re-diffing in the browser would risk a
 * second, different opinion. This module only projects those opcodes onto one side so the view
 * can mark the spans that changed. Anything malformed returns `null`, and the caller falls back
 * to the server's shared/A-only/B-only strings.
 *
 * The backend counts Unicode code points. A code-point boundary is not always a visible
 * boundary: combining marks, ZWJ emoji sequences, flags and `\r\n` are grapheme clusters. A
 * highlight that starts halfway through one of those can break the glyph or leave the reader
 * looking at a fragment. We therefore expand changed spans to whole grapheme clusters, without
 * changing the opcode ranges that the server recorded.
 */

export interface SideSegment {
  text: string;
  changed: boolean;
}

interface Range {
  start: number;
  end: number;
  changed: boolean;
}

const OPCODE_TAGS = new Set(["equal", "replace", "delete", "insert"]);

type SegmenterConstructor = new (
  locale?: string,
  options?: { granularity: "grapheme" },
) => { segment(input: string): Iterable<{ segment: string }> };

function graphemeBoundaries(source: string, chars: string[]): number[] {
  const boundaries = [0];
  const Segmenter = (Intl as unknown as { Segmenter?: SegmenterConstructor }).Segmenter;
  if (Segmenter) {
    try {
      const segmenter = new Segmenter(undefined, { granularity: "grapheme" });
      let codePointIndex = 0;
      for (const part of segmenter.segment(source)) {
        codePointIndex += Array.from(part.segment).length;
        if (codePointIndex > boundaries[boundaries.length - 1]) {
          boundaries.push(codePointIndex);
        }
      }
      if (boundaries[boundaries.length - 1] === chars.length) return boundaries;
    } catch {
      // Fall through to the deterministic code-point boundary set.
    }
  }
  boundaries.length = 0;
  for (let index = 0; index <= chars.length; index += 1) boundaries.push(index);
  return boundaries;
}

function boundaryAtOrBefore(boundaries: number[], codePoint: number): number {
  let low = 0;
  let high = boundaries.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (boundaries[middle] <= codePoint) low = middle;
    else high = middle - 1;
  }
  return low;
}

export function sideSegments(
  source: string,
  opcodes: unknown,
  side: "a" | "b",
): SideSegment[] | null {
  if (!Array.isArray(opcodes)) return null;
  const chars = Array.from(source);
  if (opcodes.length === 0) return chars.length === 0 ? [] : null;

  const ranges: Range[] = [];
  let cursor = 0;
  for (const raw of opcodes) {
    if (!Array.isArray(raw) || raw.length < 5) return null;
    const tag = raw[0];
    const start = side === "a" ? raw[1] : raw[3];
    const end = side === "a" ? raw[2] : raw[4];
    if (typeof tag !== "string" || !OPCODE_TAGS.has(tag)) return null;
    if (typeof start !== "number" || typeof end !== "number") return null;
    if (
      !Number.isInteger(start) ||
      !Number.isInteger(end) ||
      start < 0 ||
      end < start ||
      end > chars.length
    ) {
      return null;
    }
    // Opcodes must cover their side in order, with no gaps or overlaps. An insert on side A
    // and a delete on side B are zero-width on this side, so they must repeat the cursor.
    if (start !== cursor) return null;
    cursor = end;
    if (tag === "insert" && side === "a") {
      if (start !== end) return null;
      continue;
    }
    if (tag === "delete" && side === "b") {
      if (start !== end) return null;
      continue;
    }
    if (end > start) {
      ranges.push({ start, end, changed: tag !== "equal" });
    }
  }
  if (cursor !== chars.length) return null;

  const boundaries = graphemeBoundaries(source, chars);
  const clusterCount = boundaries.length - 1;
  const changed = new Array<boolean>(clusterCount).fill(false);
  for (const range of ranges) {
    const first = boundaryAtOrBefore(boundaries, range.start);
    const last = boundaryAtOrBefore(boundaries, range.end - 1);
    for (let index = first; index <= last; index += 1) {
      if (range.changed) changed[index] = true;
    }
  }

  const segments: SideSegment[] = [];
  for (let index = 0; index < clusterCount; index += 1) {
    const text = chars.slice(boundaries[index], boundaries[index + 1]).join("");
    if (!text) continue;
    const last = segments[segments.length - 1];
    if (last && last.changed === changed[index]) last.text += text;
    else segments.push({ text, changed: changed[index] });
  }

  if (segments.map((segment) => segment.text).join("") !== source) return null;
  return segments;
}
