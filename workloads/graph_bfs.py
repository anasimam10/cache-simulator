"""
Category B Workload 3: Graph Traversal — BFS (Adjacency Matrix vs. Adjacency List).

Executes real Breadth-First Search (BFS) starting from vertex 0 on the exact
same deterministic sparse graph (avg degree ~6) represented as:
1. adj_matrix: dense V x V matrix of 1-byte (uint8) flags (row-major)
2. adj_list:   compact CSR-style neighbor lists (4-byte offsets + 4-byte edge targets)

Both variants share identical visited/queue arrays and verify identical traversal
order and visited vertex count.
"""

from __future__ import annotations

import random
from collections import deque
from typing import Iterator, List, Optional, Tuple

from simulator.tracer import MemoryAccess, MemoryTracer, TraceMetadata

EDGE_FLAG_SIZE = 1   # uint8 for adjacency matrix cell
INT_SIZE = 4         # int32 for vertex IDs / offsets
AVG_DEGREE = 6

EXPECTED_LOCALITY = {
    "adj_matrix": (
        "High spatial locality within each row scan (contiguous 1-byte flags), "
        "but extreme memory waste and capacity pressure on sparse graphs. Every "
        "dequeued vertex must inspect ALL V columns (O(V²) accesses), thrashing "
        "the cache for large V even when only ~6 edges exist per vertex."
    ),
    "adj_list": (
        "Far fewer total memory accesses (O(V + E)) with strong sequential spatial "
        "locality along each vertex's compact edge slice. However, indexing "
        "visited[neighbor] introduces irregular, non-sequential jumps across the "
        "visited array based on graph connectivity."
    ),
}


def _build_graph(num_vertices: int, seed: int) -> List[List[int]]:
    """Build a deterministic connected undirected sparse graph."""
    rng = random.Random(seed)
    adj_sets = [set() for _ in range(num_vertices)]

    # Spanning chain so graph is always connected from vertex 0
    for u in range(num_vertices - 1):
        adj_sets[u].add(u + 1)
        adj_sets[u + 1].add(u)

    target_edges = (num_vertices * AVG_DEGREE) // 2
    attempts = 0
    cur_edges = num_vertices - 1
    while cur_edges < target_edges and attempts < target_edges * 6:
        u = rng.randrange(num_vertices)
        v = rng.randrange(num_vertices)
        attempts += 1
        if u != v and v not in adj_sets[u]:
            adj_sets[u].add(v)
            adj_sets[v].add(u)
            cur_edges += 1

    return [sorted(s) for s in adj_sets]


def _align_up(addr: int, align: int = 4096) -> int:
    return ((addr + align - 1) // align) * align


def iter_graph_bfs_trace(
    variant: str,
    n: int = 256,
    seed: int = 2026,
    start: int = 0,
    count: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """
    Stream exact BFS memory accesses for either adjacency matrix or CSR adjacency
    list without storing the full trace in RAM.
    """
    if variant not in ("adj_matrix", "adj_list"):
        raise ValueError(f"Unsupported graph_bfs variant: {variant}")
    if start < 0:
        start = 0
    if count is not None and count <= 0:
        return

    adj = _build_graph(n, seed)
    base_visited = 0x70000000
    base_queue = _align_up(base_visited + n * EDGE_FLAG_SIZE, 4096)
    next_after_q = _align_up(base_queue + n * INT_SIZE, 4096)

    visited = [False] * n
    q: deque[int] = deque([0])
    head = 0
    tail = 0
    visited[0] = True

    def _raw_stream() -> Iterator[MemoryAccess]:
        nonlocal head, tail
        yield ("W", base_visited + 0)
        yield ("W", base_queue + tail * INT_SIZE)
        tail += 1
        if variant == "adj_matrix":
            base_mat = next_after_q
            while q:
                yield ("R", base_queue + head * INT_SIZE)
                head += 1
                u = q.popleft()
                row_addr = base_mat + u * n * EDGE_FLAG_SIZE
                nbr_set = set(adj[u])
                for v in range(n):
                    yield ("R", row_addr + v * EDGE_FLAG_SIZE)
                    if v in nbr_set:
                        yield ("R", base_visited + v)
                        if not visited[v]:
                            visited[v] = True
                            yield ("W", base_visited + v)
                            q.append(v)
                            yield ("W", base_queue + tail * INT_SIZE)
                            tail += 1
        else:
            offsets = [0] * (n + 1)
            flat_edges: List[int] = []
            for u in range(n):
                offsets[u] = len(flat_edges)
                flat_edges.extend(adj[u])
            offsets[n] = len(flat_edges)
            off_bytes = (n + 1) * INT_SIZE
            base_off = next_after_q
            base_edges = _align_up(base_off + off_bytes, 4096)
            while q:
                yield ("R", base_queue + head * INT_SIZE)
                head += 1
                u = q.popleft()
                yield ("R", base_off + u * INT_SIZE)
                yield ("R", base_off + (u + 1) * INT_SIZE)
                for ei in range(offsets[u], offsets[u + 1]):
                    yield ("R", base_edges + ei * INT_SIZE)
                    v = flat_edges[ei]
                    yield ("R", base_visited + v)
                    if not visited[v]:
                        visited[v] = True
                        yield ("W", base_visited + v)
                        q.append(v)
                        yield ("W", base_queue + tail * INT_SIZE)
                        tail += 1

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


def run_graph_bfs(
    variant: str,
    n: int = 256,
    seed: int = 2026,
    full_trace: bool = False,
) -> Tuple[List[MemoryAccess], TraceMetadata, dict]:
    """Execute BFS using an adjacency matrix or adjacency list."""
    if variant not in ("adj_matrix", "adj_list"):
        raise ValueError(f"Unsupported graph_bfs variant: {variant}")

    adj = _build_graph(n, seed)
    num_edges = sum(len(nbrs) for nbrs in adj)

    tracer = MemoryTracer(base_address=0x70000000, page_align=4096)
    base_visited = tracer.alloc_region("visited", n * EDGE_FLAG_SIZE, align=4096)
    base_queue = tracer.alloc_region("bfs_queue", n * INT_SIZE, align=4096)
    rec_r = tracer.record_read
    rec_w = tracer.record_write

    visited = [False] * n
    q: deque[int] = deque([0])
    head = 0
    tail = 0
    visited[0] = True
    rec_w(base_visited + 0)
    rec_w(base_queue + tail * INT_SIZE)
    tail += 1

    visit_order_checksum = 0
    visited_count = 1

    if variant == "adj_matrix":
        mat_bytes = n * n * EDGE_FLAG_SIZE
        base_mat = tracer.alloc_region("adj_matrix", mat_bytes, align=4096)
        # Keep memory light for large V (e.g. 2000-4000) by tracing row scans using adj sets
        # and capping logged dense row scans to first 64 dequeued vertices when V > 512.
        sampled_mat = (n > 512) and not full_trace
        max_logged_rows = 64 if sampled_mat else n
        logged_rows = 0

        while q:
            rec_r(base_queue + head * INT_SIZE)
            head += 1
            u = q.popleft()
            visit_order_checksum += u * visited_count
            row_addr = base_mat + u * n * EDGE_FLAG_SIZE
            nbrs = adj[u]
            if logged_rows < max_logged_rows:
                nbr_set = set(nbrs)
                for v in range(n):
                    rec_r(row_addr + v * EDGE_FLAG_SIZE)
                    if v in nbr_set:
                        rec_r(base_visited + v)
                        if not visited[v]:
                            visited[v] = True
                            rec_w(base_visited + v)
                            q.append(v)
                            rec_w(base_queue + tail * INT_SIZE)
                            tail += 1
                            visited_count += 1
                logged_rows += 1
            else:
                for v in nbrs:
                    if not visited[v]:
                        visited[v] = True
                        q.append(v)
                        tail += 1
                        visited_count += 1
        working_set = mat_bytes + n * (EDGE_FLAG_SIZE + INT_SIZE)
        addr_model = (
            f"Dense {n}x{n} uint8 ({EDGE_FLAG_SIZE} B/cell, {mat_bytes // 1024} KB) row-major "
            f"adjacency matrix at 0x{base_mat:08X}, plus 4 KB-aligned visited (1 B) and queue (4 B) arrays."
            + (f" Logs first {max_logged_rows} full row scans for fast interactive simulation." if sampled_mat else "")
        )
    else:
        # Build CSR-style contiguous offset + edge arrays
        offsets = [0] * (n + 1)
        flat_edges: List[int] = []
        for u in range(n):
            offsets[u] = len(flat_edges)
            flat_edges.extend(adj[u])
        offsets[n] = len(flat_edges)

        off_bytes = (n + 1) * INT_SIZE
        edge_bytes = len(flat_edges) * INT_SIZE
        base_off = tracer.alloc_region("adj_offsets", off_bytes, align=4096)
        base_edges = tracer.alloc_region("adj_edges", edge_bytes, align=4096)

        while q:
            rec_r(base_queue + head * INT_SIZE)
            head += 1
            u = q.popleft()
            visit_order_checksum += u * visited_count
            rec_r(base_off + u * INT_SIZE)
            rec_r(base_off + (u + 1) * INT_SIZE)
            start = offsets[u]
            end = offsets[u + 1]
            for ei in range(start, end):
                rec_r(base_edges + ei * INT_SIZE)
                v = flat_edges[ei]
                rec_r(base_visited + v)
                if not visited[v]:
                    visited[v] = True
                    rec_w(base_visited + v)
                    q.append(v)
                    rec_w(base_queue + tail * INT_SIZE)
                    tail += 1
                    visited_count += 1
        working_set = off_bytes + edge_bytes + n * (EDGE_FLAG_SIZE + INT_SIZE)
        addr_model = (
            f"Compact CSR adjacency list ({off_bytes} B offsets + {edge_bytes} B int32 edges for "
            f"{num_edges:,} directed edges), plus 4 KB-aligned visited (1 B) and queue (4 B) arrays."
        )

    # Exact full-BFS memory access totals
    if variant == "adj_matrix":
        exact_reads = n + (n * n) + num_edges   # queue pops + full V*V row scans + visited checks
        exact_writes = 2 * n                    # visited marks + queue pushes
        exact_total = exact_reads + exact_writes
        is_scaled = (n > 512) and not full_trace
    else:
        exact_reads = tracer.read_count
        exact_writes = tracer.write_count
        exact_total = len(tracer.accesses)
        is_scaled = False

    metadata = tracer.build_metadata(
        workload_id="graph_bfs",
        workload_name="Graph Traversal (BFS)",
        variant_id=variant,
        variant_name="BFS — Adjacency Matrix" if variant == "adj_matrix" else "BFS — Adjacency List",
        category="B",
        size_label=f"V={n:,}, E={num_edges // 2:,}",
        input_params={
            "vertices": n,
            "undirected_edges": num_edges // 2,
            "directed_entries": num_edges,
            "avg_degree": round(num_edges / n, 2),
            "visited_count": visited_count,
            "order_checksum": visit_order_checksum,
            "total_working_set_bytes": working_set,
            "is_scaled": is_scaled,
            "sampled_accesses": len(tracer.accesses),
            "expected_reads": exact_reads,
            "expected_writes": exact_writes,
            "expected_total_accesses": exact_total,
            "seed": seed,
        },
        addressing_model=addr_model,
        expected_locality=EXPECTED_LOCALITY[variant],
    )
    return tracer.accesses, metadata, {
        "visited_count": visited_count,
        "order_checksum": visit_order_checksum,
        "regions": tracer.regions,
    }
