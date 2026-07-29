"""Public exception hierarchy for Steam Profile Workshop."""

from __future__ import annotations


class SteamProfileWorkshopError(Exception):
    """Base class for expected, user-facing failures."""


class ConfigurationError(SteamProfileWorkshopError, ValueError):
    """Raised when a build configuration is invalid."""


class MediaProcessingError(SteamProfileWorkshopError):
    """Raised when FFmpeg cannot probe or encode the input."""


class OutputExistsError(SteamProfileWorkshopError, FileExistsError):
    """Raised when an output bundle already exists without ``force``."""


class ValidationError(SteamProfileWorkshopError):
    """Raised when generated files violate the output contract."""


class SizeLimitError(ValidationError):
    """Raised when no encoding attempt fits under the hard size limit."""
