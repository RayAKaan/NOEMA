import {
  ArrowRight,
  ChevronRight,
  Columns2,
  GitFork,
  MessageSquareText,
  Network,
  Plus,
  Waypoints,
} from "lucide-react";
import type { LucideProps } from "lucide-react";

type IconProps = LucideProps;

const consistent = { strokeWidth: 1.5, absoluteStrokeWidth: true } as const;

export function IconChat(props: IconProps) {
  return <MessageSquareText {...consistent} {...props} />;
}

export function IconExplore(props: IconProps) {
  return <Network {...consistent} {...props} />;
}

export function IconGraph(props: IconProps) {
  return <Waypoints {...consistent} {...props} />;
}

export function IconCompare(props: IconProps) {
  return <Columns2 {...consistent} {...props} />;
}

export function IconArrow(props: IconProps) {
  return <ArrowRight {...consistent} {...props} />;
}

export function IconFork(props: IconProps) {
  return <GitFork {...consistent} {...props} />;
}

export function IconPlus(props: IconProps) {
  return <Plus {...consistent} {...props} />;
}

export function IconChevron(props: IconProps) {
  return <ChevronRight {...consistent} {...props} />;
}
