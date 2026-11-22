import type { Job, JobState } from "@/lib/types";

export function formatTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function timeAgo(iso: string | null, now: number = Date.now()): string {
  if (!iso) return "never";
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  return `${Math.floor(seconds / 3600)}h ago`;
}

export const STATE_LABELS: Record<JobState, string> = {
  pending_review: "Waiting for review",
  rejected: "Rejected",
  queued: "Queued",
  sending: "Sending",
  delivered: "Delivered",
  transmitted: "Transmitted, not confirmed",
  failed: "Failed",
  cancelled: "Cancelled",
  expired: "Expired",
};

export const STATE_STYLES: Record<JobState, string> = {
  pending_review: "bg-yellow-900/50 text-yellow-200",
  rejected: "bg-gray-700/60 text-gray-300",
  queued: "bg-blue-900/60 text-blue-200",
  sending: "bg-teal-900/60 text-teal-200",
  delivered: "bg-green-900/60 text-green-200",
  transmitted: "bg-emerald-900/40 text-emerald-200",
  failed: "bg-red-900/60 text-red-200",
  cancelled: "bg-gray-700/60 text-gray-300",
  expired: "bg-gray-700/60 text-gray-300",
};

export function jobTitle(job: Job): string {
  if (job.kind === "image") return job.submitted_by === "public" ? "Student image" : "Display image";
  return job.command_label ?? job.command ?? "Command";
}

export function argsSummary(args: Record<string, unknown> | null): string {
  if (!args) return "";
  return Object.entries(args)
    .map(([key, value]) => `${key}=${String(value)}`)
    .join(", ");
}
