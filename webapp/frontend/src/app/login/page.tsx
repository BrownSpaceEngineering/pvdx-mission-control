"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Navbar from "@/components/Navbar";
import { postJson } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await postJson("/auth/login", { username, password });
      router.replace("/team");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Login failed");
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#0f1c35] text-white">
      <Navbar />
      <main className="flex-1 flex items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm bg-[#1a2d4a] rounded-2xl p-8 shadow-lg flex flex-col gap-4">
          <div>
            <h1 className="text-2xl font-semibold">Team login</h1>
            <p className="text-sm text-gray-400 mt-1">For the BSE team. Students don&apos;t need an account.</p>
          </div>
          <label className="flex flex-col gap-1 text-sm">
            Username
            <input
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="bg-[#0f1c35] border border-[#2f3f60] rounded px-3 py-2 text-white"
              required
            />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Password
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="bg-[#0f1c35] border border-[#2f3f60] rounded px-3 py-2 text-white"
              required
            />
          </label>
          {error && <p className="text-sm text-red-300" role="alert">{error}</p>}
          <button
            type="submit"
            disabled={busy}
            className="bg-[#41afaa] hover:bg-[#359e9a] disabled:opacity-60 rounded px-4 py-2 font-semibold transition-colors"
          >
            {busy ? "Logging in..." : "Log in"}
          </button>
        </form>
      </main>
    </div>
  );
}
