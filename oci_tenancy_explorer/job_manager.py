from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4

from .inventory import (
    DEFAULT_COLLECTION_MODE,
    DEFAULT_OCI_CONFIG_PATH,
    DEFAULT_OCI_PROFILE,
    DEFAULT_PARALLELISM,
    collect_tenancy_report,
    normalize_collection_mode,
    summarize_resources,
)
from .storage import save_collection_report

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="oci-tenancy-refresh")
_LOCK = Lock()
_JOBS: dict[str, dict[str, Any]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty_summary() -> dict[str, Any]:
    return {
        "resource_count": 0,
        "resource_types": {},
        "services": {},
        "states": {},
        "regions": {},
        "compartments": {},
    }


def _empty_report(config_path: str, profile_name: str, parallelism: int, collection_mode: str) -> dict[str, Any]:
    return {
        "generated_at": None,
        "config": {
            "config_path": str(Path(config_path).expanduser()),
            "profile_name": profile_name,
        },
        "tenancy": None,
        "compartments": [],
        "regions": [],
        "summary": _empty_summary(),
        "resources": [],
        "errors": [],
        "operation_logs": [],
        "collection_options": {
            "parallelism": parallelism,
            "collection_mode": collection_mode,
        },
    }


def _update_event(job_id: str, event: dict[str, Any]) -> None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return

        job["last_updated"] = _now()
        partial_report = job["partial_report"]
        event_type = event["type"]

        if event_type == "config_loaded":
            partial_report["config"] = event["config"]
            job["last_message"] = "Loaded OCI configuration"
            return

        if event_type == "tenancy_loaded":
            partial_report["tenancy"] = event["tenancy"]
            job["last_message"] = f"Connected to tenancy {event['tenancy']['name']}"
            return

        if event_type == "discovery_complete":
            partial_report["regions"] = event["regions"]
            partial_report["compartments"] = event["compartments"]
            partial_report["collection_options"] = {
                "parallelism": event.get("parallelism", job["parallelism"]),
                "collection_mode": event.get("collection_mode", job["collection_mode"]),
            }
            job["regions_total"] = len(event["regions"])
            job["compartment_count"] = len(event["compartments"])
            job["estimated_operation_count"] = event["estimated_operation_count"]
            job["last_message"] = "Discovery complete"
            return

        if event_type == "operation":
            record = event["record"]
            job["operation_logs"].append(record)
            partial_report["operation_logs"] = list(job["operation_logs"])
            job["operation_count"] = len(job["operation_logs"])
            job["current_phase"] = record["phase"]
            job["current_region"] = record["region"]
            job["current_compartment"] = record["compartment"]
            job["current_operation"] = record["operation"]
            job["last_message"] = record.get("message") or record["operation"]
            if record["status"] == "error":
                job["live_errors"].append(
                    {
                        "service": record["service"],
                        "region": record["region"],
                        "compartment": record["compartment"],
                        "message": record.get("message") or record["operation"],
                    }
                )
                partial_report["errors"] = list(job["live_errors"])
            return

        if event_type == "region_complete":
            partial_report["resources"].extend(event["resources"])
            partial_report["errors"] = list(event["errors"])
            partial_report["summary"] = summarize_resources(partial_report["resources"])
            partial_report["generated_at"] = _now()
            if event["region"] not in job["completed_regions"]:
                job["completed_regions"].append(event["region"])
            job["regions_completed"] = len(job["completed_regions"])
            job["resource_count"] = len(partial_report["resources"])
            job["last_message"] = f"Finished region {event['region']}"


def _run_job(job_id: str) -> None:
    with _LOCK:
        job = _JOBS[job_id]
        job["status"] = "running"
        job["started_at"] = _now()
        job["last_message"] = "Collection started"

    try:
        report = collect_tenancy_report(
            config_path=job["config_path"],
            profile_name=job["profile_name"],
            parallelism=job["parallelism"],
            collection_mode=job["collection_mode"],
            progress_callback=lambda event: _update_event(job_id, event),
        )
    except Exception as error:  # noqa: BLE001
        with _LOCK:
            job = _JOBS[job_id]
            job["status"] = "failed"
            job["finished_at"] = _now()
            job["error_message"] = str(error)
            job["last_message"] = str(error)
        return

    saved_snapshot = save_collection_report(report, job_id=job_id)
    with _LOCK:
        job = _JOBS[job_id]
        job["status"] = "completed"
        job["finished_at"] = _now()
        job["report"] = report
        job["partial_report"] = report
        job["operation_logs"] = list(report.get("operation_logs", []))
        job["operation_count"] = len(job["operation_logs"])
        job["resource_count"] = report["summary"]["resource_count"]
        job["regions_completed"] = len(report["regions"])
        job["regions_total"] = len(report["regions"])
        job["saved_snapshot"] = saved_snapshot
        job["last_message"] = "Collection finished"


def start_collection_job(
    config_path: str = DEFAULT_OCI_CONFIG_PATH,
    profile_name: str = DEFAULT_OCI_PROFILE,
    parallelism: int = DEFAULT_PARALLELISM,
    collection_mode: str = DEFAULT_COLLECTION_MODE,
) -> str:
    job_id = uuid4().hex
    parallelism = max(1, int(parallelism))
    collection_mode = normalize_collection_mode(collection_mode)
    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "created_at": _now(),
            "started_at": None,
            "finished_at": None,
            "last_updated": _now(),
            "config_path": config_path,
            "profile_name": profile_name,
            "parallelism": parallelism,
            "collection_mode": collection_mode,
            "current_phase": None,
            "current_region": None,
            "current_compartment": None,
            "current_operation": None,
            "last_message": "Queued",
            "error_message": None,
            "operation_count": 0,
            "estimated_operation_count": None,
            "regions_total": 0,
            "regions_completed": 0,
            "compartment_count": 0,
            "resource_count": 0,
            "completed_regions": [],
            "live_errors": [],
            "operation_logs": [],
            "partial_report": _empty_report(config_path, profile_name, parallelism, collection_mode),
            "report": None,
            "saved_snapshot": None,
        }

    _EXECUTOR.submit(_run_job, job_id)
    return job_id


def get_job_snapshot(job_id: str | None) -> dict[str, Any] | None:
    if not job_id:
        return None
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return None
        return deepcopy(job)
