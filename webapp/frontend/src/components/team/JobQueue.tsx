"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, postJson } from "@/lib/api";
import { argsSummary, formatTime, jobTitle } from "@/lib/format";
import type { Job } from "@/lib/types";
import { usePolling } from "@/lib/usePolling";
import { Button, Card, ErrorText, StateBadge } from "./ui";

const CANCELLABLE = new Set(["pending_review", "queued", "failed"]);

export default function JobQueue({ version, onChange }: { version: number; onChange: () => void }) {
  const [filter, setFilter] = useState<"active" | "all">("active");
  const load = useCallback(
    () => apiFetch<Job[]>(`/team/jobs?${filter === "active" ? "state=queued,sending,failed&" : ""}limit=50`),
    [filter],
  );
  const { data, error, refresh } = usePolling(load, 3000);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    refresh();
  }, [version, filter, refresh]);

  const act = async (id: string, action: "cancel" | "retry") => {
    setBusyId(id);
    setActionError("");
    try {
      await postJson(`/team/jobs/${id}/${action}`);
      onChange();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyId(null);
    }
  };

  const tab = (value: "active" | "all", label: string) => (
    <button
      type="button"
      onClick={() => setFilter(value)}
      aria-pressed={filter === value}
      className={`text-sm px-3 py-1 rounded ${filter === value ? "bg-[#41afaa] text-white" : "bg-[#0f1c35] text-gray-300"}`}
    >
      {label}
    </button>
  );

  const items = data ?? [];
  return (
    <Card title="Uplink queue" actions={<div className="flex gap-2">{tab("active", "Active")}{tab("all", "All recent")}</div>}>
      <p className="text-sm text-gray-400 mb-4">
        One job goes out at a time: team commands first, then images, oldest first. Commands show as
        &ldquo;transmitted&rdquo; because the command link has no acknowledgement.
      </p>
      {items.length === 0 && !error && <p className="text-gray-400">Nothing here.</p>}
      <ul className="flex flex-col divide-y divide-[#2f3f60]">
        {items.map((job) => (
          <li key={job.id} className="py-3 flex flex-col gap-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">{jobTitle(job)}</span>
                <StateBadge state={job.state} stalled={job.stalled} />
              </div>
              <div className="flex gap-2">
                {job.state === "failed" && (
                  <Button tone="primary" disabled={busyId === job.id} onClick={() => act(job.id, "retry")}>
                    Retry
                  </Button>
                )}
                {CANCELLABLE.has(job.state) && (
                  <Button disabled={busyId === job.id} onClick={() => act(job.id, "cancel")}>
                    Cancel
                  </Button>
                )}
              </div>
            </div>
            {job.args && <p className="text-xs text-gray-400 font-mono break-all">{argsSummary(job.args)}</p>}
            <p className="text-xs text-gray-500">
              Created {formatTime(job.created_at)} by {job.submitted_by}
              {job.attempt > 0 && ` · attempt ${job.attempt}`}
              {job.state === "sending" && ` · ${job.bytes_done.toLocaleString()} of ${job.size.toLocaleString()} bytes`}
              {job.expires_at && !["delivered", "transmitted", "rejected", "cancelled", "expired"].includes(job.state) &&
                ` · expires ${formatTime(job.expires_at)}`}
            </p>
            {job.error && <p className="text-xs text-red-300">{job.error}</p>}
          </li>
        ))}
      </ul>
      <div className="mt-3">
        <ErrorText>{actionError || error}</ErrorText>
      </div>
    </Card>
  );
}
