"""
Central workload registry with metadata, size presets, and in-memory trace caching
so repeated simulations in the UI/CLI are near-instant and 100% deterministic.
"""

from __future__ import annotations

from typing import Dict, Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, TraceMetadata
from .array_vs_list import EXPECTED_LOCALITY as AVL_LOCALITY, iter_array_vs_list_trace, run_array_vs_list
from .cyclic_anomaly import EXPECTED_LOCALITY as CYC_LOCALITY, iter_cyclic_anomaly_trace, run_cyclic_anomaly
from .graph_bfs import EXPECTED_LOCALITY as BFS_LOCALITY, iter_graph_bfs_trace, run_graph_bfs
from .image_conv import EXPECTED_LOCALITY as IMG_LOCALITY, image_conv_layout, iter_image_conv_trace, run_image_conv
from .matrix_mult import EXPECTED_LOCALITY as MM_LOCALITY, iter_matrix_mult_trace, matrix_mult_layout, run_matrix_mult
from .search import EXPECTED_LOCALITY as SRCH_LOCALITY, iter_search_trace, run_search
from .sorting import EXPECTED_LOCALITY as SORT_LOCALITY, iter_sorting_trace, run_sorting

WORKLOAD_CATALOG: Dict[str, dict] = {
    "matrix_mult": {
        "id": "matrix_mult",
        "name": "Matrix Multiplication",
        "category": "A",
        "category_label": "Category A: Data-Intensive",
        "description": "Compares row-major ijk vs. cache-friendly ikj loop orders on identical float64 matrices.",
        "variants": [
            {"id": "ijk", "name": "ijk (column-strided B)", "expected_locality": MM_LOCALITY["ijk"]},
            {"id": "ikj", "name": "ikj (row-sequential)", "expected_locality": MM_LOCALITY["ikj"]},
        ],
        "sizes": [
            {"id": "small", "label": "32 × 32 (24 KB)", "params": {"n": 32}},
            {"id": "large", "label": "64 × 64 (96 KB)", "params": {"n": 64}},
            {"id": "group1", "label": "2,560 × 2,560", "params": {"n": 2560}},
            {"id": "group2", "label": "3,840 × 3,840", "params": {"n": 3840}},
            {"id": "group3", "label": "5,120 × 5,120", "params": {"n": 5120}},
            {"id": "group4", "label": "3,200 × 3,200", "params": {"n": 3200}},
        ],
        "custom_size": {"label": "Matrix N (N × N)", "min": 4, "max": 5120, "default": 64, "step": 4},
        "default_size": "small",
    },
    "image_conv": {
        "id": "image_conv",
        "name": "Image Processing (2D Convolution)",
        "category": "A",
        "category_label": "Category A: Data-Intensive",
        "description": "Applies a 3x3 Gaussian blur filter comparing row-wise vs. column-wise traversal on identical 2D images.",
        "variants": [
            {"id": "row_wise", "name": "Row-Wise Traversal", "expected_locality": IMG_LOCALITY["row_wise"]},
            {"id": "col_wise", "name": "Column-Wise Traversal", "expected_locality": IMG_LOCALITY["col_wise"]},
        ],
        "sizes": [
            {"id": "small", "label": "64 × 64 (32 KB)", "params": {"n": 64}},
            {"id": "large", "label": "128 × 128 (128 KB)", "params": {"n": 128}},
            {"id": "group1", "label": "2,560 × 2,560", "params": {"n": 2560}},
            {"id": "group2", "label": "3,840 × 3,840", "params": {"n": 3840}},
            {"id": "group3", "label": "5,120 × 5,120", "params": {"n": 5120}},
            {"id": "group4", "label": "3,200 × 3,200", "params": {"n": 3200}},
        ],
        "custom_size": {"label": "Image Size (N × N)", "min": 16, "max": 5120, "default": 128, "step": 8},
        "default_size": "small",
    },
    "sorting": {
        "id": "sorting",
        "name": "Sorting Algorithms",
        "category": "A",
        "category_label": "Category A: Data-Intensive",
        "description": "Compares Merge Sort (sequential + aux buffer) vs. in-place Quick Sort on identical int64 arrays.",
        "variants": [
            {"id": "merge_sort", "name": "Merge Sort", "expected_locality": SORT_LOCALITY["merge_sort"]},
            {"id": "quick_sort", "name": "Quick Sort", "expected_locality": SORT_LOCALITY["quick_sort"]},
        ],
        "sizes": [
            {"id": "small", "label": "N = 50,000", "params": {"n": 50000}},
            {"id": "group4", "label": "N = 60,000", "params": {"n": 60000}},
            {"id": "group2", "label": "N = 75,000", "params": {"n": 75000}},
            {"id": "large", "label": "N = 100,000", "params": {"n": 100000}},
        ],
        "custom_size": {"label": "Array Size (N)", "min": 16, "max": 100000, "default": 75000, "step": 1000},
        "default_size": "small",
    },
    "array_vs_list": {
        "id": "array_vs_list",
        "name": "Array vs. Linked List Traversal",
        "category": "B",
        "category_label": "Category B: Data Structures & Search",
        "description": "Contrasts contiguous sequential array reads against pointer-chasing across a fragmented heap.",
        "variants": [
            {"id": "array", "name": "Contiguous Array", "expected_locality": AVL_LOCALITY["array"]},
            {"id": "linked_list", "name": "Linked List (Heap)", "expected_locality": AVL_LOCALITY["linked_list"]},
        ],
        "sizes": [
            {"id": "small", "label": "N = 50,000", "params": {"n": 50000, "passes": 2}},
            {"id": "group4", "label": "N = 60,000", "params": {"n": 60000, "passes": 2}},
            {"id": "group2", "label": "N = 75,000", "params": {"n": 75000, "passes": 2}},
            {"id": "large", "label": "N = 100,000", "params": {"n": 100000, "passes": 2}},
        ],
        "custom_size": {"label": "Elements (N)", "min": 16, "max": 100000, "default": 75000, "step": 1000},
        "default_size": "small",
    },
    "search": {
        "id": "search",
        "name": "Linear Search vs. Binary Search",
        "category": "B",
        "category_label": "Category B: Data Structures & Search",
        "description": "Evaluates sequential scanning vs. logarithmic probing using identical sorted datasets and queries.",
        "variants": [
            {"id": "linear_search", "name": "Linear Search", "expected_locality": SRCH_LOCALITY["linear_search"]},
            {"id": "binary_search", "name": "Binary Search", "expected_locality": SRCH_LOCALITY["binary_search"]},
        ],
        "sizes": [
            {"id": "small", "label": "N = 50,000", "params": {"n": 50000, "num_queries": 120}},
            {"id": "group4", "label": "N = 60,000", "params": {"n": 60000, "num_queries": 120}},
            {"id": "group2", "label": "N = 75,000", "params": {"n": 75000, "num_queries": 120}},
            {"id": "large", "label": "N = 100,000", "params": {"n": 100000, "num_queries": 120}},
        ],
        "custom_size": {"label": "Array Size (N)", "min": 16, "max": 100000, "default": 75000, "step": 1000},
        "default_size": "small",
    },
    "graph_bfs": {
        "id": "graph_bfs",
        "name": "Graph Traversal (BFS)",
        "category": "B",
        "category_label": "Category B: Data Structures & Search",
        "description": "Compares Breadth-First Search using a dense adjacency matrix vs. compact adjacency list on the same sparse graph.",
        "variants": [
            {"id": "adj_matrix", "name": "Adjacency Matrix", "expected_locality": BFS_LOCALITY["adj_matrix"]},
            {"id": "adj_list", "name": "Adjacency List", "expected_locality": BFS_LOCALITY["adj_list"]},
        ],
        "sizes": [
            {"id": "small", "label": "V = 2,000", "params": {"n": 2000}},
            {"id": "group4", "label": "V = 2,500", "params": {"n": 2500}},
            {"id": "large", "label": "V = 3,000", "params": {"n": 3000}},
            {"id": "group3", "label": "V = 4,000", "params": {"n": 4000}},
        ],
        "custom_size": {"label": "Vertices (V)", "min": 16, "max": 4000, "default": 3000, "step": 100},
        "default_size": "small",
    },
    "cyclic_anomaly": {
        "id": "cyclic_anomaly",
        "name": "Anomaly Showcase (Cyclic & Belady)",
        "category": "Anomaly",
        "category_label": "Counter-Intuitive Anomaly Lab",
        "description": "Real-execution loop traces that demonstrate LRU thrashing and Belady's FIFO anomaly.",
        "variants": [
            {"id": "cyclic_thrash", "name": "Cyclic LRU Thrashing (17 blocks)", "expected_locality": CYC_LOCALITY["cyclic_thrash"]},
            {"id": "belady_fifo", "name": "Belady's FIFO Anomaly (5 blocks)", "expected_locality": CYC_LOCALITY["belady_fifo"]},
        ],
        "sizes": [
            {"id": "small", "label": "200 passes", "params": {"passes": 200}},
            {"id": "large", "label": "500 passes", "params": {"passes": 500}},
        ],
        "custom_size": {"label": "Passes", "min": 10, "max": 10000, "default": 500, "step": 50},
        "default_size": "small",
    },
}

_TRACE_CACHE: Dict[Tuple[str, str, str, int, Optional[int]], Tuple[List[MemoryAccess], TraceMetadata, dict]] = {}


def list_variants(workload_id: str) -> List[str]:
    return [v["id"] for v in WORKLOAD_CATALOG[workload_id]["variants"]]


def get_catalog_json() -> List[dict]:
    return list(WORKLOAD_CATALOG.values())


def resolve_workload_params(
    workload_id: str,
    size_id: str = "small",
    custom_size: Optional[int] = None,
) -> Tuple[str, dict]:
    """Validate workload_id / size_id / custom_size and return (size_key, params)."""
    if workload_id not in WORKLOAD_CATALOG:
        raise ValueError(f"Unknown workload_id: {workload_id}")
    spec = WORKLOAD_CATALOG[workload_id]
    size_map = {s["id"]: s for s in spec["sizes"]}

    if custom_size is not None:
        cmeta = spec["custom_size"]
        n_val = int(custom_size)
        if n_val < cmeta["min"] or n_val > cmeta["max"]:
            raise ValueError(
                f"{cmeta['label']} must be between {cmeta['min']} and {cmeta['max']}, got {n_val}"
            )
        size_key = "custom"
        if workload_id in ("matrix_mult", "image_conv", "sorting", "graph_bfs"):
            params = {"n": n_val}
        elif workload_id == "array_vs_list":
            params = {"n": n_val, "passes": 2 if n_val > 20000 else (4 if n_val > 4000 else 6)}
        elif workload_id == "search":
            params = {"n": n_val, "num_queries": 120}
        elif workload_id == "cyclic_anomaly":
            params = {"passes": n_val}
        else:
            params = {"n": n_val}
    else:
        if size_id not in size_map:
            raise ValueError(f"Unknown size_id '{size_id}' for workload '{workload_id}'")
        size_key = size_id
        params = dict(size_map[size_id]["params"])
    return size_key, params


def supports_random_seek(workload_id: str, variant_id: str) -> bool:
    """Return True if the workload supports O(1) random-access seeking to any offset."""
    if workload_id in ("matrix_mult", "image_conv", "cyclic_anomaly"):
        return True
    if workload_id == "array_vs_list" and variant_id == "array":
        return True
    return False


def get_workload_trace_meta(
    workload_id: str,
    variant_id: str,
    size_id: str = "small",
    seed: int = 2026,
    custom_size: Optional[int] = None,
) -> dict:
    """
    Return exact logical trace metadata (total accesses, reads, writes, size label,
    addressing model) without materializing huge traces in RAM.
    """
    _, params = resolve_workload_params(workload_id, size_id=size_id, custom_size=custom_size)
    spec = WORKLOAD_CATALOG[workload_id]
    vmap = {v["id"]: v for v in spec["variants"]}
    if variant_id not in vmap:
        raise ValueError(f"Unknown variant_id '{variant_id}' for workload '{workload_id}'")

    if workload_id == "matrix_mult":
        n = int(params["n"])
        _, _, _, _, row_stride = matrix_mult_layout(n)
        reads = 3 * n * n * n
        writes = n * n * n
        total = reads + writes
        return {
            "workload_id": workload_id,
            "workload_name": spec["name"],
            "variant_id": variant_id,
            "variant_name": f"Loop Order ({variant_id})",
            "category": spec["category"],
            "size_label": f"{n}x{n}",
            "expected_reads": reads,
            "expected_writes": writes,
            "expected_total_accesses": total,
            "supports_random_seek": True,
            "addressing_model": (
                f"Row-major 2D float64 (8 B/element) arrays laid out on 4 KB-aligned virtual regions: "
                f"base_X + (row * {n} + col) * 8 (row_stride={row_stride} B). Exact deterministic addressing."
            ),
            "expected_locality": vmap[variant_id]["expected_locality"],
            "params": params,
        }
    if workload_id == "image_conv":
        n = int(params["n"])
        _, _, _, _, row_stride = image_conv_layout(n)
        interior = max(0, n - 2) * max(0, n - 2)
        reads = interior * 18
        writes = interior
        total = reads + writes
        return {
            "workload_id": workload_id,
            "workload_name": spec["name"],
            "variant_id": variant_id,
            "variant_name": "Row-Wise Traversal" if variant_id == "row_wise" else "Column-Wise Traversal",
            "category": spec["category"],
            "size_label": f"{n}x{n}",
            "expected_reads": reads,
            "expected_writes": writes,
            "expected_total_accesses": total,
            "supports_random_seek": True,
            "addressing_model": (
                f"Row-major 2D float32 (4 B/pixel) image buffers on 4 KB-aligned virtual regions "
                f"starting at 0x60000000: base + (row * {n} + col) * 4 (row_stride={row_stride} B)."
            ),
            "expected_locality": vmap[variant_id]["expected_locality"],
            "params": params,
        }
    if workload_id == "array_vs_list":
        n = int(params["n"])
        passes = int(params["passes"])
        total = n * passes if variant_id == "array" else n * passes * 2
        return {
            "workload_id": workload_id,
            "workload_name": spec["name"],
            "variant_id": variant_id,
            "variant_name": "Contiguous Array" if variant_id == "array" else "Linked List (Heap)",
            "category": spec["category"],
            "size_label": f"N={n:,} ({passes} passes)",
            "expected_reads": total,
            "expected_writes": 0,
            "expected_total_accesses": total,
            "supports_random_seek": variant_id == "array",
            "addressing_model": (
                f"Contiguous int64 array (8 B/element) starting at 0x30000000 traversed sequentially for {passes} passes."
                if variant_id == "array"
                else f"Singly linked list of {n:,} fragmented heap nodes (24 B struct, 192 B slot stride) traversed for {passes} passes."
            ),
            "expected_locality": vmap[variant_id]["expected_locality"],
            "params": params,
        }
    if workload_id == "cyclic_anomaly":
        passes = int(params["passes"])
        if variant_id == "cyclic_thrash":
            cycle_blocks = int(params.get("cycle_blocks", 17))
            total = passes * cycle_blocks
            size_label = f"{cycle_blocks} blocks x {passes} passes"
            vname = "Cyclic LRU Thrashing"
        else:
            total = passes * 12
            size_label = f"12-step pattern x {passes} passes"
            vname = "Belady's FIFO Anomaly"
        return {
            "workload_id": workload_id,
            "workload_name": spec["name"],
            "variant_id": variant_id,
            "variant_name": vname,
            "category": spec["category"],
            "size_label": size_label,
            "expected_reads": total,
            "expected_writes": 0,
            "expected_total_accesses": total,
            "supports_random_seek": True,
            "addressing_model": f"Cyclic loop over cache-line-aligned slots for {passes} passes.",
            "expected_locality": vmap[variant_id]["expected_locality"],
            "params": params,
        }

    # For sorting, search, graph_bfs: reuse cached fast metadata computation (counts are exact!)
    _, meta_obj, _ = generate_workload_trace(
        workload_id, variant_id, size_id=size_id, seed=seed, custom_size=custom_size
    )
    reads = int(meta_obj.input_params.get("expected_reads", meta_obj.reads))
    writes = int(meta_obj.input_params.get("expected_writes", meta_obj.writes))
    total = int(meta_obj.input_params.get("expected_total_accesses", meta_obj.trace_length))
    return {
        "workload_id": workload_id,
        "workload_name": meta_obj.workload_name,
        "variant_id": variant_id,
        "variant_name": meta_obj.variant_name,
        "category": meta_obj.category,
        "size_label": meta_obj.size_label,
        "expected_reads": reads,
        "expected_writes": writes,
        "expected_total_accesses": total,
        "supports_random_seek": False,
        "addressing_model": meta_obj.addressing_model,
        "expected_locality": meta_obj.expected_locality,
        "params": params,
    }


def iter_workload_trace(
    workload_id: str,
    variant_id: str,
    size_id: str = "small",
    seed: int = 2026,
    custom_size: Optional[int] = None,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """
    Stream exact logical memory accesses for any workload and size without building
    the complete trace in RAM. Supports slicing via `start` and `count`.
    """
    _, params = resolve_workload_params(workload_id, size_id=size_id, custom_size=custom_size)
    if workload_id == "matrix_mult":
        return iter_matrix_mult_trace(variant_id, start=start, count=count, **params)
    if workload_id == "image_conv":
        return iter_image_conv_trace(variant_id, start=start, count=count, **params)
    if workload_id == "sorting":
        return iter_sorting_trace(variant_id, seed=seed, start=start, count=count, **params)
    if workload_id == "array_vs_list":
        return iter_array_vs_list_trace(variant_id, seed=seed, start=start, count=count, **params)
    if workload_id == "search":
        return iter_search_trace(variant_id, seed=seed, start=start, count=count, **params)
    if workload_id == "graph_bfs":
        return iter_graph_bfs_trace(variant_id, seed=seed, start=start, count=count, **params)
    if workload_id == "cyclic_anomaly":
        return iter_cyclic_anomaly_trace(variant_id, start=start, count=count, **params)
    raise ValueError(f"Unhandled workload_id: {workload_id}")


def generate_workload_trace(
    workload_id: str,
    variant_id: str,
    size_id: str = "small",
    seed: int = 2026,
    use_cache: bool = True,
    custom_size: Optional[int] = None,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Generate (or retrieve from cache) a deterministic workload memory trace."""
    size_key, params = resolve_workload_params(workload_id, size_id=size_id, custom_size=custom_size)

    cache_key = (workload_id, variant_id, size_key, seed, custom_size)
    if use_cache and not full_trace and cache_key in _TRACE_CACHE:
        return _TRACE_CACHE[cache_key]

    if workload_id == "matrix_mult":
        result = run_matrix_mult(variant_id, seed=seed, full_trace=full_trace, **params)
    elif workload_id == "image_conv":
        result = run_image_conv(variant_id, seed=seed, full_trace=full_trace, **params)
    elif workload_id == "sorting":
        result = run_sorting(variant_id, seed=seed, full_trace=full_trace, **params)
    elif workload_id == "array_vs_list":
        result = run_array_vs_list(variant_id, seed=seed, full_trace=full_trace, **params)
    elif workload_id == "search":
        result = run_search(variant_id, seed=seed, full_trace=full_trace, **params)
    elif workload_id == "graph_bfs":
        result = run_graph_bfs(variant_id, seed=seed, full_trace=full_trace, **params)
    elif workload_id == "cyclic_anomaly":
        result = run_cyclic_anomaly(variant_id, full_trace=full_trace, **params)
    else:
        raise ValueError(f"Unhandled workload_id: {workload_id}")

    if use_cache and not full_trace:
        # Keep custom-size cache bounded so memory stays tidy
        if len(_TRACE_CACHE) > 40:
            _TRACE_CACHE.clear()
        _TRACE_CACHE[cache_key] = result
    return result
