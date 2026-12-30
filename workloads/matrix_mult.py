"""
Category A Workload 1: Matrix Multiplication (ijk vs ikj).

Executes real matrix multiplication C = A * B on identical deterministic
double-precision (8-byte float64) matrices laid out in row-major order.
Captures every element read and write byte address during execution.
"""

from __future__ import annotations

import random
from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

ELEM_SIZE = 8  # IEEE 754 float64 (double)
MAX_IN_MEMORY_MATRIX_N = 96


def _align_up(addr: int, align: int = 4096) -> int:
    return ((addr + align - 1) // align) * align


def matrix_mult_layout(n: int) -> Tuple[int, int, int, int, int]:
    """Return (base_A, base_B, base_C, mat_bytes, row_stride) matching MemoryTracer."""
    mat_bytes = n * n * ELEM_SIZE
    row_stride = n * ELEM_SIZE
    base_A = 0x10000000
    base_B = _align_up(base_A + mat_bytes, 4096)
    base_C = _align_up(base_B + mat_bytes, 4096)
    return base_A, base_B, base_C, mat_bytes, row_stride


def iter_matrix_mult_trace(
    variant: str,
    n: int = 32,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """
    Deterministically stream exact byte-addressed accesses for full N x N matrix
    multiplication in O(1) RAM with O(1) random-access seeking to any offset.
    """
    if variant not in ("ijk", "ikj"):
        raise ValueError(f"Unsupported matrix_mult variant: {variant}")
    if n <= 0:
        return
    total = 4 * n * n * n
    if start < 0:
        start = 0
    if start >= total:
        return
    end = total if count is None else min(total, start + max(0, count))
    if end <= start:
        return

    base_A, base_B, base_C, _, row_stride = matrix_mult_layout(n)
    n2 = n * n
    triple_idx, phase = divmod(start, 4)
    i, rem = divmod(triple_idx, n2)
    emitted = 0
    target = end - start

    if variant == "ijk":
        j, k = divmod(rem, n)
        while emitted < target:
            a_row = base_A + i * row_stride
            c_addr = base_C + i * row_stride + j * ELEM_SIZE
            b_col = base_B + j * ELEM_SIZE
            while k < n and emitted < target:
                if phase == 0:
                    yield ("R", a_row + k * ELEM_SIZE)
                    phase = 1
                    emitted += 1
                    if emitted >= target:
                        return
                if phase == 1:
                    yield ("R", b_col + k * row_stride)
                    phase = 2
                    emitted += 1
                    if emitted >= target:
                        return
                if phase == 2:
                    yield ("R", c_addr)
                    phase = 3
                    emitted += 1
                    if emitted >= target:
                        return
                if phase == 3:
                    yield ("W", c_addr)
                    phase = 0
                    emitted += 1
                    k += 1
            k = 0
            j += 1
            if j >= n:
                j = 0
                i += 1
    else:  # ikj
        k, j = divmod(rem, n)
        while emitted < target:
            a_row = base_A + i * row_stride
            c_row = base_C + i * row_stride
            while k < n and emitted < target:
                a_addr = a_row + k * ELEM_SIZE
                b_row = base_B + k * row_stride
                while j < n and emitted < target:
                    c_addr = c_row + j * ELEM_SIZE
                    if phase == 0:
                        yield ("R", a_addr)
                        phase = 1
                        emitted += 1
                        if emitted >= target:
                            return
                    if phase == 1:
                        yield ("R", b_row + j * ELEM_SIZE)
                        phase = 2
                        emitted += 1
                        if emitted >= target:
                            return
                    if phase == 2:
                        yield ("R", c_addr)
                        phase = 3
                        emitted += 1
                        if emitted >= target:
                            return
                    if phase == 3:
                        yield ("W", c_addr)
                        phase = 0
                        emitted += 1
                        j += 1
                j = 0
                k += 1
            k = 0
            i += 1

EXPECTED_LOCALITY = {
    "ijk": (
        "Moderate-to-poor spatial locality on matrix B. In the innermost k loop, "
        "A[i][k] is read sequentially (stride = 8 B, high spatial locality), C[i][j] "
        "is reused in place (high temporal locality), while B[k][j] is accessed "
        "column-wise with stride = N * 8 B. For power-of-2 N, column accesses "
        "repeatedly map to the same cache sets, causing severe conflict misses."
    ),
    "ikj": (
        "Strong spatial and temporal locality across all three matrices. In the "
        "innermost j loop, A[i][k] is invariant (high temporal locality), while "
        "both B[k][j] and C[i][j] stride sequentially across contiguous rows "
        "(stride = 8 B, exploiting full cache lines and minimizing conflict misses)."
    ),
}


def _make_matrices(n: int, seed: int) -> Tuple[List[List[float]], List[List[float]]]:
    rng = random.Random(seed)
    A = [[rng.random() for _ in range(n)] for _ in range(n)]
    B = [[rng.random() for _ in range(n)] for _ in range(n)]
    return A, B


def run_matrix_mult(
    variant: str,
    n: int = 32,
    seed: int = 2026,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """
    Execute matrix multiplication and return (trace, metadata, verification).
    For large N (> 96) with full_trace=False, runs a stride-accurate representative
    window marked as sampled. Use `iter_matrix_mult_trace()` to stream or seek into
    the complete logical trace without exhausting RAM.
    """
    if variant not in ("ijk", "ikj"):
        raise ValueError(f"Unsupported matrix_mult variant: {variant}")

    if full_trace and n > 200:
        exact_total = 4 * n * n * n
        est_gib = exact_total * 13 / (1024 ** 3)
        raise ValueError(
            f"matrix_mult {n}x{n} full trace has {exact_total:,} accesses (~{est_gib:,.1f} GiB), "
            f"which is too large to materialize in RAM. Use iter_matrix_mult_trace() to stream or paginate."
        )

    if n <= MAX_IN_MEMORY_MATRIX_N or full_trace:
        A, B = _make_matrices(n, seed)
        C = [[0.0] * n for _ in range(n)]
        sampled = False
        i_limit = n
        j_limit = n
        k_limit = n
    else:
        # Exact N x N virtual address geometry (row_stride = N * 8 B, non-overlapping regions)
        # while capping executed inner iterations so large Group 1-4 sizes (e.g. 2000..5120)
        # finish in < 0.5s without timing out or exhausting RAM.
        sampled = True
        rng = random.Random(seed)
        # Pick representative tile dimensions (~130k accesses)
        i_limit = min(n, 4)
        j_limit = min(n, 64)
        k_limit = min(n, 128)
        A = [[rng.random() for _ in range(k_limit)] for _ in range(i_limit)]
        B = [[rng.random() for _ in range(j_limit)] for _ in range(k_limit)]
        C = [[0.0] * j_limit for _ in range(i_limit)]

    tracer = MemoryTracer(base_address=0x10000000, page_align=4096)
    mat_bytes = n * n * ELEM_SIZE
    row_stride = n * ELEM_SIZE

    base_A = tracer.alloc_region("matrix_A", mat_bytes, align=4096)
    base_B = tracer.alloc_region("matrix_B", mat_bytes, align=4096)
    base_C = tracer.alloc_region("matrix_C", mat_bytes, align=4096)

    rec_r = tracer.record_read
    rec_w = tracer.record_write

    if variant == "ijk":
        for i in range(i_limit):
            a_row = base_A + i * row_stride
            c_row = base_C + i * row_stride
            Ai = A[i]
            Ci = C[i]
            for j in range(j_limit):
                c_addr = c_row + j * ELEM_SIZE
                acc = Ci[j]
                b_col = base_B + j * ELEM_SIZE
                for k in range(k_limit):
                    rec_r(a_row + k * ELEM_SIZE)       # A[i][k]
                    rec_r(b_col + k * row_stride)      # B[k][j] (true N-element column stride!)
                    rec_r(c_addr)                      # C[i][j]
                    acc += Ai[k] * B[k][j]
                    rec_w(c_addr)                      # C[i][j]
                Ci[j] = acc
    else:  # ikj
        for i in range(i_limit):
            a_row = base_A + i * row_stride
            c_row = base_C + i * row_stride
            Ai = A[i]
            Ci = C[i]
            for k in range(k_limit):
                a_addr = a_row + k * ELEM_SIZE
                r_val = Ai[k]
                b_row = base_B + k * row_stride
                Bk = B[k]
                for j in range(j_limit):
                    rec_r(a_addr)                      # A[i][k] (loop-invariant!)
                    rec_r(b_row + j * ELEM_SIZE)       # B[k][j] (row-major sequential!)
                    c_addr = c_row + j * ELEM_SIZE
                    rec_r(c_addr)                      # C[i][j] (row-major sequential!)
                    Ci[j] += r_val * Bk[j]
                    rec_w(c_addr)                      # C[i][j]

    checksum = sum(sum(row) for row in C)
    total_working_set = 3 * mat_bytes
    exact_reads = 3 * n * n * n
    exact_writes = n * n * n
    exact_total = exact_reads + exact_writes
    size_label = f"{n}x{n}"

    metadata = tracer.build_metadata(
        workload_id="matrix_mult",
        workload_name="Matrix Multiplication",
        variant_id=variant,
        variant_name=f"Loop Order ({variant})",
        category="A",
        size_label=size_label,
        input_params={
            "matrix_dim": n,
            "is_scaled": sampled,
            "sampled_accesses": len(tracer.accesses),
            "expected_reads": exact_reads,
            "expected_writes": exact_writes,
            "expected_total_accesses": exact_total,
            "sampled_window": f"{i_limit}x{j_limit}x{k_limit}" if sampled else "full",
            "element_size_bytes": ELEM_SIZE,
            "single_matrix_bytes": mat_bytes,
            "total_working_set_bytes": total_working_set,
            "row_stride_bytes": row_stride,
            "seed": seed,
            "checksum": round(checksum, 4),
        },
        addressing_model=(
            f"Row-major 2D float64 ({ELEM_SIZE} B/element) arrays laid out on 4 KB-aligned "
            f"virtual regions: base_X + (row * {n} + col) * {ELEM_SIZE}. "
            + (
                f"Uses exact {n}x{n} stride layout over a representative {i_limit}x{j_limit}x{k_limit} "
                f"execution window for fast interactive simulation."
                if sampled
                else "Every A[i][k], B[k][j] read and C[i][j] read-modify-write is logged during real execution."
            )
        ),
        expected_locality=EXPECTED_LOCALITY[variant],
    )

    return tracer.accesses, metadata, {"checksum": round(checksum, 6), "regions": tracer.regions}
