"""AETHER Extension Store & isolated package lifecycle manager."""

from aether.extensions.installer import (
    ExtensionArchiveSecurityError,
    ExtensionInstallError,
    ExtensionIntegrityError,
    compute_file_sha256,
    validate_archive_safety,
)
from aether.extensions.manager import (
    ExtensionManager,
    ExtensionNotFoundError,
    ExtensionPolicyError,
    default_extensions_root,
    default_store_cache_dir,
    validate_remote_source_url,
)
from aether.extensions.models import (
    CatalogEntry,
    CatalogIndex,
    ExtensionManifest,
    ExtensionSourceRecord,
    InstalledExtensionRecord,
    InstallPreview,
    required_install_risk,
)

__all__ = [
    "CatalogEntry",
    "CatalogIndex",
    "ExtensionArchiveSecurityError",
    "ExtensionInstallError",
    "ExtensionIntegrityError",
    "ExtensionManager",
    "ExtensionManifest",
    "ExtensionNotFoundError",
    "ExtensionPolicyError",
    "ExtensionSourceRecord",
    "InstallPreview",
    "InstalledExtensionRecord",
    "compute_file_sha256",
    "default_extensions_root",
    "default_store_cache_dir",
    "required_install_risk",
    "validate_archive_safety",
    "validate_remote_source_url",
]
