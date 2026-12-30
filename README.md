# CacheLab — Configurable Cache Simulator & Experimental Analysis Suite

A full-fledged **Computer Organization and Assembly Language (COAL)** project featuring a configurable byte-addressed Python cache simulator, real-execution workload trace generators, automated experimental sweeps, CSV datasets, `matplotlib` graphs, a complete technical report, a **FastAPI** backend, and a **Next.js 15** interactive UI.

## Features

- **Configurable Cache Simulator ([simulator/cache.py](simulator/cache.py))**
  - Direct-mapped, Set-associative (`2-way`, `4-way`, `8-way`, or any power-of-2), and Fully associative caches
  - **LRU**, **FIFO**, and **Random** (seeded) replacement policies
  - Exact byte-address decoding: `Tag | Set Index | Block Offset`
  - Reports total accesses, hits, misses, hit rate, miss rate, R/W breakdown, AMAT, evictions, and **3C Miss Classification** (`Compulsory`, `Capacity`, `Conflict`)
- **Real-Execution Workloads ([workloads/](workloads/))**
  - **Category A — Matrix Multiplication:** `ijk` vs. `ikj` (`32×32`, `64×64`, or custom `N`)
  - **Category A — Sorting Algorithms:** `Merge Sort` vs. `Quick Sort` (`N = 2,048`, `8,192`, or custom `N`)
  - **Category B — Array vs. Linked List Traversal:** Contiguous array vs. fragmented heap linked list (`N = 2,048`, `8,192`, or custom `N`)
  - **Category B — Linear Search vs. Binary Search:** Identical sorted datasets & queries (`N = 4,096`, `16,384`, or custom `N`)
  - **Anomaly Showcase:** Cyclic LRU thrashing & Belady's FIFO anomaly loops
- **FastAPI Backend ([app.py](app.py))** + **Swagger Docs (`/docs`)** + CORS enabled
- **Next.js 15 Light-First UI ([frontend/](frontend/))**
  - **Simulator:** Full stats (`Total`, `Hits`, `Misses`, `Hit/Miss Rate`, `AMAT`, `Evictions`, `3C Misses`), byte-address decoder, timeline, **Step-by-Step Visualizer**, **Generate Parameter Graphs** (live auto-updating sweeps), and **Live CSV Export**
  - **Compare:** Side-by-side variant comparison on identical datasets with custom size support
  - **Experiments:** Precomputed sweeps (`Capacity`, `Block Size`, `Associativity`, `Replacement Policy`), unexpected-result chart, raw table & CSV downloads
  - **Traces:** Browse, inspect decoded preview, and download real `.trace` samples (also supports uploading custom `.trace`/`.txt` files in both `0xHEX` and `R/W 0xHEX` formats)

## Quick Start

### 1. Run FastAPI Backend + Next.js UI
```bash
# Terminal 1 — FastAPI backend (:8080, Swagger docs at /docs)
pip install -r requirements.txt
python app.py

# Terminal 2 — Next.js UI (:3000)
cd frontend
npm install
npm run dev
```
Open **[http://localhost:3000](http://localhost:3000)** (API Swagger docs at **[http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs)**).

### 2. Run a Single Simulation via CLI (for Instructor Verification)
```bash
# Built-in workload (preset or custom size)
python main.py --workload matrix_mult --variant ijk --size large --capacity 16384 --block-size 64 --assoc 4 --policy LRU
python main.py --workload matrix_mult --variant ikj --size large --capacity 16384 --block-size 64 --assoc 4 --policy LRU
python main.py --workload sorting --variant quick_sort --custom-size 2000 --capacity 4096 --block-size 64 --assoc 4 --policy LRU

# Simulate an external trace file (supports both `R/W 0xHEX` and bare `0xHEX`)
python main.py --trace traces/array_vs_list_linked_list_small.trace --capacity 4096 --block-size 64 --assoc fully --policy FIFO
```

### 3. Reproduce All Traces, CSVs, Graphs, and Technical Report
```bash
python main.py --run-experiments
```

### 4. Run Automated Unit Tests
```bash
python -m unittest discover -s tests -v
```

## Project Structure

```text
cache-simulator/
├── app.py                   # FastAPI backend server (Swagger at /docs)
├── main.py                  # CLI entry point for reproducible runs
├── frontend/                # Next.js 15 (App Router + TypeScript) UI
├── simulator/               # CacheSimulator core & MemoryTracer
├── workloads/               # Real-execution workloads (Category A & B + Anomaly)
├── experiments/             # Sweep runner, matplotlib graphs, report generator
├── traces/                  # 20 representative trace samples + metadata JSON
├── results/                 # 9 raw CSV experiment files & 7 PNG graphs
├── docs/                    # TECHNICAL_REPORT.md & TRACE_METHODOLOGY.md
├── tests/                   # 7 unit tests verifying correctness
├── Dockerfile / render.yaml / Procfile   # Backend deployment configs
└── DEPLOYMENT.md            # Render/Railway + Vercel deployment guide
```

## Submission Checklist
- [x] Complete simulator source code (`simulator/`, `app.py`, `frontend/`, `main.py`)
- [x] Workload programs & trace-generation scripts (`workloads/`, `simulator/tracer.py`)
- [x] Representative memory-access traces + metadata (`traces/*.trace`, `traces/index.json`)
- [x] Raw experimental results in CSV format (`results/*.csv`)
- [x] Graphs (`results/graphs/*.png`) and technical report (`docs/TECHNICAL_REPORT.md`, `docs/TRACE_METHODOLOGY.md`)
- [x] README with reproducible commands (`README.md`)
- [ ] GitHub repository link (push this folder to your GitHub account)
