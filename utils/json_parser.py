import json
import logging
import re
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


def extract_json_from_text(raw_text: str) -> Optional[Dict[str, Any]]:
    """
    Robustly extracts and parses JSON from LLM generation text.
    Handles markdown code fences, embedded JSON blocks, trailing commas,
    and conversational wrappers.
    """
    if not raw_text or not isinstance(raw_text, str):
        return None

    cleaned = raw_text.strip()

    # Step 1: Strip markdown code blocks if present
    code_block_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
    if code_block_match:
        cleaned = code_block_match.group(1).strip()

    # Step 2: Try direct parse
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
        elif isinstance(data, list):
            return {"clips": data}
    except Exception:
        pass

    # Step 3: Find outermost { ... }
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        candidate = cleaned[first_brace : last_brace + 1]
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except Exception:
            # Step 4: Fix common LLM JSON syntax quirks (trailing commas, quotes)
            fixed = _sanitize_json_string(candidate)
            try:
                data = json.loads(fixed)
                if isinstance(data, dict):
                    return data
            except Exception as e:
                logger.debug(f"JSON sanitization failed on candidate: {e}")

    # Step 5: Check if the LLM outputted just the clips array: [ { ... }, { ... } ]
    first_bracket = cleaned.find("[")
    last_bracket = cleaned.rfind("]")
    if first_bracket != -1 and last_bracket != -1 and last_bracket > first_bracket:
        candidate_arr = cleaned[first_bracket : last_bracket + 1]
        try:
            arr_data = json.loads(candidate_arr)
            if isinstance(arr_data, list):
                return {"clips": arr_data}
        except Exception:
            fixed_arr = _sanitize_json_string(candidate_arr)
            try:
                arr_data = json.loads(fixed_arr)
                if isinstance(arr_data, list):
                    return {"clips": arr_data}
            except Exception as e:
                logger.debug(f"Array JSON sanitization failed: {e}")

    # Step 6: Regex extraction of individual clip objects as fallback
    clip_objs = []
    # Match objects containing start_time and end_time
    matches = re.finditer(r"\{[^{}]*?\"start_time\"\s*:\s*[\d.]+[^{}]*?\"end_time\"\s*:\s*[\d.]+[^{}]*?\}", cleaned)
    for m in matches:
        obj_str = m.group(0)
        try:
            obj = json.loads(_sanitize_json_string(obj_str))
            if isinstance(obj, dict) and "start_time" in obj and "end_time" in obj:
                clip_objs.append(obj)
        except Exception:
            continue

    if clip_objs:
        logger.info(f"Regex fallback extracted {len(clip_objs)} clip objects")
        return {"clips": clip_objs}

    logger.warning("Could not extract valid JSON from LLM text")
    return None


def _sanitize_json_string(s: str) -> str:
    """Removes trailing commas and normalizes quotation marks."""
    # Remove trailing commas before closing braces/brackets
    s = re.sub(r",\s*([\]}])", r"\1", s)
    # Replace smart quotes with standard ASCII quotes
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return s
