"""
Category A Workload 3: Image Processing (2D Convolution — Row-Wise vs. Column-Wise).

Applies a real 3x3 Gaussian blur convolution filter to a deterministic 2D
grayscale image (4-byte float32 pixels, row-major layout) using identical input
data for both traversal orders:
1. row_wise: outer loop over rows (y), inner loop over columns (x)
2. col_wise: outer loop over columns (x), inner loop over rows (y)
"""

from __future__ import annotations

import random
from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

ELEM_SIZE = 4  # 32-bit float grayscale pixel
MAX_IN_MEMORY_IMAGE_N = 160


def _align_up(addr: int, align: int = 4096) -> int:
    return ((addr + align - 1) // align) * align


def image_conv_layout(n: int) -> Tuple[int, int, int, int, int]:
    """Return (base_in, base_out, base_kern, img_bytes, row_stride) matching MemoryTracer."""
    img_bytes = n * n * ELEM_SIZE
    row_stride = n * ELEM_SIZE
    base_in = 0x60000000
    base_out = _align_up(base_in + img_bytes, 4096)
    base_kern = _align_up(base_out + img_bytes, 4096)
    return base_in, base_out, base_kern, img_bytes, row_stride


def iter_image_conv_trace(
    variant: str,
    n: int = 64,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """
    Deterministically stream exact byte-addressed accesses for full N x N 3x3
    convolution in O(1) RAM with O(1) random-access seeking to any offset.
    """
    if variant not in ("row_wise", "col_wise"):
        raise ValueError(f"Unsupported image_conv variant: {variant}")
    side = max(0, n - 2)
    total = side * side * 19
    if total == 0:
        return
    if start < 0:
        start = 0
    if start >= total:
        return
    end = total if count is None else min(total, start + max(0, count))
    if end <= start:
        return

    base_in, base_out, base_kern, _, row_stride = image_conv_layout(n)
    pix_idx, phase = divmod(start, 19)
    emitted = 0
    target = end - start

    while emitted < target:
        if variant == "row_wise":
            r = 1 + (pix_idx // side)
            c = 1 + (pix_idx % side)
        else:
            c = 1 + (pix_idx // side)
            r = 1 + (pix_idx % side)
        out_addr = base_out + r * row_stride + c * ELEM_SIZE
        while phase < 18 and emitted < target:
            k = phase >> 1
            if (phase & 1) == 0:
                dr = (k // 3) - 1
                dc = (k % 3) - 1
                yield ("R", base_in + (r + dr) * row_stride + (c + dc) * ELEM_SIZE)
            else:
                yield ("R", base_kern + k * ELEM_SIZE)
            phase += 1
            emitted += 1
        if phase == 18 and emitted < target:
            yield ("W", out_addr)
            phase = 0
            emitted += 1
            pix_idx += 1

KERNEL_3X3 = (
    (1.0 / 16.0, 2.0 / 16.0, 1.0 / 16.0),
    (2.0 / 16.0, 4.0 / 16.0, 2.0 / 16.0),
    (1.0 / 16.0, 2.0 / 16.0, 1.0 / 16.0),
)

EXPECTED_LOCALITY = {
    "row_wise": (
        "High spatial and temporal locality. As the inner loop moves horizontally across "
        "columns, consecutive pixels and output writes share contiguous cache lines "
        "(stride = 4 B), and rows y-1, y, y+1 are reused immediately by adjacent pixels "
        "and the next row iteration."
    ),
    "col_wise": (
        "Poor spatial locality and severe conflict pressure. Moving vertically down a "
        "column jumps by row stride (width × 4 B) on every pixel and output write. "
        "For power-of-2 widths (64, 128), vertical accesses repeatedly collide on the "
        "same cache sets before neighboring horizontal pixels in the line are reused."
    ),
}


def run_image_conv(
    variant: str,
    n: int = 64,
    seed: int = 2026,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Execute 2D 3x3 image convolution and return (trace, metadata, verification)."""
    if variant not in ("row_wise", "col_wise"):
        raise ValueError(f"Unsupported image_conv variant: {variant}")

    if full_trace and n > 600:
        interior = max(0, n - 2) * max(0, n - 2)
        exact_total = interior * 19
        est_gib = exact_total * 13 / (1024 ** 3)
        raise ValueError(
            f"image_conv {n}x{n} full trace has {exact_total:,} accesses (~{est_gib:,.2f} GiB), "
            f"which is too large to materialize in RAM. Use iter_image_conv_trace() to stream or paginate."
        )

    rng = random.Random(seed)
    if n <= MAX_IN_MEMORY_IMAGE_N or full_trace:
        sampled = False
        win = n
    else:
        # Preserve exact N x N row stride while executing a representative window
        # so large Group 1-4 sizes (e.g. 2560..5120) run in < 0.5s without timing out.
        sampled = True
        win = 96

    img = [[rng.random() * 255.0 for _ in range(win)] for _ in range(win)]
    out = [[0.0] * win for _ in range(win)]

    tracer = MemoryTracer(base_address=0x60000000, page_align=4096)
    img_bytes = n * n * ELEM_SIZE
    row_stride = n * ELEM_SIZE

    base_in = tracer.alloc_region("input_image", img_bytes, align=4096)
    base_out = tracer.alloc_region("output_image", img_bytes, align=4096)
    base_kern = tracer.alloc_region("kernel_3x3", 9 * ELEM_SIZE, align=4096)

    rec_r = tracer.record_read
    rec_w = tracer.record_write

    if variant == "row_wise":
        for r in range(1, win - 1):
            out_row = base_out + r * row_stride
            for c in range(1, win - 1):
                acc = 0.0
                for dr in (-1, 0, 1):
                    in_row = base_in + (r + dr) * row_stride
                    k_row = (dr + 1) * 3
                    img_r = img[r + dr]
                    kern_r = KERNEL_3X3[dr + 1]
                    for dc in (-1, 0, 1):
                        rec_r(in_row + (c + dc) * ELEM_SIZE)
                        rec_r(base_kern + (k_row + dc + 1) * ELEM_SIZE)
                        acc += img_r[c + dc] * kern_r[dc + 1]
                out[r][c] = acc
                rec_w(out_row + c * ELEM_SIZE)
    else:  # col_wise
        for c in range(1, win - 1):
            for r in range(1, win - 1):
                acc = 0.0
                for dr in (-1, 0, 1):
                    in_row = base_in + (r + dr) * row_stride
                    k_row = (dr + 1) * 3
                    img_r = img[r + dr]
                    kern_r = KERNEL_3X3[dr + 1]
                    for dc in (-1, 0, 1):
                        rec_r(in_row + (c + dc) * ELEM_SIZE)
                        rec_r(base_kern + (k_row + dc + 1) * ELEM_SIZE)
                        acc += img_r[c + dc] * kern_r[dc + 1]
                out[r][c] = acc
                rec_w(base_out + r * row_stride + c * ELEM_SIZE)

    checksum = sum(sum(row) for row in out)
    interior = max(0, n - 2) * max(0, n - 2)
    exact_reads = interior * 18   # 9 pixel reads + 9 kernel weight reads per output pixel
    exact_writes = interior       # 1 output pixel write
    exact_total = exact_reads + exact_writes

    metadata = tracer.build_metadata(
        workload_id="image_conv",
        workload_name="Image Processing (2D Convolution)",
        variant_id=variant,
        variant_name="Row-Wise Traversal" if variant == "row_wise" else "Column-Wise Traversal",
        category="A",
        size_label=f"{n}x{n}",
        input_params={
            "image_dim": n,
            "is_scaled": sampled,
            "sampled_accesses": len(tracer.accesses),
            "expected_reads": exact_reads,
            "expected_writes": exact_writes,
            "expected_total_accesses": exact_total,
            "sampled_window": f"{win}x{win}" if sampled else "full",
            "kernel_size": "3x3 Gaussian",
            "element_size_bytes": ELEM_SIZE,
            "single_image_bytes": img_bytes,
            "total_working_set_bytes": 2 * img_bytes + 9 * ELEM_SIZE,
            "row_stride_bytes": row_stride,
            "seed": seed,
            "checksum": round(checksum, 4),
        },
        addressing_model=(
            f"Row-major 2D float32 ({ELEM_SIZE} B/pixel) image buffers on 4 KB-aligned virtual "
            f"regions starting at 0x60000000: base + (row * {n} + col) * {ELEM_SIZE}. "
            + (
                f"Uses exact {n}x{n} stride layout over a representative {win}x{win} execution window."
                if sampled
                else "Every 3x3 neighborhood pixel read, kernel weight read, and filtered output write is logged."
            )
        ),
        expected_locality=EXPECTED_LOCALITY[variant],
    )
    return tracer.accesses, metadata, {"checksum": round(checksum, 6), "regions": tracer.regions}
