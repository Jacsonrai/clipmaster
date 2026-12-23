import logging
import subprocess
from typing import Optional
from config import FFMPEG_PATH, FFPROBE_PATH

logger = logging.getLogger(__name__)


def check_ffmpeg_installed() -> bool:
    """Verifies that ffmpeg binary exists and runs properly."""
    try:
        res = subprocess.run(
            [FFMPEG_PATH, "-version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        return res.returncode == 0
    except Exception as e:
        logger.warning(f"FFmpeg check failed: {e}")
        return False


def check_ffprobe_installed() -> bool:
    """Verifies that ffprobe binary exists and runs properly."""
    try:
        res = subprocess.run(
            [FFPROBE_PATH, "-version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=5,
        )
        return res.returncode == 0
    except Exception as e:
        logger.warning(f"FFprobe check failed: {e}")
        return False


def extract_audio_from_video(
    video_input: str,
    output_wav_path: str,
    timeout: int = 180,
) -> bool:
    """
    Extracts audio from a video file or stream URL into a 16kHz mono 16-bit WAV file.
    This format is optimal for Whisper speech recognition.
    """
    cmd = [
        FFMPEG_PATH,
        "-y",
        "-i", video_input,
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        output_wav_path,
    ]
    try:
        logger.info(f"Extracting audio with command: {' '.join(cmd)}")
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        if res.returncode != 0:
            logger.error(f"FFmpeg failed with code {res.returncode}: {res.stderr}")
            return False
        return True
    except subprocess.TimeoutExpired:
        logger.error(f"FFmpeg timed out after {timeout}s")
        return False
    except Exception as e:
        logger.error(f"FFmpeg audio extraction error: {e}")
        return False


def get_media_duration(input_path: str) -> Optional[float]:
    """Uses ffprobe to obtain media duration in seconds."""
    cmd = [
        FFPROBE_PATH,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        input_path,
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return float(res.stdout.strip())
        return None
    except Exception as e:
        logger.warning(f"Could not probe duration for {input_path}: {e}")
        return None


def format_timestamp(seconds: float) -> str:
    """Formats seconds into MM:SS or HH:MM:SS."""
    seconds = max(0.0, float(seconds))
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def has_video_stream(input_path: str) -> bool:
    """Uses ffprobe to check if media file contains at least one video stream."""
    cmd = [
        FFPROBE_PATH,
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_name",
        "-of", "default=noprint_wrappers=1:nokey=1",
        input_path,
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        return res.returncode == 0 and bool(res.stdout.strip())
    except Exception as e:
        logger.warning(f"Could not check video stream for {input_path}: {e}")
        return False


def render_clip_video(
    input_video: str,
    output_path: str,
    start_time: float,
    end_time: float,
    format_type: str = "shorts_vertical",
    logo_path: Optional[str] = None,
    logo_position: str = "top_right",
    logo_opacity: float = 0.9,
    ass_path: Optional[str] = None,
    cam_rect: Optional[tuple] = None,
    video_dims: Optional[tuple] = None,
    facecam_placement: str = "top",
    timeout: int = 300,
) -> bool:
    """
    Cuts and re-encodes a video segment using FFmpeg.
    Supported format_types:
      - 'shorts_vertical': 1080x1920 9:16 with blurred video background and centered sharp 16:9 video
      - 'crop_vertical': 1080x1920 9:16 center-cropped video
      - 'facecam_split': 1080x1920 9:16 split screen (streamer facecam on top/bottom + gameplay on the other)
      - 'original': Original aspect ratio trimmed video
    Optionally overlays a watermark logo and/or burns an ASS subtitle file (Visual Hook & Captions).
    """
    import os
    from utils.visual_hook_ass import escape_ffmpeg_filter_path

    duration = max(0.1, end_time - start_time)
    has_logo = bool(logo_path and os.path.isfile(logo_path))
    has_ass = bool(ass_path and os.path.isfile(ass_path))
    ass_filter = f"ass='{escape_ffmpeg_filter_path(ass_path)}'" if has_ass else ""
    logo_opacity = max(0.1, min(1.0, float(logo_opacity or 0.9)))

    # Determine positioning coordinates
    if format_type in ["shorts_vertical", "crop_vertical", "facecam_split"]:
        positions = {
            "top_right": "W-w-40:40",
            "top_left": "40:40",
            "bottom_right": "W-w-40:H-h-240",
            "bottom_left": "40:H-h-240",
        }
        logo_scale = 180
    else:
        positions = {
            "top_right": "W-w-30:30",
            "top_left": "30:30",
            "bottom_right": "W-w-30:H-h-30",
            "bottom_left": "30:H-h-30",
        }
        logo_scale = 140

    pos_expr = positions.get(logo_position, positions["top_right"])

    cmd = [
        FFMPEG_PATH,
        "-y",
        "-ss", f"{start_time:.3f}",
        "-t", f"{duration:.3f}",
        "-i", input_video,
    ]

    if has_logo:
        cmd.extend(["-i", logo_path])

    if format_type == "facecam_split" and cam_rect and len(cam_rect) == 4:
        cx, cy, cw, ch = [int(v) for v in cam_rect]
        cam_h = 820
        play_h = 1100

        # Shift gameplay horizontal crop away from the cam box so the cam isn't duplicated
        play_crop_x = "(iw-1080)/2"
        if video_dims and video_dims[0] > 0:
            vw = float(video_dims[0])
            cam_center_x = cx + cw / 2.0
            if cam_center_x < vw * 0.45:
                cam_right_norm = min(0.48, (cx + cw) / vw)
                play_crop_x = f"min(iw-1080,max((iw-1080)/2,iw*{cam_right_norm:.4f}))"
            elif cam_center_x > vw * 0.55:
                cam_left_norm = max(0.52, cx / vw)
                play_crop_x = f"max(0,min((iw-1080)/2,iw*{cam_left_norm:.4f}-1080))"

        cam_chain = (
            f"[0:v]crop={cw}:{ch}:{cx}:{cy},"
            f"scale=1080:{cam_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:{cam_h},setsar=1[cam];"
        )
        play_chain = (
            f"[0:v]scale=1080:{play_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:{play_h}:x='{play_crop_x}':y='(ih-{play_h})/2',setsar=1[play];"
        )
        if facecam_placement == "bottom":
            seam_y = play_h - 2
            stack_chain = (
                f"[play][cam]vstack=inputs=2,"
                f"drawbox=x=0:y={seam_y}:w=1080:h=4:color=black@0.85:t=fill"
            )
        else:
            seam_y = cam_h - 2
            stack_chain = (
                f"[cam][play]vstack=inputs=2,"
                f"drawbox=x=0:y={seam_y}:w=1080:h=4:color=black@0.85:t=fill"
            )

        if has_logo:
            filter_str = (
                cam_chain + play_chain + stack_chain + "[base];"
                f"[1:v]scale={logo_scale}:-1,format=rgba,colorchannelmixer=aa={logo_opacity:.2f}[logo];"
                f"[base][logo]overlay={pos_expr}[vpre]"
            )
        else:
            filter_str = cam_chain + play_chain + stack_chain + "[vpre]"

        if has_ass:
            filter_str += f";[vpre]{ass_filter}[v]"
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
        else:
            filter_str = filter_str.replace("[vpre]", "[v]")
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
    elif format_type in ("shorts_vertical", "facecam_split"):
        if has_logo:
            filter_str = (
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bg];"
                "[0:v]scale=1080:-1[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2[base];"
                f"[1:v]scale={logo_scale}:-1,format=rgba,colorchannelmixer=aa={logo_opacity:.2f}[logo];"
                f"[base][logo]overlay={pos_expr}[vpre]"
            )
        else:
            filter_str = (
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bg];"
                "[0:v]scale=1080:-1[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2[vpre]"
            )
        if has_ass:
            filter_str += f";[vpre]{ass_filter}[v]"
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
        else:
            filter_str = filter_str.replace("[vpre]", "[v]")
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
    elif format_type == "crop_vertical":
        if has_logo:
            filter_str = (
                "[0:v]crop=ih*9/16:ih:(iw-ow)/2:0,scale=1080:1920[base];"
                f"[1:v]scale={logo_scale}:-1,format=rgba,colorchannelmixer=aa={logo_opacity:.2f}[logo];"
                f"[base][logo]overlay={pos_expr}[vpre]"
            )
        else:
            filter_str = "[0:v]crop=ih*9/16:ih:(iw-ow)/2:0,scale=1080:1920[vpre]"
        if has_ass:
            filter_str += f";[vpre]{ass_filter}[v]"
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
        else:
            filter_str = filter_str.replace("[vpre]", "[v]")
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
    else:  # 'original'
        if has_logo:
            filter_str = (
                f"[1:v]scale={logo_scale}:-1,format=rgba,colorchannelmixer=aa={logo_opacity:.2f}[logo];"
                f"[0:v][logo]overlay={pos_expr}[vpre]"
            )
            if has_ass:
                filter_str += f";[vpre]{ass_filter}[v]"
            else:
                filter_str = filter_str.replace("[vpre]", "[v]")
            cmd.extend(["-filter_complex", filter_str, "-map", "[v]"])
        elif has_ass:
            cmd.extend(["-vf", ass_filter])
        else:
            cmd.extend([])  # direct encode

    cmd.extend([
        "-map", "0:a?",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "22",
        "-c:a", "aac",
        "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        output_path,
    ])

    try:
        logger.info(f"Rendering clip ({format_type}): {' '.join(cmd)}")
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
        )
        if res.returncode != 0:
            logger.error(f"FFmpeg render clip failed ({res.returncode}): {res.stderr}")
            return False
        return True
    except subprocess.TimeoutExpired:
        logger.error(f"FFmpeg render timed out after {timeout}s")
        return False
    except Exception as e:
        logger.error(f"FFmpeg render clip error: {e}")
        return False


def parse_timestamp(timestamp_str: str) -> float:
    """Parses MM:SS, HH:MM:SS, or raw float string into seconds."""
    timestamp_str = str(timestamp_str).strip()
    if ":" in timestamp_str:
        parts = timestamp_str.split(":")
        if len(parts) == 2:
            return float(parts[0]) * 60 + float(parts[1])
        elif len(parts) == 3:
            return float(parts[0]) * 3600 + float(parts[1]) * 60 + float(parts[2])
    return float(timestamp_str)
