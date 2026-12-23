import json
import logging
from pathlib import Path
from typing import Any, Optional

from faster_whisper import WhisperModel

from config import (
    TRANSCRIPTS_DIR,
    WHISPER_COMPUTE_TYPE,
    WHISPER_DEVICE,
    WHISPER_LANGUAGE,
    WHISPER_MODEL,
)
from models.clip import FullTranscript, TranscriptSegment

logger = logging.getLogger(__name__)

# Language-specific initial prompts to guide Whisper script/vocabulary accuracy
LANGUAGE_INITIAL_PROMPTS = {
    "ne": "नमस्ते, यो नेपाली भाषाको भिडियोको ट्रान्सक्रिप्ट हो।",
}


def normalize_language_code(language: Optional[str]) -> Optional[str]:
    """Normalizes language parameter; returns None for auto-detection."""
    raw = (language if language is not None else WHISPER_LANGUAGE) or ""
    cleaned = raw.strip().lower()
    if not cleaned or cleaned in ("auto", "detect", "none"):
        return None
    return cleaned

# Global model cache to avoid re-allocating model weights per request
_cached_model: Optional[WhisperModel] = None
_cached_model_name: Optional[str] = None


def get_whisper_model(model_name: Optional[str] = None) -> WhisperModel:
    """Returns or loads the cached faster-whisper model."""
    global _cached_model, _cached_model_name
    target_model = model_name or WHISPER_MODEL

    if _cached_model is not None and _cached_model_name == target_model:
        return _cached_model

    logger.info(
        f"Loading faster-whisper model '{target_model}' on {WHISPER_DEVICE} with {WHISPER_COMPUTE_TYPE} compute..."
    )
    _cached_model = WhisperModel(
        model_size_or_path=target_model,
        device=WHISPER_DEVICE,
        compute_type=WHISPER_COMPUTE_TYPE,
    )
    _cached_model_name = target_model
    return _cached_model


def get_or_create_transcript(
    wav_path: Path,
    video_id: str,
    duration: float,
    model_name: Optional[str] = None,
    language: Optional[str] = None,
    force_retranscribe: bool = False,
    cleanup_wav: bool = True,
    progress_cb: Optional[Any] = None,
) -> FullTranscript:
    """
    Transcribes audio into timestamped segments using faster-whisper.
    Caches transcripts to storage/transcripts/{video_id}.json to avoid re-transcription.
    Optionally deletes the temporary WAV file to save disk space.
    """
    transcript_file = TRANSCRIPTS_DIR / f"{video_id}.json"
    resolved_language = normalize_language_code(language)

    # Check transcript cache (re-transcribe if user explicitly requested a different language)
    if not force_retranscribe and transcript_file.exists():
        try:
            with open(transcript_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                cached_lang = (data.get("language") or "").strip().lower()
                if resolved_language and cached_lang and cached_lang != resolved_language:
                    logger.info(
                        f"Cached transcript language '{cached_lang}' differs from requested '{resolved_language}'; re-transcribing {video_id}."
                    )
                else:
                    num_segs = len(data.get("segments", []))
                    logger.info(f"Loaded cached transcript for {video_id} ({num_segs} segments)")
                    if progress_cb:
                        progress_cb(60, "Transcript Loaded", f"Loaded cached transcript ({num_segs} dialogue segments)", "📝")
                    return FullTranscript(**data)
        except Exception as e:
            logger.warning(f"Failed to read cached transcript for {video_id}: {e}")

    if progress_cb:
        progress_cb(45, "Loading Speech Model", f"Initializing faster-whisper ({model_name or WHISPER_MODEL})...", "🧠")

    logger.info(
        f"Starting faster-whisper transcription for {video_id} "
        f"(audio: {wav_path}, language: {resolved_language or 'auto'})"
    )
    model = get_whisper_model(model_name)

    if progress_cb:
        lang_label = f" ({resolved_language.upper()})" if resolved_language else " (Auto-detect)"
        progress_cb(50, "Transcribing Speech", f"Transcribing spoken dialogue{lang_label} with precise timestamps...", "🎙️")

    # Transcribe with VAD filter to ignore silence and speed up transcription
    transcribe_kwargs: dict[str, Any] = {
        "beam_size": 5,
        "vad_filter": True,
        "vad_parameters": dict(min_silence_duration_ms=500),
    }
    if resolved_language:
        transcribe_kwargs["language"] = resolved_language
        init_prompt = LANGUAGE_INITIAL_PROMPTS.get(resolved_language)
        if init_prompt:
            transcribe_kwargs["initial_prompt"] = init_prompt

    segments_generator, info = model.transcribe(str(wav_path), **transcribe_kwargs)

    detected_language = resolved_language or info.language
    logger.info(f"Detected audio language: {detected_language} (prob: {info.language_probability:.2f})")
    if progress_cb:
        progress_cb(55, "Detecting Speech", f"Language: {detected_language.upper()} (prob: {info.language_probability*100:.0f}%)", "🌍")

    segments = []
    full_text_parts = []

    for seg in segments_generator:
        text = seg.text.strip()
        if text:
            segment_obj = TranscriptSegment(
                start=round(float(seg.start), 2),
                end=round(float(seg.end), 2),
                text=text,
            )
            segments.append(segment_obj)
            full_text_parts.append(text)

    calc_duration = segments[-1].end if segments else duration
    full_transcript = FullTranscript(
        video_id=video_id,
        language=detected_language,
        duration=round(calc_duration, 2),
        segments=segments,
        full_text=" ".join(full_text_parts),
    )

    # Save to disk cache
    with open(transcript_file, "w", encoding="utf-8") as f:
        json.dump(full_transcript.model_dump(), f, indent=2, ensure_ascii=False)
    logger.info(f"Saved transcript cache: {transcript_file} ({len(segments)} segments)")

    if progress_cb:
        progress_cb(62, "Transcription Finished", f"Generated {len(segments)} timestamped dialogue segments", "✅")

    # Cleanup temporary wav to preserve disk space
    if cleanup_wav and wav_path.exists():
        try:
            wav_path.unlink()
            logger.info(f"Cleaned up temporary WAV file: {wav_path}")
        except Exception as e:
            logger.warning(f"Could not remove temporary WAV file: {e}")

    return full_transcript
