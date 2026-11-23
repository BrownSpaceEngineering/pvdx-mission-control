"use client";

import { useCallback } from "react";
import { apiFetch, apiUrl } from "@/lib/api";
import { formatTime } from "@/lib/format";
import type { Downlink } from "@/lib/types";
import { usePolling } from "@/lib/usePolling";
import { Card, ErrorText } from "./ui";

const KIND_LABELS: Record<string, string> = { picture: "Picture", iv_curve: "IV curve", file: "File" };

export default function DownlinkGallery() {
  const load = useCallback(() => apiFetch<Downlink[]>("/team/downlinks?limit=24"), []);
  const { data, error } = usePolling(load, 5000);
  const items = data ?? [];

  return (
    <Card title="Received from PVDX">
      {items.length === 0 && !error && (
        <p className="text-gray-400">None yet. Queue &ldquo;Send pictures&rdquo; or &ldquo;Send IV Curve&rdquo; to ask for some.</p>
      )}
      <ul className="flex flex-col gap-4">
        {items.map((item) => (
          <li key={item.id} className="bg-[#0f1c35] rounded-xl p-3">
            {item.previewable ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={apiUrl(`/team/downlinks/${item.id}/image.png`)}
                alt={`Picture ${item.id} from PVDX`}
                width={item.width ?? undefined}
                height={item.height ?? undefined}
                className="w-full h-auto rounded bg-black"
                style={{ imageRendering: "pixelated" }}
              />
            ) : (
              <p className="text-sm text-gray-300">
                {KIND_LABELS[item.kind] ?? item.kind}
                <span className="text-gray-500"> · format {item.format ?? "unknown"}, no preview</span>
              </p>
            )}
            <div className="flex flex-wrap items-center justify-between gap-2 mt-2 text-xs text-gray-400">
              <span>
                {formatTime(item.received_at)} · {item.size.toLocaleString()} bytes
                {item.info.simulated === true && <span className="ml-2 text-yellow-300">Simulated</span>}
              </span>
              <a href={apiUrl(`/team/downlinks/${item.id}/raw`)} className="text-[#41afaa] hover:underline">
                Download raw
              </a>
            </div>
          </li>
        ))}
      </ul>
      <ErrorText>{error}</ErrorText>
    </Card>
  );
}
