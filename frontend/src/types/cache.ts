export type Associativity = 1 | 2 | 4 | 8 | "fully";
export type ReplacementPolicy = "LRU" | "FIFO" | "RANDOM";
export type TabId = "simulator" | "compare" | "experiments" | "traces";

export interface CacheConfigInput {
  capacity_bytes: number;
  block_size_bytes: number;
  associativity: Associativity;
  replacement_policy: ReplacementPolicy;
  address_bits: number;
  random_seed: number;
}

export interface CacheConfigResolved {
  capacity_bytes: number;
  block_size_bytes: number;
  associativity: number;
  organization: string;
  replacement_policy: string;
  effective_policy: string;
  address_bits: number;
  num_lines: number;
  num_sets: number;
  tag_bits: number;
  index_bits: number;
  offset_bits: number;
}

export interface WorkloadVariant {
  id: string;
  name: string;
  expected_locality: string;
}

export interface WorkloadSize {
  id: string;
  label: string;
  params: Record<string, number>;
}

export interface CustomSizeSpec {
  label: string;
  min: number;
  max: number;
  default: number;
  step?: number;
}

export interface WorkloadSpec {
  id: string;
  name: string;
  category: string;
  category_label: string;
  description: string;
  variants: WorkloadVariant[];
  sizes: WorkloadSize[];
  custom_size?: CustomSizeSpec;
}

export interface SetSlotState {
  way: number;
  valid: boolean;
  tag: number;
  tag_hex: string;
  order: number;
  is_active: boolean;
}

export interface AccessEvent {
  step: number;
  op: string;
  address: number;
  address_hex: string;
  block_address: number;
  tag: number;
  tag_hex: string;
  set_index: number;
  offset: number;
  hit: boolean;
  evicted_tag: number | null;
  evicted_tag_hex: string | null;
  way_index: number;
  set_state: SetSlotState[];
}

export interface TimelinePoint {
  access: number;
  progress_pct: number;
  window_hit_rate: number;
  cumulative_hit_rate: number;
}

export interface SimulationResult {
  config: CacheConfigResolved;
  total_accesses: number;
  hits: number;
  misses: number;
  hit_rate: number;
  miss_rate: number;
  reads: number;
  writes: number;
  read_hits: number;
  write_hits: number;
  read_misses: number;
  write_misses: number;
  evictions: number;
  compulsory_misses: number;
  capacity_misses: number;
  conflict_misses: number;
  amat_cycles: number;
  timeline: TimelinePoint[];
  events: AccessEvent[];
}

export interface LiveSweepPoint {
  label: string;
  hit_rate_pct: number;
  miss_rate_pct: number;
  amat_cycles: number;
  hits: number;
  misses: number;
  total_accesses?: number;
}

export interface LiveSweepBundle {
  metadata: WorkloadMetadata;
  base_config: CacheConfigResolved;
  sweeps: {
    capacity: LiveSweepPoint[];
    block_size: LiveSweepPoint[];
    associativity: LiveSweepPoint[];
    replacement_policy: LiveSweepPoint[];
  };
}

export interface WorkloadMetadata {
  workload_id: string;
  workload_name: string;
  variant_id: string;
  variant_name: string;
  category: string;
  size_label: string;
  trace_length: number;
  reads?: number;
  writes?: number;
  expected_locality?: string;
  input_params?: Record<string, unknown>;
}

export interface CompareResponse {
  workload: string;
  size_id: string;
  config: CacheConfigResolved;
  a: { metadata: WorkloadMetadata; result: SimulationResult };
  b: { metadata: WorkloadMetadata; result: SimulationResult };
}

export interface ExperimentRow {
  workload_id: string;
  variant_id: string;
  variant_label: string;
  size_id: string;
  capacity_bytes: number;
  block_size_bytes: number;
  associativity: number;
  organization: string;
  replacement_policy: string;
  policy_key?: string;
  total_accesses: number;
  hits: number;
  misses: number;
  hit_rate_pct: number;
  miss_rate_pct: number;
}

export interface ExperimentsSummary {
  capacities: number[];
  block_sizes: number[];
  associativities: (number | string)[];
  policies: string[];
  sweeps: {
    capacity: ExperimentRow[];
    block_size: ExperimentRow[];
    associativity: ExperimentRow[];
    replacement_policy: ExperimentRow[];
  };
}

export interface TraceIndexEntry {
  filename: string;
  workload_id: string;
  workload_name: string;
  variant_id: string;
  variant_name: string;
  category: string;
  size_id?: string;
  size_label: string;
  trace_length: number;
  saved_lines?: number;
  expected_total_accesses?: number;
  expected_reads?: number;
  expected_writes?: number;
  is_sample?: boolean;
  trace_type?: string;
  estimated_full_bytes?: number;
  can_download_full?: boolean;
  max_full_export_accesses?: number;
  reads: number;
  writes: number;
  input_params?: {
    expected_total_accesses?: number;
    expected_reads?: number;
    expected_writes?: number;
    sampled_accesses?: number;
    is_scaled?: boolean;
  };
}

export interface TracePreviewCounts {
  expected_total_accesses: number;
  expected_reads: number;
  expected_writes: number;
  saved_lines_in_file: number;
  simulated_sample_accesses: number;
}

export interface TracePreviewResponse {
  filename: string;
  source?: "full" | "saved";
  metadata: WorkloadMetadata;
  offset?: number;
  limit?: number;
  total_lines?: number;
  total_lines_in_file: number;
  has_more?: boolean;
  is_sample?: boolean;
  is_complete_logical_trace?: boolean;
  supports_random_seek?: boolean;
  estimated_full_bytes?: number;
  can_download_full?: boolean;
  max_full_export_accesses?: number;
  counts?: TracePreviewCounts;
  preview: { index: number; op: string; address: number; address_hex: string }[];
}
