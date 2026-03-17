# Architecture

## Overview

OCI Tenancy Explorer is a Streamlit application that builds tenancy inventory reports from the OCI Python SDK and stores completed collections on local disk.

The system has two collection strategies:

- `search`: fast mode using OCI Resource Search structured queries across subscribed regions
- `deep`: search mode plus slower service-specific SDK collectors for compute, network, storage, database, and load balancers

## Main components

- `app.py`
  - Streamlit UI
  - basic sign-in gate
  - collection controls, theme toggle, saved collection selection
  - JSON, Excel, and PDF exports
- `oci_tenancy_explorer/inventory.py`
  - OCI SDK integration
  - region collection orchestration
  - operation logging and progress callbacks
- `oci_tenancy_explorer/job_manager.py`
  - background job execution
  - in-memory job state
  - partial report updates while collection is running
- `oci_tenancy_explorer/storage.py`
  - local snapshot persistence
  - retention policy for the newest 5 completed collections
- `oci_tenancy_explorer/auth.py`
  - resolves credentials from environment or local file
  - generates a random local password when no password is configured
  - verifies the basic sign-in used by the UI
- `generate_report.py`
  - CLI report generation without the Streamlit UI

## Runtime flow

1. User opens the Streamlit UI.
2. `auth.py` resolves the explorer credentials from environment variables or `report-output/auth/basic_auth.json`.
3. User signs in through the Streamlit login form.
4. UI loads saved collections from `report-output/collections`.
5. User either:
   - views an existing saved collection, or
   - starts a new background collection
6. `job_manager.py` launches the collection in a background thread.
7. `inventory.py` discovers tenancy metadata, subscribed regions, and compartments.
8. Each region is collected using:
   - OCI Resource Search in `search` mode
   - Resource Search plus service-specific SDK calls in `deep` mode
9. Progress events and operation logs are streamed back to the UI.
10. Completed reports are persisted to disk and trimmed to the latest 5 snapshots.

## Data model

### Report

A report contains:

- tenancy metadata
- compartment list
- subscribed region list
- normalized resource list
- summary counts
- collection errors
- operation logs
- collection options such as `parallelism` and `collection_mode`

### Snapshot

Each saved snapshot wraps a report with:

- `snapshot_id`
- `saved_at`
- `job_id`
- `report`

## Concurrency model

- Collection runs in a background thread from `job_manager.py`.
- Region collection can run in parallel with a configurable worker count.
- Shared job state is protected with locks.
- The UI polls the active job via query-param-based state and page refresh.

## Export model

The UI supports:

- selected resource export as JSON, Excel, or PDF
- filtered resource export as JSON, Excel, or PDF
- displayed report export as JSON, Excel, or PDF
- activity log export as JSON

## UML diagram

The UML component diagram source is in:

- [oci_tenancy_explorer_component.puml](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/docs/uml/oci_tenancy_explorer_component.puml)

## Notes

- Fast mode should be the default for large tenancies because it drastically reduces the number of SDK calls.
- Deep mode is best used selectively when richer service-specific details are worth the longer runtime.
