"""Official YouTube metadata only. Never fetch media from arbitrary URLs."""
import re
from urllib.parse import parse_qs, urlparse

import httpx

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


class YouTubeError(Exception):
    def __init__(self, message: str, status_code: int = 422):
        self.message = message
        self.status_code = status_code


def parse_youtube_url(value: str) -> str:
    value = value.strip()
    if "://" not in value:
        value = "https://" + value
    try:
        url = urlparse(value)
        if url.scheme not in {"http", "https"} or url.username or url.password or url.port not in {None, 80, 443}:
            raise ValueError()
        parts = url.path.strip("/").split("/")
        if url.hostname in {"youtu.be", "www.youtu.be"} and len(parts) == 1:
            video_id = parts[0]
        elif url.hostname in HOSTS:
            if url.path == "/watch":
                ids = parse_qs(url.query).get("v", [])
                video_id = ids[0] if len(ids) == 1 else ""
            elif len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
                video_id = parts[1]
            else:
                video_id = ""
        else:
            video_id = ""
        if not VIDEO_ID.fullmatch(video_id):
            raise ValueError()
        return video_id
    except (ValueError, TypeError):
        raise YouTubeError("Enter a valid YouTube watch, short, embed, or youtu.be URL.") from None


def duration_seconds(value: str) -> int | None:
    match = re.fullmatch(r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value)
    if not match:
        return None
    d, h, m, s = (int(part or 0) for part in match.groups())
    return d * 86400 + h * 3600 + m * 60 + s


async def resolve_youtube(value: str, api_key: str) -> dict:
    video_id = parse_youtube_url(value)
    result = {
        "video_id": video_id,
        "embed_url": f"https://www.youtube.com/embed/{video_id}?enablejsapi=1",
        "title": None, "channel": None, "duration": None, "thumbnail": None,
        "description": None, "metadata_available": False, "metadata_status": "unconfigured",
        "message": "Video loaded. To analyze the chords and lyrics, upload an audio recording you have permission to use.",
        "metadata_message": "Metadata requires a configured YouTube Data API key. Availability is checked by the embedded player.",
    }
    if not api_key:
        return result
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            response = await client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet,contentDetails,status", "id": video_id, "key": api_key},
            )
    except httpx.RequestError:
        raise YouTubeError("YouTube metadata is temporarily unavailable. Please try again.", 502) from None
    if response.status_code == 403:
        try:
            reason = response.json()["error"]["errors"][0]["reason"]
        except (ValueError, KeyError, IndexError):
            reason = ""
        if reason in {"quotaExceeded", "dailyLimitExceeded"}:
            result["metadata_message"] = "YouTube API quota reached. Embedded playback may still be available."
            result["metadata_status"] = "quota_exceeded"
            return result
        raise YouTubeError("YouTube metadata access is not configured correctly. Check the server API key.", 502)
    if response.status_code != 200:
        raise YouTubeError("YouTube metadata could not be retrieved. Please try again later.", 502)
    try:
        items = response.json().get("items", [])
        if not items:
            raise YouTubeError("This YouTube video is unavailable, private, or removed.", 404)
        video = items[0]
        if video.get("status", {}).get("embeddable") is False:
            raise YouTubeError("This video's owner does not allow embedded playback.", 422)
        snippet = video.get("snippet", {})
        thumbnails = snippet.get("thumbnails", {})
        thumb = thumbnails.get("high") or thumbnails.get("medium") or thumbnails.get("default") or {}
        result.update(
            title=snippet.get("title"), channel=snippet.get("channelTitle"),
            description=snippet.get("description", "")[:10000],
            duration=duration_seconds(video.get("contentDetails", {}).get("duration", "")),
            thumbnail=thumb.get("url"), metadata_available=True, metadata_message=None, metadata_status="available",
        )
        return result
    except (ValueError, TypeError, KeyError):
        raise YouTubeError("YouTube returned an invalid metadata response.", 502) from None
