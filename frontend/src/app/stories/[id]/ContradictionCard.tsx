"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { PixelIcon } from "@/components/PixelIcon";
import { Button, Meter, Tag } from "@/components/ui";
import { api, type Contradiction, type ContradictionStatus } from "@/lib/api";
import { CATEGORY_LABELS, pct } from "@/lib/format";

export const SEVERITY_TONE = { high: "ember", medium: "gold", low: "cyan" } as const;
export const SEVERITY_RANK: Record<string, number> = { high: 0, medium: 1, low: 2 };

const STATUS_TONE = { detected: "lavender", confirmed: "gold", resolved: "moss", ignored: "mist" } as const;

function Passage({
  side, chapter, sentence, onShow,
}: { side: "a" | "b"; chapter: number; sentence: string; onShow: () => void }) {
  const accent = side === "a" ? "text-gold border-gold" : "text-cyan border-cyan";
  return (
    <figure className={`flex flex-col gap-3 border-l-4 bg-void/50 p-4 ${accent.split(" ")[1]}`}>
      <figcaption className={`pixel text-[8px] uppercase ${accent.split(" ")[0]}`}>Chapter {chapter}</figcaption>
      <blockquote className="flex-1 font-sans text-[15px] leading-relaxed text-ink">“{sentence}”</blockquote>
      <button
        type="button"
        onClick={onShow}
        className="terminal flex items-center gap-2 self-start text-lg text-mist hover:text-ink"
      >
        <PixelIcon name="eye" size={12} /> show in manuscript
      </button>
    </figure>
  );
}

export function ContradictionCard({
  c,
  expanded,
  selected,
  onToggle,
  onShowPassage,
  onUpdated,
}: {
  c: Contradiction;
  expanded: boolean;
  selected: boolean;
  onToggle: () => void;
  onShowPassage: (side: "a" | "b") => void;
  onUpdated: (c: Contradiction) => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const severity = (c.severity ?? "low") as keyof typeof SEVERITY_TONE;
  const people = (c.shared_entities ?? "").split(",").map((s) => s.trim()).filter(Boolean);
  const bodyId = `contradiction-${c.id}`;

  async function run(label: string, fn: () => Promise<Contradiction>) {
    setBusy(label);
    setError(null);
    try {
      onUpdated(await fn());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }
  const setStatus = (status: ContradictionStatus) =>
    run(status, () => api.updateContradiction(c.id, { status }));

  const closed = c.status === "resolved" || c.status === "ignored";

  return (
    <motion.article
      layout="position"
      id={`card-${c.id}`}
      className={`panel px-frame transition-[box-shadow,background-color] ${
        selected ? "[--frame:var(--color-lavender)] bg-slate/80" : ""
      } ${closed ? "opacity-75" : ""}`}
    >
      {/* header: always visible */}
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        aria-controls={bodyId}
        className="flex w-full items-start gap-4 p-4 text-left sm:p-5"
      >
        <span className={`mt-1 h-10 w-1.5 shrink-0 ${
          { ember: "bg-ember", gold: "bg-gold", cyan: "bg-cyan" }[SEVERITY_TONE[severity] ?? "cyan"]
        }`} aria-hidden />
        <div className="min-w-0 flex-1">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <Tag tone={SEVERITY_TONE[severity] ?? "cyan"}>{severity}</Tag>
            <Tag>{CATEGORY_LABELS[c.category] ?? c.category}</Tag>
            {c.status !== "detected" && <Tag tone={STATUS_TONE[c.status]}>{c.status}</Tag>}
          </div>
          <h3 className="text-[17px] font-semibold leading-snug text-ink">{c.title}</h3>
          <p className="terminal mt-1 text-lg text-fog">
            {c.label}{people.length > 0 && ` · ${people.join(", ")}`}
          </p>
        </div>
        <div className="hidden shrink-0 flex-col items-end gap-2 sm:flex">
          <Meter value={c.confidence} label={`Confidence ${pct(c.confidence)}`} />
          <span className="terminal text-lg text-mist">{pct(c.confidence)} sure</span>
        </div>
        <PixelIcon name="chevron" size={12}
                   className={`mt-2 shrink-0 text-fog transition-transform ${expanded ? "rotate-90" : ""}`} />
      </button>

      <AnimatePresence initial={false}>
        {expanded && (
          <motion.div
            id={bodyId}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22 }}
            className="overflow-hidden"
          >
            <div className="space-y-5 border-t-2 border-line/70 px-4 pb-5 pt-5 sm:px-5">
              {c.reason && (
                <div>
                  <h4 className="pixel mb-2 text-[8px] uppercase text-lavender">The inconsistency</h4>
                  <p className="leading-relaxed text-ink">{c.reason}</p>
                </div>
              )}

              <div className="grid gap-3 md:grid-cols-2">
                <Passage side="a" chapter={c.chapter_a} sentence={c.sentence_a} onShow={() => onShowPassage("a")} />
                <Passage side="b" chapter={c.chapter_b} sentence={c.sentence_b} onShow={() => onShowPassage("b")} />
              </div>

              <dl className="grid gap-4 text-sm sm:grid-cols-3">
                <div>
                  <dt className="pixel mb-1.5 text-[8px] uppercase text-fog">Characters & places</dt>
                  <dd className="flex flex-wrap gap-1.5">
                    {people.length ? people.map((p) => <Tag key={p} tone="lavender">{p}</Tag>) : <span className="text-mist">None shared</span>}
                  </dd>
                </div>
                <div>
                  <dt className="pixel mb-1.5 text-[8px] uppercase text-fog">Timeline</dt>
                  <dd className="terminal flex items-center gap-2 text-xl">
                    <span className="text-gold">Ch {c.chapter_a}</span>
                    {c.chapter_a !== c.chapter_b ? (
                      <>
                        <span className="text-fog" aria-hidden>━━▶</span>
                        <span className="text-cyan">Ch {c.chapter_b}</span>
                      </>
                    ) : <span className="text-mist">(same chapter)</span>}
                  </dd>
                </div>
                <div>
                  <dt className="pixel mb-1.5 text-[8px] uppercase text-fog">Confidence</dt>
                  <dd className="flex items-center gap-3">
                    <Meter value={c.confidence} label={`Confidence ${pct(c.confidence)}`} />
                    <span className="terminal text-xl text-ink">{pct(c.confidence)}</span>
                  </dd>
                </div>
              </dl>

              {/* Story Coach */}
              <section className="px-frame bg-dusk/80 p-4 [--frame:#5a4a2a]" aria-label="Story Coach suggestion">
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <PixelIcon name="star" size={13} className="text-gold" />
                  <h4 className="pixel text-[9px] uppercase text-gold">Story Coach</h4>
                  {c.fix_suggestion && c.suggestion_status !== "pending" && (
                    <Tag tone={c.suggestion_status === "accepted" ? "moss" : "mist"}>{c.suggestion_status}</Tag>
                  )}
                </div>
                {c.fix_suggestion ? (
                  <div className={`space-y-3 ${c.suggestion_status === "rejected" ? "opacity-60" : ""}`}>
                    <div>
                      <p className="terminal mb-1 text-lg text-fog">a fix</p>
                      <p className="leading-relaxed text-ink">{c.fix_suggestion}</p>
                    </div>
                    {c.plot_direction && (
                      <div>
                        <p className="terminal mb-1 text-lg text-fog">or lean into it</p>
                        <p className="leading-relaxed text-ink">{c.plot_direction}</p>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="text-mist">
                    {c.recommendation_error ? "The coach couldn't write a suggestion this time." : "No suggestion yet."}
                  </p>
                )}
                <div className="mt-4 flex flex-wrap gap-2">
                  {c.fix_suggestion && c.suggestion_status === "pending" && (
                    <>
                      <Button size="sm" icon="check" disabled={!!busy}
                              onClick={() => run("accept", () => api.updateContradiction(c.id, { suggestion_status: "accepted" }))}>
                        Accept
                      </Button>
                      <Button size="sm" variant="ghost" icon="cross" disabled={!!busy}
                              onClick={() => run("reject", () => api.updateContradiction(c.id, { suggestion_status: "rejected" }))}>
                        Reject
                      </Button>
                    </>
                  )}
                  <Button size="sm" variant="ghost" icon="refresh" disabled={!!busy}
                          onClick={() => run("regenerate", () => api.regenerate(c.id))}>
                    {busy === "regenerate" ? "Thinking…" : c.fix_suggestion ? "New suggestion" : "Ask the coach"}
                  </Button>
                </div>
              </section>

              {/* review */}
              <div className="flex flex-wrap items-center gap-2 border-t border-line/70 pt-4">
                <span className="pixel mr-2 text-[8px] uppercase text-fog">Verdict</span>
                {closed ? (
                  <Button size="sm" icon="refresh" disabled={!!busy} onClick={() => setStatus("detected")}>Reopen</Button>
                ) : (
                  <>
                    {c.status === "detected" && (
                      <Button size="sm" icon="warn" disabled={!!busy} onClick={() => setStatus("confirmed")}>Confirm</Button>
                    )}
                    <Button size="sm" icon="check" disabled={!!busy} onClick={() => setStatus("resolved")}>Mark resolved</Button>
                    <Button size="sm" variant="ghost" icon="cross" disabled={!!busy} onClick={() => setStatus("ignored")}>
                      Not a problem
                    </Button>
                  </>
                )}
              </div>
              {error && <p role="alert" className="text-sm text-ember">{error}</p>}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.article>
  );
}
