"""16:9 Full HD Split-Screen piano tutorial video renderer (Sheet + Beat Cursor / 61-key C-B Keyboard)."""

from __future__ import annotations

import bisect
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from sheet_processor import SystemCrop

WIDTH = 1920
HEIGHT = 1080
FPS = 30

# Layout geometry
HEADER_H = 62
SHEET_STAGE_TOP = HEADER_H
SHEET_STAGE_H = 598  # Active system + next-system preview
KEYBOARD_TOP = SHEET_STAGE_TOP + SHEET_STAGE_H  # y = 660
KEYBOARD_H = HEIGHT - KEYBOARD_TOP  # 420 px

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
    top_y = KEYBOARD_TOP + 22
    white_h = KEYBOARD_H - 36
    black_h = int(white_h * 0.62)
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
) -> tuple[Image.Image, dict[int, tuple[int, int]], tuple[int, int]]:
    """Build the cached top-half frame (header + active system + next-system preview)."""
    stage = Image.new("RGB", (WIDTH, KEYBOARD_TOP), (255, 255, 255))
    draw = ImageDraw.Draw(stage)

    # Top dark academic header bar (#202020)
    draw.rectangle([0, 0, WIDTH, HEADER_H], fill=(32, 32, 32))
    bpm_eff = int(round(float(score.get("bpm", 84)) * tempo_ratio))
    speed_label = f"{int(round(tempo_ratio * 100))}% ({bpm_eff} BPM)"
    # Right-aligned legend & tempo badge (measure first to prevent header overlap)
    badge = f"Tốc độ: {speed_label}   |   Tay phải (Xanh dương)  ·  Tay trái (Xanh tím)"
    bbox = draw.textbbox((0, 0), badge, font=font_meta)
    bw = bbox[2] - bbox[0]
    draw.text((WIDTH - bw - 28, 21), badge, fill=(212, 212, 216), font=font_meta)

    key_short = score.get("key", "C Major").split("(")[0].strip()
    title_text = f"{score['title']}  —  {key_short}  |  {score.get('time_signature', '4/4')}"
    max_title_w = WIDTH - bw - 88
    while draw.textbbox((0, 0), title_text, font=font_title)[2] > max_title_w and len(title_text) > 12:
        title_text = title_text[:-2].rstrip() + "…"
    draw.text((28, 17), title_text, fill=(255, 255, 255), font=font_title)

    # Active system (upper 390px of stage)
    active_box_h = 370
    active_img, scale = _fit_system_image(active_sys.image, WIDTH - 80, active_box_h)
    ax0 = (WIDTH - active_img.size[0]) // 2
    ay0 = SHEET_STAGE_TOP + 18 + (active_box_h - active_img.size[1]) // 2
    stage.paste(active_img, (ax0, ay0))

    measure_x_map: dict[int, tuple[int, int]] = {}
    for m_idx, (mx0, mx1) in zip(active_sys.measure_indices, active_sys.measure_x_ranges):
        measure_x_map[m_idx] = (ax0 + int(round(mx0 * scale)), ax0 + int(round(mx1 * scale)))

    # Divider line & Next-system preview strip
    preview_y = SHEET_STAGE_TOP + 402
    draw.line([(40, preview_y), (WIDTH - 40, preview_y)], fill=(229, 231, 235), width=2)
    if next_sys is not None:
        prev_img, _ = _fit_system_image(next_sys.image, WIDTH - 140, 175)
        # Soften next system preview slightly
        arr = np.array(prev_img, dtype=np.float32)
        arr = arr * 0.55 + 255.0 * 0.45
        faded = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        px0 = (WIDTH - faded.size[0]) // 2
        py0 = preview_y + 12
        stage.paste(faded, (px0, py0))

    return stage, measure_x_map, (ay0, ay0 + active_img.size[1])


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

    # Dark felt & chassis bar above keyboard
    draw.rectangle([0, KEYBOARD_TOP, WIDTH, HEIGHT], fill=(24, 24, 27))
    draw.rectangle([0, KEYBOARD_TOP, WIDTH, KEYBOARD_TOP + 6], fill=(153, 27, 27))

    # White keys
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

        # Label C-B at bottom of every white key (mark C4 clearly)
        label = "C4" if m == 60 else wk["label"]
        fnt = font_c4 if m == 60 else font_key
        if m == 60 and hand is None:
            text_col = (2, 132, 199)
        bbox = draw.textbbox((0, 0), label, font=fnt)
        tw = bbox[2] - bbox[0]
        cx = (x0 + x1) // 2 - tw // 2
        draw.text((cx, y1 - 36), label, fill=text_col, font=fnt)

    # Black keys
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


def render_split_screen_video(
    score: dict[str, Any],
    system_crops: list[SystemCrop],
    events: list[dict[str, Any]],
    audio_wav: Path,
    total_duration_s: float,
    output_mp4: Path,
    tempo_ratio: float = 1.0,
    lead_in_s: float = 1.0,
) -> Path:
    """Render 1920x1080 30fps H.264/AAC Split-Screen MP4 video."""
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

    # Map each measure index -> system_crops index
    measure_to_sys: dict[int, int] = {}
    for s_i, sc in enumerate(system_crops):
        for m_i in sc.measure_indices:
            measure_to_sys[m_i] = s_i

    # Pre-build cached top-half stage for every system
    stages: list[tuple[Image.Image, dict[int, tuple[int, int]], tuple[int, int]]] = []
    for s_i, sc in enumerate(system_crops):
        nxt = system_crops[s_i + 1] if s_i + 1 < len(system_crops) else None
        stages.append(_prepare_system_stage(sc, nxt, score, tempo_ratio, font_title, font_meta))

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
        "-preset", "fast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-c:a", "aac",
        "-b:a", "128k",
        "-shortest",
        str(output_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None

    try:
        for frame_i in range(total_frames):
            t = frame_i / FPS
            beat_pos = (t - lead_in_s) / sec_per_beat
            if beat_pos < 0:
                m_idx = 0
                beat_in_m = 0.0
                m_beats = measure_beats[0] if measure_beats else default_beats
            else:
                m_idx = min(
                    n_measures - 1,
                    max(0, bisect.bisect_right(measure_start_beats, beat_pos) - 1),
                )
                m_beats = measure_beats[m_idx]
                beat_in_m = min(m_beats, beat_pos - measure_start_beats[m_idx])

            sys_i = measure_to_sys.get(m_idx, 0)
            stage_img, m_x_map, (cursor_y0, cursor_y1) = stages[sys_i]

            frame = Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255))
            frame.paste(stage_img, (0, 0))

            # Draw moving translucent green beat cursor on top half
            if beat_pos >= 0 and m_idx in m_x_map:
                mx0, mx1 = m_x_map[m_idx]
                frac = max(0.0, min(1.0, beat_in_m / max(1e-6, m_beats)))
                cx = int(round(mx0 + frac * (mx1 - mx0)))
                overlay = Image.new("RGBA", (WIDTH, KEYBOARD_TOP), (0, 0, 0, 0))
                od = ImageDraw.Draw(overlay)
                od.rectangle([cx - 10, cursor_y0, cx + 10, cursor_y1], fill=COLOR_CURSOR)
                od.line([(cx, cursor_y0), (cx, cursor_y1)], fill=COLOR_CURSOR_LINE, width=3)
                top_rgba = frame.crop((0, 0, WIDTH, KEYBOARD_TOP)).convert("RGBA")
                blended = Image.alpha_composite(top_rgba, overlay).convert("RGB")
                frame.paste(blended, (0, 0))

            # Active keyboard notes at time t
            active_notes: dict[int, str] = {}
            for ev in events:
                if ev["start_s"] <= t < ev["end_s"]:
                    m = ev["midi"]
                    h = ev["hand"]
                    if m in active_notes and active_notes[m] != h:
                        active_notes[m] = "both"
                    else:
                        active_notes[m] = h

            _draw_keyboard(frame, white_keys, black_keys, active_notes, font_key, font_c4)
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg failed with exit code {ret}")

    return output_mp4
