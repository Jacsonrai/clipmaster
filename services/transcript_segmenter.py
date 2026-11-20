import logging
from typing import List
from pydantic import BaseModel

from config import WINDOW_OVERLAP_SECONDS, WINDOW_SIZE_SECONDS
from models.clip import FullTranscript, TranscriptSegment
from utils.ffmpeg_utils import format_timestamp

logger = logging.getLogger(__name__)


class TranscriptWindow(BaseModel):
    window_id: int
    start_time: float
    end_time: float
    segments: List[TranscriptSegment]
    formatted_text: str


def create_semantic_windows(
    transcript: FullTranscript,
    window_size: float = WINDOW_SIZE_SECONDS,
    overlap: float = WINDOW_OVERLAP_SECONDS,
) -> List[TranscriptWindow]:
    """
    Divides timestamped transcript segments into overlapping contextual analysis windows.
    Respects sentence/utterance boundaries so thoughts are not severed mid-sentence.
    Each window contains formatted lines with exact [MM:SS] timestamp markers for the LLM.
    """
    segments = transcript.segments
    if not segments:
        logger.warning(f"No transcript segments found for {transcript.video_id}")
        return []

    # If the entire video duration is shorter than or equal to window_size, use a single window
    total_duration = transcript.duration or segments[-1].end
    if total_duration <= window_size:
        formatted = _format_segments_for_llm(segments)
        return [
            TranscriptWindow(
                window_id=1,
                start_time=segments[0].start,
                end_time=segments[-1].end,
                segments=segments,
                formatted_text=formatted,
            )
        ]

    windows: List[TranscriptWindow] = []
    window_id = 1
    current_start = 0.0

    while current_start < total_duration:
        target_end = current_start + window_size

        # Find segments that fall within [current_start, target_end]
        window_segments = [
            seg for seg in segments
            if (seg.start >= current_start and seg.start < target_end)
            or (seg.end > current_start and seg.end <= target_end)
            or (seg.start <= current_start and seg.end >= target_end)
        ]

        if not window_segments:
            # Advance to next available segment if there is a gap of silence
            future_segments = [s for s in segments if s.start >= current_start]
            if future_segments:
                current_start = future_segments[0].start
                continue
            else:
                break

        w_start = window_segments[0].start
        w_end = window_segments[-1].end
        formatted = _format_segments_for_llm(window_segments)

        windows.append(
            TranscriptWindow(
                window_id=window_id,
                start_time=round(w_start, 2),
                end_time=round(w_end, 2),
                segments=window_segments,
                formatted_text=formatted,
            )
        )
        window_id += 1

        # Advance start time by window_size minus overlap
        step = max(15.0, window_size - overlap)
        current_start += step

        # If remaining duration is smaller than minimum clip duration, stop
        if total_duration - current_start < 15.0:
            break

    logger.info(
        f"Segmented {len(segments)} transcript items into {len(windows)} overlapping windows (window={window_size}s, overlap={overlap}s)"
    )
    return windows


def _format_segments_for_llm(segments: List[TranscriptSegment]) -> str:
    """Formats segments as readable lines with MM:SS timestamps."""
    lines = []
    for s in segments:
        start_fmt = format_timestamp(s.start)
        end_fmt = format_timestamp(s.end)
        lines.append(f"[{start_fmt} - {end_fmt}] {s.text}")
    return "\n".join(lines)
