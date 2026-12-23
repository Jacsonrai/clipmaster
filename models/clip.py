from typing import List, Optional
from pydantic import BaseModel, Field


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str


class FullTranscript(BaseModel):
    video_id: str
    language: str = "en"
    duration: float
    segments: List[TranscriptSegment]
    full_text: str = ""


class VideoMetadata(BaseModel):
    video_id: str
    url: str
    title: str
    duration: float
    thumbnail: str
    channel: Optional[str] = None
    description: Optional[str] = None
    source: str = "youtube"  # "youtube" or "facebook"


class RawClipSuggestion(BaseModel):
    start_time: float
    end_time: float
    title: str
    hook: str
    description: str
    viral_score: float = Field(ge=0, le=100)
    category: str = "General"
    reason: str
    opening_quality: float = Field(ge=0, le=10)
    engagement_quality: float = Field(ge=0, le=10)
    standalone_quality: float = Field(ge=0, le=10)
    best_title: Optional[str] = None
    search_keywords: List[str] = Field(default_factory=list)


class ClipItem(RawClipSuggestion):
    id: str
    duration: float
    transcript_text: str = ""
    selected: bool = False


class AnalysisResult(BaseModel):
    video_id: str
    metadata: VideoMetadata
    clips: List[ClipItem]
    total_clips: int
    analyzed_at: str
    model_used: str = "qwen2.5:0.5b"
    custom_prompt: Optional[str] = None
    analysis_mode: str = "speech"  # "speech" or "music"
    status: str = "completed"


class AnalyzeRequest(BaseModel):
    url: str
    custom_prompt: Optional[str] = None
    language: Optional[str] = None  # "auto" (default), "ne", "en", "hi", etc.
    analysis_mode: str = "speech"  # "speech" (Whisper + Qwen) or "music" (Chorus / Beat Drop)
    min_duration: Optional[float] = None
    max_duration: Optional[float] = None
    preferred_min: Optional[float] = None
    preferred_max: Optional[float] = None
    model_name: Optional[str] = None
    force_reanalyze: bool = False


class SaveSelectionRequest(BaseModel):
    video_id: str
    clips: List[ClipItem]


class ExportClipRequest(BaseModel):
    video_id: str
    clip_id: str
    start_time: float
    end_time: float
    title: Optional[str] = "clip"
    format_type: str = "shorts_vertical"  # "shorts_vertical", "crop_vertical", "facecam_split", "original"
    facecam_placement: str = "top"  # "top" (cam top / play bottom) or "bottom" (play top / cam bottom)
    facecam_corner: str = "auto"  # "auto", "top_left", "mid_left", "bottom_left", "top_right", "mid_right", "bottom_right"
    use_logo: bool = False
    logo_position: str = "top_right"  # "top_right", "top_left", "bottom_right", "bottom_left"
    logo_opacity: float = 0.9
    use_visual_hook: bool = False
    hook_text: Optional[str] = None
    hook_accent_color: str = "yellow"  # "yellow", "cyan", "green", "red", "orange", "white"
    hook_duration: float = 3.8
    use_captions: bool = False


class ExportBatchRequest(BaseModel):
    video_id: str
    format_type: str = "shorts_vertical"  # "shorts_vertical", "crop_vertical", "facecam_split", "original"
    facecam_placement: str = "top"
    facecam_corner: str = "auto"
    clip_ids: Optional[List[str]] = None
    use_logo: bool = False
    logo_position: str = "top_right"
    logo_opacity: float = 0.9
    use_visual_hook: bool = False
    hook_accent_color: str = "yellow"
    hook_duration: float = 3.8
    use_captions: bool = False
