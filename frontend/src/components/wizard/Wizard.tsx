"use client";

import { motion, useReducedMotion } from "motion/react";
import { memo, useEffect, useMemo, useState } from "react";
import { FRAMES, PALETTE, SPRITE_H, SPRITE_W, type Pose } from "./frames";

// How each pose steps through its two frames: [ms on frame 0, ms on frame 1].
const TIMING: Record<Pose, [number, number]> = {
  idle: [3200, 160],      // a blink every few seconds
  welcome: [360, 360],    // waving
  reading: [1100, 700],   // turning pages
  casting: [260, 260],    // crackling staff
};

/** One frame as SVG rects, merging horizontal runs of the same colour. */
const Frame = memo(function Frame({ rows }: { rows: string[] }) {
  const rects = useMemo(() => {
    const out: { x: number; y: number; w: number; c: string }[] = [];
    rows.forEach((row, y) => {
      let x = 0;
      while (x < row.length) {
        const ch = row[x];
        let w = 1;
        while (x + w < row.length && row[x + w] === ch) w++;
        if (ch !== ".") out.push({ x, y, w, c: PALETTE[ch] });
        x += w;
      }
    });
    return out;
  }, [rows]);
  return (
    <>
      {rects.map((r, i) => (
        <rect key={i} x={r.x} y={r.y} width={r.w} height={1} fill={r.c} />
      ))}
    </>
  );
});

export function Wizard({
  pose = "idle",
  size = 160,
  className = "",
  label = "Moirail's archivist wizard",
}: {
  pose?: Pose;
  size?: number;
  className?: string;
  label?: string;
}) {
  const reduce = useReducedMotion();
  // the frame belongs to a pose: switching pose starts again at frame 0
  const [state, setState] = useState<{ pose: Pose; frame: number }>({ pose, frame: 0 });
  const frame = !reduce && state.pose === pose ? state.frame : 0;

  useEffect(() => {
    if (reduce) return;
    let f = 0;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      timer = setTimeout(() => {
        f = 1 - f;
        setState({ pose, frame: f });
        tick();
      }, TIMING[pose][f]);
    };
    tick();
    return () => clearTimeout(timer);
  }, [pose, reduce]);

  const height = (size * SPRITE_H) / SPRITE_W;

  return (
    <motion.div
      className={`pointer-events-none select-none ${className}`}
      style={{ width: size, height }}
      animate={reduce ? undefined : { y: pose === "casting" ? [0, -6, 0] : [0, -3, 0] }}
      transition={{ duration: pose === "casting" ? 0.9 : 3.2, repeat: Infinity, ease: "easeInOut" }}
    >
      <svg
        role="img"
        aria-label={label}
        viewBox={`0 0 ${SPRITE_W} ${SPRITE_H}`}
        width={size}
        height={height}
        shapeRendering="crispEdges"
        style={{ imageRendering: "pixelated", overflow: "visible" }}
      >
        {pose === "casting" && !reduce && (
          <motion.circle
            cx={23.5} cy={3} r={4}
            fill="#67e8f9"
            initial={{ opacity: 0.15 }}
            animate={{ opacity: [0.15, 0.35, 0.15] }}
            transition={{ duration: 0.8, repeat: Infinity }}
            style={{ filter: "blur(2px)" }}
          />
        )}
        <Frame rows={FRAMES[pose][frame]} />
      </svg>
    </motion.div>
  );
}
