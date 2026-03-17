from __future__ import annotations
"""OCI SDK collection and report normalization for tenancy inventory data."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Lock
import traceback
from typing import Any, Callable, Iterable

import oci
from oci.pagination import list_call_get_all_results

DEFAULT_OCI_CONFIG_PATH = "~/.oci/config"
DEFAULT_OCI_PROFILE = "DEFAULT"
DEFAULT_PARALLELISM = 4
DEFAULT_DEEP_SERVICE_PARALLELISM = 4
DEFAULT_COLLECTION_MODE = "search"
RESOURCE_SEARCH_QUERY = "query all resources where lifecycleState != 'DELETED'"
EXCLUDED_RESOURCE_STATES = {"DELETED"}

ProgressCallback = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class CompartmentRecord:
    id: str
    name: str
    parent_id: str | None
    description: str | None


@dataclass(frozen=True)
class ResourceRecord:
    service: str
    resource_type: str
    region: str
    compartment_id: str
    compartment_name: str
    name: str
    ocid: str
    state: str | None
    time_created: str | None
    details: dict[str, Any]


@dataclass(frozen=True)
class LimitRecord:
    region: str
    service_name: str
    service_label: str
    limit_name: str
    scope_type: str
    availability_domain: str | None
    allotted: int | float | None
    used: int | float | None
    available: int | float | None
    effective_quota_value: int | float | None
    availability_status: str
    details: dict[str, Any]


@dataclass(frozen=True)
class OperationLogRecord:
    timestamp: str
    phase: str
    service: str
    operation: str
    region: str
    compartment: str
    status: str
    duration_ms: int | None
    request: dict[str, Any]
    request_size_bytes: int | None
    response_item_count: int | None
    response_size_hint_bytes: int | None
    response_headers: dict[str, Any]
    message: str | None
    error_type: str | None


def _emit(callback: ProgressCallback | None, event: dict[str, Any]) -> None:
    if callback is None:
        return
    callback(_clean_value(event))


def _isoformat(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _clean_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return _isoformat(value)
    if isinstance(value, dict):
        return {str(key): _clean_value(inner) for key, inner in value.items() if inner is not None}
    if isinstance(value, (list, tuple, set)):
        return [_clean_value(item) for item in value if item is not None]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:  # noqa: BLE001
            return str(value)
    if hasattr(value, "__dict__") or hasattr(value, "attribute_map"):
        return str(value)
    return value


def _stringify(value: Any, fallback: str = "Unknown") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text or fallback


def _load_config(config_path: str, profile_name: str) -> tuple[dict[str, Any], str]:
    resolved_path = str(Path(config_path).expanduser())
    config = oci.config.from_file(file_location=resolved_path, profile_name=profile_name)
    return config, resolved_path


def _estimate_payload_size(payload: Any) -> int | None:
    try:
        serialized = json.dumps(_clean_value(payload), default=str)
    except (TypeError, ValueError):
        return None
    return len(serialized.encode("utf-8"))


def _item_count(data: Any) -> int | None:
    if data is None:
        return 0
    if isinstance(data, list):
        return len(data)
    if hasattr(data, "items"):
        return len(getattr(data, "items", []) or [])
    return 1


def _extract_headers(response: Any) -> dict[str, Any]:
    headers = getattr(response, "headers", None)
    if not headers:
        return {}

    selected = {}
    for key in ("opc-request-id", "content-length", "content-type", "date", "opc-next-page"):
        value = headers.get(key)
        if value is not None:
            selected[key] = value
    return selected


def _response_size_hint(headers: dict[str, Any]) -> int | None:
    content_length = headers.get("content-length")
    if content_length is None:
        return None
    try:
        return int(content_length)
    except (TypeError, ValueError):
        return None


def _resource_field(item: dict[str, Any], key: str, default: str = "Unknown") -> str:
    value = item.get(key)
    if value in (None, ""):
        return default
    return str(value)


def _normalize_resource_state(value: Any) -> str:
    """Normalize resource state strings for consistent filtering."""
    if value is None:
        return ""
    return str(value).strip().upper().replace(" ", "_")


def _is_excluded_resource_state(value: Any) -> bool:
    """Return whether a resource state should be excluded from inventory results."""
    return _normalize_resource_state(value) in EXCLUDED_RESOURCE_STATES


def summarize_resources(resources: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate normalized resource rows into the overview summary structure."""
    resource_types = Counter(_resource_field(item, "resource_type") for item in resources)
    services = Counter(_resource_field(item, "service") for item in resources)
    states = Counter(_resource_field(item, "state") for item in resources)
    regions = Counter(_resource_field(item, "region") for item in resources)
    compartments = Counter(_resource_field(item, "compartment_name") for item in resources)

    return {
        "resource_count": len(resources),
        "resource_types": dict(sorted(resource_types.items())),
        "services": dict(sorted(services.items())),
        "states": dict(sorted(states.items())),
        "regions": dict(sorted(regions.items())),
        "compartments": dict(sorted(compartments.items())),
    }


def summarize_limits(limits: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate collected service limits into a compact summary structure."""
    services = Counter(_resource_field(item, "service_label") for item in limits)
    regions = Counter(_resource_field(item, "region") for item in limits)
    scopes = Counter(_resource_field(item, "scope_type") for item in limits)
    statuses = Counter(_resource_field(item, "availability_status") for item in limits)
    return {
        "limit_count": len(limits),
        "services": dict(sorted(services.items())),
        "regions": dict(sorted(regions.items())),
        "scope_types": dict(sorted(scopes.items())),
        "availability_statuses": dict(sorted(statuses.items())),
    }


def normalize_collection_mode(mode: str | None) -> str:
    """Normalize UI and CLI mode values to the supported collector modes."""
    if mode == "deep":
        return "deep"
    return "search"


def _estimate_operation_total(region_count: int, compartment_count: int) -> int:
    discovery_operations = 3
    per_region_operations = 2 + (8 * compartment_count)
    return discovery_operations + (region_count * per_region_operations)


def _estimate_operation_total_for_mode(region_count: int, compartment_count: int, collection_mode: str) -> int:
    if normalize_collection_mode(collection_mode) == "search":
        return 3 + region_count
    return _estimate_operation_total(region_count, compartment_count)


def _coerce_deep_service_parallelism(value: int | None) -> int:
    """Clamp deep-service worker counts to a safe positive integer."""
    return max(1, int(value or 1))


def _coerce_limits_parallelism(value: int | None) -> int:
    """Clamp limits collection workers to a safe positive integer."""
    return max(1, min(int(value or 1), 16))


def _append_operation_log(
    logs: list[dict[str, Any]],
    *,
    phase: str,
    service: str,
    operation: str,
    region: str,
    compartment: str,
    status: str,
    duration_ms: int | None,
    request: dict[str, Any],
    request_size_bytes: int | None,
    response_item_count: int | None = None,
    response_size_hint_bytes: int | None = None,
    response_headers: dict[str, Any] | None = None,
    message: str | None = None,
    error_type: str | None = None,
    write_lock: Lock | None = None,
) -> dict[str, Any]:
    record = asdict(
        OperationLogRecord(
            timestamp=datetime.now(timezone.utc).isoformat(),
            phase=phase,
            service=service,
            operation=operation,
            region=region,
            compartment=compartment,
            status=status,
            duration_ms=duration_ms,
            request=request,
            request_size_bytes=request_size_bytes,
            response_item_count=response_item_count,
            response_size_hint_bytes=response_size_hint_bytes,
            response_headers=response_headers or {},
            message=message,
            error_type=error_type,
        )
    )
    if write_lock:
        with write_lock:
            logs.append(record)
    else:
        logs.append(record)
    return record


def _append_error(
    errors: list[dict[str, Any]],
    payload: dict[str, Any],
    *,
    write_lock: Lock | None = None,
) -> None:
    if write_lock:
        with write_lock:
            errors.append(payload)
    else:
        errors.append(payload)


def _snapshot_errors(errors: list[dict[str, Any]], write_lock: Lock | None = None) -> list[dict[str, Any]]:
    if write_lock:
        with write_lock:
            return list(errors)
    return list(errors)


def _error_payload(error: Exception) -> dict[str, Any]:
    payload = {
        "message": getattr(error, "message", None) or str(error),
        "error_type": type(error).__name__,
        "status": getattr(error, "status", None),
        "code": getattr(error, "code", None),
        "opc_request_id": getattr(error, "opc_request_id", None),
        "target_service": getattr(error, "target_service", None),
        "operation_name": getattr(error, "operation_name", None),
        "traceback": "".join(traceback.format_exception(type(error), error, error.__traceback__)),
    }
    return {key: value for key, value in payload.items() if value not in (None, "")}


def _sdk_call(
    *,
    phase: str,
    service: str,
    operation: str,
    region: str,
    compartment: str,
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    call: Any,
    paginate: bool,
    write_lock: Lock | None,
    emit_activity: bool = True,
    **request: Any,
) -> Any:
    """Wrap an OCI SDK call with timing, request sizing, and operation logging."""
    clean_request = _clean_value(request)
    started_at = datetime.now(timezone.utc)
    request_size_bytes = _estimate_payload_size(clean_request)

    try:
        response = list_call_get_all_results(call, **request) if paginate else call(**request)
    except Exception as error:  # noqa: BLE001
        duration_ms = int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000)
        if emit_activity:
            headers = _extract_headers(error)
            record = _append_operation_log(
                logs,
                phase=phase,
                service=service,
                operation=operation,
                region=region,
                compartment=compartment,
                status="error",
                duration_ms=duration_ms,
                request=clean_request,
                request_size_bytes=request_size_bytes,
                response_size_hint_bytes=_response_size_hint(headers),
                response_headers=headers,
                message=getattr(error, "message", None) or str(error),
                error_type=type(error).__name__,
                write_lock=write_lock,
            )
            _emit(callback, {"type": "operation", "record": record})
        raise

    duration_ms = int((datetime.now(timezone.utc) - started_at).total_seconds() * 1000)
    if emit_activity:
        headers = _extract_headers(response)
        record = _append_operation_log(
            logs,
            phase=phase,
            service=service,
            operation=operation,
            region=region,
            compartment=compartment,
            status="success",
            duration_ms=duration_ms,
            request=clean_request,
            request_size_bytes=request_size_bytes,
            response_item_count=_item_count(getattr(response, "data", None)),
            response_size_hint_bytes=_response_size_hint(headers),
            response_headers=headers,
            message="Completed",
            write_lock=write_lock,
        )
        _emit(callback, {"type": "operation", "record": record})
    return response


def _log_local_operation(
    *,
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    phase: str,
    service: str,
    operation: str,
    region: str,
    compartment: str,
    message: str,
    request: dict[str, Any],
    response_item_count: int | None = None,
    write_lock: Lock | None = None,
) -> None:
    record = _append_operation_log(
        logs,
        phase=phase,
        service=service,
        operation=operation,
        region=region,
        compartment=compartment,
        status="success",
        duration_ms=None,
        request=request,
        request_size_bytes=_estimate_payload_size(request),
        response_item_count=response_item_count,
        message=message,
        write_lock=write_lock,
    )
    _emit(callback, {"type": "operation", "record": record})


def _build_region_config(base_config: dict[str, Any], region_name: str) -> dict[str, Any]:
    region_config = dict(base_config)
    region_config["region"] = region_name
    return region_config


def _build_compartments(
    identity_client: oci.identity.IdentityClient,
    tenancy: Any,
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    region_name: str,
    write_lock: Lock | None,
) -> list[CompartmentRecord]:
    compartments = [
        CompartmentRecord(
            id=tenancy.id,
            name=_stringify(getattr(tenancy, "name", None), tenancy.id),
            parent_id=None,
            description=getattr(tenancy, "description", None),
        )
    ]

    response = _sdk_call(
        phase="discovery",
        service="Identity",
        operation="list_compartments",
        region=region_name,
        compartment=getattr(tenancy, "name", tenancy.id),
        logs=logs,
        callback=callback,
        call=identity_client.list_compartments,
        paginate=True,
        write_lock=write_lock,
        compartment_id=tenancy.id,
        compartment_id_in_subtree=True,
        access_level="ACCESSIBLE",
        lifecycle_state="ACTIVE",
    )
    compartments.extend(
        CompartmentRecord(
            id=item.id,
            name=_stringify(getattr(item, "name", None), item.id),
            parent_id=getattr(item, "compartment_id", None),
            description=getattr(item, "description", None),
        )
        for item in response.data
    )

    return sorted(compartments, key=lambda item: (item.name.lower(), item.id))


def _build_resource(
    *,
    service: str,
    resource_type: str,
    region: str,
    compartment: CompartmentRecord,
    resource: Any,
    detail_fields: Iterable[str],
) -> ResourceRecord:
    name = getattr(resource, "display_name", None) or getattr(resource, "name", None) or getattr(resource, "id", None)
    details = {
        field: _clean_value(getattr(resource, field, None))
        for field in detail_fields
        if getattr(resource, field, None) is not None
    }
    return ResourceRecord(
        service=service,
        resource_type=resource_type,
        region=region,
        compartment_id=compartment.id,
        compartment_name=compartment.name,
        name=_stringify(name),
        ocid=_stringify(getattr(resource, "id", None)),
        state=getattr(resource, "lifecycle_state", None) or getattr(resource, "state", None),
        time_created=_isoformat(getattr(resource, "time_created", None)),
        details=details,
    )


def _infer_service_from_resource_type(resource_type: str) -> str:
    lowered = resource_type.lower()
    if any(token in lowered for token in ("instance", "image", "vnic", "shape")):
        return "Compute"
    if any(token in lowered for token in ("vcn", "subnet", "route", "security", "drg", "internetgateway", "natgateway")):
        return "Network"
    if any(token in lowered for token in ("bucket", "objectstorage")):
        return "Object Storage"
    if any(token in lowered for token in ("bootvolume", "volume", "backupvolume")):
        return "Block Storage"
    if any(token in lowered for token in ("db", "database", "autonomous")):
        return "Database"
    if "loadbalancer" in lowered or "load balancer" in lowered:
        return "Load Balancer"
    if any(token in lowered for token in ("cluster", "nodepool")):
        return "Container Engine"
    if any(token in lowered for token in ("vault", "secret", "key")):
        return "Vault"
    return "Resource Search"


def _merge_resource_dict(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(existing)
    for field in ("service", "resource_type", "region", "compartment_id", "compartment_name", "name", "ocid", "state", "time_created"):
        incoming_value = incoming.get(field)
        existing_value = merged.get(field)
        if incoming_value not in (None, "", "Unknown"):
            if field in {"service", "resource_type"}:
                if existing_value in (None, "", "Unknown", "Resource Search"):
                    merged[field] = incoming_value
            else:
                merged[field] = incoming_value
    merged["details"] = {**(existing.get("details") or {}), **(incoming.get("details") or {})}
    return merged


def _merge_resource_records(resource_index: dict[str, dict[str, Any]], records: list[ResourceRecord]) -> None:
    for record in records:
        payload = asdict(record)
        if _is_excluded_resource_state(payload.get("state")):
            continue
        ocid = payload["ocid"]
        if ocid in resource_index:
            resource_index[ocid] = _merge_resource_dict(resource_index[ocid], payload)
        else:
            resource_index[ocid] = payload


def _search_result_items(response: Any) -> list[Any]:
    data = getattr(response, "data", None)
    if data is None:
        return []
    if isinstance(data, list):
        return data
    return list(getattr(data, "items", []) or [])


def _collect_resource_search(
    config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
) -> list[ResourceRecord]:
    """Collect indexed resources for a single region via OCI Resource Search."""
    client = oci.resource_search.ResourceSearchClient(config)
    search_details = oci.resource_search.models.StructuredSearchDetails(query=RESOURCE_SEARCH_QUERY)
    compartment_map = {item.id: item for item in compartments}
    default_compartment = CompartmentRecord(id="unknown", name="Unknown", parent_id=None, description=None)
    records: list[ResourceRecord] = []
    page: str | None = None

    while True:
        try:
            response = _sdk_call(
                phase="inventory",
                service="Resource Search",
                operation="search_resources",
                region=region_name,
                compartment="Tenancy",
                logs=logs,
                callback=callback,
                call=client.search_resources,
                paginate=False,
                write_lock=write_lock,
                search_details=search_details,
                limit=1000,
                page=page,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Resource Search",
                region=region_name,
                compartment=None,
                error=error,
                write_lock=write_lock,
            )
            break

        for item in _search_result_items(response):
            lifecycle_state = getattr(item, "lifecycle_state", None)
            if _is_excluded_resource_state(lifecycle_state):
                continue
            compartment_id = getattr(item, "compartment_id", None)
            compartment = compartment_map.get(compartment_id) or CompartmentRecord(
                id=compartment_id or default_compartment.id,
                name=default_compartment.name,
                parent_id=None,
                description=None,
            )
            resource_type = _stringify(getattr(item, "resource_type", None), "Resource")
            details = {
                "availability_domain": getattr(item, "availability_domain", None),
                "freeform_tags": _clean_value(getattr(item, "freeform_tags", None)),
                "defined_tags": _clean_value(getattr(item, "defined_tags", None)),
                "system_tags": _clean_value(getattr(item, "system_tags", None)),
                "additional_details": _clean_value(getattr(item, "additional_details", None)),
            }
            details = {key: value for key, value in details.items() if value not in (None, {}, [])}
            records.append(
                ResourceRecord(
                    service=_infer_service_from_resource_type(resource_type),
                    resource_type=resource_type,
                    region=region_name,
                    compartment_id=compartment.id,
                    compartment_name=compartment.name,
                    name=_stringify(getattr(item, "display_name", None), getattr(item, "identifier", None)),
                    ocid=_stringify(getattr(item, "identifier", None)),
                    state=lifecycle_state,
                    time_created=_isoformat(getattr(item, "time_created", None)),
                    details=details,
                )
            )

        page = getattr(response, "headers", {}).get("opc-next-page")
        if not page:
            break

    return records


def _record_error(
    errors: list[dict[str, Any]],
    *,
    service: str,
    region: str,
    compartment: CompartmentRecord | None,
    error: Exception,
    write_lock: Lock | None,
) -> None:
    _append_error(
        errors,
        {
            "service": service,
            "region": region,
            "compartment": compartment.name if compartment else "Tenancy",
            **_error_payload(error),
        },
        write_lock=write_lock,
    )


def _collect_instances(
    config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
) -> list[ResourceRecord]:
    client = oci.core.ComputeClient(config)
    records: list[ResourceRecord] = []
    detail_fields = ("shape", "availability_domain", "fault_domain", "launch_mode")

    for compartment in compartments:
        try:
            response = _sdk_call(
                phase="inventory",
                service="Compute",
                operation="list_instances",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=client.list_instances,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Compute",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
            continue

        records.extend(
            _build_resource(
                service="Compute",
                resource_type="Instance",
                region=region_name,
                compartment=compartment,
                resource=item,
                detail_fields=detail_fields,
            )
            for item in response.data
        )

    return records


def _collect_network(
    config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
) -> list[ResourceRecord]:
    client = oci.core.VirtualNetworkClient(config)
    records: list[ResourceRecord] = []
    vcn_fields = ("cidr_blocks", "dns_label", "is_ipv6_enabled")
    subnet_fields = ("cidr_block", "vcn_id", "availability_domain", "prohibit_public_ip_on_vnic")

    for compartment in compartments:
        try:
            vcn_response = _sdk_call(
                phase="inventory",
                service="Network",
                operation="list_vcns",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=client.list_vcns,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Network",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
        else:
            records.extend(
                _build_resource(
                    service="Network",
                    resource_type="VCN",
                    region=region_name,
                    compartment=compartment,
                    resource=item,
                    detail_fields=vcn_fields,
                )
                for item in vcn_response.data
            )

        try:
            subnet_response = _sdk_call(
                phase="inventory",
                service="Network",
                operation="list_subnets",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=client.list_subnets,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Network",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
            continue

        records.extend(
            _build_resource(
                service="Network",
                resource_type="Subnet",
                region=region_name,
                compartment=compartment,
                resource=item,
                detail_fields=subnet_fields,
            )
            for item in subnet_response.data
        )

    return records


def _collect_storage(
    config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    tenancy_id: str,
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
) -> list[ResourceRecord]:
    blockstorage_client = oci.core.BlockstorageClient(config)
    object_storage_client = oci.object_storage.ObjectStorageClient(config)
    records: list[ResourceRecord] = []
    volume_fields = ("availability_domain", "size_in_gbs", "vpus_per_gb")
    boot_volume_fields = ("availability_domain", "size_in_gbs", "vpus_per_gb")
    bucket_fields = ("namespace", "storage_tier", "public_access_type", "versioning")

    try:
        namespace_name = _sdk_call(
            phase="inventory",
            service="Object Storage",
            operation="get_namespace",
            region=region_name,
            compartment="Tenancy",
            logs=logs,
            callback=callback,
            call=object_storage_client.get_namespace,
            paginate=False,
            write_lock=write_lock,
            compartment_id=tenancy_id,
        ).data
    except Exception as error:  # noqa: BLE001
        _record_error(
            errors,
            service="Object Storage",
            region=region_name,
            compartment=None,
            error=error,
            write_lock=write_lock,
        )
        namespace_name = None

    for compartment in compartments:
        try:
            volume_response = _sdk_call(
                phase="inventory",
                service="Block Storage",
                operation="list_volumes",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=blockstorage_client.list_volumes,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Block Storage",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
        else:
            records.extend(
                _build_resource(
                    service="Block Storage",
                    resource_type="Volume",
                    region=region_name,
                    compartment=compartment,
                    resource=item,
                    detail_fields=volume_fields,
                )
                for item in volume_response.data
            )

        try:
            boot_volume_response = _sdk_call(
                phase="inventory",
                service="Block Storage",
                operation="list_boot_volumes",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=blockstorage_client.list_boot_volumes,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Block Storage",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
        else:
            records.extend(
                _build_resource(
                    service="Block Storage",
                    resource_type="Boot Volume",
                    region=region_name,
                    compartment=compartment,
                    resource=item,
                    detail_fields=boot_volume_fields,
                )
                for item in boot_volume_response.data
            )

        if namespace_name is None:
            continue

        try:
            bucket_response = _sdk_call(
                phase="inventory",
                service="Object Storage",
                operation="list_buckets",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=object_storage_client.list_buckets,
                paginate=True,
                write_lock=write_lock,
                namespace_name=namespace_name,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Object Storage",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
            continue

        records.extend(
            _build_resource(
                service="Object Storage",
                resource_type="Bucket",
                region=region_name,
                compartment=compartment,
                resource=item,
                detail_fields=bucket_fields,
            )
            for item in bucket_response.data
        )

    return records


def _collect_database(
    config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
) -> list[ResourceRecord]:
    client = oci.database.DatabaseClient(config)
    detail_fields = ("shape", "cpu_core_count", "node_count", "database_edition", "subnet_id")
    records: list[ResourceRecord] = []

    for compartment in compartments:
        try:
            response = _sdk_call(
                phase="inventory",
                service="Database",
                operation="list_db_systems",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=client.list_db_systems,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Database",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
            continue

        records.extend(
            _build_resource(
                service="Database",
                resource_type="DB System",
                region=region_name,
                compartment=compartment,
                resource=item,
                detail_fields=detail_fields,
            )
            for item in response.data
        )

    return records


def _collect_load_balancers(
    config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
) -> list[ResourceRecord]:
    client = oci.load_balancer.LoadBalancerClient(config)
    detail_fields = ("shape_name", "is_private", "subnet_ids", "ip_addresses")
    records: list[ResourceRecord] = []

    for compartment in compartments:
        try:
            response = _sdk_call(
                phase="inventory",
                service="Load Balancer",
                operation="list_load_balancers",
                region=region_name,
                compartment=compartment.name,
                logs=logs,
                callback=callback,
                call=client.list_load_balancers,
                paginate=True,
                write_lock=write_lock,
                compartment_id=compartment.id,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service="Load Balancer",
                region=region_name,
                compartment=compartment,
                error=error,
                write_lock=write_lock,
            )
            continue

        records.extend(
            _build_resource(
                service="Load Balancer",
                resource_type="Load Balancer",
                region=region_name,
                compartment=compartment,
                resource=item,
                detail_fields=detail_fields,
            )
            for item in response.data
        )

    return records


def _limit_details_payload(limit_value: Any, availability: Any | None, availability_status: str) -> dict[str, Any]:
    """Build a detail payload for a limit row."""
    details = {
        "limit_value": _clean_value(limit_value),
        "availability": _clean_value(availability) if availability is not None else None,
        "availability_status": availability_status,
    }
    return {key: value for key, value in details.items() if value not in (None, {}, [])}


def _build_limit_record(
    *,
    region_name: str,
    service_name: str,
    service_label: str,
    limit_value: Any,
    availability: Any | None,
    availability_status: str,
) -> LimitRecord:
    """Normalize one OCI service limit row for the report."""
    return LimitRecord(
        region=region_name,
        service_name=service_name,
        service_label=service_label,
        limit_name=_stringify(getattr(limit_value, "name", None)),
        scope_type=_stringify(getattr(limit_value, "scope_type", None)),
        availability_domain=getattr(limit_value, "availability_domain", None),
        allotted=getattr(limit_value, "value", None),
        used=getattr(availability, "used", None) if availability is not None else None,
        available=getattr(availability, "available", None) if availability is not None else None,
        effective_quota_value=getattr(availability, "effective_quota_value", None) if availability is not None else None,
        availability_status=availability_status,
        details=_limit_details_payload(limit_value, availability, availability_status),
    )


def _get_limit_availability(
    *,
    client: oci.limits.LimitsClient,
    service_name: str,
    service_label: str,
    limit_value: Any,
    tenancy_id: str,
    errors: list[dict[str, Any]],
    write_lock: Lock | None,
) -> tuple[Any | None, str]:
    """Fetch usage and available values for a limit when the API supports it."""
    request = {
        "service_name": service_name,
        "limit_name": getattr(limit_value, "name", None),
        "compartment_id": tenancy_id,
    }
    availability_domain = getattr(limit_value, "availability_domain", None)
    if availability_domain:
        request["availability_domain"] = availability_domain

    started_at = datetime.now(timezone.utc)
    try:
        response = client.get_resource_availability(**request)
    except Exception as error:  # noqa: BLE001
        status = getattr(error, "status", None)
        if status in {400, 404}:
            return None, "Availability unsupported"

        _record_error(
            errors,
            service=f"Limits:{service_label}",
            region="home-region",
            compartment=None,
            error=error,
            write_lock=write_lock,
        )
        return None, "Error"
    return response.data, "Available"


def _collect_service_limits(
    config: dict[str, Any],
    region_name: str,
    tenancy_id: str,
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
    parallelism: int,
) -> list[dict[str, Any]]:
    """Collect tenancy-wide service limits, usage, and availability."""
    client = oci.limits.LimitsClient(_build_region_config(config, region_name))
    try:
        service_response = _sdk_call(
            phase="limits",
            service="Limits",
            operation="list_services",
            region=region_name,
            compartment="Tenancy",
            logs=logs,
            callback=callback,
            call=client.list_services,
            paginate=True,
            write_lock=write_lock,
            emit_activity=False,
            compartment_id=tenancy_id,
        )
    except Exception as error:  # noqa: BLE001
        _record_error(
            errors,
            service="Limits",
            region=region_name,
            compartment=None,
            error=error,
            write_lock=write_lock,
        )
        return []

    service_items = list(service_response.data or [])
    worker_count = min(_coerce_limits_parallelism(parallelism), len(service_items) or 1)

    def _collect_for_service(service_item: Any) -> list[dict[str, Any]]:
        local_client = oci.limits.LimitsClient(_build_region_config(config, region_name))
        service_name = _stringify(getattr(service_item, "name", None))
        service_label = _stringify(getattr(service_item, "description", None), service_name)
        try:
            limit_response = _sdk_call(
                phase="limits",
                service=f"Limits:{service_label}",
                operation="list_limit_values",
                region=region_name,
                compartment="Tenancy",
                logs=logs,
                callback=callback,
                call=local_client.list_limit_values,
                paginate=True,
                write_lock=write_lock,
                emit_activity=False,
                compartment_id=tenancy_id,
                service_name=service_name,
            )
        except Exception as error:  # noqa: BLE001
            _record_error(
                errors,
                service=f"Limits:{service_label}",
                region=region_name,
                compartment=None,
                error=error,
                write_lock=write_lock,
            )
            return []

        service_rows: list[dict[str, Any]] = []
        for limit_value in limit_response.data or []:
            availability = None
            availability_status = "Availability unsupported"
            try:
                availability, availability_status = _get_limit_availability(
                    client=local_client,
                    service_name=service_name,
                    service_label=service_label,
                    limit_value=limit_value,
                    tenancy_id=tenancy_id,
                    errors=errors,
                    write_lock=write_lock,
                )
            except Exception:
                availability = None
                availability_status = "Error"

            service_rows.append(
                asdict(
                    _build_limit_record(
                        region_name=region_name,
                        service_name=service_name,
                        service_label=service_label,
                        limit_value=limit_value,
                        availability=availability,
                        availability_status=availability_status,
                    )
                )
            )
        return service_rows

    records: list[dict[str, Any]] = []
    if worker_count == 1:
        for service_item in service_items:
            records.extend(_collect_for_service(service_item))
    else:
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="oci-limits") as executor:
            futures = [executor.submit(_collect_for_service, service_item) for service_item in service_items]
            for future in as_completed(futures):
                records.extend(future.result())

    records.sort(
        key=lambda item: (
            _resource_field(item, "region").lower(),
            _resource_field(item, "service_label").lower(),
            _resource_field(item, "limit_name").lower(),
            _resource_field(item, "scope_type"),
            _resource_field(item, "availability_domain", "").lower(),
        )
    )
    return records


def _collect_region(
    *,
    base_config: dict[str, Any],
    region_name: str,
    compartments: list[CompartmentRecord],
    tenancy_id: str,
    errors: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    callback: ProgressCallback | None,
    write_lock: Lock | None,
    collection_mode: str,
    deep_service_parallelism: int,
) -> list[dict[str, Any]]:
    """Collect one region and emit a region-complete progress event."""
    region_config = _build_region_config(base_config, region_name)
    normalized_mode = normalize_collection_mode(collection_mode)
    deep_service_parallelism = _coerce_deep_service_parallelism(deep_service_parallelism)
    _log_local_operation(
        logs=logs,
        callback=callback,
        phase="inventory",
        service="Region",
        operation="start_region_collection",
        region=region_name,
        compartment="Tenancy",
        message=f"Starting regional inventory sweep in {normalized_mode} mode.",
        request={
            "region": region_name,
            "compartment_count": len(compartments),
            "collection_mode": normalized_mode,
            "deep_service_parallelism": deep_service_parallelism,
        },
        write_lock=write_lock,
    )

    region_resource_index: dict[str, dict[str, Any]] = {}
    _merge_resource_records(
        region_resource_index,
        _collect_resource_search(region_config, region_name, compartments, errors, logs, callback, write_lock),
    )

    if normalized_mode == "deep":
        deep_collectors = [
            lambda: _collect_instances(region_config, region_name, compartments, errors, logs, callback, write_lock),
            lambda: _collect_network(region_config, region_name, compartments, errors, logs, callback, write_lock),
            lambda: _collect_storage(region_config, region_name, compartments, tenancy_id, errors, logs, callback, write_lock),
            lambda: _collect_database(region_config, region_name, compartments, errors, logs, callback, write_lock),
            lambda: _collect_load_balancers(region_config, region_name, compartments, errors, logs, callback, write_lock),
        ]
        worker_count = min(deep_service_parallelism, len(deep_collectors))
        if worker_count == 1:
            for collector in deep_collectors:
                _merge_resource_records(region_resource_index, collector())
        else:
            with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix=f"oci-deep-{region_name}") as executor:
                futures = [executor.submit(collector) for collector in deep_collectors]
                for future in as_completed(futures):
                    _merge_resource_records(region_resource_index, future.result())

    region_payload = list(region_resource_index.values())
    _emit(
        callback,
        {
            "type": "region_complete",
            "region": region_name,
            "resources": region_payload,
            "resource_count": len(region_payload),
            "errors": _snapshot_errors(errors, write_lock),
        },
    )
    _log_local_operation(
        logs=logs,
        callback=callback,
        phase="inventory",
        service="Region",
        operation="finish_region_collection",
        region=region_name,
        compartment="Tenancy",
        message="Finished regional inventory sweep.",
        request={
            "region": region_name,
            "collection_mode": normalized_mode,
            "deep_service_parallelism": deep_service_parallelism,
        },
        response_item_count=len(region_payload),
        write_lock=write_lock,
    )
    return region_payload


def collect_tenancy_report(
    config_path: str = DEFAULT_OCI_CONFIG_PATH,
    profile_name: str = DEFAULT_OCI_PROFILE,
    progress_callback: ProgressCallback | None = None,
    parallelism: int = DEFAULT_PARALLELISM,
    deep_service_parallelism: int = DEFAULT_DEEP_SERVICE_PARALLELISM,
    collection_mode: str = DEFAULT_COLLECTION_MODE,
) -> dict[str, Any]:
    """Build a tenancy-wide report across subscribed regions and compartments."""
    operation_logs: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    write_lock = Lock()
    parallelism = max(1, int(parallelism))
    deep_service_parallelism = _coerce_deep_service_parallelism(deep_service_parallelism)
    collection_mode = normalize_collection_mode(collection_mode)

    config, resolved_path = _load_config(config_path=config_path, profile_name=profile_name)
    config_payload = {
        "config_path": resolved_path,
        "profile_name": profile_name,
    }
    _log_local_operation(
        logs=operation_logs,
        callback=progress_callback,
        phase="local",
        service="Config",
        operation="load_oci_config",
        region="local",
        compartment="local",
        message="Loaded OCI CLI configuration.",
        request=config_payload,
        write_lock=write_lock,
    )
    _emit(progress_callback, {"type": "config_loaded", "config": config_payload})

    identity_client = oci.identity.IdentityClient(config)
    tenancy_id = config["tenancy"]
    home_region = config.get("region", "home-region")
    tenancy = _sdk_call(
        phase="discovery",
        service="Identity",
        operation="get_tenancy",
        region=home_region,
        compartment="Tenancy",
        logs=operation_logs,
        callback=progress_callback,
        call=identity_client.get_tenancy,
        paginate=False,
        write_lock=write_lock,
        tenancy_id=tenancy_id,
    ).data
    tenancy_payload = {
        "id": tenancy.id,
        "name": getattr(tenancy, "name", tenancy.id),
        "description": getattr(tenancy, "description", None),
        "home_region_key": getattr(tenancy, "home_region_key", None),
    }
    _emit(progress_callback, {"type": "tenancy_loaded", "tenancy": tenancy_payload})

    region_subscriptions = _sdk_call(
        phase="discovery",
        service="Identity",
        operation="list_region_subscriptions",
        region=home_region,
        compartment="Tenancy",
        logs=operation_logs,
        callback=progress_callback,
        call=identity_client.list_region_subscriptions,
        paginate=False,
        write_lock=write_lock,
        tenancy_id=tenancy_id,
    ).data
    ready_regions = sorted(
        subscription.region_name
        for subscription in region_subscriptions
        if getattr(subscription, "status", "READY") == "READY"
    )
    compartments = _build_compartments(
        identity_client=identity_client,
        tenancy=tenancy,
        logs=operation_logs,
        callback=progress_callback,
        region_name=home_region,
        write_lock=write_lock,
    )
    compartments_payload = [asdict(item) for item in compartments]
    _emit(
        progress_callback,
        {
            "type": "discovery_complete",
            "regions": ready_regions,
            "compartments": compartments_payload,
            "estimated_operation_count": _estimate_operation_total_for_mode(
                len(ready_regions), len(compartments), collection_mode
            ),
            "parallelism": parallelism,
            "deep_service_parallelism": deep_service_parallelism,
            "collection_mode": collection_mode,
        },
    )

    resources: list[dict[str, Any]] = []
    if parallelism == 1 or len(ready_regions) <= 1:
        for region_name in ready_regions:
            resources.extend(
                _collect_region(
                    base_config=config,
                    region_name=region_name,
                    compartments=compartments,
                    tenancy_id=tenancy_id,
                    errors=errors,
                    logs=operation_logs,
                    callback=progress_callback,
                    write_lock=write_lock,
                    deep_service_parallelism=deep_service_parallelism,
                    collection_mode=collection_mode,
                )
            )
    else:
        worker_count = min(parallelism, len(ready_regions))
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="oci-region") as executor:
            futures = {
                executor.submit(
                    _collect_region,
                    base_config=config,
                    region_name=region_name,
                    compartments=compartments,
                    tenancy_id=tenancy_id,
                    errors=errors,
                    logs=operation_logs,
                    callback=progress_callback,
                    write_lock=write_lock,
                    deep_service_parallelism=deep_service_parallelism,
                    collection_mode=collection_mode,
                ): region_name
                for region_name in ready_regions
            }
            for future in as_completed(futures):
                resources.extend(future.result())

    resources.sort(
        key=lambda item: (
            _resource_field(item, "resource_type"),
            _resource_field(item, "region"),
            _resource_field(item, "compartment_name").lower(),
            _resource_field(item, "name").lower(),
        )
    )
    resources = [item for item in resources if not _is_excluded_resource_state(item.get("state"))]
    limits: list[dict[str, Any]] = []
    if parallelism == 1 or len(ready_regions) <= 1:
        for region_name in ready_regions:
            limits.extend(
                _collect_service_limits(
                    config=config,
                    region_name=region_name,
                    tenancy_id=tenancy_id,
                    errors=errors,
                    logs=operation_logs,
                    callback=progress_callback,
                    write_lock=write_lock,
                    parallelism=parallelism,
                )
            )
    else:
        worker_count = min(parallelism, len(ready_regions))
        with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="oci-limits-region") as executor:
            futures = [
                executor.submit(
                    _collect_service_limits,
                    config,
                    region_name,
                    tenancy_id,
                    errors,
                    operation_logs,
                    progress_callback,
                    write_lock,
                    parallelism,
                )
                for region_name in ready_regions
            ]
            for future in as_completed(futures):
                limits.extend(future.result())

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "config": config_payload,
        "tenancy": tenancy_payload,
        "compartments": compartments_payload,
        "regions": ready_regions,
        "summary": summarize_resources(resources),
        "resources": resources,
        "limits": limits,
        "limits_summary": summarize_limits(limits),
        "errors": _snapshot_errors(errors, write_lock),
        "operation_logs": operation_logs,
        "collection_options": {
            "parallelism": parallelism,
            "deep_service_parallelism": deep_service_parallelism,
            "collection_mode": collection_mode,
        },
    }
