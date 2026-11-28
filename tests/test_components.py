import os
import sys
import tempfile
from pathlib import Path

# Add project root to path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from utils.ffmpeg_utils import (
    check_ffmpeg_installed,
    check_ffprobe_installed,
    format_timestamp,
    parse_timestamp,
    extract_audio_from_video,
    get_media_duration,
    has_video_stream,
    render_clip_video,
)
from utils.json_parser import extract_json_from_text
from models.clip import FullTranscript, TranscriptSegment, VideoMetadata, ClipItem
from services.timestamp_validator import validate_and_snap_clip, extract_transcript_text_for_range
from services.transcript_segmenter import create_semantic_windows
from services.clip_selector import _merge_overlapping_clips, _rank_clips


def test_ffmpeg_utilities():
    print("--> Testing FFmpeg & FFprobe detection...")
    assert check_ffmpeg_installed(), "FFmpeg binary is not operational"
    assert check_ffprobe_installed(), "FFprobe binary is not operational"
    assert format_timestamp(135.5) == "02:15"
    assert format_timestamp(3665.0) == "01:01:05"
    assert parse_timestamp("02:15") == 135.0
    assert parse_timestamp("135.5") == 135.5
    print("✓ FFmpeg & Timestamp formatting tests passed!")


def test_clip_rendering():
    print("--> Testing FFmpeg Clip Rendering (Vertical 9:16 & Original)...")
    import subprocess
    from config import FFMPEG_PATH
    with tempfile.TemporaryDirectory() as tmpdir:
        input_video = os.path.join(tmpdir, "test_input.mp4")
        # Create a 3-second synthetic video
        cmd = [
            FFMPEG_PATH, "-y",
            "-f", "lavfi", "-i", "testsrc=duration=3:size=1280x720:rate=30",
            "-f", "lavfi", "-i", "sine=frequency=1000:duration=3",
            "-c:v", "libx264", "-c:a", "aac",
            input_video
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert res.returncode == 0, "Failed to create synthetic test video"
        assert has_video_stream(input_video), "has_video_stream failed to detect video"

        # Test Shorts vertical 9:16 rendering
        out_shorts = os.path.join(tmpdir, "out_shorts.mp4")
        ok_shorts = render_clip_video(input_video, out_shorts, start_time=0.5, end_time=2.0, format_type="shorts_vertical")
        assert ok_shorts, "Shorts vertical rendering failed"
        assert os.path.exists(out_shorts), "Shorts output file does not exist"
        assert os.path.getsize(out_shorts) > 1024, "Shorts output file is empty"

        # Test Original format trimming
        out_orig = os.path.join(tmpdir, "out_orig.mp4")
        ok_orig = render_clip_video(input_video, out_orig, start_time=0.5, end_time=2.0, format_type="original")
        assert ok_orig, "Original format rendering failed"
        assert os.path.exists(out_orig), "Original output file does not exist"

        # Test Logo Overlay rendering
        logo_path = os.path.join(tmpdir, "logo.png")
        cmd_logo = [FFMPEG_PATH, "-y", "-f", "lavfi", "-i", "color=c=blue:s=80x40", "-vframes", "1", logo_path]
        subprocess.run(cmd_logo, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out_logo = os.path.join(tmpdir, "out_logo.mp4")
        ok_logo = render_clip_video(input_video, out_logo, start_time=0.5, end_time=2.0, format_type="shorts_vertical", logo_path=logo_path, logo_position="top_right", logo_opacity=0.85)
        assert ok_logo, "Logo overlay rendering failed"
        assert os.path.exists(out_logo) and os.path.getsize(out_logo) > 1024, "Output with logo does not exist or empty"
    print("✓ FFmpeg Clip Rendering & Logo Overlay tests passed!")


def test_json_parser():
    print("--> Testing Robust JSON Parser...")
    raw_markdown = """
    Here are the clips you requested:
    ```json
    {
        "clips": [
            {
                "start_time": 10.0,
                "end_time": 45.0,
                "title": "Amazing Secret",
                "hook": "You won't believe this",
                "description": "Great clip",
                "viral_score": 90,
                "category": "Educational",
                "reason": "Clear standalone explanation",
                "opening_quality": 9,
                "engagement_quality": 9,
                "standalone_quality": 10,
            }
        ]
    }
    ```
    Hope this helps!
    """
    parsed = extract_json_from_text(raw_markdown)
    assert parsed is not None, "JSON parser failed on markdown code fence"
    assert "clips" in parsed, "JSON parser failed to extract 'clips' key"
    assert len(parsed["clips"]) == 1
    assert parsed["clips"][0]["title"] == "Amazing Secret"
    print("✓ JSON parser tests passed!")


def test_seo_metadata_generation():
    print("--> Testing SEO Metadata & Best Title / Keyword Generation...")
    from services.seo_generator import generate_clip_seo_metadata, enrich_clip_dict
    
    best_title, keywords = generate_clip_seo_metadata(
        title="Rule 1 Payment Setup",
        hook="Do not make this mistake on your payment",
        transcript_text="Here is rule number one for getting paid on your account",
        video_title="Whop Clipping Tutorial (Nepali) | 7 Rules That Decide Your Pay",
        category="Highlight",
    )
    assert best_title and len(best_title) > 5, "Best title generation failed"
    assert len(keywords) >= 4, f"Expected at least 4 keywords, got {len(keywords)}"
    assert any("whop" in kw for kw in keywords), "Expected topic 'whop' in keywords"
    assert any("tutorial" in kw or "clipping" in kw for kw in keywords)

    # Test enrich_clip_dict
    clip_data = {"title": "Test Title", "hook": "Test Hook"}
    enriched = enrich_clip_dict(clip_data, video_title="Video About AI Tools")
    assert "best_title" in enriched and enriched["best_title"]
    assert "search_keywords" in enriched and len(enriched["search_keywords"]) > 0
    print("✓ SEO Metadata & Best Title / Keyword Generation passed!")


def test_timestamp_snapping_and_validation():
    print("--> Testing Timestamp Validator & Transcript Snapping...")
    segments = [
        TranscriptSegment(start=0.0, end=15.0, text="Welcome everyone to this tutorial."),
        TranscriptSegment(start=15.0, end=35.0, text="Today we are uncovering the biggest secret in AI."),
        TranscriptSegment(start=35.0, end=65.0, text="Here is exactly how it works step by step."),
        TranscriptSegment(start=65.0, end=90.0, text="And that is why everyone is talking about this."),
        TranscriptSegment(start=90.0, end=120.0, text="Make sure to subscribe for more updates."),
    ]
    transcript = FullTranscript(
        video_id="test1234567",
        language="en",
        duration=120.0,
        segments=segments,
        full_text=" ".join(s.text for s in segments),
    )

    # Raw clip with imprecise timestamps: 14.2 to 66.8
    raw_clip = {
        "start_time": 14.2,
        "end_time": 66.8,
        "title": "The Biggest AI Secret",
        "hook": "Today we are uncovering the biggest secret in AI.",
        "description": "Explains how AI works step by step.",
        "viral_score": 92,
        "category": "Educational",
        "reason": "Strong curiosity hook",
        "opening_quality": 9,
        "engagement_quality": 9,
        "standalone_quality": 10,
    }

    validated = validate_and_snap_clip(
        raw_clip=raw_clip,
        transcript=transcript,
        min_duration=20.0,
        max_duration=90.0,
        video_duration=120.0,
    )

    assert validated is not None, "Valid clip was rejected"
    # Snapped start should be 15.0 (closest start) and end should be 65.0 (closest end)
    assert validated.start_time == 15.0, f"Expected snapped start 15.0, got {validated.start_time}"
    assert validated.end_time == 65.0, f"Expected snapped end 65.0, got {validated.end_time}"
    assert validated.duration == 50.0
    assert "biggest secret in AI" in validated.transcript_text
    print("✓ Transcript snapping and validation tests passed!")


def test_deduplication_and_ranking():
    print("--> Testing Deduplication & Editorial Ranking...")
    clip_a = ClipItem(
        id="c1",
        start_time=15.0,
        end_time=55.0,
        duration=40.0,
        title="Secret Method Part 1",
        hook="Look at this trick",
        description="Great trick",
        viral_score=85.0,
        category="Tech",
        reason="Good tip",
        opening_quality=8.0,
        engagement_quality=8.0,
        standalone_quality=8.0,
        transcript_text="Look at this trick",
    )
    # Clip B heavily overlaps with Clip A (20.0 to 58.0) but has a higher viral score
    clip_b = ClipItem(
        id="c2",
        start_time=20.0,
        end_time=58.0,
        duration=38.0,
        title="Secret Method Complete",
        hook="Look at this incredible trick",
        description="Incredible trick",
        viral_score=94.0,
        category="Tech",
        reason="Better tip",
        opening_quality=9.5,
        engagement_quality=9.5,
        standalone_quality=9.5,
        transcript_text="Look at this incredible trick",
    )
    # Clip C is in a completely different timeline (80.0 to 115.0)
    clip_c = ClipItem(
        id="c3",
        start_time=80.0,
        end_time=115.0,
        duration=35.0,
        title="Final Conclusion",
        hook="And finally here is the result",
        description="Conclusion",
        viral_score=82.0,
        category="Summary",
        reason="Good summary",
        opening_quality=7.5,
        engagement_quality=8.0,
        standalone_quality=8.0,
        transcript_text="Final result",
    )

    merged = _merge_overlapping_clips([clip_a, clip_b, clip_c])
    assert len(merged) == 2, f"Expected 2 deduplicated clips, got {len(merged)}"
    # The higher scoring clip B should replace clip A
    assert any(c.title == "Secret Method Complete" for c in merged), "Higher scoring clip did not win deduplication"

    ranked = _rank_clips(merged, pref_min=30.0, pref_max=60.0)
    assert ranked[0].viral_score >= ranked[1].viral_score
    print("✓ Deduplication and ranking tests passed!")


def test_custom_prompt_support():
    print("--> Testing Custom Prompt / Focus Support...")
    from services.transcript_segmenter import TranscriptWindow
    from services.qwen_analyzer import _analyze_window_heuristic

    segments = [
        TranscriptSegment(start=0.0, end=15.0, text="Kai Cenat is live right now playing GTA 6 marathon."),
        TranscriptSegment(start=15.0, end=35.0, text="This is the most hilarious funny moment when he fell off the bike laughing."),
        TranscriptSegment(start=35.0, end=65.0, text="Look at that memorable reaction and crazy scream!"),
        TranscriptSegment(start=65.0, end=90.0, text="Later on they discussed serious game settings."),
    ]
    window = TranscriptWindow(
        window_id=1,
        start_time=0.0,
        end_time=90.0,
        segments=segments,
        formatted_text="\n".join(f"[{s.start:.1f}s - {s.end:.1f}s] {s.text}" for s in segments),
        word_count=50,
    )

    custom_prompt = "Funny moments from Kai Cenat's GTA 6 marathon. Memorable quotes and reactions."

    # Test heuristic analyzer with custom prompt
    cands = _analyze_window_heuristic(
        window=window,
        video_title="Kai Cenat GTA 6 Stream",
        min_duration=20.0,
        max_duration=60.0,
        custom_prompt=custom_prompt,
    )
    assert len(cands) > 0, "Expected heuristic analyzer to identify candidates"
    # Should match prompt keywords and reflect in reason
    top_cand = cands[0]
    assert "user focus" in top_cand["reason"].lower() or top_cand["viral_score"] >= 80.0

    # Test ranking boost with custom prompt
    clip_generic = ClipItem(
        id="c_gen",
        start_time=65.0,
        end_time=90.0,
        duration=25.0,
        title="Game Settings Discussion",
        hook="Discussion on game settings",
        description="Settings and audio setup",
        viral_score=85.0,
        category="Tech",
        reason="Good settings",
        opening_quality=8.0,
        engagement_quality=8.0,
        standalone_quality=8.0,
        transcript_text="Later on they discussed serious game settings.",
    )
    clip_kai = ClipItem(
        id="c_kai",
        start_time=15.0,
        end_time=55.0,
        duration=40.0,
        title="Kai Cenat Hilarious Reaction",
        hook="This is the most hilarious funny moment",
        description="Fell off bike laughing",
        viral_score=82.0,  # slightly lower base viral score, but matches prompt
        category="Humor",
        reason="Matches user focus",
        opening_quality=8.0,
        engagement_quality=8.0,
        standalone_quality=8.0,
        transcript_text="This is the most hilarious funny moment when he fell off the bike laughing. Look at that memorable reaction!",
    )

    ranked = _rank_clips([clip_generic, clip_kai], pref_min=30.0, pref_max=60.0, custom_prompt=custom_prompt)
    assert ranked[0].id == "c_kai", "Clip matching user custom prompt should be ranked #1"
    print("✓ Custom prompt and keyword matching tests passed!")


if __name__ == "__main__":
    test_ffmpeg_utilities()
    test_clip_rendering()
    test_json_parser()
    test_seo_metadata_generation()
    test_timestamp_snapping_and_validation()
    test_deduplication_and_ranking()
    test_custom_prompt_support()
    print("\nALL UNIT TESTS PASSED SUCCESSFULLY! ✨")
