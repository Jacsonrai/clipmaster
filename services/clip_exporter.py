import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional
import yt_dlp

from config import (
    ACTIVE_LOGO_PATH,
    ANALYSES_DIR,
    CACHE_DIR,
    DOWNLOADS_DIR,
    EXPORTS_DIR,
    FFMPEG_PATH,
    TRANSCRIPTS_DIR,
)
from services.facecam_detector import detect_facecam_cached, detect_facecam_region
from utils.ffmpeg_utils import has_video_stream, render_clip_video
from utils.visual_hook_ass import generate_clip_ass_file

logger = logging.getLogger(__name__)


def _resolve_video_url(video_id: str, url: Optional[str] = None) -> str:
    """Resolves the source URL for a video_id (supports YouTube & Facebook via cached metadata)."""
    if url and "://" in url:
        return url
    import json
    for path in (CACHE_DIR / f"{video_id}_meta.json", ANALYSES_DIR / f"{video_id}.json"):
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                found_url = data.get("url") or data.get("metadata", {}).get("url")
                if found_url and "://" in found_url:
                    return found_url
            except Exception:
                pass
    return f"https://www.youtube.com/watch?v={video_id}"


def ensure_video_source(video_id: str, url: Optional[str] = None) -> Path:
    """
    Ensures that a video file with an actual video stream exists locally in DOWNLOADS_DIR.
    If only audio exists or no video exists, downloads the video using yt-dlp.
    """
    # Check if a video file already exists and has a video stream
    candidates = [
        DOWNLOADS_DIR / f"{video_id}_video.mp4",
        DOWNLOADS_DIR / f"{video_id}.mp4",
        DOWNLOADS_DIR / f"{video_id}_video.webm",
        DOWNLOADS_DIR / f"{video_id}.mkv",
        DOWNLOADS_DIR / f"{video_id}.webm",
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.stat().st_size > 1024 * 50:
            if has_video_stream(str(candidate)):
                logger.info(f"Reusing existing video file with video stream: {candidate}")
                return candidate
            else:
                logger.info(f"Candidate {candidate} has no video stream (audio-only). Skipping.")

    # Video needs to be downloaded
    target_url = _resolve_video_url(video_id, url=url)
    output_template = str(DOWNLOADS_DIR / f"{video_id}_video.%(ext)s")
    logger.info(f"Downloading video source for {video_id} from {target_url}...")

    ydl_opts = {
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
        "outtmpl": output_template,
        "quiet": True,
        "no_warnings": True,
        "ffmpeg_location": FFMPEG_PATH,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([target_url])
    except Exception as e:
        logger.error(f"yt-dlp video download error: {e}")
        # Try fallback format
        fallback_opts = {
            "format": "best",
            "outtmpl": output_template,
            "quiet": True,
            "no_warnings": True,
            "ffmpeg_location": FFMPEG_PATH,
        }
        with yt_dlp.YoutubeDL(fallback_opts) as ydl:
            ydl.download([target_url])

    # Check for downloaded video files
    for file in DOWNLOADS_DIR.glob(f"{video_id}_video.*"):
        if file.is_file() and has_video_stream(str(file)):
            logger.info(f"Video download successful: {file}")
            return file

    for file in DOWNLOADS_DIR.glob(f"{video_id}.*"):
        if file.is_file() and has_video_stream(str(file)):
            logger.info(f"Found downloaded video file: {file}")
            return file

    raise RuntimeError(f"Could not locate or download video file with video stream for {video_id}")


def _lookup_clip_metadata(video_id: str, clip_id: str) -> Dict[str, Any]:
    """Looks up saved clip hook & transcript text from storage/analyses/{video_id}.json."""
    analysis_path = ANALYSES_DIR / f"{video_id}.json"
    if not analysis_path.exists():
        return {}
    try:
        import json
        with open(analysis_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for c in data.get("clips", []):
            if c.get("id") == clip_id:
                return c
    except Exception as e:
        logger.warning(f"Could not read clip metadata for {video_id}/{clip_id}: {e}")
    return {}


def export_clip(
    video_id: str,
    clip_id: str,
    start_time: float,
    end_time: float,
    title: Optional[str] = "clip",
    format_type: str = "shorts_vertical",
    video_url: Optional[str] = None,
    use_logo: bool = False,
    logo_position: str = "top_right",
    logo_opacity: float = 0.9,
    use_visual_hook: bool = False,
    hook_text: Optional[str] = None,
    hook_accent_color: str = "yellow",
    hook_duration: float = 3.8,
    use_captions: bool = False,
    facecam_placement: str = "top",
    facecam_corner: str = "auto",
) -> Dict[str, Any]:
    """
    Exports a single clip to MP4 using FFmpeg.
    Supported format_types:
      - 'shorts_vertical' (9:16 blurred bg)
      - 'crop_vertical' (9:16 crop)
      - 'facecam_split' (9:16 split screen: streamer facecam top/bottom + gameplay)
      - 'original' (16:9)
    Optionally overlays active watermark logo, kinetic Visual Hook text, and/or dynamic spoken captions.
    """
    if end_time <= start_time:
        raise ValueError("End time must be greater than start time")

    video_source = ensure_video_source(video_id, url=video_url)

    # Detect streamer facecam if split-screen mode requested
    effective_format = format_type
    facecam_detected = False
    cam_rect = None
    video_dims = None
    facecam_box_info = None
    clean_placement = "bottom" if (facecam_placement or "").lower() == "bottom" else "top"

    if format_type == "facecam_split":
        cam_info = detect_facecam_region(
            video_path=str(video_source),
            start_time=start_time,
            end_time=end_time,
            corner_override=facecam_corner or "auto",
        )
        # For short clips or borderline detections, cross-check whole video (streamer cam position is steady)
        if (facecam_corner or "auto") == "auto" and (not cam_info.detected or cam_info.confidence < 0.92):
            full_info = detect_facecam_region(
                video_path=str(video_source),
                corner_override="auto",
            )
            if full_info.detected and full_info.confidence > cam_info.confidence:
                cam_info = full_info
        if cam_info.detected and cam_info.width > 0 and cam_info.height > 0:
            facecam_detected = True
            cam_rect = (cam_info.x, cam_info.y, cam_info.width, cam_info.height)
            video_dims = (cam_info.video_width, cam_info.video_height)
            facecam_box_info = cam_info.to_dict()
        else:
            # No streamer facecam available -> fallback to 9:16 Blur BG
            logger.info(f"No facecam detected for {video_id}/{clip_id}; falling back to shorts_vertical")
            effective_format = "shorts_vertical"

    # Sanitize title for filename
    clean_title = re.sub(r"[^\w\-]", "_", title or "clip")[:30].strip("_") or "clip"
    clean_clip_id = clip_id.replace("clip_", "")[:8]
    logo_tag = "_logo" if use_logo and ACTIVE_LOGO_PATH.exists() else ""
    hook_tag = "_hook" if use_visual_hook else ""
    cap_tag = "_cap" if use_captions else ""
    cam_tag = f"_cam_{clean_placement}" if effective_format == "facecam_split" else ""
    filename = f"{clean_title}_{clean_clip_id}_{effective_format}{cam_tag}{logo_tag}{hook_tag}{cap_tag}.mp4"
    output_path = EXPORTS_DIR / filename

    resolved_logo = str(ACTIVE_LOGO_PATH) if use_logo and ACTIVE_LOGO_PATH.exists() else None

    # Generate ASS overlay file if Visual Hook or Dynamic Captions are enabled
    ass_file_path: Optional[Path] = None
    if use_visual_hook or use_captions:
        clip_meta = _lookup_clip_metadata(video_id, clip_id)
        transcript_path = TRANSCRIPTS_DIR / f"{video_id}.json"
        ass_file_path = EXPORTS_DIR / f".tmp_{clean_clip_id}_{effective_format}.ass"
        generate_clip_ass_file(
            output_ass_path=ass_file_path,
            format_type=effective_format,
            clip_duration=end_time - start_time,
            use_visual_hook=use_visual_hook,
            hook_text=hook_text,
            clip_hook=clip_meta.get("hook"),
            clip_title=title or clip_meta.get("title"),
            clip_transcript_text=clip_meta.get("transcript_text"),
            hook_accent_color=hook_accent_color,
            hook_duration=hook_duration,
            use_captions=use_captions,
            transcript_path=transcript_path if transcript_path.exists() else None,
            clip_start=start_time,
            clip_end=end_time,
            facecam_placement=clean_placement,
        )

    logger.info(
        f"Starting export for clip {clip_id} ({start_time}s to {end_time}s) "
        f"[format={effective_format}, facecam={facecam_detected}/{clean_placement}, "
        f"logo={bool(resolved_logo)}, hook={use_visual_hook}, captions={use_captions}] -> {output_path.name}"
    )
    try:
        success = render_clip_video(
            input_video=str(video_source),
            output_path=str(output_path),
            start_time=start_time,
            end_time=end_time,
            format_type=effective_format,
            logo_path=resolved_logo,
            logo_position=logo_position,
            logo_opacity=logo_opacity,
            ass_path=str(ass_file_path) if ass_file_path else None,
            cam_rect=cam_rect,
            video_dims=video_dims,
            facecam_placement=clean_placement,
        )
    finally:
        if ass_file_path and ass_file_path.exists():
            try:
                ass_file_path.unlink()
            except Exception:
                pass

    if not success or not output_path.exists():
        raise RuntimeError(f"FFmpeg failed to render clip {clip_id}")

    file_size_mb = round(output_path.stat().st_size / (1024 * 1024), 2)
    duration = round(end_time - start_time, 2)

    return {
        "status": "completed",
        "clip_id": clip_id,
        "title": title,
        "file_name": filename,
        "file_path": str(output_path),
        "download_url": f"/api/clips/download/{filename}",
        "duration": duration,
        "size_mb": file_size_mb,
        "format_type": effective_format,
        "requested_format": format_type,
        "facecam_detected": facecam_detected,
        "facecam_placement": clean_placement if facecam_detected else None,
        "facecam_box": facecam_box_info,
        "has_logo": bool(resolved_logo),
        "has_visual_hook": bool(use_visual_hook),
        "has_captions": bool(use_captions),
    }


def export_batch_clips(
    video_id: str,
    format_type: str = "shorts_vertical",
    clip_ids: Optional[List[str]] = None,
    use_logo: bool = False,
    logo_position: str = "top_right",
    logo_opacity: float = 0.9,
    use_visual_hook: bool = False,
    hook_accent_color: str = "yellow",
    hook_duration: float = 3.8,
    use_captions: bool = False,
    facecam_placement: str = "top",
    facecam_corner: str = "auto",
) -> Dict[str, Any]:
    """
    Exports multiple clips and creates a .zip archive for one-click downloading.
    """
    analysis_path = ANALYSES_DIR / f"{video_id}.json"
    if not analysis_path.exists():
        raise ValueError(f"No analysis found for video_id {video_id}")

    import json
    with open(analysis_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    all_clips = data.get("clips", [])
    if clip_ids:
        target_clips = [c for c in all_clips if c.get("id") in clip_ids]
    else:
        # Default to selected clips, or all clips if none selected
        selected = [c for c in all_clips if c.get("selected")]
        target_clips = selected if selected else all_clips

    if not target_clips:
        raise ValueError("No clips to export")

    exported = []
    for c in target_clips:
        res = export_clip(
            video_id=video_id,
            clip_id=c.get("id"),
            start_time=c.get("start_time"),
            end_time=c.get("end_time"),
            title=c.get("title"),
            format_type=format_type,
            use_logo=use_logo,
            logo_position=logo_position,
            logo_opacity=logo_opacity,
            use_visual_hook=use_visual_hook,
            hook_accent_color=hook_accent_color,
            hook_duration=hook_duration,
            use_captions=use_captions,
            facecam_placement=facecam_placement,
            facecam_corner=facecam_corner,
        )
        exported.append(res)

    # Create zip archive of exported clips
    clean_vid_title = re.sub(r"[^\w\-]", "_", data.get("metadata", {}).get("title", video_id))[:25].strip("_")
    zip_name = f"{clean_vid_title}_{format_type}_clips.zip"
    zip_path = EXPORTS_DIR / zip_name

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for item in exported:
            fpath = Path(item["file_path"])
            if fpath.exists():
                zip_file.write(fpath, arcname=fpath.name)

    zip_size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)

    return {
        "status": "completed",
        "video_id": video_id,
        "total_exported": len(exported),
        "format_type": format_type,
        "zip_name": zip_name,
        "zip_download_url": f"/api/clips/download/{zip_name}",
        "zip_size_mb": zip_size_mb,
        "clips": exported,
    }
