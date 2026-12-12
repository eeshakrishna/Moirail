"use client";

import { motion } from "motion/react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { PixelIcon } from "@/components/PixelIcon";
import { STAGE_LABELS, StoryStateTag, isActive, openCount } from "@/components/StoryStatus";
import { ButtonLink, ErrorNote, RetroLoader, Window } from "@/components/ui";
import { Wizard } from "@/components/wizard/Wizard";
import type { StorySummary } from "@/lib/api";
import { fmtNum, timeAgo } from "@/lib/format";
import { useStories } from "@/lib/hooks";

function Hero({ count }: { count: number }) {
  // wave hello once, then settle into idle
  const [pose, setPose] = useState<"welcome" | "idle">("welcome");
  useEffect(() => {
    const t = setTimeout(() => setPose("idle"), 2600);
    return () => clearTimeout(t);
  }, []);

  return (
    <section className="panel px-frame-lg relative mb-10 overflow-hidden">
      <div className="grid items-center gap-6 p-6 sm:p-8 md:grid-cols-[1fr_auto]">
        <div className="max-w-xl">
          <p className="pixel mb-4 text-[9px] uppercase text-cyan">The archive is open</p>
          <h1 className="mb-4 text-3xl font-semibold leading-tight tracking-tight sm:text-4xl">
            Every thread of your story, <span className="text-gold">kept straight.</span>
          </h1>
          <p className="mb-7 text-base leading-relaxed text-mist">
            Bring a manuscript to the archive. Moirail reads it, maps who is where and what they know,
            and flags the places where your world contradicts itself.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <ButtonLink href="/new" variant="primary" size="lg" icon="plus">New investigation</ButtonLink>
            {count > 0 && (
              <span className="terminal text-xl text-fog">
                {count} case{count === 1 ? "" : "s"} on file
              </span>
            )}
          </div>
        </div>
        <div className="relative mx-auto hidden md:block" aria-hidden>
          <div className="absolute inset-x-4 bottom-1 h-3 rounded-[50%] bg-lavender/15 blur-md" />
          <Wizard pose={pose} size={168} />
        </div>
      </div>
    </section>
  );
}

function CaseCard({ story, index }: { story: StorySummary; index: number }) {
  const job = story.latest_job;
  const running = isActive(job);
  const open = openCount(story);
  const resolved = story.contradiction_counts.resolved ?? 0;
  const href = running ? `/stories/${story.id}/analysis` : `/stories/${story.id}`;

  return (
    <motion.li
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(index, 8) * 0.04 }}
    >
      <Link
        href={href}
        className="group panel px-frame flex h-full flex-col gap-4 p-5 transition-[background-color,box-shadow] hover:bg-slate/90 hover:[--frame:var(--color-lavender-dim)]"
      >
        <div className="flex items-start justify-between gap-3">
          <h3 className="line-clamp-2 text-lg font-semibold leading-snug text-ink">{story.title}</h3>
          <StoryStateTag story={story} />
        </div>

        <dl className="terminal grid grid-cols-3 gap-2 text-lg leading-none">
          <div>
            <dt className="text-fog">chapters</dt>
            <dd className="mt-1 text-2xl text-ink">{story.chapter_count}</dd>
          </div>
          <div>
            <dt className="text-fog">words</dt>
            <dd className="mt-1 text-2xl text-ink">{fmtNum(story.word_count)}</dd>
          </div>
          <div>
            <dt className="text-fog">open</dt>
            <dd className={`mt-1 text-2xl ${open ? "text-gold" : "text-ink"}`}>{open}</dd>
          </div>
        </dl>

        <div className="mt-auto flex items-center justify-between gap-3 border-t border-line/70 pt-3 text-sm text-fog">
          {running && job ? (
            <span className="terminal flex items-center gap-2 text-lg text-cyan">
              <PixelIcon name="crystal" size={12} className="animate-pulse" />
              {job.status === "queued" ? "Queued" : STAGE_LABELS[job.stage ?? ""] ?? "Working"}
              {job.chapter_number ? ` · ch. ${job.chapter_number}` : ""}
            </span>
          ) : (
            <span>{resolved > 0 ? `${resolved} resolved · ` : ""}updated {timeAgo(story.updated_at ?? story.created_at)}</span>
          )}
          <PixelIcon name="chevron" size={12} className="text-line transition-colors group-hover:text-lavender" />
        </div>
      </Link>
    </motion.li>
  );
}

export function ArchiveView() {
  const { data, error, isLoading, mutate } = useStories();

  return (
    <>
      <Hero count={data?.length ?? 0} />

      <div className="mb-5 flex items-end justify-between">
        <h2 className="pixel text-[11px] uppercase text-lavender">Case files</h2>
        {data && data.length > 0 && <span className="terminal text-lg text-fog">most recent first</span>}
      </div>

      {isLoading && <RetroLoader />}
      {error && <ErrorNote error={error} onRetry={() => mutate()} />}

      {data && data.length === 0 && (
        <Window title="Empty shelves" icon="archive">
          <p className="mb-5 text-mist">
            No manuscripts yet. Start an investigation by uploading a chapter or pasting some text.
          </p>
          <ButtonLink href="/new" variant="primary" icon="plus">Start the first case</ButtonLink>
        </Window>
      )}

      {data && data.length > 0 && (
        <ul className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((s, i) => <CaseCard key={s.id} story={s} index={i} />)}
        </ul>
      )}
    </>
  );
}
