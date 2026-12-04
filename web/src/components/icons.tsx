/**
 * The rail icon set: four marks, one per mode.
 *
 * Why these and not the previous drawings
 * ---------------------------------------
 * The first set was drawn ad hoc — each icon had its own circle radii, its own implicit grid and
 * its own stroke weight, so the rail read as four unrelated glyphs rather than as one set. It
 * also drifted from what the modes mean: Explore was the same "three connected nodes" idea as
 * Graph, so the only difference between two navigation targets was the number of circles.
 *
 * Every icon here obeys the same rules:
 *
 *   * **One grid.** 24 x 24 with a 2 px inset keyline, so optical size is consistent (all live
 *     inside an 18 px square). A glyph that is supposed to look like a shape (Compare's panels)
 *     gets the corners of that grid; a glyph that is supposed to look like a mark (Chat) is
 *     centred on it.
 *   * **One weight.** 1.5 px stroke at 24 units. The rail draws them at 20 px, so the rendered
 *     stroke is ~1.25 px — the same hairline as the panel rules they sit beside.
 *   * **Round caps and joins**, no fills. Nothing in this interface is filled except a marker
 *     whose size means something, and navigation means nothing measured.
 *   * **Meaning first.** The icon states the mode's *structure*: a thread with a turn taking it
 *     (Chat), a thread paired with its graph (Explore), the graph alone, larger (Graph), two
 *     panels with a shared axis (Compare). No mode is represented by "the same graph, smaller".
 *   * **`currentColor` and `aria-hidden`.** Colour comes from the button's own state, and the
 *     accessible name comes from the button's label, so the SVG is never a nameless duplicate.
 *
 * The marks are not decorative: each one is the only shape distinguishing one navigation target
 * from another, so they are drawn to survive a greyscale screenshot and a 20 px render.
 */

type IconProps = React.SVGProps<SVGSVGElement>;

const base = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.5,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
  focusable: "false",
} satisfies React.SVGProps<SVGSVGElement>;

/**
 * Chat: a speech panel whose tail turns down-left, plus one line of text. The turn in the tail
 * is what distinguishes it from a plain rectangle at 20 px.
 */
export function IconChat(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <path d="M4 5.5h16v10.5H9.2L4 19.5v-4z" />
      <path d="M7.6 9.4h8.2M7.6 12.4h5.2" />
    </svg>
  );
}

/**
 * Explore: the thread on the left, its graph on the right, joined by one edge. Two panes side
 * by side is literally what Explore is; the join is the parent→child relationship the mode
 * exists to show.
 */
export function IconExplore(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <path d="M3.5 4.5v15" />
      <path d="M6.4 8.2h3.1M6.4 12h3.1M6.4 15.8h3.1" />
      <circle cx="15.4" cy="6.6" r="1.9" />
      <circle cx="20" cy="17.4" r="1.9" />
      <path d="M15.4 8.5v3.4a2.4 2.4 0 0 0 2.4 2.4h.3" />
    </svg>
  );
}

/**
 * Graph: one origin, three descendants, three recorded edges — the shape of the canvas the mode
 * opens. Larger and centred, because the mode is the immersive one.
 */
export function IconGraph(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <circle cx="12" cy="5" r="2.1" />
      <circle cx="5.4" cy="18.4" r="2.1" />
      <circle cx="12" cy="18.4" r="2.1" />
      <circle cx="18.6" cy="18.4" r="2.1" />
      <path d="M12 8.4v2.4M6.6 17.1 11.1 8.9M12 15.6V9.5M17.4 17.1 12.9 8.9" />
    </svg>
  );
}

/**
 * Compare: two panels of equal weight, a dashed axis between them. The dashes are the point —
 * this is a diff, not a merge.
 */
export function IconCompare(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <rect x="3.2" y="4.6" width="7.4" height="14.8" rx="1" />
      <rect x="13.4" y="4.6" width="7.4" height="14.8" rx="1" />
      <path d="M12 3.2v17.6" strokeDasharray="1 3" />
    </svg>
  );
}

/** Return, used by the rail's "new conversation" control (mirrored by the caller). */
export function IconArrow(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <path d="M4.5 12h14m-5.5-5.5L18.5 12 13 17.5" />
    </svg>
  );
}

/** A branch point: the "fork from here" affordance. */
export function IconFork(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <circle cx="6.6" cy="5.4" r="2" />
      <circle cx="17.4" cy="18.6" r="2" />
      <path d="M6.6 7.4v3.2a3 3 0 0 0 3 3h4.6a3 3 0 0 1 3 3v1" />
    </svg>
  );
}

export function IconPlus(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <path d="M12 5.5v13M5.5 12h13" />
    </svg>
  );
}

export function IconChevron(props: IconProps) {
  return (
    <svg {...base} {...props}>
      <path d="m9.5 5.5 6.5 6.5-6.5 6.5" />
    </svg>
  );
}
