"""Shared AWS Boto3 client configuration pointed at LocalStack."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

AWS_ENDPOINT_URL: str | None = os.getenv("AWS_ENDPOINT_URL", "http://localhost:4566") or None
AWS_DEFAULT_REGION: str = os.getenv("AWS_DEFAULT_REGION", "ap-south-1")
AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "test")
AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "test")

S3_BUCKET_NAME: str = os.getenv("S3_BUCKET_NAME", "vigilfog-uploads")
DYNAMODB_TABLE_NAME: str = os.getenv("DYNAMODB_TABLE_NAME", "VigilFogReports")
SNS_TOPIC_NAME: str = os.getenv("SNS_TOPIC_NAME", "vigilfog-hazard-alerts")

OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")

SNS_ALERTS_LOG_PATH: Path = PROJECT_ROOT / "local_sns_alerts.jsonl"


def _common_kwargs() -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "region_name": AWS_DEFAULT_REGION,
        "aws_access_key_id": AWS_ACCESS_KEY_ID,
        "aws_secret_access_key": AWS_SECRET_ACCESS_KEY,
    }
    if AWS_ENDPOINT_URL:
        kwargs["endpoint_url"] = AWS_ENDPOINT_URL
    return kwargs


def get_s3_client():
    """Return a Boto3 S3 client configured with path-style addressing for LocalStack."""
    s3_config = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
    )
    return boto3.client("s3", config=s3_config, **_common_kwargs())


def get_dynamodb_resource():
    """Return a Boto3 DynamoDB service resource pointed at LocalStack."""
    return boto3.resource("dynamodb", **_common_kwargs())


def get_dynamodb_client():
    """Return a Boto3 DynamoDB low-level client pointed at LocalStack."""
    return boto3.client("dynamodb", **_common_kwargs())


def get_sns_client():
    """Return a Boto3 SNS client pointed at LocalStack."""
    return boto3.client("sns", **_common_kwargs())


def get_sns_topic_arn() -> str:
    """Idempotently resolve or create the VigilFog hazard SNS topic ARN."""
    sns = get_sns_client()
    response = sns.create_topic(Name=SNS_TOPIC_NAME)
    return response["TopicArn"]
