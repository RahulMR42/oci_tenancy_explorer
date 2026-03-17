from __future__ import annotations
"""Snapshot persistence for completed tenancy collection reports."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
COLLECTION_DIR = PROJECT_ROOT / "report-output" / "collections"
MAX_SAVED_COLLECTIONS = 5


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_collection_dir() -> Path:
    COLLECTION_DIR.mkdir(parents=True, exist_ok=True)
    return COLLECTION_DIR


def _snapshot_path(snapshot_id: str) -> Path:
    return _ensure_collection_dir() / f"{snapshot_id}.json"


def _wrapper_to_metadata(wrapper: dict[str, Any]) -> dict[str, Any]:
    report = wrapper["report"]
    tenancy = report.get("tenancy") or {}
    config = report.get("config") or {}
    summary = report.get("summary") or {}
    collection_options = report.get("collection_options") or {}
    return {
        "snapshot_id": wrapper["snapshot_id"],
        "saved_at": wrapper["saved_at"],
        "generated_at": report.get("generated_at"),
        "tenancy_name": tenancy.get("name", "Unknown"),
        "profile_name": config.get("profile_name", "Unknown"),
        "config_path": config.get("config_path", "Unknown"),
        "resource_count": summary.get("resource_count", 0),
        "region_count": len(report.get("regions", [])),
        "parallelism": collection_options.get("parallelism", 1),
        "deep_service_parallelism": collection_options.get("deep_service_parallelism", 1),
        "collection_mode": collection_options.get("collection_mode", "search"),
        "path": str(_snapshot_path(wrapper["snapshot_id"])),
    }


def _load_wrapper(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _snapshot_wrappers() -> list[dict[str, Any]]:
    wrappers: list[dict[str, Any]] = []
    for path in _ensure_collection_dir().glob("*.json"):
        wrapper = _load_wrapper(path)
        if wrapper is not None:
            wrappers.append(wrapper)
    wrappers.sort(key=lambda item: item.get("saved_at") or "", reverse=True)
    return wrappers


def _prune_collections() -> None:
    wrappers = _snapshot_wrappers()
    for wrapper in wrappers[MAX_SAVED_COLLECTIONS:]:
        path = _snapshot_path(wrapper["snapshot_id"])
        try:
            path.unlink()
        except OSError:
            continue


def save_collection_report(report: dict[str, Any], *, job_id: str | None = None) -> dict[str, Any]:
    """Persist a report to disk, apply retention, and return snapshot metadata."""
    snapshot_id = uuid4().hex
    wrapper = {
        "snapshot_id": snapshot_id,
        "saved_at": _now(),
        "job_id": job_id,
        "report": report,
    }
    path = _snapshot_path(snapshot_id)
    path.write_text(json.dumps(wrapper, indent=2) + "\n", encoding="utf-8")
    _prune_collections()
    return _wrapper_to_metadata(wrapper)


def list_saved_collections() -> list[dict[str, Any]]:
    """List saved report metadata ordered from newest snapshot to oldest."""
    return [_wrapper_to_metadata(wrapper) for wrapper in _snapshot_wrappers()]


def load_saved_collection(snapshot_id: str | None) -> dict[str, Any] | None:
    """Load a saved snapshot wrapper by id if the snapshot still exists."""
    if not snapshot_id:
        return None
    wrapper = _load_wrapper(_snapshot_path(snapshot_id))
    if wrapper is None:
        return None
    return wrapper
