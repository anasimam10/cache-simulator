"""
CacheLab API — FastAPI Backend for the Configurable Cache Simulator.

Run locally:
    python app.py
Or with Uvicorn directly:
    uvicorn app:app --host 0.0.0.0 --port 8080 --reload

Interactive Swagger docs:
    http://localhost:8080/docs
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional, Union

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

def _get_base_dir() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return str(sys._MEIPASS)
    return os.path.dirname(os.path.abspath(__file__))


PROJECT_ROOT = _get_base_dir()
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from simulator.cache import CacheConfig, CacheSimulator
from simulator.tracer import count_trace_lines, iter_trace_lines, parse_trace_text
from workloads.registry import (
    WORKLOAD_CATALOG,
    generate_workload_trace,
    get_catalog_json,
    get_workload_trace_meta,
    iter_workload_trace,
)

# Safety guard for single-file HTTP trace downloads (~248 MiB LF at 13 bytes/line)
# Prevents attempting multi-GB / multi-TB exports (e.g., 3200x3200 matrix_mult = ~1.55 TiB).
MAX_FULL_EXPORT_ACCESSES = 20_000_000
BYTES_PER_TRACE_LINE = 13

NEXT_OUT_DIR = os.path.join(PROJECT_ROOT, "frontend", "out")
WEB_DIR = os.path.join(PROJECT_ROOT, "web")
RESULTS_DIR = os.path.join(PROJECT_ROOT, "results")
GRAPHS_DIR = os.path.join(RESULTS_DIR, "graphs")
TRACES_DIR = os.path.join(PROJECT_ROOT, "traces")
DOCS_DIR = os.path.join(PROJECT_ROOT, "docs")


def _safe_join(base_dir: str, rel_path: str) -> str:
    clean = os.path.normpath(rel_path).lstrip("\\/")
    full = os.path.abspath(os.path.join(base_dir, clean))
    if not full.startswith(os.path.abspath(base_dir)):
        raise HTTPException(status_code=403, detail="Path traversal denied")
    return full


# ---------------- Pydantic Request Models ----------------
class CacheConfigPayload(BaseModel):
    capacity_bytes: int = Field(default=4096, ge=64)
    block_size_bytes: int = Field(default=64, ge=4)
    associativity: Union[int, str] = Field(default=4)
    replacement_policy: str = Field(default="LRU")
    address_bits: int = Field(default=32)
    random_seed: int = Field(default=42)
    hit_latency_cycles: float = Field(default=1.0)
    miss_penalty_cycles: float = Field(default=50.0)


class SimulateRequest(BaseModel):
    mode: str = "workload"
    config: CacheConfigPayload = Field(default_factory=CacheConfigPayload)
    workload_id: str = "matrix_mult"
    variant_id: Optional[str] = None
    size_id: str = "small"
    custom_size: Optional[int] = None
    custom_trace: str = ""
    dataset_seed: int = 2026
    compute_3c: bool = True
    event_limit: int = 150


class CompareRequest(BaseModel):
    config: CacheConfigPayload = Field(default_factory=CacheConfigPayload)
    workload_id: str = "matrix_mult"
    size_id: str = "small"
    custom_size: Optional[int] = None
    variant_a: Optional[str] = None
    variant_b: Optional[str] = None
    dataset_seed: int = 2026


class LiveSweepRequest(BaseModel):
    config: CacheConfigPayload = Field(default_factory=CacheConfigPayload)
    workload_id: str = "matrix_mult"
    variant_id: str = "ijk"
    size_id: str = "small"
    custom_size: Optional[int] = None
    sweep_type: str = "capacity"


class LiveSweepBundleRequest(BaseModel):
    mode: str = "workload"
    config: CacheConfigPayload = Field(default_factory=CacheConfigPayload)
    workload_id: str = "matrix_mult"
    variant_id: str = "ijk"
    size_id: str = "small"
    custom_size: Optional[int] = None
    custom_trace: str = ""


class DownloadTraceRequest(BaseModel):
    mode: str = "workload"
    workload_id: str = "matrix_mult"
    variant_id: Optional[str] = None
    size_id: str = "small"
    custom_size: Optional[int] = None
    custom_trace: str = ""
    dataset_seed: int = 2026
    start_line: int = Field(default=0, ge=0)
    max_lines: Optional[int] = Field(default=None, ge=1)


def _build_cache_config(cfg: CacheConfigPayload) -> CacheConfig:
    assoc_raw = cfg.associativity
    if isinstance(assoc_raw, str) and assoc_raw.lower() in ("fully", "full", "fa"):
        assoc: Union[int, str] = "fully"
    else:
        assoc = int(assoc_raw)
    try:
        return CacheConfig(
            capacity_bytes=cfg.capacity_bytes,
            block_size_bytes=cfg.block_size_bytes,
            associativity=assoc,
            replacement_policy=cfg.replacement_policy,
            address_bits=cfg.address_bits,
            random_seed=cfg.random_seed,
            hit_latency_cycles=cfg.hit_latency_cycles,
            miss_penalty_cycles=cfg.miss_penalty_cycles,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _apply_workload_scale(res_dict: Dict[str, Any], meta_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    When a very large workload uses a stride-accurate sampled trace window,
    scale integer access/hit/miss counters to the exact full-run total while
    keeping measured hit_rate, miss_rate, and amat_cycles unchanged.
    """
    params = meta_dict.get("input_params") or {}
    expected_total = int(params.get("expected_total_accesses") or 0)
    sampled_total = int(res_dict.get("total_accesses") or 0)
    if expected_total <= sampled_total or sampled_total <= 0:
        return res_dict

    scale = expected_total / sampled_total
    expected_reads = int(params.get("expected_reads") if params.get("expected_reads") is not None else round(res_dict["reads"] * scale))
    expected_writes = max(0, expected_total - expected_reads)

    hits = int(round(expected_total * res_dict["hit_rate"]))
    misses = expected_total - hits

    r_hit_ratio = (res_dict["read_hits"] / res_dict["reads"]) if res_dict["reads"] > 0 else res_dict["hit_rate"]
    read_hits = min(expected_reads, int(round(expected_reads * r_hit_ratio)))
    write_hits = max(0, min(expected_writes, hits - read_hits))
    # Reconcile exact hits sum
    hits = read_hits + write_hits
    misses = expected_total - hits
    read_misses = max(0, expected_reads - read_hits)
    write_misses = max(0, expected_writes - write_hits)

    orig_m = max(1, res_dict["misses"])
    comp = int(round(misses * (res_dict["compulsory_misses"] / orig_m)))
    cap = int(round(misses * (res_dict["capacity_misses"] / orig_m)))
    conf = max(0, misses - comp - cap)

    res_dict.update({
        "total_accesses": expected_total,
        "reads": expected_reads,
        "writes": expected_writes,
        "hits": hits,
        "misses": misses,
        "read_hits": read_hits,
        "write_hits": write_hits,
        "read_misses": read_misses,
        "write_misses": write_misses,
        "evictions": int(round(res_dict["evictions"] * scale)),
        "compulsory_misses": comp,
        "capacity_misses": cap,
        "conflict_misses": conf,
        "hit_rate": hits / expected_total,
        "miss_rate": misses / expected_total,
    })
    return res_dict


# ---------------- FastAPI App ----------------
app = FastAPI(
    title="CacheLab Configurable Cache Simulator API",
    description="FastAPI backend powering the Next.js CacheLab Studio UI",
    version="2.0.0",
)

allowed_origins = os.environ.get("CORS_ORIGINS", "*").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in allowed_origins],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "X-Trace-Type", "X-Full-Accesses", "X-Exported-Lines", "X-Range-Start", "X-Range-End"],
)


@app.get("/")
def root():
    next_index = os.path.join(NEXT_OUT_DIR, "index.html")
    if os.path.isfile(next_index):
        return FileResponse(next_index, media_type="text/html")
    index_path = os.path.join(WEB_DIR, "index.html")
    if os.path.isfile(index_path):
        return FileResponse(index_path, media_type="text/html")
    return {
        "service": "CacheLab FastAPI Backend",
        "version": "2.0.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/api/info")
def api_info() -> Dict[str, Any]:
    return {
        "service": "CacheLab FastAPI Backend",
        "version": "2.0.0",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/styles.css")
def web_styles():
    return FileResponse(os.path.join(WEB_DIR, "styles.css"), media_type="text/css")


@app.get("/app.js")
def web_script():
    return FileResponse(os.path.join(WEB_DIR, "app.js"), media_type="application/javascript")


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/catalog")
def api_catalog() -> Dict[str, List[dict]]:
    return {"workloads": get_catalog_json()}


@app.get("/api/experiments")
def api_experiments() -> JSONResponse:
    summary_path = os.path.join(RESULTS_DIR, "summary.json")
    if not os.path.isfile(summary_path):
        raise HTTPException(
            status_code=404,
            detail="No experiment summary found. Run `python experiments/run_experiments.py` first.",
        )
    with open(summary_path, "r", encoding="utf-8") as f:
        return JSONResponse(content=json.load(f))


@app.get("/api/traces")
def api_traces() -> Dict[str, List[dict]]:
    idx_path = os.path.join(TRACES_DIR, "index.json")
    if not os.path.isfile(idx_path):
        return {"traces": []}
    with open(idx_path, "r", encoding="utf-8") as f:
        items = json.load(f)
    for item in items:
        if "size_id" not in item and "filename" in item:
            stem = str(item["filename"]).removesuffix(".trace")
            item["size_id"] = stem.rsplit("_", 1)[-1] if "_" in stem else "small"
        params = item.get("input_params") or {}
        expected_total = int(item.get("expected_total_accesses") or params.get("expected_total_accesses") or item.get("trace_length") or 0)
        saved_lines = int(item.get("saved_lines") or 0)
        item["expected_total_accesses"] = expected_total
        item["expected_reads"] = int(params.get("expected_reads", item.get("reads") or 0))
        item["expected_writes"] = int(params.get("expected_writes", item.get("writes") or 0))
        item["is_sample"] = saved_lines < expected_total
        item["estimated_full_bytes"] = expected_total * BYTES_PER_TRACE_LINE
        item["can_download_full"] = expected_total <= MAX_FULL_EXPORT_ACCESSES
        item["max_full_export_accesses"] = MAX_FULL_EXPORT_ACCESSES
    return {"traces": items}


@app.get("/api/traces/{filename}")
def api_trace_detail(
    filename: str,
    download: int = Query(default=0),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=5000),
    source: str = Query(default="full"),
):
    fpath = _safe_join(TRACES_DIR, filename)
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="Trace file not found")
    if download == 1:
        return FileResponse(fpath, filename=os.path.basename(fpath), media_type="text/plain")

    meta: Dict[str, Any] = {}
    meta_path = fpath + ".meta.json"
    if os.path.isfile(meta_path):
        with open(meta_path, "r", encoding="utf-8") as mf:
            meta = json.load(mf)

    params = meta.get("input_params") or {}
    saved_lines_in_file = int(meta.get("saved_lines") or 0)
    if saved_lines_in_file <= 0:
        saved_lines_in_file = count_trace_lines(fpath)
    expected_total = int(meta.get("expected_total_accesses") or params.get("expected_total_accesses") or meta.get("trace_length") or saved_lines_in_file)
    expected_reads = int(params.get("expected_reads", meta.get("reads") or 0))
    expected_writes = int(params.get("expected_writes", meta.get("writes") or 0))
    simulated_sample_accesses = int(params.get("sampled_accesses") or meta.get("trace_length") or saved_lines_in_file)

    stem = os.path.basename(fpath).removesuffix(".trace")
    size_id = stem.rsplit("_", 1)[-1] if "_" in stem else "small"
    workload_id = meta.get("workload_id")
    variant_id = meta.get("variant_id")
    seed = int(params.get("seed", 2026))

    use_full = source.lower() != "saved" and workload_id in WORKLOAD_CATALOG and bool(variant_id)
    supports_seek = False
    if use_full:
        try:
            full_meta = get_workload_trace_meta(workload_id, variant_id, size_id=size_id, seed=seed)
            supports_seek = bool(full_meta.get("supports_random_seek"))
            expected_total = int(full_meta["expected_total_accesses"])
            expected_reads = int(full_meta["expected_reads"])
            expected_writes = int(full_meta["expected_writes"])
            total_lines = expected_total
            page_iter = iter_workload_trace(
                workload_id,
                variant_id,
                size_id=size_id,
                seed=seed,
                start=offset,
                count=limit,
            )
            page_source = "full"
        except ValueError:
            use_full = False

    if not use_full:
        total_lines = saved_lines_in_file
        page_iter = iter_trace_lines(fpath, offset=offset, limit=limit)
        page_source = "saved"
        supports_seek = False

    preview = [
        {"index": offset + i + 1, "op": op, "address": addr, "address_hex": f"0x{addr:08X}"}
        for i, (op, addr) in enumerate(page_iter)
    ]

    is_sample_view = page_source == "saved" and saved_lines_in_file < expected_total
    return {
        "filename": filename,
        "source": page_source,
        "metadata": meta,
        "offset": offset,
        "limit": limit,
        "total_lines": total_lines,
        "total_lines_in_file": saved_lines_in_file,
        "has_more": (offset + len(preview)) < total_lines,
        "is_sample": is_sample_view,
        "is_complete_logical_trace": page_source == "full",
        "supports_random_seek": supports_seek,
        "estimated_full_bytes": expected_total * BYTES_PER_TRACE_LINE,
        "can_download_full": expected_total <= MAX_FULL_EXPORT_ACCESSES,
        "max_full_export_accesses": MAX_FULL_EXPORT_ACCESSES,
        "counts": {
            "expected_total_accesses": expected_total,
            "expected_reads": expected_reads,
            "expected_writes": expected_writes,
            "saved_lines_in_file": saved_lines_in_file,
            "simulated_sample_accesses": simulated_sample_accesses,
        },
        "preview": preview,
    }


@app.get("/api/csv-list")
def api_csv_list() -> Dict[str, List[str]]:
    if not os.path.isdir(RESULTS_DIR):
        return {"files": []}
    return {"files": sorted(f for f in os.listdir(RESULTS_DIR) if f.endswith(".csv"))}


@app.get("/api/csv/{filename}")
def api_csv_download(filename: str):
    fpath = _safe_join(RESULTS_DIR, filename)
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="CSV file not found")
    return FileResponse(fpath, filename=os.path.basename(fpath), media_type="text/csv")


@app.get("/api/report")
def api_report(doc: str = Query(default="report")) -> Dict[str, str]:
    fname = "TRACE_METHODOLOGY.md" if doc == "methodology" else "TECHNICAL_REPORT.md"
    fpath = os.path.join(DOCS_DIR, fname)
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="Document not found")
    with open(fpath, "r", encoding="utf-8") as f:
        return {"filename": fname, "markdown": f.read()}


@app.get("/graphs/{filename}")
def get_graph(filename: str):
    fpath = _safe_join(GRAPHS_DIR, filename)
    if not os.path.isfile(fpath):
        raise HTTPException(status_code=404, detail="Graph not found")
    return FileResponse(fpath, media_type="image/png")


@app.post("/api/simulate")
def api_simulate(req: SimulateRequest) -> Dict[str, Any]:
    cfg = _build_cache_config(req.config)
    if req.mode == "custom":
        accesses = parse_trace_text(req.custom_trace)
        if not accesses:
            raise HTTPException(status_code=400, detail="No valid memory addresses found in custom trace.")
        meta: Dict[str, Any] = {
            "workload_id": "custom",
            "workload_name": "Custom Trace",
            "variant_id": "custom",
            "variant_name": "User-Provided Sequence",
            "category": "Custom",
            "size_label": f"{len(accesses):,} accesses",
            "trace_length": len(accesses),
            "expected_locality": "Custom sequence supplied directly for interactive inspection.",
        }
    else:
        if req.workload_id not in WORKLOAD_CATALOG:
            raise HTTPException(status_code=400, detail=f"Unknown workload_id: {req.workload_id}")
        vid = req.variant_id or WORKLOAD_CATALOG[req.workload_id]["variants"][0]["id"]
        try:
            accesses, meta_obj, _ = generate_workload_trace(
                req.workload_id, vid, req.size_id, seed=req.dataset_seed, custom_size=req.custom_size
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        meta = meta_obj.to_dict()

    result = CacheSimulator(cfg).run(
        accesses,
        compute_3c=req.compute_3c,
        record_events_limit=max(0, min(req.event_limit, 400)),
        timeline_points=60,
        spatial_bucket_count=0,
    )
    res_dict = _apply_workload_scale(result.to_dict(include_events=True), meta)
    return {"metadata": meta, "result": res_dict}


@app.post("/api/compare")
def api_compare(req: CompareRequest) -> Dict[str, Any]:
    cfg = _build_cache_config(req.config)
    if req.workload_id not in WORKLOAD_CATALOG:
        raise HTTPException(status_code=400, detail=f"Unknown workload_id: {req.workload_id}")
    spec = WORKLOAD_CATALOG[req.workload_id]
    v_a = req.variant_a or spec["variants"][0]["id"]
    v_b = req.variant_b or spec["variants"][1]["id"]
    try:
        trace_a, meta_a, _ = generate_workload_trace(
            req.workload_id, v_a, req.size_id, seed=req.dataset_seed, custom_size=req.custom_size
        )
        trace_b, meta_b, _ = generate_workload_trace(
            req.workload_id, v_b, req.size_id, seed=req.dataset_seed, custom_size=req.custom_size
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    meta_a_dict = meta_a.to_dict()
    meta_b_dict = meta_b.to_dict()
    res_a = CacheSimulator(cfg).run(trace_a, compute_3c=True, record_events_limit=0, timeline_points=50, spatial_bucket_count=0)
    res_b = CacheSimulator(cfg).run(trace_b, compute_3c=True, record_events_limit=0, timeline_points=50, spatial_bucket_count=0)
    return {
        "workload": spec["name"],
        "size_id": req.size_id,
        "config": cfg.to_dict(),
        "a": {"metadata": meta_a_dict, "result": _apply_workload_scale(res_a.to_dict(include_events=False), meta_a_dict)},
        "b": {"metadata": meta_b_dict, "result": _apply_workload_scale(res_b.to_dict(include_events=False), meta_b_dict)},
    }


@app.post("/api/live-sweep")
def api_live_sweep(req: LiveSweepRequest) -> Dict[str, Any]:
    try:
        trace, meta, _ = generate_workload_trace(
            req.workload_id, req.variant_id, req.size_id, custom_size=req.custom_size
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    base_dict = req.config.model_dump()
    rows: List[Dict[str, Any]] = []
    if req.sweep_type == "capacity":
        for cap in (512, 1024, 2048, 4096, 8192, 16384, 32768, 65536):
            cfg = _build_cache_config(CacheConfigPayload(**{**base_dict, "capacity_bytes": cap}))
            res = CacheSimulator(cfg).run(trace, compute_3c=True, timeline_points=1, spatial_bucket_count=0)
            rows.append({"label": f"{cap // 1024} KB" if cap >= 1024 else f"{cap} B", "value": cap, **res.to_flat_csv_row()})
    elif req.sweep_type == "block_size":
        cap = req.config.capacity_bytes
        for blk in (16, 32, 64, 128):
            if blk > cap:
                continue
            cfg = _build_cache_config(CacheConfigPayload(**{**base_dict, "block_size_bytes": blk}))
            res = CacheSimulator(cfg).run(trace, compute_3c=True, timeline_points=1, spatial_bucket_count=0)
            rows.append({"label": f"{blk} B", "value": blk, **res.to_flat_csv_row()})
    elif req.sweep_type == "associativity":
        max_lines = req.config.capacity_bytes // req.config.block_size_bytes
        opts: List[Union[int, str]] = [a for a in (1, 2, 4, 8) if a < max_lines] + ["fully"]
        for a in opts:
            cfg = _build_cache_config(CacheConfigPayload(**{**base_dict, "associativity": a}))
            res = CacheSimulator(cfg).run(trace, compute_3c=True, timeline_points=1, spatial_bucket_count=0)
            rows.append({"label": "Fully" if a == "fully" else f"{a}-way", "value": a, **res.to_flat_csv_row()})
    elif req.sweep_type == "replacement_policy":
        for pol in ("LRU", "FIFO", "RANDOM"):
            cfg = _build_cache_config(CacheConfigPayload(**{**base_dict, "replacement_policy": pol}))
            res = CacheSimulator(cfg).run(trace, compute_3c=True, timeline_points=1, spatial_bucket_count=0)
            rows.append({"label": pol, "value": pol, **res.to_flat_csv_row()})

    return {"sweep_type": req.sweep_type, "metadata": meta.to_dict(), "rows": rows}


@app.post("/api/download-trace")
def api_download_trace(req: DownloadTraceRequest):
    if req.mode == "custom":
        accesses = parse_trace_text(req.custom_trace)
        if not accesses:
            raise HTTPException(status_code=400, detail="No valid memory addresses in custom trace.")
        total_available = len(accesses)
        actual_start = min(req.start_line, total_available)
        remaining = max(0, total_available - actual_start)
        export_count = remaining if req.max_lines is None else min(remaining, req.max_lines)
        is_slice = (actual_start > 0) or (export_count < total_available)
        trace_type = "SLICE" if is_slice else "FULL"
        fname = "custom_trace.trace"
        header = [
            "# workload=custom variant=custom",
            f"# trace_type={trace_type}",
            f"# full_workload_accesses={total_available} saved_lines={export_count}",
            f"# range_start={actual_start + 1 if export_count > 0 else 0} range_end={actual_start + export_count}",
            "# format: <R|W> <HEX_BYTE_ADDRESS>",
        ]
        stream_iter = iter(accesses[actual_start:actual_start + export_count])
    else:
        if req.workload_id not in WORKLOAD_CATALOG:
            raise HTTPException(status_code=400, detail=f"Unknown workload_id: {req.workload_id}")
        vid = req.variant_id or WORKLOAD_CATALOG[req.workload_id]["variants"][0]["id"]
        try:
            meta_info = get_workload_trace_meta(
                req.workload_id,
                vid,
                req.size_id,
                seed=req.dataset_seed,
                custom_size=req.custom_size,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        total_available = int(meta_info["expected_total_accesses"])
        expected_reads = int(meta_info["expected_reads"])
        expected_writes = int(meta_info["expected_writes"])
        actual_start = min(req.start_line, total_available)
        remaining = max(0, total_available - actual_start)

        if req.max_lines is None:
            if remaining > MAX_FULL_EXPORT_ACCESSES:
                est_gib = remaining * BYTES_PER_TRACE_LINE / (1024 ** 3)
                lim_mib = MAX_FULL_EXPORT_ACCESSES * BYTES_PER_TRACE_LINE / (1024 ** 2)
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"Full trace has {remaining:,} accesses (~{est_gib:,.1f} GiB), "
                        f"which exceeds the safe single-file download limit of "
                        f"{MAX_FULL_EXPORT_ACCESSES:,} accesses (~{lim_mib:,.0f} MiB). "
                        f"Use pagination in the Traces tab to inspect any part of the complete logical trace, "
                        f"or request a slice using start_line and max_lines."
                    ),
                )
            export_count = remaining
        else:
            export_count = min(remaining, req.max_lines)
            if export_count > MAX_FULL_EXPORT_ACCESSES:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"Requested slice of {export_count:,} lines exceeds the safe download limit "
                        f"of {MAX_FULL_EXPORT_ACCESSES:,} lines."
                    ),
                )

        is_slice = (actual_start > 0) or (export_count < total_available)
        trace_type = "SLICE" if is_slice else "FULL"
        safe_size = str(meta_info["size_label"]).replace(" ", "_").replace(",", "").replace("×", "x")
        suffix = f"_slice_{actual_start + 1}_{actual_start + export_count}" if is_slice else ""
        fname = f"{req.workload_id}_{vid}_{safe_size}{suffix}.trace"
        header = [
            f"# workload={meta_info['workload_id']} variant={meta_info['variant_id']} size={meta_info['size_label']}",
            f"# trace_type={trace_type}",
            f"# full_workload_accesses={total_available} saved_lines={export_count}",
            f"# range_start={actual_start + 1 if export_count > 0 else 0} range_end={actual_start + export_count}",
            f"# expected_reads={expected_reads} expected_writes={expected_writes}",
            f"# addressing_model: {meta_info['addressing_model']}",
            *(
                [
                    f"# note: partial slice of complete logical workload ({total_available:,} total accesses); "
                    f"exported {export_count:,} lines starting at access #{actual_start + 1:,}."
                ]
                if is_slice
                else []
            ),
            "# format: <R|W> <HEX_BYTE_ADDRESS>",
        ]
        stream_iter = iter_workload_trace(
            req.workload_id,
            vid,
            req.size_id,
            seed=req.dataset_seed,
            custom_size=req.custom_size,
            start=actual_start,
            count=export_count,
        )

    def _stream_lines():
        yield ("\n".join(header) + "\n").encode("utf-8")
        chunk: List[str] = []
        chunk_size = 10000
        for op, addr in stream_iter:
            chunk.append(f"{op} 0x{addr:08X}")
            if len(chunk) >= chunk_size:
                yield ("\n".join(chunk) + "\n").encode("utf-8")
                chunk.clear()
        if chunk:
            yield ("\n".join(chunk) + "\n").encode("utf-8")
            chunk.clear()

    return StreamingResponse(
        _stream_lines(),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "X-Trace-Type": trace_type,
            "X-Full-Accesses": str(total_available),
            "X-Exported-Lines": str(export_count),
            "X-Range-Start": str(actual_start + 1 if export_count > 0 else 0),
            "X-Range-End": str(actual_start + export_count),
        },
    )


@app.post("/api/live-sweep-bundle")
def api_live_sweep_bundle(req: LiveSweepBundleRequest) -> Dict[str, Any]:
    if req.mode == "custom":
        accesses = parse_trace_text(req.custom_trace)
        if not accesses:
            raise HTTPException(status_code=400, detail="No valid memory addresses in custom trace.")
        meta_dict: Dict[str, Any] = {
            "workload_id": "custom",
            "workload_name": "Custom Trace",
            "variant_id": "custom",
            "variant_name": "User-Provided Sequence",
            "size_label": f"{len(accesses):,} accesses",
            "trace_length": len(accesses),
            "input_params": {"expected_total_accesses": len(accesses)},
        }
    else:
        try:
            accesses, meta_obj, _ = generate_workload_trace(
                req.workload_id, req.variant_id, req.size_id, custom_size=req.custom_size
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        meta_dict = meta_obj.to_dict()

    expected_total = int((meta_dict.get("input_params") or {}).get("expected_total_accesses") or 0)
    full_total = expected_total if expected_total > len(accesses) else len(accesses)

    # Cap per-config sweep trace to 80,000 accesses so 22+ live sweep configs
    # finish in ~2-4 seconds even for 100k / 5120x5120 / V=4000 datasets (no proxy timeout!)
    sweep_accesses = accesses[:80_000] if len(accesses) > 80_000 else accesses

    def _run_cached_sweep(label: str, cfg_obj: CacheConfig) -> Dict[str, Any]:
        # Deduplicate identical cache configs across the 4 sweeps (saves 3 full runs!)
        key = (cfg_obj.capacity_bytes, cfg_obj.block_size_bytes, int(cfg_obj.associativity), cfg_obj.replacement_policy, cfg_obj.random_seed)
        if key not in local_memo:
            r = CacheSimulator(cfg_obj).run(sweep_accesses, compute_3c=False, timeline_points=0, spatial_bucket_count=0)
            hits = int(round(full_total * r.hit_rate))
            misses = full_total - hits
            local_memo[key] = {
                "hit_rate_pct": round(r.hit_rate * 100.0, 4),
                "miss_rate_pct": round(r.miss_rate * 100.0, 4),
                "amat_cycles": round(r.amat_cycles, 2),
                "hits": hits,
                "misses": misses,
                "total_accesses": full_total,
            }
        return {"label": label, **local_memo[key]}

    local_memo: Dict[tuple, Dict[str, Any]] = {}
    base_dict = req.config.model_dump()
    cap = req.config.capacity_bytes
    blk = req.config.block_size_bytes
    assoc_raw = req.config.associativity

    cap_rows = []
    for c in (512, 1024, 2048, 4096, 8192, 16384, 32768, 65536, 131072, 262144, 524288, 1048576):
        if c < blk:
            continue
        c_lines = c // blk
        c_assoc: Union[int, str] = assoc_raw
        if str(c_assoc).lower() != "fully" and int(c_assoc) > c_lines:
            c_assoc = "fully"
        cfg_c = _build_cache_config(CacheConfigPayload(**{**base_dict, "capacity_bytes": c, "associativity": c_assoc}))
        lbl = f"{c // (1024 * 1024)} MB" if c >= 1024 * 1024 else (f"{c // 1024} KB" if c >= 1024 else f"{c} B")
        cap_rows.append(_run_cached_sweep(lbl, cfg_c))

    blk_rows = []
    for b in (16, 32, 64, 128, 256):
        if b > cap:
            continue
        b_lines = cap // b
        b_assoc: Union[int, str] = assoc_raw
        if str(b_assoc).lower() != "fully" and int(b_assoc) > b_lines:
            b_assoc = "fully"
        cfg_b = _build_cache_config(CacheConfigPayload(**{**base_dict, "block_size_bytes": b, "associativity": b_assoc}))
        blk_rows.append(_run_cached_sweep(f"{b} B", cfg_b))

    assoc_rows = []
    max_lines = cap // blk
    assoc_opts: List[Union[int, str]] = [a for a in (1, 2, 4, 8) if a < max_lines] + ["fully"]
    for a in assoc_opts:
        cfg_a = _build_cache_config(CacheConfigPayload(**{**base_dict, "associativity": a}))
        assoc_rows.append(_run_cached_sweep("Fully" if a == "fully" else f"{a}-way", cfg_a))

    pol_rows = []
    for p in ("LRU", "FIFO", "RANDOM"):
        cfg_p = _build_cache_config(CacheConfigPayload(**{**base_dict, "replacement_policy": p}))
        pol_rows.append(_run_cached_sweep(p, cfg_p))

    return {
        "metadata": meta_dict,
        "base_config": _build_cache_config(req.config).to_dict(),
        "sweeps": {
            "capacity": cap_rows,
            "block_size": blk_rows,
            "associativity": assoc_rows,
            "replacement_policy": pol_rows,
        },
    }


# Mount Next.js static export assets (_next/static/...) when bundled/built
_next_assets_dir = os.path.join(NEXT_OUT_DIR, "_next")
if os.path.isdir(_next_assets_dir):
    app.mount("/_next", StaticFiles(directory=_next_assets_dir), name="next_assets")


def main() -> None:
    import uvicorn

    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    print("=" * 60)
    print("  CacheLab FastAPI Backend")
    print(f"  API Base     : http://127.0.0.1:{port}")
    print(f"  Swagger Docs : http://127.0.0.1:{port}/docs")
    print("=" * 60)
    uvicorn.run("app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
