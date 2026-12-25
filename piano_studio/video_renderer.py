"""16:9 Full HD Split-Screen piano tutorial video renderer (Glowing Notes + Bouncing Ball / 61-key C-B Keyboard)."""

from __future__ import annotations

import bisect
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from audio_synth import note_to_midi
from sheet_processor import (
    SystemCrop,
    _detect_bass_stems_in_bar,
    _note_diatonic_step,
)

WIDTH = 1920
HEIGHT = 1080
FPS = 30

# Layout geometry
HEADER_H = 62
SHEET_STAGE_TOP = HEADER_H
SHEET_STAGE_H = 808  # Expanded active system + next-system preview for easy reading
KEYBOARD_TOP = SHEET_STAGE_TOP + SHEET_STAGE_H  # y = 870
KEYBOARD_H = HEIGHT - KEYBOARD_TOP  # 210 px (compact half-height keyboard)

# 61-key keyboard: C2 (MIDI 36) to C7 (MIDI 96)
MIDI_START = 36
MIDI_END = 96
BLACK_PCS = {1, 3, 6, 8, 10}
PC_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Hand highlight colors
COLOR_RH = (56, 189, 248)     # Sky blue — Right Hand
COLOR_RH_DARK = (2, 132, 199)
COLOR_LH = (129, 140, 248)    # Indigo — Left Hand
COLOR_LH_DARK = (79, 70, 229)
COLOR_BOTH = (52, 211, 153)   # Emerald — Both hands
COLOR_CURSOR = (16, 185, 129, 90)
COLOR_CURSOR_LINE = (5, 150, 105, 220)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _build_keyboard_geometry() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute exact pixel rectangles for 36 white keys and 25 black keys (C2-C7)."""
    white_midis = [m for m in range(MIDI_START, MIDI_END + 1) if (m % 12) not in BLACK_PCS]
    n_white = len(white_midis)  # 36
    pad_x = 18
    avail_w = WIDTH - 2 * pad_x
    kw = avail_w / n_white
    top_y = KEYBOARD_TOP + 12
    white_h = KEYBOARD_H - 22
    black_h = int(white_h * 0.60)
    black_w = kw * 0.62

    white_keys: list[dict[str, Any]] = []
    white_x_map: dict[int, float] = {}
    for idx, m in enumerate(white_midis):
        x0 = pad_x + idx * kw
        x1 = x0 + kw
        white_x_map[m] = x0
        white_keys.append(
            {
                "midi": m,
                "label": PC_NAMES[m % 12],
                "octave": m // 12 - 1,
                "rect": (int(round(x0)), top_y, int(round(x1)) - 2, top_y + white_h),
            }
        )

    black_keys: list[dict[str, Any]] = []
    for m in range(MIDI_START, MIDI_END + 1):
        if (m % 12) in BLACK_PCS:
            left_white_x = white_x_map[m - 1]
            cx = left_white_x + kw
            x0 = cx - black_w / 2.0
            x1 = cx + black_w / 2.0
            black_keys.append(
                {
                    "midi": m,
                    "label": PC_NAMES[m % 12],
                    "rect": (int(round(x0)), top_y, int(round(x1)), top_y + black_h),
                }
            )

    return white_keys, black_keys


def _fit_system_image(crop: Image.Image, max_w: int, max_h: int) -> tuple[Image.Image, float]:
    w, h = crop.size
    scale = min(max_w / max(1, w), max_h / max(1, h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    resized = crop.resize((new_w, new_h), Image.Resampling.LANCZOS)
    return resized, scale


def _prepare_system_stage(
    active_sys: SystemCrop,
    next_sys: SystemCrop | None,
    score: dict[str, Any],
    tempo_ratio: float,
    font_title: ImageFont.ImageFont,
    font_meta: ImageFont.ImageFont,
    backing_mode: bool = False,
    count_in_beats: int = 0,
) -> tuple[Image.Image, dict[int, tuple[int, int]], tuple[int, int], tuple[float, int, int]]:
    """Build the cached top-half frame (header + active system + next-system preview) and transform."""
    stage = Image.new("RGB", (WIDTH, KEYBOARD_TOP), (255, 255, 255))
    draw = ImageDraw.Draw(stage)

    # Top dark academic header bar (#202020; emerald accent bar in backing-track mode)
    draw.rectangle([0, 0, WIDTH, HEADER_H], fill=(24, 34, 30) if backing_mode else (32, 32, 32))
    if backing_mode:
        draw.rectangle([0, HEADER_H - 4, WIDTH, HEADER_H], fill=(16, 185, 129))
    bpm_eff = int(round(float(score.get("bpm", 84)) * tempo_ratio))
    speed_label = f"{int(round(tempo_ratio * 100))}% ({bpm_eff} BPM)"
    if backing_mode:
        ci_note = f"  ·  Đếm nhịp 1–{count_in_beats}" if count_in_beats > 0 else ""
        badge = f"NHẠC NỀN ĐÁNH THEO: {speed_label}   |   Không tiếng piano{ci_note}"
        badge_col = (167, 243, 208)
    else:
        badge = f"Tốc độ: {speed_label}   |   Tay phải (Xanh dương)  ·  Tay trái (Xanh tím)"
        badge_col = (212, 212, 216)
    bbox = draw.textbbox((0, 0), badge, font=font_meta)
    bw = bbox[2] - bbox[0]
    draw.text((WIDTH - bw - 28, 21), badge, fill=badge_col, font=font_meta)

    key_short = score.get("key", "C Major").split("(")[0].strip()
    title_text = f"{score['title']}  —  {key_short}  |  {score.get('time_signature', '4/4')}"
    max_title_w = WIDTH - bw - 88
    while draw.textbbox((0, 0), title_text, font=font_title)[2] > max_title_w and len(title_text) > 12:
        title_text = title_text[:-2].rstrip() + "…"
    draw.text((28, 17), title_text, fill=(255, 255, 255), font=font_title)

    # Active system (expanded upper 540px of stage for crystal-clear reading)
    active_box_h = 540
    active_img, scale = _fit_system_image(active_sys.image, WIDTH - 48, active_box_h)
    ax0 = (WIDTH - active_img.size[0]) // 2
    ay0 = SHEET_STAGE_TOP + 14 + (active_box_h - active_img.size[1]) // 2
    stage.paste(active_img, (ax0, ay0))

    measure_x_map: dict[int, tuple[int, int]] = {}
    for m_idx, (mx0, mx1) in zip(active_sys.measure_indices, active_sys.measure_x_ranges):
        measure_x_map[m_idx] = (ax0 + int(round(mx0 * scale)), ax0 + int(round(mx1 * scale)))

    # Divider line & Next-system preview strip
    preview_y = SHEET_STAGE_TOP + 570
    draw.line([(40, preview_y), (WIDTH - 40, preview_y)], fill=(229, 231, 235), width=2)
    if next_sys is not None:
        prev_img, _ = _fit_system_image(next_sys.image, WIDTH - 140, 218)
        arr = np.array(prev_img, dtype=np.float32)
        arr = arr * 0.55 + 255.0 * 0.45
        faded = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        px0 = (WIDTH - faded.size[0]) // 2
        py0 = preview_y + 12
        stage.paste(faded, (px0, py0))

    return stage, measure_x_map, (ay0, ay0 + active_img.size[1]), (scale, ax0, ay0)


def _draw_keyboard(
    base_img: Image.Image,
    white_keys: list[dict[str, Any]],
    black_keys: list[dict[str, Any]],
    active_notes: dict[int, str],
    font_key: ImageFont.ImageFont,
    font_c4: ImageFont.ImageFont,
) -> None:
    """Draw the 61-key top-down piano keyboard with C-B labels and RH/LH highlights."""
    draw = ImageDraw.Draw(base_img)

    draw.rectangle([0, KEYBOARD_TOP, WIDTH, HEIGHT], fill=(24, 24, 27))
    draw.rectangle([0, KEYBOARD_TOP, WIDTH, KEYBOARD_TOP + 6], fill=(153, 27, 27))

    for wk in white_keys:
        m = wk["midi"]
        x0, y0, x1, y1 = wk["rect"]
        hand = active_notes.get(m)
        if hand == "rh":
            fill = COLOR_RH
            text_col = (15, 23, 42)
        elif hand == "lh":
            fill = COLOR_LH
            text_col = (255, 255, 255)
        elif hand == "both":
            fill = COLOR_BOTH
            text_col = (15, 23, 42)
        else:
            fill = (250, 250, 250)
            text_col = (71, 85, 105)

        draw.rounded_rectangle([x0, y0, x1, y1], radius=5, fill=fill, outline=(148, 163, 184), width=1)

        label = "C4" if m == 60 else wk["label"]
        fnt = font_c4 if m == 60 else font_key
        if m == 60 and hand is None:
            text_col = (2, 132, 199)
        bbox = draw.textbbox((0, 0), label, font=fnt)
        tw = bbox[2] - bbox[0]
        cx = (x0 + x1) // 2 - tw // 2
        draw.text((cx, y1 - 32), label, fill=text_col, font=fnt)

    for bk in black_keys:
        m = bk["midi"]
        x0, y0, x1, y1 = bk["rect"]
        hand = active_notes.get(m)
        if hand == "rh":
            fill = COLOR_RH_DARK
        elif hand == "lh":
            fill = COLOR_LH_DARK
        elif hand == "both":
            fill = COLOR_BOTH
        else:
            fill = (24, 24, 27)
        draw.rounded_rectangle([x0, y0, x1, y1], radius=4, fill=fill, outline=(63, 63, 70), width=1)


def _make_glow_sprite(
    radius: int,
    rgb: tuple[int, int, int],
    core_rgb: tuple[int, int, int],
) -> tuple[np.ndarray, np.ndarray]:
    """Pre-build a silky RGBA radial glow sprite for active noteheads."""
    yy, xx = np.mgrid[-radius : radius + 1, -radius : radius + 1].astype(np.float32)
    dist = np.sqrt(xx * xx + yy * yy) / float(radius)
    bloom = np.exp(-3.2 * dist * dist) * 0.72
    core = np.exp(-16.0 * dist * dist) * 0.55
    alpha = np.clip(bloom + core, 0.0, 0.90)
    alpha[dist > 1.0] = 0.0
    core_w = np.clip(np.exp(-10.0 * dist * dist), 0.0, 1.0)[..., None]
    color = np.array(rgb, dtype=np.float32) * (1.0 - core_w) + np.array(core_rgb, dtype=np.float32) * core_w
    return color, alpha[..., None]


def _make_ball_sprite(radius: int = 11) -> tuple[np.ndarray, np.ndarray]:
    """Pre-build a glossy 3D amber-gold bouncing ball sprite with soft drop shadow."""
    R = radius + 4
    yy, xx = np.mgrid[-R : R + 1, -R : R + 1].astype(np.float32)
    dist = np.sqrt(xx * xx + yy * yy)
    s_dist = np.sqrt(xx * xx + (yy - 2.2) ** 2)
    shadow_a = np.clip(np.exp(-((s_dist / (radius * 1.15)) ** 2) * 2.2) * 0.32, 0.0, 0.35)
    sphere_a = np.clip((radius + 0.6 - dist) / 1.2, 0.0, 1.0)

    lx, ly = -radius * 0.35, -radius * 0.38
    spec_d = np.sqrt((xx - lx) ** 2 + (yy - ly) ** 2) / float(radius)
    spec = np.clip(np.exp(-4.8 * spec_d * spec_d), 0.0, 1.0)
    rim = np.clip(dist / float(radius), 0.0, 1.0)

    base_col = np.array([245.0, 158.0, 11.0], dtype=np.float32)
    rim_col = np.array([180.0, 83.0, 9.0], dtype=np.float32)
    hi_col = np.array([255.0, 251.0, 235.0], dtype=np.float32)

    sphere_rgb = base_col * (1.0 - 0.55 * rim[..., None]) + rim_col * (0.55 * rim[..., None])
    sphere_rgb = sphere_rgb * (1.0 - 0.78 * spec[..., None]) + hi_col * (0.78 * spec[..., None])

    out_a = sphere_a + shadow_a * (1.0 - sphere_a)
    shadow_rgb = np.array([30.0, 27.0, 75.0], dtype=np.float32)
    denom = np.maximum(out_a, 1e-5)[..., None]
    out_rgb = (
        sphere_rgb * sphere_a[..., None]
        + shadow_rgb * (shadow_a * (1.0 - sphere_a))[..., None]
    ) / denom
    return np.clip(out_rgb, 0.0, 255.0), out_a[..., None]


def _blend_sprite(
    frame: np.ndarray,
    cx: int,
    cy: int,
    sprite_rgb: np.ndarray,
    sprite_a: np.ndarray,
    strength: float = 1.0,
) -> None:
    if strength <= 0.02:
        return
    sh, sw = sprite_a.shape[:2]
    ry, rx = sh // 2, sw // 2
    fh, fw = frame.shape[:2]
    x0, y0 = cx - rx, cy - ry
    x1, y1 = x0 + sw, y0 + sh
    sx0, sy0 = max(0, -x0), max(0, -y0)
    sx1, sy1 = sw - max(0, x1 - fw), sh - max(0, y1 - fh)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    fx0, fy0 = max(0, x0), max(0, y0)
    fx1, fy1 = fx0 + (sx1 - sx0), fy0 + (sy1 - sy0)
    a = sprite_a[sy0:sy1, sx0:sx1] * strength
    dst = frame[fy0:fy1, fx0:fx1].astype(np.float32)
    frame[fy0:fy1, fx0:fx1] = np.clip(dst * (1.0 - a) + sprite_rgb[sy0:sy1, sx0:sx1] * a, 0.0, 255.0).astype(np.uint8)


def _draw_ripple_ring(
    frame: np.ndarray,
    cx: int,
    cy: int,
    radius: float,
    rgb: tuple[int, int, int],
    alpha: float,
    thickness: float = 2.2,
) -> None:
    if alpha <= 0.03 or radius < 2.0:
        return
    R = int(math.ceil(radius + thickness + 2))
    fh, fw = frame.shape[:2]
    fx0, fy0 = max(0, cx - R), max(0, cy - R)
    fx1, fy1 = min(fw, cx + R + 1), min(fh, cy + R + 1)
    if fx1 <= fx0 or fy1 <= fy0:
        return
    yy, xx = np.mgrid[fy0:fy1, fx0:fx1].astype(np.float32)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    ring = np.clip(1.0 - np.abs(dist - radius) / thickness, 0.0, 1.0) * alpha
    dst = frame[fy0:fy1, fx0:fx1].astype(np.float32)
    col = np.array(rgb, dtype=np.float32)
    frame[fy0:fy1, fx0:fx1] = np.clip(dst * (1.0 - ring[..., None]) + col * ring[..., None], 0.0, 255.0).astype(np.uint8)


def _compute_note_fx_tracks(
    score: dict[str, Any],
    system_crops: list[SystemCrop],
    stage_transforms: list[tuple[float, int, int]],
    tempo_ratio: float,
    lead_in_s: float,
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, tuple[list[float], list[dict[str, Any]]]]]:
    """Precompute exact stage (x, y) notehead coords and bouncing-ball waypoints per system."""
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm
    measures = score["measures"]
    ts_beats = int(score.get("time_signature", "4/4").split("/")[0])
    default_beats = float(score.get("beats_per_measure", ts_beats))

    measure_start_s: list[float] = []
    acc_b = 0.0
    for m in measures:
        measure_start_s.append(lead_in_s + acc_b * sec_per_beat)
        acc_b += float(m.get("beats", default_beats))

    notes_by_sys: dict[int, list[dict[str, Any]]] = {}
    ball_by_sys: dict[int, tuple[list[float], list[dict[str, Any]]]] = {}

    for sys_i, sc in enumerate(system_crops):
        if sc.treble_y is None:
            continue
        scale, ax0, ay0 = stage_transforms[sys_i]
        t_top, t_bot = sc.treble_y
        t_gap = max(4.0, (t_bot - t_top) / 4.0)
        b_top, b_bot = sc.bass_y if sc.bass_y is not None else (0, 0)
        b_gap = max(4.0, (b_bot - b_top) / 4.0) if sc.bass_y is not None else 0.0
        gray_crop = sc.gray_crop

        sys_notes: list[dict[str, Any]] = []
        sys_wps: list[dict[str, Any]] = []

        for bar_i, m_idx in enumerate(sc.measure_indices):
            if m_idx >= len(measures) or bar_i >= len(sc.measure_x_ranges):
                continue
            m = measures[m_idx]
            m_beats = float(m.get("beats", default_beats))
            m_t0 = measure_start_s[m_idx]
            mx0, mx1 = sc.measure_x_ranges[bar_i]
            bar_w = max(20, mx1 - mx0)
            pad_l = min(18.0, bar_w * 0.10)
            pad_r = min(14.0, bar_w * 0.08)
            inner_w = max(10.0, bar_w - pad_l - pad_r)

            rh_beats: dict[float, list[tuple[int, float, float]]] = {}
            lh_beats: dict[float, list[tuple[int, float, float]]] = {}

            hand_pairs: list[tuple[str, bool]] = [("rh", True)]
            if sc.bass_y is not None:
                hand_pairs.append(("lh", False))

            for hand_key, is_treble in hand_pairs:
                hand_items = m.get(hand_key, [])
                if not hand_items:
                    continue
                by_beat: dict[float, list[dict[str, Any]]] = {}
                for item in hand_items:
                    bk = round(float(item["beat"]), 3)
                    by_beat.setdefault(bk, []).append(item)
                sorted_beats = sorted(by_beat.keys())

                stems: list[tuple[float, float]] = []
                if gray_crop is not None:
                    stems = _detect_bass_stems_in_bar(
                        gray_crop, mx0, mx1,
                        t_top if is_treble else b_top,
                        t_bot if is_treble else b_bot,
                    )
                use_stems = len(stems) == len(sorted_beats)
                if use_stems:
                    for bk, (sx, _) in zip(sorted_beats, stems):
                        exp_x = mx0 + pad_l + (bk / max(1.0, m_beats)) * inner_w
                        if abs(sx - exp_x) > max(36.0, bar_w * 0.32):
                            use_stems = False
                            break

                for bi, bk in enumerate(sorted_beats):
                    if use_stems:
                        cx_crop = stems[bi][0]
                    else:
                        prop_x = mx0 + pad_l + (bk / max(1.0, m_beats)) * inner_w
                        near = [sx for sx, _ in stems if abs(sx - prop_x) <= 14.0]
                        cx_crop = near[0] if len(near) == 1 else prop_x

                    cx_stage = ax0 + cx_crop * scale
                    for item in by_beat[bk]:
                        dur_s = max(0.08, float(item["dur"]) * sec_per_beat)
                        start_s = m_t0 + bk * sec_per_beat
                        end_s = start_s + dur_s
                        raw_notes = item["notes"] if isinstance(item["notes"], list) else [item["notes"]]
                        for n_str in raw_notes:
                            try:
                                step, _ = _note_diatonic_step(n_str)
                                midi = note_to_midi(n_str)
                            except Exception:
                                continue
                            cy_crop = (
                                t_bot - (step - 2) * (t_gap / 2.0)
                                if is_treble
                                else b_bot - (step + 10) * (b_gap / 2.0)
                            )
                            cy_stage = ay0 + cy_crop * scale
                            sys_notes.append(
                                {
                                    "hand": hand_key,
                                    "x": cx_stage,
                                    "y": cy_stage,
                                    "start_s": start_s,
                                    "end_s": end_s,
                                }
                            )
                            target_dict = rh_beats if is_treble else lh_beats
                            target_dict.setdefault(bk, []).append((midi, cx_stage, cy_stage))

            for bk in sorted(set(rh_beats.keys()) | set(lh_beats.keys())):
                best = max(rh_beats[bk], key=lambda t: t[0]) if bk in rh_beats else max(lh_beats[bk], key=lambda t: t[0])
                sys_wps.append({"t": m_t0 + bk * sec_per_beat, "x": best[1], "y": best[2]})

        sys_wps.sort(key=lambda w: w["t"])
        notes_by_sys[sys_i] = sys_notes
        ball_by_sys[sys_i] = ([w["t"] for w in sys_wps], sys_wps)

    return notes_by_sys, ball_by_sys


def _build_count_in_banner(
    beat_idx: int,
    total_beats: int,
    bpm: float,
    font_label: ImageFont.ImageFont,
    font_num: ImageFont.ImageFont,
) -> tuple[np.ndarray, np.ndarray]:
    """Pre-render a crisp rounded-pill count-in banner (RGB + alpha) for beat_idx in 1..total_beats."""
    bw, bh = 660, 88
    img = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([2, 2, bw - 3, bh - 3], radius=22, fill=(15, 23, 42, 224), outline=(16, 185, 129, 240), width=3)
    label = f"CHUẨN BỊ VÀO BÀI ({int(round(bpm))} BPM)"
    dr.text((28, 13), label, fill=(167, 243, 208, 255), font=font_label)
    # Beat circles 1..total_beats
    n = max(1, total_beats)
    step = 62
    start_x = bw - 44 - (n - 1) * step
    cy = 44
    for i in range(1, n + 1):
        cx = start_x + (i - 1) * step
        r = 22 if i == beat_idx else 17
        if i == beat_idx:
            fill = (16, 185, 129, 255) if i == 1 else (56, 189, 248, 255)
            tcol = (15, 23, 42, 255)
        elif i < beat_idx:
            fill = (51, 65, 85, 220)
            tcol = (148, 163, 184, 255)
        else:
            fill = (30, 41, 59, 210)
            tcol = (203, 213, 225, 255)
        dr.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
        nb = dr.textbbox((0, 0), str(i), font=font_num)
        nw, nh = nb[2] - nb[0], nb[3] - nb[1]
        dr.text((cx - nw / 2, cy - nh / 2 - 2), str(i), fill=tcol, font=font_num)
    dr.text((28, 46), f"Phách {beat_idx} / {n}", fill=(248, 250, 252, 255), font=font_label)
    arr = np.array(img, dtype=np.float32)
    return arr[:, :, :3], arr[:, :, 3:4] / 255.0


def render_split_screen_video(
    score: dict[str, Any],
    system_crops: list[SystemCrop],
    events: list[dict[str, Any]],
    audio_wav: Path,
    total_duration_s: float,
    output_mp4: Path,
    tempo_ratio: float = 1.0,
    lead_in_s: float = 1.0,
    note_effects: bool = True,
    backing_mode: bool = False,
    count_in_beats: int = 0,
) -> Path:
    """Render 1920x1080 30fps H.264/AAC Split-Screen MP4 video with glowing active noteheads & bouncing ball."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm
    measures = score["measures"]
    n_measures = len(measures)
    ts_beats = int(score.get("time_signature", "4/4").split("/")[0])
    default_beats = float(score.get("beats_per_measure", ts_beats))
    measure_beats = [float(m.get("beats", default_beats)) for m in measures]
    measure_start_beats: list[float] = []
    acc_beats = 0.0
    for mb in measure_beats:
        measure_start_beats.append(acc_beats)
        acc_beats += mb

    font_title = _load_font(24, bold=True)
    font_meta = _load_font(18, bold=False)
    font_key = _load_font(18, bold=True)
    font_c4 = _load_font(18, bold=True)
    white_keys, black_keys = _build_keyboard_geometry()

    measure_to_sys: dict[int, int] = {}
    for s_i, sc in enumerate(system_crops):
        for m_i in sc.measure_indices:
            measure_to_sys[m_i] = s_i

    # Pre-build cached top-half stage as numpy arrays + exact transforms
    stages_np: list[tuple[np.ndarray, dict[int, tuple[int, int]], tuple[int, int]]] = []
    stage_transforms: list[tuple[float, int, int]] = []
    for s_i, sc in enumerate(system_crops):
        nxt = system_crops[s_i + 1] if s_i + 1 < len(system_crops) else None
        st_img, mx_map, cy_band, xform = _prepare_system_stage(
            sc, nxt, score, tempo_ratio, font_title, font_meta,
            backing_mode=backing_mode, count_in_beats=count_in_beats,
        )
        stages_np.append((np.array(st_img, dtype=np.uint8), mx_map, cy_band))
        stage_transforms.append(xform)

    has_fx = bool(note_effects and any(sc.treble_y is not None for sc in system_crops))
    notes_by_sys, ball_by_sys = (
        _compute_note_fx_tracks(score, system_crops, stage_transforms, tempo_ratio, lead_in_s)
        if has_fx
        else ({}, {})
    )

    rh_glow_rgb, rh_glow_a = _make_glow_sprite(24, (14, 165, 233), (224, 242, 254))
    lh_glow_rgb, lh_glow_a = _make_glow_sprite(24, (99, 102, 241), (224, 231, 255))
    ball_rgb, ball_a = _make_ball_sprite(11)
    trail_rgb, trail_a = _make_glow_sprite(7, (251, 191, 36), (254, 243, 199))

    # Pre-render visual count-in pills for backing-track mode (1..count_in_beats)
    count_in_banners: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    if backing_mode and count_in_beats > 0 and lead_in_s > 0.1:
        font_ci_lbl = _load_font(17, bold=True)
        font_ci_num = _load_font(22, bold=True)
        for bi in range(1, count_in_beats + 1):
            count_in_banners[bi] = _build_count_in_banner(bi, count_in_beats, bpm, font_ci_lbl, font_ci_num)

    kb_cache: dict[tuple[tuple[int, str], ...], np.ndarray] = {}

    def get_kb_np(active_notes: dict[int, str]) -> np.ndarray:
        key = tuple(sorted(active_notes.items()))
        arr = kb_cache.get(key)
        if arr is None:
            tmp_im = Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255))
            _draw_keyboard(tmp_im, white_keys, black_keys, active_notes, font_key, font_c4)
            arr = np.array(tmp_im.crop((0, KEYBOARD_TOP, WIDTH, HEIGHT)), dtype=np.uint8)
            if len(kb_cache) < 512:
                kb_cache[key] = arr
        return arr

    def eval_ball_pos(ts: list[float], wps: list[dict[str, Any]], t_val: float) -> tuple[float, float] | None:
        if not wps:
            return None
        idx = bisect.bisect_right(ts, t_val) - 1
        if idx < 0:
            w0 = wps[0]
            dt = w0["t"] - t_val
            if dt > 0.40:
                return None
            u = 1.0 - (dt / 0.40)
            return w0["x"] - (1.0 - u) * 32.0, (w0["y"] - 15.0) - 34.0 * (1.0 - u * u)
        if idx >= len(wps) - 1:
            wl = wps[-1]
            dt = t_val - wl["t"]
            if dt > 1.8:
                return None
            return wl["x"], wl["y"] - 15.0 - min(10.0, dt * 12.0)

        w0, w1 = wps[idx], wps[idx + 1]
        span = max(0.05, w1["t"] - w0["t"])
        u = max(0.0, min(1.0, (t_val - w0["t"]) / span))
        arc_h = max(20.0, min(54.0, 18.0 + 30.0 * span))
        bx = w0["x"] + (w1["x"] - w0["x"]) * u
        by = (1.0 - u) * (w0["y"] - 15.0) + u * (w1["y"] - 15.0) - arc_h * 4.0 * u * (1.0 - u)
        return bx, by

    c_rgb = np.array(COLOR_CURSOR[:3], dtype=np.float32)
    c_alpha = COLOR_CURSOR[3] / 255.0
    inv_alpha = 1.0 - c_alpha
    line_rgb = np.array(COLOR_CURSOR_LINE[:3], dtype=np.uint8)
    guide_rgb = np.array([16.0, 185.0, 129.0], dtype=np.float32)

    total_frames = int(round(total_duration_s * FPS))
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-pix_fmt", "rgb24",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(audio_wav),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac",
        "-b:a", "192k" if backing_mode else "128k",
        "-shortest",
        str(output_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None

    frame_buf = np.empty((HEIGHT, WIDTH, 3), dtype=np.uint8)
    last_kb_key: tuple[tuple[int, str], ...] | None = None

    try:
        for frame_i in range(total_frames):
            t = frame_i / FPS
            beat_pos = (t - lead_in_s) / sec_per_beat
            if beat_pos < 0:
                m_idx = 0
                beat_in_m = 0.0
                m_beats = measure_beats[0] if measure_beats else default_beats
            else:
                m_idx = min(n_measures - 1, max(0, bisect.bisect_right(measure_start_beats, beat_pos) - 1))
                m_beats = measure_beats[m_idx]
                beat_in_m = min(m_beats, beat_pos - measure_start_beats[m_idx])

            sys_i = measure_to_sys.get(m_idx, 0)
            stage_arr, m_x_map, (cursor_y0, cursor_y1) = stages_np[sys_i]
            frame_buf[:KEYBOARD_TOP, :, :] = stage_arr

            if beat_pos < 0 and count_in_banners:
                ci_beat = min(count_in_beats, max(1, int(t / sec_per_beat) + 1))
                b_rgb, b_a = count_in_banners[ci_beat]
                bh, bw = b_rgb.shape[:2]
                bx0 = (WIDTH - bw) // 2
                by0 = SHEET_STAGE_TOP + 635
                roi = frame_buf[by0:by0 + bh, bx0:bx0 + bw, :].astype(np.float32)
                frame_buf[by0:by0 + bh, bx0:bx0 + bw, :] = (roi * (1.0 - b_a) + b_rgb * b_a).astype(np.uint8)

            if beat_pos >= 0 and m_idx in m_x_map:
                mx0, mx1 = m_x_map[m_idx]
                frac = max(0.0, min(1.0, beat_in_m / max(1e-6, m_beats)))
                cx = int(round(mx0 + frac * (mx1 - mx0)))
                sy0, sy1 = max(0, cursor_y0), min(KEYBOARD_TOP, cursor_y1 + 1)
                if has_fx:
                    # Soft subtle vertical guide line so glowing notes & bouncing ball shine
                    sx0, sx1 = max(0, cx - 2), min(WIDTH, cx + 3)
                    if sx1 > sx0 and sy1 > sy0:
                        strip = frame_buf[sy0:sy1, sx0:sx1, :].astype(np.float32)
                        frame_buf[sy0:sy1, sx0:sx1, :] = (strip * 0.84 + guide_rgb * 0.16).astype(np.uint8)
                else:
                    sx0, sx1 = max(0, cx - 10), min(WIDTH, cx + 11)
                    if sx1 > sx0 and sy1 > sy0:
                        strip = frame_buf[sy0:sy1, sx0:sx1, :].astype(np.float32)
                        frame_buf[sy0:sy1, sx0:sx1, :] = (strip * inv_alpha + c_rgb * c_alpha).astype(np.uint8)
                        lx0, lx1 = max(0, cx - 1), min(WIDTH, cx + 2)
                        frame_buf[sy0:sy1, lx0:lx1, :] = line_rgb

            if has_fx:
                # 1. Glowing active noteheads + strike ripple ring
                for vn in notes_by_sys.get(sys_i, []):
                    if vn["start_s"] <= t < vn["end_s"] + 0.06:
                        elapsed = t - vn["start_s"]
                        rem = vn["end_s"] - t
                        if rem < 0:
                            strength = max(0.0, 1.0 + rem / 0.06) * 0.55
                        elif elapsed < 0.10:
                            strength = 1.0
                        else:
                            strength = 0.78
                        nx, ny = int(round(vn["x"])), int(round(vn["y"]))
                        if vn["hand"] == "rh":
                            _blend_sprite(frame_buf, nx, ny, rh_glow_rgb, rh_glow_a, strength)
                            if 0.0 <= elapsed < 0.22:
                                prog = elapsed / 0.22
                                _draw_ripple_ring(frame_buf, nx, ny, 9.0 + prog * 18.0, (14, 165, 233), (1.0 - prog) * 0.72)
                        else:
                            _blend_sprite(frame_buf, nx, ny, lh_glow_rgb, lh_glow_a, strength)
                            if 0.0 <= elapsed < 0.22:
                                prog = elapsed / 0.22
                                _draw_ripple_ring(frame_buf, nx, ny, 9.0 + prog * 16.0, (99, 102, 241), (1.0 - prog) * 0.65)

                # 2. Glossy 3D parabolic bouncing ball + 3-dot motion trail
                ball_entry = ball_by_sys.get(sys_i)
                if ball_entry is not None:
                    ts, wps = ball_entry
                    bpos = eval_ball_pos(ts, wps, t)
                    if bpos is not None:
                        for dt_back, tr_str in ((0.045, 0.45), (0.09, 0.26), (0.135, 0.13)):
                            tpos = eval_ball_pos(ts, wps, t - dt_back)
                            if tpos is not None:
                                _blend_sprite(frame_buf, int(round(tpos[0])), int(round(tpos[1])), trail_rgb, trail_a, tr_str)
                        _blend_sprite(frame_buf, int(round(bpos[0])), int(round(bpos[1])), ball_rgb, ball_a, 1.0)

            # Cached 61-key keyboard highlight
            active_notes: dict[int, str] = {}
            for ev in events:
                if ev["start_s"] <= t < ev["end_s"]:
                    m = ev["midi"]
                    h = ev["hand"]
                    active_notes[m] = "both" if (m in active_notes and active_notes[m] != h) else h
            kb_key = tuple(sorted(active_notes.items()))
            if kb_key != last_kb_key:
                frame_buf[KEYBOARD_TOP:, :, :] = get_kb_np(active_notes)
                last_kb_key = kb_key

            proc.stdin.write(frame_buf.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg failed with exit code {ret}")

    return output_mp4
