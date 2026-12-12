// Types mirror backend/models/schemas.py. Keep them in step.

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");
const BASE = `${API_URL}/api/v1`;

export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export type JobKind = "chapter" | "scan";

export interface Job {
  id: number;
  story_id: number;
  kind: JobKind;
  status: JobStatus;
  stage: string | null;
  stages: string[];
  chapter_id: number | null;
  chapter_number: number | null;
  progress: Partial<Record<
    | "entities" | "sentences" | "relationships" | "statements" | "facts"
    | "pairs_checked" | "remaining" | "contradictions_found" | "llm_errors",
    number
  >>;
  error: string | null;
  created_at: string;
  updated_at: string | null;
  finished_at: string | null;
}

export interface ChapterSummary {
  id: number;
  number: number;
  title: string | null;
  filename: string | null;
  word_count: number;
  created_at: string;
}

export interface Entity {
  text: string;
  label: string;
  start: number;
  end: number;
}

export interface ChapterDetail extends ChapterSummary {
  raw_text: string;
  entities: Entity[];
}

export type ContradictionStatus = "detected" | "confirmed" | "resolved" | "ignored";
export type SuggestionStatus = "pending" | "accepted" | "rejected";

export interface StorySummary {
  id: number;
  title: string;
  created_at: string;
  updated_at: string | null;
  chapter_count: number;
  word_count: number;
  contradiction_counts: Record<ContradictionStatus, number>;
  latest_job: Job | null;
}

export interface StoryDetail extends StorySummary {
  chapters: ChapterSummary[];
  active_jobs: Job[];
}

export interface Contradiction {
  id: number;
  story_id: number;
  chapter_a: number;
  chapter_b: number;
  label: string;
  title: string;
  category: string;
  sentence_a: string;
  sentence_b: string;
  fact_a: string | null;
  fact_b: string | null;
  shared_entities: string | null;
  confidence: number;
  reason: string | null;
  severity: string | null;
  similarity: number | null;
  status: ContradictionStatus;
  fix_suggestion: string | null;
  plot_direction: string | null;
  recommendation_error: string | null;
  suggestion_status: SuggestionStatus;
  detected_at: string | null;
  updated_at: string | null;
  resolved_at: string | null;
}

export interface ContradictionList {
  story_id: number;
  counts: Record<ContradictionStatus, number>;
  contradictions: Contradiction[];
}

export interface ContradictionStats {
  story_id: number;
  by_status: Record<ContradictionStatus, number>;
  open: number;
  pairs_checked: number;
  by_chapter: { number: number; title: string | null; word_count: number; contradictions: number; per_1k_words: number }[];
  timeline: { day: string; detected: number; resolved: number }[];
}

export interface GraphData {
  story_id: number;
  node_count: number;
  edge_count: number;
  nodes: { id: string; label: string; connections: number }[];
  edges: { source: string; target: string; relation: string; weight: number; sentence: string }[];
}

export interface WritingPrompt {
  id: "continuation" | "climax_resolution" | "character_voice";
  title: string;
  prompt: string;
}

export interface StyleProfile {
  tone?: string;
  pacing?: string;
  vocabulary?: string;
  sentence_style?: string;
  dialogue_style?: string;
  recurring_themes?: string[];
  summary?: string;
}

export interface ChapterUploadResponse {
  story_id: number;
  chapter: ChapterSummary;
  job: Job;
  message: string;
}

export interface UploadResponse {
  id: number;
  chapter_id: number;
  filename: string;
  word_count: number;
  job: Job;
  message: string;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError(0, "Can't reach the archive. Is the Moirail API running?");
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch { /* not JSON */ }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

/** SWR fetcher: keys are API paths. */
export const fetcher = <T,>(path: string) => request<T>(path);

export const api = {
  createStory: (title: string) => request<StoryDetail>("/stories", json("POST", { title })),
  deleteStory: (id: number) => request<void>(`/stories/${id}`, { method: "DELETE" }),

  uploadChapter: (storyId: number, file: File, opts: { number?: number; title?: string; replace?: boolean } = {}) => {
    const form = new FormData();
    form.append("file", file);
    if (opts.number) form.append("number", String(opts.number));
    if (opts.title) form.append("title", opts.title);
    const q = opts.replace ? "?replace=true" : "";
    return request<ChapterUploadResponse>(`/stories/${storyId}/chapters${q}`, { method: "POST", body: form });
  },
  deleteChapter: (storyId: number, number: number) =>
    request<void>(`/stories/${storyId}/chapters/${number}`, { method: "DELETE" }),

  investigate: (storyId: number, chapter?: number) =>
    request<Job>(`/stories/${storyId}/investigate${chapter ? `?chapter=${chapter}` : ""}`, { method: "POST" }),

  updateContradiction: (id: number, patch: { status?: ContradictionStatus; suggestion_status?: SuggestionStatus }) =>
    request<Contradiction>(`/contradictions/${id}`, json("PATCH", patch)),
  regenerate: (id: number) => request<Contradiction>(`/contradictions/${id}/recommendation`, { method: "POST" }),

  submitStyle: (storyId: number, answers: Record<WritingPrompt["id"], string>) =>
    request<{ story_id: number; style_profile: StyleProfile }>(`/style/${storyId}`, json("POST", {
      continuation: answers.continuation,
      climax_resolution: answers.climax_resolution,
      character_voice: answers.character_voice,
    })),
};

/** Pasted text becomes a .txt upload, so pasting and dropping share one path. */
export function textToFile(text: string, name: string): File {
  const safe = name.trim().replace(/[^\w\- ]+/g, "").slice(0, 60) || "pasted";
  return new File([text], `${safe}.txt`, { type: "text/plain" });
}
