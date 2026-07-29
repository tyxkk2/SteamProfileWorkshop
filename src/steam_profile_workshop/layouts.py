"""Layout geometry for Steam's five-column workshop showcase."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final


def _require_plain_int(value: object, field_name: str) -> int:
    """Return *value* as an int while rejecting booleans and other types."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an integer")
    return value


@dataclass(frozen=True, slots=True)
class SliceSpec:
    """A horizontal crop within a normalized showcase canvas."""

    x: int
    width: int

    def __post_init__(self) -> None:
        x = _require_plain_int(self.x, "x")
        width = _require_plain_int(self.width, "width")
        if x < 0:
            raise ValueError("x must be greater than or equal to zero")
        if width <= 0:
            raise ValueError("width must be greater than zero")

    @property
    def right(self) -> int:
        """Return the exclusive right edge of this crop."""

        return self.x + self.width


@dataclass(frozen=True, slots=True)
class LayoutPreset:
    """Validated crop geometry for one five-item showcase row."""

    name: str
    canvas_width: int
    slices: tuple[SliceSpec, ...]
    experimental: bool = False
    warning: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not self.name:
            raise ValueError("name must not be empty")

        canvas_width = _require_plain_int(self.canvas_width, "canvas_width")
        if canvas_width <= 0:
            raise ValueError("canvas_width must be greater than zero")

        if not isinstance(self.slices, tuple):
            raise TypeError("slices must be a tuple of SliceSpec values")
        if len(self.slices) != 5:
            raise ValueError("a workshop showcase layout must contain five slices")
        if any(not isinstance(item, SliceSpec) for item in self.slices):
            raise TypeError("slices must contain only SliceSpec values")
        if not isinstance(self.experimental, bool):
            raise TypeError("experimental must be a boolean")
        if self.warning is not None:
            if not isinstance(self.warning, str):
                raise TypeError("warning must be a string or None")
            if not self.warning.strip():
                raise ValueError("warning must not be empty")

        previous_right = 0
        for index, item in enumerate(self.slices):
            if item.right > canvas_width:
                raise ValueError(
                    f"slice {index + 1} extends beyond the {canvas_width}px canvas"
                )
            if index and item.x < previous_right:
                raise ValueError("layout slices must be ordered and non-overlapping")
            previous_right = item.right

    @property
    def tile_count(self) -> int:
        """Return the number of output GIFs produced by this layout."""

        return len(self.slices)

    @property
    def content_width(self) -> int:
        """Return the total number of source pixels retained by all crops."""

        return sum(item.width for item in self.slices)


COMMUNITY_150: Final = LayoutPreset(
    name="community-150",
    canvas_width=750,
    slices=tuple(SliceSpec(x=index * 150, width=150) for index in range(5)),
)

EXACT_GAP: Final = LayoutPreset(
    name="exact-gap",
    canvas_width=626,
    slices=tuple(
        SliceSpec(x=x, width=122) for x in (0, 126, 252, 378, 504)
    ),
    experimental=True,
    warning=(
        "The exact-gap layout is experimental and deliberately discards four 4px gaps."
    ),
)

COMPACT_120: Final = LayoutPreset(
    name="compact-120",
    canvas_width=600,
    slices=tuple(SliceSpec(x=index * 120, width=120) for index in range(5)),
    experimental=True,
    warning=(
        "The compact-120 layout is experimental; 120px is not a Valve-documented "
        "native width. Verify scaling, seams, and visitor rendering after upload."
    ),
)

LEGACY_126: Final = LayoutPreset(
    name="legacy-126",
    canvas_width=630,
    slices=tuple(SliceSpec(x=index * 126, width=126) for index in range(5)),
)

_LAYOUTS: Final[Mapping[str, LayoutPreset]] = MappingProxyType(
    {
        preset.name: preset
        for preset in (COMMUNITY_150, COMPACT_120, EXACT_GAP, LEGACY_126)
    }
)

_ALIASES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "community_150": "community-150",
        "simple-150": "community-150",
        "simple_150": "community-150",
        "compact_120": "compact-120",
        "exact_gap": "exact-gap",
        "legacy_126": "legacy-126",
    }
)


def canonical_layout_name(name: str) -> str:
    """Resolve a canonical layout name, accepting documented legacy aliases."""

    if not isinstance(name, str):
        raise TypeError("layout name must be a string")
    normalized = name.strip().lower()
    canonical = _ALIASES.get(normalized, normalized)
    if canonical not in _LAYOUTS:
        choices = ", ".join(_LAYOUTS)
        raise ValueError(f"unknown layout {name!r}; choose one of: {choices}")
    return canonical


def get_layout(name: str) -> LayoutPreset:
    """Return a layout by canonical name or supported alias."""

    return _LAYOUTS[canonical_layout_name(name)]


def list_layouts() -> tuple[LayoutPreset, ...]:
    """Return all canonical layouts in their user-facing display order."""

    return tuple(_LAYOUTS.values())


# CLI-friendly spelling retained as a public alias.
iter_layouts = list_layouts
