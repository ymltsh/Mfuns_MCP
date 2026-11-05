"""Read-only handoff from MFuns playback metadata to an optional ASR tool."""
from __future__ import annotations

import ipaddress
import math
import re
from urllib.parse import urlsplit


def resource_type(item: dict, fallback: str = "article") -> str:
    for field in ("resource_type", "type"):
        if field == "type" and fallback == "feed":
            return "feed"  # Feed subtype must not be confused with a video resource type.
        value = item.get(field)
        if value in (1, "1", "video"):
            return "video"
        if value in (0, "0", "article"):
            return "article"
        if value in (4, "4", "feed"):
            return "feed"
    return fallback


def _public_mp4(candidate: dict) -> bool:
    url = candidate.get("url")
    if not isinstance(url, str) or len(url) > 8192 or "\\" in url or any(ord(c) < 33 or ord(c) > 126 for c in url):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if parsed.scheme not in {"http", "https"} or not host or parsed.username is not None or parsed.password is not None or parsed.fragment:
            return False
        if parsed.port not in {None, 80 if parsed.scheme == "http" else 443}:
            return False
        if host == "localhost" or host.endswith((".localhost", ".local")):
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if ":" in host or re.fullmatch(r"[0-9.]+", host):
                return False
        else:
            if not address.is_global or address.is_multicast or address.is_reserved:
                return False
        extension = parsed.path.lower()
        fmt = str(candidate.get("format") or "").lower()
        if extension.endswith((".m3u8", ".mpd")) or fmt in {"m3u8", "hls", "dash", "mpd"}:
            return False
        return fmt == "mp4" or extension.endswith(".mp4")
    except ValueError:
        return False


def _number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError):
        return None


def _quality(candidate):
    # ASR needs the audio; prefer the lowest stated resolution, then file size.
    match = re.search(r"(\d+)\s*[pP]", str(candidate.get("name") or ""))
    height = _number(candidate.get("height")) or (int(match[1]) if match else float("inf"))
    size = _number(candidate.get("size")) or float("inf")
    return height, size


def build_video_media(data, resource_id: int, part: int = 1) -> dict:
    result = {
        "schema_version": 1,
        "resource_type": "video", "resource_id": resource_id,
        "page_url": f"https://m.mfuns.net/video/{resource_id}",
        "part": part, "status": "unavailable",
        "evidence": "playback_metadata_only_not_watched",
    }
    videos = data.get("videos") if isinstance(data, dict) else None
    if not isinstance(videos, list) or not videos:
        result["reason"] = "no_playback_parts"
        return result
    result["part_count"] = len(videos)
    if not isinstance(part, int) or part < 1 or part > len(videos):
        result["reason"] = "part_out_of_range"
        return result
    selected = videos[part - 1]
    if not isinstance(selected, dict):
        result["reason"] = "invalid_part_metadata"
        return result
    result["part_title"] = str(selected.get("title") or f"P{part}")[:200]
    candidates = selected.get("video_url") or []
    if isinstance(candidates, dict):
        candidates = [candidates]
    if not isinstance(candidates, list):
        candidates = []
    candidates = [c for c in candidates if isinstance(c, dict) and _public_mp4(c)]
    if not candidates:
        result["reason"] = "no_public_mp4_candidate"
        return result
    candidate = min(candidates, key=_quality)
    url = candidate["url"]  # Keep auth_key and percent encoding byte-for-byte.
    result.update(
        status="candidate", url=url, format="mp4",
        media_host=urlsplit(url).hostname,
        quality=str(candidate.get("name") or candidate.get("label") or "")[:80],
        duration_seconds=_number(candidate.get("duration")),
        size_bytes=_number(candidate.get("size")),
        next_tool={"name": "transcribe_video", "arguments": {"url": url}},
        warnings=["not_transcribed_yet", "signed_url_may_expire", "asr_will_validate_host_and_limits", "untrusted_media_metadata"],
    )
    return result


async def fetch_video_media(client, resource_id: int, part: int = 1) -> dict:
    if resource_id <= 0 or part <= 0:
        return {"schema_version": 1, "status": "unavailable", "reason": "invalid_resource_id_or_part"}
    # Only this documented API path is requested. No media download or ASR call.
    data = await client.get("/v1/video/getPlayAddress", id=resource_id)
    return build_video_media(data, resource_id, part)
