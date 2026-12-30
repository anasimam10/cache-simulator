"""
Category B Workload 1: Array vs. Linked List Traversal.

Traverses the exact same sequence of integer values stored either in:
1. A contiguous byte-addressed array (int64 elements, stride = 8 B), OR
2. A realistic heap-allocated singly linked list whose nodes are placed at
   non-contiguous virtual heap addresses (simulating malloc fragmentation across
   pages), reading both each node's value and its `next` pointer.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

ELEM_SIZE = 8
NODE_SIZE = 24        # Realistic 64-bit struct: 8B header + 8B value + 8B next ptr
HEAP_SLOT_STRIDE = 192  # Fragmented allocation spacing across heap slots (3 cache lines)

EXPECTED_LOCALITY = {
    "array": (
        "Textbook maximum spatial locality: adjacent 8-byte elements share the same "
        "cache line, so a single miss prefetches 2, 4, 8, or 16 elements depending on "
        "block size (16 B–128 B). On repeated passes, temporal locality is high if "
        "the array fits inside cache; otherwise every pass experiences streaming misses."
    ),
    "linked_list": (
        "Extremely poor spatial locality due to pointer-chasing across non-contiguous, "
        "fragmented heap nodes. Each node lookup tends to land on an uncached line, so "
        "increasing block size brings almost NO benefit—and at fixed cache capacity can "
        "even hurt performance by reducing the total number of cache lines available!"
    ),
}


@dataclass
class _Node:
    value: int
    addr: int
    next: Optional["_Node"] = None


def iter_array_vs_list_trace(
    variant: str,
    n: int = 2048,
    passes: int = 6,
    seed: int = 2026,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """Stream exact array or fragmented linked-list accesses without buffering the full trace."""
    if variant not in ("array", "linked_list"):
        raise ValueError(f"Unsupported array_vs_list variant: {variant}")
    if start < 0:
        start = 0

    if variant == "array":
        total = n * passes
        if start >= total:
            return
        end = total if count is None else min(total, start + max(0, count))
        base_arr = 0x30000000
        i = start % n
        emitted = 0
        target = end - start
        while emitted < target:
            yield ("R", base_arr + i * ELEM_SIZE)
            emitted += 1
            i += 1
            if i >= n:
                i = 0
    else:
        total = n * passes * 2
        if start >= total:
            return
        end = total if count is None else min(total, start + max(0, count))
        rng = random.Random(seed)
        # Advance RNG identically to run_array_vs_list (values consumed before shuffle)
        for _ in range(n):
            rng.randint(1, 10_000)
        pool_slots = n * 2
        base_heap = 0x30000000
        slot_indices = list(range(pool_slots))
        rng.shuffle(slot_indices)
        node_addrs = [base_heap + slot_indices[i] * HEAP_SLOT_STRIDE for i in range(n)]

        step_idx, field_idx = divmod(start, 2)
        node_idx = step_idx % n
        emitted = 0
        target = end - start
        while emitted < target:
            addr = node_addrs[node_idx]
            if field_idx == 0:
                yield ("R", addr + 8)
                emitted += 1
                field_idx = 1
                if emitted >= target:
                    return
            yield ("R", addr + 16)
            emitted += 1
            field_idx = 0
            node_idx += 1
            if node_idx >= n:
                node_idx = 0


def run_array_vs_list(
    variant: str,
    n: int = 2048,
    passes: int = 6,
    seed: int = 2026,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Execute sequential traversal over an array or fragmented linked list."""
    if variant not in ("array", "linked_list"):
        raise ValueError(f"Unsupported array_vs_list variant: {variant}")

    rng = random.Random(seed)
    values = [rng.randint(1, 10_000) for _ in range(n)]

    tracer = MemoryTracer(base_address=0x30000000, page_align=4096)
    rec_r = tracer.record_read
    total_sum = 0

    if variant == "array":
        arr_bytes = n * ELEM_SIZE
        base_arr = tracer.alloc_region("contiguous_array", arr_bytes, align=4096)
        for _ in range(passes):
            for i in range(n):
                rec_r(base_arr + i * ELEM_SIZE)
                total_sum += values[i]
        working_set = arr_bytes
        addr_model = (
            f"Contiguous int64 array ({ELEM_SIZE} B/element) starting at 0x30000000 "
            f"traversed sequentially for {passes} passes."
        )
    else:
        # Simulate fragmented malloc heap: shuffle slot indices across a larger pool
        pool_slots = n * 2
        heap_bytes = pool_slots * HEAP_SLOT_STRIDE
        base_heap = tracer.alloc_region("fragmented_heap", heap_bytes, align=4096)
        slot_indices = list(range(pool_slots))
        rng.shuffle(slot_indices)

        # Build actual linked list nodes assigned to scattered heap byte addresses
        nodes: List[_Node] = []
        for i in range(n):
            node_addr = base_heap + slot_indices[i] * HEAP_SLOT_STRIDE
            nodes.append(_Node(value=values[i], addr=node_addr))
        for i in range(n - 1):
            nodes[i].next = nodes[i + 1]
        head = nodes[0]

        for _ in range(passes):
            curr = head
            while curr is not None:
                rec_r(curr.addr + 8)   # node->value field
                total_sum += curr.value
                rec_r(curr.addr + 16)  # node->next pointer field
                curr = curr.next
        working_set = n * NODE_SIZE
        addr_model = (
            f"Actual singly linked list of {n:,} nodes ({NODE_SIZE} B struct: 8 B header, "
            f"8 B value, 8 B next ptr) placed in deterministically shuffled heap slots "
            f"(spacing {HEAP_SLOT_STRIDE} B across {heap_bytes // 1024} KB virtual heap) to "
            f"reflect fragmented malloc() placement. Each step reads value (+8) and next (+16)."
        )

    metadata = tracer.build_metadata(
        workload_id="array_vs_list",
        workload_name="Array vs. Linked List Traversal",
        variant_id=variant,
        variant_name="Contiguous Array" if variant == "array" else "Linked List (Heap)",
        category="B",
        size_label=f"N={n:,} ({passes} passes)",
        input_params={
            "num_elements": n,
            "passes": passes,
            "element_size_bytes": ELEM_SIZE if variant == "array" else NODE_SIZE,
            "total_working_set_bytes": working_set,
            "seed": seed,
            "checksum": total_sum,
        },
        addressing_model=addr_model,
        expected_locality=EXPECTED_LOCALITY[variant],
    )
    return tracer.accesses, metadata, {"checksum": total_sum, "regions": tracer.regions}
