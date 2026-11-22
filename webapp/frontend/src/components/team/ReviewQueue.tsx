"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, apiUrl, postJson } from "@/lib/api";
import { DISPLAY_HEIGHT, DISPLAY_WIDTH } from "@/lib/display";
import { formatTime } from "@/lib/format";
import type { Job } from "@/lib/types";
import { usePolling } from "@/lib/usePolling";
import { Button, Card, ErrorText } from "./ui";

export default function ReviewQueue({ version, onChange }: { version: number; onChange: () => void }) {
  const load = useCallback(() => apiFetch<Job[]>("/team/jobs?state=pending_review&kind=image&limit=50"), []);
  const { data, error, refresh } = usePolling(load, 4000);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    refresh();
  }, [version, refresh]);

  const review = async (id: string, action: "approve" | "reject") => {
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

  const items = data ?? [];
  return (
    <Card title={`Images to review (${items.length})`}>
      <p className="text-sm text-gray-400 mb-4">
        Student drawings, shown in PVDX&apos;s 16 shades of grey. Approved images queue for the next pass,
        after any team commands.
      </p>
      {items.length === 0 && !error && <p className="text-gray-400">Nothing waiting for review.</p>}
      <ul className="flex flex-col gap-4">
        {items.map((job) => (
          <li key={job.id} className="bg-[#0f1c35] rounded-xl p-3">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={apiUrl(`/team/jobs/${job.id}/image.png`)}
              alt="Student drawing waiting for review"
              width={DISPLAY_WIDTH}
              height={DISPLAY_HEIGHT}
              className="w-full h-auto rounded bg-black"
              style={{ imageRendering: "pixelated" }}
            />
            <div className="flex flex-wrap items-center justify-between gap-2 mt-3">
              <span className="text-xs text-gray-400">Submitted {formatTime(job.created_at)}</span>
              <div className="flex gap-2">
                <Button tone="primary" disabled={busyId === job.id} onClick={() => review(job.id, "approve")}>
                  Approve
                </Button>
                <Button tone="danger" disabled={busyId === job.id} onClick={() => review(job.id, "reject")}>
                  Reject
                </Button>
              </div>
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-3">
        <ErrorText>{actionError || error}</ErrorText>
      </div>
    </Card>
  );
}
