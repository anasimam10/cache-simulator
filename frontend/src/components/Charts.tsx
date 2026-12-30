"use client";

import React, { useEffect, useRef, useState } from "react";

export interface LineSeries {
  label: string;
  color: string;
  values: number[];
  width?: number;
}

export interface BarGroup {
  label: string;
  color: string;
  values: number[];
}

export function LineChart({
  xLabels,
  series,
  yMin = 0,
  yMax = 100,
  yUnit = "%",
  height = 240,
  showLegend = true,
  theme,
}: {
  xLabels: string[];
  series: LineSeries[];
  yMin?: number;
  yMax?: number;
  yUnit?: string;
  height?: number;
  showLegend?: boolean;
  theme: "light" | "dark";
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; html: string } | null>(null);
  const hoverPointsRef = useRef<{ x: number; y: number; label: string; xLbl: string; val: number; color: string }[]>([]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !canvas.parentElement) return;

    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = Math.max(260, Math.floor(canvas.parentElement!.getBoundingClientRect().width));
      canvas.width = w * dpr;
      canvas.height = height * dpr;
      canvas.style.width = `${w}px`;
      canvas.style.height = `${height}px`;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, height);

      const isLight = theme === "light";
      const textCol = isLight ? "#334155" : "#cbd5e1";
      const mutedCol = isLight ? "#64748b" : "#94a3b8";
      const gridCol = isLight ? "rgba(148,163,184,0.28)" : "rgba(148,163,184,0.16)";

      const pad = { top: showLegend ? 32 : 16, right: 18, bottom: 32, left: 46 };
      const pw = w - pad.left - pad.right;
      const ph = height - pad.top - pad.bottom;

      ctx.font = "11px ui-monospace, Consolas, monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let i = 0; i <= 4; i++) {
        const val = yMin + ((yMax - yMin) * i) / 4;
        const y = pad.top + ph - (ph * i) / 4;
        ctx.strokeStyle = gridCol;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(pad.left + pw, y);
        ctx.stroke();
        ctx.fillStyle = mutedCol;
        ctx.fillText(`${Math.round(val * 10) / 10}${yUnit}`, pad.left - 6, y);
      }

      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      const xStep = xLabels.length > 1 ? pw / (xLabels.length - 1) : 0;
      const stride = Math.max(1, Math.ceil(xLabels.length / 8));
      xLabels.forEach((lbl, i) => {
        if (i % stride !== 0 && i !== xLabels.length - 1) return;
        const x = xLabels.length > 1 ? pad.left + i * xStep : pad.left + pw / 2;
        ctx.fillStyle = mutedCol;
        ctx.fillText(lbl, x, pad.top + ph + 8);
      });

      if (showLegend && series.length > 0) {
        let lx = pad.left;
        ctx.font = "11px -apple-system, Segoe UI, sans-serif";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        for (const s of series) {
          const tw = ctx.measureText(s.label).width + 22;
          if (lx + tw > w - 10) break;
          ctx.fillStyle = s.color;
          ctx.fillRect(lx, 7, 10, 8);
          ctx.fillStyle = textCol;
          ctx.fillText(s.label, lx + 14, 11);
          lx += tw + 6;
        }
      }

      const pts: typeof hoverPointsRef.current = [];
      for (const s of series) {
        ctx.strokeStyle = s.color;
        ctx.lineWidth = s.width || 2.3;
        ctx.beginPath();
        s.values.forEach((v, i) => {
          const x = xLabels.length > 1 ? pad.left + i * xStep : pad.left + pw / 2;
          const y = pad.top + ph - ((v - yMin) / Math.max(1e-6, yMax - yMin)) * ph;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
          pts.push({ x, y, label: s.label, xLbl: xLabels[i], val: v, color: s.color });
        });
        ctx.stroke();

        if (s.values.length <= 12) {
          ctx.fillStyle = s.color;
          s.values.forEach((v, i) => {
            const x = xLabels.length > 1 ? pad.left + i * xStep : pad.left + pw / 2;
            const y = pad.top + ph - ((v - yMin) / Math.max(1e-6, yMax - yMin)) * ph;
            ctx.beginPath();
            ctx.arc(x, y, 3.8, 0, Math.PI * 2);
            ctx.fill();
          });
        }
      }
      hoverPointsRef.current = pts;
    };

    draw();
    window.addEventListener("resize", draw);
    return () => window.removeEventListener("resize", draw);
  }, [xLabels, series, yMin, yMax, yUnit, height, showLegend, theme]);

  return (
    <div style={{ width: "100%", position: "relative" }}>
      <canvas
        ref={canvasRef}
        style={{ width: "100%", display: "block" }}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const mx = e.clientX - rect.left;
          const my = e.clientY - rect.top;
          let best = null;
          let bestD = 26;
          for (const p of hoverPointsRef.current) {
            const d = Math.hypot(p.x - mx, p.y - my);
            if (d < bestD) {
              bestD = d;
              best = p;
            }
          }
          if (best) {
            setTip({
              x: e.clientX + 12,
              y: e.clientY - 36,
              html: `${best.label} · ${best.xLbl}: ${best.val.toFixed(2)}${yUnit}`,
            });
          } else {
            setTip(null);
          }
        }}
        onMouseLeave={() => setTip(null)}
      />
      {tip && (
        <div className="chart-tooltip" style={{ left: tip.x, top: tip.y }}>
          {tip.html}
        </div>
      )}
    </div>
  );
}

export function BarChart({
  categories,
  groups,
  yMax = 100,
  yUnit = "%",
  height = 250,
  theme,
}: {
  categories: string[];
  groups: BarGroup[];
  yMax?: number;
  yUnit?: string;
  height?: number;
  theme: "light" | "dark";
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [tip, setTip] = useState<{ x: number; y: number; html: string } | null>(null);
  const rectsRef = useRef<{ x: number; y: number; w: number; h: number; cat: string; gLabel: string; val: number }[]>([]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !canvas.parentElement) return;

    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = Math.max(260, Math.floor(canvas.parentElement!.getBoundingClientRect().width));
      canvas.width = w * dpr;
      canvas.height = height * dpr;
      canvas.style.width = `${w}px`;
      canvas.style.height = `${height}px`;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, height);

      const isLight = theme === "light";
      const textCol = isLight ? "#334155" : "#cbd5e1";
      const mutedCol = isLight ? "#64748b" : "#94a3b8";
      const gridCol = isLight ? "rgba(148,163,184,0.28)" : "rgba(148,163,184,0.16)";

      const pad = { top: 30, right: 16, bottom: 48, left: 46 };
      const pw = w - pad.left - pad.right;
      const ph = height - pad.top - pad.bottom;

      ctx.font = "11px ui-monospace, Consolas, monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (let i = 0; i <= 4; i++) {
        const val = (yMax * i) / 4;
        const y = pad.top + ph - (ph * i) / 4;
        ctx.strokeStyle = gridCol;
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(pad.left + pw, y);
        ctx.stroke();
        ctx.fillStyle = mutedCol;
        ctx.fillText(`${Math.round(val)}${yUnit}`, pad.left - 6, y);
      }

      let lx = pad.left;
      ctx.font = "11px -apple-system, Segoe UI, sans-serif";
      ctx.textAlign = "left";
      for (const g of groups) {
        ctx.fillStyle = g.color;
        ctx.fillRect(lx, 7, 10, 8);
        ctx.fillStyle = textCol;
        ctx.fillText(g.label, lx + 14, 11);
        lx += ctx.measureText(g.label).width + 32;
      }

      const slotW = pw / Math.max(1, categories.length);
      const groupW = slotW * 0.7;
      const barW = Math.max(8, groupW / Math.max(1, groups.length) - 3);
      const rects: typeof rectsRef.current = [];

      categories.forEach((cat, ci) => {
        const baseX = pad.left + ci * slotW + (slotW - groupW) / 2;
        groups.forEach((g, gi) => {
          const val = g.values[ci] || 0;
          const bh = (val / Math.max(1e-6, yMax)) * ph;
          const x = baseX + gi * (barW + 3);
          const y = pad.top + ph - bh;
          ctx.fillStyle = g.color;
          ctx.fillRect(x, y, barW, bh);
          rects.push({ x, y, w: barW, h: bh, cat, gLabel: g.label, val });
        });

        ctx.save();
        ctx.translate(pad.left + ci * slotW + slotW / 2, pad.top + ph + 8);
        if (categories.length > 5) ctx.rotate(-0.28);
        ctx.textAlign = categories.length > 5 ? "right" : "center";
        ctx.textBaseline = "top";
        ctx.fillStyle = mutedCol;
        ctx.font = "11px -apple-system, Segoe UI, sans-serif";
        ctx.fillText(cat, 0, 0);
        ctx.restore();
      });
      rectsRef.current = rects;
    };

    draw();
    window.addEventListener("resize", draw);
    return () => window.removeEventListener("resize", draw);
  }, [categories, groups, yMax, yUnit, height, theme]);

  return (
    <div style={{ width: "100%", position: "relative" }}>
      <canvas
        ref={canvasRef}
        style={{ width: "100%", display: "block" }}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const mx = e.clientX - rect.left;
          const my = e.clientY - rect.top;
          const hit = rectsRef.current.find((r) => mx >= r.x && mx <= r.x + r.w && my >= r.y && my <= r.y + r.h);
          if (hit) {
            setTip({
              x: e.clientX + 12,
              y: e.clientY - 36,
              html: `${hit.gLabel} · ${hit.cat}: ${hit.val.toFixed(2)}${yUnit}`,
            });
          } else {
            setTip(null);
          }
        }}
        onMouseLeave={() => setTip(null)}
      />
      {tip && (
        <div className="chart-tooltip" style={{ left: tip.x, top: tip.y }}>
          {tip.html}
        </div>
      )}
    </div>
  );
}
