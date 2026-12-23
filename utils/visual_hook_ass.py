import json
import logging
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_cached_devanagari_fonts: Optional[List[str]] = None

# ASS colors are in &HAABBGGRR& format (Alpha, Blue, Green, Red)
ACCENT_COLORS: Dict[str, str] = {
    "yellow": "&H0000E6FF&",   # #FFE600 (matches reference Short)
    "cyan": "&H00FFFF00&",     # #00FFFF
    "green": "&H0055FF33&",    # #33FF55
    "red": "&H003B3BFF&",      # #FF3B3B
    "orange": "&H000099FF&",   # #FF9900
    "white": "&H00FFFFFF&",    # #FFFFFF
}

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "at", "by", "for", "with", "about", "as",
    "into", "like", "from", "up", "out", "if", "or", "and", "but", "so",
    "this", "that", "these", "those", "it", "its", "i", "you", "we", "they",
    "he", "she", "my", "your", "our", "their", "me", "him", "her", "us",
    "do", "does", "did", "have", "has", "had", "will", "would", "can", "could",
    "just", "very", "really", "actually", "basically", "literally", "not", "no",
    # Nepali stopwords
    "र", "छ", "छन्", "छु", "हो", "पनि", "त", "को", "मा", "ले", "का", "की",
    "के", "यो", "त्यो", "म", "तिमी", "हामी", "उनी", "भने", "अनि", "तर", "वा", "नै",
}


def has_devanagari(text: Optional[str]) -> bool:
    """Returns True if text contains any Devanagari Unicode characters (Nepali/Hindi)."""
    if not text:
        return False
    return any("\u0900" <= ch <= "\u097F" for ch in text)


def split_grapheme_clusters(text: str) -> List[str]:
    """
    Splits text into visual grapheme clusters so typewriter effects do not break
    Devanagari combining marks (matras, anusvara, chandrabindu) or virama (halant) conjuncts.
    """
    if not text:
        return []
    clusters: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        cluster = text[i]
        i += 1
        while i < n:
            ch = text[i]
            cat = unicodedata.category(ch)
            # Attach combining marks (Mn, Mc), nukta, ZWJ/ZWNJ
            if cat in ("Mn", "Mc") or ch in ("\u200D", "\u200C"):
                cluster += ch
                i += 1
                # If previous char was Devanagari virama/halant (\u094D), also attach the following consonant
                if ch == "\u094D" and i < n and "\u0915" <= text[i] <= "\u0939":
                    cluster += text[i]
                    i += 1
            else:
                break
        clusters.append(cluster)
    return clusters


def _detect_linux_devanagari_fonts() -> List[str]:
    """Detects installed Devanagari-capable fonts via fontconfig on Linux."""
    global _cached_devanagari_fonts
    if _cached_devanagari_fonts is not None:
        return _cached_devanagari_fonts

    preferred = [
        "Noto Sans Devanagari",
        "Kalimati",
        "Lohit Devanagari",
        "FreeSans",
        "Samyak Devanagari",
        "FreeSerif",
        "Gargi",
        "Nakula",
        "Sahadeva",
    ]
    installed: set[str] = set()
    try:
        res = subprocess.run(
            ["fc-list", ":lang=ne", "family"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        )
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                for fam in line.split(","):
                    name = fam.strip()
                    if name:
                        installed.add(name)
    except Exception:
        pass

    found = [f for f in preferred if f in installed]
    if not found:
        found = ["Noto Sans Devanagari", "FreeSans", "FreeSerif"]
    _cached_devanagari_fonts = found
    return found


def get_font_palette(use_devanagari: bool = False) -> Tuple[str, List[Tuple[str, str]]]:
    """
    Returns (primary_bold_font, list of (font_name, extra_ass_tags))
    tailored for Windows or Linux so libass renders crisp contrasting fonts.
    When `use_devanagari=True`, uses Devanagari-capable fonts so Nepali script renders cleanly.
    """
    if use_devanagari:
        if sys.platform == "win32":
            primary = "Nirmala UI"
            cycle = [
                ("Nirmala UI", r"\b1"),
                ("Mangal", r"\b1\fscx96"),
                ("Kokila", r"\b1\fscx105"),
                ("Aparajita", r"\b1\i1"),
                ("Utsaah", r"\b1\fscx95"),
                ("Nirmala UI", r"\b1"),
            ]
            return primary, cycle
        else:
            dev_fonts = _detect_linux_devanagari_fonts()
            primary = dev_fonts[0]
            style_mods = [r"\b1", r"\b1\fscx95", r"\b1\fscx105", r"\b1\i1", r"\b1\fscx92", r"\b1\fscx106"]
            cycle: List[Tuple[str, str]] = []
            for idx in range(max(6, len(dev_fonts))):
                fname = dev_fonts[idx % len(dev_fonts)]
                mod = style_mods[idx % len(style_mods)]
                cycle.append((fname, mod))
            cycle.append((primary, r"\b1"))
            return primary, cycle

    if sys.platform == "win32":
        primary = "Impact"
        cycle = [
            ("Georgia", r"\b1\i1"),
            ("Courier New", r"\b1\fscx92"),
            ("Comic Sans MS", r"\b1"),
            ("Times New Roman", r"\b1\i1\fscx108"),
            ("Consolas", r"\b1\fscx90"),
            ("Trebuchet MS", r"\b1\fscx105"),
            ("Verdana", r"\b1\i1"),
            ("Arial Black", r"\b1\fscx95"),
            ("Impact", r"\b1"),
        ]
    else:
        primary = "DejaVu Sans"
        cycle = [
            ("DejaVu Serif", r"\b1\i1"),
            ("DejaVu Sans Mono", r"\b1\fscx92"),
            ("FreeSerif", r"\b1\i1\fscx108"),
            ("FreeMono", r"\b1\fscx90"),
            ("Bitstream Charter", r"\b1"),
            ("Courier 10 Pitch", r"\b1\fscx94"),
            ("C059", r"\b1\i1"),
            ("FreeSans", r"\b1\fscx106"),
            ("DejaVu Sans", r"\b1"),
        ]
    return primary, cycle


def escape_ass_text(text: str) -> str:
    """Escapes special ASS control characters."""
    text = text.replace("\\", r"\\")
    text = text.replace("{", r"\{").replace("}", r"\}")
    text = text.replace("\n", r"\N")
    return text


def format_ass_time(seconds: float) -> str:
    """Formats seconds into ASS timestamp H:MM:SS.cc (centiseconds)."""
    seconds = max(0.0, float(seconds))
    total_cs = int(round(seconds * 100))
    cs = total_cs % 100
    total_s = total_cs // 100
    s = total_s % 60
    total_m = total_s // 60
    m = total_m % 60
    h = total_m // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_ffmpeg_filter_path(path_str: str) -> str:
    """
    Escapes a file path for FFmpeg's `ass=` filter on both Windows and Linux.
    Converts backslashes to forward slashes and escapes colons & single quotes.
    """
    p = str(path_str).replace("\\", "/")
    p = p.replace(":", r"\:")
    p = p.replace("'", r"\'")
    return p


def _clean_phrase(raw: str) -> str:
    text = re.sub(r"[\r\n\t]+", " ", raw or "").strip()
    text = re.sub(r'^["\'“”‘’]+|["\'“”‘’]+$', "", text).strip()
    text = re.sub(r"\s+", " ", text)
    return text


def build_hook_lines(
    custom_text: Optional[str] = None,
    hook: Optional[str] = None,
    title: Optional[str] = None,
    transcript_text: Optional[str] = None,
) -> Tuple[str, str, str]:
    """
    Builds (top_line, hero_word, bottom_line) in uppercase for the CapCut-style
    3-line Visual Hook effect.
    - If `custom_text` contains newlines or `|`, splits explicitly into up to 3 lines.
    - Otherwise automatically derives a punchy 2-3 line visual hook from the clip's
      hook, title, or opening transcript.
    """
    # Explicit multi-line override from user
    if custom_text and custom_text.strip():
        raw_custom = custom_text.strip()
        if "\n" in raw_custom or "|" in raw_custom:
            sep = "\n" if "\n" in raw_custom else "|"
            parts = [_clean_phrase(p).upper() for p in raw_custom.split(sep) if _clean_phrase(p)]
            if len(parts) >= 3:
                return parts[0][:24], parts[1][:18], parts[2][:24]
            if len(parts) == 2:
                return "", parts[0][:18], parts[1][:24]
            if len(parts) == 1:
                return "", parts[0][:18], ""
        source = _clean_phrase(raw_custom)
    else:
        # Pick best source text from the video clip itself
        candidates = [
            _clean_phrase(hook or ""),
            _clean_phrase(title or ""),
            _clean_phrase(transcript_text or ""),
        ]
        source = ""
        for cand in candidates:
            if cand and len(cand.split()) >= 2:
                source = cand
                break
        if not source:
            source = next((c for c in candidates if c), "WATCH THIS")

    # Take first sentence / clause and cap at 6 words so it looks bold & readable
    first_clause = re.split(r"[.!?।॥;\u2014]+", source)[0].strip() or source
    words = [w.strip(",:;()[]{}\"'।॥") for w in first_clause.split()]
    words = [w for w in words if w]
    if len(words) > 6:
        words = words[:6]

    if not words:
        return "THIS IS A", "VISUAL", "HOOK"

    upper_words = [w.upper() for w in words]

    if len(upper_words) == 1:
        return "", upper_words[0], ""
    if len(upper_words) == 2:
        return "", upper_words[0], upper_words[1]

    # Pick the most impactful hero word (prefer longest non-stopword, slight bias toward middle)
    best_idx = len(upper_words) // 2
    best_score = -1.0
    for idx, w in enumerate(upper_words):
        clean_low = re.sub(r"[^a-z0-9\u0900-\u097F]", "", w.lower())
        if not clean_low:
            continue
        is_stop = clean_low in STOPWORDS
        # Favor longer content words, slightly prefer middle positions for 3-line symmetry
        pos_bonus = 2.0 if (0 < idx < len(upper_words) - 1) else 0.0
        score = (0.5 if is_stop else len(clean_low)) + pos_bonus
        if score > best_score:
            best_score = score
            best_idx = idx

    top_words = upper_words[:best_idx]
    hero_word = upper_words[best_idx]
    bottom_words = upper_words[best_idx + 1 :]

    top_line = " ".join(top_words)[:24].strip()
    bottom_line = " ".join(bottom_words)[:24].strip()
    return top_line, hero_word[:18], bottom_line


def _extract_caption_chunks(
    transcript_path: Optional[Path],
    clip_start: float,
    clip_end: float,
    max_words_per_chunk: int = 2,
) -> List[Tuple[float, float, str]]:
    """
    Reads transcript segments overlapping [clip_start, clip_end] and splits them
    into snappy 1-2 word caption chunks with relative timestamps.
    """
    if not transcript_path or not transcript_path.exists():
        return []

    try:
        with open(transcript_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        logger.warning(f"Could not read transcript for captions ({transcript_path}): {e}")
        return []

    segments = data.get("segments", [])
    clip_dur = max(0.1, clip_end - clip_start)
    chunks: List[Tuple[float, float, str]] = []

    for seg in segments:
        seg_start = float(seg.get("start", 0.0))
        seg_end = float(seg.get("end", 0.0))
        text = _clean_phrase(seg.get("text", ""))
        if not text or seg_end <= clip_start or seg_start >= clip_end:
            continue

        rel_start = max(0.0, seg_start - clip_start)
        rel_end = min(clip_dur, seg_end - clip_start)
        seg_dur = rel_end - rel_start
        if seg_dur < 0.08:
            continue

        words = text.split()
        if not words:
            continue

        # Group into 1-2 word chunks (keep single word if long >= 8 chars)
        groups: List[str] = []
        i = 0
        while i < len(words):
            w = words[i]
            if len(w) >= 8 or i + 1 >= len(words) or max_words_per_chunk <= 1:
                groups.append(w)
                i += 1
            else:
                # Pair short words up to max_words_per_chunk if combined length <= 14
                if len(w) + len(words[i + 1]) + 1 <= 14:
                    groups.append(f"{w} {words[i + 1]}")
                    i += 2
                else:
                    groups.append(w)
                    i += 1

        total_chars = sum(max(2, len(g)) for g in groups)
        cursor = rel_start
        for g in groups:
            weight = max(2, len(g)) / total_chars
            g_dur = seg_dur * weight
            g_end = min(rel_end, cursor + g_dur)
            if g_end - cursor >= 0.06:
                chunks.append((cursor, g_end, g))
            cursor = g_end

    return chunks


def generate_clip_ass_file(
    output_ass_path: Path,
    format_type: str = "shorts_vertical",
    clip_duration: float = 30.0,
    use_visual_hook: bool = True,
    hook_text: Optional[str] = None,
    clip_hook: Optional[str] = None,
    clip_title: Optional[str] = None,
    clip_transcript_text: Optional[str] = None,
    hook_accent_color: str = "yellow",
    hook_duration: float = 3.8,
    use_captions: bool = False,
    transcript_path: Optional[Path] = None,
    clip_start: float = 0.0,
    clip_end: float = 30.0,
    facecam_placement: str = "top",
) -> Path:
    """
    Generates an ASS subtitle file containing:
      1) CapCut-style Kinetic Visual Hook (typewriter top line, rapid font-cycling
         hero word locking into bright accent color, pop-in bottom line).
      2) Optional dynamic spoken captions synced from the video's Whisper transcript.
    """
    is_vertical = format_type in ("shorts_vertical", "crop_vertical", "facecam_split")
    play_res_x = 1080 if is_vertical else 1920
    play_res_y = 1920 if is_vertical else 1080

    # Pre-compute visual hook lines and caption chunks to detect Devanagari script for font selection
    top_line, hero_word, bottom_line = ("", "", "")
    if use_visual_hook:
        top_line, hero_word, bottom_line = build_hook_lines(
            custom_text=hook_text,
            hook=clip_hook,
            title=clip_title,
            transcript_text=clip_transcript_text,
        )

    caption_chunks: List[Tuple[float, float, str]] = []
    if use_captions and transcript_path:
        caption_chunks = _extract_caption_chunks(
            transcript_path=transcript_path,
            clip_start=clip_start,
            clip_end=clip_end,
            max_words_per_chunk=2,
        )

    needs_devanagari = (
        has_devanagari(top_line)
        or has_devanagari(hero_word)
        or has_devanagari(bottom_line)
        or any(has_devanagari(c_text) for _, _, c_text in caption_chunks)
    )
    primary_font, font_cycle = get_font_palette(use_devanagari=needs_devanagari)
    accent_ass = ACCENT_COLORS.get((hook_accent_color or "yellow").lower(), ACCENT_COLORS["yellow"])

    # Layout sizing based on aspect ratio
    if format_type == "facecam_split":
        cx = 540
        top_size = 76
        hero_size = 132
        bot_size = 92
        line_gap_top = 106
        line_gap_bot = 112
        caption_size = 86
        if facecam_placement == "bottom":
            # Gameplay on top (0..1100), facecam on bottom (1100..1920)
            base_y = 280
            caption_y = 970
        else:
            # Facecam on top (0..820), gameplay on bottom (820..1920)
            base_y = 980
            caption_y = 1480
    elif format_type == "shorts_vertical":
        # Upper blurred zone (y=0..656) above the centered 16:9 video
        cx = 540
        top_size = 76
        hero_size = 132
        bot_size = 92
        base_y = 330
        line_gap_top = 108
        line_gap_bot = 114
        caption_size = 86
        caption_y = 1440  # Lower blurred zone below centered 16:9 video
    elif format_type == "crop_vertical":
        # Upper-third safe zone over 9:16 cropped video (matches reference Short)
        cx = 540
        top_size = 82
        hero_size = 142
        bot_size = 98
        base_y = 540
        line_gap_top = 116
        line_gap_bot = 122
        caption_size = 88
        caption_y = 1420
    else:
        # Original 16:9
        cx = 960
        top_size = 72
        hero_size = 126
        bot_size = 88
        base_y = 310
        line_gap_top = 102
        line_gap_bot = 108
        caption_size = 74
        caption_y = 920

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: HookTop,{primary_font},{top_size},&H00FFFFFF,&H00FFFFFF,&H60000000,&H80000000,-1,0,0,0,100,100,2,0,1,4,4,5,40,40,20,1
Style: HookHero,{primary_font},{hero_size},&H00FFFFFF,&H00FFFFFF,&H60000000,&H80000000,-1,0,0,0,100,100,2,0,1,5,5,5,40,40,20,1
Style: HookBottom,{primary_font},{bot_size},&H00FFFFFF,&H00FFFFFF,&H60000000,&H80000000,-1,0,0,0,100,100,2,0,1,4,4,5,40,40,20,1
Style: Caption,{primary_font},{caption_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,7,3,5,60,60,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: List[str] = []

    if use_visual_hook:
        # Dynamically shrink font sizes if a line is long so it never clips horizontally
        if len(top_line) > 16:
            top_size = int(top_size * 16 / len(top_line))
        if len(hero_word) > 9:
            hero_size = int(hero_size * 9 / len(hero_word))
        if len(bottom_line) > 14:
            bot_size = int(bot_size * 14 / len(bottom_line))

        hook_end = min(max(2.2, float(hook_duration)), max(2.2, clip_duration - 0.1))

        # Compute vertical positions based on whether 2 or 3 lines exist
        if top_line and bottom_line:
            y_top = base_y - line_gap_top
            y_hero = base_y
            y_bot = base_y + line_gap_bot
        elif top_line and not bottom_line:
            y_top = base_y - int(line_gap_top * 0.55)
            y_hero = base_y + int(line_gap_bot * 0.55)
            y_bot = base_y + line_gap_bot
        elif not top_line and bottom_line:
            y_top = base_y - line_gap_top
            y_hero = base_y - int(line_gap_top * 0.45)
            y_bot = base_y + int(line_gap_bot * 0.65)
        else:
            y_top = base_y
            y_hero = base_y
            y_bot = base_y

        # --- Line 1: Typewriter effect with '|' cursor (grapheme-cluster safe for Devanagari) ---
        hero_start = 0.05
        if top_line:
            type_start = 0.05
            type_total = 0.60
            clusters = split_grapheme_clusters(top_line)
            step = type_total / max(1, len(clusters) + 1)

            # Initial blinking cursor
            events.append(
                f"Dialogue: 2,{format_ass_time(type_start)},{format_ass_time(type_start + step)},HookTop,,0,0,0,,"
                f"{{\\an5\\pos({cx},{y_top})\\fs{top_size}}}|"
            )
            for idx in range(1, len(clusters) + 1):
                t0 = type_start + idx * step
                t1 = t0 + step
                partial = escape_ass_text("".join(clusters[:idx]))
                events.append(
                    f"Dialogue: 2,{format_ass_time(t0)},{format_ass_time(t1)},HookTop,,0,0,0,,"
                    f"{{\\an5\\pos({cx},{y_top})\\fs{top_size}}}{partial}|"
                )
            solid_start = type_start + (len(clusters) + 1) * step
            events.append(
                f"Dialogue: 2,{format_ass_time(solid_start)},{format_ass_time(hook_end)},HookTop,,0,0,0,,"
                f"{{\\an5\\pos({cx},{y_top})\\fs{top_size}\\fad(0,250)}}{escape_ass_text(top_line)}"
            )
            hero_start = solid_start

        # --- Line 2: Rapid kinetic font-switching cycle, then lock in accent color ---
        if hero_word:
            escaped_hero = escape_ass_text(hero_word)
            cycle_step = 0.115  # ~9 font flashes in ~1.0s
            t_cursor = hero_start
            for font_name, extra_tags in font_cycle:
                t_next = min(hook_end - 0.5, t_cursor + cycle_step)
                if t_next <= t_cursor:
                    break
                events.append(
                    f"Dialogue: 3,{format_ass_time(t_cursor)},{format_ass_time(t_next)},HookHero,,0,0,0,,"
                    f"{{\\an5\\pos({cx},{y_hero})\\fn{font_name}\\fs{hero_size}{extra_tags}\\c&H00FFFFFF&}}{escaped_hero}"
                )
                t_cursor = t_next

            lock_time = t_cursor
            # Locked-in Hero word in bright accent color with pop scale
            events.append(
                f"Dialogue: 3,{format_ass_time(lock_time)},{format_ass_time(hook_end)},HookHero,,0,0,0,,"
                f"{{\\an5\\pos({cx},{y_hero})\\fn{primary_font}\\fs{hero_size}\\b1\\c{accent_ass}"
                f"\\fscx108\\fscy108\\t(0,150,\\fscx100\\fscy100)\\fad(0,250)}}{escaped_hero}"
            )
        else:
            lock_time = hero_start

        # --- Line 3: Pop-in synced with Hero lock ---
        if bottom_line:
            escaped_bot = escape_ass_text(bottom_line)
            events.append(
                f"Dialogue: 2,{format_ass_time(lock_time)},{format_ass_time(hook_end)},HookBottom,,0,0,0,,"
                f"{{\\an5\\pos({cx},{y_bot})\\fs{bot_size}\\fscx90\\fscy90\\t(0,140,\\fscx100\\fscy100)\\fad(0,250)}}{escaped_bot}"
            )

    # --- Optional Dynamic Spoken Captions ---
    if use_captions and caption_chunks:
        for c_start, c_end, c_text in caption_chunks:
            escaped_c = escape_ass_text(c_text)
            events.append(
                f"Dialogue: 1,{format_ass_time(c_start)},{format_ass_time(c_end)},Caption,,0,0,0,,"
                f"{{\\an5\\pos({cx},{caption_y})\\fs{caption_size}\\fscx92\\fscy92\\t(0,80,\\fscx100\\fscy100)}}{escaped_c}"
            )

    output_ass_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_ass_path, "w", encoding="utf-8") as f:
        f.write(header)
        for ev in events:
            f.write(ev + "\n")

    logger.info(
        f"Generated ASS overlay at {output_ass_path} "
        f"(visual_hook={use_visual_hook}, captions={use_captions}, events={len(events)})"
    )
    return output_ass_path
