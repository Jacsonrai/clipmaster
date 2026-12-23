import asyncio
import json
import logging
from pathlib import Path
import shutil
import psutil
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from config import (
    ACTIVE_LOGO_PATH,
    ANALYSES_DIR,
    BASE_DIR,
    DOWNLOADS_DIR,
    EXPORTS_DIR,
    HOST,
    PORT,
    QWEN_MODEL,
    TRANSCRIPTS_DIR,
    UPLOADS_DIR,
    WHISPER_COMPUTE_TYPE,
    WHISPER_DEVICE,
    WHISPER_MODEL,
)
from models.clip import (
    AnalysisResult,
    AnalyzeRequest,
    ExportBatchRequest,
    ExportClipRequest,
    SaveSelectionRequest,
)
from services import (
    analyze_music_video,
    check_ollama_availability,
    ensure_video_source,
    export_batch_clips,
    export_clip,
    extract_video_info,
    get_or_create_transcript,
    get_or_download_audio_source,
    prepare_wav_for_transcription,
    select_and_rank_clips,
)
from services.progress_manager import job_manager
from utils.ffmpeg_utils import check_ffmpeg_installed

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ai_clip_analyzer")

app = FastAPI(
    title="AI YouTube Video Analysis & Clip Selection Engine",
    description="Personal AI tool for analyzing YouTube videos and identifying top moments for Shorts",
    version="1.0.0",
)

# Static and template directories
static_dir = BASE_DIR / "static"
templates_dir = BASE_DIR / "templates"

app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", response_class=FileResponse)
async def serve_index():
    """Serves the main clip review web interface."""
    return FileResponse(str(templates_dir / "index.html"))


@app.get("/api/health")
async def get_health():
    """Returns local system, hardware, whisper, and Ollama status."""
    ffmpeg_ok = check_ffmpeg_installed()
    ollama_info = check_ollama_availability()

    # System resources
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage(str(BASE_DIR))

    return {
        "status": "healthy",
        "ffmpeg": {
            "available": ffmpeg_ok,
        },
        "whisper": {
            "model": WHISPER_MODEL,
            "device": WHISPER_DEVICE,
            "compute_type": WHISPER_COMPUTE_TYPE,
        },
        "ollama": ollama_info,
        "system": {
            "ram_total_gb": round(ram.total / (1024**3), 1),
            "ram_available_gb": round(ram.available / (1024**3), 1),
            "disk_free_gb": round(disk.free / (1024**3), 1),
        },
    }


def _run_analysis_pipeline(job_id: str, req: AnalyzeRequest):
    """Executes the pipeline synchronously in worker thread, pushing real-time progress."""
    job = job_manager.get_job(job_id)
    if not job:
        return

    def progress_cb(pct: int, stage: str, detail: str, icon: str = "⚡"):
        job.update(percent=pct, stage=stage, detail=detail, log_icon=icon)

    try:
        # Step 1: Video metadata
        progress_cb(5, "Connecting", f"Connecting for URL: {req.url}", "🔗")
        metadata = extract_video_info(req.url, progress_cb=progress_cb)
        video_id = metadata.video_id
        requested_mode = (req.analysis_mode or "speech").strip().lower()
        if requested_mode not in ("speech", "music"):
            requested_mode = "speech"

        # Check existing analysis cache if force_reanalyze is False
        analysis_path = ANALYSES_DIR / f"{video_id}.json"
        cached_matches = True
        if not req.force_reanalyze and analysis_path.exists():
            try:
                with open(analysis_path, "r", encoding="utf-8") as f:
                    cached_analysis = json.load(f)
                    cached_prompt = (cached_analysis.get("custom_prompt") or "").strip()
                    req_prompt = (req.custom_prompt or "").strip()
                    cached_mode = (cached_analysis.get("analysis_mode") or "speech").strip().lower()

                    if cached_prompt != req_prompt or cached_mode != requested_mode:
                        cached_matches = False
                        logger.info(
                            f"Cached analysis (mode={cached_mode}, prompt='{cached_prompt}') differs from request "
                            f"(mode={requested_mode}, prompt='{req_prompt}'). Re-analyzing."
                        )
                    else:
                        if cached_mode != "music":
                            from services.seo_generator import repair_clips_titles
                            vid_title = cached_analysis.get("metadata", {}).get("title", "")
                            modified = repair_clips_titles(
                                cached_analysis.get("clips", []),
                                video_title=vid_title,
                                custom_prompt=cached_prompt,
                            )
                            if modified:
                                with open(analysis_path, "w", encoding="utf-8") as fw:
                                    json.dump(cached_analysis, fw, indent=2, ensure_ascii=False)
                        progress_cb(100, "Cache Hit", f"Loaded previously analyzed project ({len(cached_analysis.get('clips', []))} clips)", "⚡")
                        result = AnalysisResult(**cached_analysis)
                        job.complete(result)
                        return
            except Exception as e:
                logger.warning(f"Error loading existing analysis: {e}")

        # Music / Chorus Mode: analyze audio waveform directly without Whisper/Ollama
        if requested_mode == "music":
            audio_source = get_or_download_audio_source(url=metadata.url, video_id=video_id, progress_cb=progress_cb)
            wav_path = prepare_wav_for_transcription(audio_source_path=audio_source, video_id=video_id, progress_cb=progress_cb)
            result = analyze_music_video(
                wav_path=wav_path,
                metadata=metadata,
                min_duration=req.min_duration or 20.0,
                max_duration=req.max_duration or 90.0,
                preferred_min=req.preferred_min or 30.0,
                preferred_max=req.preferred_max or 60.0,
                custom_prompt=req.custom_prompt,
                cleanup_wav=True,
                progress_cb=progress_cb,
            )
            job.complete(result)
            return

        # Step 2 & 3: Audio & Transcription
        from services.transcription_service import normalize_language_code
        requested_lang = normalize_language_code(req.language)
        transcript_path = TRANSCRIPTS_DIR / f"{video_id}.json"
        use_cached_transcript = False
        if transcript_path.exists():
            try:
                with open(transcript_path, "r", encoding="utf-8") as f:
                    from models.clip import FullTranscript
                    cached_t = FullTranscript(**json.load(f))
                if requested_lang and (cached_t.language or "").lower() != requested_lang:
                    logger.info(
                        f"Cached transcript language '{cached_t.language}' != requested '{requested_lang}'; re-transcribing."
                    )
                    cached_matches = False
                else:
                    progress_cb(35, "Transcript Cache", "Reusing previously generated speech transcript", "📄")
                    transcript = cached_t
                    use_cached_transcript = True
            except Exception as e:
                logger.warning(f"Error reading cached transcript: {e}")

        if not use_cached_transcript:
            audio_source = get_or_download_audio_source(url=metadata.url, video_id=video_id, progress_cb=progress_cb)
            wav_path = prepare_wav_for_transcription(audio_source_path=audio_source, video_id=video_id, progress_cb=progress_cb)
            transcript = get_or_create_transcript(
                wav_path=wav_path,
                video_id=video_id,
                duration=metadata.duration,
                language=requested_lang,
                force_retranscribe=bool(requested_lang),
                cleanup_wav=True,
                progress_cb=progress_cb,
            )

        # Step 4 & 5: AI Evaluation, Snapping & Ranking
        result = select_and_rank_clips(
            metadata=metadata,
            transcript=transcript,
            custom_prompt=req.custom_prompt,
            min_duration=req.min_duration or 20.0,
            max_duration=req.max_duration or 90.0,
            preferred_min=req.preferred_min or 30.0,
            preferred_max=req.preferred_max or 60.0,
            model_name=req.model_name or QWEN_MODEL,
            force_reanalyze=req.force_reanalyze or (not cached_matches),
            progress_cb=progress_cb,
        )

        job.complete(result)

    except Exception as e:
        logger.error(f"Job {job_id} error: {e}", exc_info=True)
        job.fail(str(e))


@app.post("/api/analyze/start")
async def start_analysis(req: AnalyzeRequest, bg_tasks: BackgroundTasks):
    """Starts an asynchronous analysis job and returns a job_id for live progress tracking."""
    job = job_manager.create_job(req.url)
    bg_tasks.add_task(_run_analysis_pipeline, job.job_id, req)
    return {"job_id": job.job_id, "status": "started"}


@app.get("/api/analyze/progress/{job_id}")
async def get_job_progress(job_id: str):
    """Returns the live progress, active stage, and log messages for an analysis job."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_dict()


@app.get("/api/analyze/stream/{job_id}")
async def stream_job_progress(job_id: str):
    """Server-Sent Events (SSE) endpoint for real-time progress streaming."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_generator():
        last_log_count = 0
        while True:
            current_dict = job.to_dict()
            yield f"data: {json.dumps(current_dict)}\n\n"
            if job.status in ["completed", "failed"]:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/analyze", response_model=AnalysisResult)
async def analyze_video(req: AnalyzeRequest):
    """Synchronous fallback analysis endpoint."""
    metadata = extract_video_info(req.url)
    video_id = metadata.video_id
    requested_mode = (req.analysis_mode or "speech").strip().lower()

    if requested_mode == "music":
        audio_source = get_or_download_audio_source(url=metadata.url, video_id=video_id)
        wav_path = prepare_wav_for_transcription(audio_source_path=audio_source, video_id=video_id)
        return analyze_music_video(
            wav_path=wav_path,
            metadata=metadata,
            min_duration=req.min_duration or 20.0,
            max_duration=req.max_duration or 90.0,
            preferred_min=req.preferred_min or 30.0,
            preferred_max=req.preferred_max or 60.0,
            custom_prompt=req.custom_prompt,
            cleanup_wav=True,
        )

    transcript_path = TRANSCRIPTS_DIR / f"{video_id}.json"
    if transcript_path.exists():
        with open(transcript_path, "r", encoding="utf-8") as f:
            from models.clip import FullTranscript
            transcript = FullTranscript(**json.load(f))
    else:
        audio_source = get_or_download_audio_source(url=metadata.url, video_id=video_id)
        wav_path = prepare_wav_for_transcription(audio_source_path=audio_source, video_id=video_id)
        transcript = get_or_create_transcript(
            wav_path=wav_path,
            video_id=video_id,
            duration=metadata.duration,
            language=req.language,
            cleanup_wav=True,
        )

    return select_and_rank_clips(
        metadata=metadata,
        transcript=transcript,
        custom_prompt=req.custom_prompt,
        min_duration=req.min_duration or 20.0,
        max_duration=req.max_duration or 90.0,
        preferred_min=req.preferred_min or 30.0,
        preferred_max=req.preferred_max or 60.0,
        model_name=req.model_name or QWEN_MODEL,
        force_reanalyze=req.force_reanalyze,
    )


@app.get("/api/analyses")
async def list_analyses():
    """Lists previously analyzed videos saved locally."""
    results = []
    for filepath in ANALYSES_DIR.glob("*.json"):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                results.append({
                    "video_id": data.get("video_id"),
                    "title": data.get("metadata", {}).get("title"),
                    "thumbnail": data.get("metadata", {}).get("thumbnail"),
                    "total_clips": data.get("total_clips"),
                    "analyzed_at": data.get("analyzed_at"),
                })
        except Exception:
            continue
    return results


@app.get("/api/analyses/{video_id}")
async def get_analysis(video_id: str):
    """Retrieves saved analysis for a video ID."""
    filepath = ANALYSES_DIR / f"{video_id}.json"
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Analysis not found")
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    if data.get("analysis_mode") != "music":
        from services.seo_generator import repair_clips_titles
        vid_title = data.get("metadata", {}).get("title", "")
        cached_prompt = data.get("custom_prompt") or ""
        if repair_clips_titles(data.get("clips", []), video_title=vid_title, custom_prompt=cached_prompt):
            with open(filepath, "w", encoding="utf-8") as fw:
                json.dump(data, fw, indent=2, ensure_ascii=False)
    return data


@app.post("/api/analyses/{video_id}/save")
async def save_selections(video_id: str, payload: SaveSelectionRequest):
    """Persists user's edited timestamps, titles, and selected clips."""
    filepath = ANALYSES_DIR / f"{video_id}.json"
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Analysis not found")

    with open(filepath, "r", encoding="utf-8") as f:
        existing_data = json.load(f)

    # Update clips with the user's modifications
    existing_data["clips"] = [c.model_dump() for c in payload.clips]
    existing_data["total_clips"] = len(payload.clips)

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(existing_data, f, indent=2, ensure_ascii=False)

    logger.info(f"Saved updated selections for {video_id} ({len(payload.clips)} clips)")
    return {"status": "saved", "video_id": video_id, "clips_count": len(payload.clips)}


@app.get("/api/transcript/{video_id}")
async def get_transcript(video_id: str):
    """Returns the raw timestamped transcript."""
    filepath = TRANSCRIPTS_DIR / f"{video_id}.json"
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Transcript not found")
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


@app.post("/api/clips/export")
async def export_single_clip(req: ExportClipRequest):
    """Exports a single clip segment as an MP4 video with optional facecam split, logo, visual hook, and captions."""
    try:
        res = export_clip(
            video_id=req.video_id,
            clip_id=req.clip_id,
            start_time=req.start_time,
            end_time=req.end_time,
            title=req.title,
            format_type=req.format_type,
            use_logo=req.use_logo,
            logo_position=req.logo_position,
            logo_opacity=req.logo_opacity,
            use_visual_hook=req.use_visual_hook,
            hook_text=req.hook_text,
            hook_accent_color=req.hook_accent_color,
            hook_duration=req.hook_duration,
            use_captions=req.use_captions,
            facecam_placement=req.facecam_placement,
            facecam_corner=req.facecam_corner,
        )
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error exporting clip {req.clip_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@app.post("/api/clips/export-batch")
async def export_clips_batch(req: ExportBatchRequest):
    """Exports multiple clips and bundles them into a zip archive with optional facecam split, logo, visual hook, and captions."""
    try:
        res = export_batch_clips(
            video_id=req.video_id,
            format_type=req.format_type,
            clip_ids=req.clip_ids,
            use_logo=req.use_logo,
            logo_position=req.logo_position,
            logo_opacity=req.logo_opacity,
            use_visual_hook=req.use_visual_hook,
            hook_accent_color=req.hook_accent_color,
            hook_duration=req.hook_duration,
            use_captions=req.use_captions,
            facecam_placement=req.facecam_placement,
            facecam_corner=req.facecam_corner,
        )
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error in batch export: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Batch export failed: {str(e)}")


@app.get("/api/video/{video_id}/stream")
async def stream_local_video(video_id: str):
    """
    Streams the locally downloaded video file (MP4/WebM) for in-browser HTML5 preview
    of non-YouTube sources like Facebook videos.
    """
    safe_id = Path(video_id).name
    try:
        video_path = ensure_video_source(safe_id)
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Video source unavailable: {e}")

    ext = video_path.suffix.lower()
    media_type = "video/webm" if ext == ".webm" else "video/mp4"
    return FileResponse(str(video_path), media_type=media_type)


@app.get("/api/video/{video_id}/detect-facecam")
async def check_video_facecam(video_id: str, corner: str = "auto"):
    """Checks whether a locally downloaded video contains a streamer facecam PiP overlay."""
    from services.facecam_detector import detect_facecam_cached
    from utils.ffmpeg_utils import has_video_stream

    candidates = [
        DOWNLOADS_DIR / f"{video_id}_video.mp4",
        DOWNLOADS_DIR / f"{video_id}.mp4",
        DOWNLOADS_DIR / f"{video_id}_video.webm",
        DOWNLOADS_DIR / f"{video_id}.mkv",
        DOWNLOADS_DIR / f"{video_id}.webm",
    ]
    video_file = None
    for cand in candidates:
        if cand.exists() and cand.stat().st_size > 1024 * 50 and has_video_stream(str(cand)):
            video_file = cand
            break

    if not video_file:
        return {
            "video_id": video_id,
            "video_available": False,
            "detected": None,
            "message": "Video will be auto-checked for streamer facecam during export.",
        }

    info = detect_facecam_cached(str(video_file), corner_override=corner or "auto")
    return {
        "video_id": video_id,
        "video_available": True,
        **info,
    }


@app.get("/api/clips/download/{filename}")
async def download_clip_file(filename: str):
    """Serves the rendered MP4 video or zip archive for download."""
    # Sanitize filename to prevent directory traversal
    safe_filename = Path(filename).name
    filepath = EXPORTS_DIR / safe_filename
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="Requested file not found")

    media_type = "application/zip" if safe_filename.endswith(".zip") else "video/mp4"
    return FileResponse(
        str(filepath),
        media_type=media_type,
        filename=safe_filename,
    )


# --- Logo Management Endpoints ---

@app.post("/api/logo/upload")
async def upload_logo(file: UploadFile = File(...)):
    """Uploads a watermark logo image (PNG, JPG, WebP) for video overlays."""
    allowed_types = ["image/png", "image/jpeg", "image/jpg", "image/webp", "image/svg+xml"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Invalid image type. Please upload a PNG, JPG, or WebP.")

    try:
        with open(ACTIVE_LOGO_PATH, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        logger.info(f"Saved active watermark logo to {ACTIVE_LOGO_PATH}")
        return {
            "status": "success",
            "message": "Logo uploaded successfully",
            "has_logo": True,
            "logo_url": "/api/logo/current",
        }
    except Exception as e:
        logger.error(f"Logo upload error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to upload logo: {str(e)}")


@app.get("/api/logo/status")
async def get_logo_status():
    """Checks if a watermark logo is configured."""
    has_logo = ACTIVE_LOGO_PATH.exists() and ACTIVE_LOGO_PATH.stat().st_size > 0
    return {
        "has_logo": has_logo,
        "logo_url": "/api/logo/current" if has_logo else None,
    }


@app.get("/api/logo/current")
async def get_current_logo():
    """Returns the current watermark logo image."""
    if not ACTIVE_LOGO_PATH.exists():
        raise HTTPException(status_code=404, detail="No watermark logo uploaded")
    return FileResponse(str(ACTIVE_LOGO_PATH), media_type="image/png")


@app.delete("/api/logo/current")
async def delete_current_logo():
    """Removes the current watermark logo."""
    if ACTIVE_LOGO_PATH.exists():
        ACTIVE_LOGO_PATH.unlink()
    return {"status": "success", "has_logo": False}


if __name__ == "__main__":
    import uvicorn
    print(f"Starting Personal AI YouTube Clip Selection Engine on http://{HOST}:{PORT}")
    uvicorn.run("app:app", host=HOST, port=PORT, reload=False)
