"""OSRM multi-route fetcher and Nominatim geocoder with corridors.json offline fallback."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import requests

from backend.shared.geo_utils import haversine_km

CORRIDORS_PATH = Path(__file__).resolve().parent / "corridors.json"
OSRM_BASE_URL = "https://router.project-osrm.org/route/v1/driving"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def load_corridors_data() -> dict[str, Any]:
    """Load preset places and fallback corridors from corridors.json."""
    with CORRIDORS_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def geocode_place(query: str, limit: int = 5) -> list[dict[str, Any]]:
    """
    Resolve a place query using local presets first, then Nominatim (3s timeout)
    with graceful preset fallback.
    """
    q = (query or "").strip()
    data = load_corridors_data()
    places = data.get("places", [])

    if not q:
        return places[:limit]

    q_lower = q.lower()
    preset_matches = [
        p for p in places
        if q_lower in p["label"].lower() or q_lower in p["display_name"].lower()
    ]
    if preset_matches:
        return preset_matches[:limit]

    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={
                "q": q,
                "format": "json",
                "limit": limit,
                "countrycodes": "in",
            },
            headers={"User-Agent": "VigilFog/1.0 (winter-hacks-navigation)"},
            timeout=3.0,
        )
        resp.raise_for_status()
        results = []
        for idx, item in enumerate(resp.json()):
            display = item.get("display_name", q)
            label = display.split(",")[0].strip()
            results.append({
                "id": f"nom_{idx}",
                "label": label,
                "display_name": display,
                "lat": float(item["lat"]),
                "lng": float(item["lon"]),
            })
        if results:
            return results[:limit]
    except Exception:
        pass

    return places[:limit]


def _polyline_length_km(coords: list[list[float]]) -> float:
    total = 0.0
    for i in range(len(coords) - 1):
        total += haversine_km(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1])
    return round(total, 1)


def _adapt_corridor_to_endpoints(
    corridor: dict[str, Any],
    origin: dict[str, Any],
    destination: dict[str, Any],
    route_idx: int,
) -> dict[str, Any]:
    """
    Fit a fallback corridor polyline to the requested origin and destination.
    If endpoints are close to Greater Noida -> Agra, reuse the corridor directly;
    otherwise build a smooth multi-waypoint corridor with realistic offset.
    """
    orig_lat, orig_lng = float(origin["lat"]), float(origin["lng"])
    dest_lat, dest_lng = float(destination["lat"]), float(destination["lng"])
    base_coords = [list(pt) for pt in corridor.get("coords", [])]

    start_dist = haversine_km(orig_lat, orig_lng, base_coords[0][0], base_coords[0][1]) if base_coords else 999
    end_dist = haversine_km(dest_lat, dest_lng, base_coords[-1][0], base_coords[-1][1]) if base_coords else 999

    if base_coords and start_dist < 45.0 and end_dist < 45.0:
        coords = [[orig_lat, orig_lng]] + base_coords[1:-1] + [[dest_lat, dest_lng]]
        dist_km = float(corridor.get("distance_km", _polyline_length_km(coords)))
        eta_min = float(corridor.get("normal_eta_min", round((dist_km / 68.0) * 60.0, 1)))
    else:
        # Synthesize an alternate curved corridor between arbitrary origin & destination
        direct_km = max(5.0, haversine_km(orig_lat, orig_lng, dest_lat, dest_lng))
        detour_factors = [1.14, 1.26, 1.35]
        lateral_offsets = [0.0, 0.14, -0.14]
        factor = detour_factors[route_idx % len(detour_factors)]
        lat_off = lateral_offsets[route_idx % len(lateral_offsets)]

        dlat = dest_lat - orig_lat
        dlng = dest_lng - orig_lng
        norm = max(1e-6, math.hypot(dlat, dlng))
        perp_lat = -dlng / norm
        perp_lng = dlat / norm

        coords = []
        steps = 12
        for s in range(steps + 1):
            t = s / float(steps)
            bell = math.sin(math.pi * t)
            coords.append([
                round(orig_lat + dlat * t + perp_lat * bell * lat_off * norm, 6),
                round(orig_lng + dlng * t + perp_lng * bell * lat_off * norm, 6),
            ])
        dist_km = round(direct_km * factor, 1)
        eta_min = round((dist_km / 62.0) * 60.0, 1)

    return {
        "route_id": f"route_{route_idx}",
        "corridor_id": corridor.get("corridor_id", f"corridor_{route_idx}"),
        "name": corridor.get("name", f"Corridor {route_idx + 1}"),
        "summary": corridor.get("summary", "Fallback corridor"),
        "distance_km": dist_km,
        "normal_eta_min": eta_min,
        "coords": coords,
        "source": "corridors_fallback",
    }


def fetch_routes(origin: dict[str, Any], destination: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Fetch up to 3 driving routes between origin and destination using OSRM
    (3-second timeout), supplementing or falling back to corridors.json so at least
    2 alternate routes are always returned.
    """
    orig_lat, orig_lng = float(origin["lat"]), float(origin["lng"])
    dest_lat, dest_lng = float(destination["lat"]), float(destination["lng"])
    corridors = load_corridors_data().get("corridors", [])

    osrm_routes: list[dict[str, Any]] = []
    try:
        url = f"{OSRM_BASE_URL}/{orig_lng},{orig_lat};{dest_lng},{dest_lat}"
        resp = requests.get(
            url,
            params={
                "alternatives": "3",
                "overview": "full",
                "geometries": "geojson",
            },
            headers={"User-Agent": "VigilFog/1.0"},
            timeout=3.0,
        )
        resp.raise_for_status()
        payload = resp.json()
        for idx, route in enumerate(payload.get("routes", [])[:3]):
            raw_coords = route.get("geometry", {}).get("coordinates", [])
            # GeoJSON is [lng, lat] -> convert to [lat, lng]
            coords = [[float(c[1]), float(c[0])] for c in raw_coords]
            if len(coords) < 2:
                continue
            legs = route.get("legs", [])
            leg_summary = legs[0].get("summary", "") if legs else ""
            if idx == 0:
                name = leg_summary or "Yamuna Expressway (OSRM)"
            elif idx == 1:
                name = leg_summary or "NH-19 Alternate (OSRM)"
            else:
                name = leg_summary or f"Alternate Route {idx + 1}"

            osrm_routes.append({
                "route_id": f"route_{idx}",
                "corridor_id": f"osrm_{idx}" if idx > 0 else "yamuna_expressway",
                "name": name,
                "summary": f"via {leg_summary}" if leg_summary else "OSRM live route",
                "distance_km": round(float(route.get("distance", 0.0)) / 1000.0, 1),
                "normal_eta_min": round(float(route.get("duration", 0.0)) / 60.0, 1),
                "coords": coords,
                "source": "osrm",
            })
    except Exception:
        osrm_routes = []

    if len(osrm_routes) >= 2:
        return osrm_routes

    # Combine OSRM primary (if 1 returned) or full fallback corridors so >= 2 routes exist
    routes: list[dict[str, Any]] = []
    if len(osrm_routes) == 1:
        routes.append(osrm_routes[0])
        for c_idx, corridor in enumerate(corridors):
            if c_idx == 0 and "yamuna" in osrm_routes[0]["name"].lower():
                continue
            routes.append(
                _adapt_corridor_to_endpoints(corridor, origin, destination, len(routes))
            )
            if len(routes) >= 3:
                break
    else:
        for idx, corridor in enumerate(corridors[:3]):
            routes.append(_adapt_corridor_to_endpoints(corridor, origin, destination, idx))

    return routes
