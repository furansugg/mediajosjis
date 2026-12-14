import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, RefreshCw, Search, Sparkles } from "lucide-react";
import type { ModelInfo } from "../types";

interface ModelPickerProps {
  models: ModelInfo[];
  value: string;
  onChange: (val: string) => void;
  onRefresh?: () => void;
  refreshing?: boolean;
  placeholder?: string;
  disabled?: boolean;
}

export function ModelPicker({
  models,
  value,
  onChange,
  onRefresh,
  refreshing,
  placeholder = "Auto (first available model in 9router)",
  disabled,
}: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return models;
    return models.filter(
      (m) => m.id.toLowerCase().includes(q) || m.owned_by.toLowerCase().includes(q)
    );
  }, [models, query]);

  return (
    <div ref={containerRef} className="relative w-full min-w-0">
      <div className="flex gap-1.5 w-full min-w-0">
        <button
          type="button"
          disabled={disabled}
          onClick={() => setOpen((o) => !o)}
          className="flex-1 min-w-0 flex items-center justify-between gap-2 rounded-lg border border-zinc-800 bg-zinc-900/90 px-3 py-2 text-left text-sm text-zinc-100 hover:border-zinc-700 disabled:opacity-50 transition overflow-hidden"
        >
          <span className="flex items-center gap-2 min-w-0 flex-1 overflow-hidden">
            <Sparkles className="w-3.5 h-3.5 text-violet-400 shrink-0" />
            <span className={value ? "truncate font-mono text-xs" : "truncate text-zinc-400 text-xs"}>
              {value || placeholder}
            </span>
          </span>
          <ChevronDown className="w-4 h-4 text-zinc-400 shrink-0" />
        </button>

        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={refreshing || disabled}
            title="Refresh models from local 9router"
            className="shrink-0 rounded-lg border border-zinc-800 bg-zinc-900 px-2.5 py-2 text-zinc-300 hover:border-zinc-700 hover:text-white disabled:opacity-50 transition"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`} />
          </button>
        )}
      </div>

      {open && (
        <div className="absolute z-40 mt-1.5 w-full rounded-xl border border-zinc-800 bg-zinc-950 shadow-2xl overflow-hidden">
          <div className="flex items-center gap-2 border-b border-zinc-800 px-3 py-2">
            <Search className="w-3.5 h-3.5 text-zinc-500" />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={`Search ${models.length} models / combos...`}
              className="w-full bg-transparent text-xs text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
            />
          </div>
          <div className="max-h-60 overflow-y-auto py-1">
            <button
              type="button"
              onClick={() => {
                onChange("");
                setOpen(false);
                setQuery("");
              }}
              className="flex w-full items-center justify-between px-3 py-2 text-left text-xs hover:bg-zinc-900 transition"
            >
              <span className="text-zinc-400 italic">Auto (default / first 9router model)</span>
              {!value && <Check className="w-3.5 h-3.5 text-violet-400" />}
            </button>
            {filtered.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => {
                  onChange(m.id);
                  setOpen(false);
                  setQuery("");
                }}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left hover:bg-zinc-900 transition"
              >
                <div className="min-w-0">
                  <div className="truncate font-mono text-xs text-zinc-100">{m.id}</div>
                  <div className="truncate text-[10px] text-zinc-500">{m.owned_by}</div>
                </div>
                {value === m.id && <Check className="w-3.5 h-3.5 text-violet-400 shrink-0" />}
              </button>
            ))}
            {filtered.length === 0 && (
              <div className="px-3 py-4 text-center text-xs text-zinc-500">
                No matching models found.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
