import logging
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Dict, Optional, Tuple

import av
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class FacecamBox:
    """Detected (or fallback) streamer facecam bounding box in source pixel coordinates."""
    detected: bool
    x: int
    y: int
    width: int
    height: int
    video_width: int
    video_height: int
    position_label: str  # e.g. "top_left", "mid_left", "bottom_left", "top_right", ...
    confidence: float = 0.0
    source: str = "auto"  # "auto" or "manual"

    def to_dict(self) -> Dict:
        return asdict(self)


def _even(val: int, min_val: int = 2, max_val: Optional[int] = None) -> int:
    """Rounds an integer to the nearest even integer within bounds (required by yuv420p)."""
    v = max(min_val, int(round(val / 2.0) * 2))
    if max_val is not None:
        v = min(max_val - (max_val % 2), v)
    return max(min_val, v)


def _classify_position(cx: float, cy: float, vw: int, vh: int) -> str:
    horiz = "left" if cx < vw * 0.5 else "right"
    if cy < vh * 0.36:
        vert = "top"
    elif cy > vh * 0.64:
        vert = "bottom"
    else:
        vert = "mid"
    return f"{vert}_{horiz}"


def get_manual_corner_box(video_width: int, video_height: int, corner: str) -> FacecamBox:
    """
    Returns a standard Picture-in-Picture facecam crop rectangle for a manual corner choice.
    Supported corners: top_left, mid_left, bottom_left, top_right, mid_right, bottom_right.
    """
    # Standard streamer cam is roughly 25% of frame width, 16:9 or 16:10
    w = _even(int(video_width * 0.25), 64, video_width)
    h = _even(int(w * 9 / 16), 64, video_height)
    pad_x = _even(int(video_width * 0.01), 0)
    pad_y = _even(int(video_height * 0.02), 0)

    c = (corner or "top_left").lower()
    is_right = "right" in c
    x = _even(video_width - w - pad_x if is_right else pad_x, 0, video_width - w)

    if "bottom" in c:
        y = _even(video_height - h - pad_y, 0, video_height - h)
    elif "mid" in c:
        y = _even((video_height - h) // 2, 0, video_height - h)
    else:
        y = _even(pad_y, 0, video_height - h)

    return FacecamBox(
        detected=True,
        x=x,
        y=y,
        width=w,
        height=h,
        video_width=video_width,
        video_height=video_height,
        position_label=c,
        confidence=1.0,
        source="manual",
    )


def _probe_video_dimensions(video_path: str) -> Tuple[int, int, float]:
    """Reads (width, height, duration) from video file via PyAV."""
    container = av.open(video_path)
    try:
        stream = container.streams.video[0]
        w = int(stream.width)
        h = int(stream.height)
        dur = float(container.duration / 1_000_000) if container.duration else 0.0
        if dur <= 0 and stream.duration and stream.time_base:
            dur = float(stream.duration * stream.time_base)
        return w, h, max(0.0, dur)
    finally:
        container.close()


def _sample_video_frames(
    video_path: str,
    start_time: Optional[float],
    end_time: Optional[float],
    num_frames: int = 8,
    target_w: int = 320,
) -> Tuple[np.ndarray, int, int]:
    """
    Samples evenly spaced frames from [start_time, end_time] (or video body)
    and returns (frames_float32_NHWC, orig_width, orig_height).
    """
    container = av.open(video_path)
    try:
        stream = container.streams.video[0]
        orig_w = int(stream.width)
        orig_h = int(stream.height)
        dur = float(container.duration / 1_000_000) if container.duration else 0.0
        if dur <= 0 and stream.duration and stream.time_base:
            dur = float(stream.duration * stream.time_base)

        if start_time is not None and end_time is not None and end_time > start_time:
            t_start = max(0.0, float(start_time))
            t_end = min(dur - 0.1, float(end_time)) if dur > 0.5 else float(end_time)
            if t_end <= t_start:
                t_start = 0.0
                t_end = max(0.5, dur - 0.1)
        else:
            t_start = dur * 0.12 if dur > 10.0 else 0.0
            t_end = dur * 0.85 if dur > 10.0 else max(0.5, dur - 0.1)

        target_h = max(40, int(round(target_w * orig_h / max(1, orig_w))))
        timestamps = np.linspace(t_start, max(t_start + 0.1, t_end), num_frames)

        frames = []
        time_base = float(stream.time_base) if stream.time_base else 1.0 / 30.0
        for ts in timestamps:
            try:
                container.seek(int(ts * 1_000_000))
                decoded_count = 0
                last_frame = None
                for frame in container.decode(video=0):
                    decoded_count += 1
                    f_time = float(frame.pts * time_base) if frame.pts is not None else ts
                    last_frame = frame
                    if f_time >= ts - 0.15 or decoded_count >= 150:
                        break
                if last_frame is not None:
                    arr = last_frame.reformat(width=target_w, height=target_h, format="rgb24").to_ndarray()
                    frames.append(arr.astype(np.float32))
            except Exception:
                continue

        # Fallback sequential decode for very short synthetic clips where seek may fail
        if len(frames) < 3:
            container.seek(0)
            frames.clear()
            all_decoded = []
            for frame in container.decode(video=0):
                arr = frame.reformat(width=target_w, height=target_h, format="rgb24").to_ndarray()
                all_decoded.append(arr.astype(np.float32))
                if len(all_decoded) >= 120:
                    break
            if all_decoded:
                idxs = np.linspace(0, len(all_decoded) - 1, min(num_frames, len(all_decoded))).astype(int)
                frames = [all_decoded[i] for i in idxs]

        if len(frames) < 2:
            raise ValueError("Insufficient video frames for facecam detection")

        return np.stack(frames, axis=0), orig_w, orig_h
    finally:
        container.close()


def detect_facecam_region(
    video_path: str,
    start_time: Optional[float] = None,
    end_time: Optional[float] = None,
    corner_override: str = "auto",
) -> FacecamBox:
    """
    Detects whether a landscape video contains a Picture-in-Picture (PiP) streamer facecam box,
    and returns its exact pixel bounding box.

    If `corner_override` is a specific corner (e.g., "top_left", "bottom_right"),
    returns that manual region directly without auto-detection.
    If no PiP facecam is detected, returns FacecamBox(detected=False, ...).
    """
    corner = (corner_override or "auto").strip().lower()
    if corner != "auto":
        orig_w, orig_h, _ = _probe_video_dimensions(video_path)
        return get_manual_corner_box(orig_w, orig_h, corner)

    try:
        stack, orig_w, orig_h = _sample_video_frames(
            video_path=video_path,
            start_time=start_time,
            end_time=end_time,
            num_frames=8,
            target_w=320,
        )
    except Exception as e:
        logger.warning(f"Facecam frame sampling failed for {video_path}: {e}")
        return FacecamBox(False, 0, 0, 0, 0, 1920, 1080, "none", 0.0, "auto")

    # Only detect PiP facecams on landscape videos (16:9 / 16:10 / etc.)
    if orig_w <= orig_h:
        return FacecamBox(False, 0, 0, 0, 0, orig_w, orig_h, "none", 0.0, "auto")

    _, H, W, _ = stack.shape

    # Edge magnitudes across adjacent pixels
    dy_mag = np.max(np.abs(stack[:, 1:, :, :] - stack[:, :-1, :, :]), axis=3)  # (N, H-1, W)
    dx_mag = np.max(np.abs(stack[:, :, 1:, :] - stack[:, :, :-1, :]), axis=3)  # (N, H, W-1)

    hy = np.mean(dy_mag > 9.0, axis=0)
    vx = np.mean(dx_mag > 9.0, axis=0)
    # 1px neighbor tolerance for subpixel/codec rounding
    hy = np.maximum(hy, np.pad(hy[1:, :], ((0, 1), (0, 0))))
    vx = np.maximum(vx, np.pad(vx[:, 1:], ((0, 0), (0, 1))))

    hy_str = np.mean(np.minimum(dy_mag, 80.0), axis=0) / 80.0
    vx_str = np.mean(np.minimum(dx_mag, 80.0), axis=0) / 80.0
    hy_str = np.maximum(hy_str, np.pad(hy_str[1:, :], ((0, 1), (0, 0))))
    vx_str = np.maximum(vx_str, np.pad(vx_str[:, 1:], ((0, 0), (0, 1))))

    # Skin-tone blob map (3x3 density filter rejects 1px colored chat text!)
    R, G, B = stack[:, :, :, 0], stack[:, :, :, 1], stack[:, :, :, 2]
    skin_px = (
        (R > 65) & (G > 30) & (B > 15)
        & (R > G) & (R > B)
        & ((R - np.minimum(G, B)) > 15)
    ).astype(np.float32)
    skin_smooth = (
        skin_px[:, :-2, :-2] + skin_px[:, :-2, 1:-1] + skin_px[:, :-2, 2:]
        + skin_px[:, 1:-1, :-2] + skin_px[:, 1:-1, 1:-1] + skin_px[:, 1:-1, 2:]
        + skin_px[:, 2:, :-2] + skin_px[:, 2:, 1:-1] + skin_px[:, 2:, 2:]
    ) / 9.0
    skin_blob = np.pad((skin_smooth >= 0.65).astype(np.float32), ((0, 0), (1, 1), (1, 1)))
    skin_blob_map = np.mean(skin_blob, axis=0)

    # Temporal standard deviation (live motion vs static UI/overlay)
    t_std = np.mean(np.std(stack, axis=0), axis=2)

    vx_cs = np.zeros((H + 1, W - 1), dtype=np.float32)
    vx_cs[1:, :] = np.cumsum(vx, axis=0)
    hy_cs = np.zeros((H - 1, W + 1), dtype=np.float32)
    hy_cs[:, 1:] = np.cumsum(hy, axis=1)

    vx_str_cs = np.zeros((H + 1, W - 1), dtype=np.float32)
    vx_str_cs[1:, :] = np.cumsum(vx_str, axis=0)
    hy_str_cs = np.zeros((H - 1, W + 1), dtype=np.float32)
    hy_str_cs[:, 1:] = np.cumsum(hy_str, axis=1)

    best_rect = None
    best_score = 0.0

    min_w, max_w = int(W * 0.16), int(W * 0.40)
    min_h, max_h = int(H * 0.18), int(H * 0.44)

    for side in ("left", "right"):
        if side == "left":
            xs1 = [0, 2, 4, 8]
            xs2 = list(range(min_w, max_w, 2))
        else:
            xs1 = list(range(W - max_w, W - min_w, 2))
            xs2 = [W - 1, W - 3, W - 5, W - 9]

        for x1 in xs1:
            for x2 in xs2:
                w = x2 - x1
                if w < min_w or w > max_w:
                    continue
                for y1 in range(0, int(H * 0.78), 2):
                    for h in range(min_h, max_h, 2):
                        y2 = y1 + h
                        if y2 >= H:
                            continue

                        aspect = (w / W * orig_w) / (h / H * orig_h)
                        if aspect < 1.1 or aspect > 2.0:
                            continue

                        edges = []
                        edge_strengths = []
                        if y1 > 2:
                            edges.append(float((hy_cs[y1 - 1, x2] - hy_cs[y1 - 1, x1]) / w))
                            edge_strengths.append(float((hy_str_cs[y1 - 1, x2] - hy_str_cs[y1 - 1, x1]) / w))
                        if y2 < H - 3:
                            edges.append(float((hy_cs[y2 - 1, x2] - hy_cs[y2 - 1, x1]) / w))
                            edge_strengths.append(float((hy_str_cs[y2 - 1, x2] - hy_str_cs[y2 - 1, x1]) / w))
                        if x1 > 2:
                            edges.append(float((vx_cs[y2, x1 - 1] - vx_cs[y1, x1 - 1]) / h))
                            edge_strengths.append(float((vx_str_cs[y2, x1 - 1] - vx_str_cs[y1, x1 - 1]) / h))
                        if x2 < W - 3:
                            edges.append(float((vx_cs[y2, x2 - 1] - vx_cs[y1, x2 - 1]) / h))
                            edge_strengths.append(float((vx_str_cs[y2, x2 - 1] - vx_str_cs[y1, x2 - 1]) / h))

                        if len(edges) < 2:
                            continue

                        min_edge = min(edges)
                        mean_edge = sum(edges) / len(edges)
                        mean_strength = sum(edge_strengths) / len(edge_strengths)
                        if min_edge < 0.68 or mean_edge < 0.76:
                            continue

                        # Interior region checks
                        cx1, cx2 = x1 + int(w * 0.15), x2 - int(w * 0.15)
                        cy1, cy2 = y1 + int(h * 0.10), y2 - int(h * 0.10)
                        if cx2 <= cx1 or cy2 <= cy1:
                            continue

                        # Live motion gate (rejects static badges/overlays)
                        center_motion_p85 = float(np.percentile(t_std[cy1:cy2, cx1:cx2], 85))
                        if center_motion_p85 < 6.5:
                            continue

                        # Skin blob gate (rejects dark chat boxes and HUD bars)
                        skin_val = float(skin_blob_map[cy1:cy2, cx1:cx2].mean())
                        if skin_val < 0.025:
                            continue

                        # Spatial texture gate (rejects flat solid boxes)
                        if float(np.std(stack[:, y1:y2, x1:x2, :])) < 18.0:
                            continue

                        flush_bonus = 0.04 if (x1 == 0 or x2 >= W - 2) else 0.0
                        asp_bonus = 0.03 if (1.3 <= aspect <= 1.85) else 0.0
                        score = (
                            min_edge * 0.45
                            + mean_edge * 0.40
                            + mean_strength * 0.12
                            + min(skin_val * 0.25, 0.06)
                            + flush_bonus
                            + asp_bonus
                        )
                        if score > best_score:
                            best_score = score
                            best_rect = (x1, y1, x2, y2)

    if not best_rect:
        logger.info(f"No streamer PiP facecam detected in {video_path}")
        return FacecamBox(False, 0, 0, 0, 0, orig_w, orig_h, "none", 0.0, "auto")

    x1, y1, x2, y2 = best_rect
    rx = _even(int(x1 / W * orig_w), 0, orig_w - 4)
    ry = _even(int(y1 / H * orig_h), 0, orig_h - 4)
    rw = _even(int((x2 - x1) / W * orig_w), 64, orig_w - rx)
    rh = _even(int((y2 - y1) / H * orig_h), 64, orig_h - ry)

    pos_label = _classify_position(rx + rw / 2.0, ry + rh / 2.0, orig_w, orig_h)
    conf = round(min(1.0, best_score), 3)
    logger.info(
        f"Detected streamer facecam in {video_path}: "
        f"({rx},{ry}) {rw}x{rh} [{pos_label}] conf={conf}"
    )
    return FacecamBox(
        detected=True,
        x=rx,
        y=ry,
        width=rw,
        height=rh,
        video_width=orig_w,
        video_height=orig_h,
        position_label=pos_label,
        confidence=conf,
        source="auto",
    )


@lru_cache(maxsize=64)
def detect_facecam_cached(video_path: str, corner_override: str = "auto") -> Dict:
    """Cached whole-video facecam check used by API inspection endpoint."""
    box = detect_facecam_region(video_path, corner_override=corner_override)
    return box.to_dict()
