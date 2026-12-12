"use client";

import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { PixelIcon, type IconName } from "@/components/PixelIcon";
import { StoryStateTag } from "@/components/StoryStatus";
import { ErrorNote, RetroLoader } from "@/components/ui";
import { fmtNum } from "@/lib/format";
import { useStory } from "@/lib/hooks";

export function useStoryId(): number {
  const { id } = useParams<{ id: string }>();
  return Number(id);
}

const TABS: { href: string; label: string; icon: IconName }[] = [
  { href: "", label: "Report", icon: "journal" },
  { href: "/analysis", label: "Analysis", icon: "crystal" },
  { href: "/chapters", label: "Chapters", icon: "pages" },
  { href: "/graph", label: "Graph", icon: "graph" },
  { href: "/coach", label: "Coach", icon: "star" },
  { href: "/stats", label: "Progress", icon: "bars" },
];

export function StoryShell({ children }: { children: ReactNode }) {
  const id = useStoryId();
  const path = usePathname();
  const { data: story, error, mutate } = useStory(id);
  const base = `/stories/${id}`;

  if (error) {
    return (
      <div className="space-y-4">
        <ErrorNote error={error} onRetry={() => mutate()} />
        <Link href="/" className="text-sm text-lavender underline underline-offset-4">Back to the archive</Link>
      </div>
    );
  }
  if (!story) return <RetroLoader label="Opening the case file" />;

  return (
    <div>
      <header className="mb-6">
        <p className="pixel mb-3 flex items-center gap-2 text-[9px] uppercase text-cyan">
          <Link href="/" className="hover:text-ink">Archive</Link>
          <PixelIcon name="chevron" size={8} />
          <span>Case #{story.id}</span>
        </p>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">{story.title}</h1>
          <StoryStateTag story={story} />
          <span className="terminal text-xl text-fog">
            {story.chapter_count} chapter{story.chapter_count === 1 ? "" : "s"} · {fmtNum(story.word_count)} words
          </span>
        </div>
      </header>

      <nav aria-label="Case sections" className="mb-8 flex gap-1 overflow-x-auto border-b-2 border-line">
        {TABS.map((t) => {
          const href = base + t.href;
          const active = t.href === "" ? path === base : path.startsWith(href);
          return (
            <Link
              key={t.label}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`pixel -mb-[2px] flex shrink-0 items-center gap-2 border-b-2 px-4 py-3 text-[9px] uppercase transition-colors ${
                active ? "border-gold bg-slate/60 text-ink" : "border-transparent text-mist hover:bg-slate/30 hover:text-ink"
              }`}
            >
              <PixelIcon name={t.icon} size={12} className={active ? "text-gold" : ""} />
              {t.label}
              {t.href === "/analysis" && story.active_jobs.length > 0 && (
                <span className="h-1.5 w-1.5 animate-pulse bg-cyan" aria-label="running" />
              )}
            </Link>
          );
        })}
      </nav>

      {children}
    </div>
  );
}
