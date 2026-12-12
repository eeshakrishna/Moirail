"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, type ComponentProps, type ReactNode } from "react";
import { PixelIcon, type IconName } from "./PixelIcon";

/* ── Window: a retro panel with a title bar ─────────────────────────────── */

export function Window({
  title,
  icon,
  actions,
  children,
  className = "",
  bodyClassName = "p-5",
  accent = "lavender",
}: {
  title?: ReactNode;
  icon?: IconName;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  accent?: "lavender" | "cyan" | "gold";
}) {
  const bar = { lavender: "text-lavender", cyan: "text-cyan", gold: "text-gold" }[accent];
  return (
    <section className={`panel px-frame ${className}`}>
      {title !== undefined && (
        <header className="flex items-center gap-3 border-b-2 border-line bg-dusk/80 px-4 py-2.5">
          {icon && <PixelIcon name={icon} size={14} className={bar} />}
          <h2 className={`pixel text-[10px] uppercase ${bar}`}>{title}</h2>
          <span aria-hidden className="ml-1 hidden h-[6px] flex-1 bg-[repeating-linear-gradient(90deg,var(--color-line)_0_2px,transparent_2px_6px)] sm:block" />
          {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

/* ── Buttons ─────────────────────────────────────────────────────────────── */

type Variant = "primary" | "secondary" | "ghost" | "danger";

const VARIANTS: Record<Variant, string> = {
  primary: "px-glow bg-lavender text-void hover:bg-[#b9a2fb]",
  secondary: "px-frame bg-slate text-ink hover:bg-slate-hi [--frame:var(--color-lavender-dim)]",
  ghost: "text-mist hover:text-ink hover:bg-slate/60",
  danger: "px-frame bg-slate text-ember hover:bg-[#4a2238] [--frame:var(--color-ember)]",
};

const SIZES = { sm: "px-3 py-1.5 text-[9px]", md: "px-4 py-2.5 text-[10px]", lg: "px-6 py-3.5 text-xs" };

function buttonClass(variant: Variant, size: keyof typeof SIZES, className: string) {
  return `pixel inline-flex items-center justify-center gap-2 uppercase transition-[background-color,color,transform] duration-150 active:translate-y-px disabled:pointer-events-none disabled:opacity-45 ${VARIANTS[variant]} ${SIZES[size]} ${className}`;
}

export function Button({
  variant = "secondary",
  size = "md",
  icon,
  className = "",
  children,
  ...rest
}: ComponentProps<"button"> & { variant?: Variant; size?: keyof typeof SIZES; icon?: IconName }) {
  return (
    <button className={buttonClass(variant, size, className)} {...rest}>
      {icon && <PixelIcon name={icon} size={size === "lg" ? 14 : 11} />}
      {children}
    </button>
  );
}

export function ButtonLink({
  href,
  variant = "secondary",
  size = "md",
  icon,
  className = "",
  children,
}: {
  href: string;
  variant?: Variant;
  size?: keyof typeof SIZES;
  icon?: IconName;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Link href={href} className={buttonClass(variant, size, className)}>
      {icon && <PixelIcon name={icon} size={size === "lg" ? 14 : 11} />}
      {children}
    </Link>
  );
}

/* ── Small labels ────────────────────────────────────────────────────────── */

export function Tag({
  children,
  tone = "mist",
  className = "",
}: {
  children: ReactNode;
  tone?: "mist" | "lavender" | "cyan" | "gold" | "ember" | "moss";
  className?: string;
}) {
  const tones = {
    mist: "text-mist bg-dusk [--frame:var(--color-line)]",
    lavender: "text-lavender bg-lavender/10 [--frame:var(--color-lavender-dim)]",
    cyan: "text-cyan bg-cyan/10 [--frame:#2a8a99]",
    gold: "text-gold bg-gold/10 [--frame:#8f7438]",
    ember: "text-ember bg-ember/10 [--frame:#9a3a4d]",
    moss: "text-moss bg-moss/10 [--frame:#3f7d57]",
  };
  return (
    <span className={`pixel px-frame inline-flex items-center gap-1.5 whitespace-nowrap px-2 py-1 text-[8px] uppercase ${tones[tone]} ${className}`}>
      {children}
    </span>
  );
}

/** A chunky segmented meter, e.g. for confidence. value in 0..1. */
export function Meter({
  value,
  segments = 10,
  tone = "lavender",
  label,
}: {
  value: number;
  segments?: number;
  tone?: "lavender" | "cyan" | "gold";
  label: string;
}) {
  const filled = Math.round(Math.max(0, Math.min(1, value)) * segments);
  const on = { lavender: "bg-lavender", cyan: "bg-cyan", gold: "bg-gold" }[tone];
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value * 100)}
         className="flex gap-[2px]">
      {Array.from({ length: segments }, (_, i) => (
        <span key={i} className={`h-2.5 w-1.5 ${i < filled ? on : "bg-line/60"}`} />
      ))}
    </div>
  );
}

/* ── Loading ─────────────────────────────────────────────────────────────── */

export function RetroLoader({ label = "Consulting the archive" }: { label?: string }) {
  return (
    <div role="status" className="flex flex-col items-center gap-3 py-10 text-mist">
      <div className="px-frame h-3 w-40 overflow-hidden bg-dusk p-[2px]">
        <div className="loader-stripes h-full w-full" />
      </div>
      <p className="terminal text-xl">
        {label}<span className="cursor-blink">_</span>
      </p>
    </div>
  );
}

export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="px-frame flex items-start gap-3 bg-ember/10 p-4 text-sm text-ink [--frame:#9a3a4d]">
      <PixelIcon name="warn" size={16} className="mt-0.5 text-ember" />
      <p className="flex-1">{msg}</p>
      {onRetry && <Button size="sm" variant="ghost" icon="refresh" onClick={onRetry}>Retry</Button>}
    </div>
  );
}

/* ── Modal (dialogue box) ────────────────────────────────────────────────── */

export function Modal({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus();
    };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-center justify-center bg-void/75 p-4 backdrop-blur-sm"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
          onMouseDown={(e) => e.target === e.currentTarget && onClose()}
        >
          <motion.div
            ref={ref}
            role="dialog"
            aria-modal="true"
            aria-label={title}
            tabIndex={-1}
            className="w-full max-w-md outline-none"
            initial={{ y: 16, scale: 0.97 }} animate={{ y: 0, scale: 1 }} exit={{ y: 8, scale: 0.98 }}
            transition={{ type: "spring", stiffness: 420, damping: 32 }}
          >
            <Window title={title} icon="sparkle" accent="gold" className="bg-dusk">
              {children}
            </Window>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/* ── Page heading ────────────────────────────────────────────────────────── */

export function PageTitle({ kicker, title, children }: { kicker?: string; title: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        {kicker && <p className="pixel mb-3 text-[9px] uppercase text-cyan">{kicker}</p>}
        <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">{title}</h1>
      </div>
      {children && <div className="flex flex-wrap items-center gap-3">{children}</div>}
    </div>
  );
}
