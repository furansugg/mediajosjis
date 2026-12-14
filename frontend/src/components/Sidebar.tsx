import {
  Activity,
  Clapperboard,
  Cpu,
  ListChecks,
  Layers,
  Settings,
  Youtube,
  Terminal,
} from "lucide-react";
import type { HealthReport, YouTubeAuthStatus } from "../types";

export type NavTab = "clipper" | "jobs" | "settings";

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  health: HealthReport | null;
  ytStatus: YouTubeAuthStatus | null;
  activeJobCount: number;
}

export function Sidebar({
  activeTab,
  onSelectTab,
  health,
  ytStatus,
  activeJobCount,
}: SidebarProps) {
  return (
    <aside className="w-64 shrink-0 border-r border-zinc-800/80 bg-zinc-950/90 flex flex-col justify-between min-h-screen">
      <div>
        <div className="px-5 py-5 border-b border-zinc-800/80">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-violet-500 to-fuchsia-600 flex items-center justify-center shadow-lg shadow-violet-500/20">
              <Clapperboard className="w-5 h-5 text-white" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-white">MediaJosJis</h1>
              <p className="text-[11px] text-zinc-400">Automation Studio v0.1</p>
            </div>
          </div>
        </div>

        <nav className="p-3 space-y-5">
          <div>
            <p className="px-2.5 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              Automations
            </p>
            <button
              onClick={() => onSelectTab("clipper")}
              className={`w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                activeTab === "clipper"
                  ? "bg-violet-500/15 text-violet-300 border border-violet-500/30"
                  : "text-zinc-300 hover:bg-zinc-900 border border-transparent"
              }`}
            >
              <Youtube className="w-4 h-4 text-red-500" />
              <span className="truncate">YouTube Auto-Clip</span>
              <span className="ml-auto rounded bg-violet-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-violet-300">
                MVP
              </span>
            </button>

            <div className="mt-1 flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs text-zinc-500 select-none">
              <Layers className="w-4 h-4 text-zinc-600" />
              <span className="truncate">More Modules</span>
              <span className="ml-auto rounded bg-zinc-900 px-1.5 py-0.5 text-[10px] text-zinc-500 border border-zinc-800">
                Soon
              </span>
            </div>
          </div>

          <div>
            <p className="px-2.5 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              Workspace
            </p>
            <div className="space-y-1">
              <button
                onClick={() => onSelectTab("jobs")}
                className={`w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  activeTab === "jobs"
                    ? "bg-zinc-800/80 text-white border border-zinc-700"
                    : "text-zinc-300 hover:bg-zinc-900 border border-transparent"
                }`}
              >
                <ListChecks className="w-4 h-4 text-zinc-400" />
                <span>Jobs &amp; Queue</span>
                {activeJobCount > 0 && (
                  <span className="ml-auto rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                    {activeJobCount}
                  </span>
                )}
              </button>

              <button
                onClick={() => onSelectTab("settings")}
                className={`w-full flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  activeTab === "settings"
                    ? "bg-zinc-800/80 text-white border border-zinc-700"
                    : "text-zinc-300 hover:bg-zinc-900 border border-transparent"
                }`}
              >
                <Settings className="w-4 h-4 text-zinc-400" />
                <span>Settings &amp; Studio</span>
              </button>
            </div>
          </div>
        </nav>
      </div>

      {/* Live System Status Footer */}
      <div className="p-3.5 border-t border-zinc-800/80 space-y-2 text-xs">
        <div className="flex items-center justify-between text-zinc-400">
          <span className="flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5" />
            9Router Proxy
          </span>
          <span
            className={`inline-flex items-center gap-1 font-medium ${
              health?.nine_router.ok ? "text-emerald-400" : "text-amber-400"
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                health?.nine_router.ok ? "bg-emerald-400" : "bg-amber-400"
              }`}
            />
            {health?.nine_router.ok
              ? `${health.available_models.length} models`
              : "Offline"}
          </span>
        </div>

        <div className="flex items-center justify-between text-zinc-400">
          <span className="flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5" />
            FFmpeg + libass
          </span>
          <span
            className={`font-medium ${
              health?.ffmpeg.ok && health?.libass.ok ? "text-emerald-400" : "text-red-400"
            }`}
          >
            {health?.ffmpeg.ok && health?.libass.ok ? "Ready" : "Check"}
          </span>
        </div>

        <div className="flex items-center justify-between text-zinc-400">
          <span className="flex items-center gap-1.5">
            <Youtube className="w-3.5 h-3.5" />
            YouTube API
          </span>
          <span
            className={`truncate max-w-[110px] font-medium ${
              ytStatus?.authenticated ? "text-emerald-400" : "text-zinc-500"
            }`}
            title={ytStatus?.channel_title || "Not connected"}
          >
            {ytStatus?.authenticated
              ? ytStatus.channel_title || "Connected"
              : "Not linked"}
          </span>
        </div>

        <div className="pt-1.5 border-t border-zinc-800/60 flex items-center gap-1.5 text-[10px] text-zinc-500">
          <Terminal className="w-3 h-3 shrink-0" />
          <span className="truncate">CLI &amp; Linux VPS Ready</span>
        </div>
      </div>
    </aside>
  );
}
