import json
import logging
import re
from pathlib import Path
from typing import Any, Optional
import yt_dlp

from config import CACHE_DIR, DOWNLOADS_DIR, FFMPEG_PATH
from models.clip import VideoMetadata

logger = logging.getLogger(__name__)


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Extracts the 11-character YouTube video ID from various URL formats."""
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


def extract_video_info(
    url: str,
    progress_cb: Optional[Any] = None,
) -> VideoMetadata:
    """
    Extracts video metadata (title, duration, thumbnail, channel) using yt-dlp.
    Checks and writes to cache to avoid repeated network requests.
    """
    video_id = extract_youtube_video_id(url)
    if not video_id:
        raise ValueError(f"Invalid YouTube URL or ID: {url}")

    if progress_cb:
        progress_cb(5, "Metadata Extraction", f"Looking up video ID {video_id}...", "🔍")

    cache_file = CACHE_DIR / f"{video_id}_meta.json"
    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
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

    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    logger.info(f"Fetching metadata for {canonical_url} via yt-dlp")
    if progress_cb:
        progress_cb(10, "Fetching Metadata", f"Retrieving video details from YouTube...", "🌐")

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(canonical_url, download=False)
            if not info:
                raise ValueError("Could not extract video information from YouTube")

            duration = float(info.get("duration") or 0.0)
            thumbnail = info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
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
            )

            # Save to cache
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(metadata.model_dump(), f, indent=2)

            if progress_cb:
                mins = int(duration // 60)
                secs = int(duration % 60)
                progress_cb(18, "Metadata Retrieved", f"Found: '{title}' ({mins}m {secs}s)", "🎬")

            return metadata
    except Exception as e:
        logger.error(f"yt-dlp metadata extraction failed: {e}")
        raise RuntimeError(f"Failed to fetch video metadata: {str(e)}")


def get_or_download_audio_source(
    url: str,
    video_id: str,
    progress_cb: Optional[Any] = None,
) -> Path:
    """
    Downloads audio using yt-dlp into storage/downloads/{video_id}.m4a (or best audio).
    Returns the path to the downloaded file.
    """
    output_template = str(DOWNLOADS_DIR / f"{video_id}.%(ext)s")
    target_m4a = DOWNLOADS_DIR / f"{video_id}.m4a"
    target_webm = DOWNLOADS_DIR / f"{video_id}.webm"
    target_mp3 = DOWNLOADS_DIR / f"{video_id}.mp3"

    for candidate in [target_m4a, target_webm, target_mp3]:
        if candidate.exists() and candidate.stat().st_size > 1024:
            logger.info(f"Reusing existing downloaded audio: {candidate}")
            if progress_cb:
                progress_cb(25, "Audio Ready", f"Reusing previously downloaded audio file", "💾")
            return candidate

    if progress_cb:
        progress_cb(22, "Downloading Audio", "Fetching audio stream from YouTube with yt-dlp...", "📥")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": FFMPEG_PATH,
    }

    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    logger.info(f"Downloading audio for {canonical_url} to {DOWNLOADS_DIR}")
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([canonical_url])

    for candidate in DOWNLOADS_DIR.glob(f"{video_id}.*"):
        if candidate.is_file() and candidate.stat().st_size > 1024:
            if progress_cb:
                progress_cb(30, "Audio Downloaded", f"Saved audio: {candidate.name} ({candidate.stat().st_size // 1024} KB)", "✅")
            return candidate

    raise RuntimeError(f"Audio download completed but file not found for video_id {video_id}")
