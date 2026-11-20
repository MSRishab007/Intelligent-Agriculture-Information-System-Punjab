import { ClipboardCheck, FileUp, MapPinned, MessageSquareText, Sprout } from "lucide-react";
import type { ReactNode } from "react";
import type { PunjabMeta } from "../lib/api";
import { cx } from "../lib/format";

export type View = "punjab" | "ask" | "data" | "evaluation";

export const NAV: { id: View; label: string; short: string; icon: typeof Sprout }[] = [
  { id: "punjab", label: "Punjab", short: "Punjab", icon: MapPinned },
  { id: "ask", label: "Ask", short: "Ask", icon: MessageSquareText },
  { id: "data", label: "Your data", short: "Your data", icon: FileUp },
];
export const VIEWS: View[] = ["punjab", "ask", "data", "evaluation"];
export const TITLES: Record<View, string> = { punjab: "Punjab agriculture", ask: "Ask", data: "Your data", evaluation: "Evaluation" };

export function Shell({ view, onNavigate, meta, children }: {
  view: View; onNavigate: (view: View) => void; meta: PunjabMeta | null; children: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-surface focus:px-4 focus:py-2">
        Skip to content
      </a>

      <header className="sticky top-0 z-30 border-b border-line bg-surface">
        <div className="mx-auto flex h-14 max-w-[76rem] items-center gap-6 px-4 lg:h-16 lg:px-8">
          <button onClick={() => onNavigate("punjab")} className="flex items-center gap-2.5" aria-label="AgriAgent Punjab, home">
            <span className="flex size-9 items-center justify-center rounded-md bg-accent text-accent-ink"><Sprout aria-hidden className="size-5" /></span>
            <span className="font-display text-lg font-semibold text-ink">AgriAgent <span className="font-normal text-muted">Punjab</span></span>
          </button>
          {/* Desktop: primary sections in the bar */}
          <nav aria-label="Sections" className="ml-4 hidden items-center gap-1 lg:flex">
            {NAV.map(({ id, label }) => (
              <button key={id} onClick={() => onNavigate(id)} aria-current={view === id ? "page" : undefined}
                      className={cx("relative flex h-16 items-center px-3 text-sm font-medium transition-colors duration-(--dur-fast)",
                        view === id ? "text-accent" : "text-muted hover:text-ink")}>
                {label}
                {view === id && <span aria-hidden className="absolute inset-x-3 bottom-0 h-0.5 rounded-pill bg-accent" />}
              </button>
            ))}
          </nav>
          {/* Evaluation is a small secondary link on every screen size */}
          <button onClick={() => onNavigate("evaluation")} aria-current={view === "evaluation" ? "page" : undefined}
                  className={cx("ml-auto flex min-h-11 items-center gap-1.5 rounded-md px-2 text-xs font-medium",
                    view === "evaluation" ? "text-accent" : "text-muted hover:text-ink")}>
            <ClipboardCheck aria-hidden className="size-4" />Evaluation
          </button>
        </div>
      </header>

      <main id="main" className="min-w-0 flex-1 px-4 pb-10 pt-6 lg:px-8 lg:pt-10">
        <div className="mx-auto max-w-[76rem]">{children}</div>
      </main>

      <footer className="bg-footer px-4 pb-28 pt-10 text-footer-ink lg:px-8 lg:pb-12">
        <div className="mx-auto grid max-w-[76rem] gap-8 text-sm lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <div>
            <p className="font-display text-base font-semibold text-accent-ink">AgriAgent Punjab</p>
            <span aria-hidden className="mt-3 flex h-1 w-24 gap-0.5 overflow-hidden rounded-pill">
              <span className="flex-1 bg-crop-wheat" /><span className="flex-1 bg-crop-rice" /><span className="flex-1 bg-crop-cotton" /><span className="flex-1 bg-crop-maize" />
            </span>
            <p className="mt-3 max-w-[48ch]">
              A student research project that brings public farm data for Punjab into one place. Figures come from the sources listed here.
              They are not official statistics, and nothing on this site replaces advice from your Krishi Vigyan Kendra or PAU.
            </p>
          </div>
          <div>
            <p className="font-semibold text-accent-ink">Where the numbers come from</p>
            <ul className="mt-2 space-y-2">
              {meta?.sources.map((source) => (
                <li key={source.name}>
                  <a href={source.url} target="_blank" rel="noreferrer" className="font-medium text-footer-link underline-offset-4 hover:underline">{source.name}</a>
                  <span>: {source.covers}.</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </footer>

      {/* Phone: bottom tab bar within thumb reach */}
      <nav aria-label="Sections" className="pb-safe fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface lg:hidden">
        <ul className="grid grid-cols-3">
          {NAV.map(({ id, short, icon: Icon }) => (
            <li key={id}>
              <button onClick={() => onNavigate(id)} aria-current={view === id ? "page" : undefined}
                      className={cx("flex min-h-14 w-full flex-col items-center justify-center gap-1 text-xs font-medium", view === id ? "text-accent" : "text-muted")}>
                <span className={cx("flex h-7 w-14 items-center justify-center rounded-pill transition-colors duration-(--dur-fast)", view === id && "bg-accent-soft")}>
                  <Icon aria-hidden className="size-5" />
                </span>
                {short}
              </button>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
