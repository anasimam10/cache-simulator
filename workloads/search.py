"""
Category B Workload 2: Linear Search vs. Binary Search.

Executes a deterministic batch of search queries over the exact same sorted
array of 8-byte int64 elements (both successful and unsuccessful lookups).
"""

from __future__ import annotations

import random
from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

ELEM_SIZE = 8

EXPECTED_LOCALITY = {
    "linear_search": (
        "Very high spatial locality because each search scans sequentially from "
        "index 0 forward (stride = 8 B), packing many elements into every cache line. "
        "Temporal locality is moderate on repeated queries over the front half of the "
        "array, unless the array exceeds cache capacity and evicts earlier blocks."
    ),
    "binary_search": (
        "Very low spatial locality because successive probes jump across distant "
        "halves of the array (stride halves each step), rarely reusing adjacent "
        "elements in the same block. However, temporal locality is surprisingly high "
        "because EVERY query visits the same root and upper tree-level indices!"
    ),
}


def iter_search_trace(
    variant: str,
    n: int = 4096,
    num_queries: int = 120,
    seed: int = 2026,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """
    Stream exact Linear or Binary Search memory accesses without storing the
    entire trace in RAM. Fast-skips queries prior to `start`.
    """
    if variant not in ("linear_search", "binary_search"):
        raise ValueError(f"Unsupported search variant: {variant}")
    if start < 0:
        start = 0
    if count is not None and count <= 0:
        return

    rng = random.Random(seed)
    data = [i * 2 for i in range(n)]
    queries: List[int] = []
    for i in range(num_queries):
        if i % 4 == 0:
            queries.append(rng.randint(0, n - 1) * 2 + 1)
        else:
            queries.append(data[rng.randint(0, n - 1)])

    base_arr = 0x40000000
    idx = 0
    emitted = 0

    if variant == "linear_search":
        for q in queries:
            q_idx = q // 2
            q_len = (q_idx + 1) if (q % 2 == 0 and 0 <= q_idx < n) else min(n, q_idx + 2)
            if idx + q_len <= start:
                idx += q_len
                continue
            begin_i = max(0, start - idx)
            idx += begin_i
            for i in range(begin_i, q_len):
                yield ("R", base_arr + i * ELEM_SIZE)
                idx += 1
                emitted += 1
                if count is not None and emitted >= count:
                    return
    else:
        for q in queries:
            lo, hi = 0, n - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                if idx >= start:
                    yield ("R", base_arr + mid * ELEM_SIZE)
                    emitted += 1
                    if count is not None and emitted >= count:
                        return
                idx += 1
                val = data[mid]
                if val == q:
                    break
                if val < q:
                    lo = mid + 1
                else:
                    hi = mid - 1


def run_search(
    variant: str,
    n: int = 4096,
    num_queries: int = 120,
    seed: int = 2026,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Execute Linear Search or Binary Search for a fixed batch of queries."""
    if variant not in ("linear_search", "binary_search"):
        raise ValueError(f"Unsupported search variant: {variant}")

    rng = random.Random(seed)
    # Strictly sorted even integers so misses are cleanly generated as odd numbers
    data = [i * 2 for i in range(n)]
    queries: List[int] = []
    for i in range(num_queries):
        if i % 4 == 0:
            # 25% unsuccessful lookup
            queries.append(rng.randint(0, n - 1) * 2 + 1)
        else:
            # 75% successful lookup
            queries.append(data[rng.randint(0, n - 1)])

    tracer = MemoryTracer(base_address=0x40000000, page_align=4096)
    arr_bytes = n * ELEM_SIZE
    base_arr = tracer.alloc_region("sorted_dataset", arr_bytes, align=4096)
    rec_r = tracer.record_read

    found_count = 0
    exact_reads = 0
    is_scaled = False
    if variant == "linear_search":
        # In interactive UI mode for large arrays, trace 6 queries and compute exact total;
        # when full_trace=True, record 100% of all queries' accesses.
        trace_query_limit = num_queries if full_trace else (6 if n > 20000 else num_queries)
        is_scaled = trace_query_limit < num_queries
        for qi, q in enumerate(queries):
            if qi < trace_query_limit:
                for i in range(n):
                    rec_r(base_arr + i * ELEM_SIZE)
                    exact_reads += 1
                    if data[i] == q:
                        found_count += 1
                        break
                    if data[i] > q:
                        break
            else:
                # Exact index in strictly increasing even array [0, 2, 4, ...]
                idx = q // 2
                if q % 2 == 0 and 0 <= idx < n:
                    found_count += 1
                    exact_reads += idx + 1
                else:
                    # First element > q is at idx + 1 (or end of array)
                    exact_reads += min(n, idx + 2)
    else:
        for q in queries:
            lo, hi = 0, n - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                rec_r(base_arr + mid * ELEM_SIZE)
                exact_reads += 1
                val = data[mid]
                if val == q:
                    found_count += 1
                    break
                if val < q:
                    lo = mid + 1
                else:
                    hi = mid - 1

    metadata = tracer.build_metadata(
        workload_id="search",
        workload_name="Linear Search vs. Binary Search",
        variant_id=variant,
        variant_name="Linear Search" if variant == "linear_search" else "Binary Search",
        category="B",
        size_label=f"N={n:,} ({num_queries} queries)",
        input_params={
            "array_length": n,
            "num_queries": num_queries,
            "element_size_bytes": ELEM_SIZE,
            "array_bytes": arr_bytes,
            "found_count": found_count,
            "is_scaled": is_scaled,
            "sampled_accesses": len(tracer.accesses),
            "expected_reads": exact_reads,
            "expected_writes": 0,
            "expected_total_accesses": exact_reads,
            "seed": seed,
        },
        addressing_model=(
            f"Sorted contiguous int64 array ({ELEM_SIZE} B/element, {arr_bytes // 1024} KB) "
            f"at 0x40000000 queried with {num_queries} identical deterministic targets "
            f"(75% hit, 25% miss)."
        ),
        expected_locality=EXPECTED_LOCALITY[variant],
    )
    return tracer.accesses, metadata, {"found_count": found_count, "regions": tracer.regions}
