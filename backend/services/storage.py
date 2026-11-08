from pathlib import Path
import mimetypes

from backend.config import Settings


def client(settings: Settings):
    import boto3
    from botocore.config import Config
    return boto3.client("s3", endpoint_url=settings.s3_endpoint_url or None, region_name=settings.s3_region,
                        config=Config(connect_timeout=5, read_timeout=60, retries={"max_attempts": 2, "mode": "standard"}))


def archive_audio(settings: Settings, path: Path, key: str) -> str | None:
    if not settings.s3_bucket:
        return None
    # Private bucket policy is required; no public ACL is ever set.
    client(settings).upload_file(str(path), settings.s3_bucket, key,
                                 ExtraArgs={"ContentType": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                                            "CacheControl": "private, no-store"})
    return key


def audio_url(settings: Settings, key: str) -> str:
    # Use the same bounded practice-session lifetime as local media tickets.
    # A five-minute URL can expire before a longer recording needs its next
    # range request, leaving playback and seeking broken mid-session.
    return client(settings).generate_presigned_url("get_object", Params={"Bucket": settings.s3_bucket, "Key": key}, ExpiresIn=settings.playback_ticket_seconds)


def delete_audio(settings: Settings, key: str | None) -> None:
    if key and settings.s3_bucket:
        client(settings).delete_object(Bucket=settings.s3_bucket, Key=key)
