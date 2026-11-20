import logging
import os
from pathlib import Path
from typing import Any, Optional

from config import CACHE_DIR
from utils.ffmpeg_utils import extract_audio_from_video

logger = logging.getLogger(__name__)


def prepare_wav_for_transcription(
    audio_source_path: Path,
    video_id: str,
    progress_cb: Optional[Any] = None,
) -> Path:
    """
    Converts source audio to 16kHz mono WAV suitable for faster-whisper.
    Caches the result in storage/cache/{video_id}.wav.
    """
    output_wav = CACHE_DIR / f"{video_id}.wav"
    if output_wav.exists() and output_wav.stat().st_size > 4096:
        logger.info(f"Reusing existing processed WAV file: {output_wav}")
        if progress_cb:
            progress_cb(38, "Audio Formatted", "Reusing existing 16kHz WAV file", "🎵")
        return output_wav

    if progress_cb:
        progress_cb(32, "Audio Conversion", "Converting audio with FFmpeg (16kHz mono PCM)...", "⚙️")

    logger.info(f"Converting {audio_source_path} to 16kHz mono WAV: {output_wav}")
    success = extract_audio_from_video(
        video_input=str(audio_source_path),
        output_wav_path=str(output_wav),
        timeout=300,
    )

    if not success or not output_wav.exists() or output_wav.stat().st_size == 0:
        raise RuntimeError(f"Audio extraction to WAV failed for {video_id}")

    if progress_cb:
        progress_cb(40, "Audio Converted", f"WAV ready ({output_wav.stat().st_size // 1024} KB)", "✅")

    logger.info(f"WAV conversion successful: {output_wav} ({output_wav.stat().st_size} bytes)")
    return output_wav
