"""
Comprehensive Experimental Evaluation Runner.

Runs all required sweeps across our real-execution workloads:
1. Cache Capacity Sweep: 1 KB, 4 KB, 16 KB, 64 KB (fixed 64 B block, 4-way LRU)
2. Block Size Sweep: 16 B, 32 B, 64 B, 128 B (fixed 4 KB capacity, 4-way LRU)
3. Associativity Sweep: Direct-mapped (1), 2-way, 4-way, 8-way, Fully Associative (fixed 4 KB, 64 B, LRU)
4. Replacement Policy Sweep: LRU, FIFO, RANDOM (fixed 4 KB, 64 B, 4-way & Fully Associative)
5. Anomaly Lab:
   - Larger block size hurting hit rate on fragmented Linked List (fixed 4 KB)
   - Cyclic LRU thrashing (17 blocks on 16-line FA cache: LRU vs FIFO vs Random)
   - Belady's FIFO anomaly (3 vs 4 cache lines on repeating real lookup table loop)
   - Power-of-2 stride conflict thrashing in Matrix Mult ijk (DM vs set-associative)

Outputs:
- traces/*.trace + traces/*.meta.json (representative samples + full metadata)
- results/sweep_*.csv + results/anomaly_*.csv + results/all_experiments.csv
- results/summary.json (for instant loading in the Web UI)
- results/graphs/*.png (high-DPI matplotlib figures for the report)
"""

from __future__ import annotations

import csv
import json
import os
import sys
import time
from collections import OrderedDict
from typing import Dict, List

# Allow running directly as `python experiments/run_experiments.py`
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from simulator.cache import CacheConfig, CacheSimulator
from simulator.tracer import save_trace
from workloads.registry import WORKLOAD_CATALOG, generate_workload_trace, iter_workload_trace

TRACES_DIR = os.path.join(PROJECT_ROOT, "traces")
# Save complete physical .trace files up to 500,000 accesses; larger workloads
# store a clearly-labeled prefix sample on disk and stream full traces on demand.
SAVE_TRACE_FULL_LIMIT = 500_000
SAVE_TRACE_SAMPLE_LINES = 2_000
RESULTS_DIR = os.path.join(PROJECT_ROOT, "results")
GRAPHS_DIR = os.path.join(RESULTS_DIR, "graphs")

# Consistent publication palette
PALETTE = {
    "matrix_mult:ijk": "#e11d48",
    "matrix_mult:ikj": "#059669",
    "sorting:merge_sort": "#2563eb",
    "sorting:quick_sort": "#7c3aed",
    "array_vs_list:array": "#0ea5e9",
    "array_vs_list:linked_list": "#f59e0b",
    "search:linear_search": "#14b8a6",
    "search:binary_search": "#ec4899",
}

LABELS = {
    "matrix_mult:ijk": "MatMul ijk",
    "matrix_mult:ikj": "MatMul ikj",
    "sorting:merge_sort": "Merge Sort",
    "sorting:quick_sort": "Quick Sort",
    "array_vs_list:array": "Array Traversal",
    "array_vs_list:linked_list": "Linked List Traversal",
    "search:linear_search": "Linear Search",
    "search:binary_search": "Binary Search",
}

# Primary experimental configurations
CAPACITIES = [1024, 4096, 16384, 65536]         # 1 KB, 4 KB, 16 KB, 64 KB
BLOCK_SIZES = [16, 32, 64, 128]                 # 16 B, 32 B, 64 B, 128 B
ASSOCIATIVITIES = [1, 2, 4, 8, "fully"]         # DM, 2-way, 4-way, 8-way, FA
POLICIES = ["LRU", "FIFO", "RANDOM"]

EVAL_TARGETS = [
    ("matrix_mult", "ijk"),
    ("matrix_mult", "ikj"),
    ("sorting", "merge_sort"),
    ("sorting", "quick_sort"),
    ("array_vs_list", "array"),
    ("array_vs_list", "linked_list"),
    ("search", "linear_search"),
    ("search", "binary_search"),
]


def _write_csv(filepath: str, rows: List[Dict[str, object]]) -> None:
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    if not rows:
        return
    fieldnames: List[str] = []
    seen = set()
    for row in rows:
        for k in row.keys():
            if k not in seen:
                seen.add(k)
                fieldnames.append(k)
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _fmt_bytes(b: int) -> str:
    return f"{b // 1024} KB" if b >= 1024 else f"{b} B"


def _run_belady_frames(accesses: list, block_size: int = 64) -> List[Dict[str, object]]:
    """Run FIFO replacement on 3, 4, 5, and 6 fully-associative cache lines."""
    rows = []
    for lines in (2, 3, 4, 5, 6):
        cache: OrderedDict[int, None] = OrderedDict()
        hits = 0
        misses = 0
        for _, addr in accesses:
            tag = addr // block_size
            if tag in cache:
                hits += 1
            else:
                misses += 1
                if len(cache) >= lines:
                    cache.popitem(last=False)
                cache[tag] = None
        total = len(accesses)
        rows.append({
            "lines": lines,
            "capacity_bytes": lines * block_size,
            "policy": "FIFO",
            "total_accesses": total,
            "hits": hits,
            "misses": misses,
            "hit_rate_pct": round(hits * 100.0 / total, 4),
            "miss_rate_pct": round(misses * 100.0 / total, 4),
        })
    return rows


def generate_all_traces() -> List[Dict[str, object]]:
    """
    Generate and save complete traces for all practically manageable workloads
    (<= SAVE_TRACE_FULL_LIMIT accesses) via streaming, and clearly marked prefix
    samples for huge workloads so multi-GB/TB files are never written to disk.
    """
    os.makedirs(TRACES_DIR, exist_ok=True)
    index = []
    for wid, spec in WORKLOAD_CATALOG.items():
        for var in spec["variants"]:
            for sz in spec["sizes"]:
                _, meta, _ = generate_workload_trace(wid, var["id"], sz["id"])
                expected_total = int(meta.input_params.get("expected_total_accesses", meta.trace_length))
                save_limit = None if expected_total <= SAVE_TRACE_FULL_LIMIT else SAVE_TRACE_SAMPLE_LINES
                fname = f"{wid}_{var['id']}_{sz['id']}.trace"
                fpath = os.path.join(TRACES_DIR, fname)
                stream = iter_workload_trace(wid, var["id"], sz["id"], count=save_limit)
                saved = save_trace(
                    fpath,
                    stream,
                    metadata=meta,
                    max_lines=save_limit,
                    expected_total_accesses=expected_total,
                )
                is_sample = saved < expected_total
                entry = meta.to_dict()
                entry["filename"] = fname
                entry["size_id"] = sz["id"]
                entry["saved_lines"] = saved
                entry["expected_total_accesses"] = expected_total
                entry["is_sample"] = is_sample
                entry["trace_type"] = "SAMPLE" if is_sample else "FULL"
                index.append(entry)
    with open(os.path.join(TRACES_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, indent=2)
    return index


def _style_ax(ax: plt.Axes, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_title(title, fontsize=12, fontweight="bold", pad=10, color="#0f172a")
    ax.set_xlabel(xlabel, fontsize=10, fontweight="bold", color="#334155")
    ax.set_ylabel(ylabel, fontsize=10, fontweight="bold", color="#334155")
    ax.grid(True, linestyle="--", alpha=0.45, color="#94a3b8")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#cbd5e1")
    ax.spines["bottom"].set_color("#cbd5e1")
    ax.tick_params(colors="#334155", labelsize=9)


def build_graphs(
    cap_rows: List[dict],
    blk_rows: List[dict],
    assoc_rows: List[dict],
    pol_rows: List[dict],
    anomaly_block_rows: List[dict],
    anomaly_thrash_rows: List[dict],
    belady_rows: List[dict],
    size_cmp_rows: List[dict],
) -> List[str]:
    os.makedirs(GRAPHS_DIR, exist_ok=True)
    plt.rcParams["font.family"] = "DejaVu Sans"
    saved_files: List[str] = []

    def _save(name: str) -> None:
        path = os.path.join(GRAPHS_DIR, name)
        plt.tight_layout()
        plt.savefig(path, dpi=180, bbox_inches="tight", facecolor="white")
        plt.close()
        saved_files.append(name)

    # 1. Capacity Sweep (large size)
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    x_labels = [_fmt_bytes(c) for c in CAPACITIES]
    x_pos = np.arange(len(CAPACITIES))
    for wid, vid in EVAL_TARGETS:
        key = f"{wid}:{vid}"
        ys = [
            r["miss_rate_pct"]
            for r in cap_rows
            if r["workload_id"] == wid and r["variant_id"] == vid and r["size_id"] == "large"
        ]
        if len(ys) == len(CAPACITIES):
            ax.plot(x_pos, ys, marker="o", linewidth=2.3, markersize=6, label=LABELS[key], color=PALETTE[key])
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels)
    ax.set_ylim(-2, 105)
    _style_ax(ax, "Effect of Cache Capacity on Miss Rate (64 B Block, 4-Way LRU, Large Input)", "Total Cache Capacity", "Miss Rate (%)")
    ax.legend(ncol=2, fontsize=8.5, frameon=True, facecolor="white", edgecolor="#e2e8f0")
    _save("capacity_sweep.png")

    # 2. Block Size Sweep (large size, fixed 4 KB)
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    x_labels = [f"{b} B" for b in BLOCK_SIZES]
    x_pos = np.arange(len(BLOCK_SIZES))
    for wid, vid in EVAL_TARGETS:
        key = f"{wid}:{vid}"
        ys = [
            r["miss_rate_pct"]
            for r in blk_rows
            if r["workload_id"] == wid and r["variant_id"] == vid and r["size_id"] == "large"
        ]
        if len(ys) == len(BLOCK_SIZES):
            ax.plot(x_pos, ys, marker="s", linewidth=2.3, markersize=6, label=LABELS[key], color=PALETTE[key])
    ax.set_xticks(x_pos)
    ax.set_xticklabels(x_labels)
    ax.set_ylim(-2, 105)
    _style_ax(ax, "Effect of Block Size on Miss Rate (4 KB Cache, 4-Way LRU, Large Input)", "Cache Block Size", "Miss Rate (%)")
    ax.legend(ncol=2, fontsize=8.5, frameon=True, facecolor="white", edgecolor="#e2e8f0")
    _save("block_size_sweep.png")

    # 3. Associativity Sweep (large size, fixed 4 KB, 64 B)
    fig, ax = plt.subplots(figsize=(9.5, 5.2))
    assoc_labels = ["DM (1-way)", "2-way", "4-way", "8-way", "Fully Assoc."]
    x_pos = np.arange(len(ASSOCIATIVITIES))
    for wid, vid in EVAL_TARGETS:
        key = f"{wid}:{vid}"
        ys = [
            r["miss_rate_pct"]
            for r in assoc_rows
            if r["workload_id"] == wid and r["variant_id"] == vid and r["size_id"] == "large"
        ]
        if len(ys) == len(ASSOCIATIVITIES):
            ax.plot(x_pos, ys, marker="^", linewidth=2.3, markersize=6.5, label=LABELS[key], color=PALETTE[key])
    ax.set_xticks(x_pos)
    ax.set_xticklabels(assoc_labels)
    ax.set_ylim(-2, 105)
    _style_ax(ax, "Effect of Associativity on Miss Rate (4 KB Cache, 64 B Block, LRU, Large Input)", "Cache Organization / Associativity", "Miss Rate (%)")
    ax.legend(ncol=2, fontsize=8.5, frameon=True, facecolor="white", edgecolor="#e2e8f0")
    _save("associativity_sweep.png")

    # 4. Replacement Policy Comparison (4 KB, 64 B, 4-way, grouped bar)
    fig, ax = plt.subplots(figsize=(10.5, 5.2))
    x_pos = np.arange(len(EVAL_TARGETS))
    w = 0.26
    pol_colors = {"LRU": "#0ea5e9", "FIFO": "#f59e0b", "RANDOM": "#8b5cf6"}
    for i, pol in enumerate(POLICIES):
        ys = [
            next(
                r["hit_rate_pct"]
                for r in pol_rows
                if r["workload_id"] == wid and r["variant_id"] == vid and r["size_id"] == "large" and r["policy_key"] == pol
            )
            for wid, vid in EVAL_TARGETS
        ]
        ax.bar(x_pos + (i - 1) * w, ys, width=w, label=pol, color=pol_colors[pol], edgecolor="white", linewidth=0.5)
    ax.set_xticks(x_pos)
    ax.set_xticklabels([LABELS[f"{w_}:{v_}"] for w_, v_ in EVAL_TARGETS], rotation=22, ha="right")
    ax.set_ylim(0, 105)
    _style_ax(ax, "Replacement Policy Comparison — Hit Rate (4 KB, 64 B, 4-Way, Large Input)", "Workload Variant", "Hit Rate (%)")
    ax.legend(frameon=True, facecolor="white", edgecolor="#e2e8f0")
    _save("replacement_policy.png")

    # 5. 3C Miss Breakdown (stacked bar at 4 KB, 64 B, 4-way LRU, large size)
    fig, ax = plt.subplots(figsize=(10.2, 5.2))
    comp_pct, cap_pct, conf_pct = [], [], []
    for wid, vid in EVAL_TARGETS:
        r = next(
            row for row in assoc_rows
            if row["workload_id"] == wid and row["variant_id"] == vid and row["size_id"] == "large" and row["associativity"] == 4
        )
        tot_m = max(1, r["misses"])
        comp_pct.append(r["compulsory_misses"] * 100.0 / tot_m)
        cap_pct.append(r["capacity_misses"] * 100.0 / tot_m)
        conf_pct.append(r["conflict_misses"] * 100.0 / tot_m)
    x_pos = np.arange(len(EVAL_TARGETS))
    ax.bar(x_pos, comp_pct, color="#3b82f6", label="Compulsory (Cold)")
    ax.bar(x_pos, cap_pct, bottom=comp_pct, color="#f59e0b", label="Capacity")
    bot2 = [comp_pct[i] + cap_pct[i] for i in range(len(EVAL_TARGETS))]
    ax.bar(x_pos, conf_pct, bottom=bot2, color="#e11d48", label="Conflict")
    ax.set_xticks(x_pos)
    ax.set_xticklabels([LABELS[f"{w_}:{v_}"] for w_, v_ in EVAL_TARGETS], rotation=22, ha="right")
    ax.set_ylim(0, 105)
    _style_ax(ax, "3C Miss Classification Breakdown (4 KB, 64 B, 4-Way LRU, Large Input)", "Workload Variant", "Share of Total Misses (%)")
    ax.legend(ncol=3, loc="upper center", bbox_to_anchor=(0.5, 1.01), frameon=True, facecolor="white")
    _save("miss_breakdown_3c.png")

    # 6. Counter-Intuitive Anomalies (3-panel showcase!)
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.4))

    # Panel A: Block Size Paradox (Linked List vs Array at 4 KB)
    ax = axes[0]
    bs_vals = [16, 32, 64, 128]
    ll_y = [r["miss_rate_pct"] for r in anomaly_block_rows if r["variant_id"] == "linked_list"]
    ar_y = [r["miss_rate_pct"] for r in anomaly_block_rows if r["variant_id"] == "array"]
    ax.plot(range(len(bs_vals)), ll_y, marker="o", linewidth=2.4, color="#f59e0b", label="Linked List (Heap)")
    ax.plot(range(len(bs_vals)), ar_y, marker="s", linewidth=2.4, color="#0ea5e9", label="Array (Contiguous)")
    ax.set_xticks(range(len(bs_vals)))
    ax.set_xticklabels([f"{b}B" for b in bs_vals])
    _style_ax(ax, "A. Block Size Paradox (4 KB)", "Block Size", "Miss Rate (%)")
    ax.legend(fontsize=8)

    # Panel B: LRU Thrashing (Cyclic 17 blocks on 16-line FA)
    ax = axes[1]
    pols = [r["policy_key"] for r in anomaly_thrash_rows]
    hits_y = [r["hit_rate_pct"] for r in anomaly_thrash_rows]
    bars = ax.bar(pols, hits_y, color=["#e11d48", "#f59e0b", "#10b981"], width=0.55)
    for bar, val in zip(bars, hits_y):
        ax.text(bar.get_x() + bar.get_width() / 2, val + 0.35, f"{val:.2f}%", ha="center", va="bottom", fontsize=9, fontweight="bold")
    ax.set_ylim(0, max(10, max(hits_y) + 2.5))
    _style_ax(ax, "B. Cyclic LRU Thrashing (17 vs 16)", "Replacement Policy", "Hit Rate (%)")

    # Panel C: Belady's Anomaly under FIFO
    ax = axes[2]
    frames = [r["lines"] for r in belady_rows]
    b_miss = [r["miss_rate_pct"] for r in belady_rows]
    ax.plot(frames, b_miss, marker="D", linewidth=2.4, color="#7c3aed", markersize=7)
    for f_n, m_v in zip(frames, b_miss):
        ax.text(f_n, m_v + 2.0, f"{m_v:.1f}%", ha="center", fontsize=8, fontweight="bold", color="#5b21b6")
    ax.set_xticks(frames)
    ax.set_xticklabels([f"{f} lines" for f in frames])
    ax.set_ylim(30, 108)
    _style_ax(ax, "C. Belady's Anomaly (FIFO)", "Cache Capacity (Lines)", "Miss Rate (%)")

    _save("anomaly_showcase.png")

    # 7. Algorithm Variant & Input Size Comparison (Small vs Large at 16 KB, 64 B, 4-way LRU)
    fig, ax = plt.subplots(figsize=(10.2, 5.0))
    x_pos = np.arange(len(EVAL_TARGETS))
    w = 0.36
    small_hr = [
        next(r["hit_rate_pct"] for r in size_cmp_rows if r["workload_id"] == wid and r["variant_id"] == vid and r["size_id"] == "small")
        for wid, vid in EVAL_TARGETS
    ]
    large_hr = [
        next(r["hit_rate_pct"] for r in size_cmp_rows if r["workload_id"] == wid and r["variant_id"] == vid and r["size_id"] == "large")
        for wid, vid in EVAL_TARGETS
    ]
    ax.bar(x_pos - w / 2, small_hr, width=w, label="Small Input", color="#38bdf8")
    ax.bar(x_pos + w / 2, large_hr, width=w, label="Large Input", color="#0284c7")
    ax.set_xticks(x_pos)
    ax.set_xticklabels([LABELS[f"{w_}:{v_}"] for w_, v_ in EVAL_TARGETS], rotation=22, ha="right")
    ax.set_ylim(0, 105)
    _style_ax(ax, "Hit Rate: Small vs. Large Input Sizes (16 KB, 64 B Block, 4-Way LRU)", "Workload Variant", "Hit Rate (%)")
    ax.legend(frameon=True, facecolor="white")
    _save("input_size_comparison.png")

    return saved_files


def run_all() -> dict:
    t0 = time.time()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    os.makedirs(GRAPHS_DIR, exist_ok=True)

    print("[1/5] Generating representative traces from real workload executions...")
    trace_index = generate_all_traces()
    print(f"      Saved {len(trace_index)} trace samples to {TRACES_DIR}")

    # Cache all traces needed for sweeps
    loaded_traces = {}
    for wid, vid in EVAL_TARGETS:
        for sz in ("small", "large"):
            loaded_traces[(wid, vid, sz)] = generate_workload_trace(wid, vid, sz)

    cap_rows: List[dict] = []
    blk_rows: List[dict] = []
    assoc_rows: List[dict] = []
    pol_rows: List[dict] = []
    size_cmp_rows: List[dict] = []
    all_rows: List[dict] = []

    print("[2/5] Running Capacity, Block Size, Associativity, and Policy sweeps...")
    for wid, vid in EVAL_TARGETS:
        for sz in ("small", "large"):
            trace, meta, _ = loaded_traces[(wid, vid, sz)]
            base_extra = {
                "workload_id": wid,
                "variant_id": vid,
                "variant_label": LABELS[f"{wid}:{vid}"],
                "category": meta.category,
                "size_id": sz,
                "size_label": meta.size_label,
            }

            # Sweep 1: Capacity (64 B, 4-way, LRU)
            for cap in CAPACITIES:
                cfg = CacheConfig(capacity_bytes=cap, block_size_bytes=64, associativity=4, replacement_policy="LRU")
                res = CacheSimulator(cfg).run(trace, compute_3c=(sz == "large"), timeline_points=1, spatial_bucket_count=0)
                row = res.to_flat_csv_row({**base_extra, "sweep": "capacity"})
                cap_rows.append(row)
                all_rows.append(row)
                if cap == 16384:
                    size_cmp_rows.append(row)

            # Sweep 2: Block Size (4 KB, 4-way, LRU)
            for blk in BLOCK_SIZES:
                cfg = CacheConfig(capacity_bytes=4096, block_size_bytes=blk, associativity=4, replacement_policy="LRU")
                res = CacheSimulator(cfg).run(trace, compute_3c=False, timeline_points=1, spatial_bucket_count=0)
                row = res.to_flat_csv_row({**base_extra, "sweep": "block_size"})
                blk_rows.append(row)
                all_rows.append(row)

            # Sweep 3: Associativity (4 KB, 64 B, LRU)
            for assoc in ASSOCIATIVITIES:
                cfg = CacheConfig(capacity_bytes=4096, block_size_bytes=64, associativity=assoc, replacement_policy="LRU")
                res = CacheSimulator(cfg).run(trace, compute_3c=(sz == "large"), timeline_points=1, spatial_bucket_count=0)
                row = res.to_flat_csv_row({**base_extra, "sweep": "associativity", "assoc_label": "Fully" if assoc == "fully" else f"{assoc}-way"})
                assoc_rows.append(row)
                all_rows.append(row)

            # Sweep 4: Replacement Policy (4 KB, 64 B, 4-way)
            for pol in POLICIES:
                cfg = CacheConfig(capacity_bytes=4096, block_size_bytes=64, associativity=4, replacement_policy=pol, random_seed=42)
                res = CacheSimulator(cfg).run(trace, compute_3c=False, timeline_points=1, spatial_bucket_count=0)
                row = res.to_flat_csv_row({**base_extra, "sweep": "replacement_policy", "policy_key": pol})
                pol_rows.append(row)
                all_rows.append(row)

    print("[3/5] Running Anomaly Lab experiments...")
    # Anomaly 1: Larger block size degrading miss rate on Linked List vs Array (4 KB, 4-way LRU, large)
    anomaly_block_rows: List[dict] = []
    for vid in ("linked_list", "array"):
        trace, meta, _ = loaded_traces[("array_vs_list", vid, "large")]
        for blk in BLOCK_SIZES:
            cfg = CacheConfig(capacity_bytes=4096, block_size_bytes=blk, associativity=4, replacement_policy="LRU")
            res = CacheSimulator(cfg).run(trace, compute_3c=True, timeline_points=1, spatial_bucket_count=0)
            anomaly_block_rows.append(
                res.to_flat_csv_row({
                    "anomaly": "block_size_paradox",
                    "workload_id": "array_vs_list",
                    "variant_id": vid,
                    "size_label": meta.size_label,
                })
            )

    # Anomaly 2: Cyclic LRU thrashing (17 blocks against 16-line 1 KB FA cache)
    thrash_trace, thrash_meta, _ = generate_workload_trace("cyclic_anomaly", "cyclic_thrash", "small")
    anomaly_thrash_rows: List[dict] = []
    for pol in POLICIES:
        cfg = CacheConfig(capacity_bytes=1024, block_size_bytes=64, associativity="fully", replacement_policy=pol, random_seed=42)
        res = CacheSimulator(cfg).run(thrash_trace, compute_3c=False, timeline_points=1, spatial_bucket_count=0)
        anomaly_thrash_rows.append(
            res.to_flat_csv_row({
                "anomaly": "cyclic_lru_thrashing",
                "workload_id": "cyclic_anomaly",
                "variant_id": "cyclic_thrash",
                "policy_key": pol,
            })
        )

    # Anomaly 3: Belady's FIFO anomaly (3 vs 4 lines)
    belady_trace, belady_meta, _ = generate_workload_trace("cyclic_anomaly", "belady_fifo", "small")
    belady_rows = _run_belady_frames(belady_trace, block_size=64)

    # Anomaly 4: Direct-mapped conflict thrashing on Matrix Mult ijk 64x64 (16 KB, 64 B)
    mm_ijk_trace, _, _ = loaded_traces[("matrix_mult", "ijk", "large")]
    mm_ikj_trace, _, _ = loaded_traces[("matrix_mult", "ikj", "large")]
    anomaly_conflict_rows: List[dict] = []
    for label, tr in (("ijk", mm_ijk_trace), ("ikj", mm_ikj_trace)):
        for assoc in (1, 2, 4, 8, "fully"):
            cfg = CacheConfig(capacity_bytes=16384, block_size_bytes=64, associativity=assoc, replacement_policy="LRU")
            res = CacheSimulator(cfg).run(tr, compute_3c=True, timeline_points=1, spatial_bucket_count=0)
            anomaly_conflict_rows.append(
                res.to_flat_csv_row({
                    "anomaly": "power_of_2_conflict_thrashing",
                    "workload_id": "matrix_mult",
                    "variant_id": label,
                    "assoc_label": "Fully" if assoc == "fully" else f"{assoc}-way",
                })
            )

    print("[4/5] Writing CSV files and generating matplotlib graphs...")
    _write_csv(os.path.join(RESULTS_DIR, "sweep_capacity.csv"), cap_rows)
    _write_csv(os.path.join(RESULTS_DIR, "sweep_block_size.csv"), blk_rows)
    _write_csv(os.path.join(RESULTS_DIR, "sweep_associativity.csv"), assoc_rows)
    _write_csv(os.path.join(RESULTS_DIR, "sweep_replacement_policy.csv"), pol_rows)
    _write_csv(os.path.join(RESULTS_DIR, "anomaly_block_size_paradox.csv"), anomaly_block_rows)
    _write_csv(os.path.join(RESULTS_DIR, "anomaly_cyclic_lru_thrash.csv"), anomaly_thrash_rows)
    _write_csv(os.path.join(RESULTS_DIR, "anomaly_belady_fifo.csv"), belady_rows)
    _write_csv(os.path.join(RESULTS_DIR, "anomaly_conflict_thrashing.csv"), anomaly_conflict_rows)
    _write_csv(os.path.join(RESULTS_DIR, "all_experiments.csv"), all_rows)

    graph_files = build_graphs(
        cap_rows,
        blk_rows,
        assoc_rows,
        pol_rows,
        anomaly_block_rows,
        anomaly_thrash_rows,
        belady_rows,
        size_cmp_rows,
    )

    elapsed = round(time.time() - t0, 2)
    summary = {
        "generated_at_epoch": time.time(),
        "elapsed_seconds": elapsed,
        "capacities": CAPACITIES,
        "block_sizes": BLOCK_SIZES,
        "associativities": ["fully" if a == "fully" else int(a) for a in ASSOCIATIVITIES],
        "policies": POLICIES,
        "total_runs": len(all_rows) + len(anomaly_block_rows) + len(anomaly_thrash_rows) + len(belady_rows) + len(anomaly_conflict_rows),
        "graphs": graph_files,
        "sweeps": {
            "capacity": cap_rows,
            "block_size": blk_rows,
            "associativity": assoc_rows,
            "replacement_policy": pol_rows,
            "size_comparison": size_cmp_rows,
        },
        "anomalies": {
            "block_size_paradox": anomaly_block_rows,
            "cyclic_lru_thrashing": anomaly_thrash_rows,
            "belady_fifo": belady_rows,
            "conflict_thrashing": anomaly_conflict_rows,
        },
        "traces": trace_index,
    }
    with open(os.path.join(RESULTS_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"[5/5] Done in {elapsed}s! {summary['total_runs']} total simulations executed.")
    print(f"      CSVs -> {RESULTS_DIR}")
    print(f"      Graphs -> {GRAPHS_DIR} ({len(graph_files)} PNG files)")
    return summary


if __name__ == "__main__":
    run_all()
