"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CacheConfigInput, ExperimentsSummary, LiveSweepBundle, WorkloadSpec } from "@/types/cache";
import { BarChart, LineChart } from "./Charts";

const COLORS: Record<string, string> = {
  "matrix_mult:ijk": "#e11d48",
  "matrix_mult:ikj": "#059669",
  "sorting:merge_sort": "#2563eb",
  "sorting:quick_sort": "#7c3aed",
  "array_vs_list:array": "#0284c7",
  "array_vs_list:linked_list": "#d97706",
  "search:linear_search": "#0d9488",
  "search:binary_search": "#db2777",
};

const LABELS: Record<string, string> = {
  "matrix_mult:ijk": "MatMul ijk",
  "matrix_mult:ikj": "MatMul ikj",
  "sorting:merge_sort": "Merge Sort",
  "sorting:quick_sort": "Quick Sort",
  "array_vs_list:array": "Array",
  "array_vs_list:linked_list": "Linked List",
  "search:linear_search": "Linear Search",
  "search:binary_search": "Binary Search",
};

const fmtBytes = (b: number) => (b >= 1024 * 1024 ? `${b / (1024 * 1024)} MB` : b >= 1024 ? `${b / 1024} KB` : `${b} B`);
const fmtNum = (n: number) => n.toLocaleString("en-US");

function downloadCsv(filename: string, headers: string[], rows: (string | number)[][]) {
  const esc = (v: string | number) => {
    const s = String(v);
    return s.includes(",") || s.includes('"') || s.includes("\n") ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function ExperimentsView({
  summary,
  catalog,
  config,
  theme,
}: {
  summary: ExperimentsSummary | null;
  catalog: WorkloadSpec[];
  config: CacheConfigInput;
  theme: "light" | "dark";
}) {
  const [viewMode, setViewMode] = useState<"live" | "all">("live");
  const [wid, setWid] = useState("matrix_mult");
  const [vid, setVid] = useState("ijk");
  const [sid, setSid] = useState("small");
  const [customN, setCustomN] = useState(64);
  const [liveBundle, setLiveBundle] = useState<LiveSweepBundle | null>(null);
  const [loadingLive, setLoadingLive] = useState(false);
  const [liveErr, setLiveErr] = useState<string | null>(null);

  const [sizeFilter, setSizeFilter] = useState<"large" | "small">("large");
  const [tableFilter, setTableFilter] = useState<"capacity" | "block_size" | "associativity" | "replacement_policy">("capacity");

  const activeSpec = catalog.find((w) => w.id === wid);

  const runLiveForInput = useCallback(
    async (w = wid, v = vid, s = sid, cn = customN) => {
      if (s === "custom") {
        const cm = catalog.find((x) => x.id === w)?.custom_size;
        if (cm && (!Number.isFinite(cn) || cn < cm.min || cn > cm.max)) {
          setLiveErr(`Enter a value between ${cm.min.toLocaleString()} and ${cm.max.toLocaleString()}`);
          return;
        }
      }
      setLoadingLive(true);
      setLiveErr(null);
      try {
        const payload: Record<string, unknown> = {
          mode: "workload",
          workload_id: w,
          variant_id: v,
          size_id: s === "custom" ? "small" : s,
          config,
        };
        if (s === "custom") payload.custom_size = cn;
        const res = await fetch("/api/live-sweep-bundle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) {
          setLiveErr(data.detail || data.error || "Failed to generate experiment graphs.");
          return;
        }
        setLiveBundle(data);
      } catch {
        setLiveErr("Could not reach backend while generating graphs.");
      } finally {
        setLoadingLive(false);
      }
    },
    [catalog, config, wid, vid, sid, customN]
  );

  // Auto-generate when first opening Experiments or when sidebar hardware config changes in live mode
  useEffect(() => {
    if (viewMode === "live" && catalog.length > 0 && sid !== "custom") {
      runLiveForInput(wid, vid, sid, customN);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewMode, catalog.length, config]);

  const exportLiveCsv = (sweepName?: "capacity" | "block_size" | "associativity" | "replacement_policy") => {
    if (!liveBundle) return;
    const bm = liveBundle.metadata;
    const bc = liveBundle.base_config;
    const baseDesc = `${fmtBytes(bc.capacity_bytes)} / ${bc.block_size_bytes}B / ${bc.organization} / ${bc.effective_policy}`;
    const slug = `${bm.workload_id}_${bm.variant_id}_${bm.size_label}`.replace(/[^a-zA-Z0-9_-]/g, "_");
    const headers = [
      "workload", "variant", "dataset_size", "dataset_total_accesses", "base_config",
      "sweep_type", "parameter", "hits", "misses", "hit_rate_pct", "miss_rate_pct", "amat_cycles",
    ];
    const rows: (string | number)[][] = [];
    const targets = sweepName
      ? ([sweepName] as const)
      : (["capacity", "block_size", "associativity", "replacement_policy"] as const);

    for (const t of targets) {
      for (const p of liveBundle.sweeps[t]) {
        rows.push([
          bm.workload_name, bm.variant_name, bm.size_label, p.total_accesses ?? "",
          baseDesc, t, p.label, p.hits, p.misses, p.hit_rate_pct, p.miss_rate_pct, p.amat_cycles,
        ]);
      }
    }
    downloadCsv(sweepName ? `${slug}_${sweepName}.csv` : `${slug}_all_sweeps.csv`, headers, rows);
  };

  const renderAllWorkloads = () => {
    if (!summary) return <div className="card muted">Loading precomputed experimental sweeps…</div>;
    const keys = Object.keys(COLORS);
    const { capacity, block_size, associativity, replacement_policy } = summary.sweeps;
    const tableRows = summary.sweeps[tableFilter].filter((r) => r.size_id === sizeFilter);

    return (
      <>
        <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <h3>1. Cache Capacity (64 B, 4-Way LRU)</h3>
              <a className="csv-link" href="/api/csv/sweep_capacity.csv">CSV ↓</a>
            </div>
            <LineChart
              xLabels={summary.capacities.map(fmtBytes)}
              series={keys.map((k) => {
                const [w, v] = k.split(":");
                return {
                  label: LABELS[k],
                  color: COLORS[k],
                  values: summary.capacities.map((c) => capacity.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sizeFilter && r.capacity_bytes === c)?.miss_rate_pct ?? 0),
                };
              })}
              theme={theme}
            />
          </div>

          <div className="card">
            <div className="card-header">
              <h3>2. Block Size (4 KB, 4-Way LRU)</h3>
              <a className="csv-link" href="/api/csv/sweep_block_size.csv">CSV ↓</a>
            </div>
            <LineChart
              xLabels={summary.block_sizes.map((b) => `${b} B`)}
              series={keys.map((k) => {
                const [w, v] = k.split(":");
                return {
                  label: LABELS[k],
                  color: COLORS[k],
                  values: summary.block_sizes.map((b) => block_size.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sizeFilter && r.block_size_bytes === b)?.miss_rate_pct ?? 0),
                };
              })}
              theme={theme}
            />
          </div>

          <div className="card">
            <div className="card-header">
              <h3>3. Associativity (4 KB, 64 B, LRU)</h3>
              <a className="csv-link" href="/api/csv/sweep_associativity.csv">CSV ↓</a>
            </div>
            <LineChart
              xLabels={["DM (1)", "2-way", "4-way", "8-way", "Fully"]}
              series={keys.map((k) => {
                const [w, v] = k.split(":");
                return {
                  label: LABELS[k],
                  color: COLORS[k],
                  values: [1, 2, 4, 8, 64].map((a) => associativity.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sizeFilter && r.associativity === a)?.miss_rate_pct ?? 0),
                };
              })}
              theme={theme}
            />
          </div>

          <div className="card">
            <div className="card-header">
              <h3>4. Replacement Policy (4 KB, 64 B, 4-Way)</h3>
              <a className="csv-link" href="/api/csv/sweep_replacement_policy.csv">CSV ↓</a>
            </div>
            <BarChart
              categories={keys.map((k) => LABELS[k])}
              groups={[
                { label: "LRU", color: "#2563eb" },
                { label: "FIFO", color: "#d97706" },
                { label: "RANDOM", color: "#7c3aed" },
              ].map((g) => ({
                ...g,
                values: keys.map((k) => {
                  const [w, v] = k.split(":");
                  return replacement_policy.find((r) => r.workload_id === w && r.variant_id === v && r.size_id === sizeFilter && r.policy_key === g.label)?.hit_rate_pct ?? 0;
                }),
              }))}
              theme={theme}
            />
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <h3>Precomputed Data Table</h3>
            <select className="mini-select" value={tableFilter} onChange={(e) => setTableFilter(e.target.value as typeof tableFilter)}>
              <option value="capacity">Capacity Sweep</option>
              <option value="block_size">Block Size Sweep</option>
              <option value="associativity">Associativity Sweep</option>
              <option value="replacement_policy">Replacement Policy</option>
            </select>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Workload</th><th>Capacity</th><th>Block</th><th>Organization</th><th>Policy</th>
                  <th>Accesses</th><th>Hits</th><th>Misses</th><th>Hit %</th><th>Miss %</th>
                </tr>
              </thead>
              <tbody>
                {tableRows.map((r, idx) => (
                  <tr key={idx}>
                    <td><strong>{r.variant_label}</strong></td>
                    <td className="mono">{fmtBytes(r.capacity_bytes)}</td>
                    <td className="mono">{r.block_size_bytes} B</td>
                    <td>{r.organization}</td>
                    <td>{r.replacement_policy}</td>
                    <td className="mono">{fmtNum(r.total_accesses)}</td>
                    <td className="mono">{fmtNum(r.hits)}</td>
                    <td className="mono">{fmtNum(r.misses)}</td>
                    <td className="mono tag-hit">{r.hit_rate_pct.toFixed(2)}%</td>
                    <td className="mono tag-miss">{r.miss_rate_pct.toFixed(2)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </>
    );
  };

  return (
    <>
      <div className="panel-header">
        <div>
          <h2>Experimental Evaluation</h2>
          <p className="muted">Graphs and CSVs update dynamically for any selected workload and input size, or view the multi-workload baseline.</p>
        </div>
        <div className="controls-inline">
          <div className="segmented" style={{ minWidth: 230 }}>
            <button type="button" className={`seg-btn ${viewMode === "live" ? "active" : ""}`} onClick={() => setViewMode("live")}>
              Selected Input
            </button>
            <button type="button" className={`seg-btn ${viewMode === "all" ? "active" : ""}`} onClick={() => setViewMode("all")}>
              All Baseline
            </button>
          </div>
          {viewMode === "all" ? (
            <>
              <select className="mini-select" value={sizeFilter} onChange={(e) => setSizeFilter(e.target.value as "large" | "small")}>
                <option value="large">Large Input</option>
                <option value="small">Small Input</option>
              </select>
              <a className="btn btn-ghost btn-sm" href="/api/csv/all_experiments.csv">Download All CSV ↓</a>
            </>
          ) : (
            liveBundle && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => exportLiveCsv()}>
                Download CSV ↓
              </button>
            )
          )}
        </div>
      </div>

      {viewMode === "all" ? (
        renderAllWorkloads()
      ) : (
        <>
          <div className="card cmp-controls-bar">
            <label className="field">
              <span>Workload</span>
              <select
                value={wid}
                onChange={(e) => {
                  const nw = e.target.value;
                  const sp = catalog.find((x) => x.id === nw);
                  const nv = sp?.variants[0].id || "";
                  const ns = sp?.sizes[0].id || "small";
                  const nc = sp?.custom_size?.default ?? 64;
                  setWid(nw);
                  setVid(nv);
                  setSid(ns);
                  setCustomN(nc);
                  runLiveForInput(nw, nv, ns, nc);
                }}
              >
                {catalog.map((w) => (
                  <option key={w.id} value={w.id}>[{w.category}] {w.name}</option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Variant</span>
              <select
                value={vid}
                onChange={(e) => {
                  const nv = e.target.value;
                  setVid(nv);
                  if (sid !== "custom") runLiveForInput(wid, nv, sid, customN);
                }}
              >
                {activeSpec?.variants.map((v) => (
                  <option key={v.id} value={v.id}>{v.name}</option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Input Size</span>
              <select
                value={sid}
                onChange={(e) => {
                  const ns = e.target.value;
                  setSid(ns);
                  setLiveErr(null);
                  if (ns !== "custom") runLiveForInput(wid, vid, ns, customN);
                }}
              >
                {activeSpec?.sizes.map((s) => (
                  <option key={s.id} value={s.id}>{s.label}</option>
                ))}
                <option value="custom">Custom Size…</option>
              </select>
            </label>

            <button type="button" className="btn btn-primary" disabled={loadingLive} onClick={() => runLiveForInput()}>
              {loadingLive ? "Generating…" : "Update Graphs"}
            </button>
          </div>

          {sid === "custom" && activeSpec?.custom_size && (
            <div className="card" style={{ padding: "12px 18px" }}>
              <label className="field" style={{ maxWidth: 320 }}>
                <span>{activeSpec.custom_size.label} (Range: {activeSpec.custom_size.min.toLocaleString()} – {activeSpec.custom_size.max.toLocaleString()})</span>
                <input
                  type="number"
                  min={activeSpec.custom_size.min}
                  max={activeSpec.custom_size.max}
                  step={activeSpec.custom_size.step || 1}
                  value={Number.isNaN(customN) ? "" : customN}
                  onChange={(e) => { setCustomN(Number(e.target.value)); setLiveErr(null); }}
                  onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); runLiveForInput(); } }}
                />
              </label>
            </div>
          )}

          {liveErr && (
            <div className="card" style={{ borderColor: "var(--miss)", background: "var(--miss-soft)", color: "var(--miss)" }}>
              <strong>Error:</strong> {liveErr}
            </div>
          )}

          {liveBundle && (
            <>
              <div className="card" style={{ padding: "10px 18px", background: "var(--primary-soft)", borderColor: "rgba(37, 99, 235, 0.2)" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <span className="small" style={{ fontWeight: 700, color: "var(--primary)" }}>
                    Active Dataset: {liveBundle.metadata.workload_name} — {liveBundle.metadata.variant_name} ({liveBundle.metadata.size_label})
                  </span>
                  <span className="mono small muted">
                    Total Accesses: {fmtNum(liveBundle.sweeps.capacity[0]?.total_accesses ?? 0)}
                  </span>
                </div>
              </div>

              <div className="grid-2">
                <div className="card">
                  <div className="card-header">
                    <h3>1. Capacity Sweep (512 B → 1 MB)</h3>
                    <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => exportLiveCsv("capacity")}>CSV ↓</button>
                  </div>
                  <LineChart
                    xLabels={liveBundle.sweeps.capacity.map((r) => r.label)}
                    series={[
                      { label: "Hit Rate %", color: "#059669", values: liveBundle.sweeps.capacity.map((r) => r.hit_rate_pct) },
                      { label: "Miss Rate %", color: "#e11d48", values: liveBundle.sweeps.capacity.map((r) => r.miss_rate_pct) },
                    ]}
                    theme={theme}
                  />
                </div>

                <div className="card">
                  <div className="card-header">
                    <h3>2. Block Size Sweep (16 B → 256 B)</h3>
                    <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => exportLiveCsv("block_size")}>CSV ↓</button>
                  </div>
                  <LineChart
                    xLabels={liveBundle.sweeps.block_size.map((r) => r.label)}
                    series={[
                      { label: "Hit Rate %", color: "#059669", values: liveBundle.sweeps.block_size.map((r) => r.hit_rate_pct) },
                      { label: "Miss Rate %", color: "#e11d48", values: liveBundle.sweeps.block_size.map((r) => r.miss_rate_pct) },
                    ]}
                    theme={theme}
                  />
                </div>

                <div className="card">
                  <div className="card-header">
                    <h3>3. Associativity Sweep</h3>
                    <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => exportLiveCsv("associativity")}>CSV ↓</button>
                  </div>
                  <LineChart
                    xLabels={liveBundle.sweeps.associativity.map((r) => r.label)}
                    series={[
                      { label: "Hit Rate %", color: "#059669", values: liveBundle.sweeps.associativity.map((r) => r.hit_rate_pct) },
                      { label: "Miss Rate %", color: "#e11d48", values: liveBundle.sweeps.associativity.map((r) => r.miss_rate_pct) },
                    ]}
                    theme={theme}
                  />
                </div>

                <div className="card">
                  <div className="card-header">
                    <h3>4. Replacement Policy</h3>
                    <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => exportLiveCsv("replacement_policy")}>CSV ↓</button>
                  </div>
                  <BarChart
                    categories={liveBundle.sweeps.replacement_policy.map((r) => r.label)}
                    groups={[
                      { label: "Hit Rate %", color: "#2563eb", values: liveBundle.sweeps.replacement_policy.map((r) => r.hit_rate_pct) },
                      { label: "Miss Rate %", color: "#e11d48", values: liveBundle.sweeps.replacement_policy.map((r) => r.miss_rate_pct) },
                    ]}
                    theme={theme}
                  />
                </div>
              </div>
            </>
          )}
        </>
      )}
    </>
  );
}
