"""Phase 2 unit tests for OpenCV fog scoring, Geohash6 decay, route intersection, and OSRM fallback."""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.shared.fog_scorer import score_fog_image  # noqa: E402
from backend.shared.geo_utils import (  # noqa: E402
    aggregate_cell_fog,
    analyze_route_fog,
    compute_decay_weight,
    encode_geohash6,
    geohash_with_neighbors,
    sample_polyline_geohashes,
)
from backend.shared.route_fetcher import fetch_routes, geocode_place  # noqa: E402

SAMPLE_DIR = PROJECT_ROOT / "sample_images"


def test_opencv_fog_scoring_monotonic_and_thresholds() -> None:
    clear_res = score_fog_image((SAMPLE_DIR / "clear_road.jpg").read_bytes())
    mod_res = score_fog_image((SAMPLE_DIR / "moderate_fog.jpg").read_bytes())
    dense_res = score_fog_image((SAMPLE_DIR / "dense_fog.jpg").read_bytes())

    assert clear_res["severity"] == "CLEAR"
    assert clear_res["visibility_meters"] > 800

    assert mod_res["severity"] == "MODERATE"
    assert 80 <= mod_res["visibility_meters"] <= 400

    assert dense_res["severity"] == "HAZARDOUS"
    assert dense_res["visibility_meters"] < 80

    assert clear_res["fog_score"] < mod_res["fog_score"] < dense_res["fog_score"]
    for key in ("dark_channel_mean", "contrast_std", "laplacian_var"):
        assert key in dense_res["metrics"]


def test_geohash6_encoding_neighbors_and_sampling() -> None:
    gh = encode_geohash6(28.4744, 77.5040)
    assert len(gh) == 6
    neighbors = geohash_with_neighbors(gh)
    assert len(neighbors) == 9
    assert neighbors[0] == gh

    sampled = sample_polyline_geohashes([[28.4744, 77.5040], [28.1289, 77.5580]], step_km=0.8)
    assert len(sampled) > 10
    assert gh in sampled


def test_exponential_time_decay_and_ttl_expiry() -> None:
    assert compute_decay_weight(0.0) == pytest.approx(1.0, rel=1e-6)
    assert compute_decay_weight(90.0) == pytest.approx(0.5, rel=1e-6)
    assert compute_decay_weight(180.0) == pytest.approx(0.25, rel=1e-6)

    now = 1_700_000_000.0
    reports = [
        {
            "fog_score": 0.85,
            "created_epoch": now,
            "expires_at": now + 21600,
        },
        {
            "fog_score": 0.25,
            "created_epoch": now - 90 * 60,
            "expires_at": now + 21600,
        },
    ]
    agg = aggregate_cell_fog(reports, eval_epoch=now)
    assert agg is not None
    # Weighted mean: (1.0 * 0.85 + 0.5 * 0.25) / 1.5 = 0.65
    expected = (1.0 * 0.85 + 0.5 * 0.25) / 1.5
    assert agg["fog_score"] == pytest.approx(expected, abs=1e-3)

    # Past TTL (6 hours = 21600s) returns None
    expired = aggregate_cell_fog(reports, eval_epoch=now + 21605)
    assert expired is None


def test_route_segment_fog_coloring_and_eta_penalty() -> None:
    now = time.time()
    # Place dense fog directly on Yamuna Expressway near Jewar (28.1289, 77.5580)
    jewar_gh = encode_geohash6(28.1289, 77.5580)
    reports_by_cell = {
        jewar_gh: [
            {
                "fog_score": 0.85,
                "created_epoch": now,
                "expires_at": now + 21600,
            }
        ]
    }

    with patch("backend.shared.route_fetcher.requests.get", side_effect=OSError("offline")):
        routes = fetch_routes(
            {"lat": 28.4744, "lng": 77.5040, "label": "Greater Noida"},
            {"lat": 27.1767, "lng": 78.0081, "label": "Agra"},
        )

    assert len(routes) >= 2
    scored = analyze_route_fog(routes, reports_by_cell, now_epoch=now, offset_minutes=0)

    yamuna = next(r for r in scored if r["corridor_id"] == "yamuna_expressway")
    nh19 = next(r for r in scored if r["corridor_id"] == "nh19_mathura_road")

    assert yamuna["hazard_pocket_count"] >= 1
    assert yamuna["fog_adjusted_eta_min"] > yamuna["normal_eta_min"]
    assert any(seg["color"] == "#EF4444" for seg in yamuna["segments"])
    assert yamuna["min_visibility_m"] < 100

    assert nh19["hazard_pocket_count"] == 0
    assert nh19["tag"] == "RECOMMENDED_CLEAR_CORRIDOR"
    assert yamuna["tag"] == "SHORTEST_GOOGLE_DEFAULT"


def test_geocode_preset_match() -> None:
    matches = geocode_place("Greater Noida")
    assert len(matches) >= 1
    assert matches[0]["label"] == "Greater Noida"
    assert math.isclose(matches[0]["lat"], 28.4744, abs_tol=1e-4)
