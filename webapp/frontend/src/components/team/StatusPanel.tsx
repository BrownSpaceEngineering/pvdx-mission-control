"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, postJson } from "@/lib/api";
import { formatTime, jobTitle, timeAgo } from "@/lib/format";
import type { Overview } from "@/lib/types";
import { usePolling } from "@/lib/usePolling";
import { Button, Card, ErrorText, StateBadge } from "./ui";

export default function StatusPanel({ version, onChange }: { version: number; onChange: () => void }) {
  const load = useCallback(() => apiFetch<Overview>("/team/overview"), []);
  const { data, error, refresh } = usePolling(load, 2000);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    refresh();
  }, [version, refresh]);

  const act = async (path: string) => {
    setBusy(true);
    setActionError("");
    try {
      await postJson(path);
      await refresh();
      onChange();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!data) {
    return (
      <Card title="Link status">
        {error ? <ErrorText>{error}</ErrorText> : <p className="text-gray-400">Loading…</p>}
      </Card>
    );
  }

  const station = data.ground_station;
  const isMock = station.info?.station === "mock";
  const pass = data.pass;
  const flight = data.in_flight;
  const counts = data.counts;

  return (
    <Card title="Link status">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="bg-[#0f1c35] rounded-xl p-4">
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Ground station</p>
          <p className="flex items-center gap-2 text-lg font-semibold">
            <span className={`w-3 h-3 rounded-full ${station.online ? "bg-green-400" : "bg-red-500"}`} aria-hidden />
            {station.online ? (isMock ? "Online (mock)" : "Online") : "Offline"}
          </p>
          <p className="text-sm text-gray-400 mt-1">
            {station.error ?? `Last heartbeat ${timeAgo(station.last_seen)}`}
          </p>
        </div>

        <div className="bg-[#0f1c35] rounded-xl p-4">
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Pass</p>
          {pass ? (
            <>
              <p className="text-lg font-semibold text-green-300">Active</p>
              <p className="text-sm text-gray-400 mt-1">
                Started by {pass.started_by}, ends by {formatTime(pass.ends_at)}
              </p>
              <p className="text-sm text-gray-400">
                {pass.bytes_sent.toLocaleString()} bytes sent
                {pass.byte_budget ? ` of ${pass.byte_budget.toLocaleString()}` : ""}
              </p>
              <Button tone="danger" className="mt-3" disabled={busy} onClick={() => act("/team/pass/end")}>
                End pass
              </Button>
            </>
          ) : (
            <>
              <p className="text-lg font-semibold">No pass</p>
              <p className="text-sm text-gray-400 mt-1">
                Jobs only go out during a pass, while the ground station is online. A pass ends by
                itself after {data.limits.pass_max_minutes} minutes.
              </p>
              <Button tone="primary" className="mt-3" disabled={busy} onClick={() => act("/team/pass/start")}>
                Start pass
              </Button>
            </>
          )}
        </div>

        <div className="bg-[#0f1c35] rounded-xl p-4">
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Sending now</p>
          {flight ? (
            <>
              <p className="font-semibold">{jobTitle(flight)}</p>
              <div className="mt-2"><StateBadge state={flight.state} stalled={flight.stalled} /></div>
              <div className="mt-3 h-2 bg-[#2f3f60] rounded-full overflow-hidden" aria-label="Progress">
                <div
                  className="h-full bg-[#41afaa] transition-all"
                  style={{ width: `${flight.size ? Math.round((100 * flight.bytes_done) / flight.size) : 0}%` }}
                />
              </div>
              <p className="text-xs text-gray-400 mt-1">
                {flight.bytes_done.toLocaleString()} of {flight.size.toLocaleString()} bytes, attempt {flight.attempt}
              </p>
            </>
          ) : (
            <p className="text-gray-400">Nothing</p>
          )}
        </div>
      </div>

      <p className="text-sm text-gray-400 mt-4">
        Waiting for review: {counts.pending_review ?? 0} · Queued: {counts.queued ?? 0} · Failed: {counts.failed ?? 0}
      </p>
      <div className="mt-2">
        <ErrorText>{actionError || error}</ErrorText>
      </div>
    </Card>
  );
}
