import re
from typing import List, Tuple, Dict, Any, Optional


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
    "you're", "you've", "your", "yours", "yourself", "yourselves"
}


def _clean_words(text: str) -> List[str]:
    """Cleans punctuation and returns non-stop words."""
    cleaned = re.sub(r"[^\w\s]", " ", text)
    words = [w.strip() for w in cleaned.split() if len(w.strip()) > 2]
    return [w for w in words if w.lower() not in STOP_WORDS]


def _extract_main_topic(video_title: str) -> str:
    """Extracts the primary core topic phrase from the video title."""
    # Split by common title separators
    parts = re.split(r"[\-|–—:|•\(\)\[\]]", video_title)
    main_part = parts[0].strip() if parts else video_title.strip()
    # Remove leading/trailing non-alphanumeric
    main_part = re.sub(r"^[^\w]+|[^\w]+$", "", main_part).strip()
    return main_part or video_title.strip()


def generate_clip_seo_metadata(
    title: str,
    hook: str,
    transcript_text: str = "",
    video_title: str = "",
    category: str = "General",
) -> Tuple[str, List[str]]:
    """
    Generates high-CTR Shorts/Reels titles and high-search-frequency SEO keywords.
    Guarantees every clip has professional, click-worthy metadata for YouTube Shorts discovery.
    """
    main_topic = _extract_main_topic(video_title)
    meaningful_words = _clean_words(f"{title} {hook} {video_title}")
    
    # 1. Generate Frequently Searched Keywords
    keywords_set = set()
    
    if main_topic:
        topic_lower = main_topic.lower()
        keywords_set.add(topic_lower)
        keywords_set.add(f"{topic_lower} tutorial")
        keywords_set.add(f"how to {topic_lower}")
        keywords_set.add(f"{topic_lower} shorts")
        keywords_set.add(f"{topic_lower} tips")

    # Clip-specific terms
    clip_words = _clean_words(title)
    if clip_words:
        specific_term = " ".join(clip_words[:3]).lower()
        if len(specific_term) > 3 and specific_term not in keywords_set:
            keywords_set.add(specific_term)
            keywords_set.add(f"{specific_term} explained")

    # Add general viral discovery tags
    if category and category.lower() not in ["general", "highlight"]:
        keywords_set.add(f"{main_topic.lower()} {category.lower()}")

    keywords_set.add(f"youtube shorts {main_topic.lower()[:20]}")
    keywords_set.add("viral shorts")

    # Order and clean keywords to 5-8 items
    search_keywords = list(dict.fromkeys(
        k.strip() for k in keywords_set if len(k.strip()) > 3
    ))[:8]

    # 2. Generate Best Viral Title
    clean_title = title.strip()
    
    # Detect if title is degenerate (e.g. single number '0', short words, or generic)
    is_degenerate = (
        len(clean_title) < 5
        or clean_title.lower() in ["highlight", "0", "clip", "moment", "secret"]
        or clean_title.isdigit()
    )

    clean_hook = hook.strip()
    if clean_hook and len(clean_hook) > 10 and not is_degenerate:
        hook_candidate = clean_hook
    else:
        hook_candidate = clean_title if not is_degenerate else ""

    # Choose template based on topic and content
    if is_degenerate:
        if main_topic:
            best_title = f"The Truth About {main_topic} You MUST Know! 🚨"
        else:
            best_title = "The Secret Nobody Told You About This! 🤯"
    else:
        # Polish title for high CTR
        base = clean_title.rstrip(".!?")
        if any(w in base.lower() for w in ["step", "rule", "secret", "reason"]):
            best_title = f"{base} (Decides Everything!) 🚨"
        elif any(w in base.lower() for w in ["how", "why", "what"]):
            best_title = f"{base}? Watch This First! 💡"
        elif len(base.split()) <= 4 and main_topic:
            best_title = f"{base}: The {main_topic} Secret 🤯"
        else:
            best_title = f"{base} | Must Watch Shorts 🔥"

    return best_title, search_keywords


def enrich_clip_dict(clip_dict: Dict[str, Any], video_title: str) -> Dict[str, Any]:
    """Ensures a clip dictionary has valid best_title and search_keywords."""
    existing_best = clip_dict.get("best_title")
    existing_kws = clip_dict.get("search_keywords")

    if not existing_best or not existing_kws:
        best_title, kws = generate_clip_seo_metadata(
            title=clip_dict.get("title", ""),
            hook=clip_dict.get("hook", ""),
            transcript_text=clip_dict.get("transcript_text", ""),
            video_title=video_title,
            category=clip_dict.get("category", "General"),
        )
        if not existing_best:
            clip_dict["best_title"] = best_title
        if not existing_kws:
            clip_dict["search_keywords"] = kws

    return clip_dict
