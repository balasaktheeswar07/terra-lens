"""Small integration hook for the existing Streamlit upload workflow."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .gis_module import auto_geotag_record


def geotag_after_save(record: Mapping[str, Any]) -> bool:
    """Call after Modules 8/9 persist a land record."""
    return auto_geotag_record(record)
