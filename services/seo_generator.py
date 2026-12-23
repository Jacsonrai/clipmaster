import hashlib
import re
from typing import Any, Dict, List, Optional, Set, Tuple


STOP_WORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are",
    "aren't", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both",
    "but", "by", "can", "can't", "cannot", "could", "couldn't", "did", "didn't", "do", "does",
    "doesn't", "doing", "don't", "down", "during", "each", "few", "for", "from", "further", "had",
    "hadn't", "has", "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her",
    "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i", "i'd",
    "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself", "let's",
    "me", "more", "most", "mustn't", "my", "myself", "no", "nor", "not", "of", "off", "on", "once",
    "only", "or", "other", "ought", "our", "ours", "ourselves", "out", "over", "own", "same", "shan't",
    "she", "she'd", "she'll", "she's", "should", "shouldn't", "so", "some", "such", "than", "that",
    "that's", "the", "their", "theirs", "them", "themselves", "then", "there", "there's", "these",
    "they", "they'd", "they'll", "they're", "they've", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which", "while", "who",
    "who's", "whom", "why", "why's", "with", "won't", "would", "wouldn't", "you", "you'd", "you'll",
    "you're", "you've", "your", "yours", "yourself", "yourselves",
    "yeah", "yes", "okay", "ok", "oh", "um", "uh", "like", "just", "really", "actually", "literally",
    "bro", "man", "guys", "hey", "well", "right", "know", "got", "get", "going", "gonna", "wanna",
    # Nepali stopwords (Devanagari & common Romanized fillers)
    "र", "छ", "छन्", "छु", "छौ", "छैन", "हो", "हुन्", "पनि", "त", "को", "मा", "ले", "का", "की",
    "के", "यो", "त्यो", "यी", "ती", "म", "तिमी", "तपाईं", "हामी", "उनी", "उनीहरू", "भने", "भन्ने",
    "गर्न", "गरेको", "गर्छ", "हुन्छ", "थियो", "थिए", "भएर", "लागि", "बाट", "अनि", "तर", "वा", "नै",
    "जसले", "जुन", "जब", "तब", "अहिले", "यहाँ", "त्यहाँ", "सबै", "केही", "धेरै", "भनेर", "गर्दा",
    "pani", "chha", "cha", "hunxa", "huncha", "ani", "tara", "bhane", "garna", "mero", "timro",
}

# Phrases that small LLMs copy verbatim from prompt templates or generic defaults
GENERIC_COPIED_PHRASES = {
    "a surprising discovery",
    "the secret hack that changes everything",
    "you won t believe what happened next",
    "you wont believe what happened next",
    "a short explanation of this moment",
    "strong curiosity and self contained explanation",
    "engaging moment",
    "watch this interesting moment",
    "the first game a thrilling challenge",
    "the second game a thrilling challenge",
    "highlight",
    "clip",
    "moment",
    "secret",
    "untitled",
    "the secret nobody told you about this",
    "other reactions or memorable moments",
    "memorable quotes from",
    "funny moments from",
    "a funny moment from",
    "must watch shorts",
    "the truth about",
}

GENERIC_PROMPT_KEYWORDS = {
    "viral tips",
    "how to grow fast",
    "content creation secrets",
    "youtube shorts strategy",
    "shorts algorithm",
}

SCENARIO_KEYWORDS: Dict[str, Set[str]] = {
    "conflict": {
        "fight", "attack", "kill", "killed", "shoot", "gun", "weapon", "cops", "police",
        "arrest", "chase", "run", "running", "sue", "suing", "betray", "alliance", "hunt",
        "threat", "threaten", "eliminated", "eliminate", "steal", "grab", "grabbed", "mad",
        "angry", "pissed", "savages", "savage", "sword", "swords", "trap",
        "झगडा", "लडाइँ", "प्रहरी", "रिस", "आक्रमण", "धोका", "खतरा",
    },
    "shock": {
        "wait", "what", "whoa", "omg", "insane", "crazy", "unbelievable", "shocking",
        "watch out", "no way", "hell", "wtf", "exploded", "explode", "broken", "disaster",
        "suddenly", "surprise", "surprising", "secret", "revealed",
        "अचम्म", "आश्चर्य", "रहस्य", "अविश्वसनीय", "अचानक", "पत्याउनै",
    },
    "comedy": {
        "funny", "laugh", "laughing", "hilarious", "joke", "prank", "meme", "clown",
        "troll", "dumb", "stupid", "silly", "brat", "fat", "anime", "haha", "lol",
        "रमाइलो", "हासो", "हाँसो", "मजाक", "कमेडी", "ठट्टा", "हँसाउने",
    },
    "victory": {
        "win", "won", "winner", "winning", "clutch", "champion", "beat", "survived",
        "survive", "million", "prize", "reward", "first", "record", "king", "goat",
        "जित", "जित्यो", "विजेता", "पुरस्कार", "सफल", "सफलता", "कीर्तिमान",
    },
    "tutorial": {
        "rule", "rules", "step", "steps", "tip", "tips", "trick", "method", "how",
        "mistake", "mistakes", "pay", "paid", "payment", "setup", "account", "strategy",
        "learn", "guide", "tutorial", "explain", "reason", "important",
        "नियम", "तरिका", "कसरी", "गल्ती", "टिप्स", "सिक्नुहोस्", "उपाय", "महत्त्वपूर्ण", "पैसा",
    },
}

SCENARIO_TEMPLATES: Dict[str, List[str]] = {
    "conflict": [
        "{base} — Things Got Intense 🔥",
        "Chaos Erupts: {base} 🚨",
        "{base} (No Holding Back!) ⚡",
        "Caught On Camera: {base} 😱",
    ],
    "shock": [
        "{base}?! Wait For It 🤯",
        "Nobody Expected: {base} 😱",
        "{base} — Unreal Moment 🚨",
        "Wait… {base}?! 👀",
    ],
    "comedy": [
        "{base} 😂",
        "Instant Classic: {base} 💀",
        "{base} (Too Funny) 🤣",
        "He Really Said: {base} 😭",
    ],
    "victory": [
        "{base} — Clutch Moment 🏆",
        "{base}! Unbelievable Finish 🔥",
        "How It Ended: {base} 👑",
        "{base} — Pure Gold ⚡",
    ],
    "tutorial": [
        "{base} (Key Rule!) 💡",
        "Don't Miss This: {base} 🎯",
        "{base} — Must Know Rule 🚨",
        "Crucial Tip: {base} ✅",
    ],
    "story": [
        "{base} — Must-See Moment 🎬",
        "The Moment: {base} ⚡",
        "{base} (Full Story) 🔥",
        "Watch What Happens: {base} 👀",
    ],
}


# Regex that matches everything EXCEPT Unicode word chars, whitespace, and Devanagari block (including matras/virama)
_NON_WORD_RE = re.compile(r"[^\w\s\u0900-\u097F]")
_DEVANAGARI_PUNCT_RE = re.compile(r"[।॥]+")


def _normalize_for_match(text: str) -> str:
    """Normalizes text for comparison (strips emojis/punctuation while preserving Devanagari marks)."""
    cleaned = _DEVANAGARI_PUNCT_RE.sub(" ", text or "")
    cleaned = _NON_WORD_RE.sub(" ", cleaned.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _clean_words(text: str) -> List[str]:
    """Cleans punctuation and returns meaningful non-stop words (English & Nepali/Devanagari safe)."""
    cleaned = _DEVANAGARI_PUNCT_RE.sub(" ", text or "")
    cleaned = _NON_WORD_RE.sub(" ", cleaned)
    words = [w.strip() for w in cleaned.split() if len(w.strip()) >= 2]
    return [w for w in words if w.lower() not in STOP_WORDS and (len(w) > 2 or any("\u0900" <= ch <= "\u097F" for ch in w))]


def _extract_main_topic(video_title: str) -> str:
    """Extracts the primary core topic phrase from the video title."""
    parts = re.split(r"[\-|–—:|•\(\)\[\]]", video_title or "")
    main_part = parts[0].strip() if parts else (video_title or "").strip()
    main_part = re.sub(r"^[^\w\u0900-\u097F]+|[^\w\u0900-\u097F]+$", "", main_part).strip()
    return main_part or (video_title or "").strip()


def is_generic_or_copied_title(
    text: str,
    video_title: str = "",
    custom_prompt: str = "",
) -> bool:
    """
    Detects placeholder, LLM-example-copied, prompt-echoed, or degenerate clip titles.
    """
    raw = (text or "").strip()
    norm = _normalize_for_match(raw)
    if not norm or len(norm) < 5 or norm.isdigit():
        return True

    words = norm.split()
    if len(words) < 2:
        return True

    # Check known copied example phrases
    for phrase in GENERIC_COPIED_PHRASES:
        if norm == phrase or norm.startswith(phrase) or phrase in norm:
            return True

    # Check if title is just echoing the full video title
    norm_vid = _normalize_for_match(video_title)
    if norm_vid and (norm == norm_vid or (len(norm) > 12 and norm in norm_vid and len(words) >= 4)):
        return True

    # Check if title echoes the user's custom_prompt (e.g. "Memorable quotes from Kai Cenat's GTA 6 marathon")
    if custom_prompt and custom_prompt.strip():
        norm_prompt = _normalize_for_match(custom_prompt)
        if norm in norm_prompt:
            return True
        prompt_words = set(_clean_words(custom_prompt))
        title_words = set(_clean_words(raw))
        if title_words and prompt_words:
            overlap = len(title_words & prompt_words) / max(1, len(title_words))
            if overlap >= 0.75:
                return True

    # Check broken sentence fragments (e.g., "as your intended resident.")
    first_word = raw.split()[0].lower().strip(",.!?\"'")
    if first_word in {"and", "but", "or", "as", "because", "so", "than"} and len(words) <= 6:
        return True

    return False


def _detect_clip_scenario(
    transcript_text: str,
    category: str = "General",
    hook: str = "",
) -> str:
    """Classifies the clip scenario from its spoken transcript and category."""
    combined = f"{transcript_text} {hook} {category}".lower()
    words = set(_normalize_for_match(combined).split())

    scores: Dict[str, int] = {}
    for scen, kws in SCENARIO_KEYWORDS.items():
        scores[scen] = sum(1 for kw in kws if kw in words or (" " in kw and kw in combined))

    cat_low = (category or "").lower()
    if any(w in cat_low for w in ("tutorial", "tip", "advice", "guide")):
        scores["tutorial"] = scores.get("tutorial", 0) + 2
    elif any(w in cat_low for w in ("funny", "comedy", "humor")):
        scores["comedy"] = scores.get("comedy", 0) + 2
    elif any(w in cat_low for w in ("shock", "react", "wild")):
        scores["shock"] = scores.get("shock", 0) + 1
    elif any(w in cat_low for w in ("conflict", "drama", "action", "gaming")):
        scores["conflict"] = scores.get("conflict", 0) + 1

    best_scen = max(scores, key=lambda k: scores[k])
    if scores[best_scen] > 0:
        return best_scen
    return "story"


def _sentence_candidates_from_transcript(transcript_text: str) -> List[str]:
    """Extracts ranked, clean, punchy headline candidates from spoken transcript text."""
    if not transcript_text or not transcript_text.strip():
        return []

    raw_sentences = re.split(r"(?<=[.!?।॥])\s+|\n+", transcript_text.strip())
    scored: List[Tuple[float, str]] = []

    leading_fillers = re.compile(
        r"^(?:and|but|so|or|well|okay|ok|yeah|yes|uh|um|hey|yo|look|listen|wait|actually|basically|i mean)\b[,.\s]*",
        re.IGNORECASE,
    )

    for idx, sent in enumerate(raw_sentences):
        s = re.sub(r"\s+", " ", sent).strip()
        if not s:
            continue
        # Strip leading filler once or twice
        cleaned = leading_fillers.sub("", s).strip()
        cleaned = leading_fillers.sub("", cleaned).strip()
        cleaned = cleaned.strip(" ,;:-")
        if len(cleaned) < 10:
            cleaned = s.strip(" ,;:-")

        words = cleaned.split()
        if len(words) < 3:
            continue

        # Build concise 4-8 word phrase from this sentence without dangling prepositions
        dangling_end = {
            "for", "to", "with", "the", "a", "an", "of", "in", "on", "at",
            "all", "and", "or", "but", "my", "your", "our", "their", "this", "that", "from",
        }
        phrase_words = words[:8]
        if len(words) > 8 and phrase_words[-1].lower().strip(",;:.!?") in dangling_end:
            if len(words) >= 9 and words[8].lower().strip(",;:.!?") not in dangling_end:
                phrase_words = words[:9]
            else:
                while len(phrase_words) > 4 and phrase_words[-1].lower().strip(",;:.!?") in dangling_end:
                    phrase_words.pop()
        phrase = " ".join(phrase_words).rstrip(",;:")
        phrase = re.sub(r"\s+", " ", phrase).strip()
        # Capitalize first char nicely
        if phrase:
            phrase = phrase[0].upper() + phrase[1:]

        meaningful = _clean_words(phrase)
        if len(meaningful) < 2:
            continue

        score = float(len(meaningful) * 2.0)
        if "?" in sent or "!" in sent:
            score += 3.0
        # Proper nouns mid-sentence (names, places, brands)
        proper_nouns = sum(1 for w in words[1:] if len(w) > 2 and w[0].isupper())
        score += proper_nouns * 2.5
        # Numbers / money
        if re.search(r"[\$\d]+", phrase):
            score += 2.5
        # Slight preference for early/hook sentences, avoid trailing fragment
        if idx == 0:
            score += 1.5
        if phrase.split()[0].lower() in {"as", "and", "but", "or", "if", "because"}:
            score -= 4.0

        scored.append((score, phrase))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Deduplicate similar phrases
    results: List[str] = []
    seen_norms: Set[str] = set()
    for _, phrase in scored:
        norm = _normalize_for_match(phrase)
        if norm and norm not in seen_norms:
            seen_norms.add(norm)
            results.append(phrase)

    # If no >=3-word candidate matched, allow short punchy 2+ word lines from transcript
    if not results:
        for sent in raw_sentences:
            s = re.sub(r"\s+", " ", sent).strip(" ,;:-")
            words = s.split()
            if len(words) >= 2 and len(_normalize_for_match(s)) >= 5:
                phrase = " ".join(words[:6])
                phrase = phrase[0].upper() + phrase[1:]
                norm = _normalize_for_match(phrase)
                if norm not in seen_norms:
                    seen_norms.add(norm)
                    results.append(phrase)

    return results


def _derive_clip_title(
    raw_title: str,
    hook: str,
    transcript_text: str,
    video_title: str,
    custom_prompt: str,
    forbidden_norms: Optional[Set[str]] = None,
) -> str:
    """
    Returns a clean, scenario-accurate title for the clip.
    Preserves `raw_title` if it is genuinely descriptive & unique; otherwise
    synthesizes a distinct title directly from the clip's transcript scenario.
    """
    forbidden = forbidden_norms or set()
    clean_raw = (raw_title or "").strip()

    if clean_raw and not is_generic_or_copied_title(clean_raw, video_title, custom_prompt):
        if _normalize_for_match(clean_raw) not in forbidden:
            return clean_raw[:72]

    # Try candidates extracted from the clip's actual transcript
    candidates = _sentence_candidates_from_transcript(transcript_text)
    for cand in candidates:
        if _normalize_for_match(cand) not in forbidden and not is_generic_or_copied_title(cand, video_title, custom_prompt):
            return cand[:72]

    # Try hook if valid and non-colliding
    clean_hook = (hook or "").strip()
    if clean_hook and not is_generic_or_copied_title(clean_hook, video_title, custom_prompt):
        short_hook = " ".join(clean_hook.split()[:8])
        if _normalize_for_match(short_hook) not in forbidden:
            return short_hook[0].upper() + short_hook[1:]

    # Fallback: build from top distinctive keywords in transcript + main topic
    kw_words = _clean_words(transcript_text)
    distinct: List[str] = []
    for w in kw_words:
        if w.lower() not in {d.lower() for d in distinct}:
            distinct.append(w.capitalize())
        if len(distinct) >= 4:
            break

    if len(distinct) >= 2:
        fallback = " ".join(distinct[:4])
        if _normalize_for_match(fallback) not in forbidden:
            return fallback

    topic = _extract_main_topic(video_title) or "Clip"
    topic_words = topic.split()[:4]
    short_topic = " ".join(topic_words)[:32].rstrip(" .,:;-")
    idx = len(forbidden) + 1
    return f"{short_topic}: Highlight #{idx}"


def _extract_clip_keywords(
    title: str,
    hook: str,
    transcript_text: str,
    video_title: str,
    category: str,
) -> List[str]:
    """Generates 5-8 distinct, scenario-relevant YouTube search keywords."""
    main_topic = _extract_main_topic(video_title)
    keywords_list: List[str] = []
    seen: Set[str] = set()

    def add_kw(kw: str):
        k = re.sub(r"\s+", " ", (kw or "").strip().lower())
        if len(k) > 3 and k not in seen and k not in GENERIC_PROMPT_KEYWORDS:
            seen.add(k)
            keywords_list.append(k)

    # Video topic keywords
    if main_topic:
        topic_words = _clean_words(main_topic)
        topic_short = " ".join(topic_words[:4]).lower() if topic_words else main_topic.lower()[:32]
        add_kw(topic_short)
        add_kw(f"{topic_short} shorts")
        if any(w in (video_title or "").lower() for w in ("tutorial", "rule", "how to", "guide", "tips")):
            add_kw(f"{topic_short} tutorial")
            add_kw(f"how to {topic_short}")
        else:
            add_kw(f"{topic_short} highlights")
            add_kw(f"{topic_short} clips")

    # Clip-specific terms from title and transcript
    clip_words = _clean_words(title)
    if len(clip_words) >= 2:
        add_kw(" ".join(clip_words[:3]))

    trans_words = _clean_words(transcript_text)
    freq: Dict[str, int] = {}
    for w in trans_words:
        wl = w.lower()
        freq[wl] = freq.get(wl, 0) + 1
    top_trans = sorted(freq.keys(), key=lambda k: freq[k], reverse=True)

    if len(top_trans) >= 2:
        add_kw(f"{top_trans[0]} {top_trans[1]}")
    for w in top_trans[:4]:
        if main_topic:
            first_topic = (_clean_words(main_topic) or [main_topic])[0].lower()
            if w != first_topic:
                add_kw(f"{first_topic} {w}")

    if category and category.lower() not in {"general", "highlight"}:
        if main_topic:
            add_kw(f"{main_topic.lower()[:24]} {category.lower()}")

    add_kw("youtube shorts")
    add_kw("viral moments")

    return keywords_list[:8]


def generate_clip_seo_metadata(
    title: str,
    hook: str,
    transcript_text: str = "",
    video_title: str = "",
    category: str = "General",
    custom_prompt: str = "",
    forbidden_titles: Optional[Set[str]] = None,
    variant_index: Optional[int] = None,
) -> Tuple[str, List[str]]:
    """
    Generates scenario-accurate, unique Shorts/Reels titles and relevant SEO keywords.
    """
    scenario = _detect_clip_scenario(transcript_text, category, hook)
    base_title = _derive_clip_title(
        raw_title=title,
        hook=hook,
        transcript_text=transcript_text,
        video_title=video_title,
        custom_prompt=custom_prompt,
        forbidden_norms=forbidden_titles,
    )

    search_keywords = _extract_clip_keywords(
        title=base_title,
        hook=hook,
        transcript_text=transcript_text,
        video_title=video_title,
        category=category,
    )

    templates = SCENARIO_TEMPLATES.get(scenario, SCENARIO_TEMPLATES["story"])
    clean_base = base_title.rstrip(".!?")

    # Deterministic varied template choice so clips in the same video look distinct
    if variant_index is not None:
        tpl_idx = variant_index % len(templates)
    else:
        digest = hashlib.md5(f"{clean_base}|{transcript_text[:60]}".encode("utf-8")).hexdigest()
        tpl_idx = int(digest[:8], 16) % len(templates)

    best_title = templates[tpl_idx].format(base=clean_base)
    if forbidden_titles:
        # Cycle through templates if best_title collides with another clip
        for offset in range(len(templates)):
            cand = templates[(tpl_idx + offset) % len(templates)].format(base=clean_base)
            if _normalize_for_match(cand) not in forbidden_titles:
                best_title = cand
                break

    return best_title, search_keywords


def _keywords_need_repair(kws: Any) -> bool:
    if not kws or not isinstance(kws, list) or len(kws) < 3:
        return True
    cleaned = [_normalize_for_match(str(k)) for k in kws if str(k).strip()]
    if len(set(cleaned)) < 3:
        return True
    generic_hits = sum(1 for k in cleaned if k in GENERIC_PROMPT_KEYWORDS)
    if generic_hits >= 2:
        return True
    return False


def repair_clips_titles(
    clips: List[Dict[str, Any]],
    video_title: str,
    custom_prompt: str = "",
) -> bool:
    """
    Audits all clips in a video analysis and repairs any generic, prompt-copied,
    degenerate, or duplicate titles / best_titles / hooks / keywords so every
    clip has a distinct title tailored to its own spoken scenario.
    Returns True if any clip was modified.
    """
    modified = False
    seen_titles: Set[str] = set()
    seen_best_titles: Set[str] = set()

    for idx, clip in enumerate(clips):
        transcript_text = clip.get("transcript_text") or ""
        hook = clip.get("hook") or ""
        category = clip.get("category") or "General"
        cur_title = (clip.get("title") or "").strip()
        cur_best = (clip.get("best_title") or "").strip()

        # Repair hook if copied from LLM prompt example
        if not hook or is_generic_or_copied_title(hook, video_title, custom_prompt):
            cands = _sentence_candidates_from_transcript(transcript_text)
            if cands:
                clip["hook"] = cands[0][:100]
                hook = clip["hook"]
                modified = True

        # Check if title needs repair (bad, copied, or duplicate across clips)
        norm_title = _normalize_for_match(cur_title)
        title_bad = (
            is_generic_or_copied_title(cur_title, video_title, custom_prompt)
            or norm_title in seen_titles
        )

        if title_bad:
            new_title = _derive_clip_title(
                raw_title="" if is_generic_or_copied_title(cur_title, video_title, custom_prompt) else cur_title,
                hook=hook,
                transcript_text=transcript_text,
                video_title=video_title,
                custom_prompt=custom_prompt,
                forbidden_norms=seen_titles,
            )
            clip["title"] = new_title
            cur_title = new_title
            norm_title = _normalize_for_match(new_title)
            modified = True

        seen_titles.add(norm_title)

        # Check if best_title needs repair (also upgrade when title itself was repaired)
        norm_best = _normalize_for_match(cur_best)
        best_needs_upgrade = (
            title_bad
            or not cur_best
            or is_generic_or_copied_title(cur_best, video_title, custom_prompt)
            or norm_best in seen_best_titles
        )
        best_bad = best_needs_upgrade or _keywords_need_repair(clip.get("search_keywords"))

        if best_bad:
            gen_best, gen_kws = generate_clip_seo_metadata(
                title=cur_title,
                hook=hook,
                transcript_text=transcript_text,
                video_title=video_title,
                category=category,
                custom_prompt=custom_prompt,
                forbidden_titles=seen_best_titles,
                variant_index=idx,
            )
            if best_needs_upgrade:
                clip["best_title"] = gen_best
                norm_best = _normalize_for_match(gen_best)
                modified = True
            if _keywords_need_repair(clip.get("search_keywords")):
                clip["search_keywords"] = gen_kws
                modified = True

        seen_best_titles.add(norm_best)

    return modified


def enrich_clip_dict(clip_dict: Dict[str, Any], video_title: str, custom_prompt: str = "") -> Dict[str, Any]:
    """Ensures a clip dictionary has valid, non-generic title, best_title, and search_keywords."""
    repair_clips_titles([clip_dict], video_title=video_title, custom_prompt=custom_prompt)
    return clip_dict
