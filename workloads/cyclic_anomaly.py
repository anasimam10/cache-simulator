"""
Anomaly Study Workload: Cyclic Working-Set Loop (LRU Thrashing & Belady's Anomaly).

Executes a real cyclic buffer traversal loop over K distinct cache-line-aligned
slots across repeated passes. Demonstrates two famous counter-intuitive cache
behaviors empirically:
1. LRU Thrashing: When K = cache_lines + 1 (just 1 block larger than the cache),
   LRU achieves 0% hit rate while FIFO/Random can outperform LRU on certain loops
   (or specifically Random retains partial hit rate!).
2. Belady's Anomaly (FIFO): Under FIFO replacement, increasing cache capacity
   can counter-intuitively INCREASE misses on specific access patterns generated
   by a real indexed ring-buffer lookup routine.
"""

from __future__ import annotations

from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

EXPECTED_LOCALITY = {
    "cyclic_thrash": (
        "Classic LRU thrashing pattern: a program cycles sequentially through "
        "K distinct cache-line-aligned blocks (e.g., K = 17 blocks against a 16-line "
        "cache). Because every block is evicted right before it is needed again, "
        "LRU suffers a catastrophic 0% hit rate—worse than Random replacement!"
    ),
    "belady_fifo": (
        "Demonstrates Belady's Anomaly under FIFO: a real ring-buffer pattern "
        "(period 12 repeating [0,1,2,3,0,1,4,0,1,2,3,4]) executed across many passes. "
        "With FIFO replacement, a 3-line cache produces FEWER misses than a 4-line "
        "cache—violating the intuition that larger cache capacity always helps!"
    ),
}


def iter_cyclic_anomaly_trace(
    variant: str,
    passes: int = 200,
    cycle_blocks: int = 17,
    block_stride: int = 64,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """Stream exact cyclic anomaly accesses in O(1) RAM with O(1) seek."""
    if variant not in ("cyclic_thrash", "belady_fifo"):
        raise ValueError(f"Unsupported cyclic_anomaly variant: {variant}")
    if start < 0:
        start = 0
    base = 0x50000000
    if variant == "cyclic_thrash":
        total = passes * cycle_blocks
        if start >= total:
            return
        end = total if count is None else min(total, start + max(0, count))
        idx = start % cycle_blocks
        for _ in range(end - start):
            yield ("R", base + idx * block_stride)
            idx += 1
            if idx >= cycle_blocks:
                idx = 0
    else:
        pattern = (0, 1, 2, 3, 0, 1, 4, 0, 1, 2, 3, 4)
        plen = len(pattern)
        total = passes * plen
        if start >= total:
            return
        end = total if count is None else min(total, start + max(0, count))
        idx = start % plen
        for _ in range(end - start):
            yield ("R", base + pattern[idx] * block_stride)
            idx += 1
            if idx >= plen:
                idx = 0


def run_cyclic_anomaly(
    variant: str,
    passes: int = 200,
    cycle_blocks: int = 17,
    block_stride: int = 64,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Generate a real-execution trace exposing LRU thrashing or Belady's anomaly."""
    if variant not in ("cyclic_thrash", "belady_fifo"):
        raise ValueError(f"Unsupported cyclic_anomaly variant: {variant}")

    tracer = MemoryTracer(base_address=0x50000000, page_align=4096)
    rec_r = tracer.record_read

    if variant == "cyclic_thrash":
        num_slots = cycle_blocks
        base = tracer.alloc_region("ring_buffer", num_slots * block_stride, align=4096)
        buf = [i * 10 for i in range(num_slots)]
        checksum = 0
        for _ in range(passes):
            for idx in range(num_slots):
                rec_r(base + idx * block_stride)
                checksum += buf[idx]
        size_label = f"{cycle_blocks} blocks x {passes} passes"
        params = {
            "cycle_blocks": cycle_blocks,
            "block_stride_bytes": block_stride,
            "passes": passes,
            "checksum": checksum,
        }
        addr_model = (
            f"Ring-buffer loop scanning {cycle_blocks} elements spaced by {block_stride} B "
            f"(one element per cache line) for {passes} consecutive passes."
        )
    else:
        # Classic Belady sequence driven by a real table-lookup loop
        pattern = [0, 1, 2, 3, 0, 1, 4, 0, 1, 2, 3, 4]
        base = tracer.alloc_region("lookup_table", 5 * block_stride, align=4096)
        table = [100 + i for i in range(5)]
        checksum = 0
        for _ in range(passes):
            for idx in pattern:
                rec_r(base + idx * block_stride)
                checksum += table[idx]
        size_label = f"12-step pattern x {passes} passes"
        params = {
            "pattern": pattern,
            "unique_blocks": 5,
            "block_stride_bytes": block_stride,
            "passes": passes,
            "checksum": checksum,
        }
        addr_model = (
            f"Indexed lookup loop reading 5 distinct slots spaced by {block_stride} B "
            f"in repeating schedule [0,1,2,3,0,1,4,0,1,2,3,4] over {passes} iterations."
        )

    metadata = tracer.build_metadata(
        workload_id="cyclic_anomaly",
        workload_name="Anomaly Showcase (Cyclic & Belady)",
        variant_id=variant,
        variant_name="Cyclic LRU Thrashing" if variant == "cyclic_thrash" else "Belady's FIFO Anomaly",
        category="Anomaly",
        size_label=size_label,
        input_params=params,
        addressing_model=addr_model,
        expected_locality=EXPECTED_LOCALITY[variant],
    )
    return tracer.accesses, metadata, {"checksum": checksum, "regions": tracer.regions}
