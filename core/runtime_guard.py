"""
Runtime cost & memory orchestration guardrails for low-RAM cloud hosting.
Limits concurrent heavy jobs, caps upload sizes, prunes stale temp files,
and tracks anonymous throughput metrics for sponsor Media Kit reporting.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import gc
import json
import os
import tempfile
import threading
import time
import streamlit as st

MAX_FREE_UPLOAD_MB = 150
MAX_FREE_UPLOAD_BYTES = MAX_FREE_UPLOAD_MB * 1024 * 1024
MAX_CONCURRENT_JOBS = 3
METRICS_PATH = os.path.join(tempfile.gettempdir(), "bluedata_studio_metrics.json")
_METRICS_LOCK = threading.Lock()


@st.cache_resource
def get_compute_semaphore() -> threading.BoundedSemaphore:
    """Process-wide semaphore capping simultaneous heavy NetCDF->DataFrame jobs."""
    return threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)


@contextmanager
def managed_compute_slot(timeout_seconds: float = 20.0):
    """Acquire a bounded compute slot and always force garbage collection on exit."""
    sem = get_compute_semaphore()
    acquired = sem.acquire(timeout=timeout_seconds)
    if not acquired:
        raise TimeoutError(
            "Server busy with concurrent oceanographic conversions. Please retry in a few seconds."
        )
    try:
        yield
    finally:
        gc.collect()
        sem.release()


def prune_stale_temp_files(prefix: str = "bluedata_nc_", max_age_seconds: int = 1800):
    """Remove orphaned NetCDF temp files older than max_age_seconds from /tmp."""
    tmp_dir = tempfile.gettempdir()
    now = time.time()
    try:
        for fname in os.listdir(tmp_dir):
            if fname.startswith(prefix):
                fpath = os.path.join(tmp_dir, fname)
                try:
                    if os.path.isfile(fpath) and (now - os.path.getmtime(fpath)) > max_age_seconds:
                        os.remove(fpath)
                except OSError:
                    pass
    except OSError:
        pass


def record_metric(datasets_delta: int = 0, points_delta: int = 0) -> dict:
    """Thread-safe lightweight anonymous counter stored in /tmp for sponsor reporting."""
    with _METRICS_LOCK:
        data = {
            "datasets_processed": 0,
            "points_processed": 0,
            "updated_utc": datetime.now(timezone.utc).isoformat(),
        }
        if os.path.exists(METRICS_PATH):
            try:
                with open(METRICS_PATH, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                data["datasets_processed"] = int(loaded.get("datasets_processed", 0))
                data["points_processed"] = int(loaded.get("points_processed", 0))
            except (OSError, ValueError, TypeError):
                pass
        data["datasets_processed"] += int(datasets_delta)
        data["points_processed"] += int(points_delta)
        data["updated_utc"] = datetime.now(timezone.utc).isoformat()
        try:
            with open(METRICS_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except OSError:
            pass
        return data


def read_metrics() -> dict:
    """Read current anonymous session/server throughput metrics."""
    return record_metric(0, 0)
