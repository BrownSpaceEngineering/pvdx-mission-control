import type { Metadata } from "next";
import Navbar from "@/components/Navbar";
import TeamConsole from "@/components/team/TeamConsole";

export const metadata: Metadata = {
  title: "Team console · PVDX Mission Control",
};

export default function TeamPage() {
  return (
    <div className="min-h-screen flex flex-col bg-[#0f1c35] text-white">
      <Navbar />
      <main className="flex-1 p-4 md:p-8">
        <TeamConsole />
      </main>
    </div>
  );
}
