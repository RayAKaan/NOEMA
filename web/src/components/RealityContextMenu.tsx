import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  ArrowRight,
  Columns2,
  Compass,
  Copy,
  GitBranch,
  GitFork,
  Link2,
  PenLine,
  ScanSearch,
} from "lucide-react";
import { hashFor } from "../state/deepLink";
import { siblingsOf } from "../state/realityGraph";
import { useStore } from "../state/store";

export interface MenuAnchor {
  id: string;
  x: number;
  y: number;
}

function copyText(text: string): boolean {
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const copied = document.execCommand("copy");
    area.remove();
    return copied;
  } catch {
    return false;
  }
}

export default function RealityContextMenu({
  anchor,
  onClose,
}: {
  anchor: MenuAnchor | null;
  onClose: () => void;
}) {
  const { state, actions, graph } = useStore();
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const node = anchor ? graph.find((entry) => entry.id === anchor.id) ?? null : null;
  const sibs = useMemo(() => (node ? siblingsOf(graph, node.id) : []), [graph, node]);

  useEffect(() => {
    if (!anchor) return undefined;
    setCopied(null);
    const first = menuRef.current?.querySelector<HTMLButtonElement>(
      '[role="menuitem"]:not(:disabled)',
    );
    first?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [anchor, onClose]);

  if (!anchor || !node) return null;

  const run = (action: () => void) => {
    action();
    onClose();
  };

  const copy = (text: string, label: string) => {
    if (!copyText(text)) {
      setCopied("copy unavailable");
      return;
    }
    setCopied(label);
    window.setTimeout(onClose, 450);
  };

  const left = Math.min(anchor.x, window.innerWidth - 252);
  const top = Math.min(anchor.y, window.innerHeight - 360);

  const onMenuKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const items = [...(menuRef.current?.querySelectorAll<HTMLButtonElement>(
      '[role="menuitem"]:not(:disabled)',
    ) ?? [])];
    if (!items.length) return;
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    let next = index;
    if (event.key === "ArrowDown") next = (index + 1) % items.length;
    else if (event.key === "ArrowUp") next = (index - 1 + items.length) % items.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = items.length - 1;
    else return;
    event.preventDefault();
    items[next]?.focus();
  };

  return createPortal(
    <div className="context-layer" onMouseDown={onClose} onContextMenu={(event) => event.preventDefault()}>
      <div
        ref={menuRef}
        className="reality-menu"
        role="menu"
        aria-label={`Actions for ${node.label}`}
        style={{ left, top }}
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={onMenuKeyDown}
      >
        <header className="reality-menu-head">
          <span className="reality-menu-title">{node.label}</span>
          <span className="mono">{node.id.slice(-8)}</span>
        </header>

        <MenuItem icon={<PenLine />} label="Continue from here" shortcut="enter"
                  onSelect={() => run(() => { actions.setParent(node.id, "continuation"); actions.setMode("chat"); })} />
        <MenuItem icon={<GitFork />} label="Branch from here" shortcut="shift+enter"
                  onSelect={() => run(() => { actions.setParent(node.id, "fork"); actions.setMode("chat"); })} />
        <MenuItem icon={<Compass />} label="Open alternatives in Map"
                  onSelect={() => run(() => { actions.select(node.id); actions.setParent(node.id); actions.setMode("explore"); })} />
        <MenuItem icon={<ScanSearch />} label="Inspect this generation"
                  onSelect={() => run(() => { actions.select(node.id); actions.setMode("graph"); })} />
        <MenuItem
          icon={<Columns2 />}
          label={sibs.length ? `Compare with ${sibs[0].label}` : "Compare (choose a second generation)"}
          onSelect={() =>
            run(() => {
              actions.setCompare("a", node.id);
              if (sibs.length) actions.setCompare("b", sibs[0].id);
              actions.setMode("compare");
            })
          }
        />
        <MenuItem icon={<GitBranch />} label="Open in Write"
                  onSelect={() => run(() => { actions.setParent(node.id, "continuation"); actions.setMode("chat"); })} />

        <div className="reality-menu-sep" role="separator" />
        <MenuItem icon={<Copy />} label={copied === "id" ? "Reality id copied" : "Copy Reality id"}
                  onSelect={() => copy(node.id, "id")} />
        <MenuItem
          icon={<Link2 />}
          label={copied === "link" ? "Manuscript link copied" : "Copy manuscript link"}
          onSelect={() => copy(`${window.location.origin}${window.location.pathname}${hashFor(state.conversationId)}`, "link")}
        />
        {copied && copied !== "id" && copied !== "link" ? (
          <p className="reality-menu-warn mono">{copied}</p>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}

function MenuItem({
  icon,
  label,
  shortcut,
  onSelect,
}: {
  icon: React.ReactNode;
  label: string;
  shortcut?: string;
  onSelect: () => void;
}) {
  return (
    <button type="button" role="menuitem" className="reality-menu-item" onClick={onSelect}>
      <span className="reality-menu-icon" aria-hidden="true">{icon}</span>
      <span>{label}</span>
      {shortcut ? <kbd className="mono">{shortcut}</kbd> : <ArrowRight className="reality-menu-arrow" />}
    </button>
  );
}
