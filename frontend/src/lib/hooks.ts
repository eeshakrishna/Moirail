"use client";

import useSWR from "swr";
import {
  fetcher, type ContradictionList, type ContradictionStats, type GraphData, type Job,
  type StoryDetail, type StorySummary, type StyleProfile, type WritingPrompt, type ChapterDetail,
} from "./api";

const ACTIVE = new Set(["queued", "running"]);

export const useStories = () =>
  useSWR<StorySummary[]>("/stories", fetcher, {
    // keep polling while any story is still being processed
    refreshInterval: (data) => (data?.some((s) => s.latest_job && ACTIVE.has(s.latest_job.status)) ? 2000 : 0),
  });

export const useStory = (id: number | null) =>
  useSWR<StoryDetail>(id ? `/stories/${id}` : null, fetcher, {
    refreshInterval: (data) => (data?.active_jobs.length ? 2000 : 0),
  });

export const useChapter = (storyId: number, number: number | null) =>
  useSWR<ChapterDetail>(number ? `/stories/${storyId}/chapters/${number}` : null, fetcher);

/** Polls a job until it finishes. */
export const useJob = (id: number | null) =>
  useSWR<Job>(id ? `/jobs/${id}` : null, fetcher, {
    refreshInterval: (data) => (data && !ACTIVE.has(data.status) ? 0 : 900),
  });

export const useContradictions = (storyId: number) =>
  useSWR<ContradictionList>(`/stories/${storyId}/contradictions`, fetcher);

export const useStats = (storyId: number) =>
  useSWR<ContradictionStats>(`/stories/${storyId}/contradictions/stats`, fetcher);

export const useGraph = (storyId: number, upTo: number | null) =>
  useSWR<GraphData>(`/graph/${storyId}${upTo ? `?up_to_chapter=${upTo}` : ""}`, fetcher, {
    keepPreviousData: true,
  });

export const usePrompts = () =>
  useSWR<{ prompts: WritingPrompt[] }>("/style/prompts", fetcher, { revalidateOnFocus: false });

export const useStyleProfile = (storyId: number) =>
  useSWR<{ story_id: number; style_profile: StyleProfile }>(`/style/${storyId}`, fetcher, {
    shouldRetryOnError: false,
  });

/** A story's recent jobs (newest first), polled while any is still active. */
export const useStoryJobs = (storyId: number) =>
  useSWR<Job[]>(`/stories/${storyId}/jobs?limit=12`, fetcher, {
    refreshInterval: (data) => (data?.some((j) => ACTIVE.has(j.status)) ? 900 : 0),
  });
