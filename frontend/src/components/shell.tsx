"use client";

import clsx from "clsx";
import { Activity, BarChart3, FlaskConical, Gauge, LineChart, Microscope, Trophy, Users } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, fmtDate } from "@/lib/api";

const NAV = [
  { href: "/", label: "Command Center", icon: Gauge },
  { href: "/matches", label: "Match Predictions", icon: Activity },
  { href: "/players", label: "Player Intelligence", icon: Users },
  { href: "/tournaments", label: "Tournament Center", icon: Trophy },
  { href: "/lab", label: "Model Lab", icon: FlaskConical },
  { href: "/tracker", label: "Prediction Tracker", icon: LineChart },
  { href: "/research", label: "Research Center", icon: Microscope },
];

type Meta = { data: { tour: string; last_match: string; matches: number }[]; champions: { tour: string; id: number }[] };

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [now, setNow] = useState<string>("");
  useEffect(() => {
    api<Meta>("/meta").then(setMeta).catch(() => setMeta(null));
    const t = setInterval(() => setNow(new Date().toUTCString().slice(17, 25)), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-[232px] shrink-0 flex-col border-r border-ink-800 bg-ink-950/80 backdrop-blur lg:flex">
        <Link href="/" className="flex items-center gap-2.5 px-5 pt-6 pb-7">
          <div className="relative h-8 w-8 rounded-full bg-ball shadow-[0_0_24px_-4px_rgba(212,242,74,0.6)]">
            <div className="absolute inset-0 rounded-full border-2 border-white/70 [clip-path:ellipse(30%_60%_at_0%_50%)]" />
            <div className="absolute inset-0 rounded-full border-2 border-white/70 [clip-path:ellipse(30%_60%_at_100%_50%)]" />
          </div>
          <div>
            <div className="text-[14px] font-bold tracking-[0.18em] text-white">ACE</div>
            <div className="-mt-0.5 text-[9.5px] font-semibold tracking-[0.3em] text-ink-400">INTELLIGENCE</div>
          </div>
        </Link>
        <nav className="flex flex-col gap-0.5 px-3">
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = href === "/" ? path === "/" : path.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                className={clsx(
                  "group flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] transition-colors",
                  active ? "bg-ink-800 text-white" : "text-ink-400 hover:bg-ink-900 hover:text-ink-100",
                )}
              >
                <Icon size={16} className={active ? "text-ball" : "text-ink-500 group-hover:text-ink-300"} />
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="mt-auto space-y-3 px-5 pb-6">
          <div className="rounded-lg border border-ink-800 bg-ink-900/70 p-3">
            <div className="label mb-2 flex items-center gap-1.5">
              <BarChart3 size={11} /> Data as of
            </div>
            {meta?.data?.map((d) => (
              <div key={d.tour} className="num flex justify-between text-[11.5px] text-ink-300">
                <span className="uppercase text-ink-500">{d.tour}</span>
                {fmtDate(d.last_match)}
              </div>
            )) ?? <div className="text-[11px] text-ink-500">—</div>}
          </div>
          <p className="text-[10.5px] leading-snug text-ink-500">
            Research &amp; forecasting only. No wagering. Data: J. Sackmann (CC BY-NC-SA), HF odds dataset (CC BY), ESPN.
          </p>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <div className="sticky top-0 z-20 flex h-11 items-center justify-between border-b border-ink-800 bg-ink-950/85 px-6 backdrop-blur">
          <div className="flex items-center gap-2 overflow-x-auto lg:hidden">
            {NAV.map(({ href, label }) => (
              <Link key={href} href={href} className={clsx("whitespace-nowrap rounded px-2 py-1 text-[12px]", path === href ? "bg-ink-800 text-white" : "text-ink-400")}>
                {label.split(" ")[0]}
              </Link>
            ))}
          </div>
          <div className="hidden items-center gap-2 text-[11.5px] text-ink-400 lg:flex">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-up opacity-50" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-up" />
            </span>
            Engine online
            {meta?.champions?.length ? (
              <span className="text-ink-500">· champion models {meta.champions.map((c) => `${c.tour.toUpperCase()} v${c.id}`).join(" / ")}</span>
            ) : null}
          </div>
          <div className="num text-[11.5px] text-ink-400">{now} UTC</div>
        </div>
        <main className="mx-auto max-w-[1480px] px-6 py-7">{children}</main>
      </div>
    </div>
  );
}
