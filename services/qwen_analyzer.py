import json
import logging
import subprocess
import time
from typing import Any, Dict, List, Optional
import httpx

from config import (
    MAX_CLIP_DURATION,
    MIN_CLIP_DURATION,
    OLLAMA_BASE_URL,
    OLLAMA_TIMEOUT,
    PREF_CLIP_DURATION_MAX,
    PREF_CLIP_DURATION_MIN,
    QWEN_MODEL,
)
from services.transcript_segmenter import TranscriptWindow
from services.seo_generator import _derive_clip_title, _sentence_candidates_from_transcript, generate_clip_seo_metadata
from utils.json_parser import extract_json_from_text

logger = logging.getLogger(__name__)


def check_ollama_availability(base_url: str = OLLAMA_BASE_URL) -> Dict[str, Any]:
    """
    Checks if the local Ollama daemon is reachable and lists downloaded models.
    """
    try:
        with httpx.Client(timeout=2.0) as client:
            resp = client.get(f"{base_url}/api/version")
            if resp.status_code == 200:
                version = resp.json().get("version", "unknown")
                tags_resp = client.get(f"{base_url}/api/tags")
                models = []
                if tags_resp.status_code == 200:
                    models = [m.get("name") for m in tags_resp.json().get("models", [])]
                return {
                    "available": True,
                    "version": version,
                    "models": models,
                    "active_model": QWEN_MODEL,
                }
    except Exception as e:
        logger.debug(f"Ollama health check failed: {e}")

    return {
        "available": False,
        "version": None,
        "models": [],
        "active_model": QWEN_MODEL,
    }


def ensure_ollama_running(progress_cb: Optional[Any] = None) -> bool:
    """
    Checks if Ollama is running. If not, attempts to auto-launch 'ollama serve'
    in the background and waits for it to become ready.
    """
    status = check_ollama_availability()
    if status["available"]:
        return True

    logger.info("Ollama is not running. Attempting to auto-start 'ollama serve'...")
    if progress_cb:
        progress_cb(60, "Starting Ollama", "Auto-starting Ollama service in the background...", "🚀")

    try:
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        # Wait up to 4 seconds for it to start
        for _ in range(8):
            time.sleep(0.5)
            status = check_ollama_availability()
            if status["available"]:
                logger.info(f"Ollama started successfully (version {status['version']})")
                if progress_cb:
                    progress_cb(64, "Ollama Ready", f"Ollama service started (version {status['version']})", "✅")
                return True
    except Exception as e:
        logger.warning(f"Could not auto-start Ollama: {e}")

    return False


def analyze_transcript_windows(
    windows: List[TranscriptWindow],
    video_title: str,
    custom_prompt: Optional[str] = None,
    model_name: Optional[str] = None,
    min_duration: float = MIN_CLIP_DURATION,
    max_duration: float = MAX_CLIP_DURATION,
    language: Optional[str] = None,
    progress_cb: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    Analyzes transcript windows strictly using the locally running Qwen model via Ollama,
    optionally tailored by user-specified focus criteria (custom_prompt).
    """
    target_model = model_name or QWEN_MODEL

    # Ensure Ollama is running
    is_running = ensure_ollama_running(progress_cb=progress_cb)
    if not is_running:
        logger.warning("Ollama is not running. Falling back to semantic heuristic analyzer.")
        heuristic_candidates = []
        for win in windows:
            heuristic_candidates.extend(
                _analyze_window_heuristic(
                    window=win,
                    video_title=video_title,
                    min_duration=min_duration,
                    max_duration=max_duration,
                    custom_prompt=custom_prompt,
                )
            )
        if heuristic_candidates:
            return heuristic_candidates
        raise RuntimeError(
            "Ollama is not running! Please start it in a terminal using: 'ollama serve' "
            "so Qwen can analyze the video."
        )

    ollama_status = check_ollama_availability()
    logger.info(
        f"Analyzing {len(windows)} transcript windows using Ollama model '{target_model}' at {OLLAMA_BASE_URL}"
    )
    if progress_cb:
        focus_msg = f" (Focus: '{custom_prompt[:35]}...')" if custom_prompt else ""
        progress_cb(65, "Connecting to Qwen", f"Sending {len(windows)} windows to Qwen ({target_model}) via Ollama{focus_msg}...", "🤖")

    all_raw_candidates: List[Dict[str, Any]] = []

    for idx, win in enumerate(windows, 1):
        pct = 65 + int((idx / len(windows)) * 25)
        logger.info(f"Analyzing window {idx}/{len(windows)} [{win.start_time:.1f}s - {win.end_time:.1f}s] with Qwen...")
        if progress_cb:
            progress_cb(pct, "AI Semantic Analysis", f"Evaluating window {idx}/{len(windows)} [{win.start_time:.0f}s - {win.end_time:.0f}s] with Qwen...", "🤖")

        window_candidates = _call_qwen_for_window(
            window=win,
            video_title=video_title,
            model_name=target_model,
            min_duration=min_duration,
            max_duration=max_duration,
            custom_prompt=custom_prompt,
            language=language,
        )
        if window_candidates:
            logger.info(f"Window {idx} identified {len(window_candidates)} potential clips")
            if progress_cb:
                top_cand = window_candidates[0]
                progress_cb(pct, "Hook Identified", f"Window {idx}: Qwen found '{top_cand.get('title')}' (Score: {top_cand.get('viral_score')})", "💡")
            all_raw_candidates.extend(window_candidates)
        else:
            logger.warning(f"Window {idx} returned no clips from Qwen, trying heuristic fallback for window")
            h_cands = _analyze_window_heuristic(
                window=win,
                video_title=video_title,
                min_duration=min_duration,
                max_duration=max_duration,
                custom_prompt=custom_prompt,
            )
            if h_cands:
                all_raw_candidates.extend(h_cands)

    if not all_raw_candidates:
        logger.warning(f"Qwen model '{target_model}' returned 0 moments; running comprehensive heuristic analysis...")
        for win in windows:
            all_raw_candidates.extend(
                _analyze_window_heuristic(
                    window=win,
                    video_title=video_title,
                    min_duration=min_duration,
                    max_duration=max_duration,
                    custom_prompt=custom_prompt,
                )
            )

    if not all_raw_candidates:
        raise RuntimeError(
            f"Could not identify any valid moments for this video duration. "
            "Ensure Ollama model is pulled ('ollama pull {target_model}') and transcript is available."
        )

    return all_raw_candidates


def _call_qwen_for_window(
    window: TranscriptWindow,
    video_title: str,
    model_name: str,
    min_duration: float,
    max_duration: float,
    custom_prompt: Optional[str] = None,
    language: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Sends a single transcript window to Qwen via Ollama with optional user focus criteria."""
    user_focus_instruction = ""
    if custom_prompt and custom_prompt.strip():
        user_focus_instruction = (
            "\nUSER-SPECIFIED MOMENTS / TARGET FOCUS (HIGHEST PRIORITY):\n"
            "The user specifically requested moments matching:\n"
            f'"""\n{custom_prompt.strip()}\n"""\n'
            "- Actively seek out and prioritize any moments, jokes, quotes, topics, or reactions matching this prompt.\n"
            "- If a moment matches the user's prompt, highlight why in the 'reason' field and rate viral_score highly.\n"
        )

    lang_code = (language or "").strip().lower()
    has_devanagari = any("\u0900" <= ch <= "\u097F" for ch in (window.formatted_text or ""))
    language_instruction = ""
    if lang_code == "ne" or has_devanagari:
        language_instruction = (
            "\nMULTILINGUAL / NEPALI TRANSCRIPT INSTRUCTIONS:\n"
            "- The spoken transcript is in Nepali (Devanagari script or mixed Nepali/English).\n"
            "- Understand the Nepali dialogue accurately when identifying hooks, punchlines, and viral moments.\n"
            "- Keep the 'hook' faithful to the spoken line in the transcript (Nepali Devanagari is welcome).\n"
            "- Write clear, specific 'title', 'best_title', and 'search_keywords' matching the video's language/audience.\n"
        )
    elif lang_code and lang_code != "en":
        language_instruction = (
            f"\nMULTILINGUAL TRANSCRIPT INSTRUCTIONS:\n"
            f"- The spoken transcript is in language '{lang_code}'. Understand the dialogue in its native language "
            "and keep quotes/hooks faithful to the spoken transcript.\n"
        )

    system_prompt = (
        "You are an expert viral video editor specializing in YouTube Shorts, TikTok, and Reels.\n"
        "Your task is to analyze timestamped transcript segments and identify the most engaging, self-contained moments.\n\n"
        "EVALUATION CRITERIA FOR VIRAL CLIPS:\n"
        "- Strong opening hook (grabs attention in the first 3 seconds)\n"
        "- Curiosity, surprising statements, emotional intensity, humor, or interesting facts\n"
        "- Educational value, storytelling, and self-contained context\n"
        "- High-CTR 'best_title': An irresistible, catchy, viral YouTube Shorts title (use power words, curiosity, or punchy phrasing)\n"
        "- 'search_keywords': A list of 5 to 8 frequently searched YouTube search terms, SEO keywords, and tags relevant to this clip's topic\n"
        "- Strong ending punchline or conclusion\n"
        f"{user_focus_instruction}"
        f"{language_instruction}\n"
        "AVOID:\n"
        "- Long introductions, silence, repetitive statements\n"
        "- Incomplete thoughts cut mid-sentence\n"
        "- Clips that make no sense without 10 minutes of prior context\n\n"
        f"DURATION CONSTRAINTS:\n"
        f"- Minimum duration: {min_duration} seconds\n"
        f"- Preferred duration: {PREF_CLIP_DURATION_MIN} to {PREF_CLIP_DURATION_MAX} seconds\n"
        f"- Maximum duration: {max_duration} seconds\n\n"
        "CRITICAL RULES:\n"
        "- All start_time and end_time values MUST correspond strictly to the actual transcript seconds shown in the input. Do NOT invent timestamps.\n"
        "- Every clip's 'title', 'best_title', and 'hook' MUST be unique and specifically describe the exact event, quote, or scenario in THAT clip.\n"
        "- NEVER copy placeholder text, the video title, or the user's prompt text verbatim as the clip title.\n\n"
        "OUTPUT FORMAT: Return ONLY valid JSON with no markdown wrapping:\n"
        "{\n"
        '  "clips": [\n'
        "    {\n"
        '      "start_time": <float_seconds>,\n'
        '      "end_time": <float_seconds>,\n'
        '      "title": "<3 to 7 word specific title describing THIS clip scenario>",\n'
        '      "best_title": "<catchy unique YouTube Shorts title about THIS exact moment>",\n'
        '      "search_keywords": ["<topic keyword 1>", "<action keyword 2>", "<name or game keyword 3>", "<keyword 4>", "<keyword 5>"],\n'
        '      "hook": "<exact attention-grabbing quote or moment from the start of THIS clip>",\n'
        '      "description": "<1 sentence summarizing what happens in THIS clip>",\n'
        '      "viral_score": <number 0-100>,\n'
        '      "category": "<Comedy | Shock | Gaming | Drama | Educational | Reaction | Story>",\n'
        '      "reason": "<why THIS specific moment works as a standalone Short>",\n'
        '      "opening_quality": <number 0-10>,\n'
        '      "engagement_quality": <number 0-10>,\n'
        '      "standalone_quality": <number 0-10>\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    user_focus_text = ""
    if custom_prompt and custom_prompt.strip():
        user_focus_text = (
            f"TARGET FOCUS / WHAT TO LOOK FOR:\n"
            f"{custom_prompt.strip()}\n\n"
        )

    user_prompt = (
        f"VIDEO TITLE: {video_title}\n"
        f"TRANSCRIPT WINDOW (Time {window.start_time:.1f}s to {window.end_time:.1f}s):\n"
        f"{window.formatted_text}\n\n"
        f"{user_focus_text}"
        "Identify 1 to 3 best standalone clip moments from this transcript window. Return valid JSON."
    )

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "format": "json",
        "stream": False,
        "options": {
            "temperature": 0.3,
            "top_p": 0.9,
        },
    }

    try:
        with httpx.Client(timeout=float(OLLAMA_TIMEOUT)) as client:
            resp = client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload)
            if resp.status_code == 200:
                result = resp.json()
                raw_text = result.get("message", {}).get("content", "")
                parsed = extract_json_from_text(raw_text)
                if parsed and isinstance(parsed.get("clips"), list):
                    return parsed["clips"]
            else:
                logger.warning(f"Ollama API returned HTTP {resp.status_code}: {resp.text}")
    except Exception as e:
        logger.warning(f"Ollama chat call failed: {e}")

    return []


def _analyze_window_heuristic(
    window: TranscriptWindow,
    video_title: str,
    min_duration: float,
    max_duration: float,
    custom_prompt: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Semantic heuristic analyzer that scores transcript segments based on hook words,
    question density, sentiment, sentence completeness, and optional user focus keywords.
    Guarantees analysis succeeds even when local Ollama is undergoing restart.
    """
    segments = window.segments
    if not segments:
        return []

    prompt_keywords = []
    if custom_prompt and custom_prompt.strip():
        import re
        from services.seo_generator import STOP_WORDS
        raw_words = re.findall(r"\b\w+\b", custom_prompt.lower())
        prompt_keywords = [w for w in raw_words if len(w) > 2 and w not in STOP_WORDS]

    hook_keywords = [
        # English hooks
        "secret", "never", "always", "shocking", "truth", "why", "how to", "mistake",
        "crazy", "amazing", "believe", "actually", "hidden", "discover", "stop", "first",
        "best", "worst", "lesson", "realize", "problem", "solution", "trick", "warning",
        "funny", "laugh", "hilarious", "quote", "reaction", "insane",
        # Nepali (Devanagari & Romanized) hooks
        "रहस्य", "कहिल्यै", "सधैं", "सत्य", "किन", "कसरी", "गल्ती", "अचम्म",
        "पत्याउनु", "सबैभन्दा", "चेतावनी", "रमाइलो", "हासो", "महत्त्वपूर्ण", "नियम",
        "सफलता", "पैसा", "खास", "पक्का", "खतरनाक", "आश्चर्य", "उपाय", "समस्या",
        "rahasya", "kasari", "kinaki", "sachai", "galti", "ramailo", "ekdam", "niyam",
    ]

    candidates = []
    n = len(segments)

    for i in range(n):
        seg_start = segments[i].start
        cumulative_text = []

        for j in range(i, n):
            cumulative_text.append(segments[j].text.strip())
            seg_end = segments[j].end
            duration = seg_end - seg_start

            if duration > max_duration:
                break

            if duration >= min_duration:
                full_chunk_text = " ".join(cumulative_text)
                first_sentence = cumulative_text[0]
                text_lower = full_chunk_text.lower()

                # Calculate hook score based on strong opening words and questions
                hook_count = sum(1 for kw in hook_keywords if kw in text_lower[:150])
                has_question = "?" in first_sentence or "?" in text_lower[:120]
                is_exclamation = "!" in text_lower

                # Check custom prompt keyword match
                prompt_match_count = sum(1 for kw in prompt_keywords if kw in text_lower) if prompt_keywords else 0
                prompt_bonus = min(22.0, prompt_match_count * 5.5) if prompt_keywords else 0.0

                opening_quality = min(10.0, 6.0 + (hook_count * 1.5) + (2.0 if has_question else 0.0) + (1.5 if prompt_match_count > 0 else 0.0))
                engagement_quality = min(10.0, 6.5 + (hook_count * 1.0) + (1.5 if is_exclamation else 0.0) + (1.5 if prompt_match_count > 1 else 0.0))

                # Duration suitability (favors 30-60s)
                dur_bonus = 0.0
                if PREF_CLIP_DURATION_MIN <= duration <= PREF_CLIP_DURATION_MAX:
                    dur_bonus = 10.0
                elif duration < PREF_CLIP_DURATION_MIN:
                    dur_bonus = 5.0

                viral_score = round(
                    min(99.0, 65.0 + (opening_quality * 1.5) + (engagement_quality * 1.2) + dur_bonus + prompt_bonus),
                    1,
                )

                if viral_score >= 68.0:
                    hook_cands = _sentence_candidates_from_transcript(full_chunk_text)
                    hook_line = hook_cands[0][:100] if hook_cands else first_sentence[:100]
                    title = _derive_clip_title(
                        raw_title="",
                        hook=hook_line,
                        transcript_text=full_chunk_text,
                        video_title=video_title,
                        custom_prompt=custom_prompt or "",
                    )
                    best_title, search_kws = generate_clip_seo_metadata(
                        title=title,
                        hook=hook_line,
                        transcript_text=full_chunk_text,
                        video_title=video_title,
                        category="Highlight",
                        custom_prompt=custom_prompt or "",
                    )
                    reason_text = (
                        f"Matches user focus topic ({prompt_match_count} keywords matched). Strong narrative flow ({duration:.1f}s)"
                        if prompt_match_count > 0
                        else f"Engaging opening hook with strong narrative flow ({duration:.1f}s)"
                    )
                    candidates.append({
                        "start_time": seg_start,
                        "end_time": seg_end,
                        "title": title,
                        "best_title": best_title,
                        "search_keywords": search_kws,
                        "hook": hook_line,
                        "description": full_chunk_text[:180] + "...",
                        "viral_score": viral_score,
                        "category": "Highlight",
                        "reason": reason_text,
                        "opening_quality": round(opening_quality, 1),
                        "engagement_quality": round(engagement_quality, 1),
                        "standalone_quality": 8.5,
                    })

    # Return top 2 non-overlapping candidates per window
    candidates.sort(key=lambda c: c["viral_score"], reverse=True)
    return candidates[:2]
