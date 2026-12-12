"use client";

import { useEffect, useMemo, useRef } from "react";

export interface Highlight {
  key: string;           // unique per mark
  sentence: string;
  side: "a" | "b";
  active: boolean;
  onSelect?: () => void;
  label?: string;        // for screen readers, e.g. the contradiction title
}

/** Finds a sentence in the text: exact first, then ignoring whitespace differences. */
function locate(text: string, sentence: string): [number, number] | null {
  const s = sentence.trim();
  if (!s) return null;
  const i = text.indexOf(s);
  if (i >= 0) return [i, i + s.length];
  const pattern = s.split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+");
  const m = new RegExp(pattern).exec(text);
  return m ? [m.index, m.index + m[0].length] : null;
}

/**
 * The chapter text with contradiction passages marked. The active passage is
 * brighter and scrolled into view; others can be clicked to select theirs.
 */
export function Manuscript({ text, highlights }: { text: string; highlights: Highlight[] }) {
  const activeRef = useRef<HTMLElement | null>(null);

  const segments = useMemo(() => {
    const ranges = highlights
      .map((h) => ({ h, r: locate(text, h.sentence) }))
      .filter((x): x is { h: Highlight; r: [number, number] } => x.r !== null)
      // the active passage wins when two overlap
      .sort((x, y) => x.r[0] - y.r[0] || Number(y.h.active) - Number(x.h.active));
    const out: ({ text: string } | { text: string; h: Highlight })[] = [];
    let pos = 0;
    for (const { h, r } of ranges) {
      if (r[0] < pos) continue;
      if (r[0] > pos) out.push({ text: text.slice(pos, r[0]) });
      out.push({ text: text.slice(r[0], r[1]), h });
      pos = r[1];
    }
    if (pos < text.length) out.push({ text: text.slice(pos) });
    return out;
  }, [text, highlights]);

  const activeKey = highlights.find((h) => h.active)?.key;
  // Centre the active passage inside the manuscript's own scroll box. Never
  // scroll the page itself: on narrow screens the panel isn't a scroll box,
  // and jumping the whole page to a passage would be disorienting.
  useEffect(() => {
    const mark = activeRef.current;
    const box = mark?.closest<HTMLElement>("[data-manuscript-scroll]");
    if (!mark || !box || box.scrollHeight <= box.clientHeight) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const top = mark.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
    box.scrollTo({ top: top - box.clientHeight / 2 + mark.offsetHeight / 2, behavior: reduce ? "auto" : "smooth" });
  }, [activeKey, text]);

  return (
    <div className="whitespace-pre-wrap font-sans text-[15px] leading-[1.85] text-ink/90">
      {segments.map((seg, i) =>
        "h" in seg ? (
          <mark
            key={seg.h.key}
            ref={seg.h.active ? (el) => { activeRef.current = el; } : undefined}
            className={`passage ${seg.h.onSelect && !seg.h.active ? "cursor-pointer" : ""}`}
            data-side={seg.h.side}
            data-active={seg.h.active}
            onClick={seg.h.active ? undefined : seg.h.onSelect}
            title={seg.h.label}
          >
            {seg.text}
          </mark>
        ) : (
          <span key={i}>{seg.text}</span>
        ),
      )}
    </div>
  );
}
