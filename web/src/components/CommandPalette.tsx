import { Command } from "cmdk";
import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Columns2,
  Compass,
  Download,
  FileText,
  GitBranch,
  GitFork,
  Waypoints,
  HelpCircle,
  LayoutPanelLeft,
  MessageSquareText,
  PanelRight,
  PenLine,
  RotateCcw,
  Search,
  Settings,
  Sparkles,
} from "lucide-react";
import { documentExportUrl, getDocument, listConversations, listDocuments } from "../lib/api";
import type { ConversationSummary } from "../lib/api";
import { GRAPH_STYLES } from "../graph/styles";
import { siblingsOf } from "../state/realityGraph";
import { useStore } from "../state/store";
import { useLayout } from "../state/layout";

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onOpenSettings: () => void;
  onOpenHelp: () => void;
  onOpenConversations: () => void;
}

interface Passage {
  documentId: string;
  documentTitle: string;
  segmentId: string;
  kind: string;
  text: string;
}

const listed = (text: string, limit = 100) =>
  text.length > limit ? `${text.slice(0, limit - 1)}\u2026` : text;

export default function CommandPalette({
  open,
  onOpenChange,
  onOpenSettings,
  onOpenHelp,
  onOpenConversations,
}: CommandPaletteProps) {
  const { state, actions, graph, selectedNode, branch } = useStore();
  const { layout, narrow, reset, toggleDock, toggleDockCollapsed } = useLayout();
  const [sessions, setSessions] = useState<ConversationSummary[] | null>(null);
  const [passages, setPassages] = useState<Passage[] | null>(null);
  const [activeDocumentId, setActiveDocumentId] = useState<string | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return undefined;
    let cancelled = false;
    setSearchError(null);
    void listConversations(false, 60)
      .then((payload) => {
        if (!cancelled) setSessions(payload.conversations);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSessions([]);
          setSearchError((error as Error).message || String(error));
        }
      });
    void listDocuments(state.conversationId)
      .then(async (payload) => {
        const active = payload.documents.find((entry) => !entry.unreadable && entry.document_id);
        if (!cancelled) setActiveDocumentId(active?.document_id ?? null);
        const documents = [...payload.documents]
          .sort((a, b) => (b.updated_at ?? 0) - (a.updated_at ?? 0))
          .slice(0, 4);
        const loaded = await Promise.all(
          documents.map((entry) => getDocument(entry.document_id).catch(() => null)),
        );
        if (cancelled) return;
        const next: Passage[] = [];
        for (const document of loaded) {
          if (!document) continue;
          for (const segment of document.segments) {
            if (!segment.text.trim()) continue;
            next.push({
              documentId: document.document_id,
              documentTitle: document.title,
              segmentId: segment.id,
              kind: segment.kind,
              text: segment.text,
            });
          }
        }
        setPassages(next);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setPassages([]);
          setSearchError((error as Error).message || String(error));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, state.conversationId]);

  const run = (action: () => void) => {
    onOpenChange(false);
    action();
  };

  const dockExpanded = narrow ? layout.dockOpen : !layout.dockCollapsed;
  const togglePanels = narrow ? toggleDock : toggleDockCollapsed;

  const focusComposer = () => {
    actions.setMode("chat");
    window.setTimeout(() => document.getElementById("compose-input")?.focus(), 0);
  };

  const generateFromDraft = async () => {
    const prompt = state.draft;
    const parentId = state.pendingParentId ?? state.selectedId;
    actions.setDraft("");
    const result = await branch({
      prompt,
      parentId,
      relation: parentId ? state.pendingRelation : "root",
      continueFromParent: Boolean(parentId),
    });
    if (result?.reality?.reality_id) {
      actions.requestManuscriptAppend(result.reality.reality_id);
    }
  };

  const exportManuscript = () => {
    if (!activeDocumentId) return;
    const anchor = document.createElement("a");
    anchor.href = documentExportUrl(activeDocumentId);
    anchor.download = "";
    anchor.rel = "noopener";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  };

  const sibs = useMemo(
    () => (selectedNode ? siblingsOf(graph, selectedNode.id) : []),
    [graph, selectedNode],
  );

  const realities = useMemo(
    () => [...graph].sort((a, b) => b.turn_index - a.turn_index || b.id.localeCompare(a.id)),
    [graph],
  );

  return (
    <Command.Dialog
      open={open}
      onOpenChange={onOpenChange}
      label="Command palette"
      overlayClassName="command-overlay"
      contentClassName="command-content"
      loop
    >
      <div className="command-input-wrap">
        <Search width="16" height="16" aria-hidden="true" />
        <Command.Input
          className="command-input"
          placeholder="Search actions, Realities, manuscripts…"
        />
        <kbd className="command-esc mono">esc</kbd>
      </div>
      <Command.List className="command-list scroll">
        <Command.Empty className="command-empty mono-plain">
          Nothing matches. Search is limited to actions, this conversation's Realities, stored
          sessions and the latest manuscript documents.
        </Command.Empty>

        <Command.Group heading="Navigate">
          <Item icon={<MessageSquareText />} label="Go to Manuscript" shortcut="1"
                onSelect={() => run(() => actions.setMode("chat"))} />
          <Item icon={<Compass />} label="Go to Genealogy" shortcut="2"
                onSelect={() => run(() => actions.setMode("explore"))} />
          <Item icon={<Waypoints />} label="Go to Provenance" shortcut="3"
                onSelect={() => run(() => actions.setMode("graph"))} />
          <Item icon={<Columns2 />} label="Go to Compare" shortcut="4"
                onSelect={() => run(() => actions.setMode("compare"))} />
        </Command.Group>

        <Command.Group heading="Act">
          <Item icon={<PenLine />} label="New manuscript"
                onSelect={() => run(actions.newConversation)} />
          <Item icon={<BookOpen />} label="Open all manuscripts"
                onSelect={() => run(onOpenConversations)} />
          <Item
            icon={<Download />}
            label="Export the manuscript"
            disabled={!activeDocumentId}
            onSelect={() => run(exportManuscript)}
          />
          <Item icon={<PenLine />} label="Focus the composer"
                onSelect={() => run(focusComposer)} />
          <Item
            icon={<Sparkles />}
            label="Generate from the current draft"
            disabled={!state.draft.trim() || state.busy || !state.capabilities}
            onSelect={() => run(() => void generateFromDraft())}
          />
          <Item
            icon={<GitBranch />}
            label="Continue from the selected Reality"
            disabled={!selectedNode}
            onSelect={() =>
              run(() => {
                if (selectedNode) actions.setParent(selectedNode.id, "continuation");
                focusComposer();
              })
            }
          />
          <Item
            icon={<GitFork />}
            label="Branch from the selected Reality"
            disabled={!selectedNode}
            onSelect={() =>
              run(() => {
                if (selectedNode) actions.setParent(selectedNode.id, "fork");
                focusComposer();
              })
            }
          />
          <Item
            icon={<PanelRight />}
            label="Inspect the selected generation"
            disabled={!selectedNode}
            onSelect={() => run(() => actions.setMode("graph"))}
          />
          <Item
            icon={<Columns2 />}
            label="Compare the selected generation with its first sibling"
            disabled={!selectedNode || !sibs.length}
            onSelect={() =>
              run(() => {
                if (!selectedNode || !sibs.length) return;
                actions.setCompare("a", selectedNode.id);
                actions.setCompare("b", sibs[0].id);
                actions.setMode("compare");
              })
            }
          />
          <Item
            icon={<LayoutPanelLeft />}
            label={dockExpanded ? "Hide instrument panels" : "Show instrument panels"}
            onSelect={() => run(togglePanels)}
          />
          <Item icon={<RotateCcw />} label="Reset panel widths"
                onSelect={() => run(reset)} />
        </Command.Group>

        <Command.Group heading="Visual language">
          {GRAPH_STYLES.map((style, index) => (
            <Item
              key={style.id}
              icon={<Waypoints />}
              label={`Graph style: ${style.label}`}
              shortcut={`shift+${index + 1}`}
              onSelect={() => run(() => actions.setStyle(style.id))}
            />
          ))}
        </Command.Group>

        {realities.length > 0 ? (
          <Command.Group heading="Realities in this conversation">
            {realities.map((node) => (
              <Item
                key={node.id}
                icon={<GitBranch />}
                label={node.label}
                hint={`${node.id.slice(-8)} \u00b7 ${node.relation} \u00b7 ${node.state} \u00b7 ${node.gen_tokens} tok`}
                value={`reality ${node.id} ${node.label} ${node.relation} ${node.state}`}
                onSelect={() => run(() => actions.select(node.id))}
              />
            ))}
          </Command.Group>
        ) : null}

        {sessions && sessions.length > 0 ? (
          <Command.Group heading="Sessions">
            {sessions.map((session) => (
              <Item
                key={session.conversation_id}
                icon={<FileText />}
                label={session.title}
                hint={`${session.reality_count} Realities \u00b7 ${session.conversation_id}`}
                value={`session ${session.conversation_id} ${session.title}`}
                onSelect={() =>
                  run(() => {
                    window.location.hash = `#/c/${encodeURIComponent(session.conversation_id)}`;
                  })
                }
              />
            ))}
          </Command.Group>
        ) : null}

        {passages && passages.length > 0 ? (
          <Command.Group heading="Manuscript passages">
            {passages.map((passage) => (
              <Item
                key={`${passage.documentId}-${passage.segmentId}`}
                icon={<FileText />}
                label={listed(passage.text, 90)}
                hint={`${passage.documentTitle} \u00b7 ${passage.kind} \u00b7 ${passage.segmentId.slice(0, 12)}`}
                value={`manuscript ${passage.documentTitle} ${passage.kind} ${passage.text}`}
                onSelect={() =>
                  run(() => {
                    actions.setDraft(passage.text);
                    focusComposer();
                  })
                }
              />
            ))}
          </Command.Group>
        ) : null}

        <Command.Group heading="Reference">
          <Item icon={<Settings />} label="Open settings" onSelect={() => run(onOpenSettings)} />
          <Item icon={<HelpCircle />} label="Keyboard shortcuts" shortcut="?"
                onSelect={() => run(onOpenHelp)} />
        </Command.Group>

        {searchError ? (
          <p className="command-warn mono-plain">
            Some search sources are unavailable: {searchError}
          </p>
        ) : null}
      </Command.List>
      <footer className="command-foot mono">
        <span>↑↓ move</span>
        <span>↵ run</span>
        <span>esc close</span>
        <span className="command-count">{realities.length} realities</span>
      </footer>
    </Command.Dialog>
  );
}

function Item({
  icon,
  label,
  hint,
  shortcut,
  value,
  disabled,
  onSelect,
}: {
  icon: React.ReactNode;
  label: string;
  hint?: string;
  shortcut?: string;
  value?: string;
  disabled?: boolean;
  onSelect: () => void;
}) {
  return (
    <Command.Item
      className="command-item"
      value={value ?? `${label} ${hint ?? ""}`}
      disabled={disabled}
      onSelect={onSelect}
    >
      <span className="command-item-icon" aria-hidden="true">{icon}</span>
      <span className="command-item-copy">
        <span className="command-item-label">{label}</span>
        {hint ? <span className="command-item-hint mono">{hint}</span> : null}
      </span>
      {shortcut ? <kbd className="command-kbd mono">{shortcut}</kbd> : <ArrowRight className="command-item-arrow" />}
    </Command.Item>
  );
}
