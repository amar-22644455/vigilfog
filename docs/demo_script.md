# VigilFog — 2:45 Hackathon Demo Script

**Target Runtime:** 2 minutes 45 seconds (1080p screen recording + voiceover)  
**Pre-Flight Setup:** LocalStack (`:4566`), FastAPI (`:8000`), and Vite (`:5173`) already running with seeded demo data. Keep `template.yaml` and `docs/architecture.mmd` open in VS Code tabs, and `sample_images/dense_fog.jpg` handy in File Explorer.

---

## 0:00–0:25 — Hook: The North Indian Winter Highway Fog Problem
* **Visual:** Show standard Google Maps-style view on `http://localhost:5173` (`Greater Noida → Agra`).
* **Narration:**
  > "Every winter across North India—on the Yamuna Expressway and Delhi–Agra corridors—dense fog drops visibility below 50 meters and triggers multi-vehicle pileups. Standard maps still recommend the shortest highway with zero visibility context. Meet **VigilFog**: Google Maps-style navigation upgraded with live crowdsourced fog intelligence and an autonomous AWS Strands AI advisor."

## 0:25–0:55 — AWS Open-Source Stack (100% Local, Zero Cloud Cost)
* **Visual:** Switch briefly to `template.yaml` and `docs/architecture.mmd`.
* **Narration:**
  > "VigilFog is built on AWS open-source tooling running 100% locally via **LocalStack** and **AWS SAM**: drivers upload road photos straight to **S3** via presigned URLs, an **OpenCV Dark Channel Prior Lambda** computes visibility in meters, **DynamoDB** indexes reports by **Geohash6** with exponential time-decay and a **6-hour TTL**, **SNS** fires hazard alerts, and **AWS Strands Agents** evaluates alternate routes automatically."

## 0:55–1:45 — Live Demo: Route Search + Real-Time Fog Photo Upload
* **Visual:**
  1. Switch back to the VigilFog browser tab (`Greater Noida → Agra`). Click **"Find Safe Route"**.
  2. Click anywhere along Yamuna Expressway (or click **`+ Report Road Fog`** → select `Yamuna Expy (Jewar)`), choose `sample_images/dense_fog.jpg`, and click **Analyze & Report Fog**.
  3. Point to the 3-step live AWS pipeline (`Presigned URL` → `LocalStack S3 PUT` → `OpenCV + DynamoDB + SNS`) showing `~40m` visibility and `HAZARDOUS`.
  4. Watch the Yamuna Expressway segment paint **RED (`#EF4444`)**, **Fog-Adjusted ETA** jump above the crossed-out normal ETA, the **SNS Alerts** badge increment, and the **proactive 1-line AI badge** update automatically on **NH-19**.
* **Narration:**
  > "Searching Greater Noida to Agra immediately pulls real multi-route polylines. Now let's report fresh fog on Yamuna Expressway using a dashcam photo. The browser uploads straight to LocalStack S3 via a presigned URL; our OpenCV Lambda scores Dark Channel Prior, contrast loss, and edge sharpness—detecting 40-meter visibility (`HAZARDOUS`). Instantly, Yamuna Expressway turns red, safe speed drops, LocalStack SNS publishes an alert, and our Auto-Pilot Strands badge recommends NH-19 automatically—zero chatbot typing required."

## 1:45–2:25 — Judge Mode ("View AI Reasoning") & Time-Decay Simulator
* **Visual:**
  1. Click **`View AI Reasoning →`** inside the emerald Auto-Pilot badge on the NH-19 route card.
  2. Expand the `@tool` call cards (`query_route_geohash_hazards`, `compare_alternate_corridors`, `check_ttl_clearing_forecast`) showing real DynamoDB latencies and counts.
  3. Click the quick chip **`"When will Yamuna fog clear?"`**.
  4. Close/minimize or keep watching the map while dragging the bottom **Time-Decay Simulator** slider from **`+0m`** → **`+180m`** → **`+360m (TTL Expired)`**.
* **Narration:**
  > "For full transparency, clicking **View AI Reasoning** reveals the AWS Strands Agent's live `@tool` execution trace against DynamoDB—showing exact Geohash6 queries, corridor comparisons, and latencies—plus optional follow-up Q&A. Finally, sliding our Time-Decay Simulator demonstrates exponential fog decay ($T_{1/2} = 90\text{ min}$) until reports auto-expire at 6 hours via DynamoDB TTL."

## 2:25–2:45 — Wrap-Up
* **Visual:** Pan cleanly across the clear route map and show the `SNS Alerts` feed.
* **Narration:**
  > "VigilFog runs end-to-end on a single laptop with zero AWS billing, and deploys straight to production AWS with `sam build && sam deploy`. Safer winter highways, powered by AWS open-source tools. Thank you!"
