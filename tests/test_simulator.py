"""Unit tests verifying CacheSimulator correctness across organizations & policies."""

import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from simulator.cache import CacheConfig, CacheSimulator
from workloads.registry import generate_workload_trace


class TestCacheSimulator(unittest.TestCase):
    def test_address_bit_decoding(self):
        # 16 KB cache, 64 B blocks, 4-way => 256 lines, 64 sets => offset=6, index=6, tag=20
        cfg = CacheConfig(capacity_bytes=16384, block_size_bytes=64, associativity=4, address_bits=32)
        self.assertEqual(cfg.num_lines, 256)
        self.assertEqual(cfg.num_sets, 64)
        self.assertEqual(cfg.offset_bits, 6)
        self.assertEqual(cfg.index_bits, 6)
        self.assertEqual(cfg.tag_bits, 20)

        tag, idx, off, blk = cfg.decode_address(0x10001055)
        self.assertEqual(off, 0x15)       # 0x55 & 0x3F
        self.assertEqual(idx, 1)          # (0x10001055 >> 6) & 0x3F
        self.assertEqual(blk, 0x10001055 >> 6)
        self.assertEqual(tag, 0x10001055 >> 12)

    def test_direct_mapped_conflict(self):
        # 256 B cache, 64 B block => 4 sets, DM
        cfg = CacheConfig(capacity_bytes=256, block_size_bytes=64, associativity=1)
        # 0x000 and 0x100 map to set 0 with different tags -> every access misses
        trace = [("R", 0x000), ("R", 0x100), ("R", 0x000), ("R", 0x100)]
        res = CacheSimulator(cfg).run(trace, compute_3c=True)
        self.assertEqual(res.hits, 0)
        self.assertEqual(res.misses, 4)
        self.assertEqual(res.compulsory_misses, 2)
        self.assertEqual(res.conflict_misses, 2)
        self.assertEqual(res.capacity_misses, 0)

    def test_lru_vs_fifo_behavior(self):
        # 2-line fully associative cache (128 B / 64 B = 2 lines)
        # Sequence: A, B, A (hit!), C -> LRU evicts B (keeps A); FIFO evicts A (keeps B)
        # Next access A -> LRU HITS, FIFO MISSES!
        A, B, C = 0x000, 0x040, 0x080
        trace = [("R", A), ("R", B), ("R", A), ("R", C), ("R", A)]

        lru_res = CacheSimulator(CacheConfig(128, 64, "fully", "LRU")).run(trace)
        fifo_res = CacheSimulator(CacheConfig(128, 64, "fully", "FIFO")).run(trace)

        self.assertEqual(lru_res.hits, 2)
        self.assertEqual(lru_res.misses, 3)
        self.assertEqual(fifo_res.hits, 1)
        self.assertEqual(fifo_res.misses, 4)

    def test_random_reproducibility(self):
        trace = [("R", i * 64) for i in range(10)] * 8
        cfg1 = CacheConfig(256, 64, "fully", "RANDOM", random_seed=123)
        cfg2 = CacheConfig(256, 64, "fully", "RANDOM", random_seed=123)
        r1 = CacheSimulator(cfg1).run(trace)
        r2 = CacheSimulator(cfg2).run(trace)
        self.assertEqual(r1.hits, r2.hits)
        self.assertEqual(r1.misses, r2.misses)

    def test_hit_miss_rate_formulas(self):
        trace, _, _ = generate_workload_trace("matrix_mult", "ikj", "small")
        res = CacheSimulator(CacheConfig(4096, 64, 4, "LRU")).run(trace)
        self.assertEqual(res.hits + res.misses, res.total_accesses)
        self.assertAlmostEqual(res.hit_rate, res.hits / res.total_accesses, places=9)
        self.assertAlmostEqual(res.miss_rate, res.misses / res.total_accesses, places=9)
        self.assertAlmostEqual(res.hit_rate + res.miss_rate, 1.0, places=9)
        self.assertEqual(
            res.compulsory_misses + res.capacity_misses + res.conflict_misses,
            res.misses,
        )

    def test_bare_hex_trace_parsing(self):
        # Matches the bare-hex format from the Workload Trace Generation guide
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tf:
            tf.write("# bare hex sample\n0x1000\n0x1004\n0x1008\n0x100C\n0x2000\n0x1000\n")
            tmp_path = tf.name
        try:
            from simulator.tracer import load_trace
            accesses = load_trace(tmp_path)
            self.assertEqual(len(accesses), 6)
            self.assertEqual(accesses[0], ("R", 0x1000))
            self.assertEqual(accesses[4], ("R", 0x2000))
            # 4 KB cache, 64 B block, 4-way LRU: 0x1000..0x100C share 1 line (1 miss, 3 hits),
            # 0x2000 is 1 miss, returning to 0x1000 is 1 hit => 4 hits, 2 misses!
            res = CacheSimulator(CacheConfig(4096, 64, 4, "LRU")).run(accesses)
            self.assertEqual(res.hits, 4)
            self.assertEqual(res.misses, 2)
        finally:
            os.remove(tmp_path)

    def test_workload_fairness_same_inputs(self):
        # Matrix multiplication ijk vs ikj must produce identical checksum
        _, m_ijk, chk_ijk = generate_workload_trace("matrix_mult", "ijk", "small")
        _, m_ikj, chk_ikj = generate_workload_trace("matrix_mult", "ikj", "small")
        self.assertAlmostEqual(chk_ijk["checksum"], chk_ikj["checksum"], places=5)
        self.assertEqual(m_ijk.trace_length, m_ikj.trace_length)

        # Sorting outputs must both be sorted
        _, _, chk_m = generate_workload_trace("sorting", "merge_sort", "small")
        _, _, chk_q = generate_workload_trace("sorting", "quick_sort", "small")
        self.assertTrue(chk_m["sorted"])
        self.assertTrue(chk_q["sorted"])

        # Search must find identical number of matches
        _, _, s_lin = generate_workload_trace("search", "linear_search", "small")
        _, _, s_bin = generate_workload_trace("search", "binary_search", "small")
        self.assertEqual(s_lin["found_count"], s_bin["found_count"])

        # Image convolution row_wise vs col_wise must produce identical output checksum
        _, m_row, chk_row = generate_workload_trace("image_conv", "row_wise", "small")
        _, m_col, chk_col = generate_workload_trace("image_conv", "col_wise", "small")
        self.assertAlmostEqual(chk_row["checksum"], chk_col["checksum"], places=5)
        self.assertEqual(m_row.trace_length, m_col.trace_length)

        # Graph BFS adjacency matrix vs list must visit identical vertices in identical order
        _, _, g_mat = generate_workload_trace("graph_bfs", "adj_matrix", "small")
        _, _, g_lst = generate_workload_trace("graph_bfs", "adj_list", "small")
        self.assertEqual(g_mat["visited_count"], g_lst["visited_count"])
        self.assertEqual(g_mat["order_checksum"], g_lst["order_checksum"])


if __name__ == "__main__":
    unittest.main()
