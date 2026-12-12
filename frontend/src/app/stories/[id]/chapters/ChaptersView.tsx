"use client";

import { AnimatePresence, motion } from "motion/react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { useSWRConfig } from "swr";
import { ChapterInput, MAX_BYTES, type PickedFile } from "@/components/ChapterInput";
import { PixelIcon } from "@/components/PixelIcon";
import { Button, ErrorNote, Modal, RetroLoader, Tag, Window } from "@/components/ui";
import { api, type ChapterSummary } from "@/lib/api";
import { fmtNum, timeAgo } from "@/lib/format";
import { useChapter, useStory } from "@/lib/hooks";
import { STORY_LABELS, labelInfo } from "@/lib/labels";
import { useStoryId } from "../StoryShell";

function ChapterPeek({ storyId, number }: { storyId: number; number: number }) {
  const { data, error } = useChapter(storyId, number);
  if (error) return <ErrorNote error={error} />;
  if (!data) return <RetroLoader label="Fetching the pages" />;

  // distinct names, most mentioned first
  const counts = new Map<string, { label: string; n: number }>();
  for (const e of data.entities) {
    if (!STORY_LABELS.has(e.label)) continue;
    const cur = counts.get(e.text) ?? { label: e.label, n: 0 };
    cur.n += 1;
    counts.set(e.text, cur);
  }
  const names = [...counts.entries()].sort((a, b) => b[1].n - a[1].n);

  return (
    <div className="grid gap-5 md:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <div>
        <h4 className="pixel mb-3 text-[8px] uppercase text-fog">Who and where</h4>
        {names.length === 0 ? <p className="text-sm text-mist">No named characters or places found.</p> : (
          <ul className="flex flex-wrap gap-1.5">
            {names.slice(0, 30).map(([text, { label, n }]) => (
              <li key={text} className="flex items-center gap-1.5 bg-void/60 px-2 py-1 text-sm text-ink">
                <span className="h-2 w-2" style={{ background: labelInfo(label).color }} title={labelInfo(label).name} />
                {text}{n > 1 && <span className="terminal text-base text-fog">×{n}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h4 className="pixel mb-3 text-[8px] uppercase text-fog">Text</h4>
        <div className="max-h-72 overflow-y-auto whitespace-pre-wrap bg-void/60 p-4 text-[15px] leading-relaxed text-ink/90">
          {data.raw_text}
        </div>
      </div>
    </div>
  );
}

export function ChaptersView() {
  const storyId = useStoryId();
  const router = useRouter();
  const { mutate: globalMutate } = useSWRConfig();
  const { data: story, error, mutate } = useStory(storyId);
  const [open, setOpen] = useState<number | null>(null);
  const [files, setFiles] = useState<PickedFile[]>([]);
  const [sending, setSending] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [toDelete, setToDelete] = useState<ChapterSummary | null>(null);
  const [replacing, setReplacing] = useState<ChapterSummary | null>(null);
  const replaceInput = useRef<HTMLInputElement>(null);

  if (error) return <ErrorNote error={error} onRetry={() => mutate()} />;
  if (!story) return <RetroLoader />;

  const busy = story.active_jobs.length > 0;
  const refresh = () => globalMutate((k) => typeof k === "string" && (k === "/stories" || k.startsWith(`/stories/${storyId}`)));

  async function addChapters() {
    const valid = files.filter((f) => !f.error);
    setActionError(null);
    try {
      for (const [i, f] of valid.entries()) {
        setSending(`Sending ${i + 1} of ${valid.length}`);
        await api.uploadChapter(storyId, f.file);
      }
      setFiles([]);
      await refresh();
      router.push(`/stories/${storyId}/analysis`);
    } catch (e) {
      setActionError(e);
      await refresh();
    } finally {
      setSending(null);
    }
  }

  async function replace(chapter: ChapterSummary, file: File) {
    setActionError(null);
    if (!/\.(txt|docx)$/i.test(file.name) || file.size > MAX_BYTES) {
      setActionError(new Error("Choose a .txt or .docx file up to 5 MB."));
      return;
    }
    setSending(`Replacing chapter ${chapter.number}`);
    try {
      await api.uploadChapter(storyId, file, { number: chapter.number, title: chapter.title ?? undefined, replace: true });
      await refresh();
      router.push(`/stories/${storyId}/analysis`);
    } catch (e) {
      setActionError(e);
    } finally {
      setSending(null);
      setReplacing(null);
    }
  }

  async function remove(chapter: ChapterSummary) {
    setToDelete(null);
    setActionError(null);
    try {
      await api.deleteChapter(storyId, chapter.number);
      await refresh();
    } catch (e) {
      setActionError(e);
    }
  }

  return (
    <div className="space-y-8">
      {busy && (
        <p className="px-frame flex items-center gap-3 bg-cyan/10 px-4 py-3 text-sm text-ink [--frame:#2a8a99]">
          <PixelIcon name="crystal" size={14} className="animate-pulse text-cyan" />
          A reading is in progress. Chapters can be replaced or removed once it finishes.
        </p>
      )}
      {actionError !== null && <ErrorNote error={actionError} />}

      <Window title={`Chapters · ${story.chapters.length}`} icon="pages" bodyClassName="p-2 sm:p-3">
        {story.chapters.length === 0 && <p className="p-4 text-mist">No chapters yet. Add the first one below.</p>}
        <ol className="space-y-1">
          {story.chapters.map((ch) => {
            const isOpen = open === ch.number;
            return (
              <li key={ch.id} className={isOpen ? "bg-slate/50" : ""}>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-3">
                  <button type="button" onClick={() => setOpen(isOpen ? null : ch.number)} aria-expanded={isOpen}
                          className="flex min-w-0 flex-1 items-center gap-4 text-left">
                    <span className="pixel w-12 shrink-0 text-[10px] text-gold">CH {ch.number}</span>
                    <span className="min-w-0">
                      <span className="block truncate font-medium text-ink">{ch.title || ch.filename || `Chapter ${ch.number}`}</span>
                      <span className="terminal block text-lg text-fog">
                        {fmtNum(ch.word_count)} words · added {timeAgo(ch.created_at)}
                      </span>
                    </span>
                    <PixelIcon name="chevron" size={10} className={`ml-auto shrink-0 text-fog transition-transform ${isOpen ? "rotate-90" : ""}`} />
                  </button>
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" icon="upload" disabled={busy || !!sending}
                            onClick={() => { setReplacing(ch); replaceInput.current?.click(); }}>Replace</Button>
                    <Button size="sm" variant="ghost" icon="trash" disabled={busy || !!sending}
                            onClick={() => setToDelete(ch)} aria-label={`Delete chapter ${ch.number}`}>Delete</Button>
                  </div>
                </div>
                <AnimatePresence initial={false}>
                  {isOpen && (
                    <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }}
                                exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                      <div className="px-3 pb-4 pt-1"><ChapterPeek storyId={storyId} number={ch.number} /></div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </li>
            );
          })}
        </ol>
        <input
          ref={replaceInput} type="file" className="sr-only" tabIndex={-1} accept=".txt,.docx"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f && replacing) replace(replacing, f);
          }}
        />
      </Window>

      <Window title="Add chapters" icon="plus">
        <p className="mb-5 text-sm text-mist">
          New chapters are numbered after chapter {story.chapters.at(-1)?.number ?? 0} and checked against everything before them.
        </p>
        <ChapterInput files={files} onChange={setFiles} disabled={!!sending} />
        <div className="mt-5 flex items-center justify-end gap-4">
          {sending && <span className="terminal text-xl text-cyan" role="status">{sending}<span className="cursor-blink">_</span></span>}
          <Button variant="primary" icon="sparkle" onClick={addChapters}
                  disabled={!!sending || files.length === 0 || files.some((f) => f.error)}>
            Add and investigate
          </Button>
        </div>
      </Window>

      <Modal open={toDelete !== null} onClose={() => setToDelete(null)} title="Remove chapter?">
        {toDelete && (
          <>
            <p className="mb-2 text-ink">
              Chapter {toDelete.number}{toDelete.title ? `, “${toDelete.title}”` : ""} will be removed from the archive.
            </p>
            <p className="mb-6 text-sm text-mist">
              Its facts and every contradiction involving it go with it. This can&apos;t be undone.
            </p>
            <div className="flex justify-end gap-3">
              <Button variant="ghost" onClick={() => setToDelete(null)}>Keep it</Button>
              <Button variant="danger" icon="trash" onClick={() => remove(toDelete)}>Remove</Button>
            </div>
          </>
        )}
      </Modal>

      {story.chapters.length > 0 && (
        <p className="flex flex-wrap gap-2 text-sm text-mist">
          <Tag tone="lavender">Tip</Tag>
          Replacing a chapter clears its old contradictions and checks the new text from scratch.
        </p>
      )}
    </div>
  );
}
