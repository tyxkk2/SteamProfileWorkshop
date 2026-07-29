"""Build Steam Community workshop showcase GIF bundles."""

__version__ = "0.2.0"

from .config import BuildConfig
from .gif_variants import (
    create_patched_copy,
    create_patched_gif,
    validate_gif_pair,
    validate_variant_pair,
)
from .layouts import LayoutPreset, SliceSpec, get_layout, iter_layouts, list_layouts
from .manifest import sha256_file, write_manifest

__all__ = [
    "BuildConfig",
    "LayoutPreset",
    "SliceSpec",
    "__version__",
    "create_patched_copy",
    "create_patched_gif",
    "get_layout",
    "iter_layouts",
    "list_layouts",
    "sha256_file",
    "validate_gif_pair",
    "validate_variant_pair",
    "write_manifest",
]
