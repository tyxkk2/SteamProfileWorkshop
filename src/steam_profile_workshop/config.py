"""Typed build configuration and validation."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from typing import Any, Literal

from .layouts import canonical_layout_name

FIT_MODES = frozenset({"contain", "cover", "stretch"})
OUTPUT_VARIANTS = frozenset({"standard", "steam", "both"})
_VARIANT_ALIASES = {"patched": "steam"}
SizeStatus = Literal["ok", "warning", "error"]
DEFAULT_TARGET_BYTES = 4_950_000
STEAM_MAX_BYTES = 5_242_880


def _validate_int(value: object, field_name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an integer")
    if value < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}")
    return value


def _validate_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field_name} must be a boolean")
    return value


@dataclass(frozen=True, slots=True)
class BuildConfig:
    """Validated, source-independent settings for one build operation.

    ``preserve_timing=None`` means automatic behavior: preserve GIF timing and
    normalize video input to ``fps``. The media pipeline is responsible for
    resolving that input-dependent choice.
    """

    layout: str = "community-150"
    fps: int = 15
    height: int | None = None
    fit: str = "contain"
    variant: str = "both"
    preserve_timing: bool | None = None
    target_bytes: int = DEFAULT_TARGET_BYTES
    max_bytes: int = STEAM_MAX_BYTES
    aggressive: bool = False
    optimize: bool = True
    force: bool = False
    keep_temp: bool = False

    def __post_init__(self) -> None:
        canonical_layout = canonical_layout_name(self.layout)
        object.__setattr__(self, "layout", canonical_layout)

        fps = _validate_int(self.fps, "fps")
        if fps > 100:
            raise ValueError("fps cannot exceed 100 because GIF timing uses 10ms units")
        if self.height is not None:
            _validate_int(self.height, "height")

        if not isinstance(self.fit, str):
            raise TypeError("fit must be a string")
        if self.fit not in FIT_MODES:
            choices = ", ".join(sorted(FIT_MODES))
            raise ValueError(f"fit must be one of: {choices}")

        if not isinstance(self.variant, str):
            raise TypeError("variant must be a string")
        canonical_variant = _VARIANT_ALIASES.get(self.variant, self.variant)
        if canonical_variant not in OUTPUT_VARIANTS:
            choices = ", ".join(sorted(OUTPUT_VARIANTS))
            raise ValueError(f"variant must be one of: {choices}")
        object.__setattr__(self, "variant", canonical_variant)

        if self.preserve_timing is not None:
            _validate_bool(self.preserve_timing, "preserve_timing")

        target_bytes = _validate_int(self.target_bytes, "target_bytes")
        max_bytes = _validate_int(self.max_bytes, "max_bytes")
        if target_bytes >= max_bytes:
            raise ValueError("target_bytes must be less than max_bytes")
        if max_bytes > STEAM_MAX_BYTES:
            raise ValueError(
                f"max_bytes cannot exceed the supported Steam ceiling of {STEAM_MAX_BYTES}"
            )

        for field_name in ("aggressive", "optimize", "force", "keep_temp"):
            _validate_bool(getattr(self, field_name), field_name)

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> BuildConfig:
        """Construct a config while rejecting unknown keys explicitly."""

        if not isinstance(values, Mapping):
            raise TypeError("configuration must be a mapping")
        known_fields = {item.name for item in fields(cls)}
        unknown_fields = sorted(set(values) - known_fields)
        if unknown_fields:
            unknown = ", ".join(unknown_fields)
            raise ValueError(f"unknown configuration field(s): {unknown}")
        return cls(**dict(values))

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation using canonical values."""

        return asdict(self)

    def classify_size(self, size_bytes: int) -> SizeStatus:
        """Classify one output against the target and exclusive hard limit."""

        size = _validate_int(size_bytes, "size_bytes", minimum=0)
        if size <= self.target_bytes:
            return "ok"
        if size < self.max_bytes:
            return "warning"
        return "error"
