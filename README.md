# VigilFog

**Fog-aware route guidance for winter highways.** VigilFog combines crowdsourced road observations, computer-vision visibility estimates, and route analysis to help drivers compare corridors when fog conditions vary along the way.

Built for **Winter Hacks — Bharat Builds Tour**.

## The problem

On fog-prone roads, visibility can change quickly between nearby stretches. A route that is fastest under normal conditions may pass through a hazardous fog pocket. Drivers need localized, recent road-condition information alongside route and travel-time context.

VigilFog is a prototype for drivers, commuters, and fleet operators travelling through winter fog corridors. It lets users report fog with a road image, estimates visibility, maps reports to nearby route segments, and compares candidate routes using fog conditions and adjusted travel times.

## How it works

1. A driver submits a road or dashcam image. The browser requests a presigned upload URL and sends the image to S3.
2. An S3 object event invokes a Lambda that analyzes the image with OpenCV and estimates visibility and severity.
3. The report is stored in DynamoDB by Geohash6. Reports are weighted down over time and configured to expire after six hours. Hazardous reports can publish an SNS alert.
4. The route analyzer compares candidate routes with active fog reports and returns route metrics and map overlays.
5. The route advisor provides a concise recommendation and inspectable tool traces in the interface.

VigilFog is a decision-support prototype. Visibility estimates depend on image quality and report freshness; drivers should use their judgment and follow road safety guidance.

## Technology and architecture

- **Frontend:** React, TypeScript, Vite, and a Leaflet-based map interface
- **Backend:** Python, FastAPI local gateway, AWS Lambda handlers, and OpenCV
- **AWS services:** Amazon S3, AWS Lambda, Amazon DynamoDB, Amazon SNS, and API Gateway
- **Infrastructure and local development:** AWS SAM and LocalStack
- **Route and advisory components:** OSRM with corridor fallback data, plus AWS Strands Agents tooling

```mermaid
flowchart LR
    UI[React map interface] --> API[FastAPI local gateway / API Gateway]
    API --> ROUTES[Route analysis Lambda]
    ROUTES --> DDB[(DynamoDB fog reports)]
    ROUTES --> OSRM[OSRM / corridor fallback]
    ROUTES --> ADVISOR[Strands route advisor]
    UI --> PRESIGN[Presign upload Lambda]
    PRESIGN --> S3[(S3 image bucket)]
    S3 --> PROCESS[OpenCV image processing Lambda]
    PROCESS --> DDB
    PROCESS --> SNS[SNS hazard alerts]
    SNS --> UI
```

The AWS resources are defined in [`template.yaml`](template.yaml). Local development uses LocalStack; this repository does not represent a deployed production service.

## Run locally

### Prerequisites

- Docker Desktop
- Python 3.11 or later
- Node.js 18 or later

### Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r backend\requirements.txt
npm --prefix frontend install
Copy-Item .env.example .env
docker compose up -d
.\.venv\Scripts\python.exe scripts\init_localstack.py
.\.venv\Scripts\python.exe scripts\seed_demo_data.py
```

Start the backend and frontend in separate terminals:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.local_gateway:app --port 8000
```

```powershell
npm --prefix frontend run dev
```

Open `http://localhost:5173`.

## Project structure

```text
backend/          API gateway, Lambda handlers, shared logic, and unit tests
frontend/         React and TypeScript application
scripts/          LocalStack initialization, demo data, and pipeline checks
docs/             Architecture diagram and project notes
sample_images/    Sample road images for local demonstration
template.yaml     AWS SAM infrastructure definition
docker-compose.yml LocalStack development environment
```

## Run checks

```powershell
.\.venv\Scripts\pytest.exe backend\tests\test_core.py -v
```

With the backend running, the pipeline check can be run with:

```powershell
.\.venv\Scripts\python.exe scripts\test_pipeline.py
```

## License

No license has been specified yet. Contact the repository owner before reusing or distributing this project.
