"""Workload modules covering Category A, Category B, and anomaly studies."""

from .registry import (
    WORKLOAD_CATALOG,
    generate_workload_trace,
    get_catalog_json,
    list_variants,
)

__all__ = [
    "WORKLOAD_CATALOG",
    "generate_workload_trace",
    "get_catalog_json",
    "list_variants",
]
