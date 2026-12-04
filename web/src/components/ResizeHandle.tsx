/**
 * A draggable, keyboard-operable divider.
 *
 * `role="separator"` with `aria-valuenow` is the one ARIA role that actually describes a
 * resizer, and it comes with a keyboard contract: arrows must move it. A pointer-only handle
 * would make the whole layout unreachable without a mouse, which for a workspace whose entire
 * point is arranging panes is not an acceptable gap.
 */

import { useCallback, useRef } from "react";

interface ResizeHandleProps {
  label: string;
  value: number;
  min: number;
  max: number;
  /** +1 when dragging right grows the panel, -1 when the panel is on the right. */
  direction?: 1 | -1;
  onChange: (next: number) => void;
  onReset: () => void;
  testId?: string;
}

export default function ResizeHandle({
  label, value, min, max, direction = 1, onChange, onReset, testId,
}: ResizeHandleProps) {
  const dragging = useRef<{ startX: number; startValue: number } | null>(null);

  const onPointerDown = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    dragging.current = { startX: event.clientX, startValue: value };
    (event.target as HTMLElement).setPointerCapture?.(event.pointerId);
  }, [value]);

  const onPointerMove = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    const origin = dragging.current;
    if (!origin) return;
    const delta = (event.clientX - origin.startX) * direction;
    onChange(origin.startValue + delta);
  }, [direction, onChange]);

  const endDrag = useCallback(() => {
    dragging.current = null;
  }, []);

  const onKeyDown = useCallback((event: React.KeyboardEvent<HTMLDivElement>) => {
    const step = event.shiftKey ? 32 : 8;
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      onChange(value - step * direction);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      onChange(value + step * direction);
    } else if (event.key === "Home") {
      event.preventDefault();
      onChange(min);
    } else if (event.key === "End") {
      event.preventDefault();
      onChange(max);
    } else if (event.key === "Enter") {
      event.preventDefault();
      onReset();
    }
  }, [direction, max, min, onChange, onReset, value]);

  return (
    <div
      className="resize-handle"
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={Math.round(value)}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      data-testid={testId}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onKeyDown={onKeyDown}
      onDoubleClick={onReset}
      title={`${label} — drag, arrows to nudge, double-click to reset`}
    />
  );
}
