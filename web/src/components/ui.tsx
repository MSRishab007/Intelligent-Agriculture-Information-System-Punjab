import { AlertTriangle, CheckCircle2, CircleDashed, LoaderCircle, type LucideIcon, XCircle } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { cx } from "../lib/format";

export function Card({ children, className, as: Tag = "section", ...rest }: {
  children: ReactNode; className?: string; as?: "section" | "div" | "article" | "aside"; "aria-label"?: string;
}) {
  return (
    <Tag className={cx("rounded-lg border border-line bg-surface shadow-card", className)} {...rest}>
      {children}
    </Tag>
  );
}

/** `icon` is a small tinted chip that colour-codes the card's topic (crop, water, weather, soil). */
export function CardHeader({ title, hint, action, icon }: { title: string; hint?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-5 pt-5 lg:px-6">
      <div className="flex min-w-0 gap-3">
        {icon}
        <div className="min-w-0">
          <h2 className="text-lg font-semibold text-ink">{title}</h2>
          {hint && <p className="mt-1 max-w-prose text-sm text-muted">{hint}</p>}
        </div>
      </div>
      {action}
    </header>
  );
}

export function TopicIcon({ icon: Icon, tone }: { icon: LucideIcon; tone: string }) {
  return (
    <span className={cx("flex size-10 shrink-0 items-center justify-center rounded-md", tone)}>
      <Icon aria-hidden className="size-5" />
    </span>
  );
}

export type Tone = "success" | "warn" | "danger" | "neutral" | "accent";

const toneClass: Record<Tone, string> = {
  success: "bg-success-soft text-success",
  warn: "bg-warn-soft text-warn",
  danger: "bg-danger-soft text-danger",
  neutral: "bg-surface-sunk text-muted",
  accent: "bg-accent-soft text-accent-strong",
};
const toneIcon: Record<Tone, typeof CheckCircle2 | null> = {
  success: CheckCircle2, warn: AlertTriangle, danger: XCircle, neutral: CircleDashed, accent: null,
};

/** Status is never colour alone: every badge carries an icon and a word. */
export function Badge({ tone, children, icon = true }: { tone: Tone; children: ReactNode; icon?: boolean }) {
  const Icon = toneIcon[tone];
  return (
    <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-pill px-2 py-0.5 text-xs font-semibold", toneClass[tone])}>
      {icon && Icon && <Icon aria-hidden className="size-3.5" />}
      {children}
    </span>
  );
}

export function Button({ variant = "primary", className, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "quiet" | "danger";
}) {
  const styles = {
    primary: "bg-accent text-accent-ink hover:bg-accent-strong disabled:bg-line disabled:text-muted",
    quiet: "border border-line-strong bg-surface text-ink hover:bg-surface-sunk disabled:text-muted disabled:border-line",
    danger: "border border-danger bg-surface text-danger hover:bg-danger-soft",
  }[variant];
  return (
    <button
      className={cx(
        "inline-flex min-h-11 items-center justify-center gap-2 rounded-md px-4 text-sm font-semibold",
        "transition-colors duration-(--dur-fast) ease-out active:translate-y-px", styles, className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

export function Spinner({ label }: { label: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm text-muted" role="status">
      <LoaderCircle aria-hidden className="size-4 animate-spin" />
      {label}
    </span>
  );
}

export function Notice({ tone, title, children }: { tone: "warn" | "danger"; title: string; children?: ReactNode }) {
  const Icon = tone === "warn" ? AlertTriangle : XCircle;
  return (
    <div role="alert" className={cx("flex gap-3 rounded-md p-4 text-sm text-ink", tone === "warn" ? "bg-warn-soft" : "bg-danger-soft")}>
      <Icon aria-hidden className={cx("mt-0.5 size-4 shrink-0", tone === "warn" ? "text-warn" : "text-danger")} />
      <div>
        <p className="font-semibold">{title}</p>
        {children && <div className="mt-1">{children}</div>}
      </div>
    </div>
  );
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="tabular mt-1 font-display text-2xl font-semibold text-ink">{value}</dd>
      {sub && <dd className="mt-0.5 text-xs text-muted">{sub}</dd>}
    </div>
  );
}

export function PageTitle({ title, lead }: { title: string; lead: string }) {
  return (
    <div className="mb-6 lg:mb-8">
      <h1 className="text-2xl font-semibold text-ink lg:text-3xl">{title}</h1>
      <p className="mt-2 max-w-[65ch] text-muted">{lead}</p>
    </div>
  );
}
