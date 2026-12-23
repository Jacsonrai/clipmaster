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


def test_scenario_specific_unique_titles():
    print("--> Testing Scenario-Specific & Unique Clip Title Repair...")
    from services.seo_generator import repair_clips_titles, is_generic_or_copied_title

    assert is_generic_or_copied_title("A surprising discovery")
    assert is_generic_or_copied_title("The Secret Hack That Changes EVERYTHING 🤯")
    assert is_generic_or_copied_title("You won't believe what happened next")
    assert is_generic_or_copied_title(
        "Memorable quotes from Kai Cenat's GTA 6 marathon",
        custom_prompt="Funny moments and memorable quotes from Kai Cenat's GTA 6 marathon",
    )

    clips = [
        {
            "id": "c1",
            "title": "A surprising discovery",
            "best_title": "The Secret Hack That Changes EVERYTHING 🤯",
            "hook": "You won't believe what happened next",
            "category": "Educational",
            "transcript_text": "Watch out! Josh grabbed the sword and chased Nolan into the swamp!",
            "search_keywords": ["viral tips", "how to grow fast", "content creation secrets"],
        },
        {
            "id": "c2",
            "title": "A surprising discovery",
            "best_title": "The Secret Hack That Changes EVERYTHING 🤯",
            "hook": "You won't believe what happened next",
            "category": "Educational",
            "transcript_text": "Are we forming a secret alliance before the final timer runs out?",
            "search_keywords": ["tension", "tension", "tension"],
        },
        {
            "id": "c3",
            "title": "Memorable quotes from Kai Cenat's GTA 6 marathon",
            "best_title": "The Secret Hack That Changes EVERYTHING 🤯",
            "hook": "Watch this interesting moment",
            "category": "Highlight",
            "transcript_text": "Bro, why did the cops spawn right inside the garage?! That is insane!",
            "search_keywords": [],
        },
    ]

    modified = repair_clips_titles(
        clips,
        video_title="$250,000 Hunger Games In Real Life",
        custom_prompt="Memorable quotes from Kai Cenat's GTA 6 marathon",
    )
    assert modified is True
    titles = [c["title"] for c in clips]
    best_titles = [c["best_title"] for c in clips]

    assert len(set(titles)) == 3, f"Titles should all be unique, got: {titles}"
    assert len(set(best_titles)) == 3, f"Best titles should all be unique, got: {best_titles}"
    assert all("surprising discovery" not in t.lower() for t in titles)
    assert all("secret hack" not in b.lower() for b in best_titles)
    assert any("josh" in t.lower() or "sword" in t.lower() for t in [titles[0]])
    assert any("alliance" in t.lower() for t in [titles[1]])
    assert any("cops" in t.lower() or "garage" in t.lower() for t in [titles[2]])
    print("✓ Scenario-specific unique title tests passed!")


def test_facecam_detection_and_split_rendering():
    print("--> Testing Streamer Facecam Detection & Split-Screen Rendering...")
    import subprocess
    import av
    from config import FFMPEG_PATH
    from services.facecam_detector import detect_facecam_region
    from utils.visual_hook_ass import generate_clip_ass_file

    with tempfile.TemporaryDirectory() as tmpdir:
        # 1. Synthetic video WITH a PiP facecam box in top-left (skin-toned animated circle over room bg)
        pip_video = os.path.join(tmpdir, "pip_stream.mp4")
        # Background has dynamic moving pattern (testsrc2), PiP box in top-left (320x180) has warm skin-colored moving face box
        cmd_pip = [
            FFMPEG_PATH, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=4:size=1280x720:rate=15",
            "-f", "lavfi", "-i", "color=c=#243248:s=320x180:d=4:r=15",
            "-f", "lavfi", "-i", "color=c=#d69974:s=110x130:d=4:r=15",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-filter_complex",
            "[1:v][2:v]overlay=x='105+18*sin(t*4)':y=25[cam];[0:v][cam]overlay=0:0[v]",
            "-map", "[v]", "-map", "3:a",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            pip_video,
        ]
        res = subprocess.run(cmd_pip, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert res.returncode == 0, f"Failed to build synthetic PiP video: {res.stderr.decode()}"

        box = detect_facecam_region(pip_video, start_time=0.2, end_time=3.8)
        assert box.detected is True, f"Expected facecam to be detected, got: {box}"
        assert box.x <= 24 and box.y <= 24, f"Expected top-left cam box, got {box}"
        assert 260 <= box.width <= 380 and 140 <= box.height <= 230, f"Unexpected cam size {box}"

        # Render both top and bottom split-screen clips with ASS visual hook
        ass_path = Path(tmpdir) / "hook.ass"
        generate_clip_ass_file(
            output_ass_path=ass_path,
            format_type="facecam_split",
            clip_duration=2.5,
            use_visual_hook=True,
            hook_text="STREAMER | REACTS | LIVE",
            facecam_placement="top",
        )
        out_top = os.path.join(tmpdir, "split_top.mp4")
        ok_top = render_clip_video(
            pip_video, out_top, start_time=0.5, end_time=3.0,
            format_type="facecam_split",
            ass_path=str(ass_path),
            cam_rect=(box.x, box.y, box.width, box.height),
            video_dims=(box.video_width, box.video_height),
            facecam_placement="top",
        )
        assert ok_top and os.path.exists(out_top), "Facecam top split rendering failed"
        c_top = av.open(out_top)
        assert c_top.streams.video[0].width == 1080 and c_top.streams.video[0].height == 1920
        c_top.close()

        out_bot = os.path.join(tmpdir, "split_bot.mp4")
        ok_bot = render_clip_video(
            pip_video, out_bot, start_time=0.5, end_time=3.0,
            format_type="facecam_split",
            cam_rect=(box.x, box.y, box.width, box.height),
            video_dims=(box.video_width, box.video_height),
            facecam_placement="bottom",
        )
        assert ok_bot and os.path.exists(out_bot), "Facecam bottom split rendering failed"
        c_bot = av.open(out_bot)
        assert c_bot.streams.video[0].width == 1080 and c_bot.streams.video[0].height == 1920
        c_bot.close()

        # 2. Synthetic video WITHOUT any PiP facecam
        no_pip_video = os.path.join(tmpdir, "no_pip.mp4")
        cmd_nopip = [
            FFMPEG_PATH, "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=3:size=1280x720:rate=15",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            no_pip_video,
        ]
        subprocess.run(cmd_nopip, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        no_box = detect_facecam_region(no_pip_video, start_time=0.2, end_time=2.8)
        assert no_box.detected is False, f"Expected no facecam on plain video, got {no_box}"

    print("✓ Streamer facecam detection & split-screen rendering tests passed!")


def test_nepali_language_support():
    print("--> Testing Nepali / Devanagari Language Support...")
    import json
    import subprocess
    from config import FFMPEG_PATH
    from services.transcription_service import normalize_language_code
    from services.seo_generator import (
        _normalize_for_match,
        _clean_words,
        _sentence_candidates_from_transcript,
        generate_clip_seo_metadata,
    )
    from services.qwen_analyzer import _analyze_window_heuristic
    from services.transcript_segmenter import TranscriptWindow
    from utils.visual_hook_ass import (
        has_devanagari,
        split_grapheme_clusters,
        build_hook_lines,
        generate_clip_ass_file,
    )

    # 1. Language code normalization
    assert normalize_language_code("auto") is None
    assert normalize_language_code("ne") == "ne"
    assert normalize_language_code("NE") == "ne"
    assert normalize_language_code("en") == "en"

    # 2. Devanagari matra-safe normalization & sentence splitting on '।'
    nepali_text = "यो एउटा अचम्मको रहस्य हो। तपाईंले यो गल्ती कहिल्यै नगर्नुहोस्! सफलता पाउने सही तरिका यही हो।"
    norm = _normalize_for_match("नेपाली भिडियोको रहस्य।")
    assert "नेपाली" in norm and "रहस्य" in norm, f"Devanagari matras were broken: {norm}"

    words = _clean_words(nepali_text)
    assert "रहस्य" in words and "गल्ती" in words, f"Expected Nepali keywords in {words}"
    assert "हो" not in words and "यो" not in words, f"Expected Nepali stopwords filtered: {words}"

    sents = _sentence_candidates_from_transcript(nepali_text)
    assert len(sents) >= 2, f"Expected sentence splitting on Devanagari '।', got {sents}"

    best_title, kws = generate_clip_seo_metadata(
        title="",
        hook="",
        transcript_text=nepali_text,
        video_title="नेपाली युट्युब टिप्स | सफलता पाउने तरिका",
        category="Tutorial",
    )
    assert best_title and len(kws) >= 4, f"Nepali SEO generation failed: {best_title}, {kws}"

    # 3. Heuristic analyzer on Nepali transcript
    nepali_segs = [
        TranscriptSegment(start=0.0, end=12.0, text="नमस्ते साथीहरू, आज म एउटा अचम्मको रहस्य भन्न गइरहेको छु।"),
        TranscriptSegment(start=12.0, end=28.0, text="तपाईंले यो गल्ती कहिल्यै नगर्नुहोस्, नत्र पैसा र समय दुवै बर्बाद हुन्छ!"),
        TranscriptSegment(start=28.0, end=42.0, text="सफलता पाउने सबैभन्दा महत्त्वपूर्ण नियम यही हो।"),
    ]
    win = TranscriptWindow(
        window_id=0,
        start_time=0.0,
        end_time=42.0,
        segments=nepali_segs,
        formatted_text="\n".join(f"[{s.start:.1f}s - {s.end:.1f}s] {s.text}" for s in nepali_segs),
    )
    cands = _analyze_window_heuristic(win, "नेपाली टिप्स", min_duration=20.0, max_duration=60.0)
    assert len(cands) >= 1, "Nepali heuristic analyzer returned no clips"
    assert cands[0]["viral_score"] >= 70.0

    # 4. Devanagari grapheme clusters & ASS hook/caption generation + FFmpeg burn-in
    assert has_devanagari("नेपाली")
    assert not has_devanagari("English only")
    clusters = split_grapheme_clusters("नेपाली")
    assert clusters == ["ने", "पा", "ली"], f"Unexpected Devanagari grapheme clusters: {clusters}"
    conj_clusters = split_grapheme_clusters("गल्ती")
    assert conj_clusters == ["ग", "ल्ती"], f"Expected conjunct cluster 'ल्ती', got {conj_clusters}"

    top_l, hero_w, bot_l = build_hook_lines(hook="तपाईंले यो गल्ती कहिल्यै नगर्नुहोस्।")
    assert hero_w and has_devanagari(hero_w), f"Expected Devanagari hero word, got {(top_l, hero_w, bot_l)}"

    with tempfile.TemporaryDirectory() as tmpdir:
        transcript_path = Path(tmpdir) / "nepali_t.json"
        transcript_path.write_text(
            json.dumps({
                "video_id": "nepali_test",
                "language": "ne",
                "duration": 3.0,
                "segments": [
                    {"start": 0.2, "end": 1.4, "text": "नमस्ते नेपाली साथीहरू"},
                    {"start": 1.4, "end": 2.8, "text": "यो अचम्मको रहस्य हो।"},
                ],
                "full_text": "नमस्ते नेपाली साथीहरू यो अचम्मको रहस्य हो।",
            }, ensure_ascii=False),
            encoding="utf-8",
        )
        ass_path = Path(tmpdir) / "nepali_hook.ass"
        generate_clip_ass_file(
            output_ass_path=ass_path,
            format_type="shorts_vertical",
            clip_duration=2.5,
            use_visual_hook=True,
            clip_hook="यो अचम्मको रहस्य हो।",
            use_captions=True,
            transcript_path=transcript_path,
            clip_start=0.0,
            clip_end=2.5,
        )
        ass_content = ass_path.read_text(encoding="utf-8")
        assert "DejaVu Sans" not in ass_content, "Expected Devanagari font instead of DejaVu Sans"
        assert "अचम्मको" in ass_content or "रहस्य" in ass_content

        # Verify FFmpeg renders the Nepali ASS overlay cleanly
        in_vid = os.path.join(tmpdir, "in.mp4")
        out_vid = os.path.join(tmpdir, "out_ne.mp4")
        subprocess.run(
            [FFMPEG_PATH, "-y", "-f", "lavfi", "-i", "testsrc=duration=3:size=640x360:rate=15",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:v", "libx264", "-c:a", "aac", in_vid],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
        )
        ok = render_clip_video(in_vid, out_vid, start_time=0.0, end_time=2.5, format_type="shorts_vertical", ass_path=str(ass_path))
        assert ok and os.path.exists(out_vid) and os.path.getsize(out_vid) > 1024

    print("✓ Nepali / Devanagari Language Support tests passed!")


def test_music_chorus_mode_and_facebook_urls():
    print("--> Testing Music / Chorus Mode & Facebook URL Support...")
    import json
    import wave
    import numpy as np
    from config import ANALYSES_DIR, CACHE_DIR
    from services.youtube_service import (
        detect_video_source,
        extract_facebook_video_id,
        extract_video_identifier,
    )
    from services.clip_exporter import _resolve_video_url
    from services.music_analyzer import analyze_music_video

    # 1. Facebook URL detection & identifier extraction
    assert detect_video_source("https://www.facebook.com/watch/?v=1234567890123") == "facebook"
    assert detect_video_source("https://fb.watch/abcXYZ123/") == "facebook"
    assert detect_video_source("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "youtube"

    assert extract_facebook_video_id("https://www.facebook.com/watch/?v=1234567890123") == "fb_1234567890123"
    assert extract_facebook_video_id("https://www.facebook.com/reel/987654321098") == "fb_987654321098"
    assert extract_facebook_video_id("https://www.facebook.com/somepage/videos/555666777888/") == "fb_555666777888"
    fb_short_id = extract_facebook_video_id("https://fb.watch/abcXYZ123/")
    assert fb_short_id and fb_short_id.startswith("fb_") and len(fb_short_id) == 15

    src, vid_id, canon = extract_video_identifier("https://www.facebook.com/reel/987654321098")
    assert src == "facebook" and vid_id == "fb_987654321098" and "facebook.com/reel/987654321098" in canon

    # Verify _resolve_video_url resolves cached Facebook URL
    test_fb_id = "fb_test_resolve_999"
    meta_cache = CACHE_DIR / f"{test_fb_id}_meta.json"
    try:
        meta_cache.write_text(json.dumps({"url": "https://www.facebook.com/watch/?v=999888777"}), encoding="utf-8")
        assert _resolve_video_url(test_fb_id) == "https://www.facebook.com/watch/?v=999888777"
    finally:
        if meta_cache.exists():
            meta_cache.unlink()

    # 2. Music / Chorus mode on synthetic 120s song with two loud repeated choruses:
    #    0-30s quiet verse, 30-60s LOUD chorus #1, 60-85s quiet bridge, 85-115s LOUD chorus #2, 115-120s outro
    sr = 16000
    duration_s = 120
    t = np.linspace(0, duration_s, sr * duration_s, endpoint=False, dtype=np.float32)

    # Quiet verse/bridge base
    sig = 0.08 * np.sin(2 * np.pi * 220 * t)

    # Repeated rich chorus melody + rhythmic pulse at [30..60s] and [85..115s]
    def make_chorus(t_slice):
        beat = 0.5 + 0.5 * np.maximum(0.0, np.sin(2 * np.pi * 2.0 * t_slice))
        return beat * (
            0.45 * np.sin(2 * np.pi * 440 * t_slice)
            + 0.25 * np.sin(2 * np.pi * 660 * t_slice)
            + 0.15 * np.sin(2 * np.pi * 880 * t_slice)
        )

    c1_mask = (t >= 30.0) & (t < 60.0)
    c2_mask = (t >= 85.0) & (t < 115.0)
    sig[c1_mask] = make_chorus(t[c1_mask] - 30.0)
    sig[c2_mask] = make_chorus(t[c2_mask] - 85.0)

    pcm16 = np.clip(sig * 32767.0, -32768, 32767).astype(np.int16)

    test_song_id = "test_music_song_01"
    analysis_out = ANALYSES_DIR / f"{test_song_id}.json"
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            wav_path = Path(tmpdir) / "song.wav"
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(pcm16.tobytes())

            meta = VideoMetadata(
                video_id=test_song_id,
                url=f"https://www.youtube.com/watch?v={test_song_id}",
                title="नेपाली गीत - Official Music Video",
                duration=float(duration_s),
                thumbnail="",
                channel="Nepali Music",
                source="youtube",
            )
            result = analyze_music_video(
                wav_path=wav_path,
                metadata=meta,
                min_duration=20.0,
                max_duration=45.0,
                preferred_min=25.0,
                preferred_max=35.0,
                cleanup_wav=True,
            )

            assert result.analysis_mode == "music"
            assert len(result.clips) >= 2, f"Expected >=2 music clips, got {len(result.clips)}"
            # Top clip should overlap heavily with one of the two chorus windows [30..60] or [85..115]
            top = result.clips[0]
            ov1 = max(0.0, min(top.end_time, 60.0) - max(top.start_time, 30.0))
            ov2 = max(0.0, min(top.end_time, 115.0) - max(top.start_time, 85.0))
            assert max(ov1, ov2) >= 20.0, f"Top music clip {top.start_time}-{top.end_time} missed chorus windows!"
            assert top.viral_score >= 75.0
    finally:
        if analysis_out.exists():
            analysis_out.unlink()

    print("✓ Music / Chorus Mode & Facebook URL Support tests passed!")


if __name__ == "__main__":
    test_ffmpeg_utilities()
    test_clip_rendering()
    test_json_parser()
    test_seo_metadata_generation()
    test_timestamp_snapping_and_validation()
    test_deduplication_and_ranking()
    test_custom_prompt_support()
    test_scenario_specific_unique_titles()
    test_facecam_detection_and_split_rendering()
    test_nepali_language_support()
    test_music_chorus_mode_and_facebook_urls()
    print("\nALL UNIT TESTS PASSED SUCCESSFULLY! ✨")
