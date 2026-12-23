#!/usr/bin/env python3
"""Fast batch Play-Along Backing Track (v2 Studio) video builder for piano-selflearning.

Reuses the exact existing split-screen video streams (pixel-identical sheet music, glowing notes,
bouncing ball, bass-clef hints, and 61-key keyboard), replaces the 1.0s silent lead-in with a
matching 1-bar visual & audio Count-in intro clip + emerald backing header badge, and muxes the
rich 7-channel FluidSynth v2 backing track at 192k AAC stereo.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from backing_synth import render_backing_audio
from video_renderer import (
    FPS,
    HEADER_H,
    HEIGHT,
    SHEET_STAGE_TOP,
    WIDTH,
    _build_count_in_banner,
    _load_font,
)


def _get_media_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def _make_backing_header_png(
    score: dict[str, Any],
    tempo_ratio: float,
    count_in_beats: int,
    out_png: Path,
) -> None:
    """Create a 1920x62 RGBA PNG emerald-accented header bar matching video_renderer.py."""
    img = Image.new("RGBA", (WIDTH, HEADER_H), (24, 34, 30, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, HEADER_H - 4, WIDTH, HEADER_H], fill=(16, 185, 129, 255))

    font_title = _load_font(24, bold=True)
    font_meta = _load_font(18, bold=False)

    bpm_eff = int(round(float(score.get("bpm", 84)) * tempo_ratio))
    speed_label = f"{int(round(tempo_ratio * 100))}% ({bpm_eff} BPM)"
    ci_note = f"  ·  Đếm nhịp 1–{count_in_beats}" if count_in_beats > 0 else ""
    badge = f"NHẠC NỀN ĐÁNH THEO: {speed_label}   |   Không tiếng piano{ci_note}"
    bbox = draw.textbbox((0, 0), badge, font=font_meta)
    bw = bbox[2] - bbox[0]
    draw.text((WIDTH - bw - 28, 21), badge, fill=(167, 243, 208, 255), font=font_meta)

    key_short = score.get("key", "C Major").split("(")[0].strip()
    title_text = f"{score['title']}  —  {key_short}  |  {score.get('time_signature', '4/4')}"
    max_title_w = WIDTH - bw - 88
    while draw.textbbox((0, 0), title_text, font=font_title)[2] > max_title_w and len(title_text) > 12:
        title_text = title_text[:-2].rstrip() + "…"
    draw.text((28, 17), title_text, fill=(255, 255, 255, 255), font=font_title)

    img.save(out_png)


def _render_count_in_clip(
    frame0_rgb: np.ndarray,
    header_rgba: Image.Image,
    score: dict[str, Any],
    tempo_ratio: float,
    count_in_beats: int,
    count_in_s: float,
    out_mp4: Path,
) -> None:
    """Render a crisp count-in intro MP4 clip of exact duration count_in_s."""
    bpm = float(score.get("bpm", 84)) * tempo_ratio
    sec_per_beat = 60.0 / bpm

    base = frame0_rgb.copy()
    hdr_np = np.array(header_rgba.convert("RGB"), dtype=np.uint8)
    base[:HEADER_H, :, :] = hdr_np

    font_ci_lbl = _load_font(17, bold=True)
    font_ci_num = _load_font(22, bold=True)
    n_circles = max(1, min(8, count_in_beats))

    # Build one frame per beat
    beat_frames: dict[int, np.ndarray] = {}
    for bi in range(1, n_circles + 1):
        b_rgb, b_a = _build_count_in_banner(bi, n_circles, bpm, font_ci_lbl, font_ci_num)
        # If banner is wider than normal (e.g. 6/8), clamp nicely
        bh, bw = b_rgb.shape[:2]
        fr = base.copy()
        bx0 = max(0, (WIDTH - bw) // 2)
        by0 = SHEET_STAGE_TOP + 458
        roi = fr[by0:by0 + bh, bx0:bx0 + bw, :].astype(np.float32)
        fr[by0:by0 + bh, bx0:bx0 + bw, :] = (roi * (1.0 - b_a) + b_rgb * b_a).astype(np.uint8)
        beat_frames[bi] = fr

    total_frames = max(1, int(round(count_in_s * FPS)))
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{WIDTH}x{HEIGHT}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-an",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fi in range(total_frames):
            t = fi / FPS
            bi = min(n_circles, max(1, int(t / sec_per_beat) + 1))
            proc.stdin.write(beat_frames[bi].tobytes())
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f"Failed rendering count-in clip: {out_mp4}")


def _build_single_backing_video(
    score: dict[str, Any],
    src_mp4: Path,
    out_mp4: Path,
    tempo_ratio: float,
    tmp_dir: Path,
    orig_lead_in_s: float = 1.0,
) -> tuple[float, str, float]:
    """Assemble backing-track MP4 from existing split-screen video + v2 Studio audio."""
    ts_beats = int(score.get("time_signature", "4/4").split("/")[0])
    count_in_beats = int(round(float(score.get("beats_per_measure", ts_beats))))

    wav_path = tmp_dir / f"{out_mp4.stem}.wav"
    total_s, _events, count_in_s, style_used = render_backing_audio(
        score=score,
        output_wav=wav_path,
        tempo_ratio=tempo_ratio,
        style="auto",
        count_in_bars=1,
        tail_s=2.4,
    )

    # Extract frame 0 from existing video
    f0_png = tmp_dir / f"{out_mp4.stem}_f0.png"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_mp4), "-vframes", "1", str(f0_png)],
        check=True,
    )
    frame0_rgb = np.array(Image.open(f0_png).convert("RGB"), dtype=np.uint8)

    # Create emerald header PNG
    hdr_png = tmp_dir / f"{out_mp4.stem}_hdr.png"
    _make_backing_header_png(score, tempo_ratio, count_in_beats, hdr_png)
    hdr_rgba = Image.open(hdr_png).convert("RGBA")

    # Render count-in clip
    ci_mp4 = tmp_dir / f"{out_mp4.stem}_ci.mp4"
    _render_count_in_clip(frame0_rgb, hdr_rgba, score, tempo_ratio, count_in_beats, count_in_s, ci_mp4)

    # Assemble final video: [ci_mp4] + [src_mp4 trimmed at orig_lead_in_s with emerald header overlay] + [wav_path]
    # Use a single ffmpeg filter_complex pass for crisp sync and minimal I/O!
    out_tmp = tmp_dir / f"{out_mp4.stem}_final.mp4"
    # Note: if src body is slightly shorter than audio tail, tpad extends the last frame cleanly.
    src_dur = _get_media_duration(src_mp4)
    body_audio_dur = max(1.0, total_s - count_in_s)
    body_src_dur = max(0.5, src_dur - orig_lead_in_s)
    pad_dur = max(0.0, body_audio_dur - body_src_dur)

    if pad_dur > 0.05:
        body_chain = (
            f"[1:v]trim=start={orig_lead_in_s:.4f},setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop_duration={pad_dur + 0.5:.4f}[braw];"
        )
    else:
        body_chain = f"[1:v]trim=start={orig_lead_in_s:.4f},setpts=PTS-STARTPTS[braw];"

    filter_complex = (
        f"[0:v]setpts=PTS-STARTPTS[civ];"
        f"{body_chain}"
        f"[braw][2:v]overlay=0:0[bov];"
        f"[civ][bov]concat=n=2:v=1:a=0[vout]"
    )

    # Pick CRF slightly higher only if file would exceed 24 MB (Cloudflare Pages 25 MiB limit)
    for crf in ("23", "25", "27", "29"):
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(ci_mp4),
            "-i", str(src_mp4),
            "-i", str(hdr_png),
            "-i", str(wav_path),
            "-filter_complex", filter_complex,
            "-map", "[vout]", "-map", "3:a:0",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", crf,
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k" if crf in ("23", "25") else "160k",
            "-movflags", "+faststart",
            "-shortest",
            str(out_tmp),
        ]
        subprocess.run(cmd, check=True)
        sz_mb = out_tmp.stat().st_size / (1024 * 1024)
        if sz_mb < 23.8:
            break

    shutil.move(str(out_tmp), str(out_mp4))
    return total_s, style_used, out_mp4.stat().st_size / (1024 * 1024)


def _update_lesson_markdown(score: dict[str, Any], repo_root: Path) -> Path | None:
    """Idempotently add the 2 backing-track tabs to the matching Vietnamese lesson Markdown."""
    slug = score["slug"]
    slow_ratio = float(score.get("slow_ratio", 0.75))
    slow_pct = int(round(slow_ratio * 100))
    bpm_full = int(round(float(score.get("bpm", 84))))
    bpm_slow = int(round(bpm_full * slow_ratio))

    backing_slow_rel = f"/assets/videos/{slug}-backing-{slow_pct}.mp4"
    backing_full_rel = f"/assets/videos/{slug}-backing-100.mp4"

    # Find matching post containing slug-100.mp4
    needle = f"/assets/videos/{slug}-100.mp4"
    target_md: Path | None = None
    for md in sorted((repo_root / "contents" / "vi").glob("chapter*/_posts/*.md")):
        txt = md.read_text(encoding="utf-8")
        if needle in txt:
            target_md = md
            break

    if target_md is None:
        return None

    txt = target_md.read_text(encoding="utf-8")
    if backing_full_rel in txt:
        return target_md

    m_grp = re.search(r'data-video-group="([^"]+)"', txt)
    if not m_grp:
        return None
    uid = m_grp.group(1)

    # Insert 2 buttons before </div> closing .piano-tab-bar
    btn_insert = (
        f'    <button type="button" class="piano-tab-btn" onclick="switchPianoVideo(\'{uid}\', \'backing-slow\', this)">🎻 Nhạc nền đánh theo — {slow_pct}% ({bpm_slow} BPM)</button>\n'
        f'    <button type="button" class="piano-tab-btn" onclick="switchPianoVideo(\'{uid}\', \'backing-full\', this)">🎻 Nhạc nền đánh theo — 100% ({bpm_full} BPM)</button>\n'
    )
    tab_bar_pat = r'(<div class="piano-tab-bar">.*?)(  </div>)'
    m_tb = re.search(tab_bar_pat, txt, flags=re.S)
    if not m_tb:
        return None
    txt = txt[:m_tb.start(2)] + btn_insert + txt[m_tb.start(2):]

    # Insert 2 video panes right after the `-full` pane
    pane_insert = (
        f'  <div class="piano-video-pane" id="{uid}-backing-slow">\n'
        f'    <video controls preload="metadata" playsinline><source src="{{{{ \'{backing_slow_rel}\' | relative_url }}}}" type="video/mp4">Trình duyệt không hỗ trợ phát video MP4.</video>\n'
        f'  </div>\n'
        f'  <div class="piano-video-pane" id="{uid}-backing-full">\n'
        f'    <video controls preload="metadata" playsinline><source src="{{{{ \'{backing_full_rel}\' | relative_url }}}}" type="video/mp4">Trình duyệt không hỗ trợ phát video MP4.</video>\n'
        f'  </div>\n'
    )
    full_pane_pat = rf'(  <div class="piano-video-pane" id="{re.escape(uid)}-full">.*?  </div>\n)'
    m_fp = re.search(full_pane_pat, txt, flags=re.S)
    if not m_fp:
        return None
    txt = txt[:m_fp.end(1)] + pane_insert + txt[m_fp.end(1):]

    target_md.write_text(txt, encoding="utf-8")
    return target_md


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch build Play-Along Backing Track v2 videos.")
    parser.add_argument("--scores", nargs="+", required=True, help="Score JSON filenames or paths.")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    repo_root = SCRIPT_DIR.parent
    scores_dir = SCRIPT_DIR / "scores"
    video_dir = repo_root / "assets" / "videos"

    for s_arg in args.scores:
        sp = Path(s_arg)
        if not sp.exists():
            sp = scores_dir / s_arg
        score = json.loads(sp.read_text(encoding="utf-8"))
        slug = score["slug"]
        slow_ratio = float(score.get("slow_ratio", 0.75))
        slow_pct = int(round(slow_ratio * 100))

        t0 = time.time()
        with tempfile.TemporaryDirectory(prefix=f"bk_{slug[:16]}_") as tmp:
            tmp_dir = Path(tmp)
            results = []
            for ratio, tag in ((slow_ratio, str(slow_pct)), (1.0, "100")):
                src_mp4 = video_dir / f"{slug}-{tag}.mp4"
                out_mp4 = video_dir / f"{slug}-backing-{tag}.mp4"
                if out_mp4.exists() and not args.overwrite:
                    results.append(f"{tag}%:SKIP")
                    continue
                if not src_mp4.exists():
                    results.append(f"{tag}%:MISSING_SRC")
                    continue
                dur, st, sz_mb = _build_single_backing_video(score, src_mp4, out_mp4, ratio, tmp_dir)
                results.append(f"{tag}%:{sz_mb:.1f}MB({dur:.0f}s,{st})")

        md = _update_lesson_markdown(score, repo_root)
        md_tag = md.name if md else "NO_MD"
        print(f"[DONE] {sp.name} ({time.time()-t0:.1f}s) | {' | '.join(results)} | {md_tag}", flush=True)


if __name__ == "__main__":
    main()
