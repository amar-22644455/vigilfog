"""Automated Phase 5 end-to-end verification script for VigilFog."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
API_BASE = os.getenv("VIGILFOG_API_BASE", "http://localhost:8000")
DENSE_FOG_PATH = PROJECT_ROOT / "sample_images" / "dense_fog.jpg"

ORIGIN = {"lat": 28.4744, "lng": 77.5040, "label": "Greater Noida"}
DESTINATION = {"lat": 27.1767, "lng": 78.0081, "label": "Agra"}

# Coordinates right on Yamuna Expressway near Jewar Interchange
TEST_LAT = 28.1289
TEST_LNG = 77.5580


def main() -> int:
    if not DENSE_FOG_PATH.exists():
        print(f"[FAIL] Missing sample image: {DENSE_FOG_PATH}")
        return 1

    # 1. Request S3 Presigned PUT URL
    presigns = []
    for _ in range(3):
        r1 = requests.post(
            f"{API_BASE}/api/upload-url",
            json={
                "lat": TEST_LAT,
                "lng": TEST_LNG,
                "corridor_id": "yamuna_expressway",
                "content_type": "image/jpeg",
            },
            timeout=10,
        )
        assert r1.status_code == 200, f"Expected 200 from /api/upload-url, got {r1.status_code}: {r1.text}"
        presigns.append(r1.json())
    presign = presigns[0]
    upload_url = presign.get("upload_url", "")
    assert "http://localhost:4566" in upload_url or "127.0.0.1:4566" in upload_url, (
        f"Unexpected presigned URL: {upload_url}"
    )
    assert presign.get("s3_key") and presign.get("geohash6")
    print(f"[PASS] 1. POST /api/upload-url -> presigned S3 URL ready ({presign['geohash6']})")

    # 2. Direct PUT of sample_images/dense_fog.jpg to LocalStack S3
    image_bytes = DENSE_FOG_PATH.read_bytes()
    for item in presigns:
        r2 = requests.put(
            item["upload_url"],
            data=image_bytes,
            headers={"Content-Type": "image/jpeg"},
            timeout=10,
        )
        assert r2.status_code == 200, f"Expected HTTP 200 from S3 PUT, got {r2.status_code}: {r2.text}"
    print("[PASS] 2. PUT three distinct dense_fog.jpg uploads -> HTTP 200")

    # 3. Notify upload -> OpenCV DCP + DynamoDB + SNS
    notify_results = []
    for item in presigns:
        r3 = requests.post(
            f"{API_BASE}/api/notify-upload",
            json={
                "s3_key": item["s3_key"],
                "lat": TEST_LAT,
                "lng": TEST_LNG,
                "corridor_id": "yamuna_expressway",
                "report_id": item["report_id"],
                "s3_bucket": item["s3_bucket"],
            },
            timeout=15,
        )
        assert r3.status_code == 200, f"Expected 200 from /api/notify-upload, got {r3.status_code}: {r3.text}"
        notify_results.append(r3.json())
    notify = notify_results[-1]
    assert notify.get("severity") == "HAZARDOUS", f"Expected HAZARDOUS, got {notify.get('severity')}"
    assert int(notify.get("visibility_meters", 999)) < 100, (
        f"Expected visibility < 100m, got {notify.get('visibility_meters')}"
    )
    assert int(notify.get("report_count", 0)) >= 3, "Expected three distinct reports in the test geohash"
    assert notify.get("sns_message_id"), "Expected non-empty sns_message_id"
    published_ids = {result.get("sns_message_id") for result in notify_results if result.get("sns_message_id")}
    assert len(published_ids) == 1, f"Expected one SNS message for one geohash, got {published_ids}"
    print(
        f"[PASS] 3. POST /api/notify-upload -> severity={notify['severity']}, "
        f"vis={notify['visibility_meters']}m, reports={notify['report_count']}, "
        f"sns_message_id={notify['sns_message_id']}"
    )

    # 4. Route analysis at offset_minutes=0
    r4 = requests.post(
        f"{API_BASE}/api/routes/analyze",
        json={"origin": ORIGIN, "destination": DESTINATION, "offset_minutes": 0},
        timeout=15,
    )
    assert r4.status_code == 200, f"Expected 200 from /api/routes/analyze, got {r4.status_code}: {r4.text}"
    analysis_0 = r4.json()
    routes_0 = analysis_0.get("routes", [])
    assert len(routes_0) >= 2, f"Expected >= 2 routes, got {len(routes_0)}"

    observed_colors = {
        segment.get("segment_color")
        for route in routes_0
        for segment in route.get("segments", [])
    }
    expected_gradient = {"#FEF08A", "#F59E0B", "#EF4444", "#991B1B"}
    assert expected_gradient.issubset(observed_colors), (
        f"Expected every confidence color {expected_gradient}, observed {observed_colors}"
    )

    hazard_routes = [
        rt for rt in routes_0
        if any(seg.get("segment_color") in {"#EF4444", "#991B1B"} for seg in rt.get("segments", []))
    ]
    assert hazard_routes, "Expected at least one route with #EF4444 hazardous fog segments"
    assert any(
        rt["fog_adjusted_eta_min"] >= rt["normal_eta_min"] * 1.05 for rt in hazard_routes
    ), "Expected a >=5% segment-integrated ETA increase on a route with 40m fog"

    advisory = analysis_0.get("ai_advisory", {})
    assert advisory.get("one_line_badge"), "Expected populated ai_advisory.one_line_badge"
    assert len(advisory.get("tool_trace", [])) >= 2, (
        f"Expected >= 2 tool_trace entries, got {len(advisory.get('tool_trace', []))}"
    )
    print(
        f"[PASS] 4. POST /api/routes/analyze -> {len(routes_0)} routes, confidence gradient={sorted(expected_gradient)}, "
        f"Yamuna ETA={next(rt['normal_eta_min'] for rt in hazard_routes):.1f}->"
        f"{next(rt['fog_adjusted_eta_min'] for rt in hazard_routes):.1f}m, "
        f"badge=\"{advisory['one_line_badge']}\", tools={len(advisory['tool_trace'])}"
    )

    active_markers = analysis_0.get("active_fog_markers", [])
    expected_alert_geohashes = {
        marker["geohash6"]
        for marker in active_markers
        if marker.get("severity") == "HAZARDOUS" and int(marker.get("report_count", 0)) >= 3
    }
    alert_response = requests.get(f"{API_BASE}/api/alerts", timeout=10)
    assert alert_response.status_code == 200, f"Expected 200 from /api/alerts, got {alert_response.status_code}"
    alert_items = alert_response.json().get("alerts", [])
    published_geohashes = {
        alert["geohash6"]
        for alert in alert_items
        if alert.get("severity") == "HAZARDOUS" and int(alert.get("report_count", 0)) >= 3
    }
    assert published_geohashes == expected_alert_geohashes, (
        f"SNS geohash count mismatch: expected {expected_alert_geohashes}, got {published_geohashes}"
    )
    print(
        f"[PASS] SNS aggregation -> {len(published_geohashes)} alerts for "
        f"{len(expected_alert_geohashes)} geohashes with >=3 hazardous reports"
    )

    # 5. Time-decay comparison at offset_minutes=180
    r5 = requests.post(
        f"{API_BASE}/api/routes/analyze",
        json={"origin": ORIGIN, "destination": DESTINATION, "offset_minutes": 180},
        timeout=15,
    )
    assert r5.status_code == 200, f"Expected 200 at offset 180, got {r5.status_code}: {r5.text}"
    analysis_180 = r5.json()
    markers_0 = analysis_0.get("active_fog_markers", [])
    markers_180 = analysis_180.get("active_fog_markers", [])
    assert markers_0 and markers_180, "Expected active fog markers at offset 0 and 180"
    max_decayed_0 = max(m["current_fog_score"] for m in markers_0)
    max_decayed_180 = max(m["current_fog_score"] for m in markers_180)
    assert max_decayed_180 < max_decayed_0, (
        f"Expected lower decayed fog score at +180m ({max_decayed_180}) vs +0m ({max_decayed_0})"
    )
    print(
        f"[PASS] 5. Time-Decay (+180m) -> max_fog_score decayed from "
        f"{max_decayed_0:.4f} to {max_decayed_180:.4f}"
    )

    # 6. Follow-up Judge Mode Q&A via POST /api/advise
    r6 = requests.post(
        f"{API_BASE}/api/advise",
        json={
            "question": "When will Yamuna fog clear?",
            "routes": routes_0,
            "offset_minutes": 0,
        },
        timeout=15,
    )
    assert r6.status_code == 200, f"Expected 200 from /api/advise, got {r6.status_code}: {r6.text}"
    adv = r6.json()
    assert adv.get("answer"), "Expected non-empty follow-up answer"
    assert len(adv.get("tool_trace", [])) >= 2, "Expected >= 2 tool_trace entries from /api/advise"
    print(f"[PASS] 6. POST /api/advise -> answer received with {len(adv['tool_trace'])} @tool calls")

    print("ALL 6 END-TO-END ASSERTIONS PASSED.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"[FAIL] Assertion error: {exc}")
        sys.exit(1)
    except Exception as exc:
        print(f"[FAIL] Unexpected error: {exc}")
        sys.exit(1)
