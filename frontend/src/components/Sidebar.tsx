"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useStories } from "@/lib/hooks";
import { PixelIcon, type IconName } from "./PixelIcon";
import { StatusDot } from "./StoryStatus";

function NavItem({ href, icon, children, active }: { href: string; icon: IconName; children: string; active: boolean }) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={`group flex items-center gap-3 px-3 py-2.5 transition-colors ${
        active ? "bg-slate text-ink" : "text-mist hover:bg-slate/50 hover:text-ink"
      }`}
    >
      <span className={`pixel text-[10px] ${active ? "text-gold" : "text-transparent group-hover:text-line"}`}>▶</span>
      <PixelIcon name={icon} size={14} className={active ? "text-lavender" : ""} />
      <span className="pixel text-[9px] uppercase">{children}</span>
    </Link>
  );
}

export function Logo() {
  return (
    <Link href="/" className="block" aria-label="Moirail, home">
      <span className="pixel block bg-gradient-to-r from-lavender to-cyan bg-clip-text text-[15px] text-transparent">
        MOIRAIL
      </span>
      <span className="terminal mt-1 block text-base text-fog">holds the thread of your world</span>
    </Link>
  );
}

export function Sidebar() {
  const path = usePathname();
  const { data: stories } = useStories();
  const recent = (stories ?? []).slice(0, 6);

  return (
    <aside className="panel sticky top-0 hidden h-dvh w-64 shrink-0 flex-col border-r-2 border-line lg:flex">
      <div className="border-b-2 border-line px-5 py-6">
        <Logo />
      </div>

      <nav aria-label="Main" className="flex flex-col gap-1 p-3">
        <NavItem href="/" icon="archive" active={path === "/"}>Archive</NavItem>
        <NavItem href="/new" icon="quill" active={path === "/new"}>New investigation</NavItem>
      </nav>

      <div className="mt-2 flex-1 overflow-y-auto px-3">
        <p className="pixel px-3 pb-2 pt-3 text-[8px] uppercase text-fog">Recent cases</p>
        {recent.length === 0 && <p className="terminal px-3 text-lg text-fog">No cases yet.</p>}
        <ul className="flex flex-col gap-0.5">
          {recent.map((s) => {
            const active = path.startsWith(`/stories/${s.id}`);
            return (
              <li key={s.id}>
                <Link
                  href={`/stories/${s.id}`}
                  aria-current={active ? "page" : undefined}
                  className={`flex items-center gap-2.5 px-3 py-2 text-sm transition-colors ${
                    active ? "bg-slate text-ink" : "text-mist hover:bg-slate/50 hover:text-ink"
                  }`}
                >
                  <StatusDot story={s} />
                  <span className="truncate">{s.title}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </div>

      <p className="terminal border-t-2 border-line px-5 py-3 text-base text-fog">
        <span className="text-moss">●</span> archive v0.4
      </p>
    </aside>
  );
}

export function MobileBar() {
  return (
    <header className="panel sticky top-0 z-30 flex items-center justify-between border-b-2 border-line px-4 py-3 lg:hidden">
      <Logo />
      <nav aria-label="Main" className="flex gap-2">
        <Link href="/" className="p-2 text-mist hover:text-ink" aria-label="Archive"><PixelIcon name="archive" /></Link>
        <Link href="/new" className="p-2 text-lavender hover:text-ink" aria-label="New investigation"><PixelIcon name="plus" /></Link>
      </nav>
    </header>
  );
}
