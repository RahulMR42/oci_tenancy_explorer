# Architecture

## Overview

OCI Tenancy Explorer is a Streamlit application that collects OCI tenancy inventory through the OCI Python SDK, stores completed snapshots on local disk, and exposes the results through a browser UI with exports and activity inspection.

Current documented application version: `0.1.1`

The application supports two startup paths:

- local bootstrap through `start.sh`
- containerized startup through `Dockerfile`
- Kubernetes deployment through `k8s/`

## Main components

- `app.py`
  - Streamlit UI
  - basic sign-in gate
  - login-page and footer version display
  - theme handling
  - row-level resource detail popup
  - clickable resource-header sorting
  - service-limits browser and popup
  - report, activity, and per-resource exports
- `start.sh`
  - virtualenv creation
  - dependency installation and repair
  - auth bootstrap output
  - local Streamlit startup
- `Dockerfile`
  - container build for a portable runtime
  - exposes Streamlit on port `8501`
  - persists `report-output` through a mounted volume
  - copies a staged repo-local `.oci/` folder into `/root/.oci`
  - sets `OCI_CLI_CONFIG_FILE=/root/.oci/config`
  - accepts optional app auth build args for username and password
  - sets default UI threading env vars for region and deep-service workers
- `k8s/`
  - Deployment, Service, PVC, and Kustomize manifests
  - secret-based OCI config mount into `/root/.oci`
  - secret-based app auth injection
- `oci_tenancy_explorer/inventory.py`
  - OCI SDK integration
  - fast search collector
  - deep inventory collectors
  - tenancy-wide limits collector
  - resource normalization
  - progress and operation log emission
- `oci_tenancy_explorer/job_manager.py`
  - background collection orchestration
  - partial report updates
  - live error capture
- `oci_tenancy_explorer/storage.py`
  - snapshot persistence under `report-output/collections`
  - retention of the newest 5 completed collections
- `oci_tenancy_explorer/auth.py`
  - basic auth bootstrap
  - generated password fallback
  - session token validation
- `oci_tenancy_explorer/__init__.py`
  - package-level app version export
- `oci_tenancy_explorer/presence.py`
  - active-user tracking for the current app process
- `generate_report.py`
  - non-UI report generation entry point

## Runtime flow

1. The user starts the explorer with `./start.sh` or by running the Docker image.
2. The runtime loads explorer credentials from environment variables or `report-output/auth/basic_auth.json`.
3. The login gate shows the current app version before the user signs in.
4. After sign-in, the UI loads saved collections from `report-output/collections`.
5. The user either opens an existing saved snapshot or starts a new background collection.
6. `job_manager.py` launches the collection in a background thread.
7. `inventory.py` resolves tenancy metadata, subscribed regions, and compartments.
8. Region work is distributed according to the configured region parallelism.
9. `search` mode uses OCI Resource Search structured queries for broad indexed coverage.
10. `deep` mode adds service-specific SDK calls for richer detail and can run those collectors concurrently within each region.
11. Progress events, operation logs, and partial errors are streamed back to the UI.
12. Completed reports are saved to disk and older snapshots beyond the latest five are trimmed.

## UI model

- The hero and metrics area summarize the current tenancy view and collection status.
- The login gate shows auth-source details and the running application version.
- Sidebar controls manage auth state, OCI config path, profile, collection mode, and saved snapshot selection.
- The resource browser shows a tabular row layout with:
  - row-level view action
  - active-resource aging
  - filtered resource export
  - full resource export
- Resource detail opens in a popup dialog with:
  - overview fields
  - raw JSON
  - JSON, Excel, and PDF downloads
- The activity tab shows OCI SDK calls, timings, and request or response size hints when available.
- The errors tab preserves partial-failure detail without preventing report use.

## Data model

### Report

A report includes:

- tenancy metadata
- region list
- compartment list
- normalized resource list
- summary counts
- operation logs
- collection errors
- collection options such as `parallelism` and `collection_mode`

### Snapshot

A saved snapshot wraps a report with:

- `snapshot_id`
- `saved_at`
- `job_id`
- `report`

## Concurrency model

- Background collection runs in a dedicated thread.
- Region collection fan-out is configurable.
- Deep mode can also fan out service collectors inside each region.
- Shared job state is guarded by locks in the job manager.
- The UI polls live jobs and can keep showing a saved snapshot while a new run is active.

## Export model

The UI supports:

- individual resource download as JSON, Excel, or PDF
- filtered resource download as Excel or PDF
- full resource inventory download as Excel
- displayed report download as JSON, PDF, or multi-sheet Excel workbook
- activity log download as JSON or Excel

## Deployment notes

### Local

- Recommended entry point: `./start.sh`
- Default OCI config path: `~/.oci/config`
- Default OCI profile: `DEFAULT`

### Docker

- Build from the repo root with `docker build -t oci-tenancy-explorer .`
- Mount OCI config into `/root/.oci`
- Or copy your host `~/.oci` directory into the repo as `./.oci` before `docker build` so the Dockerfile can bake it into the image
- Mount `report-output` into `/app/report-output` if snapshot persistence is required
- Optional container env vars:
  - `OCI_EXPLORER_USERNAME`
  - `OCI_EXPLORER_PASSWORD`
  - `OCI_EXPLORER_REGION_PARALLELISM`
  - `OCI_EXPLORER_DEEP_SERVICE_PARALLELISM`
- Optional build args:
  - `OCI_EXPLORER_APP_USERNAME`
  - `OCI_EXPLORER_APP_PASSWORD`
- Streamlit listens on port `8501`

### Kubernetes

- Base manifests live under [../k8s](../k8s)
- OCI config is mounted from a Kubernetes secret into `/root/.oci`
- App username and password come from a Kubernetes secret
- `report-output` is backed by a PVC

## UML

- Source: [uml/oci_tenancy_explorer_component.puml](uml/oci_tenancy_explorer_component.puml)
- Rendered asset: [uml/oci_tenancy_explorer_component.svg](uml/oci_tenancy_explorer_component.svg)

## Notes

- Fast mode should remain the default for large tenancies.
- Deep mode is intentionally slower because it increases OCI SDK coverage and call volume.
- The explorer uses the OCI Python SDK directly rather than shelling out to the OCI CLI.
