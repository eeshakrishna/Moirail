export const fmtNum = (n: number) => n.toLocaleString("en-US");

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  // the API sends naive UTC timestamps for some fields; treat those as UTC
  const t = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`).getTime();
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "just now";
  const m = s / 60;
  if (m < 60) return `${Math.floor(m)} min ago`;
  const h = m / 60;
  if (h < 24) return `${Math.floor(h)} h ago`;
  const d = h / 24;
  if (d < 30) return `${Math.floor(d)} d ago`;
  return new Date(t).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export const pct = (x: number) => `${Math.round(x * 100)}%`;

export const CATEGORY_LABELS: Record<string, string> = {
  location: "Location",
  timeline: "Timeline",
  ability: "Ability",
  relationship: "Relationship",
  character: "Character",
  world_rule: "World rule",
  object: "Object",
  other: "Other",
};
