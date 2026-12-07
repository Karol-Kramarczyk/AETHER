"""AETHER Stage 10 Plugin System package (manifest validation, isolated runner, explicit acceptance)."""

from aether.plugins.manager import PluginManager, PluginNotFoundError, PluginPolicyError
from aether.plugins.models import (
    ISOLATION_NOTICE,
    PluginFilesystemPermissions,
    PluginManifest,
    PluginPermissions,
    PluginRecord,
    PluginStatus,
    PluginTestCheck,
    PluginTestReport,
    PluginToolManifest,
    PluginToolSummary,
    StaticValidationReport,
    ValidationIssue,
)
from aether.plugins.runner import execute_plugin_tool, run_isolated_tests
from aether.plugins.validator import compute_plugin_sha256, validate_plugin_directory

__all__ = [
    "ISOLATION_NOTICE",
    "PluginFilesystemPermissions",
    "PluginManager",
    "PluginManifest",
    "PluginNotFoundError",
    "PluginPermissions",
    "PluginPolicyError",
    "PluginRecord",
    "PluginStatus",
    "PluginTestCheck",
    "PluginTestReport",
    "PluginToolManifest",
    "PluginToolSummary",
    "StaticValidationReport",
    "ValidationIssue",
    "compute_plugin_sha256",
    "execute_plugin_tool",
    "run_isolated_tests",
    "validate_plugin_directory",
]
