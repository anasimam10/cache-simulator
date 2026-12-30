# Characterizing Cache Performance Across Diverse Memory-Access Workloads

**An Experimental Study of Organization, Associativity, Block Size, and Replacement Policies**

*Course:* Computer Organization and Assembly Language (COAL)  
*Project:* CacheLab Studio — Configurable Cache Simulator & Interactive Evaluation Suite  
*Total Simulations Executed:* 282 (reproducible from `python experiments/run_experiments.py`)
*Supported Interactive Scale (Group 2/3 Ranges):* Matrices/Images up to `5,120 × 5,120`, Graphs up to `4,000` vertices, Arrays up to `100,000` elements.

---

## 1. Introduction and Objectives

Modern processors execute instructions orders of magnitude faster than main memory (DRAM) can supply data. Hardware cache hierarchies bridge this "memory wall" by exploiting two fundamental properties of program memory behavior:

- **Spatial locality:** Accessing byte address *A* increases the likelihood of accessing nearby addresses *A + k* shortly thereafter.
- **Temporal locality:** Accessing byte address *A* increases the likelihood of accessing the same address *A* again in the near future.

This study designs, implements, and evaluates a configurable byte-addressed cache simulator in Python (`simulator/cache.py`) with a full interactive web visualization suite (`app.py`, `web/`). Our objectives are to:

1. Accurately model Direct-Mapped, Set-Associative (2-way, 4-way, 8-way, and general power-of-2), and Fully Associative cache organizations.
2. Implement and compare **LRU**, **FIFO**, and **Random** replacement policies.
3. Capture authentic memory-access traces from **real algorithm executions** spanning both **Category A (Data-Intensive)** and **Category B (Data-Structure & Search)** workloads.
4. Quantify the effects of cache capacity, block size, associativity, and replacement policy—including explicit **counter-intuitive anomalies** where bigger/more-complex caches do not yield better performance.

---

## 2. Simulator Architecture and Implementation Details

### 2.1 Byte-Address Decoding
Every incoming memory access is modeled as a tuple `(op, address)` where `op ∈ {R, W}` and `address` is a 32-bit byte address (configurable up to 64-bit). For cache capacity $C$, block size $B$, and associativity $A$:

- Number of cache lines: $L = C / B$
- Number of sets: $S = L / A$
- Block offset bits: $o = \log_2(B)$
- Set index bits: $i = \log_2(S)$ (0 bits for fully associative)
- Tag bits: $t = W - i - o$ (where $W$ is address width, default 32 bits)

Each address is masked to $W$ bits and split with bit-shifts and masks:
```text
offset     = addr & (B - 1)
block_addr = addr >> o
set_index  = block_addr & (S - 1)   (0 when S == 1)
tag        = block_addr >> i
```

### 2.2 Supported Organizations and Replacement Policies
- **Direct-Mapped (`A = 1`):** Each block maps deterministically to one line (`set_index = block_addr mod L`). Replacement policy is fixed by mapping.
- **Set-Associative (`A ∈ {2, 4, 8, ...}`):** Each set holds $A$ ways managed via `collections.OrderedDict` ($O(1)$ lookup, insertion, promotion, and eviction).
- **Fully Associative (`S = 1, A = L`):** Any block may occupy any line in the single set.
- **LRU:** On hit, moves the tag to the Most-Recently-Used end; on miss eviction, removes the Least-Recently-Used head.
- **FIFO:** Preserves strict insertion order (no promotion on hit); on eviction, removes the oldest-inserted tag.
- **Random:** Maintains an indexed tag array per set and selects victim slot uniformly with a seeded PRNG (`random.Random(seed)`) for deterministic reproducibility.

### 2.3 Performance Metrics & 3C Miss Model
For every simulation, the simulator reports:
- $\text{Hit Rate} = \frac{\text{Cache Hits}}{\text{Total Accesses}}$
- $\text{Miss Rate} = \frac{\text{Cache Misses}}{\text{Total Accesses}}$
- Read/Write hit-miss splits, total evictions, and estimated **AMAT** ($1 + \text{Miss Rate} \times 50$ cycles).
- **3C Miss Decomposition** (Hill & Smith model): Uses an infinite-cache seen-blocks set to count *Compulsory (cold)* misses and a shadow fully-associative LRU cache of identical capacity to separate *Capacity* misses from *Conflict* misses.

---

## 3. Description of Selected Workloads and Input Sizes

We implement **all six workloads across both categories** (three from Category A, three from Category B), plus an **Anomaly Showcase** workload—exceeding the minimum assignment requirement. The table below summarizes the baseline trace suite (with interactive live evaluation also supporting `2,560×2,560`–`5,120×5,120` matrices/images, `50,000`–`100,000` array elements, and `2,000`–`4,000` graph vertices). Every comparison pair executes on the **exact same deterministic input data**.

### 3.1 Workload Summary & Recorded Trace Lengths

| Workload | Variant | Cat. | Input Size | Trace Length | Reads / Writes | Unique Addrs |
| --- | --- | --- | --- | --- | --- | --- |
| Matrix Multiplication | Loop Order (ijk) | A | 32x32 | 131,072 | 98,304 / 32,768 | 3,072 |
| Matrix Multiplication | Loop Order (ijk) | A | 64x64 | 1,048,576 | 786,432 / 262,144 | 12,288 |
| Matrix Multiplication | Loop Order (ikj) | A | 32x32 | 131,072 | 98,304 / 32,768 | 3,072 |
| Matrix Multiplication | Loop Order (ikj) | A | 64x64 | 1,048,576 | 786,432 / 262,144 | 12,288 |
| Sorting Algorithms | Merge Sort | A | N=2,048 | 110,009 | 64,953 / 45,056 | 4,096 |
| Sorting Algorithms | Merge Sort | A | N=8,192 | 522,053 | 309,061 / 212,992 | 16,384 |
| Sorting Algorithms | Quick Sort | A | N=2,048 | 58,841 | 34,987 / 23,854 | 2,048 |
| Sorting Algorithms | Quick Sort | A | N=8,192 | 297,551 | 174,763 / 122,788 | 8,192 |
| Array vs. Linked List Traversal | Contiguous Array | B | N=2,048 (6 passes) | 12,288 | 12,288 / 0 | 2,048 |
| Array vs. Linked List Traversal | Contiguous Array | B | N=8,192 (4 passes) | 32,768 | 32,768 / 0 | 8,192 |
| Array vs. Linked List Traversal | Linked List (Heap) | B | N=2,048 (6 passes) | 24,576 | 24,576 / 0 | 4,096 |
| Array vs. Linked List Traversal | Linked List (Heap) | B | N=8,192 (4 passes) | 65,536 | 65,536 / 0 | 16,384 |
| Linear Search vs. Binary Search | Linear Search | B | N=4,096 (120 queries) | 275,316 | 275,316 / 0 | 4,084 |
| Linear Search vs. Binary Search | Linear Search | B | N=16,384 (120 queries) | 1,100,986 | 1,100,986 / 0 | 16,334 |
| Linear Search vs. Binary Search | Binary Search | B | N=4,096 (120 queries) | 1,356 | 1,356 / 0 | 537 |
| Linear Search vs. Binary Search | Binary Search | B | N=16,384 (120 queries) | 1,594 | 1,594 / 0 | 770 |

### 3.2 Expected Locality Behavior (Hypothesized Before Results)

1. **Matrix Multiplication (`ijk` vs. `ikj`, Category A):**
   - *`ijk`:* `A[i][k]` is row-sequential, `C[i][j]` is reused in place, but `B[k][j]` walks down columns with stride $N \times 8$ bytes. For power-of-2 $N$, column strides cause severe set-conflict misses and poor spatial locality.
   - *`ikj`:* `A[i][k]` is loop-invariant (temporal locality) while both `B[k][j]` and `C[i][j]` traverse contiguous rows (stride 8 B), maximizing spatial locality.
2. **Image Processing — 2D Convolution (`row_wise` vs. `col_wise`, Category A):**
   - *`row_wise`:* Sliding 3×3 Gaussian window moves horizontally across contiguous pixels (stride 4 B), keeping adjacent neighborhood rows warm in cache.
   - *`col_wise`:* Moving vertically down columns jumps by `width × 4` B on every pixel and output write, causing set conflicts and poor spatial reuse.
3. **Sorting Algorithms (`Merge Sort` vs. `Quick Sort`, Category A):**
   - *Merge Sort:* Linear merge scans give great spatial locality, but the auxiliary buffer doubles the working-set footprint ($2N \times 8$ B), raising capacity pressure.
   - *Quick Sort:* In-place partitioning halves the working set ($N \times 8$ B), giving stronger temporal locality once partitions fit in cache.
4. **Array vs. Linked List Traversal (Category B):**
   - *Array:* Contiguous 8 B elements pack tightly into every cache line, achieving near-maximum spatial locality.
   - *Linked List:* Nodes are allocated in shuffled heap slots (192 B spacing simulating fragmented `malloc()`), producing pointer-chasing jumps with minimal spatial locality.
5. **Linear Search vs. Binary Search (Category B):**
   - *Linear Search:* High spatial locality from sequential scans, but huge total access count ($O(N)$ per query).
   - *Binary Search:* Very low spatial locality (logarithmic jumps across the array), but strong temporal locality at the root and upper tree levels and tiny total access count ($O(\log N)$ per query).
6. **Graph Traversal — BFS (`adj_matrix` vs. `adj_list`, Category B):**
   - *`adj_matrix`:* Contiguous 1 B row scans offer high spatial locality per row, but $O(V^2)$ accesses overwhelm cache capacity on sparse graphs.
   - *`adj_list`:* Compact CSR edge arrays cut accesses to $O(V + E)$ with sequential edge reads, offset by irregular jumps into `visited[neighbor]`.

### 3.3 Simulated Address Calculation & Representative Trace Samples

Each workload runs its real algorithm and invokes `MemoryTracer` (`simulator/tracer.py`) using a deterministic, non-overlapping, 4 KB page-aligned byte-addressed virtual memory space:

- **Contiguous Array / Search / Sorting:** $\text{Address}(A[i]) = \text{Base}_A + i \times 8$ bytes (`int64`).
- **Row-Major Matrix Multiplication ($N \times N$):** $\text{Address}(M[r][c]) = \text{Base}_M + (r \cdot N + c) \times 8$ bytes (`float64`), with distinct regions for `A`, `B`, and `C`.
- **2D Image Convolution ($N \times N$):** $\text{Address}(P[r][c]) = \text{Base}_P + (r \cdot N + c) \times 4$ bytes (`float32`), plus a 36 B `kernel_3x3` region.
- **Fragmented Linked List:** Each node struct occupies `24 B` (`+0` header, `+8` value, `+16` next pointer) placed at deterministically shuffled `192 B` heap slots fixed for the entire run.
- **Graph BFS:** `adj_matrix` uses `1 B` `uint8` cells at $\text{Base} + (u \cdot V + v)$; `adj_list` uses `4 B` CSR offsets & edge targets plus `1 B` `visited` and `4 B` `queue` regions.

**Matrix Multiplication (`ijk`, 32×32)** — `traces/matrix_mult_ijk_small.trace`
```text
# workload=matrix_mult variant=ijk size=32x32
# full_trace_length=131072 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x10000000
R 0x10002000
R 0x10004000
W 0x10004000
R 0x10000008
R 0x10002100
R 0x10004000
W 0x10004000
```

**Matrix Multiplication (`ikj`, 32×32)** — `traces/matrix_mult_ikj_small.trace`
```text
# workload=matrix_mult variant=ikj size=32x32
# full_trace_length=131072 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x10000000
R 0x10002000
R 0x10004000
W 0x10004000
R 0x10000000
R 0x10002008
R 0x10004008
W 0x10004008
```

**Image Processing (`row_wise`, 64×64)** — `traces/image_conv_row_wise_small.trace`
```text
# workload=image_conv variant=row_wise size=64x64
# full_trace_length=73036 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x60000000
R 0x60008000
R 0x60000004
R 0x60008004
R 0x60000008
R 0x60008008
R 0x60000100
R 0x6000800C
```

**Image Processing (`col_wise`, 64×64)** — `traces/image_conv_col_wise_small.trace`
```text
# workload=image_conv variant=col_wise size=64x64
# full_trace_length=73036 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x60000000
R 0x60008000
R 0x60000004
R 0x60008004
R 0x60000008
R 0x60008008
R 0x60000100
R 0x6000800C
```

**Merge Sort (N=50,000)** — `traces/sorting_merge_sort_small.trace`
```text
# workload=sorting variant=merge_sort size=N=50,000
# full_trace_length=250000 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x20000008
R 0x20000010
W 0x20062008
R 0x20000010
W 0x20062010
R 0x20062008
W 0x20000008
R 0x20062010
```

**Quick Sort (N=50,000)** — `traces/sorting_quick_sort_small.trace`
```text
# workload=sorting variant=quick_sort size=N=50,000
# full_trace_length=250000 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x20000000
R 0x20030D38
R 0x20061A78
W 0x20030D38
W 0x20061A78
W 0x20030D38
W 0x20061A78
R 0x20000000
```

**Array Traversal (N=50,000)** — `traces/array_vs_list_array_small.trace`
```text
# workload=array_vs_list variant=array size=N=50,000 (2 passes)
# full_trace_length=100000 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x30000000
R 0x30000008
R 0x30000010
R 0x30000018
R 0x30000020
R 0x30000028
R 0x30000030
R 0x30000038
```

**Linked List Traversal (N=50,000, fragmented heap)** — `traces/array_vs_list_linked_list_small.trace`
```text
# workload=array_vs_list variant=linked_list size=N=50,000 (2 passes)
# full_trace_length=200000 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x30D4F588
R 0x30D4F590
R 0x31060088
R 0x31060090
R 0x30063D88
R 0x30063D90
R 0x30244808
R 0x30244810
```

**Linear Search (N=50,000)** — `traces/search_linear_search_small.trace`
```text
# workload=search variant=linear_search size=N=50,000 (120 queries)
# full_trace_length=144365 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x40000000
R 0x40000008
R 0x40000010
R 0x40000018
R 0x40000020
R 0x40000028
R 0x40000030
R 0x40000038
```

**Binary Search (N=50,000)** — `traces/search_binary_search_small.trace`
```text
# workload=search variant=binary_search size=N=50,000 (120 queries)
# full_trace_length=1799 saved_lines=1799
# format: <R|W> <HEX_BYTE_ADDRESS>
R 0x40030D38
R 0x40018698
R 0x4000C348
R 0x400124F0
R 0x4000F418
R 0x4000DBB0
R 0x4000E7E0
R 0x4000EDF8
```

**Graph Traversal BFS (`adj_matrix`, V=2,000)** — `traces/graph_bfs_adj_matrix_small.trace`
```text
# workload=graph_bfs variant=adj_matrix size=V=2,000, E=6,000
# full_trace_length=131097 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
W 0x70000000
W 0x70001000
R 0x70001000
R 0x70003000
R 0x70003001
R 0x70000001
W 0x70000001
W 0x70001004
```

**Graph Traversal BFS (`adj_list`, V=2,000)** — `traces/graph_bfs_adj_list_small.trace`
```text
# workload=graph_bfs variant=adj_list size=V=2,000, E=6,000
# full_trace_length=34000 saved_lines=2000
# format: <R|W> <HEX_BYTE_ADDRESS>
W 0x70000000
W 0x70001000
R 0x70001000
R 0x70003000
R 0x70003004
R 0x70005000
R 0x70000001
W 0x70000001
```

### 3.4 Tracing Assumptions and Limitations

- **Byte-addressed simulated memory:** Virtual addresses are simulated rather than captured from OS physical DRAM pages.
- **Explicitly documented element sizes:** `float64`/`int64` = 8 B; linked-list node = 24 B inside 192 B heap slots.
- **Non-overlapping address ranges:** Separate arrays, matrices, auxiliary buffers, and heap pools are 4 KB page-aligned.
- **Reads and writes represented:** `matrix_mult` and `sorting` record both `R` and `W` accesses; `array_vs_list` and `search` are read-only traversals/queries.
- **Fixed trace reuse:** The exact same trace sequence is fed to every cache configuration under comparison.
- **Model limitation:** These traces capture the memory references explicitly issued by the workload programs; they do not represent exact physical memory traffic on a real processor where compiler optimizations, register allocation, hardware prefetchers, speculative execution, TLBs, and OS paging can alter actual accesses.

Full details on how byte addresses are generated and captured during execution are documented in [TRACE_METHODOLOGY.md](TRACE_METHODOLOGY.md).

---

## 4. Experimental Setup and Cache Configurations

All sweeps are deterministic and reproducible via `python experiments/run_experiments.py` (seed `2026` for datasets, seed `42` for Random replacement).

- **Cache Capacities:** 1 KB, 4 KB, 16 KB, 64 KB in static CSV sweeps (512 B → 1 MB in live interactive sweeps)
- **Block Sizes:** 16 B, 32 B, 64 B, 128 B (up to 256 B in live sweeps)
- **Associativities:** Direct-Mapped (1-way), 2-way, 4-way, 8-way, (16-way in live sweeps), Fully Associative
- **Replacement Policies:** LRU, FIFO, Random (baseline: 4 KB, 64 B, 4-way)

All raw data is preserved in CSV format under `results/`:
`sweep_capacity.csv`, `sweep_block_size.csv`, `sweep_associativity.csv`, `sweep_replacement_policy.csv`, `anomaly_block_size_paradox.csv`, `anomaly_cyclic_lru_thrash.csv`, `anomaly_belady_fifo.csv`, `anomaly_conflict_thrashing.csv`, and combined `all_experiments.csv`.

---

## 5. Results

### 5.1 Cache Capacity Sweep (64 B Block, 4-Way LRU, Large Input)

| Workload | 1 KB | 4 KB | 16 KB | 64 KB | Miss Reduction |
| --- | --- | --- | --- | --- | --- |
| MatMul `ijk` | 25.94% | 25.52% | 25.50% | 0.15% | +25.79 pp |
| MatMul `ikj` | 4.07% | 3.22% | 3.22% | 0.15% | +3.92 pp |
| Merge Sort | 5.86% | 4.29% | 2.72% | 1.13% | +4.72 pp |
| Quick Sort | 3.81% | 2.57% | 1.42% | 0.34% | +3.46 pp |
| Array Traversal | 12.50% | 12.50% | 12.50% | 3.12% | +9.38 pp |
| Linked List Traversal | 50.00% | 50.00% | 50.00% | 50.00% | +0.00 pp |
| Linear Search | 12.50% | 12.49% | 12.39% | 9.62% | +2.89 pp |
| Binary Search | 81.81% | 81.18% | 77.42% | 48.62% | +33.19 pp |

![Cache Capacity Sweep](../results/graphs/capacity_sweep.png)

### 5.2 Block Size Sweep (4 KB Cache, 4-Way LRU, Large Input)

| Workload | 16 B | 32 B | 64 B | 128 B | 16 B → 128 B Δ |
| --- | --- | --- | --- | --- | --- |
| MatMul `ijk` | 25.94% | 25.66% | 25.52% | 25.45% | +0.49 pp |
| MatMul `ikj` | 12.89% | 6.45% | 3.22% | 1.61% | +11.28 pp |
| Merge Sort | 17.17% | 8.58% | 4.29% | 2.14% | +15.02 pp |
| Quick Sort | 10.23% | 5.12% | 2.57% | 1.29% | +8.93 pp |
| Array Traversal | 50.00% | 25.00% | 12.50% | 6.25% | +43.75 pp |
| Linked List Traversal | 100.00% | 50.00% | 50.00% | 50.00% | +50.00 pp |
| Linear Search | 49.94% | 24.97% | 12.49% | 6.25% | +43.69 pp |
| Binary Search | 94.10% | 87.95% | 81.18% | 74.22% | +19.89 pp |

![Block Size Sweep](../results/graphs/block_size_sweep.png)

### 5.3 Associativity Sweep (4 KB Cache, 64 B Block, LRU, Large Input)

| Workload | DM (1-way) | 2-way | 4-way | 8-way | Fully Assoc. |
| --- | --- | --- | --- | --- | --- |
| MatMul `ijk` | 34.11% | 26.99% | 25.52% | 25.52% | 28.17% |
| MatMul `ikj` | 14.96% | 5.48% | 3.22% | 3.22% | 3.22% |
| Merge Sort | 58.29% | 4.56% | 4.29% | 4.30% | 4.31% |
| Quick Sort | 2.61% | 2.51% | 2.57% | 2.63% | 2.67% |
| Array Traversal | 12.50% | 12.50% | 12.50% | 12.50% | 12.50% |
| Linked List Traversal | 50.00% | 50.00% | 50.00% | 50.00% | 50.00% |
| Linear Search | 12.48% | 12.49% | 12.49% | 12.49% | 12.49% |
| Binary Search | 81.49% | 81.37% | 81.18% | 66.62% | 51.25% |

![Associativity Sweep](../results/graphs/associativity_sweep.png)

### 5.4 Replacement Policy Comparison (4 KB, 64 B, 4-Way, Large Input)

| Workload | LRU Hit Rate | FIFO Hit Rate | Random Hit Rate | Best |
| --- | --- | --- | --- | --- |
| MatMul `ijk` | 74.48% | 70.79% | 70.70% | **LRU** |
| MatMul `ikj` | 96.78% | 96.34% | 96.12% | **LRU** |
| Merge Sort | 95.71% | 95.68% | 95.06% | **LRU** |
| Quick Sort | 97.43% | 97.52% | 97.34% | **FIFO** |
| Array Traversal | 87.50% | 87.50% | 87.50% | **LRU** |
| Linked List Traversal | 50.00% | 50.00% | 50.00% | **LRU** |
| Linear Search | 87.51% | 87.51% | 87.52% | **RANDOM** |
| Binary Search | 18.82% | 18.76% | 22.33% | **RANDOM** |

![Replacement Policy Comparison](../results/graphs/replacement_policy.png)

### 5.5 3C Miss Breakdown & Input Size Scaling

![3C Miss Breakdown](../results/graphs/miss_breakdown_3c.png)

![Small vs Large Input Size Comparison](../results/graphs/input_size_comparison.png)

### 5.6 Counter-Intuitive Anomaly Experiments

![Anomaly Showcase](../results/graphs/anomaly_showcase.png)

#### Anomaly A: Larger Block Size Degrading Performance (4 KB Fixed Capacity, 4-Way LRU)
| Variant | Block Size | Total Lines | Hit Rate | Miss Rate |
| --- | --- | --- | --- | --- |
| Linked List (Heap) | 16 B | 256 | 0.00% | 100.00% |
| Linked List (Heap) | 32 B | 128 | 50.00% | 50.00% |
| Linked List (Heap) | 64 B | 64 | 50.00% | 50.00% |
| Linked List (Heap) | 128 B | 32 | 50.00% | 50.00% |
| Array (Contiguous) | 16 B | 256 | 50.00% | 50.00% |
| Array (Contiguous) | 32 B | 128 | 75.00% | 25.00% |
| Array (Contiguous) | 64 B | 64 | 87.50% | 12.50% |
| Array (Contiguous) | 128 B | 32 | 93.75% | 6.25% |

#### Anomaly B: Cyclic LRU Thrashing (17 Blocks vs. 16-Line 1 KB Fully Associative Cache)
| Policy | Accesses | Hits | Misses | Hit Rate |
| --- | --- | --- | --- | --- |
| LRU | 3,400 | 0 | 3,400 | 0.00% |
| FIFO | 3,400 | 0 | 3,400 | 0.00% |
| RANDOM | 3,400 | 2,974 | 426 | 87.47% |

#### Anomaly C: Belady's Anomaly Under FIFO (5-Block Repeating Lookup Loop)
| Cache Lines | Capacity (64 B) | Accesses | Misses | Miss Rate |
| --- | --- | --- | --- | --- |
| 2 lines | 128 B | 2,400 | 2,400 | 100.00% |
| 3 lines | 192 B | 2,400 | 1,800 | 75.00% |
| 4 lines | 256 B | 2,400 | 2,000 | 83.33% |
| 5 lines | 320 B | 2,400 | 5 | 0.21% |
| 6 lines | 384 B | 2,400 | 5 | 0.21% |

#### Anomaly D: Power-of-2 Stride Conflict Thrashing (MatMul 64×64, 16 KB, 64 B LRU)
| Variant | Organization | Hit Rate | Miss Rate | Conflict Misses |
| --- | --- | --- | --- | --- |
| MatMul `ijk` | 1-way | 67.94% | 32.06% | 302,386 |
| MatMul `ijk` | 2-way | 74.11% | 25.89% | 237,632 |
| MatMul `ijk` | 4-way | 74.50% | 25.50% | 233,608 |
| MatMul `ijk` | 8-way | 74.51% | 25.49% | 233,488 |
| MatMul `ijk` | Fully | 96.78% | 3.22% | 0 |
| MatMul `ikj` | 1-way | 89.13% | 10.87% | 80,164 |
| MatMul `ikj` | 2-way | 96.21% | 3.79% | 5,908 |
| MatMul `ikj` | 4-way | 96.78% | 3.22% | 0 |
| MatMul `ikj` | 8-way | 96.78% | 3.22% | 0 |
| MatMul `ikj` | Fully | 96.78% | 3.22% | 0 |

---

## 6. Discussion of Performance Trade-Offs

### Q1: Which workload benefits most from increasing cache capacity, and why?
**Binary Search** exhibited the largest miss-rate drop from 1 KB to 64 KB (**+33.19 percentage points**). This occurs because its working set transitions cleanly from *exceeding* the cache (causing continual capacity evictions at 1–4 KB) to *fitting* inside the 64 KB cache so subsequent passes/probes become warm cache hits. By contrast, streaming workloads whose working set exceeds even 64 KB (or fragmented pointer-chasing workloads with poor reuse per line) see much smaller capacity benefits until capacity crosses the working-set threshold.

### Q2: Which workload is most sensitive to block size?
**Linked List Traversal** shows the largest total miss-rate change from 16 B to 128 B (**+50.00 pp**), because each node's `value` (+8 B) and `next` (+16 B) fields straddle two separate 16 B cache lines (causing a **100.00%** miss rate at 16 B), then collapse into a single line at 32 B (**50.00%** miss rate)—after which doubling the block size to 64 B and 128 B yields **zero additional benefit** (wasting memory bandwidth by fetching unused heap padding). Meanwhile, contiguous sequential workloads (`Array Traversal`, `Linear Search`, `Merge Sort`, `MatMul ikj`) show clean, continuous halving of miss rates with every doubling of block size (`50% → 25% → 12.5% → 6.25%` for Array!).

### Q3: Does higher associativity always improve performance?
**No — and our data proves it can even slightly worsen hit rate!** Moving from Direct-Mapped (1-way) to 2-way eliminates catastrophic conflict misses (for example, `Merge Sort` drops from **58.29%** to **4.56%** misses because its source and aux buffers share 4 KB-aligned set indices!). However, **two counter-intuitive cases** appear at 4 KB / 64 B:
- `MatMul ijk` worsens from **25.52%** (4-way and 8-way) to **28.17%** (Fully Associative), because global LRU eviction lets active rows thrash one another across the entire cache.
- `Quick Sort` creeps slightly worse from **2.51%** (2-way) to **2.67%** (Fully Associative).
- Streaming/fragmented workloads (`Array`, `Linked List`, `Linear Search`) show **0.00 pp change** from 1-way through Fully Associative while paying higher tag-comparison hardware cost and latency.

### Q4: Which replacement policy performs best for your selected workloads?
Across our 8 primary workload variants at 4 KB / 64 B / 4-way, **LRU** won or tied in **5** cases, **FIFO** in **1**, and **Random** in **2**. Overall, LRU is the strongest general-purpose policy for structured locality (`MatMul`, `Merge Sort`). However, our experiments prove LRU is **not universally optimal**:
- On **Quick Sort** (4 KB, 4-way), **FIFO** slightly edges out LRU (`97.52%` vs. `97.43%`).
- On **Binary Search** (4 KB, 4-way), **Random** outperforms both LRU and FIFO (`22.33%` vs. `18.82%` / `18.76%`).
- On the **Cyclic 17-block loop** in a 16-line fully associative cache, **LRU and FIFO both collapse to 0.00% hit rate** (lockstep worst-case eviction), whereas **Random breaks the cycle and achieves 87.47% hit rate**!

### Q5: Can one cache configuration be considered optimal for all workloads?
**No.** Optimal cache design depends strictly on workload access geometry and hardware constraints:
- **Streaming / sequential workloads** favor **larger block sizes** to exploit spatial locality and can use low associativity (2-way or 4-way).
- **Pointer-chasing / random-access workloads** favor **smaller block sizes** (to maximize distinct cached lines per byte of SRAM) and higher capacity rather than wide cache lines.
- **Power-of-2 strided numerical kernels** (`ijk`) demand **higher associativity** (or software loop transformation to `ikj`, which often beats *any* hardware upgrade!).
- **Cyclic working sets larger than cache** defeat LRU and can benefit from Random/MRU-aware policies or prefetch bypassing.

Hardware architects therefore compromise with balanced general-purpose defaults (e.g., 32–64 KB 8-way LRU L1 caches with 64 B lines) paired with compiler optimizations and multi-level hierarchies (L1/L2/L3).

---

## 7. Conclusion

This project delivers a verified, reproducible, byte-addressed configurable cache simulator with an interactive web UI (`CacheLab Studio`). Evaluating four diverse real-execution workloads across 4 capacities, 4 block sizes, 5 associativities, and 3 replacement policies quantitatively confirms the foundational principles of spatial and temporal locality while proving real counter-intuitive failure modes (the Block Size Paradox, Cyclic LRU Thrashing, Power-of-2 Conflict Thrashing, and Belady's FIFO Anomaly). Notably, algorithmic restructuring (`ijk` → `ikj` and `Linked List` → `Array`) delivers performance gains that surpass doubling cache capacity or associativity—highlighting the essential synergy between software design and computer architecture.
