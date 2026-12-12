import type { Job, StorySummary } from "@/lib/api";
import { Tag } from "./ui";

export const STAGE_LABELS: Record<string, string> = {
  entities: "Finding entities",
  relationships: "Mapping relationships",
  facts: "Storing facts",
  contradictions: "Checking contradictions",
};

export const isActive = (job: Job | null | undefined) => !!job && (job.status === "queued" || job.status === "running");

export function openCount(s: StorySummary) {
  return (s.contradiction_counts.detected ?? 0) + (s.contradiction_counts.confirmed ?? 0);
}

/** One word for where a story stands, from its latest job and open contradictions. */
export function storyState(s: StorySummary): { text: string; tone: "cyan" | "gold" | "ember" | "moss" | "mist" } {
  const job = s.latest_job;
  if (job?.status === "queued") return { text: "Queued", tone: "cyan" };
  if (job?.status === "running") return { text: job.stage ? STAGE_LABELS[job.stage] ?? "Working" : "Working", tone: "cyan" };
  if (job?.status === "failed") return { text: "Failed", tone: "ember" };
  if (s.chapter_count === 0) return { text: "Empty", tone: "mist" };
  const open = openCount(s);
  if (open > 0) return { text: `${open} open`, tone: "gold" };
  return { text: "No findings", tone: "moss" };
}

export function StatusDot({ story }: { story: StorySummary }) {
  const { tone, text } = storyState(story);
  const color = { cyan: "bg-cyan", gold: "bg-gold", ember: "bg-ember", moss: "bg-moss", mist: "bg-fog" }[tone];
  return (
    <span title={text} className={`inline-block h-2 w-2 shrink-0 ${color} ${isActive(story.latest_job) ? "animate-pulse" : ""}`}>
      <span className="sr-only">{text}</span>
    </span>
  );
}

export function StoryStateTag({ story }: { story: StorySummary }) {
  const { tone, text } = storyState(story);
  return <Tag tone={tone}>{text}</Tag>;
}
