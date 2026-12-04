/**
 * Phase 1.9 — generation progress, cancellation and terminal states.
 *
 * The honest core of this hook is a single field: `realTokens`. The engine is synchronous, so
 * the stream carries lifecycle events, not tokens. `realTokens` is set from the stream itself
 * (the route's `: streaming_real_tokens=false` comment) and defaults to `"unknown"` until the
 * server says something — the UI must not assume either way.
 *
 * Three rules the state machine encodes:
 *
 * 1. **Cancel is requested, then confirmed.** Pressing Stop moves to `cancelling`; only the
 *    `run.cancelled` frame moves to `cancelled`. A UI that jumped straight to "stopped" would
 *    be claiming the model stopped when it had not.
 * 2. **A cancelled run can still have produced a Reality.** `run.cancelled` carries
 *    `published` and `reality_id`; when present the hook returns it, because discarding a
 *    finished generation would throw away work the machine already did.
 * 3. **Failure is a state with a code**, not a silent reset. `run.failed` carries `code` and
 *    `detail`, and both are surfaced verbatim.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, streamBranch, type RunEvent, type StreamHandle } from "../lib/api";
import type { BranchPayload } from "../types/api";

export type StreamStatus =
  | "idle"
  | "starting"
  | "running"
  | "cancelling"
  | "completed"
  | "cancelled"
  | "failed";

export interface StreamState {
  status: StreamStatus;
  events: RunEvent[];
  runId: string | null;
  elapsedMs: number;
  /** Set only when the server says so. `unknown` is a real value, not a placeholder. */
  realTokens: boolean | "unknown";
  error: { code: string; detail: string } | null;
  /** Present when a run completed or was cancelled after producing a Reality. */
  realityId: string | null;
  published: boolean;
}

const INITIAL: StreamState = {
  status: "idle",
  events: [],
  runId: null,
  elapsedMs: 0,
  realTokens: "unknown",
  error: null,
  realityId: null,
  published: false,
};

export interface BranchStream extends StreamState {
  start: (payload: BranchPayload) => void;
  cancel: () => void;
  reset: () => void;
  busy: boolean;
}

export function useBranchStream(onFinished?: (realityId: string | null) => void): BranchStream {
  const [state, setState] = useState<StreamState>(INITIAL);
  const handleRef = useRef<StreamHandle | null>(null);
  const startedAt = useRef<number>(0);
  const tick = useRef<number | null>(null);
  const finished = useRef(onFinished);
  finished.current = onFinished;

  const clearTimer = () => {
    if (tick.current !== null) {
      window.clearInterval(tick.current);
      tick.current = null;
    }
  };

  useEffect(() => clearTimer, []);

  const start = useCallback((payload: BranchPayload) => {
    clearTimer();
    startedAt.current = Date.now();
    setState({ ...INITIAL, status: "starting" });

    tick.current = window.setInterval(() => {
      setState((prev) =>
        prev.status === "running" || prev.status === "starting" || prev.status === "cancelling"
          ? { ...prev, elapsedMs: Date.now() - startedAt.current }
          : prev,
      );
    }, 100);

    handleRef.current = streamBranch(payload, {
      onComment: (comment) => {
        if (comment.includes("streaming_real_tokens=false")) {
          setState((prev) => ({ ...prev, realTokens: false }));
        } else if (comment.includes("streaming_real_tokens=true")) {
          setState((prev) => ({ ...prev, realTokens: true }));
        }
      },
      onEvent: (event) => {
        setState((prev) => {
          const next: StreamState = {
            ...prev,
            events: [...prev.events, event],
            runId: event.run_id ?? prev.runId,
            elapsedMs: Date.now() - startedAt.current,
          };
          switch (event.type) {
            case "run.started":
              next.status = "running";
              break;
            case "run.progress":
              next.status = "running";
              break;
            case "run.cancel_requested":
              next.status = "cancelling";
              break;
            case "run.cancelled":
              next.status = "cancelled";
              next.realityId = (event.reality_id as string | null) ?? null;
              next.published = Boolean(event.published);
              break;
            case "run.completed":
              next.status = "completed";
              next.realityId = (event.reality_id as string | null) ?? null;
              next.published = next.realityId !== null;
              break;
            case "run.failed":
              next.status = "failed";
              next.error = {
                code: String(event.code ?? "UNEXPECTED"),
                detail: String(event.detail ?? ""),
              };
              break;
            case "run.rejected":
              next.status = "failed";
              next.error = { code: "DUPLICATE_REQUEST", detail: "this request is already running" };
              break;
            default:
              break;
          }
          return next;
        });
      },
      onError: (error: ApiError) => {
        setState((prev) => ({
          ...prev,
          status: "failed",
          error: { code: String(error.status ?? "NETWORK"), detail: error.message },
        }));
      },
      onDone: () => {
        clearTimer();
        setState((prev) => {
          if (prev.status === "starting" || prev.status === "running") {
            // The stream ended without a terminal frame: that is a failure to report, not a
            // success to assume.
            return {
              ...prev,
              status: "failed",
              error: { code: "STREAM_CLOSED", detail: "the stream ended without a terminal event" },
            };
          }
          return prev;
        });
        finished.current?.(null);
      },
    });
  }, []);

  const cancel = useCallback(() => {
    setState((prev) =>
      prev.status === "running" || prev.status === "starting"
        ? { ...prev, status: "cancelling" }
        : prev,
    );
    void handleRef.current?.cancel().catch((error: unknown) => {
      setState((prev) => ({
        ...prev,
        status: "failed",
        error: { code: "CANCEL_FAILED", detail: String(error) },
      }));
    });
  }, []);

  const reset = useCallback(() => {
    clearTimer();
    handleRef.current?.close();
    handleRef.current = null;
    setState(INITIAL);
  }, []);

  const busy = state.status === "starting" || state.status === "running" ||
    state.status === "cancelling";

  return { ...state, start, cancel, reset, busy };
}
