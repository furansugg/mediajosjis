import { CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import type { JobDetail } from "../types";

const STEPS = [
  { key: "fetching", label: "Fetch & Captions" },
  { key: "analyzing", label: "9Router AI Select" },
  { key: "rendering", label: "Render 9:16 + WM" },
  { key: "uploading", label: "Review / Upload" },
];

function stepIndex(stage: string, status: string): number {
  if (status === "completed") return 4;
  if (status === "waiting_review" || stage === "rendered" || stage === "waiting_review") return 3;
  if (stage === "uploading") return 3;
  if (stage === "rendering") return 2;
  if (stage === "analyzing") return 1;
  return 0;
}

export function PipelineStepper({ job }: { job: JobDetail }) {
  const activeIdx = stepIndex(job.current_stage, job.status);
  const failed = job.status === "failed" || job.status === "cancelled";

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-xs text-zinc-400">#{job.id}</span>
          <span className="text-sm font-semibold text-white truncate max-w-md">
            {job.source_title || String(job.config.url || "Automation Job")}
          </span>
          <span
            className={`rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
              job.status === "completed"
                ? "bg-emerald-500/20 text-emerald-300"
                : job.status === "waiting_review"
                  ? "bg-amber-500/20 text-amber-300"
                  : job.status === "failed" || job.status === "cancelled"
                    ? "bg-red-500/20 text-red-300"
                    : "bg-violet-500/20 text-violet-300"
            }`}
          >
            {job.status.replace("_", " ")}
          </span>
        </div>
        <div className="text-xs font-mono text-zinc-400">
          {job.progress}% &bull; {job.mode === "autopilot" ? "Autopilot" : "Semi-Auto"}
        </div>
      </div>

      {/* Progress Bar */}
      <div className="h-1.5 w-full rounded-full bg-zinc-800 overflow-hidden">
        <div
          className={`h-full transition-all duration-500 ${
            failed
              ? "bg-red-500"
              : job.status === "completed"
                ? "bg-emerald-500"
                : job.status === "waiting_review"
                  ? "bg-amber-400"
                  : "bg-gradient-to-r from-violet-500 to-fuchsia-500"
          }`}
          style={{ width: `${Math.max(4, job.progress)}%` }}
        />
      </div>

      {/* Step Pills */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
        {STEPS.map((st, idx) => {
          const isDone = idx < activeIdx || job.status === "completed";
          const isCurrent = idx === activeIdx && job.status === "running";
          const isWaiting = idx === 3 && job.status === "waiting_review";
          const isErr = failed && idx === activeIdx;

          return (
            <div
              key={st.key}
              className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-xs ${
                isErr
                  ? "border-red-500/40 bg-red-500/10 text-red-300"
                  : isDone
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : isWaiting
                      ? "border-amber-500/40 bg-amber-500/10 text-amber-300"
                      : isCurrent
                        ? "border-violet-500/40 bg-violet-500/10 text-violet-200"
                        : "border-zinc-800/80 bg-zinc-950/60 text-zinc-500"
              }`}
            >
              {isErr ? (
                <XCircle className="w-3.5 h-3.5 shrink-0" />
              ) : isDone ? (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              ) : isCurrent ? (
                <Loader2 className="w-3.5 h-3.5 shrink-0 animate-spin" />
              ) : (
                <Circle className="w-3.5 h-3.5 shrink-0" />
              )}
              <span className="truncate font-medium">{st.label}</span>
            </div>
          );
        })}
      </div>

      {job.error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300 font-mono break-all">
          {job.error}
        </div>
      )}
    </div>
  );
}
