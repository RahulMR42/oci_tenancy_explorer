# OCI Tenancy Explorer

Search and export a live inventory of your Oracle Cloud Infrastructure tenancy using the OCI Python SDK.

The app defaults to the standard OCI CLI conventions:

- Profile: `DEFAULT`
- Config path: `~/.oci/config`

## Features

- Collects tenancy-wide inventory across subscribed OCI regions.
- Walks active compartments, including the tenancy root compartment.
- Includes compute, networking, storage, database, and load balancer resources.
- Defaults to a fast OCI Search based collection mode and supports a deeper per-service SDK mode when needed.
- Supports configurable region-level parallelism to speed up collection.
- Keeps the newest 5 completed collections on local disk under `report-output/collections`.
- Lets you view any saved collection while a new one runs in the background.
- Streams OCI SDK activity into the UI, including request parameters and any response size hints returned by OCI.
- Provides global resource search plus filters for resource type, region, compartment, and lifecycle state.
- Supports JSON, Excel, and PDF export for selected resource details, displayed reports, and filtered resources, plus JSON export for SDK activity logs.
- Includes a light/dark appearance switch in the UI.
- Requires a basic sign-in before opening the explorer. The default username is `oci`.
- Includes a CLI entry point for generating the report without launching the UI.

## Resource coverage

- Compute instances
- VCNs
- Subnets
- Block volumes
- Boot volumes
- Object Storage buckets
- DB systems
- Load balancers

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Start the UI

Preferred:

```bash
./start.sh
```

Direct:

```bash
source .venv/bin/activate
streamlit run app.py
```

`start.sh` checks that `.venv` exists and that `oci`, `pandas`, and `streamlit` are installed before starting Streamlit.
It also prints the active basic-auth username and password source before launch.

## Basic authentication

- Default username: `oci`
- If `OCI_EXPLORER_PASSWORD` is not set, the app generates a random password and stores it in `report-output/auth/basic_auth.json`
- Optional overrides:
  - `OCI_EXPLORER_USERNAME`
  - `OCI_EXPLORER_PASSWORD`
- `./start.sh` prints the current username and either the generated password or the environment-based password source before Streamlit starts

## Documentation

- Architecture: [ARCHITECTURE.md](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/docs/ARCHITECTURE.md)
- UML component diagram: [oci_tenancy_explorer_component.puml](/Users/rahulmr/LocalMaster/GENAI/my_genai/cd_experiments/ocitenancyexplorer/docs/uml/oci_tenancy_explorer_component.puml)

## How the UI behaves during long refreshes

- `Create new collection` launches a background tenancy collection job.
- `Collection mode` lets you choose `Fast search` or `Deep inventory`.
- `Parallel regions` controls how many OCI regions are collected at the same time.
- The last 5 completed collections remain available on local disk.
- If saved collections exist, you can pick one and keep viewing it while a new background run executes.
- If no saved collection exists yet, the UI falls back to the live partial refresh.
- The `Activity` tab shows the OCI SDK operations taking place behind the scenes.
- The selected resource detail panel can export the chosen resource as JSON, Excel, or PDF.
- The `Resources` tab can export the filtered result set as JSON, Excel, or PDF.
- The `Raw JSON` tab can export the displayed report as JSON, Excel, or PDF.
- Request size values are local estimates based on the serialized SDK arguments.
- Response size values are only hints and appear when OCI returns headers such as `content-length`.

## Generate JSON from the CLI

```bash
python generate_report.py --collection-mode search --parallelism 4 --output report-output/oci-tenancy-report.json
```

Optional flags:

- `--config-file /path/to/config`
- `--profile SOME_PROFILE`
- `--collection-mode search|deep`
- `--parallelism 4`
- `--output -` to print the report to stdout

## Notes

- The app uses the OCI Python SDK directly. It does not shell out to the OCI CLI while collecting inventory.
- Fast search mode uses OCI Resource Search structured queries and is best for broad tenancy coverage with fewer calls.
- Deep inventory mode adds slower service-specific SDK calls for richer details and broader non-indexed coverage.
- The report continues when individual OCI API calls fail, and surfaces those failures in the UI and JSON output.
- The inventory is only as complete as the permissions granted to the configured OCI user or instance principal.
- The built-in login is a basic local gate for the Streamlit app, not a replacement for a full identity provider or reverse-proxy auth layer.
