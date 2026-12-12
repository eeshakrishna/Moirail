"use client";

import { AnimatePresence, motion } from "motion/react";
import { useId, useState } from "react";
import { PixelIcon } from "@/components/PixelIcon";
import { Button, ErrorNote, RetroLoader, Tag, Window } from "@/components/ui";
import { Wizard } from "@/components/wizard/Wizard";
import { ApiError, api, type StyleProfile, type WritingPrompt } from "@/lib/api";
import { usePrompts, useStyleProfile } from "@/lib/hooks";
import { useStoryId } from "../StoryShell";

type Answers = Record<WritingPrompt["id"], string>;
const EMPTY: Answers = { continuation: "", climax_resolution: "", character_voice: "" };
const MIN_WORDS = 15;
const words = (s: string) => (s.trim() ? s.trim().split(/\s+/).length : 0);

function Profile({ profile, onRetake }: { profile: StyleProfile; onRetake: () => void }) {
  const rows: [string, string | undefined][] = [
    ["Tone", profile.tone],
    ["Pacing", profile.pacing],
    ["Vocabulary", profile.vocabulary],
    ["Sentences", profile.sentence_style],
    ["Dialogue", profile.dialogue_style],
  ];
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
      <Window title="Your voice" icon="star" accent="gold">
        {profile.summary && <p className="mb-6 text-lg leading-relaxed text-ink">{profile.summary}</p>}
        <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
          {rows.filter(([, v]) => v).map(([k, v]) => (
            <div key={k}>
              <dt className="pixel mb-1 text-[8px] uppercase text-fog">{k}</dt>
              <dd className="text-ink">{v}</dd>
            </div>
          ))}
          {profile.recurring_themes && profile.recurring_themes.length > 0 && (
            <div className="sm:col-span-2">
              <dt className="pixel mb-2 text-[8px] uppercase text-fog">Recurring themes</dt>
              <dd className="flex flex-wrap gap-2">
                {profile.recurring_themes.map((t) => <Tag key={t} tone="lavender">{t}</Tag>)}
              </dd>
            </div>
          )}
        </dl>
        <div className="mt-6 border-t border-line/70 pt-4">
          <Button size="sm" variant="ghost" icon="refresh" onClick={onRetake}>Write the prompts again</Button>
        </div>
      </Window>
      <aside className="panel px-frame flex flex-col items-center gap-4 p-5 text-center">
        <Wizard pose="idle" size={96} />
        <p className="text-sm leading-relaxed text-mist">
          The coach writes fix suggestions in this voice. New suggestions use it straight away; use
          “New suggestion” on a contradiction to rewrite an older one.
        </p>
      </aside>
    </div>
  );
}

function Onboarding({ prompts, onDone }: { prompts: WritingPrompt[]; onDone: (p: StyleProfile) => void }) {
  const storyId = useStoryId();
  const areaId = useId();
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<Answers>(EMPTY);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const prompt = prompts[step];
  const value = answers[prompt.id];
  const enough = words(value) >= MIN_WORDS;
  const last = step === prompts.length - 1;

  async function submit() {
    setSending(true);
    setError(null);
    try {
      const res = await api.submitStyle(storyId, answers);
      onDone(res.style_profile);
    } catch (e) {
      setError(e);
    } finally {
      setSending(false);
    }
  }

  if (sending) {
    return (
      <section className="panel px-frame-lg flex flex-col items-center gap-6 py-14" role="status">
        <Wizard pose="casting" size={128} />
        <p className="terminal text-2xl text-cyan">Studying your style<span className="cursor-blink">_</span></p>
      </section>
    );
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
      <Window title={`Story Coach · prompt ${step + 1} of ${prompts.length}`} icon="quill" accent="gold">
        <ol className="mb-6 flex gap-2" aria-label="Progress">
          {prompts.map((p, i) => (
            <li key={p.id} className={`h-2 flex-1 ${i < step ? "bg-gold" : i === step ? "bg-lavender" : "bg-line/60"}`}>
              <span className="sr-only">{p.title}{i < step ? " (done)" : i === step ? " (current)" : ""}</span>
            </li>
          ))}
        </ol>
        <AnimatePresence mode="wait">
          <motion.div key={prompt.id} initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -12 }}>
            <h3 className="pixel mb-3 text-[10px] uppercase text-gold">{prompt.title}</h3>
            <label htmlFor={areaId} className="mb-4 block text-lg leading-relaxed text-ink">{prompt.prompt}</label>
            <textarea
              id={areaId}
              value={value}
              onChange={(e) => setAnswers({ ...answers, [prompt.id]: e.target.value })}
              rows={8}
              className="px-frame w-full resize-y bg-void/70 p-4 text-[15px] leading-relaxed text-ink focus:outline-none focus-visible:[--frame:var(--color-cyan)]"
              placeholder="Write as you would in your manuscript…"
            />
          </motion.div>
        </AnimatePresence>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <span className={`terminal text-lg ${enough ? "text-moss" : "text-fog"}`}>
            {words(value)} words{enough ? "" : ` · at least ${MIN_WORDS}`}
          </span>
          <div className="ml-auto flex gap-2">
            {step > 0 && <Button variant="ghost" onClick={() => setStep(step - 1)}>Back</Button>}
            {last ? (
              <Button variant="primary" icon="sparkle" disabled={!enough} onClick={submit}>Reveal my style</Button>
            ) : (
              <Button variant="primary" disabled={!enough} onClick={() => setStep(step + 1)}>Next</Button>
            )}
          </div>
        </div>
        {error !== null && <div className="mt-4"><ErrorNote error={error} /></div>}
      </Window>
      <aside className="panel px-frame flex flex-col items-center gap-4 p-5 text-center">
        <Wizard pose="reading" size={96} />
        <p className="text-sm leading-relaxed text-mist">
          Three short pieces teach the coach how you write, so its fixes sound like you rather than like a machine.
        </p>
      </aside>
    </div>
  );
}

export function CoachView() {
  const storyId = useStoryId();
  const { data: prompts, error: promptError } = usePrompts();
  const { data: profile, error: profileError, isLoading, mutate } = useStyleProfile(storyId);
  const [retake, setRetake] = useState(false);

  const missing = profileError instanceof ApiError && profileError.status === 404;
  if (profileError && !missing) return <ErrorNote error={profileError} onRetry={() => mutate()} />;
  if (promptError) return <ErrorNote error={promptError} />;
  if (isLoading || !prompts) return <RetroLoader label="Summoning the coach" />;

  if (profile && !retake) {
    return <Profile profile={profile.style_profile} onRetake={() => setRetake(true)} />;
  }
  return (
    <div className="space-y-4">
      {retake && (
        <button type="button" onClick={() => setRetake(false)} className="terminal flex items-center gap-2 text-lg text-mist hover:text-ink">
          <PixelIcon name="chevron" size={10} className="rotate-180" /> keep my current profile
        </button>
      )}
      <Onboarding
        prompts={prompts.prompts}
        onDone={(p) => { mutate({ story_id: storyId, style_profile: p }, { revalidate: false }); setRetake(false); }}
      />
    </div>
  );
}
