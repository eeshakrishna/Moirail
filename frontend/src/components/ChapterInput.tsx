"use client";

import { AnimatePresence, motion } from "motion/react";
import { useCallback, useId, useRef, useState, type DragEvent } from "react";
import { textToFile } from "@/lib/api";
import { fmtNum } from "@/lib/format";
import { PixelIcon } from "./PixelIcon";
import { Button } from "./ui";

export const MAX_BYTES = 5 * 1024 * 1024;
const OK_EXT = /\.(txt|docx)$/i;

export interface PickedFile {
  file: File;
  error?: string;
}

const naturalSort = (a: File, b: File) =>
  a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: "base" });

function check(file: File): PickedFile {
  if (!OK_EXT.test(file.name)) return { file, error: "Only .txt and .docx files" };
  if (file.size > MAX_BYTES) return { file, error: "Larger than 5 MB" };
  if (file.size === 0) return { file, error: "Empty file" };
  return { file };
}

const kb = (n: number) => (n < 1024 ? `${n} B` : `${fmtNum(Math.round(n / 1024))} KB`);

/**
 * The spellbook: drop or choose files on the left page, paste text on the
 * right. Pasted text becomes a .txt file, so everything uploads one way.
 */
export function ChapterInput({
  files,
  onChange,
  multiple = true,
  disabled = false,
}: {
  files: PickedFile[];
  onChange: (files: PickedFile[]) => void;
  multiple?: boolean;
  disabled?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [paste, setPaste] = useState("");
  const [pasteName, setPasteName] = useState("");
  const pasteId = useId();
  const nameId = useId();

  const add = useCallback(
    (list: FileList | File[]) => {
      const incoming = Array.from(list).sort(naturalSort).map(check);
      onChange(multiple ? [...files, ...incoming] : incoming.slice(0, 1));
    },
    [files, multiple, onChange],
  );

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (!disabled && e.dataTransfer.files.length) add(e.dataTransfer.files);
  };

  const addPaste = () => {
    const name = pasteName.trim() || `Pasted chapter ${files.length + 1}`;
    add([textToFile(paste, name)]);
    setPaste("");
    setPasteName("");
  };

  const words = paste.trim() ? paste.trim().split(/\s+/).length : 0;

  return (
    <div className="space-y-5">
      {/* the open book */}
      <div className="relative grid gap-0 md:grid-cols-2">
        <span aria-hidden className="absolute inset-y-3 left-1/2 hidden w-[4px] -translate-x-1/2 bg-[repeating-linear-gradient(to_bottom,var(--color-line)_0_4px,transparent_4px_8px)] md:block" />

        {/* left page: drop zone */}
        <div
          onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={onDrop}
          className={`px-frame relative flex min-h-64 flex-col items-center justify-center gap-4 p-6 text-center transition-colors md:mr-3 ${
            over ? "bg-lavender/15 [--frame:var(--color-lavender)]" : "bg-dusk/70"
          }`}
        >
          <motion.div animate={over ? { y: -4, scale: 1.08 } : { y: 0, scale: 1 }} className={over ? "text-lavender" : "text-fog"}>
            <PixelIcon name="upload" size={36} />
          </motion.div>
          <div>
            <p className="pixel mb-2 text-[10px] uppercase text-ink">{over ? "Release to add" : "Drop manuscripts here"}</p>
            <p className="text-sm text-mist">
              .txt or .docx, up to 5 MB each.
              {multiple && " Several files become chapters, in name order."}
            </p>
          </div>
          <Button type="button" size="sm" disabled={disabled} onClick={() => inputRef.current?.click()}>
            Choose files
          </Button>
          <input
            ref={inputRef}
            type="file"
            accept=".txt,.docx,text/plain,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            multiple={multiple}
            className="sr-only"
            tabIndex={-1}
            onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }}
          />
        </div>

        {/* right page: paste */}
        <div className="px-frame flex min-h-64 flex-col gap-3 bg-dusk/70 p-5 md:ml-3">
          <label htmlFor={pasteId} className="pixel text-[10px] uppercase text-ink">Or paste text</label>
          <textarea
            id={pasteId}
            value={paste}
            disabled={disabled}
            onChange={(e) => setPaste(e.target.value)}
            placeholder="The tower bell rang thirteen times the night Maren left the archive…"
            className="min-h-32 flex-1 resize-y bg-void/70 p-3 font-sans text-[15px] leading-relaxed text-ink placeholder:text-fog/70 focus:outline-none focus-visible:outline-2 focus-visible:outline-cyan"
          />
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor={nameId} className="sr-only">Chapter name</label>
            <input
              id={nameId}
              value={pasteName}
              disabled={disabled}
              onChange={(e) => setPasteName(e.target.value)}
              placeholder="Chapter name (optional)"
              className="min-w-0 flex-1 bg-void/70 px-3 py-2 text-sm text-ink placeholder:text-fog/70 focus:outline-none focus-visible:outline-2 focus-visible:outline-cyan"
            />
            <Button type="button" size="sm" icon="plus" disabled={disabled || !paste.trim()} onClick={addPaste}>
              Add{words ? ` · ${fmtNum(words)} words` : ""}
            </Button>
          </div>
        </div>
      </div>

      {/* what's been gathered */}
      <AnimatePresence initial={false}>
        {files.length > 0 && (
          <motion.ol
            initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
            className="space-y-2"
            aria-label="Chapters to upload"
          >
            {files.map((f, i) => (
              <motion.li
                key={`${f.file.name}-${i}`}
                layout
                initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }}
                className={`flex items-center gap-3 px-4 py-2.5 ${f.error ? "bg-ember/10" : "bg-slate/70"}`}
              >
                <span className="pixel w-14 text-[9px] text-gold">{multiple ? `CH ${i + 1}` : "FILE"}</span>
                <PixelIcon name="pages" size={14} className={f.error ? "text-ember" : "text-lavender"} />
                <span className="min-w-0 flex-1 truncate text-sm text-ink">{f.file.name}</span>
                {f.error
                  ? <span className="text-sm text-ember">{f.error}</span>
                  : <span className="terminal text-lg text-fog">{kb(f.file.size)}</span>}
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onChange(files.filter((_, j) => j !== i))}
                  className="p-1 text-fog hover:text-ember disabled:opacity-40"
                  aria-label={`Remove ${f.file.name}`}
                >
                  <PixelIcon name="cross" size={11} />
                </button>
              </motion.li>
            ))}
          </motion.ol>
        )}
      </AnimatePresence>
    </div>
  );
}
