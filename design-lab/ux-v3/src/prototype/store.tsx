import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type RuntimeState = "real" | "simulated" | "edited" | "refused";
export type RealityKind = "root" | "continuation" | "branch" | "edit";
export type ViewName = "write" | "map" | "inspect" | "compare";

export type Reality = {
  id: string;
  shortId: string;
  title: string;
  parentId: string | null;
  kind: RealityKind;
  text: string;
  tokens: number;
  state: RuntimeState;
  createdAt: string;
  note: string;
};

export type Segment = {
  id: string;
  realityId: string;
  kind: "user" | "generated" | "edited";
  text: string;
};

export type Controls = {
  temperature: number;
  maxTokens: number;
  seed: number;
  layer: "L0" | "L1" | "L2" | "L3";
  stream: "resid_pre" | "resid_post";
};

type State = {
  title: string;
  segments: Segment[];
  realities: Reality[];
  selectedRealityId: string;
  compareLeft: string;
  compareRight: string;
  view: ViewName;
  draft: string;
  generating: boolean;
  controls: Controls;
  sequence: number;
  notice: string | null;
};

type Actions = {
  setView: (view: ViewName) => void;
  setDraft: (value: string) => void;
  selectReality: (id: string) => void;
  setCompare: (left: string, right: string) => void;
  setControls: (patch: Partial<Controls>) => void;
  generate: (mode?: "append" | "branch") => void;
  continueFrom: (id: string) => void;
  compare: (left: string, right: string) => void;
  reset: () => void;
  clearNotice: () => void;
};

const now = () => new Date().toISOString();

const initialRealities: Reality[] = [
  {
    id: "r-root",
    shortId: "R-4A21",
    title: "Opening note",
    parentId: null,
    kind: "root",
    text: "A continuation is not a reply. It is the next thought in the same body of work.",
    tokens: 38,
    state: "real",
    createdAt: "2026-12-07T09:12:00.000Z",
    note: "Root reality. Written by you. No parent.",
  },
  {
    id: "r-cont-a",
    shortId: "R-7C90",
    title: "Continuation A",
    parentId: "r-root",
    kind: "continuation",
    text: "The model continues from the last token, not from the conversation. That distinction changes what the interface should show.",
    tokens: 64,
    state: "simulated",
    createdAt: "2026-12-07T09:13:12.000Z",
    note: "Simulated continuation from the opening note. 24 new tokens.",
  },
  {
    id: "r-cont-b",
    shortId: "R-9F14",
    title: "Continuation B",
    parentId: "r-root",
    kind: "branch",
    text: "If generation is continuation, the interface should make the parent visible before it makes the controls visible.",
    tokens: 55,
    state: "simulated",
    createdAt: "2026-12-07T09:14:02.000Z",
    note: "Alternative branch from the opening note. Same parent, different direction.",
  },
  {
    id: "r-edit",
    shortId: "R-B332",
    title: "Edited passage",
    parentId: "r-cont-a",
    kind: "edit",
    text: "A continuation is the next thought in the same body of work, which is why the parent matters more than the prompt.",
    tokens: 41,
    state: "edited",
    createdAt: "2026-12-07T09:15:20.000Z",
    note: "Edited by you. No longer exact model tokens. Provenance is preserved.",
  },
];

const initialSegments: Segment[] = [
  { id: "s-1", realityId: "r-root", kind: "user", text: initialRealities[0].text },
  { id: "s-2", realityId: "r-cont-a", kind: "generated", text: initialRealities[1].text },
  { id: "s-3", realityId: "r-edit", kind: "edited", text: initialRealities[3].text },
];

const initialState: State = {
  title: "Continuation, not conversation",
  segments: initialSegments,
  realities: initialRealities,
  selectedRealityId: "r-cont-a",
  compareLeft: "r-cont-a",
  compareRight: "r-cont-b",
  view: "write",
  draft: "",
  generating: false,
  controls: { temperature: 0.4, maxTokens: 24, seed: 42, layer: "L1", stream: "resid_pre" },
  sequence: 5,
  notice: null,
};

const StoreContext = createContext<(State & Actions) | null>(null);

const continuationText = (prompt: string) => {
  const seed = prompt.trim();
  if (!seed) {
    return "The next thought follows from the same parent, so the interface keeps the source visible while the sentence extends.";
  }
  const clipped = seed.length > 92 ? `${seed.slice(0, 89).trim()}…` : seed;
  return `${clipped} The continuation stays attached to its parent, and the margin records exactly where it came from.`;
};

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>(initialState);
  const timer = useRef<number | null>(null);

  const setView = useCallback((view: ViewName) => {
    setState((s) => ({ ...s, view, notice: null }));
  }, []);

  const setDraft = useCallback((draft: string) => {
    setState((s) => ({ ...s, draft }));
  }, []);

  const selectReality = useCallback((selectedRealityId: string) => {
    setState((s) => ({ ...s, selectedRealityId }));
  }, []);

  const setCompare = useCallback((compareLeft: string, compareRight: string) => {
    setState((s) => ({ ...s, compareLeft, compareRight }));
  }, []);

  const setControls = useCallback((patch: Partial<Controls>) => {
    setState((s) => ({ ...s, controls: { ...s.controls, ...patch } }));
  }, []);

  const generate = useCallback((mode: "append" | "branch" = "append") => {
    setState((s) => {
      if (s.generating) return s;
      const parent =
        s.realities.find((r) => r.id === s.selectedRealityId) ??
        s.realities[s.realities.length - 1];
      const next = s.sequence + 1;
      const id = `r-${next}`;
      const shortId = `R-${String(next * 137).slice(0, 4).toUpperCase()}`;
      const text = continuationText(s.draft);
      const tokens = Math.max(18, Math.min(120, Math.round(text.length / 4)));
      const reality: Reality = {
        id,
        shortId,
        title: mode === "branch" ? `Branch ${next}` : `Continuation ${next}`,
        parentId: parent.id,
        kind: mode === "branch" ? "branch" : "continuation",
        text,
        tokens,
        state: "simulated",
        createdAt: now(),
        note:
          mode === "branch"
            ? `Simulated branch from ${parent.title}. Same parent, new direction.`
            : `Simulated continuation from ${parent.title}. ${tokens} new tokens.`,
      };
      return {
        ...s,
        realities: [...s.realities, reality],
        segments: [...s.segments, { id: `s-${next}`, realityId: id, kind: "generated", text }],
        selectedRealityId: id,
        generating: true,
        notice: null,
        sequence: next,
      };
    });

    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      setState((s) => ({ ...s, generating: false }));
    }, 620);
  }, []);

  const continueFrom = useCallback(
    (id: string) => {
      setState((s) => ({ ...s, selectedRealityId: id, view: "write", notice: `Continuing from ${shortTitle(s, id)}.` }));
    },
    [],
  );

  const compare = useCallback((left: string, right: string) => {
    setState((s) => ({ ...s, compareLeft: left, compareRight: right, view: "compare", notice: null }));
  }, []);

  const reset = useCallback(() => {
    if (timer.current) window.clearTimeout(timer.current);
    setState(initialState);
  }, []);

  const clearNotice = useCallback(() => {
    setState((s) => ({ ...s, notice: null }));
  }, []);

  const value = useMemo(
    () => ({
      ...state,
      setView,
      setDraft,
      selectReality,
      setCompare,
      setControls,
      generate,
      continueFrom,
      compare,
      reset,
      clearNotice,
    }),
    [
      state,
      setView,
      setDraft,
      selectReality,
      setCompare,
      setControls,
      generate,
      continueFrom,
      compare,
      reset,
      clearNotice,
    ],
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

function shortTitle(state: State, id: string) {
  return state.realities.find((r) => r.id === id)?.title ?? "the selected reality";
}

export function useStore() {
  const value = useContext(StoreContext);
  if (!value) throw new Error("useStore must be used inside StoreProvider");
  return value;
}

export function parentOf(realities: Reality[], reality: Reality) {
  return realities.find((r) => r.id === reality.parentId) ?? null;
}

export function childrenOf(realities: Reality[], id: string) {
  return realities.filter((r) => r.parentId === id);
}

export function lineage(realities: Reality[], id: string) {
  const byId = new Map(realities.map((r) => [r.id, r]));
  const path: Reality[] = [];
  let current = byId.get(id);
  while (current) {
    path.unshift(current);
    current = current.parentId ? byId.get(current.parentId) : undefined;
  }
  return path;
}
