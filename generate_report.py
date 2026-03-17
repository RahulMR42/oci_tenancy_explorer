from __future__ import annotations

import argparse
import json
from pathlib import Path

from oci_tenancy_explorer import (
    DEFAULT_COLLECTION_MODE,
    DEFAULT_DEEP_SERVICE_PARALLELISM,
    DEFAULT_OCI_CONFIG_PATH,
    DEFAULT_OCI_PROFILE,
    DEFAULT_PARALLELISM,
    collect_tenancy_report,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate an OCI tenancy inventory report as JSON.")
    parser.add_argument("--config-file", default=DEFAULT_OCI_CONFIG_PATH, help="OCI CLI config path.")
    parser.add_argument("--profile", default=DEFAULT_OCI_PROFILE, help="OCI CLI profile name.")
    parser.add_argument(
        "--parallelism",
        default=DEFAULT_PARALLELISM,
        type=int,
        help="Maximum number of regions to collect in parallel.",
    )
    parser.add_argument(
        "--deep-service-parallelism",
        default=DEFAULT_DEEP_SERVICE_PARALLELISM,
        type=int,
        help="Maximum number of deep inventory service collectors to run in parallel within each region.",
    )
    parser.add_argument(
        "--collection-mode",
        default=DEFAULT_COLLECTION_MODE,
        choices=["search", "deep"],
        help="Use fast OCI Search collection or deeper per-service SDK collection.",
    )
    parser.add_argument(
        "--output",
        default="-",
        help="Output path for the JSON report. Use '-' to print to stdout.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = collect_tenancy_report(
        config_path=args.config_file,
        profile_name=args.profile,
        parallelism=args.parallelism,
        deep_service_parallelism=args.deep_service_parallelism,
        collection_mode=args.collection_mode,
    )
    payload = json.dumps(report, indent=2)

    if args.output == "-":
        print(payload)
        return

    output_path = Path(args.output).expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(payload + "\n", encoding="utf-8")
    print(f"Wrote report to {output_path}")


if __name__ == "__main__":
    main()
