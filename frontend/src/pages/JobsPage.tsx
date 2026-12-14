import { ArrowUpRight, ListChecks, RefreshCw } from "lucide-react";
import type { JobSummary } from "../types";

interface JobsPageProps {
  jobs: JobSummary[];
  loading: boolean;
  onRefresh: () => void;
  onOpenJob: (jobId: string) => void;
}

export function JobsPage({ jobs, loading, onRefresh, onOpenJob }: JobsPageProps) {
  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-white flex items-center gap-2">
            <ListChecks className="w-5 h-5 text-violet-400" />
            Jobs &amp; Automation Queue
          </h2>
          <p className="text-xs text-zinc-400 mt-0.5">
            Riwayat seluruh job yang dijalankan baik dari Web Dashboard maupun Headless CLI.
          </p>
        </div>
        <button
          onClick={onRefresh}
          className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-2 text-xs text-zinc-300 hover:text-white hover:border-zinc-700 transition"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      <div className="rounded-2xl border border-zinc-800 bg-zinc-900/50 overflow-hidden">
        {jobs.length === 0 ? (
          <div className="p-12 text-center text-sm text-zinc-500">
            Belum ada job automation. Mulai dari tab YouTube Auto-Clip atau jalankan via CLI{" "}
            <code className="text-violet-300">mediajosjis clip &lt;url&gt;</code>.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-zinc-800 bg-zinc-950/70 text-zinc-400 uppercase text-[10px]">
                <tr>
                  <th className="px-4 py-3">Job / Video</th>
                  <th className="px-4 py-3">Mode</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Clips</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/70">
                {jobs.map((j) => (
                  <tr
                    key={j.id}
                    onClick={() => onOpenJob(j.id)}
                    className="hover:bg-zinc-900 cursor-pointer transition"
                  >
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        {j.source_thumbnail ? (
                          <img
                            src={j.source_thumbnail}
                            alt=""
                            className="w-14 aspect-video rounded object-cover border border-zinc-800 shrink-0"
                          />
                        ) : (
                          <div className="w-14 aspect-video rounded bg-zinc-800 shrink-0" />
                        )}
                        <div className="min-w-0">
                          <div className="font-medium text-zinc-100 truncate max-w-sm">
                            {j.source_title || String(j.config.url || j.id)}
                          </div>
                          <div className="font-mono text-[10px] text-zinc-500">
                            #{j.id} &bull; {j.automation_type}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded-md border border-zinc-800 bg-zinc-950 px-2 py-0.5 text-[11px] text-zinc-300">
                        {j.mode === "autopilot" ? "Autopilot" : "Semi-Auto"}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                          j.status === "completed"
                            ? "bg-emerald-500/20 text-emerald-300"
                            : j.status === "waiting_review"
                              ? "bg-amber-500/20 text-amber-300"
                              : j.status === "failed" || j.status === "cancelled"
                                ? "bg-red-500/20 text-red-300"
                                : "bg-violet-500/20 text-violet-300"
                        }`}
                      >
                        {j.status.replace("_", " ")} ({j.progress}%)
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-zinc-300">
                      {j.uploaded_count}/{j.clip_count} uploaded
                    </td>
                    <td className="px-4 py-3 text-zinc-400">
                      {new Date(j.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onOpenJob(j.id);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 py-1 text-[11px] text-zinc-200 hover:border-violet-500 hover:text-violet-300 transition"
                      >
                        Open
                        <ArrowUpRight className="w-3 h-3" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
