"""Geocoding and Leaflet rendering helpers for the Streamlit UI."""

from __future__ import annotations

import html
import json
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from typing import Any

import streamlit as st

from .database import get_all_records, save_coordinates as _save_coordinates

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_USER_AGENT = "TerraLens/1.0 (land-records GIS integration)"


def geocode_location(village: str, tehsil: str, district: str) -> dict[str, Any] | None:
    """Resolve an Indian village address with OpenStreetMap Nominatim.

    Returns ``{"lat": float, "lng": float, "display_name": str}``, or None
    when Nominatim has no result or is temporarily unavailable.
    """
    parts = [value.strip() for value in (village, tehsil, district) if value and value.strip()]
    if not parts:
        return None
    query = ", ".join(parts + ["India"])
    url = f"{NOMINATIM_URL}?{urllib.parse.urlencode({'q': query, 'format': 'jsonv2', 'limit': 1})}"
    request = urllib.request.Request(url, headers={"User-Agent": NOMINATIM_USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            results = json.load(response)
    except (OSError, ValueError):
        return None
    if not results:
        return None
    try:
        return {
            "lat": float(results[0]["lat"]),
            "lng": float(results[0]["lon"]),
            "display_name": results[0].get("display_name", query),
        }
    except (KeyError, TypeError, ValueError):
        return None


def save_coordinates(record_id: int, lat: float, lng: float) -> bool:
    """Save validated coordinates for an existing record."""
    if not -90 <= lat <= 90 or not -180 <= lng <= 180:
        raise ValueError("Coordinates are outside valid latitude/longitude ranges")
    return _save_coordinates(record_id, lat, lng)


def _value(record: Mapping[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        if key in record:
            return record[key]
    return default


def auto_geotag_record(record: Mapping[str, Any]) -> bool:
    """Geocode a saved record and persist its coordinates."""
    record_id = _value(record, "id", "record_id", default=None)
    if record_id is None:
        return False
    result = geocode_location(
        str(_value(record, "village")),
        str(_value(record, "tehsil")),
        str(_value(record, "district")),
    )
    if result is None:
        return False
    return save_coordinates(int(record_id), result["lat"], result["lng"])


def _popup(record: Mapping[str, Any]) -> str:
    details = {
        "id": _value(record, "id", "record_id"),
        "owner": _value(record, "owner", "owner_name"),
        "village": _value(record, "village"),
        "status": _value(record, "status", default="pending"),
    }
    rows = "".join(
        f"<strong>{html.escape(str(label).title())}:</strong> {html.escape(str(value))}<br>"
        for label, value in details.items()
    )
    return rows.replace("\\", "\\\\").replace("'", "\\'")


def render_map(records: Sequence[Mapping[str, Any]]) -> str:
    """Render geotagged records as a Leaflet map inside Streamlit."""
    markers: list[dict[str, Any]] = []
    colors = {"verified": "green", "pending": "orange", "rejected": "red"}
    for record in records:
        latitude = _value(record, "latitude", "lat", default=None)
        longitude = _value(record, "longitude", "lng", "lon", default=None)
        if latitude is None or longitude is None:
            continue
        try:
            lat, lng = float(latitude), float(longitude)
        except (TypeError, ValueError):
            continue
        status = str(_value(record, "status", default="pending")).lower()
        markers.append({"lat": lat, "lng": lng, "color": colors.get(status, "orange"), "popup": _popup(record)})

    marker_json = json.dumps(markers).replace("</", "<\\/")
    center = markers[0] if markers else {"lat": 22.9734, "lng": 78.6569}
    return f"""<!doctype html>
<html><head>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<style>html, body, #map {{ height: 100%; margin: 0; }} </style>
</head><body><div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const markers = {marker_json};
const map = L.map('map').setView([{center['lat']}, {center['lng']}], markers.length ? 6 : 5);
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
  maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'
}}).addTo(map);
markers.forEach(item => L.circleMarker([item.lat, item.lng], {{
  radius: 8, color: item.color, fillColor: item.color, fillOpacity: 0.8
}}).bindPopup(item.popup).addTo(map));
if (markers.length > 1) map.fitBounds(markers.map(item => [item.lat, item.lng]), {{padding: [20, 20]}});
</script></body></html>"""


def render_records_map(limit: int = 1000) -> None:
    """Fetch, filter, and inject all geotagged records into Streamlit."""
    records = [record for record in get_all_records(limit=limit) if record.get("latitude") is not None]
    st.components.v1.html(render_map(records), height=520)
