"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSWRConfig } from "swr";
import { Manuscript, type Highlight } from "@/components/Manuscript";
import { PixelIcon } from "@/components/PixelIcon";
import { Button, ButtonLink, ErrorNote, RetroLoader, Window } from "@/components/ui";
import { Wizard } from "@/components/wizard/Wizard";
import type { Contradiction, ContradictionList } from "@/lib/api";
import { CATEGORY_LABELS } from "@/lib/format";
import { useChapter, useContradictions, useStory } from "@/lib/hooks";
import { ContradictionCard, SEVERITY_RANK } from "./ContradictionCard";
import { useStoryId } from "./StoryShell";

type View = "open" | "resolved" | "ignored" | "all";
type Sort = "severity" | "chapter" | "confidence";

const VIEWS: { id: View; label: string; match: (c: Contradiction) => boolean }[] = [
  { id: "open", label: "Open", match: (c) => c.status === "detected" || c.status === "confirmed" },
  { id: "resolved", label: "Resolved", match: (c) => c.status === "resolved" },
  { id: "ignored", label: "Dismissed", match: (c) => c.status === "ignored" },
  { id: "all", label: "All", match: () => true },
];

const SORTS: Record<Sort, (a: Contradiction, b: Contradiction) => number> = {
  severity: (a, b) =>
    (SEVERITY_RANK[a.severity ?? "low"] ?? 3) - (SEVERITY_RANK[b.severity ?? "low"] ?? 3) || b.confidence - a.confidence,
  chapter: (a, b) => a.chapter_a - b.chapter_a || a.chapter_b - b.chapter_b,
  confidence: (a, b) => b.confidence - a.confidence,
};

/* ── the manuscript side panel ───────────────────────────────────────────── */

function ManuscriptPanel({
  storyId, selected, side, setSide, visible, onSelect, position,
}: {
  storyId: number;
  selected: Contradiction | null;
  side: "a" | "b";
  setSide: (s: "a" | "b") => void;
  visible: Contradiction[];
  onSelect: (id: number) => void;
  position: { index: number; total: number; prev: () => void; next: () => void };
}) {
  const chapterNumber = selected ? (side === "a" ? selected.chapter_a : selected.chapter_b) : null;
  const { data: chapter, error } = useChapter(storyId, chapterNumber);

  // every visible contradiction touching this chapter gets a mark; the selected one is bright
  const highlights = useMemo<Highlight[]>(() => {
    if (!chapterNumber) return [];
    const out: Highlight[] = [];
    for (const c of visible) {
      const active = c.id === selected?.id;
      if (c.chapter_a === chapterNumber)
        out.push({ key: `${c.id}a`, sentence: c.sentence_a, side: "a", active, label: c.title, onSelect: () => onSelect(c.id) });
      if (c.chapter_b === chapterNumber)
        out.push({ key: `${c.id}b`, sentence: c.sentence_b, side: "b", active, label: c.title, onSelect: () => onSelect(c.id) });
    }
    return out;
  }, [visible, selected, chapterNumber, onSelect]);

  return (
    <Window
      title="Manuscript"
      icon="journal"
      accent="gold"
      className="flex h-full flex-col"
      bodyClassName="flex min-h-0 flex-1 flex-col"
      actions={
        position.total > 0 && (
          <div className="flex items-center gap-1">
            <button type="button" onClick={position.prev} aria-label="Previous contradiction (k)"
                    className="p-1.5 text-mist hover:text-ink"><PixelIcon name="chevron" size={10} className="rotate-180" /></button>
            <span className="terminal text-lg text-mist">{position.index + 1}/{position.total}</span>
            <button type="button" onClick={position.next} aria-label="Next contradiction (j)"
                    className="p-1.5 text-mist hover:text-ink"><PixelIcon name="chevron" size={10} /></button>
          </div>
        )
      }
    >
      {!selected ? (
        <p className="p-5 text-mist">Select a contradiction to read its passages in context.</p>
      ) : (
        <>
          {selected.chapter_a !== selected.chapter_b && (
            <div className="flex border-b-2 border-line" role="tablist" aria-label="Chapter">
              {(["a", "b"] as const).map((s) => {
                const n = s === "a" ? selected.chapter_a : selected.chapter_b;
                const on = side === s;
                const color = s === "a" ? "text-gold border-gold" : "text-cyan border-cyan";
                return (
                  <button key={s} role="tab" aria-selected={on} type="button" onClick={() => setSide(s)}
                          className={`pixel -mb-[2px] flex-1 border-b-2 px-3 py-2.5 text-[9px] uppercase ${
                            on ? `${color} bg-slate/50` : "border-transparent text-fog hover:text-ink"}`}>
                    Chapter {n}
                  </button>
                );
              })}
            </div>
          )}
          <div data-manuscript-scroll className="min-h-0 flex-1 overflow-y-auto p-5">
            {error && <ErrorNote error={error} />}
            {!chapter && !error && <RetroLoader label="Fetching the pages" />}
            {chapter && (
              <>
                <p className="terminal mb-4 text-lg text-fog">
                  chapter {chapter.number}{chapter.title ? ` · ${chapter.title}` : ""}
                </p>
                <Manuscript text={chapter.raw_text} highlights={highlights} />
              </>
            )}
          </div>
        </>
      )}
    </Window>
  );
}

/* ── the journal ─────────────────────────────────────────────────────────── */

export function ReportView() {
  const storyId = useStoryId();
  const { data: story } = useStory(storyId);
  const { data, error, isLoading, mutate } = useContradictions(storyId);
  const [view, setView] = useState<View>("open");
  const [category, setCategory] = useState<string | null>(null);
  const [sort, setSort] = useState<Sort>("severity");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const [side, setSide] = useState<"a" | "b">("a");
  const { mutate: globalMutate } = useSWRConfig();

  const all = useMemo(() => data?.contradictions ?? [], [data]);
  const categories = useMemo(() => [...new Set(all.map((c) => c.category))].sort(), [all]);
  const visible = useMemo(() => {
    const match = VIEWS.find((v) => v.id === view)!.match;
    return all.filter((c) => match(c) && (!category || c.category === category)).sort(SORTS[sort]);
  }, [all, view, category, sort]);

  const selected = visible.find((c) => c.id === selectedId) ?? visible[0] ?? null;
  const index = selected ? visible.indexOf(selected) : -1;

  const select = useCallback((id: number, opts: { expand?: boolean; scroll?: boolean } = {}) => {
    setSelectedId(id);
    setSide("a");
    if (opts.expand) setExpanded((s) => new Set(s).add(id));
    if (opts.scroll) document.getElementById(`card-${id}`)?.scrollIntoView({ block: "nearest" });
  }, []);

  const step = useCallback((d: number) => {
    if (!visible.length) return;
    const next = visible[(index + d + visible.length) % visible.length];
    select(next.id, { expand: true, scroll: true });
  }, [visible, index, select]);

  // j / k move through the journal, like turning pages
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable]") || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "j") step(1);
      if (e.key === "k") step(-1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step]);

  const onUpdated = (c: Contradiction) => {
    globalMutate(`/stories/${storyId}`);   // header counts
    globalMutate("/stories");
    return mutate((d?: ContradictionList) => {
      if (!d) return d;
      const old = d.contradictions.find((x) => x.id === c.id);
      const counts = { ...d.counts };
      if (old && old.status !== c.status) {
        counts[old.status] -= 1;
        counts[c.status] += 1;
      }
      return { ...d, counts, contradictions: d.contradictions.map((x) => (x.id === c.id ? c : x)) };
    }, { revalidate: false });
  };

  if (error) return <ErrorNote error={error} onRetry={() => mutate()} />;
  if (isLoading || !data || !story) return <RetroLoader label="Opening the journal" />;

  const busy = story.active_jobs.length > 0;
  const openCount = (data.counts.detected ?? 0) + (data.counts.confirmed ?? 0);

  if (story.chapter_count === 0) {
    return (
      <Window title="No pages yet" icon="pages">
        <p className="mb-5 text-mist">There is nothing to investigate until a chapter is added.</p>
        <ButtonLink href={`/stories/${storyId}/chapters`} variant="primary" icon="plus">Add a chapter</ButtonLink>
      </Window>
    );
  }

  return (
    <div className="space-y-6">
      {busy && (
        <Link href={`/stories/${storyId}/analysis`}
              className="px-frame flex items-center gap-3 bg-cyan/10 px-4 py-3 text-sm text-ink [--frame:#2a8a99] hover:bg-cyan/15">
          <PixelIcon name="crystal" size={14} className="animate-pulse text-cyan" />
          The wizard is still reading. New findings will appear here when the analysis finishes.
          <span className="terminal ml-auto text-lg text-cyan">watch ▶</span>
        </Link>
      )}

      {all.length === 0 ? (
        <section className="panel px-frame-lg flex flex-col items-center gap-5 px-6 py-12 text-center">
          <Wizard pose="welcome" size={120} />
          <h2 className="pixel text-xs uppercase text-gold">The thread holds</h2>
          <p className="max-w-md text-mist">
            {busy
              ? "Nothing found yet, but the reading isn't finished."
              : "No contradictions were found between the passages checked so far."}
          </p>
        </section>
      ) : (
        <>
          {/* the journal's index: status, category, order */}
          <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
            <div role="tablist" aria-label="Status" className="flex gap-1">
              {VIEWS.map((v) => {
                const n = v.id === "open" ? openCount : v.id === "all" ? all.length
                  : v.id === "resolved" ? data.counts.resolved ?? 0 : data.counts.ignored ?? 0;
                const on = view === v.id;
                return (
                  <button key={v.id} role="tab" aria-selected={on} type="button" onClick={() => setView(v.id)}
                          className={`pixel px-3 py-2 text-[9px] uppercase transition-colors ${
                            on ? "px-frame bg-slate text-ink [--frame:var(--color-lavender)]" : "text-mist hover:text-ink"}`}>
                    {v.label} <span className={on ? "text-gold" : "text-fog"}>{n}</span>
                  </button>
                );
              })}
            </div>

            {categories.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5" aria-label="Category">
                <button type="button" onClick={() => setCategory(null)} aria-pressed={!category}
                        className={`terminal px-2 text-lg ${!category ? "text-cyan" : "text-fog hover:text-ink"}`}>all</button>
                {categories.map((cat) => (
                  <button key={cat} type="button" onClick={() => setCategory(category === cat ? null : cat)}
                          aria-pressed={category === cat}
                          className={`terminal px-2 text-lg lowercase ${category === cat ? "text-cyan" : "text-fog hover:text-ink"}`}>
                    {CATEGORY_LABELS[cat] ?? cat}
                  </button>
                ))}
              </div>
            )}

            <label className="ml-auto flex items-center gap-2 text-sm text-mist">
              <span className="pixel text-[8px] uppercase">Order</span>
              <select value={sort} onChange={(e) => setSort(e.target.value as Sort)}
                      className="px-frame bg-dusk px-2 py-1.5 text-sm text-ink">
                <option value="severity">Severity</option>
                <option value="chapter">Chapter</option>
                <option value="confidence">Confidence</option>
              </select>
            </label>
          </div>

          <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <div className="space-y-4">
              {visible.length === 0 && (
                <p className="panel px-frame p-6 text-mist">
                  {view === "open" ? "Every open thread has been dealt with." : "Nothing here."}
                </p>
              )}
              {visible.map((c) => (
                <ContradictionCard
                  key={c.id}
                  c={c}
                  selected={selected?.id === c.id}
                  expanded={expanded.has(c.id)}
                  onToggle={() => {
                    select(c.id);
                    setExpanded((s) => {
                      const n = new Set(s);
                      if (n.has(c.id)) n.delete(c.id); else n.add(c.id);
                      return n;
                    });
                  }}
                  onShowPassage={(s) => {
                    setSelectedId(c.id);
                    setSide(s);
                    // below xl the manuscript sits under the journal: bring it into view
                    if (!window.matchMedia("(min-width: 80rem)").matches) {
                      document.getElementById("manuscript-panel")?.scrollIntoView({ block: "start" });
                    }
                  }}
                  onUpdated={onUpdated}
                />
              ))}
              {visible.length > 1 && (
                <p className="terminal text-lg text-fog">
                  press <kbd className="text-mist">j</kbd> / <kbd className="text-mist">k</kbd> to move through the journal
                </p>
              )}
            </div>

            <div id="manuscript-panel" className="scroll-mt-20 xl:sticky xl:top-6 xl:h-[calc(100dvh-3rem)]">
              <ManuscriptPanel
                storyId={storyId}
                selected={selected}
                side={side}
                setSide={setSide}
                visible={visible}
                onSelect={(id) => select(id, { expand: true, scroll: true })}
                position={{ index, total: visible.length, prev: () => step(-1), next: () => step(1) }}
              />
            </div>
          </div>
        </>
      )}

      {!busy && all.length > 0 && (
        <div className="flex justify-end">
          <Button variant="ghost" size="sm" icon="refresh" onClick={() => mutate()}>Refresh</Button>
        </div>
      )}
    </div>
  );
}
