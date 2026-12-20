"""Lambda handler for S3 ObjectCreated -> OpenCV scoring -> DynamoDB Geohash6 + TTL -> SNS."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import unquote_plus

from aws_lambda_powertools import Logger
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from backend.shared.config import (
    DYNAMODB_TABLE_NAME,
    S3_BUCKET_NAME,
    SNS_ALERTS_LOG_PATH,
    get_dynamodb_resource,
    get_s3_client,
    get_sns_client,
    get_sns_topic_arn,
)
from backend.shared.fog_scorer import score_fog_image
from backend.shared.geo_utils import confidence_style, encode_geohash6

logger = Logger(service="vigilfog-process-image")

TTL_SECONDS = 21600  # 6 hours
ALERT_DEDUP_SECONDS = 3600
SAFE_SPEED_BY_SEVERITY = {"HAZARDOUS": 40, "MODERATE": 60, "CLEAR": 80}
CORRIDOR_NAMES = {
    "yamuna_expressway": "Yamuna Expressway",
    "nh19_mathura_road": "NH-19 near Mathura",
    "eastern_peripheral": "Eastern Peripheral Expressway",
    "custom_pin": "Nearby road",
}


def _to_decimal(val: Any) -> Any:
    if isinstance(val, float):
        return Decimal(str(round(val, 6)))
    if isinstance(val, dict):
        return {k: _to_decimal(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_to_decimal(v) for v in val]
    return val


def _publish_hazard_alert(report: dict[str, Any]) -> str:
    """Publish hazardous fog alert to LocalStack SNS and append to local_sns_alerts.jsonl."""
    topic_arn = get_sns_topic_arn()
    sns = get_sns_client()
    message_text = (
        f"[VigilFog HAZARD] {report.get('corridor_name', report['corridor_id'])}: "
        f"Visibility {report['visibility_meters']}m (score {report['fog_score']:.2f})"
    )
    resp = sns.publish(
        TopicArn=topic_arn,
        Subject=f"VigilFog Hazardous Fog Alert - {report['geohash6']}",
        Message=json.dumps({
            "report_id": report["report_id"],
            "geohash6": report["geohash6"],
            "corridor_id": report["corridor_id"],
            "corridor_name": report.get("corridor_name", report["corridor_id"]),
            "lat": report["lat"],
            "lng": report["lng"],
            "visibility_meters": report["visibility_meters"],
            "safe_speed_kmh": SAFE_SPEED_BY_SEVERITY.get(report["severity"], 60),
            "fog_score": report["fog_score"],
            "report_count": report["report_count"],
            "confidence_label": report["confidence_label"],
            "severity": report["severity"],
            "timestamp_iso": report["timestamp_iso"],
            "summary": message_text,
        }),
    )
    message_id = str(resp.get("MessageId", ""))

    log_entry = {
        "sns_message_id": message_id,
        "topic_arn": topic_arn,
        "timestamp_iso": report["timestamp_iso"],
        "report_id": report["report_id"],
        "geohash6": report["geohash6"],
        "corridor_id": report["corridor_id"],
        "corridor_name": report.get("corridor_name", report["corridor_id"]),
        "lat": report["lat"],
        "lng": report["lng"],
        "visibility_meters": report["visibility_meters"],
        "safe_speed_kmh": SAFE_SPEED_BY_SEVERITY.get(report["severity"], 60),
        "fog_score": report["fog_score"],
        "report_count": report["report_count"],
        "confidence_label": report["confidence_label"],
        "severity": report["severity"],
        "message": message_text,
    }
    SNS_ALERTS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SNS_ALERTS_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry) + "\n")

    logger.warning("Published SNS hazard alert", extra={"sns_message_id": message_id})
    return message_id


def _recent_geohash_reports(table: Any, geohash6: str, now_epoch: int) -> list[dict[str, Any]]:
    """Return distinct reports in this geohash created within the last hour."""
    query: dict[str, Any] = {"KeyConditionExpression": Key("PK").eq(geohash6)}
    recent: dict[str, dict[str, Any]] = {}
    while True:
        response = table.query(**query)
        for item in response.get("Items", []):
            created_epoch = int(item.get("created_epoch", 0))
            expires_at = int(item.get("expires_at", 0))
            age_seconds = now_epoch - created_epoch
            if (
                created_epoch > 0
                and 0 <= age_seconds < ALERT_DEDUP_SECONDS
                and (not expires_at or now_epoch <= expires_at)
                and item.get("report_id")
            ):
                report_id = str(item.get("report_id") or item.get("SK"))
                recent[report_id] = item
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            return list(recent.values())
        query["ExclusiveStartKey"] = last_key


def _claim_hazard_alert_slot(
    table: Any, geohash6: str, processing_epoch: int, report_count: int
) -> tuple[bool, str | None]:
    """Atomically reserve the geohash's one SNS alert slot for the next hour."""
    key = {"PK": geohash6, "SK": "SNS#HAZARDOUS"}
    try:
        table.put_item(
            Item={
                **key,
                "sns_published_epoch": processing_epoch,
                "sns_message_id": "",
                "report_count": report_count,
                "expires_at": processing_epoch + ALERT_DEDUP_SECONDS,
            },
            ConditionExpression="attribute_not_exists(PK) OR sns_published_epoch <= :cutoff",
            ExpressionAttributeValues={":cutoff": processing_epoch - ALERT_DEDUP_SECONDS},
        )
        return True, None
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        existing = table.get_item(Key=key, ConsistentRead=True).get("Item", {})
        return False, str(existing.get("sns_message_id") or "") or None


def _update_local_alert_count(message_id: str | None, report_count: int, confidence_label: str) -> None:
    """Keep the local judge/demo feed's single SNS card in sync with its aggregate count."""
    if not message_id or not SNS_ALERTS_LOG_PATH.exists():
        return
    lines = SNS_ALERTS_LOG_PATH.read_text(encoding="utf-8").splitlines()
    changed = False
    updated_lines: list[str] = []
    for line in lines:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            updated_lines.append(line)
            continue
        if entry.get("sns_message_id") == message_id:
            entry["report_count"] = report_count
            entry["confidence_label"] = confidence_label
            changed = True
        updated_lines.append(json.dumps(entry))
    if changed:
        SNS_ALERTS_LOG_PATH.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")


def process_uploaded_fog_image(
    s3_key: str,
    lat: float,
    lng: float,
    corridor_id: str = "custom_pin",
    report_id: str | None = None,
    s3_bucket: str | None = None,
    created_epoch: int | None = None,
    corridor_name: str | None = None,
) -> dict[str, Any]:
    """Download road photo from S3, run OpenCV DCP scorer, persist to DynamoDB, and notify SNS."""
    bucket = s3_bucket or S3_BUCKET_NAME
    s3 = get_s3_client()
    obj = s3.get_object(Bucket=bucket, Key=s3_key)
    image_bytes = obj["Body"].read()

    cv_result = score_fog_image(image_bytes)

    processing_epoch = int(time.time())
    report_created_epoch = int(created_epoch if created_epoch is not None else processing_epoch)
    expires_at = report_created_epoch + TTL_SECONDS
    ts_iso = datetime.fromtimestamp(report_created_epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rep_id = report_id or f"rep_{uuid.uuid4().hex[:8]}"
    gh6 = encode_geohash6(float(lat), float(lng))

    report = {
        "PK": gh6,
        "SK": f"{ts_iso}#{rep_id}",
        "GSI1PK": corridor_id or "custom_pin",
        "GSI1SK": ts_iso,
        "report_id": rep_id,
        "lat": round(float(lat), 6),
        "lng": round(float(lng), 6),
        "geohash6": gh6,
        "corridor_id": corridor_id or "custom_pin",
        "corridor_name": corridor_name or CORRIDOR_NAMES.get(corridor_id or "custom_pin", "Nearby road"),
        "s3_bucket": bucket,
        "s3_key": s3_key,
        "fog_score": cv_result["fog_score"],
        "visibility_meters": cv_result["visibility_meters"],
        "severity": cv_result["severity"],
        "report_count": 1,
        "segment_color": confidence_style(1, float(cv_result["fog_score"]))[0],
        "confidence_label": confidence_style(1, float(cv_result["fog_score"]))[1],
        "metrics": cv_result["metrics"],
        "timestamp_iso": ts_iso,
        "created_epoch": report_created_epoch,
        "expires_at": expires_at,
    }

    ddb = get_dynamodb_resource()
    table = ddb.Table(DYNAMODB_TABLE_NAME)
    table.put_item(Item=_to_decimal(report))

    sns_message_id: str | None = None
    sns_deduplicated = False
    recent_reports = _recent_geohash_reports(table, gh6, processing_epoch)
    report_count = len(recent_reports)
    report["report_count"] = report_count
    report["segment_color"], report["confidence_label"] = confidence_style(
        report_count, float(report["fog_score"])
    )
    table.update_item(
        Key={"PK": gh6, "SK": report["SK"]},
        UpdateExpression="SET report_count = :count, segment_color = :color, confidence_label = :label",
        ExpressionAttributeValues={
            ":count": report_count,
            ":color": report["segment_color"],
            ":label": report["confidence_label"],
        },
    )
    if report["severity"] == "HAZARDOUS":
        recent_hazardous = [item for item in recent_reports if item.get("severity") == "HAZARDOUS"]
        previous_alert = next(
            (
                item for item in recent_hazardous
                if int(item.get("sns_published_epoch", 0)) > 0
                and 0 <= processing_epoch - int(item["sns_published_epoch"]) < ALERT_DEDUP_SECONDS
            ),
            None,
        )
        if previous_alert:
            sns_message_id = str(previous_alert.get("sns_message_id") or "") or None
            sns_deduplicated = True
            table.update_item(
                Key={"PK": previous_alert["PK"], "SK": previous_alert["SK"]},
                UpdateExpression=(
                    "SET latest_report_id = :report_id, latest_report_epoch = :report_epoch, "
                    "latest_visibility_meters = :visibility, report_count = :count, "
                    "confidence_label = :label, segment_color = :color"
                ),
                ExpressionAttributeValues={
                    ":report_id": rep_id,
                    ":report_epoch": processing_epoch,
                    ":visibility": report["visibility_meters"],
                    ":count": report_count,
                    ":label": report["confidence_label"],
                    ":color": report["segment_color"],
                },
            )
            table.update_item(
                Key={"PK": gh6, "SK": report["SK"]},
                UpdateExpression="SET sns_deduplicated = :yes, sns_reference_report_id = :anchor",
                ExpressionAttributeValues={":yes": True, ":anchor": previous_alert.get("report_id", "")},
            )
            _update_local_alert_count(sns_message_id, report_count, report["confidence_label"])
        elif report_count >= 3:
            claimed, existing_message_id = _claim_hazard_alert_slot(
                table, gh6, processing_epoch, report_count
            )
            if claimed:
                sns_message_id = _publish_hazard_alert(report)
                table.update_item(
                    Key={"PK": gh6, "SK": "SNS#HAZARDOUS"},
                    UpdateExpression="SET sns_message_id = :message_id, report_count = :count",
                    ExpressionAttributeValues={
                        ":message_id": sns_message_id or "",
                        ":count": report_count,
                    },
                )
                table.update_item(
                    Key={"PK": gh6, "SK": report["SK"]},
                    UpdateExpression=(
                        "SET sns_message_id = :message_id, sns_published_epoch = :published_epoch, "
                        "report_count = :count, confidence_label = :label, segment_color = :color"
                    ),
                    ExpressionAttributeValues={
                        ":message_id": sns_message_id or "",
                        ":published_epoch": processing_epoch,
                        ":count": report_count,
                        ":label": report["confidence_label"],
                        ":color": report["segment_color"],
                    },
                )
            else:
                sns_message_id = existing_message_id
                sns_deduplicated = True
                table.update_item(
                    Key={"PK": gh6, "SK": "SNS#HAZARDOUS"},
                    UpdateExpression="SET report_count = :count",
                    ExpressionAttributeValues={":count": report_count},
                )

    logger.info(
        "Processed fog image",
        extra={
            "report_id": rep_id,
            "geohash6": gh6,
            "severity": report["severity"],
            "visibility_meters": report["visibility_meters"],
        },
    )

    return {
        "report_id": rep_id,
        "geohash6": gh6,
        "corridor_id": report["corridor_id"],
        "corridor_name": report["corridor_name"],
        "lat": report["lat"],
        "lng": report["lng"],
        "s3_bucket": bucket,
        "s3_key": s3_key,
        "fog_score": report["fog_score"],
        "visibility_meters": report["visibility_meters"],
        "safe_speed_kmh": SAFE_SPEED_BY_SEVERITY.get(report["severity"], 60),
        "severity": report["severity"],
        "report_count": report["report_count"],
        "segment_color": report["segment_color"],
        "confidence_label": report["confidence_label"],
        "metrics": report["metrics"],
        "timestamp_iso": ts_iso,
        "created_epoch": report_created_epoch,
        "expires_at": expires_at,
        "sns_message_id": sns_message_id,
        "sns_deduplicated": sns_deduplicated,
    }


def lambda_handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint supporting S3 ObjectCreated events and direct HTTP bridge calls."""
    if "Records" in event and event["Records"]:
        results = []
        for rec in event["Records"]:
            s3_info = rec.get("s3", {})
            bucket = s3_info.get("bucket", {}).get("name", S3_BUCKET_NAME)
            key = unquote_plus(s3_info.get("object", {}).get("key", ""))
            meta = rec.get("metadata", {})
            lat = float(meta.get("lat", 28.1289))
            lng = float(meta.get("lng", 77.5580))
            corridor_id = str(meta.get("corridor_id", "yamuna_expressway"))
            results.append(
                process_uploaded_fog_image(
                    s3_key=key,
                    lat=lat,
                    lng=lng,
                    corridor_id=corridor_id,
                    s3_bucket=bucket,
                )
            )
        return {"statusCode": 200, "body": json.dumps({"processed": results})}

    body_raw = event.get("body", event)
    body = json.loads(body_raw) if isinstance(body_raw, str) else (body_raw or {})
    result = process_uploaded_fog_image(
        s3_key=str(body["s3_key"]),
        lat=float(body["lat"]),
        lng=float(body["lng"]),
        corridor_id=str(body.get("corridor_id") or "custom_pin"),
        report_id=body.get("report_id"),
        s3_bucket=body.get("s3_bucket"),
    )
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"},
        "body": json.dumps(result),
    }
