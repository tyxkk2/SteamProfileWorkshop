from __future__ import annotations

import pytest

from steam_profile_workshop.layouts import get_layout, list_layouts
from tests._helpers import LAYOUT_GEOMETRY


@pytest.mark.parametrize("name", tuple(LAYOUT_GEOMETRY))
def test_layout_has_exactly_five_expected_slices(name: str) -> None:
    expected_width, expected_slices = LAYOUT_GEOMETRY[name]

    layout = get_layout(name)

    assert layout.name == name
    assert layout.canvas_width == expected_width
    assert tuple((item.x, item.width) for item in layout.slices) == expected_slices
    assert len(layout.slices) == 5


def test_exact_gap_really_excludes_four_four_pixel_gaps() -> None:
    layout = get_layout("exact-gap")
    covered = {x for item in layout.slices for x in range(item.x, item.x + item.width)}
    expected_gaps = {
        *range(122, 126),
        *range(248, 252),
        *range(374, 378),
        *range(500, 504),
    }

    assert set(range(layout.canvas_width)) - covered == expected_gaps
    assert len(covered) == 5 * 122


@pytest.mark.parametrize(
    ("alias", "canonical"),
    (
        ("simple-150", "community-150"),
        ("simple_150", "community-150"),
        ("compact_120", "compact-120"),
        ("exact_gap", "exact-gap"),
        ("legacy_126", "legacy-126"),
    ),
)
def test_layout_aliases_are_normalized(alias: str, canonical: str) -> None:
    assert get_layout(alias) == get_layout(canonical)


def test_list_layouts_exposes_all_canonical_presets() -> None:
    assert {layout.name for layout in list_layouts()} == set(LAYOUT_GEOMETRY)


def test_experimental_layouts_explain_their_risk() -> None:
    for layout in list_layouts():
        if layout.experimental:
            assert layout.warning
            assert "experimental" in layout.warning.lower()


def test_unknown_layout_is_rejected() -> None:
    with pytest.raises(ValueError, match="layout|preset|unknown"):
        get_layout("not-a-steam-layout")
