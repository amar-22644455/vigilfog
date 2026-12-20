"""Hybrid AWS Strands Agent advisor: Auto-Pilot route badge + Judge Mode @tool trace & Q&A."""

from __future__ import annotations

import json
import math
import time
from contextvars import ContextVar
from decimal import Decimal
from typing import Any

import requests
from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from strands import Agent, tool

from backend.shared.config import (
    DYNAMODB_TABLE_NAME,
    OLLAMA_HOST,
    OLLAMA_MODEL,
    get_dynamodb_resource,
)
from backend.shared.geo_utils import (
    HALF_LIFE_MINUTES,
    aggregate_cell_fog,
    compute_decay_weight,
)

logger = Logger(service="vigilfog-corridor-advisor")

_ADVISOR_CTX: ContextVar[dict[str, Any] | None] = ContextVar("advisor_ctx", default=None)


def _floatify(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _floatify(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_floatify(v) for v in obj]
    return obj


def _shorten_name(name: str) -> str:
    n = (name or "Route").strip()
    if "yamuna" in n.lower():
        return "Yamuna Expy"
    if "nh-19" in n.lower() or "nh19" in n.lower() or "mathura" in n.lower():
        return "NH-19"
    if "eastern peripheral" in n.lower():
        return "Eastern Peripheral"
    return n.split("(")[0].strip()[:22]


def _display_route_name(name: str) -> str:
    """Keep the corridor's human name while hiding provider/source suffixes."""
    return str(name or "Route").split("(", 1)[0].strip()


def _pick_recommended_route(routes: list[dict[str, Any]]) -> dict[str, Any]:
    for r in routes:
        if r.get("tag") == "RECOMMENDED_CLEAR_CORRIDOR":
            return r
    return min(
        routes,
        key=lambda r: (
            int(r.get("hazard_pocket_count", 0)),
            -int(r.get("min_visibility_m", 1000)),
            float(r.get("fog_adjusted_eta_min", 9999.0)),
        ),
    )


def _pick_default_or_worst_route(routes: list[dict[str, Any]], rec_id: str) -> dict[str, Any]:
    for r in routes:
        if r.get("tag") == "SHORTEST_GOOGLE_DEFAULT" and r.get("route_id") != rec_id:
            return r
    others = [r for r in routes if r.get("route_id") != rec_id]
    if others:
        return max(others, key=lambda r: float(r.get("max_fog_score", 0.0)))
    return routes[0]


def _query_ddb_cells(geohashes: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Query DynamoDB VigilFogReports by PK (geohash6) for live @tool evidence."""
    if not geohashes:
        return {}
    ddb = get_dynamodb_resource()
    table = ddb.Table(DYNAMODB_TABLE_NAME)
    results: dict[str, list[dict[str, Any]]] = {}
    for gh in geohashes[:16]:
        try:
            resp = table.query(KeyConditionExpression=Key("PK").eq(gh))
            items = _floatify(resp.get("Items", []))
            if items:
                results[gh] = items
        except Exception:
            continue
    return results


@tool
def query_route_geohash_hazards(
    route_id: str,
    geohash_count: int = 0,
    offset_minutes: int = 0,
) -> str:
    """Query DynamoDB Geohash6 fog hazards along a candidate driving route."""
    t0 = time.perf_counter()
    ctx = _ADVISOR_CTX.get() or {}
    routes: list[dict[str, Any]] = ctx.get("routes", [])
    reports_by_cell: dict[str, list[dict[str, Any]]] = ctx.get("reports_by_cell") or {}
    now_epoch = float(ctx.get("now_epoch", time.time()))
    eval_epoch = now_epoch + float(offset_minutes) * 60.0

    route = next((r for r in routes if r.get("route_id") == route_id), routes[0] if routes else {})
    matched_ghs: list[str] = list(route.get("matched_geohashes", []))

    # Perform live DynamoDB Geohash6 query when matched cells exist and context allows
    ddb_hits = 0
    if matched_ghs and ctx.get("allow_ddb_query", True):
        queried = _query_ddb_cells(matched_ghs)
        ddb_hits = sum(len(v) for v in queried.values())
        for k, v in queried.items():
            reports_by_cell.setdefault(k, v)

    hazard_cells = 0
    moderate_cells = 0
    for gh in matched_ghs:
        agg = aggregate_cell_fog(reports_by_cell.get(gh, []), eval_epoch=eval_epoch)
        if agg:
            if agg["severity"] == "HAZARDOUS":
                hazard_cells += 1
            elif agg["severity"] == "MODERATE":
                moderate_cells += 1

    hazard_count = max(int(route.get("hazard_pocket_count", 0)), hazard_cells)
    min_vis = int(route.get("min_visibility_m", 1000))
    max_score = float(route.get("max_fog_score", 0.0))
    gh_total = int(geohash_count or route.get("geohash_count", len(matched_ghs)))

    if hazard_count > 0:
        summary = (
            f"{hazard_count} HAZARDOUS cells found (min_visibility_m: {min_vis}, "
            f"max_fog_score: {max_score:.2f}, ddb_items: {ddb_hits})"
        )
    elif moderate_cells > 0 or int(route.get("moderate_pocket_count", 0)) > 0:
        mod_n = max(moderate_cells, int(route.get("moderate_pocket_count", 0)))
        summary = f"{mod_n} MODERATE cells found (min_visibility_m: {min_vis}, max_fog_score: {max_score:.2f})"
    else:
        summary = f"0 hazardous cells across {gh_total} Geohash6 cells (min_visibility_m: {min_vis})"

    latency_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
    trace = ctx.get("tool_trace")
    if isinstance(trace, list):
        trace.append({
            "tool_name": "query_route_geohash_hazards",
            "args": {
                "route_id": route.get("route_id", route_id),
                "geohash_count": gh_total,
                "offset_minutes": int(offset_minutes),
            },
            "result_summary": summary,
            "latency_ms": latency_ms,
        })
    return summary


@tool
def compare_alternate_corridors(candidate_routes: list[str]) -> str:
    """Compare candidate driving corridors by visibility, hazard pockets, and Fog-Adjusted ETA."""
    t0 = time.perf_counter()
    ctx = _ADVISOR_CTX.get() or {}
    routes: list[dict[str, Any]] = ctx.get("routes", [])

    if not routes:
        summary = "No candidate routes provided."
    else:
        rec = _pick_recommended_route(routes)
        alt = _pick_default_or_worst_route(routes, str(rec.get("route_id")))
        vis_gain = int(rec.get("min_visibility_m", 1000)) - int(alt.get("min_visibility_m", 1000))
        eta_diff = round(
            float(rec.get("fog_adjusted_eta_min", 0.0))
            - float(alt.get("fog_adjusted_eta_min", 0.0)),
            1,
        )
        eta_phrase = f"{eta_diff:+.0f}m fog-adjusted ETA"
        summary = (
            f"{_shorten_name(rec.get('name', ''))} selected: "
            f"{vis_gain:+d}m min visibility vs {_shorten_name(alt.get('name', ''))}, {eta_phrase}"
        )

    latency_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
    trace = ctx.get("tool_trace")
    if isinstance(trace, list):
        trace.append({
            "tool_name": "compare_alternate_corridors",
            "args": {"candidate_routes": list(candidate_routes)},
            "result_summary": summary,
            "latency_ms": latency_ms,
        })
    return summary


@tool
def check_ttl_clearing_forecast(route_id: str, offset_minutes: int = 0) -> str:
    """Estimate when fog along a route decays below hazardous threshold or expires via 6h DynamoDB TTL."""
    t0 = time.perf_counter()
    ctx = _ADVISOR_CTX.get() or {}
    routes: list[dict[str, Any]] = ctx.get("routes", [])
    reports_by_cell: dict[str, list[dict[str, Any]]] = ctx.get("reports_by_cell") or {}
    now_epoch = float(ctx.get("now_epoch", time.time()))
    eval_epoch = now_epoch + float(offset_minutes) * 60.0

    route = next((r for r in routes if r.get("route_id") == route_id), routes[0] if routes else {})
    matched_ghs: list[str] = list(route.get("matched_geohashes", []))
    live_reports = _query_ddb_cells(matched_ghs) if matched_ghs else {}
    for gh, items in live_reports.items():
        reports_by_cell.setdefault(gh, items)
    max_ttl_min = 0
    active_reports = 0
    for gh in matched_ghs:
        for item in reports_by_cell.get(gh, []):
            exp = float(item.get("expires_at", 0))
            if exp > eval_epoch:
                active_reports += 1
                rem_min = int(math.ceil((exp - eval_epoch) / 60.0))
                if rem_min > max_ttl_min:
                    max_ttl_min = rem_min

    hazard_count = int(route.get("hazard_pocket_count", 0))
    min_visibility = int(route.get("min_visibility_m", 1000))
    max_score = float(route.get("max_fog_score", 0.0))
    if hazard_count > 0:
        ttl_detail = f"Active report TTLs expire in up to {max_ttl_min}m." if active_reports else "Active report TTL details are unavailable."
        summary = (
            f"{_shorten_name(route.get('name', route_id))} has {hazard_count} dense fog pocket(s) "
            f"({min_visibility}m minimum visibility). {ttl_detail}"
        )
    elif active_reports == 0 or max_score < 0.35:
        summary = f"{_shorten_name(route.get('name', route_id))} is currently clear; 0 active hazard TTLs pending."
    else:
        decayed_2h = round(max_score * compute_decay_weight(120.0, HALF_LIFE_MINUTES), 2)
        summary = (
            f"Half-life T1/2=90m: fog score {max_score:.2f} decays to ~{decayed_2h:.2f} in +120m; "
            f"DynamoDB TTL expires in {max_ttl_min}m."
        )

    latency_ms = max(1, int(round((time.perf_counter() - t0) * 1000)))
    trace = ctx.get("tool_trace")
    if isinstance(trace, list):
        trace.append({
            "tool_name": "check_ttl_clearing_forecast",
            "args": {
                "route_id": route.get("route_id", route_id),
                "offset_minutes": int(offset_minutes),
            },
            "result_summary": summary,
            "latency_ms": latency_ms,
        })
    return summary


def _ollama_model_ready() -> bool:
    """Check quickly (<0.4s) whether Ollama is reachable and has OLLAMA_MODEL installed."""
    try:
        resp = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=0.4)
        if resp.status_code != 200:
            return False
        models = [m.get("name", "") for m in resp.json().get("models", [])]
        return any(OLLAMA_MODEL in m for m in models)
    except Exception:
        return False


def _build_one_line_badge(routes: list[dict[str, Any]], rec: dict[str, Any]) -> str:
    """Produce a crisp <= 16-word proactive badge for the recommended route card."""
    rec_name = _shorten_name(str(rec.get("name", "Route")))
    rec_vis = int(rec.get("min_visibility_m", 1000))
    other = _pick_default_or_worst_route(routes, str(rec.get("route_id")))
    other_name = _shorten_name(str(other.get("name", "Alternate")))
    other_vis = int(other.get("min_visibility_m", 1000))

    if len(routes) > 1 and int(other.get("hazard_pocket_count", 0)) > 0:
        badge = f"Recommended: {rec_name} is clearer ({rec_vis}m vis). {other_name} has {other_vis}m fog."
    elif len(routes) > 1 and int(other.get("moderate_pocket_count", 0)) > 0:
        badge = f"Recommended: {rec_name} ({rec_vis}m vis) avoids {other_name} haze ({other_vis}m vis)."
    else:
        eta = int(round(float(rec.get("fog_adjusted_eta_min", 0.0))))
        badge = f"Recommended: {rec_name} is clear ({rec_vis}m vis, ~{eta}m ETA)."

    words = badge.split()
    if len(words) > 16:
        badge = " ".join(words[:16])
    return badge


def _build_detailed_reasoning(
    routes: list[dict[str, Any]],
    rec: dict[str, Any],
    offset_minutes: int,
) -> str:
    rec_name = rec.get("name", "Recommended Corridor")
    rec_vis = int(rec.get("min_visibility_m", 1000))
    rec_eta = int(round(float(rec.get("fog_adjusted_eta_min", 0.0))))
    other = _pick_default_or_worst_route(routes, str(rec.get("route_id")))
    other_name = other.get("name", "Alternate Corridor")
    other_vis = int(other.get("min_visibility_m", 1000))
    other_hazards = int(other.get("hazard_pocket_count", 0))
    eta_saved = int(round(float(other.get("fog_adjusted_eta_min", rec_eta)) - float(rec.get("fog_adjusted_eta_min", rec_eta))))

    affected = max(routes, key=lambda route: int(route.get("hazard_pocket_count", 0))) if routes else {}
    affected_hazards = int(affected.get("hazard_pocket_count", 0))
    if affected_hazards > 0 and affected.get("route_id") != rec.get("route_id"):
        affected_name = _display_route_name(affected.get("name", "Route"))
        affected_visibility = int(affected.get("min_visibility_m", 1000))
        affected_eta = float(affected.get("fog_adjusted_eta_min", 0))
        eta_saved = int(round(affected_eta - float(rec.get("fog_adjusted_eta_min", rec_eta))))
        eta_note = (
            f"saves ~{eta_saved} minutes in current conditions."
            if eta_saved > 0
            else f"avoids sub-100m visibility pockets at +{offset_minutes}m decay."
        )
        return (
            f"Detected {affected_hazards} dense fog pocket(s) on {affected_name} "
            f"({affected_visibility}m visibility). Switching to {_display_route_name(rec_name)} "
            f"({rec_vis}m min visibility, {rec_eta}m fog-adjusted ETA) {eta_note}"
        )
    if affected_hazards > 0:
        return (
            f"{_display_route_name(rec_name)} has {affected_hazards} dense fog pocket(s) "
            f"({int(rec.get('min_visibility_m', 1000))}m minimum visibility). "
            f"No evaluated route is clearer at +{offset_minutes}m."
        )
    moderate_route = max(routes, key=lambda route: int(route.get("moderate_pocket_count", 0))) if routes else {}
    if int(moderate_route.get("moderate_pocket_count", 0)) > 0:
        moderate_name = _display_route_name(moderate_route.get("name", "Route"))
        moderate_vis = int(moderate_route.get("min_visibility_m", 1000))
        return (
            f"Moderate fog haze detected on {moderate_name} ({moderate_vis}m min visibility). "
            f"{_display_route_name(rec_name)} offers clearer sightlines ({rec_vis}m min visibility, {rec_eta}m ETA)."
        )
    return (
        f"All evaluated Geohash6 corridors are currently clear at +{offset_minutes}m decay. "
        f"{_display_route_name(rec_name)} is recommended ({rec_vis}m visibility, {rec_eta}m ETA)."
    )


def run_autopilot_advisory(
    routes: list[dict[str, Any]],
    offset_minutes: int = 0,
    reports_by_cell: dict[str, list[dict[str, Any]]] | None = None,
    now_epoch: float | None = None,
    allow_ddb_query: bool = True,
) -> dict[str, Any]:
    """
    Execute the Auto-Pilot AWS Strands Advisor silently on route analysis and
    return the complete ai_advisory object (one_line_badge + tool_trace).
    """
    if not routes:
        return {
            "recommended_route_id": "",
            "one_line_badge": "No routes available for fog analysis.",
            "detailed_reasoning": "No candidate corridors returned.",
            "engine": "aws-strands-agents-tool-runtime",
            "tool_trace": [],
        }

    trace_log: list[dict[str, Any]] = []
    ctx_payload = {
        "routes": routes,
        "reports_by_cell": dict(reports_by_cell or {}),
        "now_epoch": float(now_epoch if now_epoch is not None else time.time()),
        "tool_trace": trace_log,
        "allow_ddb_query": allow_ddb_query,
    }
    token = _ADVISOR_CTX.set(ctx_payload)

    engine = "aws-strands-agents-tool-runtime"
    llm_reasoning: str | None = None
    try:
        rec = _pick_recommended_route(routes)
        rec_id = str(rec.get("route_id", "route_0"))
        worst = _pick_default_or_worst_route(routes, rec_id)
        worst_id = str(worst.get("route_id", rec_id))

        if _ollama_model_ready():
            try:
                from strands.models.ollama import OllamaModel  # type: ignore

                model = OllamaModel(host=OLLAMA_HOST, model_id=OLLAMA_MODEL)
                agent = Agent(
                    model=model,
                    tools=[
                        query_route_geohash_hazards,
                        compare_alternate_corridors,
                        check_ttl_clearing_forecast,
                    ],
                    system_prompt=(
                        "You are VigilFog's winter driving advisor. Use the supplied route JSON "
                        "as the source of truth for each route's hazard_count and min_visibility_m. "
                        "Never claim a route is clear when hazard_count is greater than zero. "
                        "Call tools to inspect and compare corridors."
                    ),
                )
                route_context = [{
                    "route_name": r.get("name"),
                    "min_visibility_m": int(r.get("min_visibility_m", 1000)),
                    "hazard_count": int(r.get("hazard_pocket_count", 0)),
                    "normal_eta_min": float(r.get("normal_eta_min", 0)),
                    "fog_adjusted_eta_min": float(r.get("fog_adjusted_eta_min", 0)),
                } for r in routes]
                prompt = (
                    f"Analyze this route data at offset_minutes={offset_minutes}: "
                    f"{json.dumps(route_context)}. Call query_route_geohash_hazards on "
                    f"{worst_id} and compare_alternate_corridors. Keep conclusions consistent "
                    "with the supplied hazard_count and min_visibility_m."
                )
                agent(prompt)
                if len(trace_log) >= 2:
                    engine = "aws-strands-agents-ollama"
            except Exception as exc:
                logger.info(f"Ollama Strands fallback to deterministic tool runtime: {exc}")

        if len(trace_log) < 2:
            trace_log.clear()
            query_route_geohash_hazards(
                route_id=worst_id,
                geohash_count=int(worst.get("geohash_count", 0)),
                offset_minutes=int(offset_minutes),
            )
            compare_alternate_corridors(
                candidate_routes=[str(r.get("route_id")) for r in routes],
            )
            if int(worst.get("hazard_pocket_count", 0)) > 0 or int(worst.get("moderate_pocket_count", 0)) > 0:
                check_ttl_clearing_forecast(
                    route_id=worst_id,
                    offset_minutes=int(offset_minutes),
                )

        one_line_badge = _build_one_line_badge(routes, rec)
        # The visible verdict is deterministic so it cannot contradict the route JSON.
        detailed_reasoning = _build_detailed_reasoning(routes, rec, offset_minutes)

        return {
            "recommended_route_id": rec_id,
            "one_line_badge": one_line_badge,
            "detailed_reasoning": detailed_reasoning,
            "engine": engine,
            "tool_trace": list(trace_log),
        }
    finally:
        _ADVISOR_CTX.reset(token)


def handle_followup_question(
    routes: list[dict[str, Any]],
    question: str,
    offset_minutes: int = 0,
    reports_by_cell: dict[str, list[dict[str, Any]]] | None = None,
    now_epoch: float | None = None,
) -> dict[str, Any]:
    """Judge Mode reactive Q&A using instrumented Strands @tool calls."""
    q = (question or "").strip()
    trace_log: list[dict[str, Any]] = []
    ctx_payload = {
        "routes": routes,
        "reports_by_cell": dict(reports_by_cell or {}),
        "now_epoch": float(now_epoch if now_epoch is not None else time.time()),
        "tool_trace": trace_log,
        "allow_ddb_query": True,
    }
    token = _ADVISOR_CTX.set(ctx_payload)
    try:
        rec = _pick_recommended_route(routes) if routes else {}
        rec_id = str(rec.get("route_id", "route_0"))
        worst = _pick_default_or_worst_route(routes, rec_id) if routes else {}
        worst_id = str(worst.get("route_id", rec_id))

        hazard_summary = query_route_geohash_hazards(
            route_id=worst_id,
            geohash_count=int(worst.get("geohash_count", 0)),
            offset_minutes=int(offset_minutes),
        )
        compare_summary = compare_alternate_corridors(
            candidate_routes=[str(r.get("route_id")) for r in routes],
        )
        ttl_summary = check_ttl_clearing_forecast(
            route_id=worst_id,
            offset_minutes=int(offset_minutes),
        )

        q_lower = q.lower()
        if "clear" in q_lower or "ttl" in q_lower or "when" in q_lower or "expire" in q_lower:
            answer = (
                f"{ttl_summary} Meanwhile, {compare_summary} "
                f"(Try dragging the Time-Decay slider to +120m or +360m to preview expiry.)"
            )
        elif "speed" in q_lower or "safe" in q_lower or "eta" in q_lower:
            safe_spd = int(worst.get("safe_speed_kmh", 40))
            rec_spd = int(rec.get("safe_speed_kmh", 65))
            worst_score = float(worst.get("max_fog_score", 0.0))
            answer = (
                f"Safe speed drops dynamically via v_safe = v0 * max(0.15, 1 - 0.85 * fog_score). "
                f"On {_shorten_name(worst.get('name', worst_id))} (max fog score {worst_score:.2f}), "
                f"safe speed drops to {safe_spd} km/h, whereas {_shorten_name(rec.get('name', rec_id))} "
                f"supports {rec_spd} km/h. ({hazard_summary})"
            )
        else:
            answer = f"{compare_summary}. Details: {hazard_summary}. {ttl_summary}"

        return {
            "question": q,
            "answer": answer,
            "recommended_route_id": rec_id,
            "one_line_badge": _build_one_line_badge(routes, rec) if routes else "",
            "detailed_reasoning": _build_detailed_reasoning(routes, rec, offset_minutes) if routes else answer,
            "engine": "aws-strands-agents-tool-runtime",
            "tool_trace": list(trace_log),
        }
    finally:
        _ADVISOR_CTX.reset(token)


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for POST /api/advise."""
    body_raw = event.get("body", event)
    body = json.loads(body_raw) if isinstance(body_raw, str) else (body_raw or {})
    routes = body.get("routes", [])
    question = str(body.get("question", "Which route is safest?"))
    offset_minutes = int(body.get("offset_minutes", 0))

    result = handle_followup_question(
        routes=routes,
        question=question,
        offset_minutes=offset_minutes,
    )
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(result),
    }
