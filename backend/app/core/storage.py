"""Object storage behind a small interface (brief §2): Supabase Storage's S3 API in
production, RustFS locally/CI, swappable to R2/S3 by configuration only.

Files are never public. The app hands out short-lived presigned GET URLs (5 minutes by
default). Presigning uses S3_PUBLIC_ENDPOINT_URL, the address the *browser* can reach,
which differs from the in-cluster endpoint locally (http://storage:9000 vs localhost:9000).
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

SIGNED_URL_SECONDS = 300


class StorageError(RuntimeError):
    """Storage is unreachable or refused the operation."""


class Storage(Protocol):
    def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, bucket: str, key: str) -> bytes: ...
    def signed_url(
        self,
        bucket: str,
        key: str,
        *,
        expires: int = SIGNED_URL_SECONDS,
        filename: str | None = None,
        download: bool = False,
        content_type: str | None = None,
    ) -> str: ...
    def ensure_bucket(self, bucket: str) -> None: ...


def _client(endpoint: str | None, settings: Settings) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 2, "mode": "standard"},
            connect_timeout=5,
            read_timeout=20,
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


@dataclass
class S3Storage:
    settings: Settings

    def __post_init__(self) -> None:
        self._internal = _client(self.settings.s3_endpoint_url, self.settings)
        self._public = _client(
            self.settings.s3_public_endpoint_url or self.settings.s3_endpoint_url, self.settings
        )

    def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        try:
            self._internal.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"put failed: {type(exc).__name__}") from exc

    def get(self, bucket: str, key: str) -> bytes:
        try:
            response = self._internal.get_object(Bucket=bucket, Key=key)
            body: bytes = response["Body"].read()
            return body
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"get failed: {type(exc).__name__}") from exc

    def signed_url(
        self,
        bucket: str,
        key: str,
        *,
        expires: int = SIGNED_URL_SECONDS,
        filename: str | None = None,
        download: bool = False,
        content_type: str | None = None,
    ) -> str:
        params: dict[str, str] = {"Bucket": bucket, "Key": key}
        if filename:
            disposition = "attachment" if download else "inline"
            params["ResponseContentDisposition"] = f'{disposition}; filename="{filename}"'
        if content_type:
            params["ResponseContentType"] = content_type
        url: str = self._public.generate_presigned_url(
            "get_object", Params=params, ExpiresIn=expires
        )
        return url

    def ensure_bucket(self, bucket: str) -> None:
        try:
            self._internal.head_bucket(Bucket=bucket)
        except ClientError:
            self._internal.create_bucket(Bucket=bucket)


@lru_cache
def get_storage() -> Storage:
    return S3Storage(get_settings())
