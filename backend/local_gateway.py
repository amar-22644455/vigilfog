"""FastAPI local gateway bridging the React frontend with VigilFog Lambda handlers & LocalStack."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.lambdas.corridor_advisor.handler import handle_followup_question  # noqa: E402
from backend.lambdas.presign_upload.handler import generate_presigned_upload  # noqa: E402
from backend.lambdas.process_fog_image.handler import process_uploaded_fog_image  # noqa: E402
from backend.lambdas.route_analyzer.handler import analyze_routes_pipeline  # noqa: E402
from backend.shared.config import SNS_ALERTS_LOG_PATH  # noqa: E402
from backend.shared.route_fetcher import geocode_place  # noqa: E402
from scripts.seed_demo_data import seed_demo_reports  # noqa: E402

app = FastAPI(title="VigilFog Local API Gateway", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "*",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LatLngPlace(BaseModel):
    lat: float
    lng: float
    label: str | None = None


class RouteAnalyzeRequest(BaseModel):
    origin: LatLngPlace = Field(
        default_factory=lambda: LatLngPlace(lat=28.4744, lng=77.5040, label="Greater Noida")
    )
    destination: LatLngPlace = Field(
        default_factory=lambda: LatLngPlace(lat=27.1767, lng=78.0081, label="Agra")
    )
    offset_minutes: int = Field(default=0, ge=0, le=720)


class UploadUrlRequest(BaseModel):
    lat: float
    lng: float
    corridor_id: str = "custom_pin"
    content_type: str = "image/jpeg"


class NotifyUploadRequest(BaseModel):
    s3_key: str
    lat: float
    lng: float
    corridor_id: str = "custom_pin"
    report_id: str | None = None
    s3_bucket: str | None = None


class AdviseRequest(BaseModel):
    question: str
    routes: list[dict[str, Any]] | None = None
    origin: LatLngPlace | None = None
    destination: LatLngPlace | None = None
    offset_minutes: int = Field(default=0, ge=0, le=720)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "vigilfog-local-gateway"}


@app.get("/api/geocode")
def api_geocode(q: str = Query(default="", description="Place name query")) -> dict[str, Any]:
    return {"results": geocode_place(q)}


@app.post("/api/routes/analyze")
def api_routes_analyze(req: RouteAnalyzeRequest) -> dict[str, Any]:
    return analyze_routes_pipeline(
        origin=req.origin.model_dump(),
        destination=req.destination.model_dump(),
        offset_minutes=req.offset_minutes,
    )


@app.post("/api/upload-url")
def api_upload_url(req: UploadUrlRequest) -> dict[str, Any]:
    return generate_presigned_upload(
        lat=req.lat,
        lng=req.lng,
        corridor_id=req.corridor_id,
        content_type=req.content_type,
    )


@app.post("/api/notify-upload")
def api_notify_upload(req: NotifyUploadRequest) -> dict[str, Any]:
    try:
        return process_uploaded_fog_image(
            s3_key=req.s3_key,
            lat=req.lat,
            lng=req.lng,
            corridor_id=req.corridor_id,
            report_id=req.report_id,
            s3_bucket=req.s3_bucket,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/advise")
def api_advise(req: AdviseRequest) -> dict[str, Any]:
    routes = req.routes
    if not routes:
        orig = (
            req.origin.model_dump()
            if req.origin
            else {"lat": 28.4744, "lng": 77.5040, "label": "Greater Noida"}
        )
        dest = (
            req.destination.model_dump()
            if req.destination
            else {"lat": 27.1767, "lng": 78.0081, "label": "Agra"}
        )
        analysis = analyze_routes_pipeline(orig, dest, offset_minutes=req.offset_minutes)
        routes = analysis["routes"]

    return handle_followup_question(
        routes=routes,
        question=req.question,
        offset_minutes=req.offset_minutes,
    )


@app.get("/api/alerts")
def api_alerts(limit: int = Query(default=25, ge=1, le=100)) -> dict[str, Any]:
    alerts: list[dict[str, Any]] = []
    if SNS_ALERTS_LOG_PATH.exists():
        lines = SNS_ALERTS_LOG_PATH.read_text(encoding="utf-8").splitlines()
        for line in reversed(lines):
            line = line.strip()
            if not line:
                continue
            try:
                alerts.append(json.loads(line))
            except json.JSONDecodeError:
                continue
            if len(alerts) >= limit:
                break
    return {"alerts": alerts}


@app.post("/api/demo/reset")
def api_demo_reset() -> dict[str, Any]:
    seeded = seed_demo_reports(reset=True)
    return {"status": "ok", "seeded_count": len(seeded)}
