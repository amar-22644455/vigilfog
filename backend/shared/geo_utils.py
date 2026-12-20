"""Geohash6 spatial indexing, exponential time-decay, and route-segment fog scoring."""

from __future__ import annotations

import math
import time
from typing import Any

import pygeohash as pgh

HALF_LIFE_MINUTES = 90.0
DECAY_LAMBDA = math.log(2.0) / HALF_LIFE_MINUTES

CONFIDENCE_COLORS = {
    "NO_RECENT_REPORTS": "#2563EB",
    "LOW": "#FEF08A",
    "MEDIUM": "#F59E0B",
    "HIGH": "#EF4444",
    "CRITICAL": "#991B1B",
    "CLEAR": "#10B981",
}


def confidence_style(report_count: int, fog_score: float) -> tuple[str, str]:
    """Return the shared confidence color/label for a recent report count and fog score."""
    if float(fog_score) < 0.35:
        return CONFIDENCE_COLORS["CLEAR"], "Clear"
    count = max(0, int(report_count))
    if count == 0:
        return CONFIDENCE_COLORS["NO_RECENT_REPORTS"], "No Recent Reports"
    if count == 1:
        return CONFIDENCE_COLORS["LOW"], "Low Confidence"
    if count == 2:
        return CONFIDENCE_COLORS["MEDIUM"], "Medium Confidence"
    if count <= 4:
        return CONFIDENCE_COLORS["HIGH"], "High Confidence"
    return CONFIDENCE_COLORS["CRITICAL"], "Critical Consensus"


def encode_geohash6(lat: float, lng: float) -> str:
    """Encode WGS84 coordinates into a precision-6 Geohash (~1.2km x 0.6km)."""
    return str(pgh.encode(float(lat), float(lng), precision=6))


def geohash_with_neighbors(gh6: str) -> list[str]:
    """Return the center geohash6 plus its 8 immediate neighbors for highway-width coverage."""
    neighbors = pgh.get_neighbors(gh6)
    seen: dict[str, None] = {gh6: None}
    for n in neighbors:
        seen[str(n)] = None
    return list(seen.keys())


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two [lat, lng] points."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def sample_polyline_geohashes(coords: list[list[float]], step_km: float = 0.8) -> list[str]:
    """Sample consecutive [lat, lng] polyline segments into unique geohash6 cells."""
    if not coords:
        return []

    cells: dict[str, None] = {}
    for idx, pt in enumerate(coords):
        lat1, lng1 = float(pt[0]), float(pt[1])
        cells[encode_geohash6(lat1, lng1)] = None
        if idx + 1 < len(coords):
            lat2, lng2 = float(coords[idx + 1][0]), float(coords[idx + 1][1])
            dist = haversine_km(lat1, lng1, lat2, lng2)
            steps = max(1, int(math.ceil(dist / max(0.1, step_km))))
            for s in range(1, steps):
                frac = s / float(steps)
                lat_i = lat1 + (lat2 - lat1) * frac
                lng_i = lng1 + (lng2 - lng1) * frac
                cells[encode_geohash6(lat_i, lng_i)] = None
    return list(cells.keys())


def expand_geohashes_with_neighbors(geohashes: list[str]) -> list[str]:
    """Expand a list of geohash6 cells to include all unique 8-connected neighbors."""
    expanded: dict[str, None] = {}
    for gh in geohashes:
        for cell in geohash_with_neighbors(gh):
            expanded[cell] = None
    return list(expanded.keys())


def compute_decay_weight(
    delta_t_minutes: float,
    half_life_minutes: float = HALF_LIFE_MINUTES,
) -> float:
    """Compute exponential time-decay weight w = exp(-ln(2)/T_half * dt)."""
    dt = max(0.0, float(delta_t_minutes))
    lam = math.log(2.0) / max(1e-6, float(half_life_minutes))
    return math.exp(-lam * dt)


def fog_score_to_visibility(fog_score: float) -> int:
    """Convert fog_score [0, 1] to visibility in meters [20, 1000]."""
    score = max(0.0, min(1.0, float(fog_score)))
    return int(max(20, min(1000, round(1000.0 * math.exp(-3.8 * score)))))


def fog_score_to_severity(fog_score: float) -> str:
    """Classify severity tier from aggregated fog score."""
    if fog_score >= 0.65:
        return "HAZARDOUS"
    if fog_score >= 0.35:
        return "MODERATE"
    return "CLEAR"


def aggregate_cell_fog(reports: list[dict[str, Any]], eval_epoch: float) -> dict[str, Any] | None:
    """
    Aggregate active reports in a Geohash6 cell using exponential time-decay.

    Items with eval_epoch > expires_at are excluded (DynamoDB TTL semantics).
    """
    weighted_sum = 0.0
    weight_total = 0.0
    active_count = 0
    recent_report_ids: set[str] = set()
    latest_created = 0.0

    for index, item in enumerate(reports):
        expires_at = float(item.get("expires_at", 0))
        if expires_at and eval_epoch > expires_at:
            continue
        created_epoch = float(item.get("created_epoch", eval_epoch))
        if created_epoch > eval_epoch:
            # Report created at "now"; treat future offset evaluation from creation
            delta_min = 0.0
        else:
            delta_min = (eval_epoch - created_epoch) / 60.0

        score = float(item.get("fog_score", 0.0))
        w = compute_decay_weight(delta_min)
        weighted_sum += w * score
        weight_total += w
        active_count += 1
        if created_epoch > latest_created:
            latest_created = created_epoch
        age_seconds = eval_epoch - created_epoch
        if 0 <= age_seconds <= 3600:
            report_id = str(item.get("report_id") or item.get("SK") or f"row-{index}")
            recent_report_ids.add(report_id)

    if active_count == 0 or weight_total <= 0.0:
        return None

    agg_score = max(0.0, min(1.0, weighted_sum / weight_total))
    report_count = len(recent_report_ids)
    segment_color, confidence_label = confidence_style(report_count, agg_score)
    return {
        "fog_score": round(agg_score, 4),
        "visibility_meters": fog_score_to_visibility(agg_score),
        "severity": fog_score_to_severity(agg_score),
        "report_count": report_count,
        "segment_color": segment_color,
        "confidence_label": confidence_label,
        "latest_created_epoch": latest_created,
    }


def _lookup_point_fog(
    lat: float,
    lng: float,
    cell_scores: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Find fog status for a point, checking its exact cell first then its 8 neighbors."""
    center = encode_geohash6(lat, lng)
    if center in cell_scores:
        return cell_scores[center]

    best_neighbor: dict[str, Any] | None = None
    for n in pgh.get_neighbors(center):
        info = cell_scores.get(str(n))
        if info is not None:
            if best_neighbor is None or info["fog_score"] > best_neighbor["fog_score"]:
                best_neighbor = info
    return best_neighbor


def score_route_segments(
    route: dict[str, Any],
    cell_scores: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """
    Intersect a route polyline with active Geohash6 fog cells, compute segmented colors,
    and calculate Fog-Adjusted ETA & Safe Speed.
    """
    coords: list[list[float]] = route.get("coords", [])
    distance_km = float(route.get("distance_km", 0.0))
    normal_eta_min = float(route.get("normal_eta_min", 0.0))

    if not coords or len(coords) < 2:
        return {
            **route,
            "fog_adjusted_eta_min": round(normal_eta_min, 1),
            "eta_penalty_min": 0.0,
            "min_visibility_m": 1000,
            "max_fog_score": 0.0,
            "avg_fog_score": 0.0,
            "safe_speed_kmh": 70,
            "hazard_pocket_count": 0,
            "moderate_pocket_count": 0,
            "geohash_count": 0,
            "matched_geohashes": [],
            "report_count": 0,
            "segments": [],
        }

    # Subdivide long polyline edges into <= 1.2km micro-edges so localized fog pockets
    # render accurately on the road even when corridors have sparse vertices.
    dense_coords: list[list[float]] = [list(coords[0])]
    for i in range(len(coords) - 1):
        lat1, lng1 = float(coords[i][0]), float(coords[i][1])
        lat2, lng2 = float(coords[i + 1][0]), float(coords[i + 1][1])
        seg_dist = haversine_km(lat1, lng1, lat2, lng2)
        sub_steps = max(1, int(math.ceil(seg_dist / 1.2)))
        for s in range(1, sub_steps + 1):
            frac = s / float(sub_steps)
            dense_coords.append([
                round(lat1 + (lat2 - lat1) * frac, 6),
                round(lng1 + (lng2 - lng1) * frac, 6),
            ])

    edge_lengths: list[float] = []
    total_geo_km = 0.0
    for i in range(len(dense_coords) - 1):
        d = haversine_km(
            dense_coords[i][0], dense_coords[i][1],
            dense_coords[i + 1][0], dense_coords[i + 1][1],
        )
        edge_lengths.append(d)
        total_geo_km += d

    if distance_km <= 0.0:
        distance_km = round(total_geo_km, 1)
    if normal_eta_min <= 0.0:
        normal_eta_min = round((distance_km / 65.0) * 60.0, 1)

    normal_speed_kmh = distance_km / max(0.1, normal_eta_min / 60.0)

    sampled_cells = sample_polyline_geohashes(dense_coords)
    expanded_cells = expand_geohashes_with_neighbors(sampled_cells)
    import logging
    logging.getLogger("vigilfog.route_analyzer").info(
        "Route geohash coverage",
        extra={"route_id": route.get("route_id"), "sampled_geohashes": sampled_cells,
               "sampled_with_neighbors": expanded_cells,
               "matched_rows": sorted(set(expanded_cells) & set(cell_scores))},
    )
    matched_geohashes: list[str] = []
    hazard_cells: set[str] = set()
    moderate_cells: set[str] = set()

    for gh in expanded_cells:
        if gh in cell_scores:
            matched_geohashes.append(gh)
            sev = cell_scores[gh]["severity"]
            if sev == "HAZARDOUS":
                hazard_cells.add(gh)
            elif sev == "MODERATE":
                moderate_cells.add(gh)

    segments: list[dict[str, Any]] = []
    fog_eta_total = 0.0
    weighted_fog_sum = 0.0
    min_vis = 1000
    max_fog = 0.0

    for i in range(len(dense_coords) - 1):
        p1 = dense_coords[i]
        p2 = dense_coords[i + 1]
        mid_lat = (p1[0] + p2[0]) / 2.0
        mid_lng = (p1[1] + p2[1]) / 2.0

        center_cell = encode_geohash6(mid_lat, mid_lng)
        cell_info = _lookup_point_fog(mid_lat, mid_lng, cell_scores)
        matched_cell = center_cell if center_cell in cell_scores else None
        if matched_cell is None and cell_info is not None:
            matched_cell = next((str(n) for n in pgh.get_neighbors(center_cell) if str(n) in cell_scores and cell_scores[str(n)] is cell_info), None)
        if cell_info is None:
            seg_score = 0.0
            seg_vis = 1000
            sev_key = "DEFAULT_CLEAR"
            report_count = 0
            color, confidence_label = confidence_style(report_count, 0.35)
        else:
            seg_score = float(cell_info["fog_score"])
            seg_vis = int(cell_info["visibility_meters"])
            sev_key = str(cell_info["severity"])
            report_count = int(cell_info.get("report_count", 0))
            color, confidence_label = confidence_style(report_count, seg_score)
            min_vis = min(min_vis, seg_vis)
            max_fog = max(max_fog, seg_score)

        segment_length_km = edge_lengths[i] * distance_km / max(1e-6, total_geo_km)
        segment_safe_speed_kmh = normal_speed_kmh * max(0.30, 1.0 - 0.70 * seg_score)
        fog_eta_total += (segment_length_km / max(1e-6, segment_safe_speed_kmh)) * 60.0
        frac_len = edge_lengths[i] / max(1e-6, total_geo_km)
        weighted_fog_sum += seg_score * frac_len

        if (segments and segments[-1]["color"] == color
                and segments[-1]["severity"] == sev_key
                and segments[-1].get("geohash6") == matched_cell):
            segments[-1]["coords"].append(p2)
            segments[-1]["fog_score"] = round(max(segments[-1]["fog_score"], seg_score), 4)
            segments[-1]["visibility_meters"] = min(segments[-1]["visibility_meters"], seg_vis)
            if matched_cell:
                segments[-1]["geohash6"] = matched_cell
        else:
            segments.append({
                "coords": [p1, p2],
                "color": color,
                "severity": sev_key,
                "fog_score": round(seg_score, 4),
                "visibility_meters": seg_vis,
                "geohash6": matched_cell,
                "segment_color": color,
                "color": color,
                "confidence_label": confidence_label,
                "report_count": report_count,
            })

    # If neighbor matched a hazard/moderate cell that wasn't the exact center line cell
    for seg in segments:
        if seg["severity"] == "HAZARDOUS" and not hazard_cells:
            hazard_cells.add("pocket_near_route")
        elif seg["severity"] == "MODERATE" and not moderate_cells:
            moderate_cells.add("moderate_near_route")

    fog_adjusted_eta_min = round(fog_eta_total, 1)
    safe_speed_kmh = int(
        max(15, min(100, round(normal_speed_kmh * max(0.30, 1.0 - 0.70 * max_fog))))
    )
    max_report_count = max((int(seg.get("report_count", 0)) for seg in segments), default=0)

    return {
        "route_id": route.get("route_id", "route_0"),
        "corridor_id": route.get("corridor_id", route.get("route_id", "route_0")),
        "name": route.get("name", "Route"),
        "summary": route.get("summary", ""),
        "distance_km": round(distance_km, 1),
        "normal_eta_min": round(normal_eta_min, 1),
        "fog_adjusted_eta_min": fog_adjusted_eta_min,
        "eta_penalty_min": round(max(0.0, fog_adjusted_eta_min - normal_eta_min), 1),
        "min_visibility_m": min_vis,
        "max_fog_score": round(max_fog, 4),
        "avg_fog_score": round(weighted_fog_sum, 4),
        "safe_speed_kmh": safe_speed_kmh,
        "hazard_pocket_count": len(hazard_cells),
        "moderate_pocket_count": len(moderate_cells),
        "geohash_count": len(sampled_cells),
        "report_count": max_report_count,
        "matched_geohashes": matched_geohashes,
        "coords": dense_coords,
        "segments": segments,
    }


def analyze_route_fog(
    routes: list[dict[str, Any]],
    reports_by_cell: dict[str, list[dict[str, Any]]],
    now_epoch: float | None = None,
    offset_minutes: int = 0,
) -> list[dict[str, Any]]:
    """
    Score all candidate routes against DynamoDB fog reports evaluated at
    now_epoch + offset_minutes * 60, and tag SHORTEST_GOOGLE_DEFAULT vs
    RECOMMENDED_CLEAR_CORRIDOR.
    """
    base_now = float(now_epoch if now_epoch is not None else time.time())
    eval_epoch = base_now + float(offset_minutes) * 60.0

    cell_scores: dict[str, dict[str, Any]] = {}
    for gh6, items in reports_by_cell.items():
        agg = aggregate_cell_fog(items, eval_epoch=eval_epoch)
        if agg is not None:
            cell_scores[gh6] = agg

    scored = [score_route_segments(route, cell_scores) for route in routes]
    if not scored:
        return []

    # Identify shortest/fastest naive route (Google Maps default)
    shortest_idx = min(
        range(len(scored)),
        key=lambda i: (scored[i]["normal_eta_min"], scored[i]["distance_km"]),
    )

    # Identify safest/best route considering visibility & fog-adjusted ETA
    safest_idx = min(
        range(len(scored)),
        key=lambda i: (
            scored[i]["hazard_pocket_count"],
            -scored[i]["min_visibility_m"],
            scored[i]["fog_adjusted_eta_min"],
        ),
    )

    for idx, r in enumerate(scored):
        if idx == safest_idx:
            r["tag"] = "RECOMMENDED_CLEAR_CORRIDOR"
        elif idx == shortest_idx:
            r["tag"] = "SHORTEST_GOOGLE_DEFAULT"
        else:
            r["tag"] = "ALTERNATE_CORRIDOR"

    return scored
