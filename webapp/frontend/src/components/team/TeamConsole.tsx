"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError, apiFetch, postJson } from "@/lib/api";
import AuditLog from "./AuditLog";
import CommandConsole from "./CommandConsole";
import DownlinkGallery from "./DownlinkGallery";
import JobQueue from "./JobQueue";
import ReviewQueue from "./ReviewQueue";
import StatusPanel from "./StatusPanel";
import { Button } from "./ui";

export default function TeamConsole() {
  const router = useRouter();
  const [user, setUser] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");
  const [version, setVersion] = useState(0);
  const changed = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    apiFetch<{ username: string }>("/auth/me")
      .then((me) => setUser(me.username))
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setLoadError(e instanceof Error ? e.message : String(e));
      });
  }, [router]);

  const logout = async () => {
    try {
      await postJson("/auth/logout");
    } finally {
      router.replace("/login");
    }
  };

  if (loadError) return <p className="text-red-300 max-w-7xl mx-auto">{loadError}</p>;
  if (!user) return <p className="text-gray-400 max-w-7xl mx-auto">Checking login…</p>;

  return (
    <div className="max-w-7xl mx-auto flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Team console</h1>
          <p className="text-sm text-gray-400 mt-1">
            Signed in as {user}. Every action here is recorded in the audit log.
          </p>
        </div>
        <Button onClick={logout}>Log out</Button>
      </div>

      <StatusPanel version={version} onChange={changed} />

      <div className="grid grid-cols-1 xl:grid-cols-5 gap-6">
        <div className="xl:col-span-3 flex flex-col gap-6">
          <ReviewQueue version={version} onChange={changed} />
          <JobQueue version={version} onChange={changed} />
        </div>
        <div className="xl:col-span-2 flex flex-col gap-6">
          <CommandConsole onQueued={changed} />
          <DownlinkGallery />
        </div>
      </div>

      <AuditLog version={version} />
    </div>
  );
}
