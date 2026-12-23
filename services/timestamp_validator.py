import logging
import uuid
from typing import List, Optional

from config import MAX_CLIP_DURATION, MIN_CLIP_DURATION
from models.clip import ClipItem, FullTranscript, TranscriptSegment
from services.seo_generator import (
    _derive_clip_title,
    _keywords_need_repair,
    _sentence_candidates_from_transcript,
    generate_clip_seo_metadata,
    is_generic_or_copied_title,
)
from utils.ffmpeg_utils import parse_timestamp

logger = logging.getLogger(__name__)


def validate_and_snap_clip(
    raw_clip: dict,
    transcript: FullTranscript,
    min_duration: float = MIN_CLIP_DURATION,
    max_duration: float = MAX_CLIP_DURATION,
    video_duration: Optional[float] = None,
    video_title: str = "",
    custom_prompt: str = "",
) -> Optional[ClipItem]:
    """
    Validates a raw clip dictionary from LLM output:
    1. Verifies timestamps exist, are numeric or formatted, and start < end.
    2. Enforces video length boundaries.
    3. Snaps timestamps to actual transcript segment boundaries so AI cannot invent timestamps.
    4. Enforces duration boundaries (min_duration to max_duration).
    5. Extracts spoken transcript text for the clip range.
    6. Returns a validated ClipItem, or None if invalid.
    """
    try:
        raw_start = raw_clip.get("start_time")
        raw_end = raw_clip.get("end_time")

        if raw_start is None or raw_end is None:
            logger.debug(f"Rejecting clip missing timestamps: {raw_clip}")
            return None

        # Parse numeric or MM:SS timestamps
        start_time = parse_timestamp(raw_start)
        end_time = parse_timestamp(raw_end)

        if start_time < 0 or end_time <= start_time:
            logger.debug(f"Rejecting invalid timestamp order: {start_time} -> {end_time}")
            return None

        v_dur = video_duration or transcript.duration
        if v_dur and start_time >= v_dur:
            logger.debug(f"Rejecting start_time {start_time} >= video duration {v_dur}")
            return None

        # Clamp end_time to video duration
        if v_dur and end_time > v_dur:
            end_time = v_dur

        # Snap timestamps to actual transcript segment boundaries
        snapped_start, snapped_end = _snap_to_transcript_boundaries(
            start_time=start_time,
            end_time=end_time,
            segments=transcript.segments,
            min_duration=min_duration,
            max_duration=max_duration,
        )

        duration = round(snapped_end - snapped_start, 2)
        if duration < min_duration or duration > max_duration:
            logger.debug(f"Rejecting clip with invalid duration {duration}s (allowed: {min_duration}s - {max_duration}s)")
            return None

        # Extract transcript text spoken during this segment
        clip_text = extract_transcript_text_for_range(
            transcript=transcript,
            start=snapped_start,
            end=snapped_end,
        )

        raw_title = str(raw_clip.get("title") or "").strip()
        raw_hook = str(raw_clip.get("hook") or "").strip()
        description = str(raw_clip.get("description") or "").strip()
        reason = str(raw_clip.get("reason") or "Strong standalone content").strip()
        category = str(raw_clip.get("category") or "General").strip()

        resolved_video_title = video_title or transcript.video_id

        # Repair hook if missing or copied from prompt examples
        if not raw_hook or is_generic_or_copied_title(raw_hook, resolved_video_title, custom_prompt):
            hook_cands = _sentence_candidates_from_transcript(clip_text)
            hook = hook_cands[0][:100] if hook_cands else (clip_text[:95].strip() or "Watch this moment")
        else:
            hook = raw_hook

        # Derive scenario-specific title if raw_title is generic, copied, or degenerate
        title = _derive_clip_title(
            raw_title=raw_title,
            hook=hook,
            transcript_text=clip_text,
            video_title=resolved_video_title,
            custom_prompt=custom_prompt,
        )

        # Sanitize quality scores
        viral_score = _clamp_score(raw_clip.get("viral_score", 75), 0.0, 100.0)
        opening_quality = _clamp_score(raw_clip.get("opening_quality", 8), 0.0, 10.0)
        engagement_quality = _clamp_score(raw_clip.get("engagement_quality", 8), 0.0, 10.0)
        standalone_quality = _clamp_score(raw_clip.get("standalone_quality", 8), 0.0, 10.0)

        # SEO Metadata (Best Title & Frequently Searched Keywords)
        best_title = raw_clip.get("best_title")
        search_keywords = raw_clip.get("search_keywords") or []
        if isinstance(search_keywords, str):
            search_keywords = [k.strip() for k in search_keywords.split(",") if k.strip()]

        needs_best = not best_title or is_generic_or_copied_title(str(best_title), resolved_video_title, custom_prompt)
        needs_kws = _keywords_need_repair(search_keywords)

        if needs_best or needs_kws:
            gen_title, gen_keywords = generate_clip_seo_metadata(
                title=title,
                hook=hook,
                transcript_text=clip_text,
                video_title=resolved_video_title,
                category=category,
                custom_prompt=custom_prompt,
            )
            if needs_best:
                best_title = gen_title
            if needs_kws:
                search_keywords = gen_keywords

        clip_id = f"clip_{uuid.uuid4().hex[:8]}"

        return ClipItem(
            id=clip_id,
            start_time=round(snapped_start, 2),
            end_time=round(snapped_end, 2),
            duration=duration,
            title=title,
            hook=hook,
            description=description,
            viral_score=viral_score,
            category=category,
            reason=reason,
            opening_quality=opening_quality,
            engagement_quality=engagement_quality,
            standalone_quality=standalone_quality,
            best_title=best_title,
            search_keywords=search_keywords,
            transcript_text=clip_text,
            selected=False,
        )
    except Exception as e:
        logger.warning(f"Error validating clip candidate: {e}")
        return None


def _snap_to_transcript_boundaries(
    start_time: float,
    end_time: float,
    segments: List[TranscriptSegment],
    min_duration: float,
    max_duration: float,
) -> tuple[float, float]:
    """
    Finds the closest actual segment start for start_time and segment end for end_time.
    Guarantees timestamps originate from real transcript segments.
    """
    if not segments:
        return start_time, end_time

    # Find segment starting closest to requested start_time
    best_start_seg = min(segments, key=lambda s: abs(s.start - start_time))
    snapped_start = best_start_seg.start

    # Find segment ending closest to requested end_time, ensuring it's after snapped_start
    valid_end_segs = [s for s in segments if s.end > snapped_start]
    if not valid_end_segs:
        return snapped_start, min(snapped_start + min_duration, segments[-1].end)

    best_end_seg = min(valid_end_segs, key=lambda s: abs(s.end - end_time))
    snapped_end = best_end_seg.end

    current_dur = snapped_end - snapped_start

    # If duration is shorter than min_duration, expand end forward if possible
    if current_dur < min_duration:
        candidates = [s for s in segments if s.end >= snapped_start + min_duration]
        if candidates:
            snapped_end = candidates[0].end

    # If duration is greater than max_duration, shrink end backward
    current_dur = snapped_end - snapped_start
    if current_dur > max_duration:
        shrink_candidates = [s for s in segments if s.end > snapped_start and (s.end - snapped_start) <= max_duration]
        if shrink_candidates:
            snapped_end = shrink_candidates[-1].end

    return round(snapped_start, 2), round(snapped_end, 2)


def extract_transcript_text_for_range(
    transcript: FullTranscript,
    start: float,
    end: float,
) -> str:
    """Extracts and concatenates the text of segments overlapping with [start, end]."""
    overlapping = [
        seg.text.strip()
        for seg in transcript.segments
        if (seg.start >= start and seg.start < end)
        or (seg.end > start and seg.end <= end)
        or (seg.start <= start and seg.end >= end)
    ]
    return " ".join(overlapping)


def _clamp_score(val: any, low: float, high: float) -> float:
    try:
        f = float(val)
        return max(low, min(high, f))
    except (ValueError, TypeError):
        return low
