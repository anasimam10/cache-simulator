"""
Memory access tracing and serialization utilities.

Workloads run real algorithms and record every logical memory read/write via
MemoryTracer, mapping program data structures onto a realistic, deterministic
byte-addressed 32-bit virtual address space.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

MemoryAccess = Tuple[str, int]  # (op: 'R' | 'W', byte_address: int)


@dataclass
class TraceMetadata:
    workload_id: str
    workload_name: str
    variant_id: str
    variant_name: str
    category: str
    size_label: str
    input_params: Dict[str, object]
    trace_length: int
    reads: int
    writes: int
    unique_addresses: int
    min_address_hex: str
    max_address_hex: str
    addressing_model: str
    expected_locality: str

    def to_dict(self) -> dict:
        return asdict(self)


class MemoryTracer:
    """
    Deterministic byte-address allocator & access recorder for real workload execution.

    Maintains a monotonically advancing virtual heap pointer (aligned to 4 KB pages
    by default) so separate arrays/structures occupy distinct, non-overlapping byte
    ranges with reproducible addresses across runs.
    """

    def __init__(self, base_address: int = 0x10000000, page_align: int = 4096) -> None:
        self.base_address = base_address
        self.page_align = page_align
        self._next_addr = base_address
        self.accesses: List[MemoryAccess] = []
        self.regions: List[Dict[str, object]] = []
        self._reads = 0
        self._writes = 0

    def alloc_region(self, name: str, num_bytes: int, align: Optional[int] = None) -> int:
        """Allocate a contiguous byte-addressed virtual memory region."""
        alignment = align if align is not None else self.page_align
        if alignment > 1 and (self._next_addr % alignment) != 0:
            self._next_addr += alignment - (self._next_addr % alignment)
        start = self._next_addr
        self._next_addr += num_bytes
        self.regions.append({
            "name": name,
            "start_addr": start,
            "start_hex": f"0x{start:08X}",
            "size_bytes": num_bytes,
            "end_hex": f"0x{start + num_bytes:08X}",
        })
        return start

    def record_read(self, address: int) -> None:
        self.accesses.append(("R", address))
        self._reads += 1

    def record_write(self, address: int) -> None:
        self.accesses.append(("W", address))
        self._writes += 1

    @property
    def read_count(self) -> int:
        return self._reads

    @property
    def write_count(self) -> int:
        return self._writes

    def build_metadata(
        self,
        workload_id: str,
        workload_name: str,
        variant_id: str,
        variant_name: str,
        category: str,
        size_label: str,
        input_params: Dict[str, object],
        addressing_model: str,
        expected_locality: str,
    ) -> TraceMetadata:
        addrs = [a for _, a in self.accesses]
        min_a = min(addrs) if addrs else 0
        max_a = max(addrs) if addrs else 0
        return TraceMetadata(
            workload_id=workload_id,
            workload_name=workload_name,
            variant_id=variant_id,
            variant_name=variant_name,
            category=category,
            size_label=size_label,
            input_params=input_params,
            trace_length=len(self.accesses),
            reads=self._reads,
            writes=self._writes,
            unique_addresses=len(set(addrs)),
            min_address_hex=f"0x{min_a:08X}",
            max_address_hex=f"0x{max_a:08X}",
            addressing_model=addressing_model,
            expected_locality=expected_locality,
        )


def save_trace(
    filepath: str,
    accesses: Iterable[MemoryAccess],
    metadata: Optional[TraceMetadata] = None,
    max_lines: Optional[int] = None,
    expected_total_accesses: Optional[int] = None,
) -> int:
    """
    Save memory trace in standard human-readable `<OP> 0x<HEX_ADDR>` format.
    Streams line-by-line so arbitrarily large iterators do not fill RAM.
    If max_lines is provided, saves a prefix sample and labels it accordingly.
    Also writes a sibling `.meta.json` file when metadata is provided.
    """
    os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
    if expected_total_accesses is None and metadata is not None:
        raw_expected = metadata.input_params.get("expected_total_accesses")
        expected_total_accesses = int(raw_expected) if raw_expected is not None else metadata.trace_length
    if expected_total_accesses is None and isinstance(accesses, Sequence):
        expected_total_accesses = len(accesses)

    # Stream lines to a temporary body buffer file? No, count lines written and
    # write directly when header can be finalized or seek back if small; to stay
    # strictly O(1) RAM and exact, write body lines via a temp sibling file or
    # know exact saved count up front when possible.
    tmp_body = filepath + ".body.tmp"
    saved = 0
    chunk: List[str] = []
    chunk_size = 10000
    with open(tmp_body, "w", encoding="utf-8") as bf:
        for op, addr in accesses:
            if max_lines is not None and saved >= max_lines:
                break
            chunk.append(f"{op} 0x{addr:08X}")
            saved += 1
            if len(chunk) >= chunk_size:
                bf.write("\n".join(chunk) + "\n")
                chunk.clear()
        if chunk:
            bf.write("\n".join(chunk) + "\n")
            chunk.clear()

    full_total = expected_total_accesses if expected_total_accesses is not None else saved
    is_sample = saved < full_total
    trace_type = "SAMPLE" if is_sample else "FULL"

    with open(filepath, "w", encoding="utf-8") as f:
        if metadata:
            f.write(f"# workload={metadata.workload_id} variant={metadata.variant_id} size={metadata.size_label}\n")
            f.write(f"# trace_type={trace_type}\n")
            f.write(f"# full_workload_accesses={full_total} saved_lines={saved}\n")
            f.write(f"# full_trace_length={metadata.trace_length} saved_lines={saved}\n")
            if is_sample:
                f.write(
                    f"# note: sample only — saved {saved:,} of {full_total:,} full workload accesses.\n"
                )
            f.write("# format: <R|W> <HEX_BYTE_ADDRESS>\n")
        with open(tmp_body, "r", encoding="utf-8") as bf:
            while True:
                buf = bf.read(1024 * 1024)
                if not buf:
                    break
                f.write(buf)
    os.remove(tmp_body)

    if metadata:
        meta_path = filepath + ".meta.json"
        meta_dict = metadata.to_dict()
        meta_dict["saved_lines"] = saved
        meta_dict["expected_total_accesses"] = full_total
        meta_dict["is_sample"] = is_sample
        meta_dict["trace_type"] = trace_type
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta_dict, f, indent=2)
    return saved


def _parse_trace_line(raw_line: str) -> Optional[MemoryAccess]:
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None
    parts = line.replace(",", " ").split()
    if len(parts) == 1:
        op = "R"
        addr_str = parts[0]
    else:
        first = parts[0].upper()
        if first in ("R", "READ", "L", "LOAD", "0"):
            op = "R"
            addr_str = parts[1]
        elif first in ("W", "WRITE", "S", "STORE", "1"):
            op = "W"
            addr_str = parts[1]
        else:
            op = "R"
            addr_str = parts[0]
    addr = int(addr_str, 16) if addr_str.lower().startswith("0x") else int(addr_str)
    return (op, addr)


def iter_trace_lines(
    filepath: str,
    offset: int = 0,
    limit: Optional[int] = None,
) -> Iterator[MemoryAccess]:
    """Stream memory accesses from a trace file starting at `offset` without loading it into RAM."""
    if offset < 0:
        offset = 0
    if limit is not None and limit <= 0:
        return
    idx = 0
    yielded = 0
    with open(filepath, "r", encoding="utf-8") as f:
        for raw_line in f:
            parsed = _parse_trace_line(raw_line)
            if parsed is None:
                continue
            if idx < offset:
                idx += 1
                continue
            yield parsed
            idx += 1
            yielded += 1
            if limit is not None and yielded >= limit:
                break


def count_trace_lines(filepath: str) -> int:
    """Count non-comment access lines in a trace file in O(1) RAM."""
    count = 0
    with open(filepath, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if line and not line.startswith("#"):
                count += 1
    return count


def load_trace(filepath: str) -> List[MemoryAccess]:
    """Load memory trace from text format (`R 0x10000000` or `0x10000000` per line)."""
    return list(iter_trace_lines(filepath))


def parse_trace_text(text: str) -> List[MemoryAccess]:
    """Parse pasted trace text from the UI into (op, byte_address) tuples."""
    accesses: List[MemoryAccess] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace(",", " ").split()
        if len(parts) == 1:
            op = "R"
            addr_str = parts[0]
        else:
            first = parts[0].upper()
            if first in ("R", "READ", "L", "LOAD"):
                op = "R"
                addr_str = parts[1]
            elif first in ("W", "WRITE", "S", "STORE"):
                op = "W"
                addr_str = parts[1]
            else:
                op = "R"
                addr_str = parts[0]
        try:
            addr = int(addr_str, 16) if addr_str.lower().startswith("0x") else int(addr_str)
        except ValueError:
            continue
        accesses.append((op, addr))
    return accesses
