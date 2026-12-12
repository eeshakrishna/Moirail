"use client";

import { useRouter } from "next/navigation";
import { useId, useState, type FormEvent } from "react";
import { useSWRConfig } from "swr";
import { ChapterInput, type PickedFile } from "@/components/ChapterInput";
import { Button, ErrorNote, PageTitle, Window } from "@/components/ui";
import { Wizard } from "@/components/wizard/Wizard";
import { api } from "@/lib/api";

const titleFrom = (name: string) =>
  name.replace(/\.(txt|docx)$/i, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();

export function NewInvestigation() {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const titleId = useId();
  const [title, setTitle] = useState("");
  const [files, setFiles] = useState<PickedFile[]>([]);
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  const valid = files.filter((f) => !f.error);
  const effectiveTitle = title.trim() || (valid[0] ? titleFrom(valid[0].file.name) : "");
  const canSubmit = valid.length > 0 && valid.length === files.length && !!effectiveTitle && !sending;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;
    setError(null);
    let storyId: number | null = null;
    try {
      setSending("Opening a case file");
      const story = await api.createStory(effectiveTitle);
      storyId = story.id;
      for (const [i, f] of valid.entries()) {
        setSending(`Sending chapter ${i + 1} of ${valid.length}`);
        await api.uploadChapter(story.id, f.file);
      }
      await mutate("/stories");
      router.push(`/stories/${story.id}/analysis`);
    } catch (err) {
      setError(err);
      setSending(null);
      // the story exists; whatever arrived is being processed, so show it
      if (storyId !== null) await mutate("/stories");
    }
  }

  return (
    <form onSubmit={submit} className="space-y-8">
      <PageTitle kicker="New investigation" title="What shall we read?">
        <span className="terminal text-xl text-fog">Each file becomes a chapter.</span>
      </PageTitle>

      <Window title="The manuscript" icon="journal">
        <div className="mb-6 max-w-xl">
          <label htmlFor={titleId} className="pixel mb-2 block text-[9px] uppercase text-mist">Story title</label>
          <input
            id={titleId}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            disabled={!!sending}
            placeholder={valid[0] ? titleFrom(valid[0].file.name) : "e.g. The Ember Accord"}
            className="px-frame w-full bg-void/70 px-4 py-3 text-lg text-ink placeholder:text-fog/70 focus:outline-none focus-visible:[--frame:var(--color-cyan)]"
          />
        </div>
        <ChapterInput files={files} onChange={setFiles} disabled={!!sending} />
      </Window>

      {error !== null && <ErrorNote error={error} />}

      <div className="flex flex-wrap items-center justify-end gap-5">
        {sending ? (
          <div className="flex items-center gap-4" role="status">
            <Wizard pose="casting" size={56} />
            <p className="terminal text-2xl text-cyan">{sending}<span className="cursor-blink">_</span></p>
          </div>
        ) : (
          <p className="text-sm text-mist">
            {valid.length === 0
              ? "Add at least one chapter to begin."
              : `${valid.length} chapter${valid.length === 1 ? "" : "s"} ready.`}
          </p>
        )}
        <Button type="submit" variant="primary" size="lg" icon="sparkle" disabled={!canSubmit}>
          Begin investigation
        </Button>
      </div>
    </form>
  );
}
