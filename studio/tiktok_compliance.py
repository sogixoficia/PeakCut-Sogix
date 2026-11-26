"""TikTok Direct Post creator options and explicit per-video consent.

No HTTP in this module. The queue and upload layer call these checks independently.
"""
from __future__ import annotations

import math
import hashlib
import json
import subprocess
from pathlib import Path


def media_fingerprint(path: Path) -> tuple[str, float]:
    """SHA-256 and probed duration of the actual video, including silent clips."""
    path = Path(path)
    try:
        before = path.stat()
        if before.st_size <= 0:
            raise ValueError("The TikTok video is empty.")
        digest = hashlib.sha256()
        with path.open("rb") as f:
            while block := f.read(1024 * 1024):
                digest.update(block)
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
            capture_output=True, text=True, check=True, timeout=30)
        metadata = json.loads(result.stdout)
        if not any(s.get("codec_type") == "video" for s in metadata.get("streams", [])):
            raise ValueError("The TikTok file has no video track.")
        duration = float(metadata["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Invalid TikTok video duration.")
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("The TikTok video changed while it was being reviewed.")
        return digest.hexdigest(), duration
    except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as exc:
        raise ValueError("Cannot verify the TikTok MP4 file and its duration.") from exc


CHOICES = {"PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"}
BOOLEAN_FIELDS = (
    "allow_comment", "allow_duet", "allow_stitch",
    "brand_organic", "branded_content", "music_confirmed",
    "consent", "rights_confirmed",
)

def sanitized_creator_info(info: dict) -> dict:
    """Public creator restrictions only; never expose TikTok access tokens."""
    return {
        "creator_username": str(info.get("creator_username") or ""),
        "creator_nickname": str(info.get("creator_nickname") or ""),
        "privacy_level_options": [
            p for p in (info.get("privacy_level_options") or []) if p in CHOICES
        ],
        "comment_disabled": info.get("comment_disabled", True),
        "duet_disabled": info.get("duet_disabled", True),
        "stitch_disabled": info.get("stitch_disabled", True),
        "max_video_post_duration_sec": info.get("max_video_post_duration_sec", 0),
    }

def validate_review(info: dict, duration_sec: float, review: dict) -> dict:
    """Return the exact API controls only when a real manual review is valid."""
    if not isinstance(review, dict):
        raise ValueError("Review this TikTok video before posting.")
    opts = sanitized_creator_info(info)
    allowed = opts["privacy_level_options"]
    selected = review.get("privacy_level")
    if not allowed or selected not in allowed or not selected:
        raise ValueError("Select a privacy level allowed by this TikTok account.")
    try:
        duration = float(duration_sec)
        maximum = int(opts["max_video_post_duration_sec"])
    except (TypeError, ValueError, OverflowError):
        raise ValueError("TikTok did not provide a valid video duration limit.") from None
    if not math.isfinite(duration) or duration <= 0 or maximum <= 0 or duration > maximum:
        raise ValueError(f"This clip exceeds the TikTok account video limit ({maximum}s), or has invalid duration.")

    for key in BOOLEAN_FIELDS:
        if type(review.get(key)) is not bool:
            raise ValueError(f"Choose the TikTok setting: {key}.")
    if not (review["consent"] and review["music_confirmed"] and review["rights_confirmed"]):
        raise ValueError("Confirm music use, content rights and consent before uploading to TikTok.")

    for key, disabled in (("allow_comment", "comment_disabled"), ("allow_duet", "duet_disabled"), ("allow_stitch", "stitch_disabled")):
        if review[key] and opts[disabled] is not False:
            raise ValueError(f"TikTok does not allow {key.replace('_', ' ')} for this account.")

    own, branded = review["brand_organic"], review["branded_content"]
    commercial = review.get("commercial_content", False)
    if type(commercial) is not bool or (commercial and not (own or branded)) or (not commercial and (own or branded)):
        raise ValueError("Select a valid commercial content disclosure.")
    if branded and selected == "SELF_ONLY":
        raise ValueError("TikTok paid partnerships cannot use Only me visibility.")

    caption = review.get("caption")
    if not isinstance(caption, str) or len(caption.encode("utf-16-le")) // 2 > 2200:
        raise ValueError("The TikTok caption is invalid or exceeds 2200 characters.")
    if not caption.strip():
        raise ValueError("Review the TikTok caption before posting.")

    return {
        "privacy_level": selected, "caption": caption,
        "disable_comment": not review["allow_comment"],
        "disable_duet": not review["allow_duet"],
        "disable_stitch": not review["allow_stitch"],
        "brand_content_toggle": branded,
        "brand_organic_toggle": own,
    }
