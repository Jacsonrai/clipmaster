from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, List, Optional

from config import (
    ANALYSES_DIR,
    MAX_CLIP_DURATION,
    MIN_CLIP_DURATION,
    PREF_CLIP_DURATION_MAX,
    PREF_CLIP_DURATION_MIN,
    QWEN_MODEL,
    TOP_CLIPS_COUNT,
)
from models.clip import AnalysisResult, ClipItem, FullTranscript, VideoMetadata
from services.qwen_analyzer import analyze_transcript_windows
from services.seo_generator import generate_clip_seo_metadata
from services.timestamp_validator import validate_and_snap_clip
from services.transcript_segmenter import create_semantic_windows

logger = logging.getLogger(__name__)


def select_and_rank_clips(
    metadata: VideoMetadata,
    transcript: FullTranscript,
    custom_prompt: Optional[str] = None,
    min_duration: float = MIN_CLIP_DURATION,
    max_duration: float = MAX_CLIP_DURATION,
    preferred_min: float = PREF_CLIP_DURATION_MIN,
    preferred_max: float = PREF_CLIP_DURATION_MAX,
    top_k: int = TOP_CLIPS_COUNT,
    model_name: Optional[str] = None,
    force_reanalyze: bool = False,
    progress_cb: Optional[Any] = None,
) -> AnalysisResult:
    """
    Coordinates the complete AI clip selection engine:
    1. Checks local cache for existing analysis results matching criteria.
    2. Segments timestamped transcript into overlapping contextual windows.
    3. Prompts Qwen for semantic evaluation tailored to optional custom_prompt.
    4. Validates and snaps timestamps to real transcript utterances.
    5. Merges and deduplicates overlapping suggestions.
    6. Ranks candidates by editorial score & prompt relevance and returns the top 5-10 clips.
    7. Persists results to disk.
    """
    video_id = metadata.video_id
    analysis_file = ANALYSES_DIR / f"{video_id}.json"

    # Check local persistent cache
    if not force_reanalyze and analysis_file.exists():
        try:
            with open(analysis_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                cached_prompt = (data.get("custom_prompt") or "").strip()
                req_prompt = (custom_prompt or "").strip()

                if cached_prompt == req_prompt:
                    vid_title = data.get("metadata", {}).get("title", metadata.title)
                    modified = False
                    for c in data.get("clips", []):
                        if not c.get("best_title") or not c.get("search_keywords"):
                            b_title, s_kws = generate_clip_seo_metadata(
                                title=c.get("title", ""),
                                hook=c.get("hook", ""),
                                transcript_text=c.get("transcript_text", ""),
                                video_title=vid_title,
                                category=c.get("category", "General"),
                            )
                            if not c.get("best_title"):
                                c["best_title"] = b_title
                            if not c.get("search_keywords"):
                                c["search_keywords"] = s_kws
                            modified = True

                    if modified:
                        with open(analysis_file, "w", encoding="utf-8") as fw:
                            json.dump(data, fw, indent=2, ensure_ascii=False)

                    logger.info(f"Loaded existing analysis for {video_id} ({len(data.get('clips', []))} clips)")
                    if progress_cb:
                        progress_cb(100, "Loaded Analysis", f"Found existing analysis with {len(data.get('clips', []))} saved clips", "⚡")
                    return AnalysisResult(**data)
                else:
                    logger.info(f"Cached prompt ('{cached_prompt}') != requested prompt ('{req_prompt}'). Performing fresh analysis.")
        except Exception as e:
            logger.warning(f"Error loading cached analysis for {video_id}: {e}")

    logger.info(f"Starting AI clip selection for '{metadata.title}' ({metadata.duration:.1f}s)")
    if custom_prompt and custom_prompt.strip():
        logger.info(f"User custom focus: '{custom_prompt.strip()}'")

    if progress_cb:
        progress_cb(63, "Segmenting Transcript", "Dividing transcript into overlapping semantic windows...", "✂️")

    # 1. Segment transcript into overlapping semantic windows
    windows = create_semantic_windows(transcript)
    if progress_cb:
        progress_cb(65, "Windows Prepared", f"Generated {len(windows)} contextual evaluation windows", "📐")

    # 2. Analyze windows with Qwen
    raw_candidates = analyze_transcript_windows(
        windows=windows,
        video_title=metadata.title,
        custom_prompt=custom_prompt,
        model_name=model_name or QWEN_MODEL,
        min_duration=min_duration,
        max_duration=max_duration,
        progress_cb=progress_cb,
    )

    if progress_cb:
        progress_cb(92, "Validating Timestamps", f"Snapping {len(raw_candidates)} suggestions to exact transcript speech boundaries...", "📏")

    # 3. Validate and snap raw clips to transcript boundaries
    validated_clips: List[ClipItem] = []
    for raw in raw_candidates:
        valid_clip = validate_and_snap_clip(
            raw_clip=raw,
            transcript=transcript,
            min_duration=min_duration,
            max_duration=max_duration,
            video_duration=metadata.duration,
        )
        if valid_clip:
            validated_clips.append(valid_clip)

    logger.info(f"Validated {len(validated_clips)} candidates from {len(raw_candidates)} raw suggestions")
    if progress_cb:
        progress_cb(95, "Merging Overlaps", f"Deduplicating overlapping candidate ranges...", "🔀")

    # 4. Merge overlapping suggestions and deduplicate
    deduped_clips = _merge_overlapping_clips(validated_clips)
    logger.info(f"Deduplication merged candidate list into {len(deduped_clips)} distinct moments")

    if progress_cb:
        progress_cb(97, "Ranking Moments", f"Calculating viral editorial scores and picking top {top_k} clips...", "🏆")

    # 5. Rank clips by composite editorial quality and prompt match
    ranked_clips = _rank_clips(
        clips=deduped_clips,
        pref_min=preferred_min,
        pref_max=preferred_max,
        custom_prompt=custom_prompt,
    )

    # Select top 5-10 clips
    final_clips = ranked_clips[: max(5, min(top_k, 10))]

    # Ensure all final clips have rich best_title and search_keywords
    for clip in final_clips:
        if not clip.best_title or not clip.search_keywords:
            b_title, s_kws = generate_clip_seo_metadata(
                title=clip.title,
                hook=clip.hook,
                transcript_text=clip.transcript_text,
                video_title=metadata.title,
                category=clip.category,
            )
            if not clip.best_title:
                clip.best_title = b_title
            if not clip.search_keywords:
                clip.search_keywords = s_kws

    result = AnalysisResult(
        video_id=video_id,
        metadata=metadata,
        clips=final_clips,
        total_clips=len(final_clips),
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        model_used=model_name or QWEN_MODEL,
        custom_prompt=custom_prompt.strip() if custom_prompt else None,
        status="completed",
    )

    # Persist analysis results to disk
    with open(analysis_file, "w", encoding="utf-8") as f:
        json.dump(result.model_dump(), f, indent=2, ensure_ascii=False)
    logger.info(f"Saved analysis result to {analysis_file}")

    if progress_cb:
        progress_cb(100, "Complete", f"Successfully identified {len(final_clips)} top moments for Shorts!", "🎉")

    return result


def _merge_overlapping_clips(clips: List[ClipItem]) -> List[ClipItem]:
    """
    Merges or deduplicates clips that share significant overlap (tIoU > 0.45).
    Retains the clip with higher viral score and better opening hook.
    """
    if not clips:
        return []

    # Sort clips primarily by start time
    sorted_clips = sorted(clips, key=lambda c: c.start_time)
    merged: List[ClipItem] = []

    for clip in sorted_clips:
        if not merged:
            merged.append(clip)
            continue

        prev = merged[-1]
        overlap_start = max(prev.start_time, clip.start_time)
        overlap_end = min(prev.end_time, clip.end_time)
        overlap_duration = max(0.0, overlap_end - overlap_start)

        min_dur = min(prev.duration, clip.duration)
        overlap_ratio = (overlap_duration / min_dur) if min_dur > 0 else 0.0

        if overlap_ratio > 0.45:
            # Clips overlap significantly. Compare scores:
            if clip.viral_score > prev.viral_score:
                # Replace with the better-scoring clip
                merged[-1] = clip
            else:
                # Keep prev, but maybe merge title/category if clip has better opening
                if clip.opening_quality > prev.opening_quality:
                    merged[-1].hook = clip.hook
        else:
            merged.append(clip)

    return merged


def _rank_clips(
    clips: List[ClipItem],
    pref_min: float,
    pref_max: float,
    custom_prompt: Optional[str] = None,
) -> List[ClipItem]:
    """
    Ranks clips using a composite editorial metric based on:
    - AI viral score
    - Opening quality (hook)
    - Engagement & standalone suitability
    - Preferred duration fit (30-60s)
    - Relevance match against user custom prompt
    """
    prompt_keywords = []
    if custom_prompt and custom_prompt.strip():
        import re
        from services.seo_generator import STOP_WORDS
        raw_words = re.findall(r"\b\w+\b", custom_prompt.lower())
        prompt_keywords = [w for w in raw_words if len(w) > 2 and w not in STOP_WORDS]

    def score_clip(c: ClipItem) -> float:
        duration_penalty = 0.0
        if c.duration < pref_min:
            duration_penalty = (pref_min - c.duration) * 0.4
        elif c.duration > pref_max:
            duration_penalty = (c.duration - pref_max) * 0.3

        qualities_weighted = (
            c.opening_quality * 0.35 +
            c.engagement_quality * 0.35 +
            c.standalone_quality * 0.30
        ) * 10.0  # scale to 0-100

        prompt_bonus = 0.0
        if prompt_keywords:
            text_to_search = f"{c.title} {c.hook} {c.description} {c.transcript_text} {c.reason}".lower()
            matches = sum(1 for kw in prompt_keywords if kw in text_to_search)
            prompt_bonus = min(25.0, matches * 4.0)

        composite = (c.viral_score * 0.55) + (qualities_weighted * 0.45) + prompt_bonus - duration_penalty
        return composite

    return sorted(clips, key=score_clip, reverse=True)
