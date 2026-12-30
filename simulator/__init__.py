"""Configurable Cache Simulator package."""

from .cache import CacheConfig, CacheSimulator, SimulationResult, AccessEvent
from .tracer import MemoryAccess, MemoryTracer, TraceMetadata, save_trace, load_trace

__all__ = [
    "CacheConfig",
    "CacheSimulator",
    "SimulationResult",
    "AccessEvent",
    "MemoryAccess",
    "MemoryTracer",
    "TraceMetadata",
    "save_trace",
    "load_trace",
]
