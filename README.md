# AI YouTube Video Analysis & Clip Selection Engine

A lightweight, locally-running personal AI tool designed to analyze long YouTube videos, transcribe spoken dialogue with precise timestamps, and use AI to identify and rank the best moments for YouTube Shorts.

---

## 1. Hardware Inspection & Optimization Report

Before configuring the pipeline, the development machine was inspected:

| Resource | Specification | Optimization Strategy |
| :--- | :--- | :--- |
| **CPU** | Intel Core i7-7700HQ (8 threads @ 2.80GHz) | AVX2 vectorization used for CPU inference |
| **System RAM** | 15.5 GiB total (~9.7 GiB available) | Generous memory buffer for concurrent Whisper & Qwen |
| **GPU / VRAM** | NVIDIA GP106M [GeForce GTX 1060 Mobile] | Hardware detected via PCI; proprietary driver not active in user session. Designed with **automatic CPU fallback** using INT8 quantization |
| **Disk Space** | 234 GB (~1.6 GB available) | **Critical constraint**: temporary audio WAV files are automatically purged after transcription; compact Whisper `base`/`tiny` and quantized Qwen models (`qwen2.5:0.5b` / `qwen2.5:1.5b`) are recommended to avoid filling the disk |
| **FFmpeg** | Standalone static binaries in `./bin/ffmpeg` & `./bin/ffprobe` | Self-contained, zero root/sudo requirement |
| **Python** | Python 3.10.12 | Fully compatible with FastAPI, faster-whisper, and yt-dlp |

---

## 2. Architecture & File Structure

```
clipping/
├── app.py                      # FastAPI server & REST API
├── config.py                   # Central configuration (durations, paths, models)
├── requirements.txt            # Minimal dependencies
├── bin/                        # Standalone static FFmpeg & FFprobe binaries
│   ├── ffmpeg
│   └── ffprobe
├── models/
│   ├── __init__.py
│   └── clip.py                 # Pydantic schemas (Clips, Transcripts, Metadata)
├── services/
│   ├── __init__.py
│   ├── youtube_service.py      # yt-dlp metadata extraction & audio retrieval
│   ├── audio_extractor.py      # FFmpeg 16kHz mono WAV conversion
│   ├── transcription_service.py# faster-whisper timestamped transcription & caching
│   ├── transcript_segmenter.py # Overlapping semantic contextual windows
│   ├── qwen_analyzer.py        # Ollama Qwen evaluation & JSON schema extraction
│   ├── timestamp_validator.py  # Transcript snapping, boundary validation & text extraction
│   └── clip_selector.py        # Deduplication, temporal overlap merging & ranking
├── storage/
│   ├── transcripts/            # Cached full timestamped transcripts (.json)
│   ├── analyses/               # Cached top clip rankings and user edits (.json)
│   ├── cache/                  # Metadata cache (.json)
│   └── downloads/              # Temporary audio files (auto-cleaned)
├── utils/
│   ├── __init__.py
│   ├── ffmpeg_utils.py         # Subprocess wrappers, duration & timestamp formatting
│   └── json_parser.py          # Resilient LLM JSON extractor (handles code fences, trailing commas)
├── static/
│   ├── css/style.css           # Clean modern dark UI
│   └── js/app.js               # Interactive YouTube IFrame player, editor & sorter
├── templates/
│   └── index.html              # Web interface
└── tests/
    ├── test_components.py      # Component unit tests (FFmpeg, Validator, Parser, Selector)
    ├── test_api_endpoints.py   # FastAPI HTTP endpoint tests
    └── test_end_to_end.py      # Full pipeline integration test with real video
```

---

## 3. Workflow & AI Moment Evaluation

The application follows the required workflow:

```
PASTE YOUTUBE URL
       ↓
GET VIDEO INFORMATION (yt-dlp)
       ↓
EXTRACT AUDIO (FFmpeg 16kHz Mono)
       ↓
TRANSCRIBE VIDEO (faster-whisper)
       ↓
DIVIDE INTO OVERLAPPING CONTEXTUAL WINDOWS
       ↓
ANALYZE WITH LOCAL QWEN (Ollama)
       ↓
SNAP TIMESTAMPS TO REAL UTTERANCES & MERGE OVERLAPS
       ↓
RANK TOP 5–10 CLIPS
       ↓
PREVIEW IN SYNCHRONIZED PLAYER
       ↓
SELECT & EDIT TIMESTAMPS
       ↓
EXPORT & DOWNLOAD CLIPS (MP4 / SHORTS 9:16)
```

### AI Evaluation Criteria:
Moments are scored using:
- **Strong opening hook** (first 3 seconds)
- **Curiosity & surprising statements**
- **Emotional intensity or humor**
- **Educational / storytelling value**
- **Self-contained context** (no 10-minute prerequisite backstory)
- **Strong ending punchline**

### Anti-Hallucination Timestamp Snapping:
The AI is strictly prevented from inventing timestamps. The validator (`services/timestamp_validator.py`) locates the closest genuine transcript utterance boundaries in the audio and snaps `start_time` and `end_time` directly to them.

---

## 4. How to Run

### Step 1: Start Ollama (in a separate terminal)
To run Qwen locally with minimal hardware footprint:
```bash
ollama run qwen2.5:0.5b
# Or for slightly deeper reasoning if disk space permits:
# ollama run qwen2.5:1.5b
```

### Step 2: Start the Web Application
```bash
python3 app.py
```
Open your browser at:
```
http://127.0.0.1:8000
```

---

## 5. Review Interface Features

1. **YouTube URL Input**: Paste any video link (standard, youtu.be, or embed).
2. **Analysis Progress Bar**: Displays live pipeline stages (Metadata → Audio → Transcription → AI Analysis → Ranking).
3. **Synchronized Video Preview Player**: Clicking **▶ Preview** on any clip automatically seeks the YouTube player to `start_time`, plays the clip, and stops at `end_time`.
4. **Editable Timestamps & Titles**: Manually adjust `start_time` and `end_time` in `MM:SS` format; duration recalculates instantly. Click the title to customize it.
5. **Favorite Selection Checkboxes**: Check the clips you want for Shorts. Click **💾 Save Selected Clips** to persist your choices locally in `storage/analyses/{video_id}.json`.
6. **Transcript Drawer**: Expand the "Spoken Transcript & AI Editorial Reasoning" section to read the exact spoken dialogue and why the moment was selected.
7. **Sorting**: Sort clips dynamically by Viral Score, Timeline (Start Time), or Duration.
8. **Persistent Local Cache**: Once a video is transcribed or analyzed, re-opening it is instantaneous with zero redundant API or transcription overhead.
9. **FFmpeg Clip Export & Download**: Export individual clips or batch-export selected clips into ready-to-post MP4 videos with a choice of formats:
   - 📱 **Shorts 9:16 (Blur BG)**: Professional 1080x1920 layout with blurred background and centered 16:9 video
   - 📱 **Shorts 9:16 (Center Crop)**: 1080x1920 center-cropped vertical video
   - 🖥️ **Original 16:9**: Clean trimmed MP4 in original aspect ratio
   - 📦 **One-Click Batch ZIP**: Download all selected clips in a single zip archive.
10. **Watermark / Channel Logo Overlay**: Upload your custom PNG/JPG logo and burn it directly into the exported clips:
   - **Corner Placement**: ↗️ Top Right (recommended for Shorts to avoid YouTube UI occlusion), ↖️ Top Left, ↘️ Bottom Right, or ↙️ Bottom Left.
   - **Customizable Opacity**: 100% (Solid), 85% (Subtle), 75% (Light), or 50% (Translucent).
   - **Persistent Storage**: Upload once; your logo is saved locally in `storage/uploads/watermark_logo.png` for all future clip downloads.
# clipmaster
