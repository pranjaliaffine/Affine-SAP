"""
metadata_cache.py
==================

Short-TTL in-memory cache for per-table catalog metadata (``SYS.TABLE_COLUMNS``
/ ``SYS.CONSTRAINTS`` lookups).

One full UI validation run makes 3-4 separate REST calls
(``/api/column-suggestions``, ``/api/validate``, ``/api/validate/table``,
``/api/validate/column``) against the SAME source/target table pair, and each
one independently re-fetched metadata before this cache existed. Catalog
metadata for a given table rarely changes within the span of one validation
run, so it's safe to reuse across those calls for a short window.

Keyed by ``(schema, table)`` — not by session — since metadata is a property
of the table itself, not the requesting user; safe to share across concurrent
users validating the same table pair. The TTL is short enough that a schema
change made mid-session is picked up quickly, and long enough to cover one
validation run's few-second span.
"""

from __future__ import annotations

import threading
import time
from typing import Dict, List, Tuple

from hdbcli import dbapi

from metadata import TableMetadata, get_primary_keys, get_table_metadata

_TTL_SECONDS = 60.0

_lock = threading.Lock()
_cache: Dict[Tuple[str, str], Tuple[float, TableMetadata, List[str]]] = {}


def get_table_snapshot(
    connection: dbapi.Connection, schema: str, table: str
) -> Tuple[TableMetadata, List[str]]:
    """Return ``(metadata, primary_keys)`` for one table, cached for
    ``_TTL_SECONDS``. Misses (first call, expired entry) fetch both from
    SAP HANA and populate the cache; hits skip the round-trip entirely."""
    key = (schema, table)
    now = time.monotonic()

    with _lock:
        cached = _cache.get(key)
        if cached is not None and now - cached[0] < _TTL_SECONDS:
            return cached[1], cached[2]

    metadata = get_table_metadata(connection, schema, table)
    primary_keys = get_primary_keys(connection, schema, table)

    with _lock:
        _cache[key] = (now, metadata, primary_keys)
    return metadata, primary_keys


def invalidate(schema: str, table: str) -> None:
    """Drop a cached entry, e.g. after a schema change is known to have
    happened. Not currently called anywhere — provided for future use."""
    with _lock:
        _cache.pop((schema, table), None)
