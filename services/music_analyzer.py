from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid
import wave

import numpy as np

from config import (
    ANALYSES_DIR,
    MAX_CLIP_DURATION,
    MIN_CLIP_DURATION,
    PREF_CLIP_DURATION_MAX,
    PREF_CLIP_DURATION_MIN,
    TOP_CLIPS_COUNT,
)
from models.clip import AnalysisResult, ClipItem, VideoMetadata
from services.seo_generator import _extract_clip_keywords

logger = logging.getLogger(__name__)


def _read_mono_wav(wav_path: Path) -> Tuple[np.ndarray, int]:
    """Reads a mono/stereo PCM WAV file into a normalized float32 mono numpy array."""
    with wave.open(str(wav_path), "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth == 2:
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    elif sampwidth == 4:
        audio = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        audio = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    if n_channels > 1:
        audio = audio.reshape(-1, n_channels).mean(axis=1)

    return audio, sample_rate


def _normalize_01(arr: np.ndarray) -> np.ndarray:
    """Min-max normalizes a 1D array to [0, 1] safely."""
    if arr.size == 0:
        return arr
    lo = float(np.percentile(arr, 5))
    hi = float(np.percentile(arr, 98))
    if hi - lo < 1e-8:
        return np.zeros_like(arr, dtype=np.float32)
    return np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def _compute_audio_features(
    audio: np.ndarray,
    sr: int,
    hop_sec: float = 0.5,
    win_sec: float = 1.0,
) -> Dict[str, np.ndarray]:
    """
    Extracts frame-level musical features at `hop_sec` resolution:
      - times: center timestamp of each frame (seconds)
      - rms: normalized loudness envelope (0..1)
      - flux: normalized spectral flux / beat-onset energy (0..1)
      - repetition: normalized chorus self-similarity score (0..1)
      - onset_jump: positive energy surge at frame start (beat drop / chorus entry)
    """
    hop = max(1, int(sr * hop_sec))
    win = max(hop, int(sr * win_sec))
    n_samples = len(audio)
    if n_samples < win:
        audio = np.pad(audio, (0, win - n_samples))
        n_samples = len(audio)

    n_frames = 1 + (n_samples - win) // hop
    hann = np.hanning(win).astype(np.float32)

    # 16 log-spaced frequency band edges from 60 Hz to Nyquist
    freqs = np.fft.rfftfreq(win, d=1.0 / sr)
    max_freq = min(8000.0, sr / 2.0)
    band_edges = np.geomspace(60.0, max(120.0, max_freq), 17)
    band_masks = [(freqs >= band_edges[b]) & (freqs < band_edges[b + 1]) for b in range(16)]

    rms_raw = np.zeros(n_frames, dtype=np.float32)
    band_specs = np.zeros((n_frames, 16), dtype=np.float32)
    flux_raw = np.zeros(n_frames, dtype=np.float32)
    prev_mag: Optional[np.ndarray] = None

    for i in range(n_frames):
        start = i * hop
        frame = audio[start : start + win]
        rms_raw[i] = float(np.sqrt(np.mean(frame * frame) + 1e-12))

        mag = np.abs(np.fft.rfft(frame * hann))
        if prev_mag is not None:
            diff = mag - prev_mag
            flux_raw[i] = float(np.mean(np.maximum(diff, 0.0)))
        prev_mag = mag

        for b, mask in enumerate(band_masks):
            if np.any(mask):
                band_specs[i, b] = float(np.log1p(np.mean(mag[mask])))

    # Chorus repetition via cosine self-similarity (excluding +/- 12s around self)
    norms = np.linalg.norm(band_specs, axis=1, keepdims=True) + 1e-8
    unit_specs = band_specs / norms
    sim_matrix = unit_specs @ unit_specs.T

    excl_frames = int(round(12.0 / hop_sec))
    repetition_raw = np.zeros(n_frames, dtype=np.float32)
    for i in range(n_frames):
        row = sim_matrix[i].copy()
        lo_idx = max(0, i - excl_frames)
        hi_idx = min(n_frames, i + excl_frames + 1)
        row[lo_idx:hi_idx] = -1.0
        # Average of top-k most similar distant frames (chorus repeats across song)
        valid = row[row > 0.0]
        if valid.size > 0:
            k = min(8, valid.size)
            top_sim = np.partition(valid, -k)[-k:]
            repetition_raw[i] = float(np.mean(top_sim))

    rms_norm = _normalize_01(rms_raw)
    flux_norm = _normalize_01(flux_raw)
    rep_norm = _normalize_01(repetition_raw)

    # Energy jump over previous 2 seconds (detects beat drops & chorus entrances)
    lookback = max(1, int(round(2.0 / hop_sec)))
    onset_jump = np.zeros(n_frames, dtype=np.float32)
    for i in range(lookback, n_frames):
        prev_mean = float(np.mean(rms_norm[max(0, i - lookback) : i]))
        onset_jump[i] = max(0.0, float(rms_norm[i]) - prev_mean)
    onset_jump_norm = _normalize_01(onset_jump)

    times = np.arange(n_frames, dtype=np.float32) * hop_sec

    return {
        "times": times,
        "rms": rms_norm,
        "flux": flux_norm,
        "repetition": rep_norm,
        "onset_jump": onset_jump_norm,
    }


def _classify_music_segment(
    avg_rms: float,
    avg_rep: float,
    avg_flux: float,
    entry_jump: float,
    rank_idx: int,
) -> Tuple[str, str, str]:
    """Returns (label_title, category, reason) describing the musical highlight."""
    if avg_rep >= 0.62 and avg_rms >= 0.55:
        label = "Main Chorus Hook" if rank_idx == 0 else "Chorus Reprise"
        cat = "Chorus"
        reason = (
            f"High-energy repeated chorus section (energy {int(avg_rms*100)}%, "
            f"chorus match {int(avg_rep*100)}%) — ideal for Reels/Shorts."
        )
    elif entry_jump >= 0.55 and avg_flux >= 0.50:
        label = "Beat Drop & Peak Energy"
        cat = "Beat Drop"
        reason = (
            f"Strong beat drop entrance (+{int(entry_jump*100)}% surge) with driving rhythm "
            f"(tempo/flux {int(avg_flux*100)}%)."
        )
    elif avg_rms >= 0.68:
        label = "Peak Vocal / Instrumental Climax"
        cat = "Peak Hook"
        reason = (
            f"Peak loudness and intensity ({int(avg_rms*100)}% energy) — stands out immediately in feeds."
        )
    else:
        label = "Catchy Melodic Highlight"
        cat = "Music Highlight"
        reason = (
            f"Balanced melodic section (energy {int(avg_rms*100)}%, rhythm {int(avg_flux*100)}%)."
        )
    return label, cat, reason


def analyze_music_video(
    wav_path: Path,
    metadata: VideoMetadata,
    min_duration: float = MIN_CLIP_DURATION,
    max_duration: float = MAX_CLIP_DURATION,
    preferred_min: float = PREF_CLIP_DURATION_MIN,
    preferred_max: float = PREF_CLIP_DURATION_MAX,
    top_k: int = TOP_CLIPS_COUNT,
    custom_prompt: Optional[str] = None,
    cleanup_wav: bool = True,
    progress_cb: Optional[Any] = None,
) -> AnalysisResult:
    """
    Music / Chorus Mode analyzer.
    Finds the catchiest chorus hooks, beat drops, and peak musical moments directly
    from the audio waveform (loudness, spectral flux, and chorus self-similarity)
    without requiring speech transcription or LLM calls.
    """
    video_id = metadata.video_id
    analysis_file = ANALYSES_DIR / f"{video_id}.json"

    if progress_cb:
        progress_cb(50, "Analyzing Audio Waveform", "Scanning song energy, beat drops, and repeated chorus sections...", "🎵")

    audio, sr = _read_mono_wav(wav_path)
    actual_duration = float(len(audio)) / float(sr) if sr > 0 else float(metadata.duration or 0.0)
    total_dur = max(actual_duration, float(metadata.duration or 0.0))

    hop_sec = 0.5
    feats = _compute_audio_features(audio, sr, hop_sec=hop_sec, win_sec=1.0)
    times = feats["times"]
    rms = feats["rms"]
    flux = feats["flux"]
    rep = feats["repetition"]
    onset_jump = feats["onset_jump"]
    n_frames = len(times)

    if progress_cb:
        progress_cb(72, "Detecting Chorus & Drops", "Scoring musical hooks and snapping starts to beat onsets...", "🥁")

    # Target clip duration for music Shorts (typically 25-40s, respecting user bounds)
    eff_min = max(10.0, min(min_duration, total_dur))
    eff_max = max(eff_min, min(max_duration, total_dur))
    target_dur = min(eff_max, max(eff_min, (preferred_min + preferred_max) / 2.0))
    # Cap default music clip length nicely around 30-45s unless user asked for longer preferred_min
    if preferred_min <= 35.0 and target_dur > 40.0:
        target_dur = 35.0
    target_dur = min(total_dur, target_dur)

    win_frames = max(2, int(round(target_dur / hop_sec)))
    step_frames = max(1, int(round(2.0 / hop_sec)))  # slide every 2 seconds

    candidates: List[Dict[str, Any]] = []

    if n_frames <= win_frames:
        # Very short track: return the whole track as one clip
        candidates.append({
            "start": 0.0,
            "end": round(total_dur, 2),
            "avg_rms": float(np.mean(rms)) if n_frames else 0.7,
            "avg_rep": float(np.mean(rep)) if n_frames else 0.5,
            "avg_flux": float(np.mean(flux)) if n_frames else 0.6,
            "entry_jump": float(np.max(onset_jump[:4])) if n_frames else 0.5,
            "score": 85.0,
        })
    else:
        for i in range(0, n_frames - win_frames + 1, step_frames):
            j = i + win_frames
            seg_start = float(times[i])
            seg_end = min(total_dur, seg_start + target_dur)

            avg_rms = float(np.mean(rms[i:j]))
            avg_rep = float(np.mean(rep[i:j]))
            avg_flux = float(np.mean(flux[i:j]))
            entry_window = onset_jump[i : min(j, i + 6)]  # first 3s
            entry_jump = float(np.max(entry_window)) if entry_window.size else 0.0

            # Penalize quiet intro (first 5s) and outro fade-out (last 5s) on songs > 60s
            edge_penalty = 0.0
            if total_dur > 60.0:
                if seg_start < 5.0 and avg_rms < 0.6:
                    edge_penalty += 0.12
                if seg_end > total_dur - 5.0 and float(np.mean(rms[max(i, j - 6) : j])) < 0.45:
                    edge_penalty += 0.15

            raw_score = (
                0.40 * avg_rms
                + 0.30 * avg_rep
                + 0.15 * avg_flux
                + 0.15 * entry_jump
                - edge_penalty
            )
            viral_score = round(float(np.clip(55.0 + raw_score * 44.0, 50.0, 99.0)), 1)

            # Snap start time to the strongest onset/energy jump within +/- 1.5s
            snap_lo = max(0, i - int(round(1.5 / hop_sec)))
            snap_hi = min(n_frames - 1, i + int(round(1.5 / hop_sec)))
            local_onset = onset_jump[snap_lo : snap_hi + 1] + 0.5 * flux[snap_lo : snap_hi + 1]
            best_local = snap_lo + int(np.argmax(local_onset))
            snapped_start = round(float(times[best_local]), 2)
            snapped_end = round(min(total_dur, snapped_start + target_dur), 2)

            if snapped_end - snapped_start >= min(eff_min, total_dur):
                candidates.append({
                    "start": snapped_start,
                    "end": snapped_end,
                    "avg_rms": avg_rms,
                    "avg_rep": avg_rep,
                    "avg_flux": avg_flux,
                    "entry_jump": entry_jump,
                    "score": viral_score,
                })

    # Sort descending by score and apply non-maximum suppression (avoid overlapping clips)
    candidates.sort(key=lambda c: c["score"], reverse=True)
    selected: List[Dict[str, Any]] = []
    max_clips = max(5, min(top_k, 8))

    for cand in candidates:
        overlaps = False
        for prev in selected:
            ov = max(0.0, min(cand["end"], prev["end"]) - max(cand["start"], prev["start"]))
            min_d = min(cand["end"] - cand["start"], prev["end"] - prev["start"])
            if min_d > 0 and (ov / min_d) > 0.35:
                overlaps = True
                break
        if not overlaps:
            selected.append(cand)
        if len(selected) >= max_clips:
            break

    if progress_cb:
        progress_cb(90, "Building Music Clips", f"Identified {len(selected)} top chorus & beat-drop highlights...", "✨")

    # Convert to ClipItem objects
    clean_song_title = (metadata.title or "Music Video").strip()
    short_song = clean_song_title.split("|")[0].split("(")[0].strip()[:42] or "Music Video"
    clips: List[ClipItem] = []

    for idx, c in enumerate(selected):
        label, category, reason = _classify_music_segment(
            avg_rms=c["avg_rms"],
            avg_rep=c["avg_rep"],
            avg_flux=c["avg_flux"],
            entry_jump=c["entry_jump"],
            rank_idx=idx,
        )
        start_s = c["start"]
        end_s = c["end"]
        dur_s = round(end_s - start_s, 2)
        mm_ss = f"{int(start_s // 60):02d}:{int(start_s % 60):02d}"
        title = f"{label} ({mm_ss})"
        best_title = f"{short_song} — {label} 🎵🔥"
        keywords = _extract_clip_keywords(
            title=short_song,
            hook=label,
            transcript_text=f"{clean_song_title} music song chorus shorts",
            video_title=clean_song_title,
            category=category,
        )
        if "music shorts" not in keywords:
            keywords.append("music shorts")

        opening_q = round(min(10.0, 6.0 + c["entry_jump"] * 4.0), 1)
        engage_q = round(min(10.0, 5.5 + c["avg_rms"] * 3.0 + c["avg_flux"] * 1.5), 1)
        standalone_q = round(min(10.0, 6.5 + c["avg_rep"] * 3.5), 1)

        clips.append(
            ClipItem(
                id=f"clip_{uuid.uuid4().hex[:8]}",
                start_time=start_s,
                end_time=end_s,
                duration=dur_s,
                title=title,
                best_title=best_title,
                search_keywords=keywords[:8],
                hook=f"{label} @ {mm_ss}",
                description=f"Auto-detected {label.lower()} ({dur_s:.0f}s) from {short_song}.",
                viral_score=c["score"],
                category=category,
                reason=reason,
                opening_quality=opening_q,
                engagement_quality=engage_q,
                standalone_quality=standalone_q,
                transcript_text=f"[Music / Chorus Mode — {label} from {mm_ss} ({dur_s:.1f}s)]",
                selected=(idx == 0),
            )
        )

    result = AnalysisResult(
        video_id=video_id,
        metadata=metadata,
        clips=clips,
        total_clips=len(clips),
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        model_used="music-chorus-detector",
        custom_prompt=custom_prompt.strip() if custom_prompt else None,
        analysis_mode="music",
        status="completed",
    )

    with open(analysis_file, "w", encoding="utf-8") as f:
        json.dump(result.model_dump(), f, indent=2, ensure_ascii=False)
    logger.info(f"Saved Music/Chorus analysis result to {analysis_file} ({len(clips)} clips)")

    if cleanup_wav and wav_path.exists():
        try:
            wav_path.unlink()
        except Exception as e:
            logger.warning(f"Could not remove temporary WAV file: {e}")

    if progress_cb:
        progress_cb(100, "Complete", f"Found {len(clips)} top chorus & beat-drop moments!", "🎉")

    return result
