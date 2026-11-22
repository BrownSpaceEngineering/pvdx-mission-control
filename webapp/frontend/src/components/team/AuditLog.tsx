"use client";

import { useCallback, useEffect } from "react";
import { apiFetch } from "@/lib/api";
import { formatTime } from "@/lib/format";
import type { AuditEntry } from "@/lib/types";
import { usePolling } from "@/lib/usePolling";
import { Card, ErrorText } from "./ui";

export default function AuditLog({ version }: { version: number }) {
  const load = useCallback(() => apiFetch<AuditEntry[]>("/team/audit?limit=50"), []);
  const { data, error, refresh } = usePolling(load, 10000);

  useEffect(() => {
    refresh();
  }, [version, refresh]);

  return (
    <Card title="Audit log">
      <details>
        <summary className="cursor-pointer text-sm text-gray-300">Last 50 actions</summary>
        <ul className="mt-3 flex flex-col gap-1 font-mono text-xs">
          {(data ?? []).map((entry) => (
            <li key={entry.id} className="flex flex-wrap gap-x-3 text-gray-300">
              <span className="text-gray-500">{formatTime(entry.at)}</span>
              <span className="text-[#41afaa]">{entry.actor}</span>
              <span>{entry.action}</span>
              {entry.job_id && <span className="text-gray-500">job {entry.job_id.slice(0, 8)}</span>}
              {Object.keys(entry.detail).length > 0 && (
                <span className="text-gray-500 break-all">{JSON.stringify(entry.detail)}</span>
              )}
            </li>
          ))}
        </ul>
      </details>
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}
