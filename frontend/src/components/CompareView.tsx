"use client";

import React from "react";
import { CompareResponse, WorkloadSpec } from "@/types/cache";
import { BarChart } from "./Charts";

const fmtNum = (n: number) => n.toLocaleString("en-US");

export function CompareView({
  catalog,
  cmpWorkload,
  onCmpWorkloadChange,
  cmpSize,
  onCmpSizeChange,
  cmpCustomSize,
  onCmpCustomSizeChange,
  onRunCompare,
  data,
  theme,
}: {
  catalog: WorkloadSpec[];
  cmpWorkload: string;
  onCmpWorkloadChange: (id: string) => void;
  cmpSize: string;
  onCmpSizeChange: (id: string) => void;
  cmpCustomSize: number;
  onCmpCustomSizeChange: (n: number) => void;
  onRunCompare: () => void;
  data: CompareResponse | null;
  theme: "light" | "dark";
}) {
  const spec = catalog.find((w) => w.id === cmpWorkload);
  const delta = data ? (data.b.result.hit_rate - data.a.result.hit_rate) * 100 : 0;
  const winner =
    data && delta > 0.01
      ? data.b.metadata.variant_name
      : data && delta < -0.01
      ? data.a.metadata.variant_name
      : "Tie";

  return (
    <>
      <div className="panel-header">
        <div>
          <h2>Compare Algorithm Variants</h2>
          <p className="muted">Select any workload and input size below to compare both implementations on the exact same dataset.</p>
        </div>
      </div>

      <div className="card cmp-controls-bar">
        <label className="field">
          <span>Workload to Compare</span>
          <select value={cmpWorkload} onChange={(e) => onCmpWorkloadChange(e.target.value)}>
            {catalog.map((w) => (
              <option key={w.id} value={w.id}>
                [{w.category}] {w.name}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Input Size</span>
          <select value={cmpSize} onChange={(e) => onCmpSizeChange(e.target.value)}>
            {spec?.sizes.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
            <option value="custom">Custom Size…</option>
          </select>
        </label>

        {cmpSize === "custom" && spec?.custom_size ? (
          <label className="field">
            <span>{spec.custom_size.label}</span>
            <input
              type="number"
              min={spec.custom_size.min}
              max={spec.custom_size.max}
              step={spec.custom_size.step || 1}
              value={Number.isNaN(cmpCustomSize) ? "" : cmpCustomSize}
              onChange={(e) => onCmpCustomSizeChange(Number(e.target.value))}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  onRunCompare();
                }
              }}
            />
          </label>
        ) : (
          <div />
        )}

        <button type="button" className="btn btn-primary" onClick={onRunCompare}>
          Run Comparison
        </button>
      </div>

      {data && (
        <>
          <div className="compare-cards">
            {[data.a, data.b].map((side, idx) => (
              <React.Fragment key={side.metadata.variant_id}>
                {idx === 1 && (
                  <div className="cmp-vs">
                    {winner}
                    <div className="mono">+{Math.abs(delta).toFixed(2)}%</div>
                  </div>
                )}
                <div className="card">
                  <div className="card-header">
                    <div>
                      <h3>{side.metadata.variant_name}</h3>
                      <span className="muted small">
                        {side.metadata.workload_name} · {side.metadata.size_label}
                      </span>
                    </div>
                    <span className="badge">{(side.result.hit_rate * 100).toFixed(2)}% hit</span>
                  </div>
                  <div className="cmp-stat-grid">
                    <div className="cmp-stat">
                      <div className="lbl">Total Accesses</div>
                      <div className="val">{fmtNum(side.result.total_accesses)}</div>
                    </div>
                    <div className="cmp-stat">
                      <div className="lbl">Hits / Misses</div>
                      <div className="val" style={{ fontSize: 13.5 }}>
                        {fmtNum(side.result.hits)} / {fmtNum(side.result.misses)}
                      </div>
                    </div>
                    <div className="cmp-stat">
                      <div className="lbl">Hit Rate</div>
                      <div className="val" style={{ color: "var(--hit)" }}>
                        {(side.result.hit_rate * 100).toFixed(2)}%
                      </div>
                    </div>
                    <div className="cmp-stat">
                      <div className="lbl">Miss Rate</div>
                      <div className="val" style={{ color: "var(--miss)" }}>
                        {(side.result.miss_rate * 100).toFixed(2)}%
                      </div>
                    </div>
                  </div>
                </div>
              </React.Fragment>
            ))}
          </div>

          <div className="card">
            <div className="card-header">
              <h3>Hit Rate &amp; Miss Rate Comparison</h3>
            </div>
            <BarChart
              categories={["Hit Rate (%)", "Miss Rate (%)"]}
              groups={[
                {
                  label: data.a.metadata.variant_name,
                  color: "#e11d48",
                  values: [data.a.result.hit_rate * 100, data.a.result.miss_rate * 100],
                },
                {
                  label: data.b.metadata.variant_name,
                  color: "#059669",
                  values: [data.b.result.hit_rate * 100, data.b.result.miss_rate * 100],
                },
              ]}
              theme={theme}
            />
          </div>
        </>
      )}
    </>
  );
}
