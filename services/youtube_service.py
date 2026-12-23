import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any, Optional, Tuple
from urllib.parse import urlparse
import yt_dlp

from config import CACHE_DIR, DOWNLOADS_DIR, FFMPEG_PATH
from models.clip import VideoMetadata

logger = logging.getLogger(__name__)


def detect_video_source(url: str) -> str:
    """Detects whether a URL belongs to YouTube or Facebook."""
    raw = (url or "").strip()
    lower = raw.lower()
    if any(host in lower for host in ("facebook.com", "fb.watch", "fb.com")):
        return "facebook"
    return "youtube"


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Extracts the 11-character YouTube video ID from various URL formats."""
    if detect_video_source(url) != "youtube":
        return None
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11}).*",
        r"(?:embed\/|shorts\/|v\/|watch\?v=)([0-9A-Za-z_-]{11})",
        r"^([0-9A-Za-z_-]{11})$",
    ]
    for pattern in patterns:
        match = re.search(pattern, url.strip())
        if match:
            return match.group(1)
    return None


def extract_facebook_video_id(url: str) -> Optional[str]:
    """
    Extracts a deterministic filesystem-safe video ID for a Facebook video/Reel/Watch URL.
    Supports facebook.com/watch/?v=..., /videos/..., /reel/..., /share/v/..., and fb.watch/...
    """
    raw = (url or "").strip()
    if detect_video_source(raw) != "facebook":
        return None
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    if not parsed.netloc:
        return None

    # Try extracting numeric Facebook video/reel/story ID
    numeric_patterns = [
        r"[?&]v=(\d{6,24})",
        r"/(?:videos|reel|reels)/(\d{6,24})",
        r"story_fbid=(\d{6,24})",
    ]
    for pat in numeric_patterns:
        m = re.search(pat, raw)
        if m:
            return f"fb_{m.group(1)}"

    # Fallback for fb.watch/<slug> or /share/v/<slug> links: deterministic hash
    normalized = f"{parsed.netloc.lower()}{parsed.path.rstrip('/')}"
    if parsed.query:
        normalized += f"?{parsed.query}"
    digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]
    return f"fb_{digest}"


def extract_video_identifier(url: str) -> Tuple[str, str, str]:
    """
    Parses a YouTube or Facebook URL and returns (source, video_id, canonical_url).
    Raises ValueError if the URL is not a supported YouTube or Facebook video URL.
    """
    raw = (url or "").strip()
    source = detect_video_source(raw)
    if source == "facebook":
        fb_id = extract_facebook_video_id(raw)
        if not fb_id:
            raise ValueError(f"Invalid Facebook video URL: {url}")
        canonical_url = raw if "://" in raw else f"https://{raw}"
        return "facebook", fb_id, canonical_url

    yt_id = extract_youtube_video_id(raw)
    if not yt_id:
        raise ValueError(f"Invalid YouTube or Facebook URL/ID: {url}")
    return "youtube", yt_id, f"https://www.youtube.com/watch?v={yt_id}"


def extract_video_info(
    url: str,
    progress_cb: Optional[Any] = None,
) -> VideoMetadata:
    """
    Extracts video metadata (title, duration, thumbnail, channel) using yt-dlp
    for both YouTube and public Facebook video/Reel URLs.
    Checks and writes to cache to avoid repeated network requests.
    """
    source, video_id, canonical_url = extract_video_identifier(url)
    source_label = "Facebook" if source == "facebook" else "YouTube"

    if progress_cb:
        progress_cb(5, "Metadata Extraction", f"Looking up {source_label} video ID {video_id}...", "🔍")

    cache_file = CACHE_DIR / f"{video_id}_meta.json"
    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
                cached_data.setdefault("source", source)
                logger.info(f"Loaded cached metadata for {video_id}")
                if progress_cb:
                    progress_cb(15, "Metadata Ready", f"Loaded cached info for '{cached_data.get('title')}'", "⚡")
                return VideoMetadata(**cached_data)
        except Exception as e:
            logger.warning(f"Error reading metadata cache: {e}")

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
    }

    logger.info(f"Fetching metadata for {canonical_url} ({source_label}) via yt-dlp")
    if progress_cb:
        progress_cb(10, "Fetching Metadata", f"Retrieving video details from {source_label}...", "🌐")

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(canonical_url, download=False)
            if not info:
                raise ValueError(f"Could not extract video information from {source_label}")

            duration = float(info.get("duration") or 0.0)
            default_thumb = (
                f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
                if source == "youtube"
                else ""
            )
            thumbnail = info.get("thumbnail") or default_thumb
            title = info.get("title") or "Unknown Video Title"
            channel = info.get("uploader") or info.get("channel") or "Unknown Creator"
            description = info.get("description") or ""

            metadata = VideoMetadata(
                video_id=video_id,
                url=canonical_url,
                title=title,
                duration=duration,
                thumbnail=thumbnail,
                channel=channel,
                description=description[:500] if description else None,
                source=source,
            )

            # Save to cache
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(metadata.model_dump(), f, indent=2, ensure_ascii=False)

            if progress_cb:
                mins = int(duration // 60)
                secs = int(duration % 60)
                progress_cb(18, "Metadata Retrieved", f"Found: '{title}' ({mins}m {secs}s)", "🎬")

            return metadata
    except Exception as e:
        logger.error(f"yt-dlp metadata extraction failed: {e}")
        hint = (
            " (Note: Facebook videos must be public to download without login.)"
            if source == "facebook"
            else ""
        )
        raise RuntimeError(f"Failed to fetch video metadata: {str(e)}{hint}")


def get_or_download_audio_source(
    url: str,
    video_id: str,
    progress_cb: Optional[Any] = None,
) -> Path:
    """
    Downloads audio using yt-dlp into storage/downloads/{video_id}.m4a (or best audio).
    Supports both YouTube and Facebook URLs. Returns the path to the downloaded file.
    """
    output_template = str(DOWNLOADS_DIR / f"{video_id}.%(ext)s")
    target_m4a = DOWNLOADS_DIR / f"{video_id}.m4a"
    target_webm = DOWNLOADS_DIR / f"{video_id}.webm"
    target_mp3 = DOWNLOADS_DIR / f"{video_id}.mp3"
    target_mp4 = DOWNLOADS_DIR / f"{video_id}.mp4"

    for candidate in [target_m4a, target_webm, target_mp3, target_mp4]:
        if candidate.exists() and candidate.stat().st_size > 1024:
            logger.info(f"Reusing existing downloaded audio: {candidate}")
            if progress_cb:
                progress_cb(25, "Audio Ready", f"Reusing previously downloaded audio file", "💾")
            return candidate

    source = detect_video_source(url)
    source_label = "Facebook" if source == "facebook" else "YouTube"
    if progress_cb:
        progress_cb(22, "Downloading Audio", f"Fetching audio stream from {source_label} with yt-dlp...", "📥")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": FFMPEG_PATH,
    }

    target_url = (
        url
        if (url and "://" in url)
        else f"https://www.youtube.com/watch?v={video_id}"
    )
    logger.info(f"Downloading audio for {target_url} to {DOWNLOADS_DIR}")
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([target_url])

    for candidate in DOWNLOADS_DIR.glob(f"{video_id}.*"):
        if candidate.is_file() and candidate.stat().st_size > 1024:
            if progress_cb:
                progress_cb(30, "Audio Downloaded", f"Saved audio: {candidate.name} ({candidate.stat().st_size // 1024} KB)", "✅")
            return candidate

    raise RuntimeError(f"Audio download completed but file not found for video_id {video_id}")
