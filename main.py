"""
CLI Entry Point for the Configurable Cache Simulator.

Examples:
  python main.py --workload matrix_mult --variant ijk --size small --capacity 4096 --block-size 64 --assoc 4 --policy LRU
  python main.py --trace traces/matrix_mult_ijk_small.trace --capacity 16384 --block-size 64 --assoc fully --policy FIFO
  python main.py --generate-traces
  python main.py --run-experiments
  python main.py --serve
"""

from __future__ import annotations

import argparse
import json
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from simulator.cache import CacheConfig, CacheSimulator
from simulator.tracer import load_trace
from workloads.registry import WORKLOAD_CATALOG, generate_workload_trace


def _print_result(title: str, result) -> None:
    cfg = result.config
    print("\n" + "=" * 64)
    print(f"  {title}")
    print("=" * 64)
    print(f"  Organization       : {cfg['organization']}")
    print(f"  Capacity / Block   : {cfg['capacity_bytes']} B / {cfg['block_size_bytes']} B ({cfg['num_lines']} lines, {cfg['num_sets']} sets)")
    print(f"  Address Layout     : Tag={cfg['tag_bits']}b | Index={cfg['index_bits']}b | Offset={cfg['offset_bits']}b ({cfg['address_bits']}-bit)")
    print(f"  Replacement Policy : {cfg['effective_policy']} (seed={cfg['random_seed']})")
    print("-" * 64)
    print(f"  Total Accesses     : {result.total_accesses:,}  (R: {result.reads:,}, W: {result.writes:,})")
    print(f"  Cache Hits         : {result.hits:,}")
    print(f"  Cache Misses       : {result.misses:,}  (Evictions: {result.evictions:,})")
    print(f"  Hit Rate           : {result.hit_rate * 100:.4f}%  ({result.hit_rate:.6f})")
    print(f"  Miss Rate          : {result.miss_rate * 100:.4f}%  ({result.miss_rate:.6f})")
    print(f"  3C Miss Breakdown  : Compulsory={result.compulsory_misses:,} | Capacity={result.capacity_misses:,} | Conflict={result.conflict_misses:,}")
    print(f"  Estimated AMAT     : {result.amat_cycles:.2f} cycles (hit=1, miss_penalty=50)")
    print("=" * 64 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Configurable Cache Simulator CLI")
    parser.add_argument("--serve", action="store_true", help="Launch the CacheLab Studio Web UI")
    parser.add_argument("--generate-traces", action="store_true", help="Generate representative traces for all workloads")
    parser.add_argument("--run-experiments", action="store_true", help="Run all sweeps, CSVs, graphs, and regenerate report")
    parser.add_argument("--list-workloads", action="store_true", help="List available workloads and variants")

    parser.add_argument("--workload", default="matrix_mult", choices=list(WORKLOAD_CATALOG.keys()))
    parser.add_argument("--variant", default=None, help="Workload variant ID (e.g., ijk, ikj, merge_sort, array)")
    parser.add_argument("--size", default="small", choices=["small", "large"], help="Workload input size preset")
    parser.add_argument("--custom-size", type=int, default=None, help="Custom workload input size N (overrides --size)")
    parser.add_argument("--trace", default=None, help="Path to an external trace file to simulate instead of a built-in workload")

    parser.add_argument("--capacity", type=int, default=4096, help="Total cache capacity in bytes (power of 2)")
    parser.add_argument("--block-size", type=int, default=64, help="Block size in bytes (power of 2)")
    parser.add_argument("--assoc", default="4", help="Associativity: 1, 2, 4, 8, ... or 'fully'")
    parser.add_argument("--policy", default="LRU", choices=["LRU", "FIFO", "RANDOM", "lru", "fifo", "random"])
    parser.add_argument("--seed", type=int, default=42, help="PRNG seed for RANDOM replacement")
    parser.add_argument("--json", action="store_true", help="Output simulation results as JSON")

    args = parser.parse_args()

    if args.serve:
        from app import main as serve_main
        serve_main()
        return

    if args.generate_traces:
        from experiments.run_experiments import generate_all_traces
        traces = generate_all_traces()
        print(f"Generated {len(traces)} trace files under ./traces/")
        return

    if args.run_experiments:
        from experiments.run_experiments import run_all
        from experiments.generate_report import generate_docs
        run_all()
        generate_docs()
        return

    if args.list_workloads:
        for wid, spec in WORKLOAD_CATALOG.items():
            print(f"- {wid} ({spec['category_label']}): {spec['name']}")
            for v in spec["variants"]:
                print(f"    variant={v['id']} -> {v['name']}")
            print(f"    sizes: {', '.join(s['id'] + ' (' + s['label'] + ')' for s in spec['sizes'])}")
        return

    cfg = CacheConfig(
        capacity_bytes=args.capacity,
        block_size_bytes=args.block_size,
        associativity=args.assoc,
        replacement_policy=args.policy.upper(),
        random_seed=args.seed,
    )

    if args.trace:
        accesses = load_trace(args.trace)
        title = f"Trace Simulation: {args.trace}"
    else:
        spec = WORKLOAD_CATALOG[args.workload]
        variant = args.variant or spec["variants"][0]["id"]
        accesses, meta, _ = generate_workload_trace(args.workload, variant, args.size, custom_size=args.custom_size)
        title = f"{meta.workload_name} — {meta.variant_name} ({meta.size_label})"

    res = CacheSimulator(cfg).run(accesses, compute_3c=True)
    if args.json:
        print(json.dumps(res.to_dict(include_events=False), indent=2))
    else:
        _print_result(title, res)


if __name__ == "__main__":
    main()
