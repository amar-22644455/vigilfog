"""Idempotent LocalStack provisioning script for S3 (+CORS), DynamoDB (+GSI +TTL), and SNS."""

from __future__ import annotations

import sys
from pathlib import Path

from botocore.exceptions import ClientError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.shared.config import (  # noqa: E402
    AWS_DEFAULT_REGION,
    DYNAMODB_TABLE_NAME,
    S3_BUCKET_NAME,
    SNS_TOPIC_NAME,
    get_dynamodb_client,
    get_s3_client,
    get_sns_client,
)


def ensure_s3_bucket() -> None:
    """Create the S3 upload bucket if missing and apply browser-compatible CORS rules."""
    s3 = get_s3_client()
    try:
        s3.head_bucket(Bucket=S3_BUCKET_NAME)
    except ClientError:
        create_kwargs: dict = {"Bucket": S3_BUCKET_NAME}
        if AWS_DEFAULT_REGION != "us-east-1":
            create_kwargs["CreateBucketConfiguration"] = {
                "LocationConstraint": AWS_DEFAULT_REGION
            }
        s3.create_bucket(**create_kwargs)

    s3.put_bucket_cors(
        Bucket=S3_BUCKET_NAME,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedHeaders": ["*"],
                    "AllowedMethods": ["GET", "PUT", "HEAD", "POST"],
                    "AllowedOrigins": ["*"],
                    "ExposeHeaders": ["ETag"],
                    "MaxAgeSeconds": 3600,
                }
            ]
        },
    )
    print(f"S3 bucket ready: {S3_BUCKET_NAME}")


def ensure_dynamodb_table() -> None:
    """Create VigilFogReports DynamoDB table with CorridorIndex GSI and expires_at TTL."""
    ddb = get_dynamodb_client()
    existing_tables = ddb.list_tables().get("TableNames", [])

    if DYNAMODB_TABLE_NAME not in existing_tables:
        ddb.create_table(
            TableName=DYNAMODB_TABLE_NAME,
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
                {"AttributeName": "GSI1PK", "AttributeType": "S"},
                {"AttributeName": "GSI1SK", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "CorridorIndex",
                    "KeySchema": [
                        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        waiter = ddb.get_waiter("table_exists")
        waiter.wait(TableName=DYNAMODB_TABLE_NAME)

    ttl_desc = ddb.describe_time_to_live(TableName=DYNAMODB_TABLE_NAME).get(
        "TimeToLiveDescription", {}
    )
    if ttl_desc.get("TimeToLiveStatus") not in ("ENABLED", "ENABLING"):
        ddb.update_time_to_live(
            TableName=DYNAMODB_TABLE_NAME,
            TimeToLiveSpecification={
                "Enabled": True,
                "AttributeName": "expires_at",
            },
        )
    print(f"DynamoDB table + TTL ready: {DYNAMODB_TABLE_NAME}")


def ensure_sns_topic() -> str:
    """Create the VigilFog hazard alert SNS topic idempotently and return its ARN."""
    sns = get_sns_client()
    response = sns.create_topic(Name=SNS_TOPIC_NAME)
    topic_arn = response["TopicArn"]
    print(f"SNS topic ARN ready: {topic_arn}")
    return topic_arn


def main() -> None:
    """Provision all LocalStack resources for VigilFog."""
    ensure_s3_bucket()
    ensure_dynamodb_table()
    ensure_sns_topic()


if __name__ == "__main__":
    main()
