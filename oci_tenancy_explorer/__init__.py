"""OCI tenancy explorer package."""

__version__ = "0.1.1"

DEFAULT_OCI_CONFIG_PATH = "~/.oci/config"
DEFAULT_OCI_PROFILE = "DEFAULT"
DEFAULT_PARALLELISM = 4
DEFAULT_DEEP_SERVICE_PARALLELISM = 4
DEFAULT_COLLECTION_MODE = "search"


def collect_tenancy_report(*args, **kwargs):
    from .inventory import collect_tenancy_report as _collect_tenancy_report

    return _collect_tenancy_report(*args, **kwargs)

__all__ = [
    "DEFAULT_COLLECTION_MODE",
    "DEFAULT_DEEP_SERVICE_PARALLELISM",
    "DEFAULT_OCI_CONFIG_PATH",
    "DEFAULT_OCI_PROFILE",
    "DEFAULT_PARALLELISM",
    "__version__",
    "collect_tenancy_report",
]
