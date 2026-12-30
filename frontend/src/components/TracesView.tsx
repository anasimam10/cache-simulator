"use client";

import React, { useEffect, useState } from "react";
import { CacheConfigInput, TraceIndexEntry, TracePreviewResponse } from "@/types/cache";

const fmtNum = (n: number) => n.toLocaleString("en-US");
const fmtSize = (bytes: number) => {
  if (bytes >= 1024 ** 4) return `${(bytes / 1024 ** 4).toFixed(2)} TiB`;
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(2)} GiB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${bytes} B`;
};

const PAGE_SIZE_OPTIONS = [100, 250, 500, 1000, 2000, 5000];

export function TracesView({
  traces,
  activeFile,
  onSelectFile,
  onLoadPage,
  preview,
  loading,
  error,
  config,
}: {
  traces: TraceIndexEntry[];
  activeFile: string | null;
  onSelectFile: (fname: string) => void;
  onLoadPage: (fname: string, offset: number, limit: number, source: "full" | "saved") => void;
  preview: TracePreviewResponse | null;
  loading?: boolean;
  error?: string | null;
  config: CacheConfigInput;
}) {
  const [downloading, setDownloading] = useState(false);
  const [downloadMsg, setDownloadMsg] = useState<string | null>(null);
  const [jumpInput, setJumpInput] = useState("1");

  const numLines = config.capacity_bytes / config.block_size_bytes;
  const assoc = config.associativity === "fully" ? numLines : config.associativity;
  const numSets = numLines / assoc;
  const offBits = Math.log2(config.block_size_bytes);
  const idxBits = numSets > 1 ? Math.log2(numSets) : 0;

  const meta = preview?.metadata;
  const activeEntry = traces.find((t) => t.filename === activeFile);

  const offset = preview?.offset ?? 0;
  const limit = preview?.limit ?? 100;
  const source: "full" | "saved" = preview?.source ?? "full";
  const counts = preview?.counts;
  const expectedTotal =
    counts?.expected_total_accesses ??
    Number(meta?.input_params?.expected_total_accesses || meta?.trace_length || preview?.total_lines_in_file || 0);
  const expectedReads = counts?.expected_reads ?? Number(meta?.input_params?.expected_reads ?? meta?.reads ?? 0);
  const expectedWrites = counts?.expected_writes ?? Number(meta?.input_params?.expected_writes ?? meta?.writes ?? 0);
  const savedInFile = counts?.saved_lines_in_file ?? preview?.total_lines_in_file ?? 0;
  const totalLines = preview?.total_lines ?? expectedTotal;
  const canDownloadFull = preview?.can_download_full ?? true;
  const estimatedFullBytes = preview?.estimated_full_bytes ?? expectedTotal * 13;
  const isSavedComplete = savedInFile >= expectedTotal;
  const currentPage = totalLines > 0 ? Math.floor(offset / limit) + 1 : 0;
  const totalPages = totalLines > 0 ? Math.ceil(totalLines / limit) : 0;
  const rangeStart = preview && preview.preview.length > 0 ? preview.preview[0].index : 0;
  const rangeEnd = preview && preview.preview.length > 0 ? preview.preview[preview.preview.length - 1].index : 0;

  useEffect(() => {
    setJumpInput(String(offset + 1));
    setDownloadMsg(null);
  }, [activeFile, offset]);

  const triggerDownload = async (opts?: { startLine?: number; maxLines?: number }) => {
    if (!preview || !meta) return;
    setDownloading(true);
    setDownloadMsg(null);
    try {
      const resolvedSizeId =
        activeEntry?.size_id ||
        (activeFile ? activeFile.replace(/\.trace$/, "").split("_").pop() : undefined) ||
        "small";
      const body: Record<string, unknown> = {
        mode: "workload",
        workload_id: meta.workload_id,
        variant_id: meta.variant_id,
        size_id: resolvedSizeId,
      };
      if (opts?.startLine !== undefined) body.start_line = opts.startLine;
      if (opts?.maxLines !== undefined) body.max_lines = opts.maxLines;

      const res = await fetch("/api/download-trace", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        let msg = `Download failed (HTTP ${res.status})`;
        try {
          const errJson = await res.json();
          if (errJson?.detail) msg = String(errJson.detail);
        } catch {
          // ignore parse errors
        }
        setDownloadMsg(msg);
        return;
      }
      const blob = await res.blob();
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/);
      const fname = match ? match[1] : preview.filename;
      const traceType = res.headers.get("X-Trace-Type") || "TRACE";
      const exported = Number(res.headers.get("X-Exported-Lines") || 0);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      if (exported > 0) {
        setDownloadMsg(`Downloaded ${traceType} trace: ${fmtNum(exported)} lines (${fname}).`);
      }
    } catch {
      setDownloadMsg("Network error while streaming trace download.");
    } finally {
      setDownloading(false);
    }
  };

  const goToOffset = (nextOffset: number, nextLimit = limit, nextSource = source) => {
    if (!activeFile) return;
    const clamped = Math.max(0, Math.min(nextOffset, Math.max(0, totalLines - 1)));
    onLoadPage(activeFile, clamped, nextLimit, nextSource);
  };

  const handleJump = (e: React.FormEvent) => {
    e.preventDefault();
    const lineNum = Number(jumpInput.replace(/,/g, "").trim());
    if (!Number.isFinite(lineNum) || lineNum < 1) return;
    goToOffset(Math.floor(lineNum) - 1);
  };

  return (
    <>
      <div className="panel-header">
        <div>
          <h2>Generated Memory-Access Traces</h2>
          <p className="muted">
            Inspect any portion of the complete logical trace with server-side pagination, decoded using your current cache settings.
          </p>
        </div>
      </div>

      <div className="trace-layout">
        <div className="card">
          <div className="card-header"><h3>Trace Files</h3></div>
          <div className="trace-list">
            {traces.map((t) => {
              const fullLen = Number(t.expected_total_accesses || t.input_params?.expected_total_accesses || t.trace_length);
              const savedLen = Number(t.saved_lines || 0);
              const isSample = savedLen > 0 && savedLen < fullLen;
              return (
                <div
                  key={t.filename}
                  className={`trace-item ${activeFile === t.filename ? "active" : ""}`}
                  onClick={() => onSelectFile(t.filename)}
                >
                  <strong>{t.workload_name} — {t.variant_name}</strong>
                  <span>
                    {t.size_label} · {fmtNum(fullLen)} accesses
                    {isSample ? ` (disk: ${fmtNum(savedLen)} sample)` : savedLen > 0 ? " (disk: full)" : ""}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3>{preview?.filename || "Select a trace file"}</h3>
              {preview && (
                <span className="muted small">
                  {preview.is_complete_logical_trace
                    ? `Complete logical trace · Showing #${fmtNum(rangeStart)}–#${fmtNum(rangeEnd)} of ${fmtNum(totalLines)} accesses`
                    : `Saved file (${isSavedComplete ? "FULL" : "SAMPLE"}) · Showing #${fmtNum(rangeStart)}–#${fmtNum(rangeEnd)} of ${fmtNum(savedInFile)} saved (${fmtNum(expectedTotal)} full workload)`}
                </span>
              )}
            </div>
            {preview && (
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <a className="btn btn-ghost btn-xs" href={`/api/traces/${encodeURIComponent(preview.filename)}?download=1`}>
                  {isSavedComplete ? `Saved Full (${fmtNum(savedInFile)}) ↓` : `Saved Sample (${fmtNum(savedInFile)}) ↓`}
                </a>
                {canDownloadFull ? (
                  <button
                    type="button"
                    className="btn btn-primary btn-xs"
                    onClick={() => triggerDownload()}
                    disabled={downloading}
                  >
                    {downloading ? "Streaming…" : "Download Full Trace ↓"}
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-primary btn-xs"
                    onClick={() => triggerDownload({ startLine: offset, maxLines: limit })}
                    disabled={downloading}
                    title={`Full trace is ~${fmtSize(estimatedFullBytes)} — exceeds safe single-file export limit`}
                  >
                    {downloading ? "Streaming…" : `Download Page Slice (${fmtNum(limit)}) ↓`}
                  </button>
                )}
              </div>
            )}
          </div>

          {preview && !canDownloadFull && (
            <div
              className="small"
              style={{
                marginBottom: 12,
                padding: "8px 12px",
                borderRadius: 8,
                border: "1px solid rgba(217, 119, 6, 0.35)",
                background: "var(--warn-soft)",
                color: "var(--text-strong)",
              }}
            >
              <strong>Large workload safety protection:</strong> Full trace has{" "}
              <span className="mono">{fmtNum(expectedTotal)}</span> accesses (~
              <span className="mono">{fmtSize(estimatedFullBytes)}</span>), which is too large for a single browser download.
              Use pagination below to browse any range of the complete logical trace, or click{" "}
              <strong>Download Page Slice</strong> to export the current range.
            </div>
          )}

          {(downloadMsg || error) && (
            <div
              className="small"
              style={{
                marginBottom: 12,
                padding: "8px 12px",
                borderRadius: 8,
                border: error ? "1px solid var(--miss)" : "1px solid var(--border)",
                background: error ? "var(--miss-soft)" : "var(--bg-subtle)",
                color: error ? "var(--miss)" : "var(--text-strong)",
              }}
            >
              {error || downloadMsg}
            </div>
          )}

          {meta && (
            <div className="meta-grid">
              <div className="cmp-stat"><div className="lbl">Workload</div><div className="val" style={{ fontSize: 13 }}>{meta.workload_name}</div></div>
              <div className="cmp-stat"><div className="lbl">Variant</div><div className="val" style={{ fontSize: 13 }}>{meta.variant_name}</div></div>
              <div className="cmp-stat"><div className="lbl">Input Size</div><div className="val" style={{ fontSize: 13 }}>{meta.size_label}</div></div>
              <div className="cmp-stat">
                <div className="lbl">Full Logical Accesses</div>
                <div className="val" style={{ fontSize: 13 }}>{fmtNum(expectedTotal)}</div>
              </div>
              <div className="cmp-stat">
                <div className="lbl">Full R / W</div>
                <div className="val" style={{ fontSize: 13 }}>
                  {fmtNum(expectedReads)} / {fmtNum(expectedWrites)}
                </div>
              </div>
              <div className="cmp-stat">
                <div className="lbl">Saved File ({isSavedComplete ? "FULL" : "SAMPLE"})</div>
                <div className="val" style={{ fontSize: 13 }}>{fmtNum(savedInFile)} lines</div>
              </div>
            </div>
          )}

          {preview && (
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 10,
                marginBottom: 12,
                padding: "8px 10px",
                border: "1px solid var(--border)",
                borderRadius: 9,
                background: "var(--bg-subtle)",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <select
                  className="mini-select"
                  value={source}
                  onChange={(e) => goToOffset(0, limit, e.target.value as "full" | "saved")}
                  title="Choose between complete logical trace or saved file on disk"
                >
                  <option value="full">Complete Logical Trace</option>
                  <option value="saved">Saved File ({isSavedComplete ? "Full" : `${fmtNum(savedInFile)} sample`})</option>
                </select>
                <select
                  className="mini-select"
                  value={limit}
                  onChange={(e) => goToOffset(offset, Number(e.target.value), source)}
                  title="Rows per page"
                >
                  {PAGE_SIZE_OPTIONS.map((sz) => (
                    <option key={sz} value={sz}>
                      {fmtNum(sz)} / page
                    </option>
                  ))}
                </select>
              </div>

              <div className="step-controls">
                <button
                  type="button"
                  className="btn btn-ghost btn-xs"
                  disabled={loading || offset <= 0}
                  onClick={() => goToOffset(0)}
                  title="First page"
                >
                  ⏮
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-xs"
                  disabled={loading || offset <= 0}
                  onClick={() => goToOffset(Math.max(0, offset - limit))}
                >
                  ◀ Prev
                </button>
                <span className="mono small" style={{ padding: "0 6px" }}>
                  Page {fmtNum(currentPage)} / {fmtNum(totalPages)}
                </span>
                <button
                  type="button"
                  className="btn btn-ghost btn-xs"
                  disabled={loading || !preview.has_more}
                  onClick={() => goToOffset(offset + limit)}
                >
                  Next ▶
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-xs"
                  disabled={loading || !preview.has_more}
                  onClick={() => goToOffset(Math.max(0, (totalPages - 1) * limit))}
                  title="Last page"
                >
                  ⏭
                </button>
              </div>

              <form onSubmit={handleJump} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <input
                  type="text"
                  inputMode="numeric"
                  value={jumpInput}
                  onChange={(e) => setJumpInput(e.target.value)}
                  aria-label="Go to access number"
                  placeholder="Access #"
                  className="mono"
                  style={{
                    width: 130,
                    padding: "4px 8px",
                    fontSize: 12,
                    borderRadius: 7,
                    border: "1px solid var(--border)",
                    background: "var(--bg-card)",
                    color: "var(--text-strong)",
                  }}
                />
                <button type="submit" className="btn btn-ghost btn-xs" disabled={loading}>
                  Go
                </button>
              </form>
            </div>
          )}

          {preview && (
            <div className="table-wrap" style={{ opacity: loading ? 0.65 : 1 }}>
              <table className="data-table mono">
                <thead>
                  <tr><th>#</th><th>Op</th><th>Byte Address</th><th>Tag (Hex)</th><th>Set Index</th><th>Offset</th></tr>
                </thead>
                <tbody>
                  {preview.preview.map((row) => {
                    const addr = row.address >>> 0;
                    const off = addr & (config.block_size_bytes - 1);
                    const blk = addr >>> offBits;
                    const idx = idxBits > 0 ? blk & (numSets - 1) : 0;
                    const tag = blk >>> idxBits;
                    return (
                      <tr key={row.index}>
                        <td>{fmtNum(row.index)}</td>
                        <td className={row.op === "R" ? "tag-hit" : "tag-evict"}>{row.op}</td>
                        <td>{row.address_hex}</td>
                        <td>0x{tag.toString(16).toUpperCase()}</td>
                        <td>{idx}</td>
                        <td>{off}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
