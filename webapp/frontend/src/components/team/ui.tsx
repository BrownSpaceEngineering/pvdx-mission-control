import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { JobState } from "@/lib/types";
import { STATE_LABELS, STATE_STYLES } from "@/lib/format";

export function Card({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="bg-[#1a2d4a] rounded-2xl p-5 shadow-lg">
      <div className="flex items-center justify-between gap-3 mb-4">
        <h2 className="text-xl font-semibold">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

export function StateBadge({ state, stalled = false }: { state: JobState; stalled?: boolean }) {
  if (stalled) {
    return <span className="text-xs px-2 py-1 rounded-full bg-orange-900/60 text-orange-200">No update from ground station</span>;
  }
  return <span className={`text-xs px-2 py-1 rounded-full whitespace-nowrap ${STATE_STYLES[state]}`}>{STATE_LABELS[state]}</span>;
}

type ButtonTone = "primary" | "neutral" | "danger";

const TONES: Record<ButtonTone, string> = {
  primary: "bg-[#41afaa] hover:bg-[#359e9a]",
  neutral: "bg-[#2f3f60] hover:bg-[#3a4d74]",
  danger: "bg-red-700 hover:bg-red-600",
};

export function Button({
  tone = "neutral",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: ButtonTone }) {
  return (
    <button
      type="button"
      {...props}
      className={`${TONES[tone]} disabled:opacity-50 disabled:cursor-not-allowed rounded px-3 py-1.5 text-sm font-semibold transition-colors ${className}`}
    />
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return <p className="text-sm text-red-300" role="alert">{children}</p>;
}

export const inputClass = "bg-[#0f1c35] border border-[#2f3f60] rounded px-3 py-2 text-white w-full";
