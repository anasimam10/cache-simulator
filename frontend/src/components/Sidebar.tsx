"use client";

import React from "react";
import { Associativity, CacheConfigInput, ReplacementPolicy, WorkloadSpec } from "@/types/cache";

interface SidebarProps {
  config: CacheConfigInput;
  onConfigChange: (next: CacheConfigInput) => void;
  catalog: WorkloadSpec[];
  sourceMode: "workload" | "custom";
  onSourceModeChange: (m: "workload" | "custom") => void;
  workloadId: string;
  onWorkloadChange: (id: string) => void;
  variantId: string;
  onVariantChange: (id: string) => void;
  sizeId: string;
  onSizeChange: (id: string) => void;
  customSize: number;
  onCustomSizeChange: (n: number) => void;
  sizeError?: string | null;
  customTrace: string;
  onCustomTraceChange: (txt: string) => void;
  uploadedFileName: string;
  onUploadFile: (name: string, content: string) => void;
  onRun: () => void;
}

export function Sidebar({
  config,
  onConfigChange,
  catalog,
  sourceMode,
  onSourceModeChange,
  workloadId,
  onWorkloadChange,
  variantId,
  onVariantChange,
  sizeId,
  onSizeChange,
  customSize,
  onCustomSizeChange,
  sizeError,
  customTrace,
  onCustomTraceChange,
  uploadedFileName,
  onUploadFile,
  onRun,
}: SidebarProps) {
  const numLines = config.capacity_bytes / config.block_size_bytes;
  const resolvedAssoc = config.associativity === "fully" ? numLines : config.associativity;
  const numSets = numLines / resolvedAssoc;
  const offBits = Math.log2(config.block_size_bytes);
  const idxBits = numSets > 1 ? Math.log2(numSets) : 0;
  const tagBits = config.address_bits - idxBits - offBits;
  const isDirectMapped = resolvedAssoc === 1;

  const activeSpec = catalog.find((w) => w.id === workloadId);

  const updateConfig = (patch: Partial<CacheConfigInput>) => {
    const next = { ...config, ...patch };
    if (next.block_size_bytes > next.capacity_bytes) {
      next.block_size_bytes = next.capacity_bytes;
    }
    const maxLines = next.capacity_bytes / next.block_size_bytes;
    if (next.associativity !== "fully" && next.associativity > maxLines) {
      next.associativity = "fully";
    }
    onConfigChange(next);
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-section">
        <div className="section-label">Cache Configuration</div>

        <label className="field">
          <span>Total Cache Capacity</span>
          <select
            value={config.capacity_bytes}
            onChange={(e) => updateConfig({ capacity_bytes: Number(e.target.value) })}
          >
            {[256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072, 262144, 524288, 1048576].map((c) => (
              <option key={c} value={c}>
                {c >= 1024 * 1024 ? `${c / (1024 * 1024)} MB` : c >= 1024 ? `${c / 1024} KB` : `${c} B`}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Block Size</span>
          <select
            value={config.block_size_bytes}
            onChange={(e) => updateConfig({ block_size_bytes: Number(e.target.value) })}
          >
            {[16, 32, 64, 128, 256].map((b) => (
              <option key={b} value={b} disabled={b > config.capacity_bytes}>
                {b} B
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Organization / Associativity</span>
          <select
            value={String(config.associativity)}
            onChange={(e) => {
              const v = e.target.value;
              updateConfig({ associativity: v === "fully" ? "fully" : (Number(v) as Associativity) });
            }}
          >
            <option value="1">Direct-Mapped</option>
            <option value="2">2-Way Set-Associative</option>
            <option value="4">4-Way Set-Associative</option>
            <option value="8">8-Way Set-Associative</option>
            <option value="fully">Fully Associative</option>
          </select>
        </label>

        <label className="field">
          <span>Replacement Policy</span>
          <select
            value={config.replacement_policy}
            disabled={isDirectMapped}
            onChange={(e) => updateConfig({ replacement_policy: e.target.value as ReplacementPolicy })}
          >
            <option value="LRU">LRU (Least Recently Used)</option>
            <option value="FIFO">FIFO (First-In, First-Out)</option>
            <option value="RANDOM">Random Replacement</option>
          </select>
          {isDirectMapped && <small className="hint">Fixed by mapping in Direct-Mapped mode</small>}
        </label>

        <div className="bit-summary-mini">
          <div><span className="dot dot-tag" />Tag <strong>{tagBits}b</strong></div>
          <div><span className="dot dot-idx" />Idx <strong>{idxBits}b</strong></div>
          <div><span className="dot dot-off" />Off <strong>{offBits}b</strong></div>
        </div>
        <div className="geo-summary">
          {numLines} lines · {numSets} sets · {resolvedAssoc} way{resolvedAssoc > 1 ? "s" : ""}/set
        </div>
      </div>

      <div className="sidebar-divider" />

      <div className="sidebar-section">
        <div className="section-label">Workload / Trace</div>

        <div className="segmented">
          <button
            type="button"
            className={`seg-btn ${sourceMode === "workload" ? "active" : ""}`}
            onClick={() => onSourceModeChange("workload")}
          >
            Workload
          </button>
          <button
            type="button"
            className={`seg-btn ${sourceMode === "custom" ? "active" : ""}`}
            onClick={() => onSourceModeChange("custom")}
          >
            Trace File
          </button>
        </div>

        {sourceMode === "workload" ? (
          <>
            <label className="field">
              <span>Workload</span>
              <select value={workloadId} onChange={(e) => onWorkloadChange(e.target.value)}>
                {catalog.map((w) => (
                  <option key={w.id} value={w.id}>
                    [{w.category}] {w.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Variant</span>
              <select value={variantId} onChange={(e) => onVariantChange(e.target.value)}>
                {activeSpec?.variants.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Input Size</span>
              <select value={sizeId} onChange={(e) => onSizeChange(e.target.value)}>
                {activeSpec?.sizes.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
                <option value="custom">Custom Size…</option>
              </select>
            </label>

            {sizeId === "custom" && activeSpec?.custom_size && (
              <label className="field">
                <span>{activeSpec.custom_size.label}</span>
                <input
                  type="number"
                  min={activeSpec.custom_size.min}
                  max={activeSpec.custom_size.max}
                  step={activeSpec.custom_size.step || 1}
                  value={Number.isNaN(customSize) ? "" : customSize}
                  onChange={(e) => onCustomSizeChange(Number(e.target.value))}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      onRun();
                    }
                  }}
                />
                {sizeError ? (
                  <small className="hint" style={{ color: "var(--miss)" }}>{sizeError}</small>
                ) : (
                  <small className="muted small">
                    Range: {activeSpec.custom_size.min.toLocaleString()} – {activeSpec.custom_size.max.toLocaleString()} · Press Enter or click Run
                  </small>
                )}
              </label>
            )}
          </>
        ) : (
          <>
            <label className="field">
              <span>Paste Trace (`0xHEX` or `R/W 0xHEX`)</span>
              <textarea
                rows={6}
                value={customTrace}
                placeholder={"0x1000\n0x1004\n0x1008\nR 0x2000\nW 0x1000"}
                onChange={(e) => onCustomTraceChange(e.target.value)}
              />
            </label>
            <label className="btn btn-ghost btn-xs" style={{ cursor: "pointer" }}>
              Upload .trace / .txt File
              <input
                type="file"
                accept=".trace,.txt,.csv"
                style={{ display: "none" }}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const reader = new FileReader();
                  reader.onload = () => onUploadFile(file.name, String(reader.result || ""));
                  reader.readAsText(file);
                }}
              />
            </label>
            {uploadedFileName && <small className="muted small">Loaded: {uploadedFileName}</small>}
          </>
        )}

        <button type="button" className="btn btn-primary btn-block" onClick={onRun}>
          Run Simulation
        </button>
      </div>
    </aside>
  );
}
