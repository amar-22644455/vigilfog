"""Lambda handler for POST /api/routes/analyze -> OSRM + DynamoDB Geohash6 + Auto-Pilot Strands."""

from __future__ import annotations

import json
import math
import time
from decimal import Decimal
from typing import Any

from aws_lambda_powertools import Logger

from backend.lambdas.corridor_advisor.handler import run_autopilot_advisory
from backend.shared.config import DYNAMODB_TABLE_NAME, get_dynamodb_resource
from backend.shared.geo_utils import (
    compute_decay_weight,
    fog_score_to_severity,
    fog_score_to_visibility,
    aggregate_cell_fog,
    analyze_route_fog,
    sample_polyline_geohashes,
    expand_geohashes_with_neighbors,
)
from backend.shared.route_fetcher import fetch_routes

logger = Logger(service="vigilfog-route-analyzer")


def _floatify(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _floatify(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_floatify(v) for v in obj]
    return obj


def _load_all_reports_from_dynamodb() -> list[dict[str, Any]]:
    """Load active fog reports from LocalStack DynamoDB VigilFogReports table."""
    ddb = get_dynamodb_resource()
    table = ddb.Table(DYNAMODB_TABLE_NAME)
    items: list[dict[str, Any]] = []
    scan_kwargs: dict[str, Any] = {}
    while True:
        resp = table.scan(**scan_kwargs)
        report_items = [
            item for item in resp.get("Items", [])
            if item.get("report_id") and "fog_score" in item
        ]
        items.extend(_floatify(report_items))
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key
    return items


def _build_active_markers(
    raw_items: list[dict[str, Any]],
    eval_epoch: float,
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Group non-expired reports by geohash6 and compute live decayed marker metrics."""
    reports_by_cell: dict[str, list[dict[str, Any]]] = {}
    markers: list[dict[str, Any]] = []

    for item in raw_items:
        expires_at = float(item.get("expires_at", 0))
        if expires_at and eval_epoch > expires_at:
            continue

        gh6 = str(item.get("geohash6") or item.get("PK", ""))
        reports_by_cell.setdefault(gh6, []).append(item)

        created_epoch = float(item.get("created_epoch", eval_epoch))
        delta_min = max(0.0, (eval_epoch - created_epoch) / 60.0)
        weight = compute_decay_weight(delta_min)
        raw_score = float(item.get("fog_score", 0.0))
        decayed_score = round(max(0.0, min(1.0, raw_score * weight)), 4)
        decayed_vis = fog_score_to_visibility(decayed_score)
        decayed_sev = fog_score_to_severity(decayed_score)
        ttl_remaining_min = max(0, int(math.ceil((expires_at - eval_epoch) / 60.0))) if expires_at else 360

        markers.append({
            "report_id": item.get("report_id", ""),
            "lat": float(item.get("lat", 0.0)),
            "lng": float(item.get("lng", 0.0)),
            "geohash6": gh6,
            "corridor_id": item.get("corridor_id", "custom_pin"),
            "fog_score": round(raw_score, 4),
            "visibility_meters": int(item.get("visibility_meters", 1000)),
            "severity": item.get("severity", "CLEAR"),
            "current_fog_score": decayed_score,
            "current_visibility_meters": decayed_vis,
            "current_severity": decayed_sev,
            "age_minutes": round(delta_min, 1),
            "ttl_remaining_min": ttl_remaining_min,
            "timestamp_iso": item.get("timestamp_iso", ""),
            "created_epoch": int(created_epoch),
            "expires_at": int(expires_at),
            "metrics": item.get("metrics", {}),
        })

    for marker in markers:
        cell_summary = aggregate_cell_fog(
            reports_by_cell.get(marker["geohash6"], []), eval_epoch=eval_epoch
        )
        if cell_summary:
            marker["report_count"] = int(cell_summary["report_count"])
            marker["segment_color"] = cell_summary["segment_color"]
            marker["confidence_label"] = cell_summary["confidence_label"]
        else:
            marker["report_count"] = 0
            marker["segment_color"] = "#2563EB"
            marker["confidence_label"] = "No Recent Reports"

    markers.sort(key=lambda m: m["created_epoch"], reverse=True)
    return reports_by_cell, markers


def analyze_routes_pipeline(
    origin: dict[str, Any],
    destination: dict[str, Any],
    offset_minutes: int = 0,
) -> dict[str, Any]:
    """Fetch routes, score against DynamoDB fog cells, and attach Auto-Pilot Strands advisory."""
    now_epoch = time.time()
    eval_epoch = now_epoch + float(offset_minutes) * 60.0

    raw_routes = fetch_routes(origin, destination)
    raw_items = _load_all_reports_from_dynamodb()
    reports_by_cell, active_markers = _build_active_markers(raw_items, eval_epoch=eval_epoch)

    scored_routes = analyze_route_fog(
        raw_routes,
        reports_by_cell=reports_by_cell,
        now_epoch=now_epoch,
        offset_minutes=offset_minutes,
    )

    for route in scored_routes:
        sampled = sample_polyline_geohashes(route.get("coords", []))
        sampled_with_neighbors = expand_geohashes_with_neighbors(sampled)
        matched_rows = [
            {"PK": gh, "SK": item.get("SK"), "report_id": item.get("report_id"),
             "visibility_meters": item.get("visibility_meters")}
            for gh in sampled_with_neighbors
            for item in reports_by_cell.get(gh, [])
            if not item.get("expires_at") or eval_epoch <= float(item["expires_at"])
        ]
        logger.info(
            "Route to DynamoDB geohash intersection",
            extra={"route_id": route.get("route_id"), "sampled_geohash6": sampled,
                   "sampled_plus_8_neighbors": sampled_with_neighbors,
                   "matched_dynamodb_rows": matched_rows},
        )

    ai_advisory = run_autopilot_advisory(
        routes=scored_routes,
        offset_minutes=offset_minutes,
        reports_by_cell=reports_by_cell,
        now_epoch=now_epoch,
    )

    logger.info(
        "Analyzed routes with fog overlay",
        extra={
            "route_count": len(scored_routes),
            "active_markers": len(active_markers),
            "offset_minutes": offset_minutes,
        },
    )

    return {
        "routes": scored_routes,
        "active_fog_markers": active_markers,
        "ai_advisory": ai_advisory,
        "offset_minutes": int(offset_minutes),
        "evaluated_at_epoch": int(eval_epoch),
    }


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda / API Gateway entrypoint for POST /api/routes/analyze."""
    body_raw = event.get("body", event)
    body = json.loads(body_raw) if isinstance(body_raw, str) else (body_raw or {})

    origin = body.get("origin") or {"lat": 28.4744, "lng": 77.5040, "label": "Greater Noida"}
    destination = body.get("destination") or {"lat": 27.1767, "lng": 78.0081, "label": "Agra"}
    offset_minutes = int(body.get("offset_minutes", 0))

    payload = analyze_routes_pipeline(
        origin=origin,
        destination=destination,
        offset_minutes=offset_minutes,
    )
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(payload),
    }
