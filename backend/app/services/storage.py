"""Private CV file storage. S3 API (MinIO in dev, Cloudflare R2 in production) or a local folder."""

from pathlib import Path

from app.config import settings

_client = None
_bucket_ready = False


def _s3():
    global _client, _bucket_ready
    if _client is None:
        import boto3
        from botocore.config import Config

        _client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
    if not _bucket_ready:
        try:
            _client.head_bucket(Bucket=settings.s3_bucket)
        except Exception:
            _client.create_bucket(Bucket=settings.s3_bucket)
        _bucket_ready = True
    return _client


def _local(key: str) -> Path:
    path = Path(settings.local_storage_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def put(key: str, data: bytes, content_type: str) -> None:
    if settings.storage_backend == "local":
        _local(key).write_bytes(data)
    else:
        _s3().put_object(Bucket=settings.s3_bucket, Key=key, Body=data, ContentType=content_type)


def get(key: str) -> bytes:
    if settings.storage_backend == "local":
        return _local(key).read_bytes()
    return _s3().get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()


def delete(key: str) -> None:
    if settings.storage_backend == "local":
        _local(key).unlink(missing_ok=True)
    else:
        _s3().delete_object(Bucket=settings.s3_bucket, Key=key)
