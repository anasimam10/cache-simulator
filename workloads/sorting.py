"""
Category A Workload 2: Sorting Algorithms (Merge Sort vs Quick Sort).

Executes real Merge Sort (top-down with auxiliary buffer) and Quick Sort
(in-place Hoare/Lomuto partition with median-of-three pivot) on the exact same
deterministic integer dataset (8-byte int64 elements).
"""

from __future__ import annotations

import random
from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

ELEM_SIZE = 8  # int64

EXPECTED_LOCALITY = {
    "merge_sort": (
        "Strong sequential spatial locality during the merge phase, as left/right "
        "subarrays and the destination buffer are scanned linearly. However, it uses "
        "an auxiliary buffer that doubles the working-set footprint (2x N * 8 B), "
        "creating higher capacity pressure and copy traffic compared to in-place sorting."
    ),
    "quick_sort": (
        "In-place execution keeps the working set half the size of Merge Sort "
        "(N * 8 B), yielding strong temporal locality once recursive partitions fit "
        "inside the cache. During partitioning, scans are mostly sequential from "
        "left-to-right (or converging ends), though non-contiguous pivot swaps add "
        "moderate cache misses at the top recursion levels."
    ),
}


def _align_up(addr: int, align: int = 4096) -> int:
    return ((addr + align - 1) // align) * align


def iter_sorting_trace(
    variant: str,
    n: int = 2048,
    seed: int = 2026,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """
    Stream exact Merge Sort or Quick Sort memory accesses without holding the
    entire trace in RAM. Skips the first `start` accesses and stops after `count`.
    """
    if variant not in ("merge_sort", "quick_sort"):
        raise ValueError(f"Unsupported sorting variant: {variant}")
    if start < 0:
        start = 0
    if count is not None and count <= 0:
        return

    rng = random.Random(seed)
    arr = [rng.randint(0, 1_000_000) for _ in range(n)]
    arr_bytes = n * ELEM_SIZE
    base_arr = 0x20000000

    def _raw_stream() -> Iterator[MemoryAccess]:
        if variant == "merge_sort":
            base_aux = _align_up(base_arr + arr_bytes, 4096)
            aux = [0] * n

            def _ms(lo: int, hi: int) -> Iterator[MemoryAccess]:
                if hi - lo <= 1:
                    return
                mid = (lo + hi) // 2
                yield from _ms(lo, mid)
                yield from _ms(mid, hi)
                i, j, k = lo, mid, lo
                while i < mid and j < hi:
                    yield ("R", base_arr + i * ELEM_SIZE)
                    yield ("R", base_arr + j * ELEM_SIZE)
                    if arr[i] <= arr[j]:
                        aux[k] = arr[i]
                        yield ("W", base_aux + k * ELEM_SIZE)
                        i += 1
                    else:
                        aux[k] = arr[j]
                        yield ("W", base_aux + k * ELEM_SIZE)
                        j += 1
                    k += 1
                while i < mid:
                    yield ("R", base_arr + i * ELEM_SIZE)
                    aux[k] = arr[i]
                    yield ("W", base_aux + k * ELEM_SIZE)
                    i += 1
                    k += 1
                while j < hi:
                    yield ("R", base_arr + j * ELEM_SIZE)
                    aux[k] = arr[j]
                    yield ("W", base_aux + k * ELEM_SIZE)
                    j += 1
                    k += 1
                for idx in range(lo, hi):
                    yield ("R", base_aux + idx * ELEM_SIZE)
                    arr[idx] = aux[idx]
                    yield ("W", base_arr + idx * ELEM_SIZE)

            yield from _ms(0, n)
        else:
            stack: List[Tuple[int, int]] = [(0, n - 1)]
            while stack:
                lo, hi = stack.pop()
                if lo >= hi:
                    continue
                mid = (lo + hi) // 2
                yield ("R", base_arr + lo * ELEM_SIZE)
                yield ("R", base_arr + mid * ELEM_SIZE)
                yield ("R", base_arr + hi * ELEM_SIZE)
                if arr[mid] < arr[lo]:
                    arr[lo], arr[mid] = arr[mid], arr[lo]
                    yield ("W", base_arr + lo * ELEM_SIZE)
                    yield ("W", base_arr + mid * ELEM_SIZE)
                if arr[hi] < arr[lo]:
                    arr[lo], arr[hi] = arr[hi], arr[lo]
                    yield ("W", base_arr + lo * ELEM_SIZE)
                    yield ("W", base_arr + hi * ELEM_SIZE)
                if arr[hi] < arr[mid]:
                    arr[mid], arr[hi] = arr[hi], arr[mid]
                    yield ("W", base_arr + mid * ELEM_SIZE)
                    yield ("W", base_arr + hi * ELEM_SIZE)
                pivot = arr[mid]
                arr[mid], arr[hi] = arr[hi], arr[mid]
                yield ("W", base_arr + mid * ELEM_SIZE)
                yield ("W", base_arr + hi * ELEM_SIZE)
                store = lo
                for i in range(lo, hi):
                    yield ("R", base_arr + i * ELEM_SIZE)
                    if arr[i] <= pivot:
                        if i != store:
                            yield ("R", base_arr + store * ELEM_SIZE)
                            arr[i], arr[store] = arr[store], arr[i]
                            yield ("W", base_arr + i * ELEM_SIZE)
                            yield ("W", base_arr + store * ELEM_SIZE)
                        store += 1
                yield ("R", base_arr + store * ELEM_SIZE)
                yield ("R", base_arr + hi * ELEM_SIZE)
                arr[store], arr[hi] = arr[hi], arr[store]
                yield ("W", base_arr + store * ELEM_SIZE)
                yield ("W", base_arr + hi * ELEM_SIZE)
                if store - 1 - lo > hi - (store + 1):
                    stack.append((lo, store - 1))
                    stack.append((store + 1, hi))
                else:
                    stack.append((store + 1, hi))
                    stack.append((lo, store - 1))

    idx = 0
    emitted = 0
    for acc in _raw_stream():
        if idx < start:
            idx += 1
            continue
        yield acc
        idx += 1
        emitted += 1
        if count is not None and emitted >= count:
            return


def run_sorting(
    variant: str,
    n: int = 2048,
    seed: int = 2026,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Execute Merge Sort or Quick Sort and return (trace, metadata, check)."""
    if variant not in ("merge_sort", "quick_sort"):
        raise ValueError(f"Unsupported sorting variant: {variant}")

    rng = random.Random(seed)
    arr = [rng.randint(0, 1_000_000) for _ in range(n)]

    tracer = MemoryTracer(base_address=0x20000000, page_align=4096)
    arr_bytes = n * ELEM_SIZE
    base_arr = tracer.alloc_region("input_array", arr_bytes, align=4096)
    raw_rec_r = tracer.record_read
    raw_rec_w = tracer.record_write

    # For very large arrays (N > 20,000) in interactive UI simulation, cap list at 250k
    # while counting every read/write; when full_trace=True, record 100% of accesses.
    trace_cap = 100_000_000 if full_trace else (250_000 if n > 20000 else 10_000_000)
    exact_reads = 0
    exact_writes = 0
    total_logged = 0

    def rec_r(addr: int) -> None:
        nonlocal exact_reads, total_logged
        exact_reads += 1
        if total_logged < trace_cap:
            raw_rec_r(addr)
            total_logged += 1

    def rec_w(addr: int) -> None:
        nonlocal exact_writes, total_logged
        exact_writes += 1
        if total_logged < trace_cap:
            raw_rec_w(addr)
            total_logged += 1

    if variant == "merge_sort":
        base_aux = tracer.alloc_region("aux_buffer", arr_bytes, align=4096)
        aux = [0] * n

        def merge_sort(lo: int, hi: int) -> None:
            if hi - lo <= 1:
                return
            mid = (lo + hi) // 2
            merge_sort(lo, mid)
            merge_sort(mid, hi)

            i, j, k = lo, mid, lo
            while i < mid and j < hi:
                rec_r(base_arr + i * ELEM_SIZE)
                rec_r(base_arr + j * ELEM_SIZE)
                if arr[i] <= arr[j]:
                    aux[k] = arr[i]
                    rec_w(base_aux + k * ELEM_SIZE)
                    i += 1
                else:
                    aux[k] = arr[j]
                    rec_w(base_aux + k * ELEM_SIZE)
                    j += 1
                k += 1

            while i < mid:
                rec_r(base_arr + i * ELEM_SIZE)
                aux[k] = arr[i]
                rec_w(base_aux + k * ELEM_SIZE)
                i += 1
                k += 1

            while j < hi:
                rec_r(base_arr + j * ELEM_SIZE)
                aux[k] = arr[j]
                rec_w(base_aux + k * ELEM_SIZE)
                j += 1
                k += 1

            for idx in range(lo, hi):
                rec_r(base_aux + idx * ELEM_SIZE)
                arr[idx] = aux[idx]
                rec_w(base_arr + idx * ELEM_SIZE)

        merge_sort(0, n)
        working_set = 2 * arr_bytes
    else:
        # Iterative Quick Sort (avoids recursion limit & matches standard stack impl)
        stack: List[Tuple[int, int]] = [(0, n - 1)]
        while stack:
            lo, hi = stack.pop()
            if lo >= hi:
                continue
            mid = (lo + hi) // 2
            # Median-of-three pivot selection
            rec_r(base_arr + lo * ELEM_SIZE)
            rec_r(base_arr + mid * ELEM_SIZE)
            rec_r(base_arr + hi * ELEM_SIZE)
            if arr[mid] < arr[lo]:
                arr[lo], arr[mid] = arr[mid], arr[lo]
                rec_w(base_arr + lo * ELEM_SIZE)
                rec_w(base_arr + mid * ELEM_SIZE)
            if arr[hi] < arr[lo]:
                arr[lo], arr[hi] = arr[hi], arr[lo]
                rec_w(base_arr + lo * ELEM_SIZE)
                rec_w(base_arr + hi * ELEM_SIZE)
            if arr[hi] < arr[mid]:
                arr[mid], arr[hi] = arr[hi], arr[mid]
                rec_w(base_arr + mid * ELEM_SIZE)
                rec_w(base_arr + hi * ELEM_SIZE)

            # Place pivot at hi
            pivot = arr[mid]
            arr[mid], arr[hi] = arr[hi], arr[mid]
            rec_w(base_arr + mid * ELEM_SIZE)
            rec_w(base_arr + hi * ELEM_SIZE)

            # Lomuto partition
            store = lo
            for i in range(lo, hi):
                rec_r(base_arr + i * ELEM_SIZE)
                if arr[i] <= pivot:
                    if i != store:
                        rec_r(base_arr + store * ELEM_SIZE)
                        arr[i], arr[store] = arr[store], arr[i]
                        rec_w(base_arr + i * ELEM_SIZE)
                        rec_w(base_arr + store * ELEM_SIZE)
                    store += 1
            rec_r(base_arr + store * ELEM_SIZE)
            rec_r(base_arr + hi * ELEM_SIZE)
            arr[store], arr[hi] = arr[hi], arr[store]
            rec_w(base_arr + store * ELEM_SIZE)
            rec_w(base_arr + hi * ELEM_SIZE)

            # Push larger partition first to keep stack shallow
            if store - 1 - lo > hi - (store + 1):
                stack.append((lo, store - 1))
                stack.append((store + 1, hi))
            else:
                stack.append((store + 1, hi))
                stack.append((lo, store - 1))
        working_set = arr_bytes

    is_sorted = all(arr[i] <= arr[i + 1] for i in range(n - 1))
    exact_total = exact_reads + exact_writes
    is_scaled = exact_total > len(tracer.accesses)

    metadata = tracer.build_metadata(
        workload_id="sorting",
        workload_name="Sorting Algorithms",
        variant_id=variant,
        variant_name="Merge Sort" if variant == "merge_sort" else "Quick Sort",
        category="A",
        size_label=f"N={n:,}",
        input_params={
            "array_length": n,
            "element_size_bytes": ELEM_SIZE,
            "array_bytes": arr_bytes,
            "total_working_set_bytes": working_set,
            "is_scaled": is_scaled,
            "sampled_accesses": len(tracer.accesses),
            "expected_reads": exact_reads,
            "expected_writes": exact_writes,
            "expected_total_accesses": exact_total,
            "seed": seed,
            "verified_sorted": is_sorted,
        },
        addressing_model=(
            f"Contiguous int64 ({ELEM_SIZE} B/element) virtual array region at 0x20000000 "
            f"(plus 4 KB-aligned auxiliary buffer for Merge Sort). Every comparison read and "
            f"swap/copy write is recorded from actual algorithm execution."
        ),
        expected_locality=EXPECTED_LOCALITY[variant],
    )
    return tracer.accesses, metadata, {"sorted": is_sorted, "regions": tracer.regions}
