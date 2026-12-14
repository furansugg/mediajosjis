import { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { api } from "./api/client";
import { Sidebar, type NavTab } from "./components/Sidebar";
import { ClipperPage } from "./pages/ClipperPage";
import { JobsPage } from "./pages/JobsPage";
import { SettingsPage } from "./pages/SettingsPage";
import type {
  AppSettingsDTO,
  HealthReport,
  JobSummary,
  ModelInfo,
  YouTubeAuthStatus,
} from "./types";

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("clipper");
  const [settings, setSettings] = useState<AppSettingsDTO | null>(null);
  const [health, setHealth] = useState<HealthReport | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [ytStatus, setYtStatus] = useState<YouTubeAuthStatus | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [loadingJobs, setLoadingJobs] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    setLoadingJobs(true);
    try {
      const list = await api.listJobs(50);
      setJobs(list);
    } catch {
      // ignore transient error
    } finally {
      setLoadingJobs(false);
    }
  }, []);

  const refreshModels = useCallback(async () => {
    setRefreshingModels(true);
    try {
      const list = await api.listModels();
      setModels(list);
    } catch {
      setModels([]);
    } finally {
      setRefreshingModels(false);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [s, h, yt, j] = await Promise.all([
        api.getSettings(),
        api.health(),
        api.youtubeStatus(),
        api.listJobs(50),
      ]);
      setSettings(s);
      setHealth(h);
      setModels(h.available_models || []);
      setYtStatus(yt);
      setJobs(j);
      setBootError(null);
    } catch (err) {
      setBootError(
        err instanceof Error
          ? err.message
          : "Cannot reach MediaJosJis Backend API at http://127.0.0.1:8000"
      );
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const activeJobCount = jobs.filter(
    (j) => j.status === "running" || j.status === "queued"
  ).length;

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 flex">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        health={health}
        ytStatus={ytStatus}
        activeJobCount={activeJobCount}
      />

      <main className="flex-1 min-w-0 p-6 lg:p-8 overflow-y-auto">
        {bootError ? (
          <div className="max-w-lg mx-auto mt-16 rounded-2xl border border-red-500/30 bg-red-500/10 p-6 text-center space-y-3">
            <h2 className="text-base font-semibold text-red-200">Backend API Tidak Terjangkau</h2>
            <p className="text-xs text-red-300/90 font-mono">{bootError}</p>
            <button
              onClick={refreshAll}
              className="rounded-lg bg-red-600 hover:bg-red-500 px-4 py-2 text-xs font-semibold text-white transition"
            >
              Coba Lagi
            </button>
          </div>
        ) : !settings ? (
          <div className="flex items-center justify-center h-[60vh] gap-2 text-zinc-400 text-sm">
            <Loader2 className="w-5 h-5 animate-spin text-violet-400" />
            Memuat MediaJosJis Studio...
          </div>
        ) : activeTab === "clipper" ? (
          <ClipperPage
            settings={settings}
            models={models}
            onRefreshModels={refreshModels}
            refreshingModels={refreshingModels}
            activeJobId={activeJobId}
            onJobSelected={setActiveJobId}
            onJobsChanged={loadJobs}
          />
        ) : activeTab === "jobs" ? (
          <JobsPage
            jobs={jobs}
            loading={loadingJobs}
            onRefresh={loadJobs}
            onOpenJob={(id) => {
              setActiveJobId(id);
              setActiveTab("clipper");
            }}
          />
        ) : (
          <SettingsPage
            settings={settings}
            models={models}
            health={health}
            ytStatus={ytStatus}
            onSettingsSaved={setSettings}
            onRefreshAll={refreshAll}
          />
        )}
      </main>
    </div>
  );
}
