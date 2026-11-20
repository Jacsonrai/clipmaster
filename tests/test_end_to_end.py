import sys
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from services.youtube_service import extract_video_info, get_or_download_audio_source
from services.audio_extractor import prepare_wav_for_transcription
from services.transcription_service import get_or_create_transcript
from services.clip_selector import select_and_rank_clips
from config import ANALYSES_DIR, TRANSCRIPTS_DIR


def test_full_pipeline():
    # Use "Me at the zoo" (jNQXAC9IVRw) - iconic 19s video, quick to download & transcribe
    test_url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    print(f"--> Step 1: Testing Metadata Extraction for {test_url}...")
    meta = extract_video_info(test_url)
    assert meta.video_id == "jNQXAC9IVRw"
    assert "zoo" in meta.title.lower() or len(meta.title) > 0
    assert meta.duration > 0
    print(f"✓ Metadata extracted: '{meta.title}' ({meta.duration}s)")

    print("--> Step 2: Testing Audio Download & Conversion...")
    audio_source = get_or_download_audio_source(meta.url, meta.video_id)
    assert audio_source.exists() and audio_source.stat().st_size > 0
    print(f"✓ Source audio downloaded: {audio_source.name} ({audio_source.stat().st_size} bytes)")

    wav_path = prepare_wav_for_transcription(audio_source, meta.video_id)
    assert wav_path.exists() and wav_path.stat().st_size > 0
    print(f"✓ WAV converted: {wav_path.name} ({wav_path.stat().st_size} bytes)")

    print("--> Step 3: Testing Speech Recognition with faster-whisper...")
    transcript = get_or_create_transcript(wav_path, meta.video_id, meta.duration, model_name="tiny")
    assert transcript.video_id == meta.video_id
    assert len(transcript.segments) > 0
    print(f"✓ Transcribed {len(transcript.segments)} segments! Language: {transcript.language}")
    for seg in transcript.segments[:3]:
        print(f"   [{seg.start:.2f}s - {seg.end:.2f}s] {seg.text}")

    print("--> Step 4: Testing AI Clip Selection & Ranking...")
    # Using min_duration 10s for this short video test
    result = select_and_rank_clips(
        metadata=meta,
        transcript=transcript,
        min_duration=10.0,
        max_duration=25.0,
        preferred_min=10.0,
        preferred_max=20.0,
        top_k=5,
        force_reanalyze=True,
    )

    assert result.total_clips > 0, "No clips were generated"
    assert (ANALYSES_DIR / f"{meta.video_id}.json").exists(), "Analysis result was not saved to disk"
    print(f"✓ Found {result.total_clips} top moments!")
    for idx, c in enumerate(result.clips, 1):
        print(f"   Clip #{idx}: [{c.start_time:.1f}s - {c.end_time:.1f}s] ({c.duration:.1f}s) Score: {c.viral_score} - '{c.title}'")

    print("\n✓ FULL END-TO-END WORKFLOW VERIFIED SUCCESSFULLY! 🎉")


if __name__ == "__main__":
    test_full_pipeline()
