"""
Configurable Cache Simulator core implementation.

Supports:
- Direct-mapped cache (associativity == 1)
- Set-associative cache (2-way, 4-way, 8-way, or any power-of-2 associativity)
- Fully associative cache (associativity == 'fully' or num_sets == 1)
- Replacement policies: LRU, FIFO, RANDOM (seeded for reproducibility)
- Exact byte-address decoding: tag, set index, block offset
- Performance statistics: total accesses, hits, misses, hit rate, miss rate,
  read/write breakdown, AMAT, and optional 3C miss classification
  (compulsory, capacity, conflict).
"""

from __future__ import annotations

import math
import random
from collections import OrderedDict
from dataclasses import dataclass, field, asdict
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union


def _is_power_of_two(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


@dataclass(frozen=True)
class CacheConfig:
    """Configuration parameters for a cache simulation."""

    capacity_bytes: int = 16384           # Total data capacity in bytes
    block_size_bytes: int = 64            # Cache line/block size in bytes
    associativity: Union[int, str] = 4    # 1, 2, 4, 8, ... or "fully"
    replacement_policy: str = "LRU"       # "LRU", "FIFO", "RANDOM"
    address_bits: int = 32                # Address width in bits (32 or 64)
    random_seed: int = 42                 # Seed for deterministic RANDOM replacement
    hit_latency_cycles: float = 1.0       # Used for AMAT calculation
    miss_penalty_cycles: float = 50.0     # Used for AMAT calculation

    def __post_init__(self) -> None:
        if not _is_power_of_two(self.capacity_bytes):
            raise ValueError(f"capacity_bytes must be a power of 2, got {self.capacity_bytes}")
        if not _is_power_of_two(self.block_size_bytes):
            raise ValueError(f"block_size_bytes must be a power of 2, got {self.block_size_bytes}")
        if self.block_size_bytes > self.capacity_bytes:
            raise ValueError(
                f"block_size_bytes ({self.block_size_bytes}) cannot exceed capacity_bytes ({self.capacity_bytes})"
            )
        if self.address_bits not in (16, 24, 32, 48, 64):
            raise ValueError(f"address_bits must be one of 16, 24, 32, 48, 64; got {self.address_bits}")

        policy = str(self.replacement_policy).upper()
        if policy not in ("LRU", "FIFO", "RANDOM"):
            raise ValueError(f"Unsupported replacement_policy: {self.replacement_policy}")
        object.__setattr__(self, "replacement_policy", policy)

        num_lines = self.capacity_bytes // self.block_size_bytes
        if isinstance(self.associativity, str):
            assoc_str = self.associativity.strip().lower()
            if assoc_str in ("fully", "full", "fa", "fully_associative", "fully-associative"):
                resolved_assoc = num_lines
            elif assoc_str in ("direct", "dm", "direct_mapped", "direct-mapped"):
                resolved_assoc = 1
            else:
                resolved_assoc = int(assoc_str)
        else:
            resolved_assoc = int(self.associativity)

        if resolved_assoc < 1 or resolved_assoc > num_lines:
            raise ValueError(
                f"associativity ({resolved_assoc}) must be between 1 and total lines ({num_lines})"
            )
        if not _is_power_of_two(resolved_assoc):
            raise ValueError(f"associativity must be a power of 2, got {resolved_assoc}")
        object.__setattr__(self, "associativity", resolved_assoc)

    @property
    def num_lines(self) -> int:
        return self.capacity_bytes // self.block_size_bytes

    @property
    def num_sets(self) -> int:
        return self.num_lines // int(self.associativity)

    @property
    def offset_bits(self) -> int:
        return int(math.log2(self.block_size_bytes))

    @property
    def index_bits(self) -> int:
        return int(math.log2(self.num_sets)) if self.num_sets > 1 else 0

    @property
    def tag_bits(self) -> int:
        return self.address_bits - self.index_bits - self.offset_bits

    @property
    def organization(self) -> str:
        if int(self.associativity) == 1:
            return "Direct-Mapped"
        if self.num_sets == 1:
            return "Fully Associative"
        return f"{self.associativity}-Way Set-Associative"

    @property
    def effective_policy(self) -> str:
        if int(self.associativity) == 1:
            return "FIXED (Direct-Mapped)"
        return self.replacement_policy

    def decode_address(self, address: int) -> Tuple[int, int, int, int]:
        """Return (tag, set_index, offset, block_address) for a byte address."""
        masked = address & ((1 << self.address_bits) - 1)
        offset_mask = self.block_size_bytes - 1
        offset = masked & offset_mask
        block_addr = masked >> self.offset_bits
        if self.index_bits > 0:
            index_mask = self.num_sets - 1
            set_index = block_addr & index_mask
            tag = block_addr >> self.index_bits
        else:
            set_index = 0
            tag = block_addr
        return tag, set_index, offset, block_addr

    def to_dict(self) -> dict:
        return {
            "capacity_bytes": self.capacity_bytes,
            "block_size_bytes": self.block_size_bytes,
            "associativity": int(self.associativity),
            "organization": self.organization,
            "replacement_policy": self.replacement_policy,
            "effective_policy": self.effective_policy,
            "address_bits": self.address_bits,
            "random_seed": self.random_seed,
            "num_lines": self.num_lines,
            "num_sets": self.num_sets,
            "tag_bits": self.tag_bits,
            "index_bits": self.index_bits,
            "offset_bits": self.offset_bits,
            "hit_latency_cycles": self.hit_latency_cycles,
            "miss_penalty_cycles": self.miss_penalty_cycles,
        }


@dataclass
class AccessEvent:
    """Detailed snapshot of a single memory access for step-by-step visualization."""

    step: int
    op: str
    address: int
    address_hex: str
    block_address: int
    tag: int
    tag_hex: str
    set_index: int
    offset: int
    hit: bool
    miss_type: Optional[str]               # None, "compulsory", "capacity", "conflict"
    evicted_tag: Optional[int]
    evicted_tag_hex: Optional[str]
    way_index: int
    set_state: List[Dict[str, object]]     # Lines inside the accessed set after operation


@dataclass
class SimulationResult:
    """Aggregated statistics and optional visual trace from a cache simulation."""

    config: dict
    total_accesses: int
    hits: int
    misses: int
    hit_rate: float
    miss_rate: float
    reads: int
    writes: int
    read_hits: int
    write_hits: int
    read_misses: int
    write_misses: int
    evictions: int
    compulsory_misses: int
    capacity_misses: int
    conflict_misses: int
    amat_cycles: float
    timeline: List[Dict[str, float]] = field(default_factory=list)
    events: List[Dict[str, object]] = field(default_factory=list)
    spatial_buckets: List[Dict[str, object]] = field(default_factory=list)

    def to_dict(self, include_events: bool = True) -> dict:
        data = asdict(self)
        if not include_events:
            data["events"] = []
        return data

    def to_flat_csv_row(self, extra: Optional[Dict[str, object]] = None) -> Dict[str, object]:
        row: Dict[str, object] = {}
        if extra:
            row.update(extra)
        row.update({
            "capacity_bytes": self.config["capacity_bytes"],
            "block_size_bytes": self.config["block_size_bytes"],
            "associativity": self.config["associativity"],
            "organization": self.config["organization"],
            "replacement_policy": self.config["effective_policy"],
            "num_sets": self.config["num_sets"],
            "num_lines": self.config["num_lines"],
            "total_accesses": self.total_accesses,
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hit_rate, 6),
            "miss_rate": round(self.miss_rate, 6),
            "hit_rate_pct": round(self.hit_rate * 100.0, 4),
            "miss_rate_pct": round(self.miss_rate * 100.0, 4),
            "reads": self.reads,
            "writes": self.writes,
            "evictions": self.evictions,
            "compulsory_misses": self.compulsory_misses,
            "capacity_misses": self.capacity_misses,
            "conflict_misses": self.conflict_misses,
            "amat_cycles": round(self.amat_cycles, 4),
        })
        return row


class CacheSimulator:
    """
    Fast, accurate byte-addressed cache simulator.

    Supports both high-speed batch evaluation (for million-access traces) and
    detailed step-by-step event capture (for interactive UI visualization).
    """

    def __init__(self, config: CacheConfig) -> None:
        self.config = config
        self._assoc = int(config.associativity)
        self._num_sets = config.num_sets
        self._num_lines = config.num_lines
        self._offset_bits = config.offset_bits
        self._index_bits = config.index_bits
        self._index_mask = self._num_sets - 1
        self._offset_mask = config.block_size_bytes - 1
        self._addr_mask = (1 << config.address_bits) - 1
        self._policy = config.replacement_policy
        self._rng = random.Random(config.random_seed)
        self.reset()

    def reset(self) -> None:
        """Reset cache state, replacement metadata, and counters."""
        self._rng.seed(self.config.random_seed)
        # For LRU/FIFO: list of OrderedDict[tag -> way_slot]
        # For RANDOM: list of dict[tag -> way_slot] plus slot list for O(1) random eviction
        self._sets_ordered: List[OrderedDict[int, int]] = [
            OrderedDict() for _ in range(self._num_sets)
        ]
        self._sets_random_tags: List[List[int]] = [[] for _ in range(self._num_sets)]
        self._sets_random_pos: List[Dict[int, int]] = [{} for _ in range(self._num_sets)]

        self.total_accesses = 0
        self.hits = 0
        self.misses = 0
        self.reads = 0
        self.writes = 0
        self.read_hits = 0
        self.write_hits = 0
        self.read_misses = 0
        self.write_misses = 0
        self.evictions = 0

    def run(
        self,
        accesses: Iterable[Tuple[str, int]],
        compute_3c: bool = True,
        record_events_limit: int = 0,
        timeline_points: int = 60,
        spatial_bucket_count: int = 48,
        total_accesses: Optional[int] = None,
    ) -> SimulationResult:
        """
        Simulate a sequence or streaming iterable of (op, byte_address) memory accesses
        without materializing the entire trace in RAM.

        Parameters
        ----------
        accesses:
            Iterable of (op, address) tuples where op is 'R' or 'W' and address
            is a byte address integer.
        compute_3c:
            If True, also tracks Compulsory, Capacity, and Conflict misses using
            Hill & Smith's 3C model (infinite cache + fully-associative LRU shadow).
        record_events_limit:
            Record up to this many step-by-step AccessEvent snapshots for the UI.
        timeline_points:
            Number of evenly spaced rolling-window samples for the hit-rate chart.
        spatial_bucket_count:
            Number of buckets for the spatial address-access heatmap (requires a
            sized Sequence; skipped automatically for streaming iterators).
        total_accesses:
            Optional known total access count for streaming iterators so timeline
            progress percentages remain accurate without buffering the trace.
        """
        self.reset()
        is_sequence = isinstance(accesses, Sequence)
        known_total = len(accesses) if is_sequence else total_accesses
        if is_sequence and known_total == 0:
            return SimulationResult(
                config=self.config.to_dict(),
                total_accesses=0,
                hits=0,
                misses=0,
                hit_rate=0.0,
                miss_rate=0.0,
                reads=0,
                writes=0,
                read_hits=0,
                write_hits=0,
                read_misses=0,
                write_misses=0,
                evictions=0,
                compulsory_misses=0,
                capacity_misses=0,
                conflict_misses=0,
                amat_cycles=self.config.hit_latency_cycles,
            )

        offset_bits = self._offset_bits
        index_bits = self._index_bits
        index_mask = self._index_mask
        offset_mask = self._offset_mask
        addr_mask = self._addr_mask
        assoc = self._assoc
        policy = self._policy
        is_direct = assoc == 1
        is_fully = self._num_sets == 1
        use_random = (policy == "RANDOM") and not is_direct
        is_lru = (policy == "LRU") and not is_direct

        # 3C shadow structures (skip redundant FA shadow if already FA+LRU)
        seen_blocks: set[int] = set() if compute_3c else set()
        fa_shadow: OrderedDict[int, None] = OrderedDict()
        track_fa_shadow = compute_3c and not (is_fully and policy == "LRU")
        num_lines = self._num_lines

        compulsory_misses = 0
        capacity_misses = 0
        conflict_misses = 0

        # Timeline sampling (works for both sequences and streams)
        target_points = max(1, timeline_points)
        window_size = max(1, known_total // target_points) if (known_total and known_total > 0) else 4096
        timeline: List[Dict[str, float]] = []
        win_hits = 0
        win_count = 0

        # Step events for interactive UI visualizer
        events: List[Dict[str, object]] = []
        record_events = record_events_limit > 0

        # Spatial heatmap bounds (only pre-sampled when accesses is a Sequence)
        use_spatial = spatial_bucket_count > 0 and is_sequence and bool(known_total)
        min_addr = addr_mask
        max_addr = 0
        if use_spatial:
            assert isinstance(accesses, Sequence)
            assert known_total is not None
            stride_sample = max(1, known_total // 20000)
            for idx in range(0, known_total, stride_sample):
                a = accesses[idx][1] & addr_mask
                if a < min_addr:
                    min_addr = a
                if a > max_addr:
                    max_addr = a
            if max_addr <= min_addr:
                max_addr = min_addr + self.config.block_size_bytes
        addr_span = max(1, max_addr - min_addr + 1)
        bucket_hits = [0] * spatial_bucket_count if use_spatial else []
        bucket_misses = [0] * spatial_bucket_count if use_spatial else []

        sets_ordered = self._sets_ordered
        sets_rand_tags = self._sets_random_tags
        sets_rand_pos = self._sets_random_pos
        rng = self._rng

        # Track per-set insertion counter for FIFO/LRU UI display when recording events
        if record_events:
            tag_hex_width = max(1, (self.config.tag_bits + 3) // 4)
            addr_hex_width = max(1, (self.config.address_bits + 3) // 4)

        hits = 0
        misses = 0
        reads = 0
        writes = 0
        read_hits = 0
        write_hits = 0
        read_misses = 0
        write_misses = 0
        evictions = 0

        n = 0
        for step, (op, raw_addr) in enumerate(accesses):
            n = step + 1
            addr = raw_addr & addr_mask
            block_addr = addr >> offset_bits
            if index_bits > 0:
                set_idx = block_addr & index_mask
                tag = block_addr >> index_bits
            else:
                set_idx = 0
                tag = block_addr

            is_read = (op == "R" or op == "r")
            if is_read:
                reads += 1
            else:
                writes += 1

            evicted_tag: Optional[int] = None
            way_idx = 0

            # Lookup and update main cache
            if use_random:
                pos_map = sets_rand_pos[set_idx]
                tag_list = sets_rand_tags[set_idx]
                found_pos = pos_map.get(tag)
                if found_pos is not None:
                    hit = True
                    way_idx = found_pos
                else:
                    hit = False
                    if len(tag_list) < assoc:
                        way_idx = len(tag_list)
                        tag_list.append(tag)
                        pos_map[tag] = way_idx
                    else:
                        evictions += 1
                        victim_slot = rng.randrange(assoc)
                        evicted_tag = tag_list[victim_slot]
                        del pos_map[evicted_tag]
                        tag_list[victim_slot] = tag
                        pos_map[tag] = victim_slot
                        way_idx = victim_slot
            else:
                cache_set = sets_ordered[set_idx]
                if tag in cache_set:
                    hit = True
                    way_idx = cache_set[tag]
                    if is_lru:
                        cache_set.move_to_end(tag)
                else:
                    hit = False
                    if len(cache_set) < assoc:
                        # Assign first free physical way slot
                        used_ways = set(cache_set.values())
                        way_idx = 0
                        while way_idx in used_ways:
                            way_idx += 1
                        cache_set[tag] = way_idx
                    else:
                        evictions += 1
                        evicted_tag, way_idx = cache_set.popitem(last=False)
                        cache_set[tag] = way_idx

            # 3C miss classification
            miss_type: Optional[str] = None
            if compute_3c:
                if hit:
                    if track_fa_shadow:
                        if block_addr in fa_shadow:
                            fa_shadow.move_to_end(block_addr)
                        else:
                            if len(fa_shadow) >= num_lines:
                                fa_shadow.popitem(last=False)
                            fa_shadow[block_addr] = None
                else:
                    if block_addr not in seen_blocks:
                        seen_blocks.add(block_addr)
                        compulsory_misses += 1
                        miss_type = "compulsory"
                        if track_fa_shadow:
                            if len(fa_shadow) >= num_lines:
                                fa_shadow.popitem(last=False)
                            fa_shadow[block_addr] = None
                    elif not track_fa_shadow:
                        # Already FA + LRU: every non-compulsory miss is a capacity miss
                        capacity_misses += 1
                        miss_type = "capacity"
                    else:
                        if block_addr in fa_shadow:
                            # Would have hit in a fully-associative LRU cache of same size -> conflict
                            conflict_misses += 1
                            miss_type = "conflict"
                            fa_shadow.move_to_end(block_addr)
                        else:
                            capacity_misses += 1
                            miss_type = "capacity"
                            if len(fa_shadow) >= num_lines:
                                fa_shadow.popitem(last=False)
                            fa_shadow[block_addr] = None

            if hit:
                hits += 1
                win_hits += 1
                if is_read:
                    read_hits += 1
                else:
                    write_hits += 1
            else:
                misses += 1
                if is_read:
                    read_misses += 1
                else:
                    write_misses += 1

            # Spatial heatmap update
            if use_spatial:
                if addr <= min_addr:
                    b = 0
                elif addr >= max_addr:
                    b = spatial_bucket_count - 1
                else:
                    b = ((addr - min_addr) * spatial_bucket_count) // addr_span
                if hit:
                    bucket_hits[b] += 1
                else:
                    bucket_misses[b] += 1

            # Rolling timeline sample
            win_count += 1
            if win_count == window_size or (known_total is not None and step == known_total - 1):
                progress = round((step + 1) * 100.0 / known_total, 2) if (known_total and known_total > 0) else 0.0
                timeline.append({
                    "access": step + 1,
                    "progress_pct": progress,
                    "window_hit_rate": round(win_hits / win_count, 5),
                    "cumulative_hit_rate": round(hits / (step + 1), 5),
                    "cumulative_miss_rate": round(misses / (step + 1), 5),
                })
                win_hits = 0
                win_count = 0
                if known_total is None and len(timeline) >= target_points * 2:
                    timeline = timeline[::2]
                    window_size *= 2

            # Step-by-step visualization snapshot
            if record_events and step < record_events_limit:
                if use_random:
                    set_state = [
                        {
                            "way": idx,
                            "valid": True,
                            "tag": t,
                            "tag_hex": f"0x{t:0{tag_hex_width}X}",
                            "order": idx,
                            "is_active": t == tag,
                        }
                        for idx, t in enumerate(sets_rand_tags[set_idx])
                    ]
                else:
                    ordered_items = list(sets_ordered[set_idx].items())
                    set_state = [
                        {
                            "way": w,
                            "valid": True,
                            "tag": t,
                            "tag_hex": f"0x{t:0{tag_hex_width}X}",
                            "order": pos,  # 0 = eviction candidate (LRU/oldest FIFO)
                            "is_active": t == tag,
                        }
                        for pos, (t, w) in enumerate(ordered_items)
                    ]
                events.append({
                    "step": step + 1,
                    "op": "R" if is_read else "W",
                    "address": addr,
                    "address_hex": f"0x{addr:0{addr_hex_width}X}",
                    "block_address": block_addr,
                    "tag": tag,
                    "tag_hex": f"0x{tag:0{tag_hex_width}X}",
                    "set_index": set_idx,
                    "offset": addr & offset_mask,
                    "hit": hit,
                    "miss_type": miss_type,
                    "evicted_tag": evicted_tag,
                    "evicted_tag_hex": (
                        f"0x{evicted_tag:0{tag_hex_width}X}" if evicted_tag is not None else None
                    ),
                    "way_index": way_idx,
                    "set_state": set_state,
                })

        if n == 0:
            return SimulationResult(
                config=self.config.to_dict(),
                total_accesses=0,
                hits=0,
                misses=0,
                hit_rate=0.0,
                miss_rate=0.0,
                reads=0,
                writes=0,
                read_hits=0,
                write_hits=0,
                read_misses=0,
                write_misses=0,
                evictions=0,
                compulsory_misses=0,
                capacity_misses=0,
                conflict_misses=0,
                amat_cycles=self.config.hit_latency_cycles,
            )

        # Ensure final timeline point is always present and progress_pct is accurate for streams
        if win_count > 0:
            timeline.append({
                "access": n,
                "progress_pct": 100.0,
                "window_hit_rate": round(win_hits / win_count, 5),
                "cumulative_hit_rate": round(hits / n, 5),
                "cumulative_miss_rate": round(misses / n, 5),
            })
        if timeline and known_total is None:
            for pt in timeline:
                pt["progress_pct"] = round(pt["access"] * 100.0 / n, 2)

        self.total_accesses = n
        self.hits = hits
        self.misses = misses
        self.reads = reads
        self.writes = writes
        self.read_hits = read_hits
        self.write_hits = write_hits
        self.read_misses = read_misses
        self.write_misses = write_misses
        self.evictions = evictions

        hit_rate = hits / n
        miss_rate = misses / n
        amat = self.config.hit_latency_cycles + miss_rate * self.config.miss_penalty_cycles

        spatial_buckets: List[Dict[str, object]] = []
        if use_spatial:
            step_span = addr_span / spatial_bucket_count
            for b in range(spatial_bucket_count):
                bh = bucket_hits[b]
                bm = bucket_misses[b]
                tot = bh + bm
                spatial_buckets.append({
                    "bucket": b,
                    "start_hex": f"0x{int(min_addr + b * step_span):08X}",
                    "hits": bh,
                    "misses": bm,
                    "total": tot,
                    "hit_rate": round(bh / tot, 4) if tot > 0 else 0.0,
                })

        return SimulationResult(
            config=self.config.to_dict(),
            total_accesses=n,
            hits=hits,
            misses=misses,
            hit_rate=hit_rate,
            miss_rate=miss_rate,
            reads=reads,
            writes=writes,
            read_hits=read_hits,
            write_hits=write_hits,
            read_misses=read_misses,
            write_misses=write_misses,
            evictions=evictions,
            compulsory_misses=compulsory_misses,
            capacity_misses=capacity_misses,
            conflict_misses=conflict_misses,
            amat_cycles=amat,
            timeline=timeline,
            events=events,
            spatial_buckets=spatial_buckets,
        )
