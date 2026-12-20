"""Lambda handler for generating S3 presigned PUT URLs for road fog photos."""

from __future__ import annotations

import json
import uuid
from typing import Any

from aws_lambda_powertools import Logger

from backend.shared.config import S3_BUCKET_NAME, get_s3_client
from backend.shared.geo_utils import encode_geohash6

logger = Logger(service="vigilfog-presign")


def generate_presigned_upload(
    lat: float,
    lng: float,
    corridor_id: str = "custom_pin",
    content_type: str = "image/jpeg",
) -> dict[str, Any]:
    """Generate a LocalStack S3 presigned PUT URL and metadata for a fog photo report."""
    report_id = f"rep_{uuid.uuid4().hex[:8]}"
    geohash6 = encode_geohash6(float(lat), float(lng))
    ext = "png" if "png" in content_type.lower() else "jpg"
    s3_key = f"reports/{geohash6}/{report_id}.{ext}"

    s3 = get_s3_client()
    upload_url = s3.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": S3_BUCKET_NAME,
            "Key": s3_key,
            "ContentType": content_type,
        },
        ExpiresIn=900,
    )

    logger.info(
        "Generated presigned upload URL",
        extra={"report_id": report_id, "geohash6": geohash6, "s3_key": s3_key},
    )
    return {
        "upload_url": upload_url,
        "s3_key": s3_key,
        "s3_bucket": S3_BUCKET_NAME,
        "report_id": report_id,
        "geohash6": geohash6,
        "corridor_id": corridor_id or "custom_pin",
    }


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda / API Gateway entrypoint for POST /api/upload-url."""
    body_raw = event.get("body", event)
    body = json.loads(body_raw) if isinstance(body_raw, str) else (body_raw or {})

    lat = float(body["lat"])
    lng = float(body["lng"])
    corridor_id = str(body.get("corridor_id") or "custom_pin")
    content_type = str(body.get("content_type") or "image/jpeg")

    payload = generate_presigned_upload(
        lat=lat,
        lng=lng,
        corridor_id=corridor_id,
        content_type=content_type,
    )
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(payload),
    }
