"""
timing.py
=========

Tiny step-timer used to build the per-step timing breakdown returned by
``/api/validate`` (and logged for every backend endpoint) — so a slow run
shows exactly which step it spent time on instead of one opaque wait.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Dict, Iterator


@contextmanager
def timed(timings: Dict[str, float], label: str) -> Iterator[None]:
    """Record wall-clock seconds for ``label`` into ``timings`` (rounded to ms)."""
    start = time.perf_counter()
    try:
        yield
    finally:
        timings[label] = round(time.perf_counter() - start, 3)
