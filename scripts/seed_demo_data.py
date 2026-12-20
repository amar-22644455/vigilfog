"""Seed realistic NCR-Agra fog reports through the S3 -> OpenCV -> DynamoDB -> SNS pipeline."""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.lambdas.process_fog_image.handler import process_uploaded_fog_image  # noqa: E402
from backend.shared.config import (  # noqa: E402
    DYNAMODB_TABLE_NAME,
    S3_BUCKET_NAME,
    SNS_ALERTS_LOG_PATH,
    get_dynamodb_resource,
    get_s3_client,
)
from backend.shared.geo_utils import encode_geohash6, haversine_km  # noqa: E402
from backend.shared.route_fetcher import fetch_routes  # noqa: E402

SAMPLE_IMAGES_DIR = PROJECT_ROOT / "sample_images"

DEMO_POINTS = [
    {
        "lat": 28.25,
        "lng": 77.55,
        "corridor_id": "yamuna_expressway",
        "corridor_name": "Yamuna Expressway",
        "image": "moderate_fog.jpg",
        "route_fraction": 0.22,
        "report_count": 1,
    },
    {
        "lat": 28.10,
        "lng": 77.57,
        "corridor_id": "yamuna_expressway",
        "corridor_name": "Yamuna Expressway",
        "image": "moderate_fog.jpg",
        "route_fraction": 0.32,
        "report_count": 2,
    },
    {
        "lat": 27.95,
        "lng": 77.62,
        "corridor_id": "yamuna_expressway",
        "corridor_name": "Yamuna Expressway",
        "image": "dense_fog.jpg",
        "route_fraction": 0.42,
        "report_count": 4,
    },
    {
        "lat": 27.80,
        "lng": 77.68,
        "corridor_id": "yamuna_expressway",
        "corridor_name": "Yamuna Expressway",
        "image": "dense_fog.jpg",
        "route_fraction": 0.52,
        "report_count": 6,
    },
    {
        "lat": 27.8910,
        "lng": 77.3720,
        "corridor_id": "nh19_mathura_road",
        "corridor_name": "NH-19 near Mathura",
        "image": "clear_road.jpg",
        "age_minutes": 10,
    },
    {
        "lat": 27.4924,
        "lng": 77.6737,
        "corridor_id": "nh19_mathura_road",
        "corridor_name": "NH-19 near Mathura",
        "image": "clear_road.jpg",
        "age_minutes": 8,
    },
    {
        "lat": 28.1487,
        "lng": 77.3320,
        "corridor_id": "eastern_peripheral",
        "corridor_name": "Eastern Peripheral Expressway",
        "image": "clear_road.jpg",
        "age_minutes": 14,
    },
]


def clear_demo_state() -> int:
    """Delete all items from VigilFogReports and truncate local SNS alert log."""
    ddb = get_dynamodb_resource()
    table = ddb.Table(DYNAMODB_TABLE_NAME)
    deleted = 0
    scan_kwargs: dict[str, Any] = {}
    while True:
        resp = table.scan(**scan_kwargs)
        items = resp.get("Items", [])
        if items:
            with table.batch_writer() as batch:
                for item in items:
                    batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
                    deleted += 1
        last_key = resp.get("LastEvaluatedKey")
        if not last_key:
            break
        scan_kwargs["ExclusiveStartKey"] = last_key

    if SNS_ALERTS_LOG_PATH.exists():
        SNS_ALERTS_LOG_PATH.unlink()
    return deleted


def seed_demo_reports(reset: bool = True) -> list[dict[str, Any]]:
    """Upload sample road images to LocalStack S3 and process them into DynamoDB + SNS."""
    if reset:
        clear_demo_state()

    s3 = get_s3_client()
    now_epoch = int(time.time())
    seeded: list[dict[str, Any]] = []

    yamuna = fetch_routes(
        {"lat": 28.4744, "lng": 77.5040}, {"lat": 27.1767, "lng": 78.0081}
    )
    yamuna_route = next((r for r in yamuna if "yamuna" in r.get("corridor_id", "").lower()), yamuna[0] if yamuna else None)
    yamuna_points = DEMO_POINTS[:4]
    if yamuna_route:
        route_coords = yamuna_route["coords"]
        # Place the dense reports at actual sampled route positions so the demo is
        # stable whether the OSRM request or the checked-in corridor fallback wins.
        edge_lengths = [
            haversine_km(a[0], a[1], b[0], b[1])
            for a, b in zip(route_coords, route_coords[1:])
        ]
        total_length = max(0.001, sum(edge_lengths))
        for point in yamuna_points:
            fraction = float(point["route_fraction"])
            target = total_length * fraction
            traversed = 0.0
            for edge_index, edge_length in enumerate(edge_lengths):
                if traversed + edge_length >= target:
                    ratio = (target - traversed) / max(0.001, edge_length)
                    a, b = route_coords[edge_index], route_coords[edge_index + 1]
                    point["lat"] = a[0] + (b[0] - a[0]) * ratio
                    point["lng"] = a[1] + (b[1] - a[1]) * ratio
                    break
                traversed += edge_length
    expanded_points: list[dict[str, Any]] = []
    for group_index, point in enumerate(yamuna_points):
        for report_index in range(int(point["report_count"])):
            expanded_points.append({
                **point,
                "age_minutes": group_index * 5 + report_index * 5,
            })
    expanded_points.extend(DEMO_POINTS[4:])

    for pt in expanded_points:
        img_path = SAMPLE_IMAGES_DIR / pt["image"]
        image_bytes = img_path.read_bytes()
        rep_id = f"rep_{uuid.uuid4().hex[:8]}"
        gh6 = encode_geohash6(pt["lat"], pt["lng"])
        s3_key = f"reports/{gh6}/{rep_id}.jpg"

        s3.put_object(
            Bucket=S3_BUCKET_NAME,
            Key=s3_key,
            Body=image_bytes,
            ContentType="image/jpeg",
        )
        res = process_uploaded_fog_image(
            s3_key=s3_key,
            lat=pt["lat"],
            lng=pt["lng"],
            corridor_id=pt["corridor_id"],
            report_id=rep_id,
            s3_bucket=S3_BUCKET_NAME,
            created_epoch=now_epoch - int(pt["age_minutes"]) * 60,
            corridor_name=pt["corridor_name"],
        )
        seeded.append(res)
        print(
            f"Seeded {res['corridor_name']} ({res['geohash6']}): "
            f"{res['severity']} | {res['visibility_meters']}m | "
            f"reports={res['report_count']} | sns={res['sns_message_id'] or 'none'}"
        )

    return seeded


if __name__ == "__main__":
    results = seed_demo_reports(reset=True)
    print(f"Total seeded reports: {len(results)}")
