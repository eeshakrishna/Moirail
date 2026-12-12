// A fixed field of pixel stars behind everything. Positions come from a
// seeded generator so server and client render the same thing. A few stars
// twinkle via CSS, which prefers-reduced-motion switches off.

function seeded(seed: number) {
  return () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };
}

const rand = seeded(7);
const STARS = Array.from({ length: 70 }, (_, i) => ({
  x: rand() * 100,
  y: rand() * 100,
  size: rand() < 0.85 ? 2 : 3,
  color: rand() < 0.7 ? "#f1ecfa" : rand() < 0.5 ? "#67e8f9" : "#f5c96a",
  opacity: 0.15 + rand() * 0.35,
  twinkle: i % 9 === 0,
  delay: rand() * 4,
}));

export function Starfield() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <style>{`
        @keyframes twinkle { 0%,100% { opacity: var(--o) } 50% { opacity: 0.9 } }
      `}</style>
      {STARS.map((s, i) => (
        <span
          key={i}
          className="absolute"
          style={{
            left: `${s.x}%`,
            top: `${s.y}%`,
            width: s.size,
            height: s.size,
            background: s.color,
            opacity: s.opacity,
            ["--o" as string]: s.opacity,
            animation: s.twinkle ? `twinkle 3.5s steps(3) ${s.delay}s infinite` : undefined,
          }}
        />
      ))}
    </div>
  );
}
