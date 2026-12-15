"use client";

import clsx from "clsx";
import Link from "next/link";
import type { ReactNode } from "react";
import { SURFACE_COLOR, pct } from "@/lib/api";

export function Panel({
  title,
  subtitle,
  right,
  children,
  className,
  pad = true,
}: {
  title?: ReactNode;
  subtitle?: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  pad?: boolean;
}) {
  return (
    <section className={clsx("panel fade-in", className)}>
      {(title || right) && (
        <header className="flex items-start justify-between gap-4 px-5 pt-4 pb-3">
          <div>
            {title && <h2 className="text-[13px] font-semibold tracking-wide text-ink-100">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-[12px] text-ink-400">{subtitle}</p>}
          </div>
          {right}
        </header>
      )}
      <div className={clsx(pad && "px-5 pb-5", !title && pad && "pt-5")}>{children}</div>
    </section>
  );
}

export function PageHeader({ kicker, title, desc, right }: { kicker: string; title: string; desc?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <div className="label text-ball">{kicker}</div>
        <h1 className="mt-1 text-[26px] font-semibold tracking-tight text-white">{title}</h1>
        {desc && <p className="mt-1 max-w-3xl text-[13.5px] leading-relaxed text-ink-300">{desc}</p>}
      </div>
      {right}
    </div>
  );
}

export function Stat({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: "ball" | "up" | "down" | "cyan";
}) {
  return (
    <div className="panel px-4 py-3.5">
      <div className="label">{label}</div>
      <div
        className={clsx(
          "num mt-1.5 text-[24px] font-semibold leading-none",
          tone === "ball" && "text-ball",
          tone === "up" && "text-up",
          tone === "down" && "text-down",
          tone === "cyan" && "text-cyan",
          !tone && "text-white",
        )}
      >
        {value}
      </div>
      {sub && <div className="mt-1.5 text-[11.5px] text-ink-400">{sub}</div>}
    </div>
  );
}

export function Badge({ children, tone = "muted", className }: { children: ReactNode; tone?: string; className?: string }) {
  const tones: Record<string, string> = {
    muted: "bg-ink-800 text-ink-300 border-ink-700",
    ball: "bg-ball/10 text-ball border-ball/30",
    up: "bg-up/10 text-up border-up/30",
    down: "bg-down/10 text-down border-down/30",
    warn: "bg-warn/10 text-warn border-warn/30",
    cyan: "bg-cyan/10 text-cyan border-cyan/30",
    violet: "bg-violet/10 text-violet border-violet/30",
  };
  return (
    <span className={clsx("inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10.5px] font-semibold uppercase tracking-wider", tones[tone], className)}>
      {children}
    </span>
  );
}

export function ConfidenceBadge({ c }: { c?: string | null }) {
  if (!c) return null;
  const tone = c === "high" ? "up" : c === "low" ? "warn" : "cyan";
  return <Badge tone={tone}>{c} conf.</Badge>;
}

export function SurfaceDot({ s }: { s?: string | null }) {
  if (!s) return null;
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-ink-300">
      <span className="h-2 w-2 rounded-full" style={{ background: SURFACE_COLOR[s] ?? "#888" }} />
      {s}
    </span>
  );
}

export function ProbBar({ p, left, right, height = 8, showPct = true }: { p: number; left?: ReactNode; right?: ReactNode; height?: number; showPct?: boolean }) {
  const a = Math.max(0, Math.min(1, p));
  const fav = a >= 0.5;
  return (
    <div>
      {(left || right) && (
        <div className="mb-1.5 flex items-baseline justify-between gap-3 text-[13px]">
          <span className={clsx("truncate", fav ? "font-semibold text-white" : "text-ink-300")}>{left}</span>
          <span className={clsx("truncate text-right", !fav ? "font-semibold text-white" : "text-ink-300")}>{right}</span>
        </div>
      )}
      <div className="relative flex overflow-hidden rounded-full bg-ink-800" style={{ height }}>
        <div className="transition-all duration-700" style={{ width: `${a * 100}%`, background: fav ? "var(--color-ball)" : "var(--color-ink-500)" }} />
        <div className="transition-all duration-700" style={{ width: `${(1 - a) * 100}%`, background: !fav ? "var(--color-ball)" : "var(--color-ink-500)" }} />
        <div className="absolute inset-y-0 left-1/2 w-px bg-ink-950/70" />
      </div>
      {showPct && (
        <div className="num mt-1 flex justify-between text-[12px]">
          <span className={fav ? "text-ball" : "text-ink-400"}>{pct(a)}</span>
          <span className={!fav ? "text-ball" : "text-ink-400"}>{pct(1 - a)}</span>
        </div>
      )}
    </div>
  );
}

export function Skeleton({ h = 120, className }: { h?: number; className?: string }) {
  return <div className={clsx("shimmer rounded-xl", className)} style={{ height: h }} />;
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="panel border-down/40 px-5 py-4 text-[13px] text-down">
      <div className="label text-down">Could not load</div>
      <div className="mt-1 text-ink-200">{error}</div>
      <div className="mt-1 text-ink-400">Is the API running? (`ace serve`)</div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-ink-700 px-5 py-8 text-center">
      <div className="text-[14px] font-medium text-ink-200">{title}</div>
      {children && <div className="mx-auto mt-1.5 max-w-xl text-[12.5px] leading-relaxed text-ink-400">{children}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: string }[] }) {
  return (
    <div className="inline-flex rounded-lg border border-ink-700 bg-ink-900 p-0.5">
      {items.map((it) => (
        <button
          key={it.value}
          onClick={() => onChange(it.value)}
          className={clsx(
            "rounded-md px-3 py-1.5 text-[12px] font-medium transition-colors",
            value === it.value ? "bg-ink-700 text-white" : "text-ink-400 hover:text-ink-200",
          )}
        >
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function PlayerLink({ id, name }: { id?: number | null; name?: string | null }) {
  if (!id) return <span>{name ?? "—"}</span>;
  return (
    <Link href={`/players/${id}`} className="hover:text-ball hover:underline decoration-ball/40 underline-offset-2">
      {name}
    </Link>
  );
}

export function KV({ k, v }: { k: ReactNode; v: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-ink-800 py-1.5 text-[13px] last:border-0">
      <span className="text-ink-400">{k}</span>
      <span className="num text-ink-100">{v}</span>
    </div>
  );
}

export function Select({ value, onChange, options, className }: { value: string; onChange: (v: string) => void; options: { value: string; label: string }[]; className?: string }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={clsx("rounded-lg border border-ink-700 bg-ink-900 px-2.5 py-1.5 text-[12.5px] text-ink-100 outline-none focus:border-ball/50", className)}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}
