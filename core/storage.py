from __future__ import annotations

import os
from typing import Optional


def _get_env(name: str, default: Optional[str] = None) -> Optional[str]:
    return os.getenv(name, default)


def generate_presigned_s3_url(
    key: str,
    *,
    bucket: Optional[str] = None,
    expires: int = 600,
    region: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    response_content_disposition: Optional[str] = None,
) -> Optional[str]:
    """Generate a time-limited pre-signed S3 URL for GET.

    Returns None if boto3 is not installed or required env is missing.

    Expected env vars (optional, can also be passed explicitly):
      - AWS_S3_BUCKET or AWS_STORAGE_BUCKET_NAME
      - AWS_REGION
      - AWS_S3_ENDPOINT_URL (for MinIO or custom)
      - AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY (standard AWS auth)
    """
    bucket = bucket or _get_env("AWS_S3_BUCKET") or _get_env("AWS_STORAGE_BUCKET_NAME")
    region = region or _get_env("AWS_REGION")
    endpoint_url = endpoint_url or _get_env("AWS_S3_ENDPOINT_URL")
    if not bucket:
        return None
    try:
        import boto3  # type: ignore
        from botocore.config import Config  # type: ignore
    except Exception:
        return None

    session = boto3.session.Session(region_name=region) if region else boto3.session.Session()
    client_kwargs = {"service_name": "s3"}
    if region:
        client_kwargs["region_name"] = region
    if endpoint_url:
        client_kwargs["endpoint_url"] = endpoint_url
    # Use path-style addressing for MinIO if endpoint_url is set
    if endpoint_url:
        client_kwargs["config"] = Config(s3={"addressing_style": "path"})

    try:
        s3 = session.client(**client_kwargs)
        params = {"Bucket": bucket, "Key": key}
        if response_content_disposition:
            params["ResponseContentDisposition"] = response_content_disposition
        url = s3.generate_presigned_url(
            ClientMethod="get_object",
            Params=params,
            ExpiresIn=int(expires),
        )
        return url
    except Exception:
        return None


def presign_receipt_url(booking_id: str, *, expires: int = 600) -> Optional[str]:
    """Convenience wrapper for receipts path.

    Object key convention: receipts/{booking_id}.pdf
    """
    key = f"receipts/{booking_id}.pdf"
    return generate_presigned_s3_url(key=key, expires=expires)


def generate_presigned_s3_put(
    *,
    key: str,
    content_type: str,
    content_length: int,
    expires: int = 600,
    cache_control: Optional[str] = None,
    sse: Optional[str] = None,
    bucket: Optional[str] = None,
    region: Optional[str] = None,
    endpoint_url: Optional[str] = None,
) -> Optional[str]:
    """Generate a pre-signed PUT URL for direct upload to S3.

    - No ACL is set (Bucket owner enforced + CloudFront OAC recommended)
    - CacheControl and ContentType are signed to be enforced by client
    - ServerSideEncryption (SSE-S3) optionally enforced when provided
    """
    bucket = bucket or _get_env("AWS_S3_BUCKET") or _get_env("AWS_STORAGE_BUCKET_NAME")
    region = region or _get_env("AWS_REGION") or _get_env("AWS_S3_REGION")
    endpoint_url = endpoint_url or _get_env("AWS_S3_ENDPOINT_URL")
    if not bucket:
        return None
    try:
        import boto3  # type: ignore
        from botocore.config import Config  # type: ignore
    except Exception:
        return None

    session = boto3.session.Session(region_name=region) if region else boto3.session.Session()
    client_kwargs = {"service_name": "s3"}
    if region:
        client_kwargs["region_name"] = region
    if endpoint_url:
        client_kwargs["endpoint_url"] = endpoint_url
        client_kwargs["config"] = Config(s3={"addressing_style": "path"})

    try:
        s3 = session.client(**client_kwargs)
        params = {
            "Bucket": bucket,
            "Key": key,
            "ContentType": content_type,
        }
        if cache_control:
            params["CacheControl"] = cache_control
        if sse:
            # e.g., 'AES256' for SSE-S3
            params["ServerSideEncryption"] = sse
        url = s3.generate_presigned_url(
            ClientMethod="put_object",
            Params=params,
            ExpiresIn=int(expires),
        )
        return url
    except Exception:
        return None


def public_cdn_url_for_key(key: str) -> Optional[str]:
    """Build a public URL for an object key.

    Preference order:
    1) `AWS_S3_CUSTOM_DOMAIN` (CDN/custom domain)
    2) `AWS_S3_PUBLIC_BASE_URL` (explicit base override)
    3) Bucket virtual-hosted style: https://{bucket}.s3.amazonaws.com/{key}

    Returns None if there is not enough configuration to build a URL.
    """
    clean_key = key.lstrip("/")
    cdn = (_get_env("AWS_S3_CUSTOM_DOMAIN") or "").strip()
    if cdn:
        cdn = cdn.rstrip("/")
        return f"https://{cdn}/{clean_key}"

    base = (_get_env("AWS_S3_PUBLIC_BASE_URL") or "").strip()
    if base:
        base = base.rstrip("/")
        return f"{base}/{clean_key}"

    bucket = (_get_env("AWS_S3_BUCKET") or _get_env("AWS_STORAGE_BUCKET_NAME") or "").strip()
    if not bucket:
        return None
    return f"https://{bucket}.s3.amazonaws.com/{clean_key}"
