import os
import shutil
import sys
from pathlib import Path

# Base Paths
BASE_DIR = Path(__file__).resolve().parent
BIN_DIR = BASE_DIR / "bin"
STORAGE_DIR = BASE_DIR / "storage"

TRANSCRIPTS_DIR = STORAGE_DIR / "transcripts"
ANALYSES_DIR = STORAGE_DIR / "analyses"
CACHE_DIR = STORAGE_DIR / "cache"
DOWNLOADS_DIR = STORAGE_DIR / "downloads"
EXPORTS_DIR = STORAGE_DIR / "exports"
UPLOADS_DIR = STORAGE_DIR / "uploads"
ACTIVE_LOGO_PATH = UPLOADS_DIR / "watermark_logo.png"

# Ensure storage directories exist
for directory in [TRANSCRIPTS_DIR, ANALYSES_DIR, CACHE_DIR, DOWNLOADS_DIR, EXPORTS_DIR, UPLOADS_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

# FFmpeg & FFprobe configuration
_EXE_EXT = ".exe" if sys.platform == "win32" else ""
LOCAL_FFMPEG = BIN_DIR / f"ffmpeg{_EXE_EXT}"
LOCAL_FFPROBE = BIN_DIR / f"ffprobe{_EXE_EXT}"

FFMPEG_PATH = str(LOCAL_FFMPEG) if LOCAL_FFMPEG.exists() and os.access(str(LOCAL_FFMPEG), os.X_OK) else (shutil.which("ffmpeg") or "ffmpeg")
FFPROBE_PATH = str(LOCAL_FFPROBE) if LOCAL_FFPROBE.exists() and os.access(str(LOCAL_FFPROBE), os.X_OK) else (shutil.which("ffprobe") or "ffprobe")

# Faster-Whisper configuration
# "tiny" (~75MB), "base" (~140MB), "small" (~460MB), "medium" (~1.5GB)
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
WHISPER_COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
# Language code (e.g. "auto", "ne", "en", "hi"); "auto" lets Whisper auto-detect
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "auto")

# Ollama & Qwen configuration
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen2.5:0.5b")
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "120"))

# Clip duration boundaries (in seconds)
MIN_CLIP_DURATION = float(os.getenv("MIN_CLIP_DURATION", "20.0"))
PREF_CLIP_DURATION_MIN = float(os.getenv("PREF_CLIP_DURATION_MIN", "30.0"))
PREF_CLIP_DURATION_MAX = float(os.getenv("PREF_CLIP_DURATION_MAX", "60.0"))
MAX_CLIP_DURATION = float(os.getenv("MAX_CLIP_DURATION", "90.0"))

# Segmentation window settings
WINDOW_SIZE_SECONDS = float(os.getenv("WINDOW_SIZE_SECONDS", "120.0"))
WINDOW_OVERLAP_SECONDS = float(os.getenv("WINDOW_OVERLAP_SECONDS", "30.0"))

# Target clip count
TOP_CLIPS_COUNT = int(os.getenv("TOP_CLIPS_COUNT", "10"))

# Server settings
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8000"))
