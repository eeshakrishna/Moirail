/**
 * A small deterministic force-directed layout: nodes repel, edges pull.
 * Starts from a circle (no randomness), so the same graph always lands in
 * the same place and nothing jumps between renders.
 */
export function forceLayout(
  ids: string[],
  edges: { source: string; target: string }[],
  opts: { iterations?: number; spacing?: number } = {},
): Record<string, { x: number; y: number }> {
  const n = ids.length;
  const spacing = opts.spacing ?? 150;
  const iterations = opts.iterations ?? 300;
  const index = new Map(ids.map((id, i) => [id, i]));
  const radius = spacing * Math.max(1, Math.sqrt(n)) * 0.6;
  const x = ids.map((_, i) => radius * Math.cos((2 * Math.PI * i) / Math.max(1, n)));
  const y = ids.map((_, i) => radius * Math.sin((2 * Math.PI * i) / Math.max(1, n)));
  const links = edges
    .map((e) => [index.get(e.source), index.get(e.target)] as const)
    .filter((l): l is readonly [number, number] => l[0] !== undefined && l[1] !== undefined && l[0] !== l[1]);

  for (let it = 0; it < iterations; it++) {
    const t = 1 - it / iterations;          // cooling
    const dx = new Float64Array(n);
    const dy = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let ddx = x[i] - x[j];
        let ddy = y[i] - y[j];
        let d2 = ddx * ddx + ddy * ddy;
        if (d2 < 1) { ddx = 1; ddy = 0; d2 = 1; }
        const f = (spacing * spacing) / d2;
        dx[i] += ddx * f; dy[i] += ddy * f;
        dx[j] -= ddx * f; dy[j] -= ddy * f;
      }
    }
    for (const [a, b] of links) {
      const ddx = x[a] - x[b];
      const ddy = y[a] - y[b];
      const d = Math.sqrt(ddx * ddx + ddy * ddy) || 1;
      const f = (d - spacing) / d * 0.5;
      dx[a] -= ddx * f; dy[a] -= ddy * f;
      dx[b] += ddx * f; dy[b] += ddy * f;
    }
    for (let i = 0; i < n; i++) {
      // pull to the centre, strong enough to balance the repulsion of the
      // other nodes so loose pieces stay near the main cluster
      dx[i] -= x[i] * 0.8;
      dy[i] -= y[i] * 0.8;
      const len = Math.sqrt(dx[i] * dx[i] + dy[i] * dy[i]) || 1;
      const step = Math.min(len, spacing * 0.4 * t + 1);
      x[i] += (dx[i] / len) * step;
      y[i] += (dy[i] / len) * step;
    }
  }
  return Object.fromEntries(ids.map((id, i) => [id, { x: x[i], y: y[i] }]));
}
