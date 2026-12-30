# Memory-Access Trace Generation Methodology

This assignment requires that **all memory-access traces be captured from real program executions**, never manually fabricated address sequences.

## Virtual Address Mapping Model

Each workload uses `simulator/tracer.py`'s `MemoryTracer` class:
1. A deterministic virtual address space begins at a fixed base address (`0x10000000` Matrix Mult, `0x20000000` Sorting, `0x30000000` Array vs. Linked List, `0x40000000` Search, `0x50000000` Cyclic Anomaly, `0x60000000` 2D Image Convolution, `0x70000000` Graph BFS).
2. Each allocated data structure is placed on a **4 KB page boundary** so unrelated arrays/buffers never accidentally overlap in virtual memory.
3. During real execution of the algorithm, every logical element load records `('R', byte_address)` and every store records `('W', byte_address)`.
4. Element sizes match standard hardware types:
   - `float64` / `int64` = **8 bytes** (Matrix Mult, Sorting, Array, Search)
   - `float32` pixel = **4 bytes** (2D Image Convolution)
   - `uint8` adjacency cell = **1 byte**; `int32` CSR offsets/edges/queue = **4 bytes** (Graph BFS)
   - Linked list `Node` struct = **24 bytes** (`8 B` allocator header + `8 B` value + `8 B` `next` pointer), placed inside deterministically shuffled **192-byte** heap slots to reflect real `malloc()` heap fragmentation across pages.

## Reproducing Traces

- Representative trace samples (first 2,000 accesses) and complete `.meta.json` summaries for every workload/variant/size are saved in `traces/`.
- To regenerate all traces, run:
  ```bash
  python main.py --generate-traces
  ```
- Each trace line uses the standard format:
  ```text
  # workload=matrix_mult variant=ijk size=32x32
  # full_trace_length=131072 saved_lines=2000
  # format: <R|W> <HEX_BYTE_ADDRESS>
  R 0x10000000
  R 0x10002000
  R 0x10004000
  W 0x10004000
  ```

## Supported Input Trace Formats

Both `simulator/tracer.py` (`load_trace`) and the CacheLab Studio UI (Custom Trace / Upload `.trace` or `.txt`) support:
- **Operation + Hex address:** `R 0x10000000` / `W 0x10004000`
- **Bare Hex address (per the tracing guide):** `0x1000`, `0x1004`, `0x1008`, `0x2000` (treated as read accesses)
- **Comments:** lines starting with `#` are ignored.

## Assumptions and Limitations

- **Byte-addressed simulated memory:** Virtual addresses are simulated rather than captured from OS physical DRAM.
- **Element sizes documented:** `float64`/`int64` = 8 B; linked-list node = 24 B in shuffled 192 B heap slots.
- **Separate non-overlapping regions:** Every matrix, array, auxiliary buffer, and heap pool starts on a distinct 4 KB page boundary.
- **Reads and writes represented:** `matrix_mult` and `sorting` emit both `R` and `W`; `array_vs_list` and `search` are naturally read-only.
- **Identical trace reuse:** Every cache configuration is evaluated on the exact same trace sequence.
- **Real-hardware caveat:** These traces model explicitly recorded program references only; they do not capture compiler optimizations, register allocation, hardware prefetching, speculative execution, TLBs, or OS paging.

## Guaranteeing Fair Comparisons

Every comparative workload pair uses the **exact same PRNG seed** (`seed = 2026`):
- `matrix_mult` (`ijk` vs. `ikj`): Identical `A` and `B` matrices (verified via output checksum).
- `sorting` (`merge_sort` vs. `quick_sort`): Identical unsorted input arrays (both verified sorted).
- `array_vs_list` (`array` vs. `linked_list`): Identical element values and pass count (verified via sum checksum).
- `search` (`linear_search` vs. `binary_search`): Identical sorted dataset and 120 lookup queries (verified via identical found count).
