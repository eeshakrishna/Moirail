"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { useSWRConfig } from "swr";
import { PixelIcon } from "@/components/PixelIcon";
import { STAGE_LABELS, isActive } from "@/components/StoryStatus";
import { Button, ButtonLink, ErrorNote, RetroLoader, Window } from "@/components/ui";
import { Wizard } from "@/components/wizard/Wizard";
import type { Pose } from "@/components/wizard/frames";
import { api, type Job } from "@/lib/api";
import { fmtNum } from "@/lib/format";
import { useStoryJobs } from "@/lib/hooks";
import { useStoryId } from "../StoryShell";

/* ── what the terminal says about each stage, from the job's real counts ── */

const plural = (n: number, word: string) => `${fmtNum(n)} ${word}${n === 1 ? "" : "s"}`;

function stageDetail(stage: string, job: Job): string | null {
  const p = job.progress;
  switch (stage) {
    case "entities":
      return p.entities !== undefined ? `${p.entities === 1 ? "1 entity" : `${fmtNum(p.entities)} entities`} in ${plural(p.sentences ?? 0, "sentence")}` : null;
    case "relationships":
      return p.relationships !== undefined
        ? `${plural(p.relationships, "relationship")}, ${plural(p.statements ?? 0, "statement")}`
        : null;
    case "facts":
      return p.facts !== undefined ? `${plural(p.facts, "fact")} stored` : null;
    case "contradictions":
      if (p.remaining === undefined) return null;
      return `${fmtNum(p.pairs_checked ?? 0)} of ${fmtNum((p.pairs_checked ?? 0) + p.remaining)} passage pairs checked · ${
        p.contradictions_found ?? 0
      } found`;
  }
  return null;
}

type StageState = "done" | "active" | "waiting" | "failed";

function stageStates(job: Job): StageState[] {
  const at = job.stage ? job.stages.indexOf(job.stage) : -1;
  return job.stages.map((_, i) => {
    if (job.status === "succeeded") return "done";
    if (job.status === "failed") return i < at ? "done" : i === at ? "failed" : "waiting";
    if (job.status === "queued") return "waiting";
    return i < at ? "done" : i === at ? "active" : "waiting";
  });
}

const MARK: Record<StageState, { text: string; cls: string }> = {
  done: { text: "[ OK ]", cls: "text-moss" },
  active: { text: "[ >> ]", cls: "text-cyan" },
  waiting: { text: "[    ]", cls: "text-fog" },
  failed: { text: "[FAIL]", cls: "text-ember" },
};

function jobName(job: Job) {
  return job.kind === "scan"
    ? job.chapter_number ? `Investigation of chapter ${job.chapter_number}` : "Full investigation"
    : `Chapter ${job.chapter_number ?? "?"}`;
}

function Terminal({ job }: { job: Job }) {
  const states = stageStates(job);
  const p = job.progress;
  const total = (p.pairs_checked ?? 0) + (p.remaining ?? 0);
  const ratio = total ? (p.pairs_checked ?? 0) / total : 0;
  const checking = job.stage === "contradictions" && job.status === "running";

  return (
    <div className="terminal space-y-1.5 bg-void/80 p-5 text-xl leading-snug" aria-live="polite">
      <p className="text-fog">&gt; job #{job.id} · {jobName(job).toLowerCase()}</p>
      {job.status === "queued" && (
        <p className="text-cyan">&gt; waiting for the previous job on this story<span className="cursor-blink">_</span></p>
      )}
      {job.stages.map((stage, i) => {
        const s = states[i];
        const detail = s === "waiting" ? null : stageDetail(stage, job);
        return (
          <motion.div
            key={stage}
            initial={false}
            animate={{ opacity: s === "waiting" ? 0.55 : 1 }}
            className="flex flex-wrap gap-x-3"
          >
            <span className={MARK[s].cls}>{MARK[s].text}</span>
            <span className={s === "waiting" ? "text-fog" : "text-ink"}>
              {STAGE_LABELS[stage] ?? stage}
              {s === "active" && <span className="cursor-blink">_</span>}
            </span>
            {detail && <span className="basis-full pl-[4.6em] text-mist sm:basis-auto sm:pl-0">· {detail}</span>}
          </motion.div>
        );
      })}

      {checking && total > 0 && (
        <div className="pt-3">
          <div className="px-frame h-4 bg-dusk p-[2px]" role="progressbar" aria-label="Passage pairs checked"
               aria-valuenow={Math.round(ratio * 100)} aria-valuemin={0} aria-valuemax={100}>
            <motion.div className="h-full bg-[repeating-linear-gradient(90deg,var(--color-cyan)_0_10px,transparent_10px_12px)]"
                        animate={{ width: `${Math.max(2, ratio * 100)}%` }} transition={{ type: "spring", stiffness: 80, damping: 20 }} />
          </div>
        </div>
      )}

      {job.status === "succeeded" && !job.error && <p className="pt-2 text-moss">&gt; done.</p>}
      {job.error && (
        <p className={`pt-2 ${job.status === "failed" ? "text-ember" : "text-gold"}`}>&gt; {job.error}</p>
      )}
    </div>
  );
}

/* ── drifting motes around the wizard while it works ────────────────────── */

const MOTES = Array.from({ length: 10 }, (_, i) => ({
  x: 8 + ((i * 37) % 84),
  delay: (i * 0.53) % 3,
  dur: 3 + ((i * 7) % 4) * 0.5,
  color: i % 3 === 0 ? "#f5c96a" : i % 3 === 1 ? "#67e8f9" : "#a78bfa",
}));

function Motes({ active }: { active: boolean }) {
  const reduce = useReducedMotion();
  if (reduce || !active) return null;
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
      {MOTES.map((m, i) => (
        <motion.span
          key={i}
          className="absolute bottom-6 h-[3px] w-[3px]"
          style={{ left: `${m.x}%`, background: m.color }}
          initial={{ y: 0, opacity: 0 }}
          animate={{ y: -180, opacity: [0, 0.9, 0] }}
          transition={{ duration: m.dur, delay: m.delay, repeat: Infinity, ease: "easeOut" }}
        />
      ))}
    </div>
  );
}

/* ── the screen ─────────────────────────────────────────────────────────── */

export function AnalysisView() {
  const storyId = useStoryId();
  const { data: jobs, error, mutate } = useStoryJobs(storyId);
  const { mutate: globalMutate } = useSWRConfig();
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<unknown>(null);

  // when the last active job finishes, refresh the story, its report and the archive
  const wasActive = useRef(false);
  const anyActive = !!jobs?.some(isActive);
  useEffect(() => {
    if (wasActive.current && !anyActive) {
      globalMutate((key) => typeof key === "string" && (key === "/stories" || key.startsWith(`/stories/${storyId}`)));
    }
    wasActive.current = anyActive;
  }, [anyActive, storyId, globalMutate]);

  if (error) return <ErrorNote error={error} onRetry={() => mutate()} />;
  if (!jobs) return <RetroLoader label="Reading the job log" />;

  if (jobs.length === 0) {
    return (
      <Window title="Nothing in progress" icon="crystal">
        <p className="mb-5 text-mist">This case has no processing history yet. Add a chapter to begin.</p>
        <ButtonLink href={`/stories/${storyId}/chapters`} variant="primary" icon="plus">Add a chapter</ButtonLink>
      </Window>
    );
  }

  const ordered = [...jobs].reverse();
  const focus = jobs.find((j) => j.status === "running") ?? ordered.find((j) => j.status === "queued") ?? jobs[0];
  const pose: Pose = !anyActive
    ? "welcome"
    : focus.status === "queued" ? "idle"
    : focus.stage === "contradictions" ? "casting" : "reading";

  // summary of the jobs that just ran (everything since the last idle period)
  const found = jobs.reduce((n, j) => n + (j.progress.contradictions_found ?? 0), 0);
  const unfinished = !anyActive && jobs[0].status === "succeeded" && (jobs[0].progress.remaining ?? 0) > 0;

  async function investigate() {
    setStarting(true);
    setStartError(null);
    try {
      await api.investigate(storyId);
      await mutate();
    } catch (e) {
      setStartError(e);
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <section className="panel px-frame-lg relative flex min-h-80 flex-col items-center justify-end overflow-hidden px-6 pb-8 pt-10">
        <Motes active={anyActive} />
        <div className="absolute bottom-8 h-3 w-40 rounded-[50%] bg-lavender/20 blur-md" aria-hidden />
        <Wizard pose={pose} size={176} label={anyActive ? "The wizard is working" : "The wizard is done"} />
        <AnimatePresence mode="wait">
          <motion.p
            key={anyActive ? `${focus.id}-${focus.stage}-${focus.status}` : "done"}
            initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }}
            className="pixel mt-6 text-center text-[10px] uppercase leading-relaxed text-gold"
          >
            {anyActive
              ? focus.status === "queued" ? "Waiting my turn…" : `${STAGE_LABELS[focus.stage ?? ""] ?? "Preparing"}…`
              : jobs[0].status === "failed" ? "Something went amiss" : "The reading is complete"}
          </motion.p>
        </AnimatePresence>
      </section>

      <div className="space-y-6">
        <Window title="Archive terminal" icon="crystal" accent="cyan" bodyClassName="">
          <Terminal job={focus} />
        </Window>

        {ordered.length > 1 && (
          <Window title="Job log" icon="pages" bodyClassName="p-3">
            <ol className="space-y-1">
              {ordered.map((j) => (
                <li key={j.id} className={`flex items-center gap-3 px-3 py-2 text-sm ${j.id === focus.id ? "bg-slate/70" : ""}`}>
                  <span className={`h-2 w-2 ${
                    j.status === "succeeded" ? (j.error ? "bg-gold" : "bg-moss")
                    : j.status === "failed" ? "bg-ember" : "animate-pulse bg-cyan"}`} />
                  <span className="flex-1 text-ink">{jobName(j)}</span>
                  <span className="terminal text-lg text-fog">
                    {j.status === "running" ? STAGE_LABELS[j.stage ?? ""] ?? "running" : j.status}
                  </span>
                </li>
              ))}
            </ol>
          </Window>
        )}

        {!anyActive && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                      className="panel px-frame flex flex-wrap items-center gap-4 p-5">
            <PixelIcon name={found ? "warn" : "check"} size={20} className={found ? "text-gold" : "text-moss"} />
            <p className="flex-1 text-ink">
              {found
                ? `${found} contradiction${found === 1 ? "" : "s"} found across these jobs.`
                : "No contradictions found across these jobs."}
              {unfinished && <span className="block text-sm text-mist">Some passage pairs are still unchecked.</span>}
            </p>
            {(unfinished || jobs[0].status === "failed") && (
              <Button icon="refresh" onClick={investigate} disabled={starting}>
                {starting ? "Starting…" : "Continue checking"}
              </Button>
            )}
            <ButtonLink href={`/stories/${storyId}`} variant="primary" icon="journal">Open the report</ButtonLink>
          </motion.div>
        )}
        {startError !== null && <ErrorNote error={startError} />}
      </div>
    </div>
  );
}
