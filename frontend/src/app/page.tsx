"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  CacheConfigInput,
  CompareResponse,
  ExperimentsSummary,
  LiveSweepBundle,
  SimulationResult,
  TabId,
  TraceIndexEntry,
  TracePreviewResponse,
  WorkloadMetadata,
  WorkloadSpec,
} from "@/types/cache";
import { Sidebar } from "@/components/Sidebar";
import { SimulatorView } from "@/components/SimulatorView";
import { CompareView } from "@/components/CompareView";
import { ExperimentsView } from "@/components/ExperimentsView";
import { TracesView } from "@/components/TracesView";

export default function HomePage() {
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [activeTab, setActiveTab] = useState<TabId>("simulator");
  const [status, setStatus] = useState<{ text: string; busy: boolean }>({ text: "Ready", busy: false });

  const [config, setConfig] = useState<CacheConfigInput>({
    capacity_bytes: 4096,
    block_size_bytes: 64,
    associativity: 4,
    replacement_policy: "LRU",
    address_bits: 32,
    random_seed: 42,
  });

  const [catalog, setCatalog] = useState<WorkloadSpec[]>([]);
  const [sourceMode, setSourceMode] = useState<"workload" | "custom">("workload");
  const [workloadId, setWorkloadId] = useState("matrix_mult");
  const [variantId, setVariantId] = useState("ijk");
  const [sizeId, setSizeId] = useState("small");
  const [customSize, setCustomSize] = useState(48);
  const [customTrace, setCustomTrace] = useState("");
  const [uploadedFileName, setUploadedFileName] = useState("");

  const [simResult, setSimResult] = useState<SimulationResult | null>(null);
  const [simMeta, setSimMeta] = useState<WorkloadMetadata | null>(null);
  const [sizeError, setSizeError] = useState<string | null>(null);
  const [sweepBundle, setSweepBundle] = useState<LiveSweepBundle | null>(null);
  const [graphsEnabled, setGraphsEnabled] = useState(true);
  const [sweeping, setSweeping] = useState(false);
  const [sweepError, setSweepError] = useState<string | null>(null);
  const [downloadingTrace, setDownloadingTrace] = useState(false);

  const [cmpWorkload, setCmpWorkload] = useState("matrix_mult");
  const [cmpSize, setCmpSize] = useState("small");
  const [cmpCustomSize, setCmpCustomSize] = useState(48);
  const [cmpData, setCmpData] = useState<CompareResponse | null>(null);

  const [expSummary, setExpSummary] = useState<ExperimentsSummary | null>(null);
  const [traces, setTraces] = useState<TraceIndexEntry[]>([]);
  const [activeTraceFile, setActiveTraceFile] = useState<string | null>(null);
  const [tracePreview, setTracePreview] = useState<TracePreviewResponse | null>(null);
  const [traceLoading, setTraceLoading] = useState(false);
  const [traceError, setTraceError] = useState<string | null>(null);
  const traceReqIdRef = useRef(0);

  const bootedRef = useRef(false);

  const toggleTheme = () => {
    setTheme((prev) => {
      const next = prev === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      return next;
    });
  };

  const downloadActiveTrace = useCallback(async () => {
    setDownloadingTrace(true);
    try {
      const payload: Record<string, unknown> = {
        mode: sourceMode,
        workload_id: workloadId,
        variant_id: variantId,
        size_id: sizeId === "custom" ? "small" : sizeId,
      };
      if (sourceMode === "custom") {
        payload.custom_trace = customTrace;
      } else if (sizeId === "custom") {
        payload.custom_size = customSize;
      }
      const res = await fetch("/api/download-trace", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        let msg = `Download failed (HTTP ${res.status}).`;
        try {
          const errJson = await res.json();
          if (errJson?.detail) msg = String(errJson.detail);
        } catch {
          // ignore
        }
        window.alert(msg);
        return;
      }
      const blob = await res.blob();
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/);
      const fname = match ? match[1] : `${workloadId}_${variantId}.trace`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } finally {
      setDownloadingTrace(false);
    }
  }, [sourceMode, workloadId, variantId, sizeId, customSize, customTrace]);

  const generateLiveGraphs = useCallback(
    async (
      cfg = config,
      mode = sourceMode,
      wid = workloadId,
      vid = variantId,
      sid = sizeId,
      csz = customSize,
      ctrace = customTrace
    ) => {
      if (mode === "workload" && sid === "custom") {
        const cm = catalog.find((w) => w.id === wid)?.custom_size;
        if (cm && (!Number.isFinite(csz) || csz < cm.min || csz > cm.max)) {
          setSweepError(`Enter a valid size between ${cm.min.toLocaleString()} and ${cm.max.toLocaleString()} first.`);
          return;
        }
      }
      setGraphsEnabled(true);
      setSweeping(true);
      setSweepError(null);
      try {
        const payload: Record<string, unknown> = { mode, config: cfg };
        if (mode === "custom") {
          payload.custom_trace = ctrace;
        } else {
          payload.workload_id = wid;
          payload.variant_id = vid;
          payload.size_id = sid === "custom" ? "small" : sid;
          if (sid === "custom") payload.custom_size = csz;
        }
        const res = await fetch("/api/live-sweep-bundle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
          setSweepError(data.detail || data.error || "Failed to generate parameter graphs.");
          return;
        }
        setSweepBundle(data);
      } catch {
        setSweepError("Could not reach backend while generating parameter graphs.");
      } finally {
        setSweeping(false);
      }
    },
    [catalog, config, sourceMode, workloadId, variantId, sizeId, customSize, customTrace]
  );

  const runSimulation = useCallback(
    async (
      cfg = config,
      mode = sourceMode,
      wid = workloadId,
      vid = variantId,
      sid = sizeId,
      csz = customSize,
      ctrace = customTrace,
      alsoRefreshGraphs = graphsEnabled
    ) => {
      // Client-side range check for custom size before calling API
      if (mode === "workload" && sid === "custom") {
        const cm = catalog.find((w) => w.id === wid)?.custom_size;
        if (cm && (!Number.isFinite(csz) || csz < cm.min || csz > cm.max)) {
          const msg = `Enter a value between ${cm.min.toLocaleString()} and ${cm.max.toLocaleString()}`;
          setSizeError(msg);
          setStatus({ text: "Invalid Size", busy: true });
          return;
        }
      }
      setSizeError(null);
      setStatus({ text: "Simulating…", busy: true });
      try {
        const payload: Record<string, unknown> = {
          mode,
          config: cfg,
          compute_3c: true,
          event_limit: 150,
        };
        if (mode === "custom") {
          payload.custom_trace = ctrace;
        } else {
          payload.workload_id = wid;
          payload.variant_id = vid;
          payload.size_id = sid === "custom" ? "small" : sid;
          if (sid === "custom") payload.custom_size = csz;
        }
        const res = await fetch("/api/simulate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
          setSizeError(data.detail || data.error || "Simulation failed");
          setStatus({ text: "Invalid Input", busy: true });
          return;
        }
        setSimResult(data.result);
        setSimMeta(data.metadata);
        setStatus({ text: "Ready", busy: false });
        if (alsoRefreshGraphs) {
          generateLiveGraphs(cfg, mode, wid, vid, sid, csz, ctrace);
        }
      } catch {
        setStatus({ text: "Offline", busy: true });
      }
    },
    [catalog, config, sourceMode, workloadId, variantId, sizeId, customSize, customTrace, graphsEnabled, generateLiveGraphs]
  );

  const runCompare = useCallback(
    async (cfg = config, wid = cmpWorkload, sid = cmpSize, csz = cmpCustomSize) => {
      const spec = catalog.find((w) => w.id === wid);
      if (!spec || spec.variants.length < 2) return;
      setStatus({ text: "Comparing…", busy: true });
      try {
        const payload: Record<string, unknown> = {
          workload_id: wid,
          size_id: sid === "custom" ? "small" : sid,
          variant_a: spec.variants[0].id,
          variant_b: spec.variants[1].id,
          config: cfg,
        };
        if (sid === "custom") payload.custom_size = csz;
        const res = await fetch("/api/compare", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Compare failed");
        setCmpData(data);
        setStatus({ text: "Ready", busy: false });
      } catch (err) {
        setStatus({ text: "Error", busy: true });
        console.error(err);
      }
    },
    [catalog, config, cmpWorkload, cmpSize, cmpCustomSize]
  );

  // Initial load
  useEffect(() => {
    if (bootedRef.current) return;
    bootedRef.current = true;

    (async () => {
      const res = await fetch("/api/catalog");
      const data = await res.json();
      const filtered: WorkloadSpec[] = (data.workloads || []).filter((w: WorkloadSpec) => w.category !== "Anomaly");
      setCatalog(filtered);
      if (filtered.length > 0) {
        const first = filtered[0];
        setWorkloadId(first.id);
        setVariantId(first.variants[0].id);
        setSizeId(first.sizes[0].id);
        setCustomSize(first.custom_size?.default ?? 48);
        setCmpWorkload(first.id);
        setCmpSize(first.sizes[0].id);
        setCmpCustomSize(first.custom_size?.default ?? 48);
        await runSimulation(config, "workload", first.id, first.variants[0].id, first.sizes[0].id, first.custom_size?.default ?? 64, "", true);
      }
    })();
  }, [config, runSimulation]);

  const loadTracePage = useCallback(
    async (fname: string, offset = 0, limit = 100, source: "full" | "saved" = "full") => {
      const reqId = ++traceReqIdRef.current;
      setActiveTraceFile(fname);
      setTraceLoading(true);
      setTraceError(null);
      try {
        const params = new URLSearchParams({
          offset: String(offset),
          limit: String(limit),
          source,
        });
        const res = await fetch(`/api/traces/${encodeURIComponent(fname)}?${params.toString()}`);
        const data = await res.json();
        if (reqId !== traceReqIdRef.current) return;
        if (!res.ok) {
          setTraceError(data?.detail || `Failed to load trace page (HTTP ${res.status}).`);
          return;
        }
        setTracePreview(data);
      } catch {
        if (reqId !== traceReqIdRef.current) return;
        setTraceError("Could not reach backend while loading trace page.");
      } finally {
        if (reqId === traceReqIdRef.current) {
          setTraceLoading(false);
        }
      }
    },
    []
  );

  const selectTrace = useCallback(
    (fname: string) => {
      const nextLimit = tracePreview?.limit ?? 100;
      const nextSource = tracePreview?.source ?? "full";
      loadTracePage(fname, 0, nextLimit, nextSource);
    },
    [loadTracePage, tracePreview?.limit, tracePreview?.source]
  );

  // Lazy-load Experiments & Traces when switching tabs
  useEffect(() => {
    if (activeTab === "experiments" && !expSummary) {
      fetch("/api/experiments")
        .then((r) => r.json())
        .then(setExpSummary)
        .catch(console.error);
    } else if (activeTab === "traces" && traces.length === 0) {
      fetch("/api/traces")
        .then((r) => r.json())
        .then((d) => {
          const list: TraceIndexEntry[] = (d.traces || []).filter((t: TraceIndexEntry) => t.category !== "Anomaly");
          setTraces(list);
          if (list.length > 0) loadTracePage(list[0].filename, 0, 100, "full");
        })
        .catch(console.error);
    } else if (activeTab === "compare" && !cmpData && catalog.length > 0) {
      runCompare();
    }
  }, [activeTab, expSummary, traces.length, cmpData, catalog.length, runCompare, loadTracePage]);

  const handleConfigChange = (next: CacheConfigInput) => {
    setConfig(next);
    if (activeTab === "compare") runCompare(next);
    else if (activeTab === "simulator" && (sourceMode === "workload" || customTrace.trim().length > 0)) {
      runSimulation(next);
    }
  };

  const handleWorkloadChange = (id: string) => {
    const spec = catalog.find((w) => w.id === id);
    if (!spec) return;
    const vid = spec.variants[0].id;
    const sid = spec.sizes[0].id;
    const csz = spec.custom_size?.default ?? 2000;
    setWorkloadId(id);
    setVariantId(vid);
    setSizeId(sid);
    setCustomSize(csz);
    if (activeTab === "simulator" && sourceMode === "workload") {
      runSimulation(config, "workload", id, vid, sid, csz, customTrace);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            <svg viewBox="0 0 28 28" width="22" height="22" fill="none">
              <rect x="2" y="2" width="10" height="10" rx="2.5" fill="currentColor" />
              <rect x="16" y="2" width="10" height="10" rx="2.5" fill="#059669" />
              <rect x="2" y="16" width="10" height="10" rx="2.5" fill="#7c3aed" />
              <rect x="16" y="16" width="10" height="10" rx="2.5" fill="#d97706" />
            </svg>
          </div>
          <div>
            <h1 className="brand-title">CacheLab</h1>
            <p className="brand-sub">Configurable Cache Simulator</p>
          </div>
        </div>

        <nav className="nav-tabs" role="tablist">
          {(
            [
              ["simulator", "Simulator"],
              ["compare", "Compare"],
              ["experiments", "Experiments"],
              ["traces", "Traces"],
            ] as [TabId, string][]
          ).map(([id, label]) => (
            <button
              key={id}
              className={`nav-tab ${activeTab === id ? "active" : ""}`}
              onClick={() => setActiveTab(id)}
            >
              {label}
            </button>
          ))}
        </nav>

        <div className="topbar-actions">
          <span className={`status-pill ${status.busy ? "busy" : ""}`}>{status.text}</span>
          <button className="icon-btn" onClick={toggleTheme} title="Toggle Light/Dark Theme">
            {theme === "light" ? "☾" : "☀"}
          </button>
        </div>
      </header>

      <div className="workspace">
        <Sidebar
          config={config}
          onConfigChange={handleConfigChange}
          catalog={catalog}
          sourceMode={sourceMode}
          onSourceModeChange={setSourceMode}
          workloadId={workloadId}
          onWorkloadChange={handleWorkloadChange}
          variantId={variantId}
          onVariantChange={(v) => {
            setVariantId(v);
            if (activeTab === "simulator" && sourceMode === "workload") {
              runSimulation(config, "workload", workloadId, v, sizeId, customSize, customTrace);
            }
          }}
          sizeId={sizeId}
          onSizeChange={(s) => {
            setSizeId(s);
            setSizeError(null);
            setSweepError(null);
            if (s === "custom") {
              setSweepBundle(null);
            } else if (activeTab === "simulator" && sourceMode === "workload") {
              runSimulation(config, "workload", workloadId, variantId, s, customSize, customTrace);
            }
          }}
          customSize={customSize}
          onCustomSizeChange={(n) => {
            setCustomSize(n);
            setSizeError(null);
            setSweepError(null);
            setSweepBundle(null);
          }}
          sizeError={sizeError}
          customTrace={customTrace}
          onCustomTraceChange={setCustomTrace}
          uploadedFileName={uploadedFileName}
          onUploadFile={(name, content) => {
            setUploadedFileName(name);
            setCustomTrace(content);
          }}
          onRun={() => {
            setActiveTab("simulator");
            runSimulation();
          }}
        />

        <main className="main-content">
          {activeTab === "simulator" && (
            <SimulatorView
              result={simResult}
              metadata={simMeta}
              theme={theme}
              sweepBundle={sweepBundle}
              sweeping={sweeping}
              sweepError={sweepError}
              downloadingTrace={downloadingTrace}
              onGenerateGraphs={() => generateLiveGraphs()}
              onDownloadTrace={() => downloadActiveTrace()}
            />
          )}
          {activeTab === "compare" && (
            <CompareView
              catalog={catalog}
              cmpWorkload={cmpWorkload}
              onCmpWorkloadChange={(id) => {
                setCmpWorkload(id);
                const spec = catalog.find((w) => w.id === id);
                const sid = spec?.sizes[0].id || "small";
                const csz = spec?.custom_size?.default ?? 2000;
                setCmpSize(sid);
                setCmpCustomSize(csz);
                runCompare(config, id, sid, csz);
              }}
              cmpSize={cmpSize}
              onCmpSizeChange={(s) => {
                setCmpSize(s);
                if (s !== "custom") runCompare(config, cmpWorkload, s, cmpCustomSize);
              }}
              cmpCustomSize={cmpCustomSize}
              onCmpCustomSizeChange={(n) => {
                setCmpCustomSize(n);
              }}
              onRunCompare={() => runCompare()}
              data={cmpData}
              theme={theme}
            />
          )}
          {activeTab === "experiments" && (
            <ExperimentsView
              summary={expSummary}
              catalog={catalog}
              config={config}
              theme={theme}
            />
          )}
          {activeTab === "traces" && (
            <TracesView
              traces={traces}
              activeFile={activeTraceFile}
              onSelectFile={selectTrace}
              onLoadPage={loadTracePage}
              preview={tracePreview}
              loading={traceLoading}
              error={traceError}
              config={config}
            />
          )}
        </main>
      </div>
    </div>
  );
}
