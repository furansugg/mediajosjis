import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Terminal } from "lucide-react";
import type { JobLogDTO } from "../types";

export function LogViewer({ logs }: { logs: JobLogDTO[] }) {
  const [open, setOpen] = useState(true);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [logs.length, open]);

  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-950 overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between px-4 py-2.5 text-xs font-medium text-zinc-300 hover:bg-zinc-900/60 transition"
      >
        <span className="flex items-center gap-2">
          <Terminal className="w-3.5 h-3.5 text-violet-400" />
          Live Pipeline Logs ({logs.length})
        </span>
        {open ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
      </button>

      {open && (
        <div className="max-h-48 overflow-y-auto border-t border-zinc-800/80 px-4 py-2.5 font-mono text-[11px] space-y-1 bg-black/50">
          {logs.length === 0 ? (
            <div className="text-zinc-500">Waiting for pipeline events...</div>
          ) : (
            logs.map((l) => (
              <div key={l.id} className="flex gap-2 leading-relaxed">
                <span className="text-zinc-600 shrink-0">
                  {new Date(l.created_at).toLocaleTimeString()}
                </span>
                <span className="text-violet-400/90 shrink-0">[{l.stage}]</span>
                <span
                  className={
                    l.level === "error"
                      ? "text-red-400"
                      : l.level === "warning"
                        ? "text-amber-300"
                        : l.level === "debug"
                          ? "text-zinc-500"
                          : "text-zinc-200"
                  }
                >
                  {l.message}
                </span>
              </div>
            ))
          )}
          <div ref={bottomRef} />
        </div>
      )}
    </div>
  );
}
