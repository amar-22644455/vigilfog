# VigilFog — Google Maps-Style Fog Navigation + Hybrid AWS Strands AI

> **Winter Hacks | Bharat Builds Tour (WeMakeDevs × AWS)**  
> Real-time, crowdsourced winter highway fog visibility overlays, Fog-Adjusted ETAs, and proactive AWS Strands AI route guidance—running 100% locally on **LocalStack** and **AWS SAM** with zero cloud cost.

See [docs/demo_script.md](docs/demo_script.md) for the under-three-minute walkthrough plan.

---

## Problem Statement

Every winter across North Indian expressways (Yamuna Expressway, NH-19, Eastern Peripheral), dense localized fog banks reduce visibility below 50 meters. Standard navigation apps still route drivers along the shortest path with zero visibility awareness, leading to sudden slowdowns and highway pileups.

**VigilFog** upgrades the familiar Google Maps directions experience:
1. Drivers upload road/dashcam photos straight to **S3 via presigned URLs**.
2. An **OpenCV Dark Channel Prior + Contrast & Edge Attenuation Lambda** computes visibility in meters (`CLEAR`, `MODERATE`, `HAZARDOUS`).
3. Reports are indexed in **DynamoDB by Geohash6** with **exponential time-decay ($T_{1/2} = 90\text{ min}$)** and **6-hour TTL auto-expiry**, and hazardous cells trigger **SNS alerts**.
4. **Hybrid AI UX (Zero Clutter):** Whenever routes load, photos upload, or the time-decay slider moves, an **AWS Strands Agent** runs in Auto-Pilot mode to attach a crisp **1-line recommendation badge** onto the safest route card—while clicking **`View AI Reasoning`** opens an inspection drawer displaying live `@tool` call traces against DynamoDB.

---

## Where AWS Fits

| AWS Open-Source / Service | Role in VigilFog | Implementation |
| :--- | :--- | :--- |
| **LocalStack (`4.4.0`)** | Local AWS cloud emulation (`S3`, `DynamoDB`, `SNS`, `Lambda`, `API Gateway`, `STS`) | [docker-compose.yml](docker-compose.yml) |
| **AWS SAM (`template.yaml`)** | Serverless Infrastructure-as-Code & S3→Lambda event wiring | [template.yaml](template.yaml) |
| **AWS Strands Agents SDK** | Auto-Pilot 1-line route badge + Judge Mode `@tool` call trace & follow-up Q&A | [corridor_advisor/handler.py](backend/lambdas/corridor_advisor/handler.py) |
| **AWS Lambda Powertools** | Structured JSON logging across Lambda handlers | `backend/lambdas/*/handler.py` |
| **Amazon S3 (Presigned PUT)** | Direct browser road-photo upload with CORS | [presign_upload/handler.py](backend/lambdas/presign_upload/handler.py) |
| **AWS Lambda (OpenCV CV)** | Dark Channel Prior + Contrast/Edge fog visibility scoring | [process_fog_image/handler.py](backend/lambdas/process_fog_image/handler.py), [fog_scorer.py](backend/shared/fog_scorer.py) |
| **Amazon DynamoDB (Geohash6 + TTL)** | Spatial `PK=geohash6`, `CorridorIndex` GSI, `expires_at` 6h TTL | [init_localstack.py](scripts/init_localstack.py), [geo_utils.py](backend/shared/geo_utils.py) |
| **Amazon SNS** | Publishes hazardous visibility alerts (`<100m`) + `local_sns_alerts.jsonl` feed | [process_fog_image/handler.py](backend/lambdas/process_fog_image/handler.py) |

---

## Architecture

See the full Mermaid diagram in [docs/architecture.mmd](docs/architecture.mmd).

```text
React/Leaflet UI (:5173)
  ├─► FastAPI Gateway (:8000) ─► PresignUpload Lambda ─► LocalStack S3 (:4566)
  │                                                          │ (ObjectCreated)
  │                                                          ▼
  │                                               OpenCV Visibility Lambda
  │                                                 ├─► DynamoDB (Geohash6 + TTL)
  │                                                 └─► SNS Hazard Alerts
  └─► RouteAnalyzer Lambda ─► OSRM / corridors.json + DynamoDB Geohash6 Intersection
                           └─► AWS Strands CorridorAdvisor (@tool trace + 1-line badge)
```

---

## 5-Command LocalStack Quickstart

Prerequisites: Docker Desktop (with WSL 2 on Windows), Python 3.11+, Node.js 18+.

### PowerShell (Windows)
```powershell
docker compose up -d
.\.venv\Scripts\python.exe scripts\init_localstack.py
.\.venv\Scripts\python.exe scripts\seed_demo_data.py
Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","backend.local_gateway:app","--port","8000"
npm --prefix frontend run dev
```

*(First-time setup: `python -m venv .venv`, `.\.venv\Scripts\pip.exe install -r backend\requirements.txt`, `cd frontend && npm install`, and copy `.env.example` to `.env`.)*

Open **`http://localhost:5173`**.

---

## Verification & Tests

```powershell
# Phase 2 unit tests (OpenCV scoring, Geohash6 decay, route intersection, OSRM fallback)
.\.venv\Scripts\pytest.exe backend\tests\test_core.py -v

# Phase 5 end-to-end integration tests (with uvicorn running on :8000)
.\.venv\Scripts\python.exe scripts\test_pipeline.py
```

---

## Demo Walkthrough

Follow [docs/demo_script.md](docs/demo_script.md) for the timed **2:45** hackathon recording script.
