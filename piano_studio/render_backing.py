#!/usr/bin/env python3
"""Render standalone 16:9 Full HD Split-Screen Play-Along Backing Track videos (zero piano audio)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from backing_synth import render_backing_audio
from sheet_processor import engrave_json_sheet, process_pdf_sheet
from video_renderer import render_split_screen_video


def render_backing_videos_for_score(
    score_path: Path,
    pdf_path: Path | None = None,
    slow_ratio: float = 0.75,
    measures_per_system: int = 4,
    bass_hints: bool = True,
    style: str = "auto",
    count_in_bars: int = 1,
) -> dict[str, Path | str]:
    repo_root = SCRIPT_DIR.parent
    score = json.loads(score_path.read_text(encoding="utf-8"))
    slug = score["slug"]
    staves_per_system = int(score.get("staves_per_system", 2))
    effective_bass_hints = bool(bass_hints and staves_per_system == 2)
    ts_beats = int(score.get("time_signature", "4/4").split("/")[0])
    count_in_beats = int(round(count_in_bars * float(score.get("beats_per_measure", ts_beats))))

    video_dir = repo_root / "assets" / "videos"
    video_dir.mkdir(parents=True, exist_ok=True)
    vid_slow = video_dir / f"{slug}-backing-{int(round(slow_ratio * 100))}.mp4"
    vid_full = video_dir / f"{slug}-backing-100.mp4"

    with tempfile.TemporaryDirectory(prefix="piano_backing_vid_") as tmp:
        tmp_dir = Path(tmp)
        tmp_sheet_dir = tmp_dir / "sheets"
        tmp_sheet_dir.mkdir(parents=True, exist_ok=True)
        tmp_pdf = tmp_dir / f"{slug}.pdf"

        if pdf_path is not None and pdf_path.exists():
            _, system_crops = process_pdf_sheet(
                pdf_path=pdf_path,
                png_dir=tmp_sheet_dir,
                measures_per_system=measures_per_system,
                system_measure_counts=score.get("system_measure_counts"),
                staves_per_system=staves_per_system,
                system_measure_x_ranges=score.get("system_measure_x_ranges"),
                score=score,
                bass_hints=effective_bass_hints,
                rebuild_pdf=False,
            )
        else:
            _, system_crops = engrave_json_sheet(
                score=score,
                output_pdf=tmp_pdf,
                png_dir=tmp_sheet_dir,
                measures_per_system=measures_per_system,
                bass_hints=effective_bass_hints,
            )

        style_used = style
        for ratio, out_mp4 in ((slow_ratio, vid_slow), (1.0, vid_full)):
            wav_path = tmp_dir / f"{slug}_backing_{int(round(ratio * 100))}.wav"
            total_s, events, count_in_s, style_used = render_backing_audio(
                score=score,
                output_wav=wav_path,
                tempo_ratio=ratio,
                style=style,
                count_in_bars=count_in_bars,
            )
            render_split_screen_video(
                score=score,
                system_crops=system_crops,
                events=events,
                audio_wav=wav_path,
                total_duration_s=total_s,
                output_mp4=out_mp4,
                tempo_ratio=ratio,
                lead_in_s=count_in_s,
                note_effects=True,
                backing_mode=True,
                count_in_beats=count_in_beats,
            )

    return {
        "style": style_used,
        "video_backing_slow": vid_slow,
        "video_backing_full": vid_full,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Play-Along Backing Track Split-Screen videos.")
    parser.add_argument("--score", required=True, type=Path, help="Path to JSON score file.")
    parser.add_argument("--pdf", type=Path, default=None, help="Optional original sheet PDF.")
    parser.add_argument("--slow-ratio", type=float, default=0.75)
    parser.add_argument("--measures-per-system", type=int, default=4)
    parser.add_argument("--style", default="auto", choices=["auto", "ballad", "ost_newage", "jazz_chanson", "classical_etude"])
    parser.add_argument("--count-in-bars", type=int, default=1)
    parser.add_argument("--no-bass-hints", action="store_true")
    args = parser.parse_args()

    res = render_backing_videos_for_score(
        score_path=args.score.resolve(),
        pdf_path=args.pdf.resolve() if args.pdf else None,
        slow_ratio=args.slow_ratio,
        measures_per_system=args.measures_per_system,
        bass_hints=not args.no_bass_hints,
        style=args.style,
        count_in_bars=args.count_in_bars,
    )
    for k, v in res.items():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()
