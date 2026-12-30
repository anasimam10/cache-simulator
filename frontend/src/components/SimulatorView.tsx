"use client";

import React, { useEffect, useState } from "react";
import { LiveSweepBundle, SimulationResult, WorkloadMetadata } from "@/types/cache";
import { BarChart, LineChart } from "./Charts";

const fmtNum = (n: number) => n.toLocaleString("en-US");
const fmtBytes = (b: number) => (b >= 1024 * 1024 ? `${b / (1024 * 1024)} MB` : b >= 1024 ? `${b / 1024} KB` : `${b} B`);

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

export function SimulatorView({
  result,
  metadata,
  theme,
  sweepBundle,
  sweeping,
  sweepError,
  downloadingTrace,
  onGenerateGraphs,
  onDownloadTrace,
}: {
  result: SimulationResult | null;
  metadata: WorkloadMetadata | null;
  theme: "light" | "dark";
  sweepBundle: LiveSweepBundle | null;
  sweeping: boolean;
  sweepError?: string | null;
  downloadingTrace: boolean;
  onGenerateGraphs: () => void;
  onDownloadTrace: () => void;
}) {
  const [stepIdx, setStepIdx] = useState(0);
  const [playing, setPlaying] = useState(false);

  const events = result?.events || [];

  useEffect(() => {
    setStepIdx(0);
    setPlaying(false);
  }, [result]);

  useEffect(() => {
    if (!playing || events.length === 0) return;
    const timer = setInterval(() => {
      setStepIdx((prev) => {
        if (prev >= events.length - 1) {
          setPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 350);
    return () => clearInterval(timer);
  }, [playing, events.length]);

  if (!result || !metadata) {
    return <div className="card muted">Running initial simulation…</div>;
  }

  const cfg = result.config;
  const ev = events[stepIdx];
  const byWay = new Map(ev?.set_state.map((s) => [s.way, s]) || []);
  const maxWays = Math.min(cfg.associativity, 64);

  const safeSlug = `${metadata.workload_id}_${metadata.variant_id}_${metadata.size_label}_${cfg.capacity_bytes}B_${cfg.block_size_bytes}B_${cfg.associativity}w_${cfg.replacement_policy}`
    .replace(/[^a-zA-Z0-9_-]/g, "_");

  const handleDownloadCurrentCsv = () => {
    const headers = [
      "workload", "variant", "dataset_size", "dataset_total_accesses",
      "section", "parameter",
      "capacity_bytes", "block_size_bytes", "associativity", "organization", "policy",
      "hits", "misses", "hit_rate_pct", "miss_rate_pct",
      "amat_cycles", "evictions", "compulsory_misses", "capacity_misses", "conflict_misses",
    ];
    const rows: (string | number)[][] = [
      [
        metadata.workload_name, metadata.variant_name, metadata.size_label, result.total_accesses,
        "selected_config", "current",
        cfg.capacity_bytes, cfg.block_size_bytes, cfg.associativity, cfg.organization, cfg.effective_policy,
        result.hits, result.misses,
        Number((result.hit_rate * 100).toFixed(4)), Number((result.miss_rate * 100).toFixed(4)),
        Number(result.amat_cycles.toFixed(4)), result.evictions,
        result.compulsory_misses, result.capacity_misses, result.conflict_misses,
      ],
    ];
    if (sweepBundle) {
      const bm = sweepBundle.metadata;
      const bc = sweepBundle.base_config;
      const pushSweep = (name: string, list: typeof sweepBundle.sweeps.capacity) => {
        for (const p of list) {
          rows.push([
            bm.workload_name, bm.variant_name, bm.size_label, p.total_accesses ?? result.total_accesses,
            name, p.label,
            bc.capacity_bytes, bc.block_size_bytes, bc.associativity, bc.organization, bc.effective_policy,
            p.hits, p.misses, p.hit_rate_pct, p.miss_rate_pct,
            p.amat_cycles, "", "", "", "",
          ]);
        }
      };
      pushSweep("capacity_sweep", sweepBundle.sweeps.capacity);
      pushSweep("block_size_sweep", sweepBundle.sweeps.block_size);
      pushSweep("associativity_sweep", sweepBundle.sweeps.associativity);
      pushSweep("replacement_policy_sweep", sweepBundle.sweeps.replacement_policy);
    }
    downloadCsv(`${safeSlug}.csv`, headers, rows);
  };

  const handleDownloadSweepCsv = (name: string, list: NonNullable<typeof sweepBundle>["sweeps"]["capacity"]) => {
    const bm = sweepBundle!.metadata;
    const bc = sweepBundle!.base_config;
    const baseDesc = `${fmtBytes(bc.capacity_bytes)} / ${bc.block_size_bytes}B / ${bc.organization} / ${bc.effective_policy}`;
    downloadCsv(
      `${safeSlug}_${name}.csv`,
      [
        "workload", "variant", "dataset_size", "dataset_total_accesses", "base_config",
        "sweep_type", "parameter", "hits", "misses", "hit_rate_pct", "miss_rate_pct", "amat_cycles",
      ],
      list.map((p) => [
        bm.workload_name, bm.variant_name, bm.size_label, p.total_accesses ?? result.total_accesses,
        baseDesc, name, p.label, p.hits, p.misses, p.hit_rate_pct, p.miss_rate_pct, p.amat_cycles,
      ])
    );
  };

  return (
    <>
      <div className="panel-header">
        <div>
          <h2>
            {metadata.workload_name} — {metadata.variant_name}
          </h2>
          <p className="muted">
            {metadata.size_label} · {cfg.organization} · {fmtBytes(cfg.capacity_bytes)} / {cfg.block_size_bytes} B block · {cfg.effective_policy}
          </p>
        </div>
        <div className="badge-group">
          <span className="badge">{cfg.num_lines} lines</span>
          <span className="badge">{cfg.num_sets} sets</span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onDownloadTrace}
            disabled={downloadingTrace}
            title="Download generated memory-access trace (.trace) for this workload and size"
          >
            {downloadingTrace ? "Preparing Trace…" : "Download Trace ↓"}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={handleDownloadCurrentCsv}
            title="Download current configuration stats and live sweep data as CSV"
          >
            Download CSV ↓
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={onGenerateGraphs}
            disabled={sweeping}
          >
            {sweeping ? "Generating Graphs…" : sweepBundle ? "↻ Refresh Parameter Graphs" : "Generate Parameter Graphs"}
          </button>
        </div>
      </div>

      {/* 5 Primary KPI Cards */}
      <div className="kpi-grid-5">
        <div
          className="kpi-card has-kpi-tip"
          tabIndex={0}
          title={`Total Accesses: ${fmtNum(result.total_accesses)} | Reads: ${fmtNum(result.reads)} | Writes: ${fmtNum(result.writes)}`}
        >
          <div className="kpi-label">Total Accesses</div>
          <div className="kpi-value mono">{fmtNum(result.total_accesses)}</div>
          <div className="kpi-sub">R: {fmtNum(result.reads)} · W: {fmtNum(result.writes)}</div>
          <div className="kpi-popover kpi-pop-left" role="tooltip">
            <div className="kpi-pop-title">Total Memory Accesses</div>
            <div className="kpi-pop-row"><span>Total</span><strong>{fmtNum(result.total_accesses)}</strong></div>
            <div className="kpi-pop-row"><span>Reads (R)</span><strong>{fmtNum(result.reads)}</strong></div>
            <div className="kpi-pop-row"><span>Writes (W)</span><strong>{fmtNum(result.writes)}</strong></div>
          </div>
        </div>
        <div
          className="kpi-card accent-hit has-kpi-tip"
          tabIndex={0}
          title={`Cache Hits: ${fmtNum(result.hits)} | Read Hits: ${fmtNum(result.read_hits)} | Write Hits: ${fmtNum(result.write_hits)}`}
        >
          <div className="kpi-label">Cache Hits</div>
          <div className="kpi-value mono">{fmtNum(result.hits)}</div>
          <div className="kpi-sub">R: {fmtNum(result.read_hits)} · W: {fmtNum(result.write_hits)}</div>
          <div className="kpi-popover" role="tooltip">
            <div className="kpi-pop-title">Cache Hits (Full Results)</div>
            <div className="kpi-pop-row"><span>Total Hits</span><strong>{fmtNum(result.hits)}</strong></div>
            <div className="kpi-pop-row"><span>Read Hits</span><strong>{fmtNum(result.read_hits)}</strong></div>
            <div className="kpi-pop-row"><span>Write Hits</span><strong>{fmtNum(result.write_hits)}</strong></div>
            <div className="kpi-pop-row"><span>Hit Rate</span><strong>{(result.hit_rate * 100).toFixed(4)}%</strong></div>
          </div>
        </div>
        <div
          className="kpi-card accent-miss has-kpi-tip"
          tabIndex={0}
          title={`Cache Misses: ${fmtNum(result.misses)} | Read Misses: ${fmtNum(result.read_misses)} | Write Misses: ${fmtNum(result.write_misses)}`}
        >
          <div className="kpi-label">Cache Misses</div>
          <div className="kpi-value mono">{fmtNum(result.misses)}</div>
          <div className="kpi-sub">R: {fmtNum(result.read_misses)} · W: {fmtNum(result.write_misses)}</div>
          <div className="kpi-popover" role="tooltip">
            <div className="kpi-pop-title">Cache Misses (Full Results)</div>
            <div className="kpi-pop-row"><span>Total Misses</span><strong>{fmtNum(result.misses)}</strong></div>
            <div className="kpi-pop-row"><span>Read Misses</span><strong>{fmtNum(result.read_misses)}</strong></div>
            <div className="kpi-pop-row"><span>Write Misses</span><strong>{fmtNum(result.write_misses)}</strong></div>
            <div className="kpi-pop-row"><span>Compulsory</span><strong>{fmtNum(result.compulsory_misses)}</strong></div>
            <div className="kpi-pop-row"><span>Capacity</span><strong>{fmtNum(result.capacity_misses)}</strong></div>
            <div className="kpi-pop-row"><span>Conflict</span><strong>{fmtNum(result.conflict_misses)}</strong></div>
          </div>
        </div>
        <div
          className="kpi-card accent-hit has-kpi-tip"
          tabIndex={0}
          title={`Hit Rate: ${(result.hit_rate * 100).toFixed(4)}% (${fmtNum(result.hits)} / ${fmtNum(result.total_accesses)}) | Miss Rate: ${(result.miss_rate * 100).toFixed(4)}%`}
        >
          <div className="kpi-label">Hit / Miss Rate</div>
          <div className="kpi-value mono">{(result.hit_rate * 100).toFixed(2)}%</div>
          <div className="kpi-sub">Miss: {(result.miss_rate * 100).toFixed(2)}%</div>
          <div className="kpi-popover" role="tooltip">
            <div className="kpi-pop-title">Hit / Miss Rates</div>
            <div className="kpi-pop-row"><span>Hit Rate</span><strong>{(result.hit_rate * 100).toFixed(4)}%</strong></div>
            <div className="kpi-pop-row"><span>Miss Rate</span><strong>{(result.miss_rate * 100).toFixed(4)}%</strong></div>
            <div className="kpi-pop-row"><span>Hits</span><strong>{fmtNum(result.hits)}</strong></div>
            <div className="kpi-pop-row"><span>Misses</span><strong>{fmtNum(result.misses)}</strong></div>
            <div className="kpi-pop-row"><span>Total</span><strong>{fmtNum(result.total_accesses)}</strong></div>
          </div>
        </div>
        <div
          className="kpi-card has-kpi-tip"
          tabIndex={0}
          title={`AMAT: ${result.amat_cycles.toFixed(4)} cycles | Evictions: ${fmtNum(result.evictions)}`}
        >
          <div className="kpi-label">AMAT &amp; Evictions</div>
          <div className="kpi-value mono">{result.amat_cycles.toFixed(2)} <span className="small muted">cyc</span></div>
          <div className="kpi-sub">Evictions: {fmtNum(result.evictions)}</div>
          <div className="kpi-popover kpi-pop-right" role="tooltip">
            <div className="kpi-pop-title">AMAT &amp; Evictions</div>
            <div className="kpi-pop-row"><span>AMAT</span><strong>{result.amat_cycles.toFixed(4)} cyc</strong></div>
            <div className="kpi-pop-row"><span>Evictions</span><strong>{fmtNum(result.evictions)}</strong></div>
            <div className="kpi-pop-row"><span>Misses</span><strong>{fmtNum(result.misses)}</strong></div>
          </div>
        </div>
      </div>

      {/* 3C Miss Classification Summary Strip */}
      <div className="card" style={{ padding: "12px 18px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <span className="small" style={{ fontWeight: 700, color: "var(--text-strong)" }}>
            3C Miss Breakdown (for current configuration)
          </span>
          <div className="mono small" style={{ display: "flex", gap: 18, flexWrap: "wrap" }}>
            <span>Compulsory (Cold): <strong>{fmtNum(result.compulsory_misses)}</strong></span>
            <span>Capacity: <strong>{fmtNum(result.capacity_misses)}</strong></span>
            <span>Conflict: <strong>{fmtNum(result.conflict_misses)}</strong></span>
          </div>
        </div>
      </div>

      {sweepError && (
        <div className="card" style={{ borderColor: "var(--miss)", background: "var(--miss-soft)", color: "var(--miss)" }}>
          <strong>Parameter Graph Error:</strong> {sweepError}
        </div>
      )}

      {/* Live Parameter Sweep Graphs (generated for active dataset & auto-updated when parameters change) */}
      {sweepBundle && (
        <>
          <div className="card" style={{ padding: "10px 18px", background: "var(--primary-soft)", borderColor: "rgba(37, 99, 235, 0.2)" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              <span className="small" style={{ fontWeight: 700, color: "var(--primary)" }}>
                Active Dataset for Graphs &amp; CSVs: {sweepBundle.metadata.workload_name} — {sweepBundle.metadata.variant_name} ({sweepBundle.metadata.size_label})
              </span>
              <span className="mono small muted">
                Total Accesses: {fmtNum(sweepBundle.sweeps.capacity[0]?.total_accesses ?? result.total_accesses)}
              </span>
            </div>
          </div>
          <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <h3>Capacity Sweep ({sweepBundle.base_config.block_size_bytes} B, {sweepBundle.base_config.organization})</h3>
              <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => handleDownloadSweepCsv("capacity", sweepBundle.sweeps.capacity)}>
                CSV ↓
              </button>
            </div>
            <LineChart
              xLabels={sweepBundle.sweeps.capacity.map((r) => r.label)}
              series={[
                { label: "Hit Rate %", color: "#059669", values: sweepBundle.sweeps.capacity.map((r) => r.hit_rate_pct) },
                { label: "Miss Rate %", color: "#e11d48", values: sweepBundle.sweeps.capacity.map((r) => r.miss_rate_pct) },
              ]}
              height={215}
              theme={theme}
            />
          </div>

          <div className="card">
            <div className="card-header">
              <h3>Block Size Sweep ({fmtBytes(sweepBundle.base_config.capacity_bytes)}, {sweepBundle.base_config.organization})</h3>
              <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => handleDownloadSweepCsv("block_size", sweepBundle.sweeps.block_size)}>
                CSV ↓
              </button>
            </div>
            <LineChart
              xLabels={sweepBundle.sweeps.block_size.map((r) => r.label)}
              series={[
                { label: "Hit Rate %", color: "#059669", values: sweepBundle.sweeps.block_size.map((r) => r.hit_rate_pct) },
                { label: "Miss Rate %", color: "#e11d48", values: sweepBundle.sweeps.block_size.map((r) => r.miss_rate_pct) },
              ]}
              height={215}
              theme={theme}
            />
          </div>

          <div className="card">
            <div className="card-header">
              <h3>Associativity Sweep ({fmtBytes(sweepBundle.base_config.capacity_bytes)}, {sweepBundle.base_config.block_size_bytes} B)</h3>
              <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => handleDownloadSweepCsv("associativity", sweepBundle.sweeps.associativity)}>
                CSV ↓
              </button>
            </div>
            <LineChart
              xLabels={sweepBundle.sweeps.associativity.map((r) => r.label)}
              series={[
                { label: "Hit Rate %", color: "#059669", values: sweepBundle.sweeps.associativity.map((r) => r.hit_rate_pct) },
                { label: "Miss Rate %", color: "#e11d48", values: sweepBundle.sweeps.associativity.map((r) => r.miss_rate_pct) },
              ]}
              height={215}
              theme={theme}
            />
          </div>

          <div className="card">
            <div className="card-header">
              <h3>Replacement Policy ({fmtBytes(sweepBundle.base_config.capacity_bytes)}, {sweepBundle.base_config.block_size_bytes} B, {sweepBundle.base_config.organization})</h3>
              <button type="button" className="csv-link" style={{ background: "transparent", cursor: "pointer" }} onClick={() => handleDownloadSweepCsv("replacement_policy", sweepBundle.sweeps.replacement_policy)}>
                CSV ↓
              </button>
            </div>
            <BarChart
              categories={sweepBundle.sweeps.replacement_policy.map((r) => r.label)}
              groups={[
                { label: "Hit Rate %", color: "#2563eb", values: sweepBundle.sweeps.replacement_policy.map((r) => r.hit_rate_pct) },
                { label: "Miss Rate %", color: "#e11d48", values: sweepBundle.sweeps.replacement_policy.map((r) => r.miss_rate_pct) },
              ]}
              height={215}
              theme={theme}
            />
          </div>
        </div>
        </>
      )}

      {/* Byte Address Bit Decoder */}
      <div className="card">
        <div className="card-header">
          <h3>Byte Address Decoder ({cfg.address_bits}-bit)</h3>
          <span className="mono muted small">
            {ev ? `Step #${ev.step}: ${ev.op} ${ev.address_hex}` : "No active access"}
          </span>
        </div>
        <div className="bit-bar">
          <div className="bit-seg tag" style={{ width: `${(cfg.tag_bits / cfg.address_bits) * 100}%` }}>
            Tag ({cfg.tag_bits}b)
          </div>
          {cfg.index_bits > 0 && (
            <div className="bit-seg idx" style={{ width: `${Math.max((cfg.index_bits / cfg.address_bits) * 100, 10)}%` }}>
              Index ({cfg.index_bits}b)
            </div>
          )}
          <div className="bit-seg off" style={{ width: `${Math.max((cfg.offset_bits / cfg.address_bits) * 100, 10)}%` }}>
            Offset ({cfg.offset_bits}b)
          </div>
        </div>
        <div className="bit-breakdown mono">
          <div><span className="pill pill-tag">TAG</span> {ev ? `${ev.tag_hex} (${ev.tag})` : "—"}</div>
          <div><span className="pill pill-idx">SET INDEX</span> {ev ? ev.set_index : "—"}</div>
          <div><span className="pill pill-off">OFFSET</span> {ev ? `${ev.offset} B` : "—"}</div>
          <div><span className="pill pill-blk">BLOCK ADDR</span> {ev ? ev.block_address : "—"}</div>
        </div>
      </div>

      {/* Hit Rate Timeline */}
      <div className="card">
        <div className="card-header">
          <h3>Hit Rate Timeline</h3>
          <div className="legend-inline">
            <span><i className="swatch" style={{ background: "#2563eb" }} />Cumulative</span>
            <span><i className="swatch" style={{ background: "#059669" }} />Rolling Window</span>
          </div>
        </div>
        <LineChart
          xLabels={result.timeline.map((t) => `${Math.round(t.progress_pct)}%`)}
          series={[
            { label: "Cumulative Hit Rate", color: "#2563eb", values: result.timeline.map((t) => t.cumulative_hit_rate * 100) },
            { label: "Rolling Window", color: "#059669", values: result.timeline.map((t) => t.window_hit_rate * 100), width: 1.8 },
          ]}
          height={210}
          showLegend={false}
          theme={theme}
        />
      </div>

      {/* Step-by-Step Visualizer */}
      <div className="card">
        <div className="card-header">
          <div>
            <h3>Step-by-Step Cache Accesses</h3>
            <span className="muted small">Inspect tag, set index, hit/miss, and replacement updates (first {events.length} accesses)</span>
          </div>
          <div className="step-controls">
            <button className="btn btn-ghost btn-xs" onClick={() => { setPlaying(false); setStepIdx(0); }}>⏮</button>
            <button className="btn btn-ghost btn-xs" onClick={() => { setPlaying(false); setStepIdx((i) => Math.max(0, i - 1)); }}>◀</button>
            <button className="btn btn-primary btn-xs" onClick={() => setPlaying((p) => !p)}>
              {playing ? "⏸ Pause" : "▶ Play"}
            </button>
            <button className="btn btn-ghost btn-xs" onClick={() => { setPlaying(false); setStepIdx((i) => Math.min(events.length - 1, i + 1)); }}>▶|</button>
            <span className="mono step-counter">{events.length ? `${stepIdx + 1} / ${events.length}` : "0 / 0"}</span>
          </div>
        </div>

        <div className="step-layout">
          <div className="step-feed">
            {events.map((item, i) => {
              const cls = item.hit ? "tag-hit" : item.evicted_tag !== null ? "tag-evict" : "tag-miss";
              const label = item.hit ? "HIT" : item.evicted_tag !== null ? "EVICT" : "MISS";
              return (
                <div
                  key={item.step}
                  className={`feed-item ${i === stepIdx ? "active" : ""}`}
                  onClick={() => { setPlaying(false); setStepIdx(i); }}
                >
                  <span className="muted">#{item.step}</span>
                  <span>{item.op}</span>
                  <span>{item.address_hex}</span>
                  <span className={cls}>{label}</span>
                </div>
              );
            })}
          </div>

          <div className="step-cache-view">
            {ev && (
              <div className={`step-banner ${ev.hit ? "is-hit" : "is-miss"}`}>
                <strong>{ev.hit ? "CACHE HIT" : "CACHE MISS"}</strong> — {ev.op} {ev.address_hex} → Set{" "}
                <strong>{ev.set_index}</strong>, Way <strong>{ev.way_index}</strong>, Tag <strong>{ev.tag_hex}</strong>
                {ev.evicted_tag_hex ? ` · Evicted ${ev.evicted_tag_hex}` : ""}
              </div>
            )}

            <div className="ways-grid">
              {Array.from({ length: maxWays }, (_, w) => {
                const slot = byWay.get(w);
                const activeCls = slot?.is_active ? (ev?.hit ? "active-hit" : "active-miss") : "";
                const orderLbl = slot
                  ? cfg.effective_policy.includes("FIXED")
                    ? "DM"
                    : `Order #${slot.order}`
                  : "Empty";
                return (
                  <div key={w} className={`way-box ${activeCls}`}>
                    <div className="way-head">
                      <span>Way {w}</span>
                      <span>{orderLbl}</span>
                    </div>
                    <div className="way-tag">{slot ? slot.tag_hex : "— EMPTY —"}</div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
